# -*- coding: utf-8 -*-
"""抖音采集：DouYin_Spider 搜索接口，关键词「XX大学」，一周内。
用法: python collect_douyin.py
输出: data/douyin_raw.json, data/douyin_items.csv
"""
import argparse
import json
import os
import sys
import time
import random
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.join(BASE, "repos", "DouYin_Spider")
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("https_proxy", "http://127.0.0.1:7890")
os.environ.setdefault("http_proxy", "http://127.0.0.1:7890")

from common import (load_cookie, cookie_header, parse_proxy, write_items_csv,
                    save_json, is_person_kw, person_hit)  # noqa: E402

from report_window import CST, add_options, parse_window
from dy_apis.douyin_api import DouyinAPI  # noqa: E402  (先导入，避免 builder.auth 循环依赖)
from builder.auth import DouyinAuth  # noqa: E402

KEYWORDS = [k.strip() for k in os.environ.get("YUQING_KEYWORDS", "XX大学").split(",") if k.strip()]
PER_SORT = 40
COMMENT_TOP_N = 15


def norm_work(w):
    """w: {'aweme_info': {...}}"""
    a = w.get("aweme_info") or {}
    stats = a.get("statistics") or {}
    author = a.get("author") or {}
    ct = a.get("create_time")
    dt = datetime.fromtimestamp(ct, CST) if ct else None
    return {
        "platform": "douyin",
        "id": a.get("aweme_id", ""),
        "url": f"https://www.douyin.com/video/{a.get('aweme_id','')}",
        "author": author.get("nickname", ""),
        "time": dt.strftime("%Y-%m-%d %H:%M") if dt else "",
        "create_ts": ct,
        "title_or_text": (a.get("desc") or "").strip(),
        "likes": stats.get("digg_count", 0),
        "comments": stats.get("comment_count", 0),
        "shares": stats.get("share_count", 0),
        "collects": stats.get("collect_count", 0),
        "duration": (a.get("video") or {}).get("duration", 0),
    }


def fetch_comments_bounded(auth, url, max_pages=3):
    comments, cursor = [], "0"
    for _ in range(max_pages):
        try:
            r = DouyinAPI.get_work_out_comment(auth, url, cursor)
        except Exception as e:
            print(f"  comment err: {e}")
            break
        batch = r.get("comments") or []
        comments.extend(batch)
        if r.get("has_more") != 1 or not batch:
            break
        cursor = str(r.get("cursor"))
        time.sleep(1.0 + random.random())
    out = []
    for c in comments[:80]:
        out.append({
            "text": c.get("comment_text") or (c.get("comment_text_list") or [{}])[0].get("text", "") if c.get("comment_text_list") else c.get("comment_text", ""),
            "user": (c.get("user") or {}).get("nickname", ""),
            "likes": c.get("digg_count", 0),
            "created_at": c.get("create_time", ""),
        })
    return out


def main(window=None):
    cookie = cookie_header(load_cookie("douyin"))
    auth = DouyinAuth.open(cookie, login_type="cookie", bootstrap_creator=False)
    print("auth ok, msToken:", bool(auth.msToken))

    seen, works = set(), []
    for kw in KEYWORDS:
      for sort_type, label in [("0", "综合"), ("2", "最新")]:
        offset, n = "0", 0
        while n < PER_SORT:
            try:
                res = DouyinAPI.search_general_work(
                    auth, kw, sort_type, "7", offset)  # publish_time=7 一周内
            except Exception as e:
                print(f"[{kw}/{label}] search err: {e}")
                break
            data = res.get("data") or []
            got = 0
            for w in data:
                if not w.get("aweme_info"):
                    continue
                item = norm_work(w)
                if window and (not item["create_ts"] or not window.contains(
                        datetime.fromtimestamp(item["create_ts"], CST))):
                    continue
                # 人物关键词消歧：同名人条目丢弃
                if is_person_kw(kw) and not person_hit(kw, item["title_or_text"]):
                    continue
                if item["id"] and item["id"] not in seen:
                    seen.add(item["id"])
                    works.append(item)
                    n += 1
                    got += 1
            print(f"[{kw}/{label}] offset={offset}: +{got} (total {len(works)})")
            if res.get("has_more") != 1 or not data or got == 0:
                break
            offset = str(int(offset) + len(data))
            time.sleep(1.5 + random.random())
        time.sleep(2 + random.random() * 2)

    # 评论
    comments_map = {}
    top = sorted([w for w in works if (w["comments"] or 0) > 0],
                 key=lambda x: x["comments"], reverse=True)[:COMMENT_TOP_N]
    for w in top:
        comments_map[w["id"]] = fetch_comments_bounded(auth, w["url"])
        time.sleep(1.5 + random.random())

    save_json("douyin_raw.json", {"items": works, "comments": comments_map})
    rows = [{
        "platform": "douyin", "id": w["id"], "url": w["url"],
        "author": w["author"], "time": w["time"],
        "title_or_text": w["title_or_text"][:500],
        "likes": w["likes"], "comments": w["comments"],
        "shares": w["shares"], "collects": w["collects"], "topic_hint": "",
    } for w in works]
    write_items_csv("douyin", rows)
    print(f"DONE douyin: {len(works)} items, comments for {len(comments_map)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="抖音近一周搜索，按发布时间筛选")
    add_options(parser)
    main(parse_window(parser).window)
