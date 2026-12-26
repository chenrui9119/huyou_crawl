# -*- coding: utf-8 -*-
"""微博采集 v2：s.weibo.com 桌面搜索（服务端渲染 HTML），支持时间范围过滤。
用法: python collect_weibo2.py
输出: data/weibo2_raw.json（覆盖 v1 结果）
"""
import argparse
from datetime import datetime
import html as htmllib
import json
import os
import re
import sys
import time
import random
import urllib.parse
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_cookie, cookie_header, strip_html, save_json  # noqa: E402
from report_window import CST, add_options, parse_window, weibo_stamp
from common import is_person_kw, person_hit  # noqa: E402

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36")
KEYWORDS = [k.strip() for k in os.environ.get("YUQING_KEYWORDS", "XX大学").split(",") if k.strip()]
MAX_PAGES = 6

SESS = requests.Session()
SESS.proxies = {"http": "http://127.0.0.1:7890", "https": "http://127.0.0.1:7890"}
SESS.headers.update({"User-Agent": UA,
                     "Accept-Language": "zh-CN,zh;q=0.9"})


def get(url, referer="https://s.weibo.com/"):
    r = SESS.get(url, headers={"Referer": referer}, timeout=20)
    r.raise_for_status()
    return r.text


def parse_cards(page_html):
    """解析搜索结果页的微博卡片。"""
    items = []
    # 以 feed_list_item 卡片为分界
    parts = re.split(r'<div class="card-wrap" action-type="feed_list_item"', page_html)
    for seg in parts[1:]:
        seg = seg[:20000]  # 单卡截断，防跨卡污染
        # mid：分割点后面紧跟 mid="..."
        mid = None
        mid_m = re.match(r'\s*mid="(\d+)"', seg)
        if mid_m:
            mid = mid_m.group(1)
        # 作者：class="name" 的 nick-name 属性
        author = ""
        a_m = re.search(r'<a[^>]*class="name"[^>]*nick-name="([^"]+)"', seg)
        if not a_m:
            a_m = re.search(r'nick-name="([^"]+)"', seg)
        if a_m:
            author = htmllib.unescape(a_m.group(1)).strip()
        # 正文：<p class="txt" node-type="feed_list_content">
        text = ""
        t_m = re.search(r'<p class="txt"[^>]*>(.*?)</p>', seg, re.S)
        if t_m:
            text = strip_html(t_m.group(1))
        # 时间：<div class="from" > <a ...> 12月05日 08:05 </a>
        tm = ""
        f_m = re.search(r'<div class="from"\s*>\s*<a[^>]*>\s*([^<]{2,40}?)\s*</a>', seg, re.S)
        if f_m:
            tm = f_m.group(1).strip()
        # 互动数：card-act 工具栏
        def _num(pat):
            c_m = re.search(pat, seg, re.S)
            if not c_m:
                return 0
            v = c_m.group(1)
            return int(float(v.rstrip("万")) * 10000) if "万" in v else int(v)
        counts = {
            "reposts": _num(r'action-type="feed_list_forward"[^>]*>.*?</span>\s*([\d\.]+万?)\s*</a>'),
            "comments": _num(r'action-type="feed_list_comment"[^>]*>.*?</span>\s*([\d\.]+万?)\s*</a>'),
            "likes": _num(r'action-type="feed_list_like"[^>]*>.*?</span>\s*([\d\.]+万?)\s*</a>'),
        }
        if not mid and not text:
            continue
        items.append({
            "platform": "weibo", "id": mid or "", 
            "url": f"https://m.weibo.cn/detail/{mid}" if mid else "",
            "author": author, "time_raw": tm, "text": text[:1000],
            "comments": counts.get("comments", 0),
            "reposts": counts.get("reposts", 0),
            "likes": counts.get("likes", 0),
        })
    return items


