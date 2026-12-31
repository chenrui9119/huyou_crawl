"""Offline comparison of saved search samples. No browser or network entry point."""
import argparse
import json
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from common import DATA
from report_window import Window, local_date
from xhs_history import DAY, configured, connect, gains, ingest, report, sunday
from xhs_quality import card_status, dump


def sanitize(record):
    q = record['quality']
    if q.get('source') != 'xhs_api':
        raise ValueError("unexpected source")
    fields = ('keyword','source','status','start','end','started','finished','reason',
              'sort_requested','sort_actual','sort_applied','pages_requested','pages_got',
              'unique','confirmed','stop')
    quality = {k:q[k] for k in fields if k in q}
    rows = [{k:row.get(k) for k in ('id','title','likes','time_raw','observed','time_status')}
            for row in record.get('items', [])]
    return dict(quality=quality, items=rows)


def align(record, window):
    record = sanitize(record)
    q = record['quality']
    q.update(original_start=q['start'], original_end=q['end'],
             start=window.start.isoformat(), end=window.end.isoformat(),
             sort_actual=q.get('sort_actual') or 'unverified')
    for row in record['items']:
        observed = local_date(row['observed'] or q['started'])
        row['time_status'] = card_status(row['time_raw'] or '', observed, window)
    q['confirmed'] = sum(r['time_status']=='confirmed' for r in record['items'])
    return record


def replay(data, end):
    if end.time().isoformat() != '08:00:00':
        raise ValueError('expected 08:00 cutoff')
    window = Window(end-DAY, end)
    root = data/'xhs_history'
    keys = configured(root)
    if not keys:
        raise ValueError('请先配置监测词')
    destination = root/'replay'/end.date().isoformat()
    with TemporaryDirectory() as tmp, closing(connect(Path(tmp))) as db:
        for path in sorted((data/'weekly_review').glob('*/review.json')):
            record = json.loads(path.read_text(encoding='utf8'))
            q = record['quality']
            if (q.get('source')=='opencli_browser' and q.get('keyword') in keys
                    and local_date(q['end'])==end):
                ingest(db, record)
        for path in sorted((data/'xhs_api').glob('*/result.json')):
            record = json.loads(path.read_text(encoding='utf8'))
            q = record['quality']
            # Assign a rolling pilot sample to exactly one preceding cutoff.
            stop = local_date(q['end'])
            if q['keyword'] in keys and end <= stop < end+DAY:
                ingest(db, align(record, window))
        by_id = {}
        for nid, source, value in db.execute('SELECT note,source,item FROM observations'):
            row = json.loads(value)
            if row['time_status']=='confirmed':
                by_id.setdefault(nid,set()).add(source)
        gain = gains([dict(id=nid,confirmed_sources=s) for nid,s in by_id.items()])
        week = report(db, Path(tmp), sunday(end), keys, preview=True)
        result = dict(mode='offline_sample_only', start=window.start.isoformat(),
                      end=end.isoformat(), gain=gain,
                      added_ids=sorted(n for n,s in by_id.items() if s=={'xhs_api'}),
                      checks=[c for c in week['checks'] if c['end']==end.isoformat()])
        dump(destination/'comparison.json', result)
        print('离线回放，未写入正式库', gain)
        return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--replay-day', required=True, help='日报截至日期 YYYY-MM-DD')
    args = parser.parse_args()
    replay(Path(DATA), local_date(date.fromisoformat(args.replay_day).isoformat()) + timedelta(hours=8))
