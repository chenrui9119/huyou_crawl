# -*- coding: utf-8 -*-
"""小红书采集：Spider_XHS PC 搜索接口，关键词「XX大学」，一周内(note_time=2)。
用法: python collect_xhs.py
输出: data/xhs_raw.json, data/xhs_items.csv
"""
import os
import argparse
from contextlib import closing
from pathlib import Path
import sys
import time
import random
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.join(BASE, "repos", "Spider_XHS")
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


from common import (load_cookie, cookie_header, write_items_csv, DATA,
                    is_person_kw, person_hit)  # noqa: E402

from xhs_session import Checkpoint, check_page, notify
from report_window import CST, add_options, parse_window
from xhs_quality import card_status, Cache, dump, publish, reason, sample, timestamp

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
         or "")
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


def client():
    os.chdir(REPO)
    from xhs_utils.xhs_auth import XHSPcAuth
    from apis.xhs_pc_apis import XHS_Apis
    return XHS_Apis(XHSPcAuth.from_cookie(cookie_header(load_cookie("xhs"))))


def run(window, folder, factory, limit, *, resume=False, browser=False):
    quality = folder / "xhs_quality.json"
    q = dict(source="browser" if browser else "api", resumed=resume, reused_searches=0, reused_comments=0, status="running", stage="login", started=datetime.now(CST).isoformat(),
             start=window.start.isoformat(), end=window.end.isoformat(),
             keywords=len(KEYWORDS), searched=0, found=0, duplicates=0, outside=0,
             unknown_time=0, confirmed=0, planned=0, sampled=0, cached=0, empty=0, failed=0)
    dump(quality, q)
    items, seen, comments, raw = [], set(), {}, []
    result = dict(items=items, comments=comments, raw_notes=raw, quality=q)
    try:
        if browser:
            q["filter"] = "week"
        q["stage"] = "checkpoint"
        checkpoint = Checkpoint(folder / "xhs_checkpoint.json",
                                [q["source"], q.get("filter"), q["start"], q["end"], KEYWORDS, limit], resume)
        done = checkpoint.data
        if not resume:
            checkpoint.save()
        q["stage"] = "login"
        if not browser:
            if factory is client:
                for kw in KEYWORDS:
                    check_page(kw)
            api = factory()
            api.bootstrap()
        q["stage"] = "search"
        for index, kw in enumerate(KEYWORDS):
            if index < len(done["searches"]):
                notes = done["searches"][index]
                q["reused_searches"] += 1
            else:
                if browser:
                    notes = check_page(kw, required=True)["cards"]
                    observed = datetime.now(CST).isoformat()
                    for row in notes:
                        row["observed"] = observed
                else:
                    ok, msg, notes = api.search_some_note(kw, require_num=40, sort_type_choice=0, note_time=2)
                    if not ok or (not notes and reason(msg) != "failed"):
                        raise RuntimeError(msg)
                    if not notes and factory is client:
                        check_page(kw)
                if notes:
                    done["searches"].append(notes)
                    checkpoint.save()
                elif len(KEYWORDS) > 1:
                    raise RuntimeError("empty keyword result")
            q["searched"] += 1
            raw.extend(notes)
            q["found"] += len(notes)
            for note in notes:
                it = norm_note(note)
                nid = it["id"]
                if not nid or (is_person_kw(kw) and not person_hit(kw, it["title"])):
                    continue
                if nid in seen:
                    q["duplicates"] += 1
                    continue
                seen.add(nid)
                stamp = timestamp(it["time_raw"])
                status = "unknown"
                if stamp:
                    status = "confirmed" if window.contains(stamp) else "outside"
                elif browser:
                    status = card_status(it["time_raw"], datetime.fromisoformat(note["observed"]), window)
                if status == "outside":
                    q["outside"] += 1
                    continue
                q["confirmed" if status == "confirmed" else "unknown_time"] += 1
                it.update(keyword=kw, time_status=status,
                          url=f"https://www.xiaohongshu.com/explore/{nid}")
                if it["xsec_token"]:
                    it["url"] += f"?xsec_token={it['xsec_token']}&xsec_source=pc_search"
                items.append(it)
        if not items:
            q["status"] = "no_candidates"
        else:
            q["stage"] = "comments"
            top = sorted((it for it in items if it["comments"] and it["xsec_token"]),
                         key=lambda it: -it["comments"])[:limit]
            q["planned"] = len(top)
            with closing(Cache(folder / "xhs_samples.sqlite")) as cache:
                for it in top:
                    if it["id"] in done["comments"]:
                        comments[it["id"]] = done["comments"][it["id"]]
                        q["reused_comments"] += 1
                        continue
                    rows = cache.read(it)
                    if rows is None:
                        try:
                            rows = sample(api, it)
                        except Exception:
                            q["failed"] += 1
                            raise
                        cache.store(it, rows)
                        q["sampled" if rows else "empty"] += 1
                        time.sleep(1.5 + random.random())
                    else:
                        q["cached"] += 1
                    comments[it["id"]] = rows
                    done["comments"][it["id"]] = rows
                    checkpoint.save()
            q["stage"] = "save"
            q["status"] = "ok"
            records = [dict(platform="xiaohongshu", id=i["id"], url=i["url"].split("?")[0], author=i["author"],
                            time=i["time_raw"], title_or_text=i["title"][:500], likes=i["likes"],
                            comments=i["comments"], shares=i["shares"], collects=i["collects"],
                            topic_hint=i["type"]) for i in items]
            publish(folder / "xhs_items.csv", lambda path: write_items_csv("xhs", records, path))
            dump(folder / "xhs_raw.json", result)
    except (Exception, SystemExit) as exc:
        q.update(status="partial" if items else "failed", reason="checkpoint" if q["stage"] == "checkpoint" else reason(exc))
        if q["reason"] == "permission_denied":
            q["action"] = "平台拒绝访问，停止本轮。请通过平台官方渠道核实权限，无需重复扫码。"
            print(q["action"])
    if q["status"] != "ok" and items:
        dump(folder / "xhs_partial.json", result)
    q["finished"] = datetime.now(CST).isoformat()
    dump(quality, q)
    if q["status"] in ("ok", "no_candidates"):
        checkpoint.path.unlink(missing_ok=True)
    if q["status"] == "ok":
        (folder / "xhs_alert.json").unlink(missing_ok=True)
    elif factory is client:
        notify(folder, q)
    print("小红书采集", q)
    return 0 if q["status"] == "ok" else 2


def main():
    parser = argparse.ArgumentParser(description="小红书候选采集（搜索范围为平台近一周）")
    add_options(parser)
    parser.add_argument("--comment-top", type=int, default=COMMENT_TOP_N, choices=range(16))
    parser.add_argument("--resume", action="store_true", help="使用相同参数恢复24小时内的进度")
    parser.add_argument("--browser-page", action="store_true", help="仅检查已打开的搜索页，结果单独保存")
    args = parse_window(parser)
    folder = Path(DATA)
    if args.browser_page:
        folder = folder / "browser_check"
    return run(args.window, folder, client, 0 if args.browser_page else args.comment_top,
               resume=args.resume, browser=args.browser_page)


if __name__ == "__main__":
    sys.exit(main())
