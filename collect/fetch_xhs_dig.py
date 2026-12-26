# -*- coding: utf-8 -*-
"""扫码成功后立即深挖候选笔记：正文(desc) + 评论。
在 xhs_qr_login.py 之后运行（cookie 已刷新），抢在会话失效前抓完。
候选清单来自 data/xhs_raw.json 的搜索结果 + 人工指定。
输出：data/xhs_dig_result.json
"""
import os
import sys
import json
import time
from pathlib import Path

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.join(BASE, "repos", "Spider_XHS")
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
LAUNCH_DIR = Path.cwd()
os.chdir(REPO)

from common import load_cookie, cookie_header  # noqa: E402
import apis.xhs_pc_apis as m  # noqa: E402
from xhs_utils.xhs_auth import XHSPcAuth  # noqa: E402

from xhs_quality import dump, reason, sample


def main():
    filename = os.getenv("YUQING_XHS_IDS_FILE", os.path.join(BASE, "data", "xhs_ids.json"))
    filename = LAUNCH_DIR / Path(filename).expanduser()
    if not os.path.isfile(filename):
        raise SystemExit("请先配置 data/xhs_ids.json 或 YUQING_XHS_IDS_FILE")
    with open(filename, encoding="utf-8") as source:
        picks = json.load(source)
    if not isinstance(picks, list) or not picks or not all(isinstance(i, str) and i.strip() for i in picks):
        raise SystemExit("请提供非空的笔记 ID 字符串数组")
    data_dir = Path(BASE) / "data"
    sources = [data_dir / "xhs_raw.json", data_dir / "xhs_raw_am.json"]
    if os.getenv("YUQING_XHS_RAW_FILE"):
        sources = [LAUNCH_DIR / Path(os.environ["YUQING_XHS_RAW_FILE"]).expanduser()]
    byid = {}
    for source in sources:
        if not source.is_file():
            continue
        with source.open(encoding="utf-8") as stream:
            items = json.load(stream)["items"]
        if items:
            if source != sources[0]:
                print("当前搜索结果为空，使用本地备用快照，登录信息可能已过期")
            byid = {i["id"]: i for i in items}
            break
    matches = sum(nid in byid for nid in picks)
    print(f"候选匹配 {matches}/{len(picks)}")
    if not matches:
        print("没有匹配的候选笔记，保留原有结果")
        return
    auth = XHSPcAuth.from_cookie(cookie_header(load_cookie("xhs")))
    api = m.XHS_Apis(auth)
    api.bootstrap()
    out = {}
    for index, nid in enumerate(picks, 1):
        it = byid.get(nid)
        if not it:
            print(f"第 {index} 项: 不在搜索结果里，跳过")
            continue
        entry = {"title": it.get("title"), "likes": it.get("likes"),
                 "comments": it.get("comments"), "author": it.get("author")}
        ok, msg, info = api.get_note_info(f"https://www.xiaohongshu.com/explore/{nid}")
        if not ok or not info:
            raise RuntimeError(msg)
        d = info.get("data") or info
        items = d.get("items") or {}
        if isinstance(items, list):
            items = items[0] if items else {}
        note = items.get("note_card") or items.get("note") or {}
        entry["desc"] = (note.get("desc") or d.get("desc") or "")[:1200]
        cl = sample(api, it)
        entry["fetched_comments"] = cl
        out[nid] = entry
        print(f"第 {index} 项 | "
              f"desc={len(entry.get('desc', ''))}字 | 评论{len(cl)}条", flush=True)
        time.sleep(1.5)
    path = os.path.join(BASE, "data", "xhs_dig_result.json")
    dump(path, out)
    print("已保存结果")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"候选采集停止，保留原文件 ({reason(exc)})")
