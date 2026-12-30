# -*- coding: utf-8 -*-
"""把三平台原始数据汇成可读摘要，供撰写简报。"""
import json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
out = []
os.makedirs("data", exist_ok=True)


def read_data(name, fallback):
    try:
        with open(f"data/{name}.json", encoding="utf-8") as stream:
            return json.load(stream)
    except (OSError, ValueError):
        out.append(f"⚠ {name} 数据不可用，请勿按零条统计")
        return fallback

# 微博
d = read_data("weibo2_raw", {"items": [], "missing": True})
if not d.get("missing"):
    out.append(f"# 微博 {len(d['items'])} 条\n")
out.append("## 热搜联想词")
for k, v in d.get("hot_queries", {}).items():
    out.append(f"- {k}: {v}")
out.append("\n## 全部博文（按互动排序）")
items = sorted(d["items"], key=lambda x: -(x["comments"] + x["reposts"] * 2 + x["likes"]))
for it in items:
    out.append(f"\n[{it['time_raw']}] @{it['author']} (关键词:{it.get('keyword','')}) 转{it['reposts']} 评{it['comments']} 赞{it['likes']}\n{it['text'][:400]}")
out.append("\n## 评论")
for mid, cs in d.get("comments", {}).items():
    post = next((x for x in d["items"] if x["id"] == mid), None)
    out.append(f"\n### 博文 {mid}: {(post['text'][:80] if post else '?')}")
    for c in cs[:15]:
        out.append(f"  - [{c.get('likes')}赞] {c.get('user','')}: {c.get('text','')[:120]}")
# 抖音
unavailable = {"items": [], "missing": True}
dy = unavailable
if os.path.exists("data/douyin_quality.json"):
    state = read_data("douyin_quality", {})
    if isinstance(state, dict) and state.get("status") == "ok" and state.get("started"):
        snapshot = read_data("douyin_raw", unavailable)
        if snapshot.get("started") == state["started"]:
            dy = snapshot
    if dy is unavailable:
        out.append("⚠ 抖音本次未完成或快照不符，不引用旧快照，请勿按零条统计")
else:
    dy = read_data("douyin_raw", unavailable)
if not dy.get("missing"):
    out.append(f"\n\n# 抖音 {len(dy['items'])} 条")
for it in sorted(dy["items"], key=lambda x: -x["likes"]):
    out.append(f"\n[{it['time']}] {it['author']}: {it['title_or_text'][:200]}\n  赞{it['likes']} 评{it['comments']} 藏{it['collects']} 转{it['shares']}\n  URL: {it.get('url','')}")
for mid, cs in dy.get("comments", {}).items():
    post = next((x for x in dy["items"] if x["id"] == mid), None)
    out.append(f"\n### 视频 {mid}: {(post['title_or_text'][:60] if post else '?')}")
    for c in cs[:12]:
        out.append(f"  - [{c.get('likes')}赞] {c.get('user','')}: {c.get('text','')[:100]}")
# 小红书
browser = "--browser-page" in sys.argv
prefix = "browser_check/" if browser else ""
hybrid = "--hybrid-end" in sys.argv
if hybrid:
    from report_window import local_date
    end = local_date(sys.argv[sys.argv.index("--hybrid-end")+1])
    prefix = end.strftime("hybrid/%G-W%V/")
quality = read_data(prefix + "xhs_quality", {"status": "invalid"})
if hybrid and (quality.get("source") != "hybrid" or quality.get("end") != end.isoformat()):
    quality = {"status":"invalid"}
if browser and (quality.get("source") != "browser" or quality.get("filter") != "week"):
    quality = {"status": "invalid"}
if quality and quality.get("status") != "ok" and not (hybrid and quality.get("status")=="partial"):
    out.append(f"\n# 小红书 本次未完成（{quality.get('status')}），不引用旧快照")
else:
    xh = read_data(prefix + "xhs_raw", {"items": [], "missing": True})
    if xh.get("quality", {}).get("started") != quality.get("started"):
        out.append("⚠ 小红书快照与本次任务不符，已排除")
        xh = {"items": [], "missing": True}
    confirmed = [it for it in xh["items"] if it.get("time_status") == "confirmed"]
    if not xh.get("missing"):
        out.append(f"\n# 小红书 窗口内确认 {len(confirmed)} 条，时间待核 {len(xh['items']) - len(confirmed)} 条")
    if hybrid:
        out.append(f"360 + AE {quality['status']}，仅为样本，未核时间不得计入本期。")
    elif browser:
        out.append("前台卡片样本，未采集评论、收藏及作者信息，缺失值不作零统计。")
    elif quality:
        out.append(f"采集于 {quality.get('started')}，评论仅为首屏样本，缓存复用 {quality.get('cached', 0)} 篇")
    for it in sorted(xh["items"], key=lambda x: -(x["likes"] + x.get("comments",0))):
        label = it["time_raw"] if it.get("time_status") == "confirmed" else "时间待核"
        url = it.get("url", "").split("?")[0]
        if hybrid:
            out.append(f"\n[{label}] {it['title']} | 赞{it['likes']} 评{it.get('comments','未知')} | {url}\n{it.get('desc','')[:400]}")
            for c in xh.get("comments",{}).get(it["id"],[])[:15]:
                out.append("  - "+c['text'][:150])
            continue
        if browser:
            out.append(f"\n[{label}] {it['title']} | 赞{it['likes']}\n  URL: {url}")
            continue
        out.append(f"\n[{label}] {it['title']} | {it['author']} | 赞{it['likes']} 评{it['comments']} 藏{it['collects']}\n  {it.get('desc','')[:200]}\n  URL: {url}")
        for c in xh.get("comments", {}).get(it["id"], [])[:15]:
            out.append(f"  - [{c.get('likes')}赞] {c.get('user','')}: {c.get('text','')[:100]}")
# 狐友（存在才读）
import os.path as _osp
if _osp.exists("data/huyou_raw.json"):
    hy = read_data("huyou_raw", {"feed_count": "未知", "circle": {}, "feeds": []})
    out.append(f"\n\n# 狐友 {hy['feed_count']} 条（圈子：{hy['circle'].get('name')}）")
    out.append(f"采集时间：{hy.get('fetched_at','')}")
    exposures = [it["exposure_count"] for it in hy["feeds"] if it.get("exposure_count") is not None]
    if exposures:
        out.append(f"帖子累计曝光 {sum(exposures):,} 次（{len(exposures)} 帖，非去重阅读人数）")
    fs = sorted(hy["feeds"], key=lambda x: -(x.get("comment_count") or 0))
    out.append("\n## 按互动排序的帖子")
    for it in fs[:60]:
        out.append(f"\n[{it.get('published_at','')}] @{it.get('author','')} 曝光{it.get('exposure_count') if it.get('exposure_count') is not None else '未知'} 评{it.get('comment_count',0)} 转{it.get('repost_count',0)}\n{(it.get('text') or '')[:400]}")
    out.append("\n## 高评论帖的评论")
    shown = 0
    for it in fs:
        rows = hy.get("comments", {}).get(it["feed_id"]) or []
        if not rows:
            continue
        out.append(f"\n### {(it.get('text') or '')[:80]}")
        for c in rows[:15]:
            out.append(f"  - [{c.get('like_count',0)}赞{(' ' + c['region']) if c.get('region') else ''}] {c.get('author','')}: {(c.get('text') or '')[:120]}")
        shown += 1
        if shown >= 20:
            break
open("data/digest.md", "w").write("\n".join(out))
print("digest written:", len("\n".join(out)), "chars")
