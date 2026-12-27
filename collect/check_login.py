#!/usr/bin/env python3
"""四平台登录状态体检：算到期日 + 在线探测。

退出码：0=全部正常；1=有平台疑似失效（需要人工重登）。
供每周巡检定时任务调用，异常时提醒用户。
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from urllib.parse import unquote_plus
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COOKIES = ROOT / "cookies"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"


def read_cookie_file(name: str) -> str:
    p = COOKIES / f"{name}.txt"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def get_kv(raw: str, key: str) -> str | None:
    m = re.search(r"(?:^|;\s*)" + re.escape(key) + r"=([^;]+)", raw)
    return m.group(1) if m else None


def days_until(ts: float) -> int:
    return int((ts - datetime.now().timestamp()) // 86400)


def probe(url: str, cookie: str = "") -> tuple[str, str]:
    """返回 (状态, 说明)。状态: OK / WARN / FAIL。
    仅当最终 URL 明显落在 login/passport 页时判 FAIL；首页 HTML 含 login 字样不算（噪声太大）。"""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, **({"Cookie": cookie} if cookie else {})})
        with urllib.request.urlopen(req, timeout=10) as r:
            final = r.geturl()
        if re.search(r"(passport|/login|login\.)", final, re.I):
            return "FAIL", f"最终落在登录页：{final[:60]}"
        return "OK", f"HTTP {r.status}，未跳登录页"
    except Exception as e:
        return "WARN", f"{type(e).__name__}: {str(e)[:60]}"


def main() -> int:
    results = []  # (平台, 状态, 到期说明, 在线说明)

    # ---- 微博：ALF 到期 + m.weibo.cn/api/config 在线校验 ----
    raw = read_cookie_file("weibo")
    alf = get_kv(raw, "ALF")
    expiry = "ALF 无"
    if alf and alf.isdigit():
        d = days_until(int(alf))
        expiry = f"ALF {datetime.fromtimestamp(int(alf)):%Y-%m-%d}（剩{d}天）"
    ck = "; ".join(f"{k}={v}" for k, v in re.findall(r"([A-Za-z0-9_]+)=([^;]+)", raw)[:40])
    try:
        req = urllib.request.Request("https://m.weibo.cn/api/config",
                                     headers={"User-Agent": UA, "Cookie": ck})
        with urllib.request.urlopen(req, timeout=10) as r:
            d = json.load(r).get("data", {})
        if d.get("uid"):
            results.append(("微博", "OK", expiry, f"在线校验已登录 uid={d['uid']}"))
        else:
            results.append(("微博", "FAIL", expiry, "在线校验未登录/失效"))
    except Exception as e:
        results.append(("微博", "WARN", expiry, f"探测异常 {type(e).__name__}"))

    # ---- 抖音：sid_guard 到期 + 首页探测 ----
    raw = read_cookie_file("douyin")
    sg = unquote_plus(get_kv(raw, "sid_guard") or "")
    expiry = "sid_guard 无"
    parts = sg.split("|")
    if len(parts) >= 4:
        try:
            dt = datetime.strptime(parts[3].split(",")[1].strip().split()[0], "%d-%b-%Y")
            expiry = f"sid_guard 至 {dt:%Y-%m-%d}（剩{days_until(dt.timestamp())}天）"
        except Exception:
            expiry = f"sid_guard 至 {parts[3][:20]}"
    elif len(parts) >= 2 and parts[1].isdigit():
        dt = datetime.fromtimestamp(int(parts[1]))
        expiry = f"sid_guard 签发 {dt:%Y-%m-%d}（60天滑动）"
    st, note = probe("https://www.douyin.com/", "; ".join(re.findall(r"[A-Za-z0-9_]+=[^;]+", raw)[:60]))
    results.append(("抖音", "OK" if st == "OK" else "WARN", expiry, f"首页探测{note}；登录态以采集为准"))

    # ---- 小红书：CDP 读 web_session 到期 + 首页探测 ----
    expiry = "web_session 值内无时间戳"
    st_cdp = ""
    try:
        with urllib.request.urlopen("http://127.0.0.1:9222/json", timeout=3) as r:
            targets = json.load(r)
        import websocket
        ws = websocket.create_connection(targets[0]["webSocketDebuggerUrl"], suppress_origin=True, timeout=8)
        ws.send(json.dumps({"id": 1, "method": "Storage.getCookies"}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("id") == 1:
                break
        ws.close()
        for c in msg["result"]["cookies"]:
            if c["name"] == "web_session" and "xiaohongshu" in c.get("domain", ""):
                e = c.get("expires", -1)
                if e and e > 0:
                    expiry = f"web_session {datetime.fromtimestamp(e):%Y-%m-%d}（剩{days_until(e)}天）"
                st_cdp = "（浏览器存储）"
    except Exception:
        pass
    raw = read_cookie_file("xhs")
    ck = "; ".join(re.findall(r"[A-Za-z0-9_]+=[^;]+", raw)[:60])
    st, note = probe("https://www.xiaohongshu.com/", ck)
    detail = f"首页探测：{note}；首页状态不代表搜索权限"
    try:
        last = json.loads((COOKIES.parent / "data/xhs_quality.json").read_text())
        if last.get("reason") in ("permission_denied", "restricted"):
            st = "WARN"
            detail += f"。上次任务受限（{last.get('started')}），请核实平台权限，勿重复扫码"
    except (OSError, ValueError):
        pass
    results.append(("小红书", st, expiry + st_cdp, detail))

    # ---- 狐友：pchytk 在位即视为可用（经验一年），无可靠探测端点 ----
    hp = COOKIES / "huyou.json"
    try:
        hj = json.loads(hp.read_text()) if hp.exists() else {}
        if hj.get("pchytk"):
            results.append(("狐友", "OK", "pchytk 在位（经验有效期约一年）", "无独立探测端点，周采集即验证"))
        else:
            results.append(("狐友", "FAIL", "pchytk 缺失", "需重导 huyou cookie"))
    except Exception as e:
        results.append(("狐友", "WARN", "?", f"huyou.json 读取失败 {e}"))

    # ---- 输出 ----
    bad = [r for r in results if r[1] == "FAIL"]
    warn = [r for r in results if r[1] == "WARN"]
    for name, st, expiry, note in results:
        mark = {"OK": "✓", "WARN": "!", "FAIL": "✗"}[st]
        print(f"{mark} {name:<4} 到期: {expiry:<38} 在线: {note}")
    print()
    if bad:
        names = "、".join(r[0] for r in bad)
        print(f"结论：{names} 疑似失效 —— 请打开 360Chrome 登录对应平台，并确认状态。")
        return 1
    if warn:
        print(f"结论：{'、'.join(r[0] for r in warn)} 探测异常（可能只是网络/反爬），采集时再验证。")
        return 0
    print("结论：首页及登录探测通过，未验证搜索权限。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
