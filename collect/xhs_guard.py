"""One local account, one cooperating process at a time. No automatic unlock after errors."""
import fcntl
import json
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from report_window import CST
from xhs_quality import dump

DAILY_LIMIT = 2  # keyword searches, not HTTP requests


class Stopped(RuntimeError):
    pass


@contextmanager
def exclusive(data):
    root = Path(data) / "xhs_history"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (root / "access.lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Stopped("已有任务运行，未发起搜索") from None
        yield root


@contextmanager
def attempt(data, source, keyword, end, now=None):
    with exclusive(data) as root:
        path = root / "access.json"
        state = json.loads(path.read_text()) if path.exists() else {}
        if state.get("paused") or state.get("running"):
            raise Stopped("已停采，请人工核实，不自动重试")
        if source not in ("opencli_browser", "manual_browser"):
            raise Stopped("第一阶段补充通道仅限离线回放")
        day = (now or datetime.now(CST)).astimezone(CST).date().isoformat()
        if state.get("day") != day:
            state = dict(day=day, attempts=[])
        attempts = state["attempts"]
        if len(attempts) >= DAILY_LIMIT or any(a["keyword"] == keyword for a in attempts):
            raise Stopped("当天已尝试该词或已达每日上限")
        attempts.append(dict(keyword=keyword, source=source, end=end.isoformat()))
        state["running"] = True
        dump(path, state)
        result = {}
        try:
            yield result
        finally:
            state["running"] = False
            if not (result.get("status") == "ok" or
                    (result.get("status") == "partial" and result.get("reason") == "coverage_incomplete")):
                state["paused"] = result.get("reason") or "incomplete"
            dump(path, state)


def acknowledge(data):
    """Only clear the stop latch. Never reset attempts or start a browser."""
    with exclusive(data) as root:
        path = root / 'access.json'
        state = json.loads(path.read_text())
        state.pop('paused', None)
        state['running'] = False
        state['acknowledged'] = datetime.now(CST).isoformat()
        dump(path, state)


if __name__ == '__main__':
    import argparse
    from common import DATA
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument('--acknowledge-after-review', action='store_true', required=True)
    parser.parse_args()
    acknowledge(DATA)
