# -*- coding: utf-8 -*-
"""公共工具：Cookie 解析、时间过滤、CSV 输出。"""
import csv
import json
import os
import re
import sys
from datetime import datetime, timedelta

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # yuqing/
DATA = os.path.join(BASE, "data")
COOKIES = os.path.join(BASE, "cookies")
PROXY = "http://127.0.0.1:7890"

# 采集窗口：近一周
NOW = datetime.now()
WINDOW_START = NOW.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=7)


def parse_proxy():
    return {"http": PROXY, "https": PROXY}


def load_cookie(platform: str) -> dict:
    """从 yuqing/cookies/<platform>.txt 读取 Cookie。
    支持三种格式：完整 Cookie 头(a=1; b=2)、JSON 字典、每行 name=value。"""
    path = os.path.join(COOKIES, f"{platform}.txt")
    if not os.path.exists(path):
        raise SystemExit(f"缺少 Cookie 文件: {path}")
    raw = open(path, encoding="utf-8").read().strip()
    if not raw or raw.startswith("你的"):
        raise SystemExit(f"Cookie 文件为空或未填写: {path}")
    # JSON 字典
    if raw.startswith("{"):
        d = json.loads(raw)
        return {str(k): str(v) for k, v in d.items()}
    # name=value 每行
    if "\n" in raw and "=" not in raw.split("\n")[0]:
        d = {}
        for line in raw.splitlines():
            line = line.strip()
            if "=" in line:
                k, v = line.split("=", 1)
                d[k.strip()] = v.strip()
        return d
    # 完整 Cookie 头（可能混有注释/多余空白）
    raw = re.sub(r"\s+", " ", raw)
    d = {}
    for part in raw.split(";"):
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            d[k.strip()] = v.strip()
    if not d:
        raise SystemExit(f"无法解析 Cookie: {path}")
    return d


def cookie_header(d: dict) -> str:
    return "; ".join(f"{k}={v}" for k, v in d.items())


def in_window(dt: datetime) -> bool:
    return dt >= WINDOW_START


def parse_weibo_time(s: str):
    """解析微博移动端时间：'12-15'、'Dec-15 10:23'、'2025-12-15'、'分钟前' 等。"""
    s = (s or "").strip()
    if not s:
        return None
    if "秒" in s or "分钟" in s:
        return NOW
    if "小时前" in s:
        m = re.search(r"(\d+)", s)
        return NOW - timedelta(hours=int(m.group(1))) if m else NOW
    if "天前" in s:
        m = re.search(r"(\d+)", s)
        return NOW - timedelta(days=int(m.group(1))) if m else None
    if "昨天" in s:
        return NOW - timedelta(days=1)
    if "今天" in s:
        return NOW
    for fmt in ("%b-%d %H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%m-%d"):
        try:
            dt = datetime.strptime(s, fmt)
            if fmt in ("%b-%d %H:%M", "%b-%d"):
                dt = dt.replace(year=NOW.year)
                # 12月份出现明年1月之类的回退处理
                if dt > NOW + timedelta(days=2):
                    dt = dt.replace(year=NOW.year - 1)
            return dt
        except ValueError:
            pass
    return None


def strip_html(text: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", text or "")
    text = re.sub(r"<[^>]+>", "", text)
    text = (text.replace("&amp;", "&").replace("&quot;", '"')
                .replace("&ldquo;", "“").replace("&rdquo;", "”")
                .replace("&#39;", "'").replace("&nbsp;", " "))
    return text.strip()


def write_items_csv(platform, items, path=None):
    """items: list[dict]，统一字段见下；写 CSV 供汇总。"""
    path = path or os.path.join(DATA, f"{platform}_items.csv")
    fields = ["platform", "id", "url", "author", "time", "title_or_text",
              "likes", "comments", "shares", "collects", "topic_hint"]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for it in items:
            w.writerow({k: it.get(k, "") for k in fields})
    return path


def save_json(name, obj):
    path = os.path.join(DATA, name)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    print(f"saved: {path}")
    return path


# ---- 人物舆情关键词消歧（同一人过滤） ----
_PERSON_CFG_PATH = os.environ.get("YUQING_PERSON_FILE") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "person_keywords.json")


def person_cfg():
    try:
        with open(_PERSON_CFG_PATH, encoding="utf-8") as f:
            local = json.load(f)
    except FileNotFoundError:
        if os.environ.get("YUQING_PERSON_FILE"):
            raise
        return {"monitor": [], "corroboration": []}
    if not isinstance(local, dict):
        raise ValueError("人物配置应为 JSON 对象")
    for key in ("monitor", "corroboration"):
        values = local.setdefault(key, [])
        if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
            raise ValueError(f"{key} 应为非空字符串组成的数组")
    return local


def is_person_kw(kw):
    return kw in person_cfg()["monitor"]


def person_hit(kw, text):
    """人物关键词命中后，判断正文是否佐证为被监控的同一人。"""
    t = text or ""
    return any(tok and tok != kw and tok in t
               for tok in person_cfg()["corroboration"])