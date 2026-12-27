#!/usr/bin/env python3
"""狐友圈子采集：帖子 + 评论 + 楼中楼回复。

狐友是搜狐的校园社区（hy.sns.sohu.com）。读取层复用 fishOfOUC/huyou-mcp（MIT）
的签名/会话实现（vendored 在 collect/huyou_lib/），本脚本负责：
解析目标圈子 -> 倒序翻页拉帖子 -> 逐帖拉评论与楼中楼 -> 落盘 JSON/CSV。

用法：
  python collect/collect_huyou.py --circle 学校名 --days 7   # 最近7天
  python collect/collect_huyou.py --circle 学校名             # 全量（拉到最早一帖）
  python collect/collect_huyou.py --circle 学校名 --max-pages 3   # 调试：只翻3页
  python collect/collect_huyou.py --circle 学校名 --no-comments   # 只采帖子

评论默认含楼中楼：列表接口自带一层回复，另有回复的评论会通过
/v8/comment/replylist 完整翻页抓取（--reply-max-pages 控制深度）。

cookie：cookies/huyou.json（读接口匿名即可用，登录态可看匿名帖/更全数据；
过期后从已登录浏览器重新导出，见 README「狐友 cookie」一节）。
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from report_window import add_options, parse_window
from huyou_lib import HuyouAPI, HuyouError, HuyouSession  # noqa: E402


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="狐友圈子采集：帖子+评论+楼中楼")
    p.add_argument("--circle", default=None, help="圈子名（一般为学校名，如 --circle 某某大学）")
    p.add_argument("--circle-id", default=None, help="直接指定 circle_id（跳过搜索）")
    add_options(p)
    p.add_argument("--max-pages", type=int, default=0, help="帖子最多翻多少页（0=不限，调试用）")
    p.add_argument("--no-comments", action="store_true", help="不采评论")
    p.add_argument("--comment-max-pages", type=int, default=5, help="每帖评论最多翻几页（每页20条）")
    p.add_argument("--reply-max-pages", type=int, default=3, help="每条有回复的评论，楼中楼最多翻几页")
    p.add_argument("--sleep", type=float, default=1.0, help="请求间隔秒数")
    p.add_argument("--workers", type=int, default=3, help="评论阶段并发数")
    p.add_argument("--cookie", default=str(ROOT / "cookies" / "huyou.json"))
    p.add_argument("--out-dir", default=str(ROOT / "data"))
    return parse_window(p, allow_full=True)


def fetch_feeds(api: HuyouAPI, circle_id: str, args) -> list[dict]:
    """倒序翻页拉帖子，按分数游标推进；支持按天数截止。"""
    window = args.window
    unknown = 0
    feeds: dict[str, dict] = {}
    cursor = 0
    page_no = 0
    while True:
        page_no += 1
        for attempt in range(3):
            try:
                page = api.feeds(circle_id, sort="new", count=20, cursor=cursor)
                break
            except HuyouError as e:
                log(f"  第{page_no}页失败({e})，重试 {attempt + 1}/2")
                time.sleep(3)
        else:
            log("  连续失败，停止翻页（保留已采数据）")
            break

        new_cnt = 0
        regular_times = []
        for f in page.items:
            if window:
                if not f.published_at:
                    unknown += 1
                    continue
                stamp = datetime.fromisoformat(f.published_at)
                if not f.is_top:
                    regular_times.append(stamp)
                if not window.contains(stamp):
                    continue
            if f.feed_id not in feeds:
                feeds[f.feed_id] = asdict(f)
                new_cnt += 1
        log(f"  第{page_no}页：{len(page.items)}条（新增{new_cnt}），累计{len(feeds)}，hasMore={page.has_more}")

        stop_early = window and regular_times and max(regular_times) < window.start
        if stop_early or not page.items or not page.has_more:
            break
        if page.next_cursor is None or page.next_cursor == cursor:
            break
        cursor = page.next_cursor
        if args.max_pages and page_no >= args.max_pages:
            break
        time.sleep(args.sleep)

    if unknown:
        log(f"跳过 {unknown} 条缺少有效时间的帖子")
    return list(feeds.values())


def fetch_comments(api: HuyouAPI, feeds: list[dict], args) -> dict[str, list[dict]]:
    """逐帖拉评论；有回复的评论再走 replylist 完整翻页（楼中楼全量）。

    帖与帖之间并发（--workers），单帖内部串行保证翻页顺序；失败自动重试3次。
    """
    import threading
    from concurrent.futures import ThreadPoolExecutor, as_completed

    todo = [f for f in feeds if not args.no_comments and (f.get("comment_count") or 0) > 0]
    log(f"评论采集：{len(todo)} 帖有评论（并发{args.workers}）")
    out: dict[str, list[dict]] = {}
    done = [0]
    lock = threading.Lock()

    def call(fn, *a, **kw):
        for att in range(3):
            try:
                return fn(*a, **kw)
            except HuyouError:
                if att == 2:
                    raise
                time.sleep(2.0 * (att + 1))

    def one(feed: dict) -> tuple[str, list[dict]]:
        fid = feed["feed_id"]
        rows: list[dict] = []
        seen: set[str] = set()          # 去重：list 内嵌回复与 replylist 可能重叠
        tops: list = []                 # 主楼评论，供楼中楼展开

        def emit(c, parent_id: str = "") -> None:
            row = _comment_row(fid, c, parent_id=parent_id)
            cid = row["comment_id"]
            if cid and cid in seen:
                return
            if cid:
                seen.add(cid)
            rows.append(row)

        cursor = 0
        for _page_no in range(1, args.comment_max_pages + 1):
            page = call(api.comments, fid, count=20, cursor=cursor, order="new")
            for c in page.items:
                tops.append(c)
                emit(c)
                for r in getattr(c, "replies", None) or []:
                    emit(r, parent_id=c.comment_id)
            if not page.has_more or page.next_cursor is None or page.next_cursor == cursor:
                break
            cursor = page.next_cursor

        # 楼中楼完整抓取：列表接口只带一层，回复数多的评论要单独翻页
        for c in tops:
            rc = getattr(c, "reply_count", 0) or 0
            if rc <= 0:
                continue
            cursor = 0
            for page_no in range(1, args.reply_max_pages + 1):
                page = call(api.replies, fid, c.comment_id, count=20, cursor=cursor)
                for r in page.items:
                    emit(r, parent_id=c.comment_id)
                if not page.has_more or page.next_cursor is None or page.next_cursor == cursor:
                    break
                if page_no * 20 >= rc:
                    break
                cursor = page.next_cursor
        return fid, rows

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = [pool.submit(one, f) for f in todo]
        for fu in as_completed(futs):
            try:
                fid, rows = fu.result()
            except HuyouError as e:
                log(f"  某帖评论抓取失败（已重试）：{e}")
                continue
            out[fid] = rows
            with lock:
                done[0] += 1
                if done[0] % 200 == 0 or done[0] == len(todo):
                    log(f"  评论进度 {done[0]}/{len(todo)}")
    return out


def _comment_row(feed_id: str, c, parent_id: str = "") -> dict:
    d = asdict(c) if hasattr(c, "__dataclass_fields__") else dict(c)
    replies = d.pop("replies", None) or []
    return {
        "feed_id": feed_id,
        "comment_id": d.get("comment_id", ""),
        "parent_id": parent_id,
        "author": d.get("author", ""),
        "text": d.get("text", ""),
        "created_at": d.get("created_at") or "",
        "like_count": d.get("like_count", 0),
        "reply_count": d.get("reply_count", 0),
        "anonymous": d.get("anonymous", False),
        "region": d.get("region") or "",
        "n_replies_inline": len(replies),
    }


def window_comments(comments, window):
    if not window:
        return comments

    def within(row):
        try:
            return window.contains(datetime.fromisoformat(row.get("created_at") or ""))
        except (ValueError, TypeError):
            return False

    return {fid: [row for row in rows if within(row)] for fid, rows in comments.items()}


def save(args, circle_info: dict, feeds: list[dict], comments: dict[str, list[dict]]) -> None:
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    raw = {
        "source": "huyou",
        "circle": circle_info,
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "feed_count": len(feeds),
        "commented_feed_count": sum(1 for v in comments.values() if v),
        "feeds": feeds,
        "comments": comments,
    }
    raw_path = out / "huyou_raw.json"
    raw_path.write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")

    items_path = out / "huyou_items.csv"
    with items_path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["feed_id", "published_at", "author", "anonymous", "text",
                    "pic_count", "comment_count", "repost_count", "exposure_count", "url"])
        for f in feeds:
            w.writerow([f["feed_id"], f.get("published_at") or "", f.get("author", ""),
                        f.get("anonymous", False), f.get("text", ""),
                        len(f.get("pics") or []), f.get("comment_count", 0),
                        f.get("repost_count", 0), f.get("exposure_count", 0), f.get("url", "")])

    cmts_path = out / "huyou_comments.csv"
    with cmts_path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["feed_id", "comment_id", "parent_id", "author", "text",
                    "created_at", "like_count", "region", "n_replies_inline"])
        for rows in comments.values():
            for c in rows:
                w.writerow([c["feed_id"], c["comment_id"], c["parent_id"], c["author"],
                            c["text"], c["created_at"], c["like_count"], c["region"],
                            c["n_replies_inline"]])
    log(f"已保存：{raw_path}（{len(feeds)}帖）、{items_path}、{cmts_path}")


def main() -> int:
    args = parse_args()

    session = HuyouSession(cookies_file=args.cookie, proxy="auto")
    api = HuyouAPI(session)

    if args.circle_id:
        circle_id = args.circle_id
        log(f"使用指定圈子 id：{circle_id}")
    else:
        if not args.circle:
            sys.exit("请指定 --circle <圈子名/学校名> 或 --circle-id <id>")
        log(f"搜索圈子：{args.circle}")
        cands = api.search_circles(args.circle, limit=20)
        for c in cands:
            log(f"  候选：{c.name} id={c.circle_id} 帖子数={c.feed_count} 用户数={c.user_count}")
        circle = api.resolve_school_circle(args.circle)
        if circle is None:
            log("未找到圈子")
            return 1
        circle_id = circle.circle_id
        log(f"选中：{circle.name}（{circle_id}，帖子数={circle.feed_count}）")

    log("开始拉帖子（倒序翻页）…")
    feeds = fetch_feeds(api, circle_id, args)
    feeds.sort(key=lambda f: f.get("published_at") or "", reverse=True)
    log(f"帖子共 {len(feeds)} 条")

    comments = window_comments(fetch_comments(api, feeds, args), args.window)
    total_c = sum(len(v) for v in comments.values())
    log(f"评论共 {total_c} 条")

    save(args, {"name": args.circle, "circle_id": circle_id}, feeds, comments)
    session.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
