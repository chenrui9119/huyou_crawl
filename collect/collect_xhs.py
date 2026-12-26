# -*- coding: utf-8 -*-
"""小红书采集：Spider_XHS PC 搜索接口，关键词「XX大学」，一周内(note_time=2)。
用法: python collect_xhs.py
输出: data/xhs_raw.json, data/xhs_items.csv
"""
import os
import re
import sys
import time
import random
from datetime import datetime, timedelta

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.join(BASE, "repos", "Spider_XHS")
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(REPO)  # Spider_XHS 以包内相对路径找资源，切到仓库目录最稳

from common import (load_cookie, cookie_header, write_items_csv, save_json,
                    is_person_kw, person_hit)  # noqa: E402

from xhs_utils.xhs_auth import XHSPcAuth  # noqa: E402
from apis.xhs_pc_apis import XHS_Apis  # noqa: E402

KEYWORDS = [k.strip() for k in (os.environ.get("YUQING_KEYWORDS")
                               or os.environ.get("YUQING_KEYWORD")
                               or "XX大学").split(",") if k.strip()] or ["XX大学"]
COMMENT_TOP_N = 15


def norm_note(note):
    """note: 搜索结果 item，形如 {id/xsec_token/note_card/...}"""
    card = note.get("note_card") or note.get("noteCard") or {}
    interact = card.get("interact_info") or card.get("interactInfo") or {}
    user = card.get("user") or {}

    def _int(v):
        try:
            s = str(v).replace("万", "").replace("+", "").strip()
            return int(float(s) * (10000 if "万" in str(v) else 1))
        except Exception:
            return 0

    # 时间：优先 note_card 内的时间字段；否则留空人工判断
    t = (card.get("time") or card.get("publish_time")
         or card.get("last_update_time") or "")
    return {
        "platform": "xiaohongshu",
        "id": note.get("id") or note.get("note_id") or card.get("note_id") or "",
        "xsec_token": note.get("xsec_token") or "",
        "url": "",
        "author": user.get("nick_name") or user.get("nickname") or user.get("name") or "",
        "author_id": user.get("user_id") or "",
        "title": card.get("display_title") or card.get("displayTitle") or card.get("title") or "",
        "type": card.get("type") or "",
        "time_raw": str(t),
        "likes": _int(interact.get("liked_count") or interact.get("likedCount") or 0),
        "comments": _int(interact.get("comment_count") or interact.get("commentCount") or 0),
        "collects": _int(interact.get("collected_count") or interact.get("collectedCount") or 0),
        "shares": _int(interact.get("share_count") or interact.get("shareCount") or 0),
        "cover": (card.get("cover") or {}).get("url_default", "") if isinstance(card.get("cover"), dict) else "",
    }


def main():
    cookie = cookie_header(load_cookie("xhs"))
    pc = XHSPcAuth.from_cookie(cookie)
    api = XHS_Apis(pc)
    try:
        api.bootstrap()
        print("bootstrap ok")
    except Exception as e:
        print(f"bootstrap failed (continue): {e}")

    items, seen = [], set()
    for kw in KEYWORDS:
        success, msg, notes = api.search_some_note(
            kw, require_num=40, sort_type_choice=0, note_time=2)  # 一周内
        print(f"[{kw}] search: success={success} msg={msg} n={len(notes)}")
        if not success and not notes:
            # 退而求其次：不带时间筛选，取最新排序，手动筛
            success, msg, notes = api.search_some_note(
                kw, require_num=40, sort_type_choice=1)
            print(f"[{kw}] fallback search: success={success} msg={msg} n={len(notes)}")
        for n in notes or []:
            it = norm_note(n)
            # 人物关键词消歧：同名人条目丢弃
            if is_person_kw(kw) and not person_hit(kw, it["title"]):
                continue
            if it["id"] and it["id"] in seen:
                continue
            seen.add(it["id"])
            it["keyword"] = kw
            items.append(it)
    for it in items:
        nid = it["id"]
        tok = it["xsec_token"]
        if nid and tok:
            it["url"] = (f"https://www.xiaohongshu.com/explore/{nid}"
                         f"?xsec_token={tok}&xsec_source=pc_search")

    # 评论：点赞数最高的若干篇
    comments_map = {}
    top = sorted([it for it in items if it["id"] and it["xsec_token"]
                  and it["comments"] > 0],
                 key=lambda x: x["comments"], reverse=True)[:COMMENT_TOP_N]
    for it in top:
        try:
            ok, m, clist = api.get_note_all_out_comment(it["id"], it["xsec_token"])
            comments_map[it["id"]] = [
                {
                    "text": (c.get("content") or ""),
                    "user": ((c.get("user_info") or {}).get("nick_name")
                             or (c.get("user_info") or {}).get("nickname") or ""),
                    "likes": c.get("like_count", 0),
                }
                for c in (clist or [])[:60]
            ]
            print(f"  comments {it['id']}: {len(comments_map[it['id']])}")
        except Exception as e:
            print(f"  comment err {it['id']}: {e}")
        time.sleep(1.5 + random.random())

    # 保存原始 + 规整
    save_json("xhs_raw.json", {"items": items, "comments": comments_map,
                               "raw_notes": notes})
    rows = [{
        "platform": "xiaohongshu", "id": it["id"], "url": it["url"],
        "author": it["author"], "time": it["time_raw"],
        "title_or_text": it["title"][:500],
        "likes": it["likes"], "comments": it["comments"],
        "shares": it["shares"], "collects": it["collects"], "topic_hint": it["type"],
    } for it in items]
    write_items_csv("xhs", rows)
    print(f"DONE xhs: {len(items)} items, comments for {len(comments_map)}")


if __name__ == "__main__":
    main()
