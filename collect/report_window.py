"""Shared reporting windows, in Beijing time, with an exclusive end."""
import math
import os
import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone

CST = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime

    def contains(self, stamp):
        return self.start <= stamp < self.end


def add_options(parser):
    parser.add_argument("--days", type=float, help="最近 N 天，可用小数，狐友 0 表示全量")
    parser.add_argument("--start", help="起点（含），北京时间 YYYY-MM-DD HH:MM")
    parser.add_argument("--end", help="终点（不含），同上，或 now")
    parser.add_argument("--cutoff", help="每日截点 HH:MM，默认周报 08:00，滚动窗口用 now")


def local_date(value):
    stamp = datetime.fromisoformat(value)
    return stamp.astimezone(CST) if stamp.tzinfo else stamp.replace(tzinfo=CST)


def resolve(args, *, allow_full=False, now=None):
    now = (now or datetime.now(CST)).astimezone(CST)
    start = args.start or (os.getenv("YUQING_START") if args.days is None else None)
    days = args.days
    if days is None and not start:
        full_default = allow_full and not (args.end or args.cutoff or os.getenv("YUQING_END") or os.getenv("YUQING_CUTOFF"))
        days = float(os.getenv("YUQING_DAYS", "0" if full_default else "7"))
    end = args.end or os.getenv("YUQING_END")
    cutoff = args.cutoff or os.getenv("YUQING_CUTOFF")
    if start and days is not None:
        raise ValueError("--start 和 --days 请只选一个")
    if days == 0 and allow_full and not start and not args.end and not args.cutoff:
        return None
    if days is not None and (not math.isfinite(days) or days <= 0):
        raise ValueError("限定窗口时 --days 必须为正数")
    if end:
        stop = now if end == "now" else local_date(end)
    else:
        cutoff = cutoff or ("08:00" if days == 7 else "now")
        stop = now
        if cutoff != "now":
            clock = time.fromisoformat(cutoff)
            if clock.tzinfo:
                raise ValueError("请使用北京时间 HH:MM")
            stop = datetime.combine(now.date(), clock, CST)
            if stop > now:
                stop -= timedelta(days=1)
    begin = local_date(start) if start else stop - timedelta(days=days)
    if begin >= stop:
        raise ValueError("开始时间必须早于结束时间")
    return Window(begin, stop)


def parse_window(parser, *, allow_full=False):
    args = parser.parse_args()
    try:
        args.window = resolve(args, allow_full=allow_full)
    except (ValueError, OverflowError) as exc:
        parser.error(str(exc))
    if args.window:
        print(f"北京时间 [{args.window.start.isoformat()}, {args.window.end.isoformat()})")
    return args


def weibo_stamp(label, now):
    """Desktop cards use absolute timestamps or relative Chinese labels."""
    label = label.strip()
    if label == "刚刚":
        return now
    match = re.fullmatch(r"(\d+)\s*(秒|分钟|小时|天)前", label)
    if match:
        scale = {"秒": 1, "分钟": 60, "小时": 3600, "天": 86400}
        return now - timedelta(seconds=int(match[1]) * scale[match[2]])
    for prefix, offset in (("今天", 0), ("昨天", 1), ("前天", 2)):
        if label.startswith(prefix):
            label = str(now.date() - timedelta(days=offset)) + " " + label[len(prefix):].strip()
            break
    label = label.replace("年", "-").replace("月", "-").replace("日", " ").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            if re.match(r"^\d{1,2}-", label):
                stamp = datetime.strptime(f"{now.year}-{label}", fmt).replace(tzinfo=CST)
                if stamp > now + timedelta(days=1):
                    stamp = stamp.replace(year=now.year - 1)
                return stamp
            return datetime.strptime(label, fmt).replace(tzinfo=CST)
        except ValueError:
            continue
    return None
