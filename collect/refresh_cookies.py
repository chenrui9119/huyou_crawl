#!/usr/bin/env python3
"""从运行中的 Chrome 系浏览器（CDP）导出各平台最新 cookie，写入 cookies/ 下各平台文件。

用途：采集器的 cookie 是静态导出文件，会过期；本脚本每次采集前从浏览器现取，
只要浏览器里登录态还在，导出即有效——相当于每周自动"续命"。

域名归组：
  weibo   *.weibo.com / *.weibo.cn      -> cookies/weibo.txt   （name=value; ... 头格式）
  douyin  *.douyin.com / *.iesdouyin.com -> cookies/douyin.txt
  xhs     *.xiaohongshu.com             -> cookies/xhs.txt
  huyou   *.sohu.com                    -> cookies/huyou.json  （JSON dict）

用法：
  .venv/bin/python collect/refresh_cookies.py            # 导出全部
  .venv/bin/python collect/refresh_cookies.py --probe    # 导出后做轻量在线校验
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from urllib.parse import unquote_plus
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COOKIES = ROOT / "cookies"
CDP = "http://127.0.0.1:9222"

GROUPS = {
    "weibo": lambda d: d.endswith("weibo.com") or d.endswith("weibo.cn"),
    "douyin": lambda d: d.endswith("douyin.com") or d.endswith("iesdouyin.com"),
    "xhs": lambda d: d.endswith("xiaohongshu.com"),
    "huyou": lambda d: d.endswith("sohu.com"),
}


def fetch_all_cookies(cdp: str) -> list[dict]:
    """通过 CDP 抓取浏览器全部 cookie。"""
    import websocket  # websocket-client

    with urllib.request.urlopen(f"{cdp}/json", timeout=5) as r:
        targets = json.load(r)
    ws_url = None
    for t in targets:
        if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
            ws_url = t["webSocketDebuggerUrl"]
            break
    if not ws_url and targets:
        ws_url = targets[0].get("webSocketDebuggerUrl")
    if not ws_url:
        raise RuntimeError("CDP 没有可用的调试目标")

    ws = websocket.create_connection(ws_url, suppress_origin=True, timeout=10)
    try:
        ws.send(json.dumps({"id": 1, "method": "Storage.getCookies"}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("id") == 1:
                if "error" in msg:
                    raise RuntimeError(f"Storage.getCookies 失败: {msg['error']}")
                return msg.get("result", {}).get("cookies", [])
    finally:
        ws.close()


def decode_expiry(platform: str, cookies: dict) -> str:
    """尽力解读登录有效期，返回人类可读说明。"""
    if platform == "weibo":
        alf = cookies.get("ALF")
        if alf and alf.isdigit():
            return f"ALF 到期 {datetime.fromtimestamp(int(alf)):%Y-%m-%d %H:%M}"
    if platform == "douyin":
        sg = unquote_plus(cookies.get("sid_guard", ""))
        parts = sg.split("|")
        if len(parts) >= 4:
            return f"sid_guard 有效期至 {parts[3]}"
        if len(parts) >= 2 and parts[1].isdigit():
            return f"sid_guard 时间戳 {datetime.fromtimestamp(int(parts[1])):%Y-%m-%d}"
    if platform == "huyou":
        # pchytk 值内不含过期时间，参考历史经验约一年
        if "pchytk" in cookies:
            return "pchytk 在位（经验有效期约一年）"
    return "（无内嵌有效期字段）"


def probe(platform: str, cookie_header: str) -> str:
    """轻量在线校验，只报告事实，不做重口径承诺。"""
    import requests

    try:
        if platform == "weibo":
            r = requests.get("https://m.weibo.cn/api/config",
                             headers={"Cookie": cookie_header,
                                      "User-Agent": "Mozilla/5.0"}, timeout=10)
            try:
                d = r.json().get("data", {})
                if d.get("uid"):
                    return f"在线校验：已登录（uid={d['uid']}）"
                return f"在线校验：未登录/失效（HTTP {r.status_code}）"
            except Exception:
                return f"在线校验：HTTP {r.status_code}，响应非 JSON"
        if platform not in ("douyin", "xhs"):
            return "在线校验：该平台暂无探测端点（采集时自见真章）"
        urls = {"douyin": "https://www.douyin.com/", "xhs": "https://www.xiaohongshu.com/"}
        r = requests.get(urls[platform],
                         headers={"Cookie": cookie_header,
                                  "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"},
                         timeout=10, allow_redirects=False)
        if r.status_code in (200, 301, 302):
            loc = r.headers.get("Location", "")
            if "passport" in loc or "login" in loc.lower():
                return f"在线校验：疑似跳登录页（{r.status_code} -> {loc[:60]}）"
            return f"在线校验：HTTP {r.status_code} 正常可达"
        return f"在线校验：HTTP {r.status_code}"
    except Exception as e:
        return f"在线校验异常：{type(e).__name__} {str(e)[:60]}"


def main() -> int:
    ap = argparse.ArgumentParser(description="从浏览器 CDP 刷新各平台 cookie")
    ap.add_argument("--probe", action="store_true", help="导出后做轻量在线校验")
    ap.add_argument("--backup", action="store_true",
                    help="导出成功后把 cookie 快照到 cookies/backup/<时间戳>/")
    ap.add_argument("--cdp", default=CDP, help="CDP 地址（默认 127.0.0.1:9222）")
    args = ap.parse_args()

    COOKIES.mkdir(mode=0o700, exist_ok=True)
    COOKIES.chmod(0o700)
    try:
        all_cookies = fetch_all_cookies(args.cdp)
    except Exception as e:
        print(f"[refresh] CDP 连接失败：{e}")
        print("[refresh] 保留现有 cookie 文件，采集仍可尝试使用旧登录态。")
        return 1

    groups: dict[str, dict[str, str]] = {k: {} for k in GROUPS}
    for c in all_cookies:
        dom = c.get("domain", "").lstrip(".")
        for name, match in GROUPS.items():
            if match(dom):
                groups[name][c["name"]] = c["value"]

    ok = 0
    for name, kv in groups.items():
        if not kv:
            print(f"[refresh] {name}: 浏览器中无该域 cookie，跳过")
            continue
        if name == "huyou":
            path = COOKIES / "huyou.json"
            path.write_text(json.dumps(kv, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            header = "; ".join(f"{k}={v}" for k, v in kv.items())
            path = COOKIES / f"{name}.txt"
            path.write_text(header, encoding="utf-8")
        note = decode_expiry(name, kv)
        path.chmod(0o600)
        print(f"[refresh] {name}: {len(kv)} 个 cookie -> {path.name}（{note}）")
        ok += 1
        if args.probe:
            header = "; ".join(f"{k}={v}" for k, v in kv.items())
            print(f"           {probe(name, header)}")

    if ok == 0:
        print("[refresh] 未导出任何平台，请确认浏览器已登录且 CDP 端口正确")
        return 1
    if args.backup:
        import shutil
        snap = COOKIES / "backup" / datetime.now().strftime("%Y%m%d_%H%M")
        snap.mkdir(parents=True, exist_ok=True)
        for fn in ("weibo.txt", "douyin.txt", "xhs.txt", "huyou.json"):
            src = COOKIES / fn
            if src.exists():
                shutil.copy2(src, snap / fn)
        print(f"[refresh] 已备份 cookie 快照到 {snap.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