def fetch_full_text(mid):
    """m.weibo.cn 详情接口取全文/长文。"""
    try:
        u = f"https://m.weibo.cn/statuses/extend?id={mid}"
        r = SESS.get(u, headers={"Referer": f"https://m.weibo.cn/detail/{mid}"}, timeout=15)
        d = r.json()
        return ((d.get("data") or {}).get("longTextContent") or "").strip()
    except Exception:
        return ""


def fetch_hotflow_comments(mid, limit=40):
    try:
        u = (f"https://m.weibo.cn/comments/hotflow?id={mid}&mid={mid}"
             f"&max_id=0&max_id_type=0")
        r = SESS.get(u, headers={"Referer": f"https://m.weibo.cn/detail/{mid}"}, timeout=15)
        d = r.json()
        out = []
        for c in (d.get("data") or {}).get("data") or []:
            out.append({"text": strip_html(c.get("text", "")),
                        "user": (c.get("user") or {}).get("screen_name", ""),
                        "likes": c.get("like_count", 0),
                        "created_at": c.get("created_at", "")})
            if len(out) >= limit:
                break
        return out
    except Exception:
        return []


def fetch_hot_queries(kw):
    """微博相关热搜/联想词（舆情信号）。"""
    try:
        u = ("https://weibo.com/ajax/side/search?q=" + urllib.parse.quote(kw))
        r = SESS.get(u, headers={"Referer": "https://weibo.com/search"}, timeout=15)
        d = r.json()
        return [x.get("suggestion") for x in (d.get("data") or {}).get("hotquery", [])][:20]
    except Exception:
        return []


def main():
    parser = argparse.ArgumentParser(description="微博桌面搜索")
    add_options(parser)
    window = parse_window(parser).window
    start, end = window.start.date(), window.end.date()
    SESS.headers["Cookie"] = cookie_header(load_cookie("weibo"))
    unknown = 0
    all_items, seen = [], set()
    filtered = 0
    for kw in KEYWORDS:
        for page in range(1, MAX_PAGES + 1):
            u = ("https://s.weibo.com/weibo?q=" + urllib.parse.quote(kw)
                 + f"&timescope=custom:{start}:{end}&page={page}")
            try:
                html = get(u)
            except Exception as e:
                print(f"[{kw}] p{page} err: {e}")
                break
            cards = parse_cards(html)
            new = 0
            unseen = False
            now = datetime.now(CST)
            for c in cards:
                key = c["id"] or c["text"][:40]
                if key in seen:
                    continue
                seen.add(key)
                unseen = True
                stamp = weibo_stamp(c["time_raw"], now)
                if stamp is None:
                    unknown += 1
                    continue
                if not window.contains(stamp):
                    continue
                c["keyword"] = kw
                # 人物关键词消歧：同名人条目丢弃
                if is_person_kw(kw) and not person_hit(kw, c["text"]):
                    filtered += 1
                    continue
                all_items.append(c)
                new += 1
            print(f"[{kw}] p{page}: +{new} (total {len(all_items)})")
            if not unseen:
                break
            time.sleep(1.5 + random.random())

    # 全文补全（截断的卡片）
    for it in all_items:
        if it["text"].endswith("...全文") or it["text"].endswith("全文") or len(it["text"]) > 480:
            ft = fetch_full_text(it["id"])
            if ft:
                it["text"] = ft
            time.sleep(0.8)

    # 热帖评论
    comments = {}
    top = sorted([it for it in all_items if it["id"] and it["comments"] > 0],
                 key=lambda x: x["comments"], reverse=True)[:25]
    for it in top:
        cs = fetch_hotflow_comments(it["id"])
        if cs:
            comments[it["id"]] = cs
        time.sleep(1.0 + random.random())

    hot = {kw: fetch_hot_queries(kw) for kw in KEYWORDS}
    save_json("weibo2_raw.json", {"items": all_items, "comments": comments,
                                  "hot_queries": hot})
    print(f"DONE weibo2: {len(all_items)} items, comments {len(comments)}, "
          f"hot_queries {sum(len(v) for v in hot.values())}, "
          f"person-filtered {filtered}, unknown-time {unknown}")


if __name__ == "__main__":
    main()
