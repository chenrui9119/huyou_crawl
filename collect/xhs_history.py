"""Archive completed OpenCLI reviews; build a Sunday 08:00 Beijing weekly index."""
import argparse
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from common import DATA
from report_window import CST, Window, local_date
from xhs_quality import card_bounds, card_status, dump, publish

DAY = timedelta(days=1)


def sunday(end):
    cutoff = end.replace(hour=8, minute=0, second=0, microsecond=0)
    cutoff += (6 - end.weekday()) * DAY
    return cutoff if cutoff >= end else cutoff + 7 * DAY


def connect(root):
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(root / 'history.sqlite3', timeout=30)
    with db:
        db.execute("BEGIN IMMEDIATE")
        cols = {r[1] for r in db.execute("PRAGMA table_info(runs)")}
        legacy = cols and 'source' not in cols
        if legacy:
            db.execute("ALTER TABLE runs RENAME TO runs_v1")
            db.execute("ALTER TABLE observations RENAME TO observations_v1")
        db.execute("""CREATE TABLE IF NOT EXISTS runs(
            started TEXT, keyword TEXT, begin TEXT, stop TEXT, status TEXT, reason TEXT,
            source TEXT NOT NULL, metadata TEXT NOT NULL,
            PRIMARY KEY(started,keyword,source))""")
        db.execute("""CREATE TABLE IF NOT EXISTS observations(
            started TEXT, keyword TEXT, note TEXT, item TEXT, source TEXT NOT NULL,
            PRIMARY KEY(started,keyword,source,note))""")
        if legacy:
            for table, extra in [('runs', ", '{}'"), ('observations', '')]:
                db.execute(f"INSERT INTO {table} SELECT *, 'opencli_browser'{extra} FROM {table}_v1")
                db.execute(f"DROP TABLE {table}_v1")
        db.execute("CREATE INDEX IF NOT EXISTS by_note ON observations(note)")
    return db


def ingest(db, review):
    q = review['quality']
    if q.get('source') not in ('opencli_browser','xhs_api') or q['status'] not in ('ok','partial','failed','no_candidates'):
        return None
    start, end = local_date(q['start']), local_date(q['end'])
    if end - start != DAY or not q.get('keyword'):
        return None
    key = (local_date(q['started']).isoformat(), q['keyword'])
    source = q['source']
    if source == 'xhs_api' and end.time().isoformat() != '08:00:00':
        raise ValueError('补充数据必须先按日报窗口重判时间')
    meta = {k:q.get(k) for k in ('sort_requested','sort_actual','pages_requested','pages_got',
                                  'original_start','original_end','stop')}
    meta['coverage_status'] = 'sample' if source == 'xhs_api' else q['status']
    with db:
        added = db.execute('INSERT OR IGNORE INTO runs VALUES (?,?,?,?,?,?,?,?)',
                           (*key, start.isoformat(), end.isoformat(), q['status'],
                            q.get('reason') or q.get('stop',''), source, json.dumps(meta))).rowcount
        if added and q['status'] in ('ok','partial'):
            for row in review['items']:
                nid = row['id']
                if not re.fullmatch('[a-zA-Z0-9_-]+', nid):
                    continue
                item = {k:row.get(k) for k in ('title','likes','time_raw','time_status','observed')}
                observed = local_date(item['observed'] or key[0])
                label = item['time_raw'] or ''
                bounds = card_bounds(label, observed)
                if bounds:
                    item.update(published_at_min=bounds[0].isoformat(), published_at_max=bounds[1].isoformat())
                if source == 'xhs_api':
                    item['time_status'] = card_status(label, observed, Window(start, end))
                    if item['time_status'] == 'outside':
                        continue
                detail = review.get('details', {}).get(nid) or {}
                item['detail'] = {k:detail[k] for k in ('body','title','date','comments') if k in detail}
                db.execute('INSERT OR IGNORE INTO observations VALUES (?,?,?,?,?)',
                           (*key, nid, json.dumps(item, ensure_ascii=False), source))
    return end


def gains(notes):
    primary = {n['id'] for n in notes if 'opencli_browser' in n['confirmed_sources']}
    supplement = {n['id'] for n in notes if 'xhs_api' in n['confirmed_sources']}
    return dict(primary=len(primary), supplement=len(supplement), overlap=len(primary & supplement),
                added=len(supplement - primary), combined=len(primary | supplement))


