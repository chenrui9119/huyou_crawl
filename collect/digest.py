# -*- coding: utf-8 -*-
"""把三平台原始数据汇成可读摘要，供撰写简报。"""
import json, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
out = []
# 微博
d = json.load(open("data/weibo2_raw.json"))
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
dy = json.load(open("data/douyin_raw.json"))
out.append(f"\n\n# 抖音 {len(dy['items'])} 条")
for it in sorted(dy["items"], key=lambda x: -x["likes"]):
    out.append(f"\n[{it['time']}] {it['author']}: {it['title_or_text'][:200]}\n  赞{it['likes']} 评{it['comments']} 藏{it['collects']} 转{it['shares']}\n  URL: {it.get('url','')}")
for mid, cs in dy.get("comments", {}).items():
    post = next((x for x in dy["items"] if x["id"] == mid), None)
    out.append(f"\n### 视频 {mid}: {(post['title_or_text'][:60] if post else '?')}")
    for c in cs[:12]:
        out.append(f"  - [{c.get('likes')}赞] {c.get('user','')}: {c.get('text','')[:100]}")
# 小红书
xh = json.load(open("data/xhs_raw.json"))
out.append(f"\n\n# 小红书 {len(xh['items'])} 条")
for it in sorted(xh["items"], key=lambda x: -(x["likes"] + x["comments"])):
    out.append(f"\n[{it['time_raw']}] {it['title']} | {it['author']} | 赞{it['likes']} 评{it['comments']} 藏{it['collects']}\n  {it.get('title_or_text', it.get('desc',''))[:200]}\n  URL: {it.get('url','')}")
for nid, cs in (xh.get("comments") or {}).items():
    note = next((x for x in xh["items"] if x["id"] == nid), None)
    out.append(f"\n### 笔记 {nid}: {note['title'] if note else '?'}")
    for c in cs[:15]:
        out.append(f"  - [{c.get('likes')}赞] {c.get('user','')}: {c.get('text','')[:100]}")
# 狐友（存在才读）
import os.path as _osp
if _osp.exists("data/huyou_raw.json"):
    hy = json.load(open("data/huyou_raw.json"))
    out.append(f"\n\n# 狐友 {hy['feed_count']} 条（圈子：{hy['circle'].get('name')}）")
    out.append(f"采集时间：{hy.get('fetched_at','')}")
    fs = sorted(hy["feeds"], key=lambda x: -(x.get("comment_count") or 0))
    out.append("\n## 按互动排序的帖子")
    for it in fs[:60]:
        out.append(f"\n[{it.get('published_at','')}] @{it.get('author','')} 评{it.get('comment_count',0)} 转{it.get('repost_count',0)}\n{(it.get('text') or '')[:400]}")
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
