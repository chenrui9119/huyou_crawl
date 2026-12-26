#!/usr/bin/env python3
"""挖取小红书/抖音视频帖的全文与评论（经 360Chrome CDP）。

用法：
  .venv/bin/python collect/dig_post.py <帖子URL> [更多URL...]
  .venv/bin/python collect/dig_post.py --top data/xhs_raw.json 3   # 自动挖互动TOP N（按点赞+评论估算）

产出：data/dug/<平台>_<id>.json（title/text/comments/raw_text），并在终端打印摘要。
前置：360Chrome 以调试模式运行（collect/ensure_browser.py）。
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import websocket

ROOT = Path(__file__).resolve().parent.parent
DUG = ROOT / "data" / "dug"
CDP = "http://127.0.0.1:9222"

SCROLL_JS = """
(() => {
  const els = [document.scrollingElement,
    ...document.querySelectorAll('.note-scroller,.comments-container,.content-container,.note-detail,.comment-list,[data-e2e=\'comment-list\']')];
  els.forEach(e => { if (e) e.scrollTop = e.scrollHeight; });
  window.scrollTo(0, document.body.scrollHeight);
  return document.body.innerText.length;
})()
"""

# 平台特定选择器：标题 / 正文 / 评论列表
PLATFORMS = {
    "xiaohongshu": {
        "match": "xiaohongshu.com",
        "title": "#detail-title, .note-content .title",
        "text": "#detail-desc, .note-text, .desc",
        "comments": ".comment-item, .note-comment .item, .comments-el .item",
    },
    "douyin": {
        "match": "douyin.com",
        "title": "[data-e2e='detail-video-info'] .desc, #desc-important, .desc",
        "text": "[data-e2e='detail-video-info'], .desc",
        "comments": "[data-e2e='comment-item'], .comment-item",
    },
}


def cdp_open(url: str) -> dict:
    req = urllib.request.Request(f"{CDP}/json/new?" + urllib.parse.quote(url, safe=""), method="PUT")
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.load(r)


def cdp_close(tid: str) -> None:
    try:
        urllib.request.urlopen(f"{CDP}/json/close/{tid}", timeout=5).read()
    except Exception:
        pass


def platform_of(url: str) -> str | None:
    for name, cfg in PLATFORMS.items():
        if cfg["match"] in url:
            return name
    return None


def dig(url: str, scroll_rounds: int = 10) -> dict:
    plat = platform_of(url)
    if plat is None:
        raise ValueError(f"不支持的链接（仅小红书/抖音）：{url}")
    cfg = PLATFORMS[plat]

    tgt = cdp_open(url)
    ws = websocket.create_connection(tgt["webSocketDebuggerUrl"], suppress_origin=True, timeout=20)
    _id = [0]

    def ev(expr: str):
        _id[0] += 1
        ws.send(json.dumps({"id": _id[0], "method": "Runtime.evaluate",
                            "params": {"expression": expr, "returnByValue": True}}))
        while True:
            m = json.loads(ws.recv())
            if m.get("id") == _id[0]:
                return m.get("result", {}).get("result", {}).get("value")

    try:
        time.sleep(9)
        last, stable = 0, 0
        for _ in range(scroll_rounds):
            n = ev(SCROLL_JS) or 0
            time.sleep(1.3)
            stable = stable + 1 if n == last else 0
            last = n
            if stable >= 4:
                break
        # 选择器用 json.dumps 转义，避免内含引号截断 JS 字符串
        q_title, q_text, q_cmts = (json.dumps(cfg["title"]), json.dumps(cfg["text"]),
                                   json.dumps(cfg["comments"]))
        title = ev(f"(document.querySelector({q_title})||{{}}).textContent||''") or ""
        text = ev(f"(document.querySelector({q_text})||{{}}).textContent||''") or ""
        cmts_js = f"JSON.stringify([...document.querySelectorAll({q_cmts})].map(e=>e.innerText))"
        cmts = ev(cmts_js)
        comments = json.loads(cmts) if cmts else []
        if not comments:  # 评论可能延迟加载，再等一轮重取
            time.sleep(4)
            cmts = ev(cmts_js)
            comments = json.loads(cmts) if cmts else []
        raw = ev("document.body.innerText") or ""
        if not title:
            title = (ev("document.title") or "").strip()
        if title.endswith(" - 抖音"):
            title = title[:-4].strip()
    finally:
        ws.close()
        cdp_close(tgt["id"])

    m = re.search(r"/(?:explore|video|note)/([A-Za-z0-9]+)", url)
    pid = m.group(1) if m else str(int(time.time()))
    out = {
        "platform": plat, "id": pid, "url": url,
        "title": title.strip(), "text": text.strip(),
        "n_comments": len(comments), "comments": comments,
        "raw_text": raw,
        "scraped_at": datetime.now().isoformat(timespec="seconds"),
    }
    DUG.mkdir(parents=True, exist_ok=True)
    (DUG / f"{plat}_{pid}.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def dig_top(data_file: str, n: int) -> list[str]:
    """从采集结果里挑互动 TOP N，返回 URL 列表。"""
    data = json.loads((ROOT / data_file).read_text(encoding="utf-8"))
    items = data if isinstance(data, list) else (data.get("items") or [])
    def eng(x):
        for k in ("likes", "digg_count", "liked_count"):
            try:
                v = int(x.get(k) or 0)
                if v:
                    return v + int(x.get("comments") or 0)
            except (TypeError, ValueError):
                pass
        return int(x.get("comments") or 0)
    ranked = sorted(items, key=lambda x: -eng(x))[:n]
    return [x.get("url") for x in ranked if x.get("url")]


def main() -> int:
    args = sys.argv[1:]
    urls: list[str] = []
    if args and args[0] == "--top":
        if len(args) < 3:
            print("用法: dig_post.py --top <data文件> <N>")
            return 2
        urls = dig_top(args[1], int(args[2]))
    else:
        urls = args
    if not urls:
        print("用法: dig_post.py <帖子URL...>  或  dig_post.py --top <data文件> <N>")
        return 2

    ok = 0
    for u in urls:
        try:
            r = dig(u)
            ok += 1
            print(f"\n=== {r['platform']} {r['id']} ===")
            print(f"标题: {r['title'][:80]}")
            print(f"正文: {r['text'][:160]}{'…' if len(r['text']) > 160 else ''}")
            print(f"评论: {r['n_comments']} 条，前5：")
            for c in r["comments"][:5]:
                print("  -", c.replace("\n", " / ")[:90])
            print(f"已存: data/dug/{r['platform']}_{r['id']}.json")
        except Exception as e:
            print(f"!! {u} -> {type(e).__name__}: {e}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