def report(db, root, end, keywords, *, preview=False):
    window = Window(end - 7 * DAY, end)
    bounds = (window.start.isoformat(), end.isoformat())
    runs = db.execute("""SELECT started, keyword, stop, status, reason, source, metadata FROM runs
                         WHERE begin>=? AND stop<=? ORDER BY started""", bounds).fetchall()
    coverage, supplements = {}, {}
    for started, kw, stop, status, reason, source, metadata in runs:
        if source == 'xhs_api':
            supplements.setdefault((stop,kw), []).append(dict(source=source, started=started,
                execution=status, reason=reason, **json.loads(metadata)))
            continue
        if kw in keywords:
            coverage[stop, kw] = dict(status=status, reason=reason, started=started)
    checks = []
    now = datetime.now(CST).isoformat()
    for day in range(1, 8):
        stop = (window.start + day * DAY).isoformat()
        for kw in keywords:
            checks.append(dict(end=stop, keyword=kw, supplements=supplements.get((stop,kw), []), **coverage.get((stop,kw),dict(status='scheduled' if stop > now else 'missing'))))
    notes = {}
    count = 0
    for started, kw, nid, value, source in db.execute("""
        SELECT started, keyword, note, item, source FROM observations JOIN runs USING(started,keyword,source)
        WHERE begin>=? AND stop<=? ORDER BY started""", bounds):
        if kw not in keywords:
            continue
        item = json.loads(value)
        # A label is relative to capture time, never to the report generation date.
        state = item['time_status']
        if state != 'confirmed':
            state = card_status(item['time_raw'] or '', local_date(item['observed'] or started), window)
        if state == 'outside':
            continue
        count += 1
        note = notes.setdefault(nid, dict(id=nid, keywords=[], sources=[], confirmed_sources=[], first_seen=started,
                                time_status='unknown', url='https://www.xiaohongshu.com/explore/'+nid))
        if source not in note['sources']:
            note['sources'].append(source)
        if kw not in note['keywords']:
            note['keywords'].append(kw)
        if state == 'confirmed':
            if source not in note['confirmed_sources']:
                note['confirmed_sources'].append(source)
            note.update(time_status='confirmed', evidence_at=item['observed'] or started,
                        time_raw=item['time_raw'])
        if item['detail']:
            note['detail'] = item['detail']
        note.update(last_seen=started, likes=item['likes'] or 0,
                    title=item['title'] or note.get('title',''))
    ordered = sorted(notes.values(), key=lambda x:(-x['likes'], x['id']))
    confirmed = [x for x in ordered if x['time_status']=='confirmed']
    unknown = [x for x in ordered if x['time_status']!='confirmed']
    incomplete = [c for c in checks if c['status']!='ok']
    status = 'partial' if incomplete else 'ok'
    if not notes:
        status = 'no_candidates' if not incomplete else 'unavailable'
    gain = gains(confirmed)
    result = dict(gain=gain, start=bounds[0], end=bounds[1], status=status, checks=checks,
                  observations=count, duplicates=count-len(notes), unique=len(notes),
                  confirmed=len(confirmed), unknown=len(unknown), items=confirmed, pending=unknown)
    if preview:
        return result
    folder = root / 'weekly' / end.strftime('%Y-%m-%d')
    dump(folder/'summary.json', result)
    lines = ['# 小红书周报候选', f'北京时间 {window.start:%Y-%m-%d %H:%M} 至 {end:%Y-%m-%d %H:%M}（不含终点）',
             f'共 {count} 次记录，合并重复 {count-len(notes)} 次，保留 {len(notes)} 篇。时间确认 {len(confirmed)} 篇，待核 {len(unknown)} 篇。',
             f"主通道时间确认 {gain['primary']} 篇，补充通道时间确认 {gain['supplement']} 篇，双方重合 {gain['overlap']} 篇，补充独有 {gain['added']} 篇。",
             '仅统计时间确认且经核实相关的笔记。点赞取最后一次观察值，禁止累加。']
    if incomplete:
        lines += ['## 覆盖不完整，缺采不能按零条统计',
                  'scheduled 为未到采集时间，missing 为缺采，partial 为部分采集，failed 为失败。']
        lines += [f"- {c['end'][:10]} {c['keyword']} {c['status']} {c.get('reason','')}" for c in incomplete]
    for heading, group in [('时间确认，相关性待复核',confirmed),('时间待核，不计入正式统计',unknown)]:
        lines.append('## '+heading)
        for n in group:
            title = ' '.join(n['title'].split()) or '无标题'
            lines.append(f"- {title} ｜赞 {n['likes']} ｜{'、'.join(n['keywords'])} ｜{'+'.join(n['sources'])} ｜{n['url']}")
    publish(folder/'summary.md', lambda p:p.write_text('\n\n'.join(lines)+'\n',encoding='utf8'))
    print('小红书周汇总', folder, status, len(confirmed), '时间确认，待核',len(unknown))
    return result


def configured(root):
    path = root / 'keywords.json'
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding='utf8'))


def archive(review, data=DATA):
    root = Path(data)/'xhs_history'
    with closing(connect(root)) as db:
        end = ingest(db, review)
        if end:
            keys = configured(root) or [r[0] for r in db.execute('SELECT DISTINCT keyword FROM runs')]
            return report(db, root, sunday(end), keys)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--end', help='周日日期，按北京时间早上八点截取')
    parser.add_argument('--keyword', action='append')
    args = parser.parse_args()
    now = datetime.now(CST)
    end = local_date(args.end).replace(hour=8) if args.end else sunday(now)
    if not args.end and end > now:
        end -= 7 * DAY
    if end.weekday()!=6 or end.minute or end.second or end.microsecond:
        parser.error('请指定周日日期 YYYY-MM-DD')
    root = Path(DATA)/'xhs_history'
    with closing(connect(root)) as db:
        for path in sorted((Path(DATA)/'weekly_review').glob('*/review.json')):
            ingest(db, json.loads(path.read_text(encoding='utf8')))
        keys = args.keyword or configured(root) or [r[0] for r in db.execute('SELECT DISTINCT keyword FROM runs')]
        if not keys:
            parser.error('尚无日报记录，请通过 --keyword 指定监测词')
        result = report(db, root, end, keys)
        return 0 if result['status']=='ok' else 2


if __name__ == '__main__':
    raise SystemExit(main())
