"""Local reporting and bounded comment samples. No credentials in status files."""
import json
import re
import os
import sqlite3
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

from report_window import CST, local_date


def publish(path, writer):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        tmp = Path(folder) / path.name
        writer(tmp)
        tmp.chmod(0o600)
        os.replace(tmp, path)


def dump(path, obj):
    publish(path, lambda tmp: tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1),
                                             encoding="utf-8"))


def reason(error):
    text = str(error).lower()
    for code, markers in [
        ("week_filter", ("week_filter_required",)),
        ("permission_denied", ("没有权限", "无权限", "无权访问", "权限不足", "没有访问权限",
                               "permission denied", "access denied", "forbidden")),
        ("restricted", ("验证", "频繁", "风控", "限制", "captcha", "429", "403")),
        ("login", ("登录后查看搜索结果", "手机号登录", "登录已过期", "登录过期", "未登录", "登录失效", "重新登录", "请登录", "401", "login required", "not logged in")),
        ("network", ("timeout", "connection", "超时")),
    ]:
        if any(m in text for m in markers):
            return code
    return "failed"


def timestamp(raw):
    try:
        value = str(raw).strip()
        if value.isdigit() and len(value) in (10, 13):
            return datetime.fromtimestamp(int(value) / (1000 if len(value) == 13 else 1), CST)
        if len(value) >= 16:
            return local_date(value)
    except (ValueError, OverflowError, OSError):
        pass
    return None


def sample(api, item):
    ok, msg, response = api.get_note_out_comment(item["id"], "", item["xsec_token"])
    if not ok:
        raise RuntimeError(msg)
    data = (response or {}).get("data") or {}
    rows = data.get("comments")
    if not isinstance(rows, list) or (not rows and data.get("has_more")):
        raise ValueError("invalid comment page")
    return [{"text": c.get("content") or "",
             "user": (c.get("user_info") or {}).get("nick_name") or "",
             "likes": c.get("like_count", 0)} for c in rows[:60]]


class Cache:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        path.chmod(0o600)
        self.db.execute("CREATE TABLE IF NOT EXISTS samples(id TEXT PRIMARY KEY, n INTEGER, ts REAL, body TEXT)")
        with self.db:
            self.db.execute("DELETE FROM samples WHERE ts < ?", (time.time() - 86400,))

    def read(self, item):
        row = self.db.execute("SELECT body FROM samples WHERE id=? AND n=? AND ts>=?",
                              (item["id"], item["comments"], time.time() - 86400)).fetchone()
        return json.loads(row[0]) if row else None

    def store(self, item, rows):
        if rows:
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO samples VALUES(?,?,?,?)",
                                (item["id"], item["comments"], time.time(), json.dumps(rows)))

    def close(self):
        self.db.close()

def card_bounds(label, observed):
    """Use bounds for rounded labels, never report an invented publishing hour."""
    match = re.fullmatch(r"(\d{1,4})(分钟|小时|天)前", label)
    if match:
        n = int(match[1])
        step = timedelta(minutes={"分钟": 1, "小时": 60, "天": 1440}[match[2]])
        low, high = observed - (n + 1) * step, observed - n * step
        if match[2] == "天":
            midnight = high.replace(hour=0, minute=0, second=0, microsecond=0)
            low, high = min(low, midnight), max(high, midnight + step)
    elif re.fullmatch(r"(昨天|今天|前天) *[0-2]?[0-9]:[0-5][0-9]", label):
        day = observed - timedelta(days={"今天": 0, "昨天": 1, "前天": 2}[label[:2]])
        hour, minute = map(int, label[2:].strip().split(":"))
        if hour > 23:
            return None
        low = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
        high = low + timedelta(minutes=1)
    elif re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", label):
        try:
            low = local_date(label)
        except ValueError:
            return None
        high = low + timedelta(days=1)
    else:
        return None
    return low, high


def card_status(label, observed, window):
    bounds = card_bounds(label, observed)
    if not bounds:
        return "unknown"
    low, high = bounds
    if low > observed:
        return "unknown"
    if low >= window.end or high <= window.start:
        return "outside"
    return "confirmed" if low >= window.start and high <= window.end else "unknown"
