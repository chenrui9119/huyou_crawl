# -*- coding: utf-8 -*-
"""抖音采集：DouYin_Spider 搜索接口，关键词「XX大学」，一周内。
用法: python collect_douyin.py
输出: data/douyin_raw.json, data/douyin_items.csv
"""
import argparse
import tempfile
import shutil
from pathlib import Path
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

from common import (load_cookie, cookie_header, DATA, write_items_csv,
                    is_person_kw, person_hit)  # noqa: E402

from xhs_quality import dump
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


class CollectionError(Exception):
    """Only fixed diagnostic codes, never response bodies or cookies."""


def checked_rows(response, field):
    if not isinstance(response, dict):
        raise CollectionError("invalid_response")
    nil = response.get("search_nil_info") or {}
    if (response.get("verify_check") or "verify_check" in str(nil)
            or "验证" in str(response.get("status_msg", ""))):
        raise CollectionError("verify_check")
    if response.get("status_code", 0) not in (0, "0"):
        raise CollectionError("api_error")
    if nil:
        raise CollectionError("search_nil_info")
    rows = response.get(field)
    if not isinstance(rows, list) or (not rows and response.get("has_more")):
        raise CollectionError("invalid_" + field)
    return rows


def fetch_comments_bounded(auth, url, max_pages=3):
    comments, cursor = [], "0"
    for _ in range(max_pages):
        r = DouyinAPI.get_work_out_comment(auth, url, cursor)
        batch = checked_rows(r, "comments")
        if not batch and not comments:
            raise CollectionError("empty_comments")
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


def collect(window, quality, works, comments_map):
    cookie = cookie_header(load_cookie("douyin"))
    auth = DouyinAuth.open(cookie, login_type="cookie", bootstrap_creator=False)
    print("auth ok, msToken:", bool(auth.msToken))

    seen = set()
    for kw in KEYWORDS:
      for sort_type, label in [("0", "综合"), ("2", "最新")]:
        offset, n = "0", 0
        while n < PER_SORT:
            quality.update(stage="search", keyword=kw, sort=label, offset=offset)
            res = DouyinAPI.search_general_work(auth, kw, sort_type, "7", offset)
            data = checked_rows(res, "data")
            if not data and offset == "0":
                raise CollectionError("empty_first_page")
            if data and not any(row.get("aweme_info") for row in data):
                raise CollectionError("no_works")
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
    if not works:
        raise CollectionError("no_matches")
    quality.update(stage="comments")
    top = sorted([w for w in works if (w["comments"] or 0) > 0],
                 key=lambda x: x["comments"], reverse=True)[:COMMENT_TOP_N]
    for w in top:
        comments_map[w["id"]] = fetch_comments_bounded(auth, w["url"])
        time.sleep(1.5 + random.random())

    quality.update(stage="publish")
    rows = [{
        "platform": "douyin", "id": w["id"], "url": w["url"],
        "author": w["author"], "time": w["time"],
        "title_or_text": w["title_or_text"][:500],
        "likes": w["likes"], "comments": w["comments"],
        "shares": w["shares"], "collects": w["collects"], "topic_hint": "",
    } for w in works]
    return rows


def publish(folder, payload, rows, quality):
    # Stage both outputs before replacing either. Publish the success marker last.
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage = Path(tmp)
        raw, csv = "douyin_raw.json", "douyin_items.csv"
        dump(stage / raw, payload)
        write_items_csv("douyin", rows, path=stage / csv)
        (stage / csv).chmod(0o600)
        for name in (raw, csv):
            if (folder / name).exists():
                shutil.copy2(folder / name, stage / (name + ".old"))
        replaced = []
        try:
            for name in (raw, csv):
                os.replace(stage / name, folder / name)
                replaced.append(name)
            dump(folder / "douyin_quality.json", dict(quality, status="ok"))
        except BaseException:
            for name in reversed(replaced):
                backup = stage / (name + ".old")
                if backup.exists():
                    os.replace(backup, folder / name)
                else:
                    (folder / name).unlink(missing_ok=True)
            raise


def main(window=None):
    folder = Path(DATA)
    marker = folder / "douyin_quality.json"
    quality = dict(started=datetime.now(CST).isoformat(), status="running", stage="login")
    dump(marker, quality)
    works, comments = [], {}
    payload = dict(started=quality["started"], items=works, comments=comments)
    try:
        rows = collect(window, quality, works, comments)
        quality.update(count=len(works), finished=datetime.now(CST).isoformat())
        publish(folder, payload, rows, quality)
    except (Exception, SystemExit) as exc:
        reason = str(exc) if isinstance(exc, CollectionError) else type(exc).__name__
        if "验证" in str(exc):
            reason = "verify_check"
        quality.update(status="partial" if works else "failed", reason=reason,
                       count=len(works), finished=datetime.now(CST).isoformat())
        dump(marker, quality)
        if works:
            dump(folder / "douyin_partial.json", dict(payload, quality=quality))
        print("抖音采集未完成，保留上次快照", quality)
        return 2
    print(f"DONE douyin: {len(works)} items, comments for {len(comments)}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="抖音近一周搜索，按发布时间筛选")
    add_options(parser)
    raise SystemExit(main(parse_window(parser).window))
