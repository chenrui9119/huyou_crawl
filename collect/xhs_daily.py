"""Only search keywords not already attempted for this Beijing reporting day."""
import json
from argparse import Namespace
from contextlib import closing
from datetime import datetime
from pathlib import Path

from common import DATA
from report_window import CST, Window
from xhs_history import DAY, configured, connect, ingest, report, sunday
from xhs_week import review


def daily(data, now):
    end = now.replace(hour=8, minute=0, second=0, microsecond=0)
    if now < end:
        end -= DAY
    root = data / 'xhs_history'
    keys = configured(root)
    if not keys:
        raise ValueError('请配置 data/xhs_history/keywords.json')
    with closing(connect(root)) as db:
        for path in sorted((data/'weekly_review').glob('*/review.json')):
            ingest(db, json.loads(path.read_text(encoding='utf8')))
        done = {k:(status,reason) for k,status,reason in db.execute(
            'SELECT keyword,status,reason FROM runs WHERE stop=? AND source=? ORDER BY started',
            (end.isoformat(), 'opencli_browser'))}
        failed = False
        for key in keys:
            if key in done:
                status, reason = done[key]
                print(end, key, '已有记录，跳过', status)
            else:
                folder = data/'weekly_review'/datetime.now(CST).strftime('%Y%m%d_%H%M%S_%f')
                args = Namespace(keyword=key, window=Window(end-DAY,end), opencli=True,
                                 rounds=30, top=3, min_likes=100)
                if review(args, folder) == 3:
                    return 3
                record = json.loads((folder/'review.json').read_text(encoding='utf8'))
                ingest(db, record)
                status = record['quality']['status']
                reason = record['quality'].get('reason')
            failed |= status != 'ok'
            if status == 'failed' or (status=='partial' and reason!='coverage_incomplete'):
                break
        report(db, root, sunday(end), keys)
        return 2 if failed else 0


if __name__ == '__main__':
    raise SystemExit(daily(Path(DATA), datetime.now(CST)))
