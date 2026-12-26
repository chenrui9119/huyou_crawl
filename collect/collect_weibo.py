# -*- coding: utf-8 -*-
"""微博采集：m.weibo.cn 搜索接口（实时+综合），关键词「XX大学」。
用法: python collect_weibo.py
输出: data/weibo_raw.json, data/weibo_items.csv, data/weibo_comments.json
"""
import json
import os
import sys
import time
import random
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (load_cookie, cookie_header, parse_proxy, strip_html,
                     parse_weibo_time, in_window, write_items_csv, save_json, DATA)
from common import is_person_kw, person_hit

import requests

KEYWORDS = [k.strip() for k in os.environ.get("YUQING_KEYWORDS", "XX大学").split(",") if k.strip()]
MAX_PAGES = 20
COMMENTS_TOP_N = 30

UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1")


def make_session(cookie: dict):
    s = requests.Session()
    s.proxies = parse_proxy()
    s.headers.update({
        "User-Agent": UA,
        "Referer": "https://m.weibo.cn/",
        "Cookie": cookie_header(cookie),
        "Accept": "application/json",
    })
    return s


def fetch_search_page(sess, keyword, ctype, page):
    """ctype: 3=实时, 1=综合"""
    cid = f"100103type={ctype}&q={urllib.parse.quote(keyword)}"
    params = {"containerid": cid, "page": page, "count": 20}
    if ctype != 3:
        params["page_type"] = "searchall"
    r = sess.get("https://m.weibo.cn/api/container/getIndex", params=params, timeout=15)
    r.raise_for_status()
    return r.json()


def extract_mblogs(js):
    out = []
    for card in (js.get("data") or {}).get("cards") or []:
        groups = card.get("card_group") or []
        for g in groups:
            if g.get("card_type") == 9 and g.get("mblog"):
                out.append(g["mblog"])
    return out


def fetch_long_text(sess, mid):
    try:
        r = sess.get("https://m.weibo.cn/statuses/extend",
                     params={"id": mid}, timeout=15)
        return ((r.json().get("data") or {}).get("longTextContent") or "").strip()
    except Exception:
        return ""


def fetch_comments(sess, mid, limit=50):
    comments, max_id = [], 0
    for _ in range(3):  # 最多翻3页
        try:
            r = sess.get("https://m.weibo.cn/comments/hotflow",
                         params={"id": mid, "mid": mid, "max_id": max_id,
                                 "max_id_type": 0}, timeout=15)
            data = r.json().get("data") or {}
            for c in data.get("data") or []:
                comments.append({
                    "text": strip_html(c.get("text", "")),
                    "user": (c.get("user") or {}).get("screen_name", ""),
                    "likes": c.get("like_count", 0),
                    "created_at": c.get("created_at", ""),
                })
            if not data.get("max_id") or data.get("max_id") == max_id:
                break
            max_id = data.get("max_id")
            time.sleep(1.0 + random.random())
        except Exception as e:
            print(f"  comment page err {mid}: {e}")
            break
        if len(comments) >= limit:
            break
    return comments[:limit]


def main():
    cookie = load_cookie("weibo")
    sess = make_session(cookie)
    all_items, seen = [], set()

    for keyword in KEYWORDS:
        for ctype, label in [(3, "实时"), (1, "综合")]:
            page = 1
            while page <= MAX_PAGES:
                try:
                    js = fetch_search_page(sess, keyword, ctype, page)
                except Exception as e:
                    print(f"[{label}] p{page} err: {e}")
                    break
                mblogs = extract_mblogs(js)
                if not mblogs:
                    break
                stop = False
                for mb in mblogs:
                    mid = str(mb.get("id") or mb.get("mid") or "")
                    if not mid or mid in seen:
                        continue
                    seen.add(mid)
                    created = parse_weibo_time(mb.get("created_at", ""))
                    item = {
                        "platform": "weibo",
                        "id": mid,
                        "bid": mb.get("bid", ""),
                        "url": f"https://m.weibo.cn/detail/{mid}",
                        "author": (mb.get("user") or {}).get("screen_name", ""),
                        "author_followers": (mb.get("user") or {}).get("followers_count", ""),
                        "time_raw": mb.get("created_at", ""),
                        "time": created.strftime("%Y-%m-%d %H:%M") if created else "",
                        "text": strip_html(mb.get("text", "")),
                        "isLongText": mb.get("isLongText", 0),
                        "source": mb.get("source", ""),
                        "likes": mb.get("attitudes_count", 0),
                        "comments": mb.get("comments_count", 0),
                        "shares": mb.get("reposts_count", 0),
                        "pic_num": mb.get("pic_num", 0),
                        "search_type": label,
                    }
                    # 人物关键词消歧：同名人条目丢弃
                    if is_person_kw(keyword) and not person_hit(keyword, item["text"]):
                        continue
                    all_items.append(item)
                    # 窗口判定：早于窗口起点太多则停止翻页
                    if created and not in_window(created):
                        stop = True
                print(f"[{label}] p{page}: +{len(mblogs)} (total {len(all_items)})")
                if stop or len(mblogs) < 5:
                    break
                page += 1
                time.sleep(1.5 + random.random() * 1.5)

    # 长文补全
    for it in all_items:
        if it.get("isLongText") and not it["text"]:
            it["text"] = fetch_long_text(sess, it["id"])
            time.sleep(0.8)

    # 窗口过滤
    windowed = [it for it in all_items
                if not it["time"] or in_window(parse_weibo_time(it["time_raw"]) or it_time_fallback(it))]
    windowed = [it for it in all_items if keep_by_time(it)]

    # 评论采集：互动量最高的若干条
    win_sorted = sorted(windowed, key=lambda x: (x["comments"] or 0), reverse=True)
    comments_map = {}
    for it in win_sorted[:COMMENTS_TOP_N]:
        if (it["comments"] or 0) > 0:
            comments_map[it["id"]] = fetch_comments(sess, it["id"])
            time.sleep(1.0 + random.random())

    save_json("weibo_raw.json", {"items": windowed, "comments": comments_map})
    rows = []
    for it in windowed:
        rows.append({
            "platform": "weibo", "id": it["id"], "url": it["url"],
            "author": it["author"], "time": it["time"] or it["time_raw"],
            "title_or_text": (it["text"] or "")[:500],
            "likes": it["likes"], "comments": it["comments"], "shares": it["shares"],
            "collects": "", "topic_hint": "",
        })
    write_items_csv("weibo", rows)
    print(f"DONE weibo: {len(windowed)} items, comments for {len(comments_map)}")


def it_time_fallback(it):
    from common import parse_weibo_time
    return parse_weibo_time(it.get("time_raw", ""))


def keep_by_time(it):
    from common import parse_weibo_time, in_window
    dt = parse_weibo_time(it.get("time_raw", "")) or parse_weibo_time(it.get("time", ""))
    if dt is None:
        return True  # 无法判定时保留，人工复核
    return in_window(dt)


if __name__ == "__main__":
    main()
