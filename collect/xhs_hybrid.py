"""Weekly browser-first review. Only --execute can start a paid run."""
import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

from common import DATA
from report_window import CST, add_options, parse_window, local_date
from xhs_quality import dump
from xhs_week import review

# Hundredths of a credit. Reserve before sending, even on uncertain failures.
PRICES = dict(search=2110, get_detail=2120, comment_list=2120, comment_reply_list=2619)
RISK = re.compile('投诉|维权|举报|欺凌|霸凌|安全事故|骚扰|师德|食物中毒|受伤|诈骗|侵权|曝光|歧视|欠薪|失联')
TOPIC = re.compile('食堂|宿舍|考试|管理|政策|争议|收费|吐槽|求助|避雷')


def rpc(name, **args):
    requests = [('initialize', dict(protocolVersion='2025-03-26', capabilities={},
                                    clientInfo=dict(name='weekly-review', version='1'))),
                ('notifications/initialized', {}), ('tools/call', dict(name=name, arguments=args))]
    lines = [json.dumps(dict(jsonrpc='2.0', method=m, params=p, **({} if i==2 else dict(id=i))))
             for i,(m,p) in enumerate(requests,1)]
    proc = subprocess.run([Path.home()/'.local/bin/agentearth-local','mcp'],
                          input='\n'.join(lines)+'\n', capture_output=True, text=True, timeout=120, check=True)
    msg = json.loads(proc.stdout.splitlines()[-1])
    if msg.get('id') != 3 or msg['result'].get('isError'):
        raise ValueError('MCP failed')
    data = json.loads(msg['result']['content'][0]['text'])
    if data.get('error_no',0) not in (0,'0'):
        raise ValueError('AE failed')
    return data


class Meter:
    def __init__(self, path, call=rpc):
        self.path, self.call, self.urls = path, call, {}
        self.log = json.loads(path.read_text()) if path.exists() else {}

    @property
    def total(self):
        return sum(x['cost'] for x in self.log.values())

    def fetch(self, kind, urgent=False, **params):
        key = hashlib.sha256(json.dumps([kind,params],sort_keys=True).encode()).hexdigest()
        if key in self.log:
            return self.log[key]['result']  # pending requests must be reconciled manually
        cost = PRICES[kind]
        if self.total + cost > (100000 if urgent else 50000):
            raise StopIteration
        if kind not in self.urls:
            name = 'ae_xiaohongshu_note_'+kind
            tool = self.call('GetToolDetail',tool_name=name)['tools'][0]
            url = tool['tool_url']
            prices = re.findall(r'([0-9.]+) (?:AE )?credits',tool['credit'],re.I)
            if (url != 'https://agentearth.ai/agent-api/v1/tool/execute?tool_name='+name
                    or prices != [str(cost/100)]):
                raise ValueError('check price')
            self.urls[kind] = url
        self.log[key] = dict(kind=kind,cost=cost)
        dump(self.path,self.log)
        data = self.call('ExecuteTool',tool_url=self.urls[kind],params=params)
        self.log[key]['result'] = data
        dump(self.path,self.log)
        return data


def unpack(data):
    for _ in range(4):
        if not isinstance(data,dict):
            break
        sub = data.get('data',data.get('result'))
        if not isinstance(sub,(dict,list)):
            break
        data = sub
    return data


def rows(data, *names):
    obj = unpack(data)
    if isinstance(obj,list):
        return obj,None
    for key in names:
        if isinstance(obj.get(key),list):
            return obj[key],obj.get('next_page_token')
    raise ValueError('unrecognized response')


def number(value):
    try:
        return int(float(str(value).replace('万','')) * (10000 if '万' in str(value) else 1))
    except (ValueError,TypeError,OverflowError):
        return 0


def merge(notes, row, window, detail_id=None):
    card = row.get('note_card') or row.get('note') or row
    nid = card.get('note_id') or row.get('note_id') or card.get('id') or row.get('id') or detail_id
    if not isinstance(nid,str) or not re.fullmatch('[a-zA-Z0-9_-]+',nid) or (detail_id and nid!=detail_id):
        return False
    it = notes.setdefault(nid,dict(id=nid,time_status='unknown_time',title='',likes=0))
    it['ae'] = True
    it['url'] = 'https://www.xiaohongshu.com/explore/'+nid
    for key,fields in dict(title=['title','display_title','note_title'],desc=['desc','content','body','description','note_content']).items():
        for field in fields:
            if isinstance(card.get(field),str) and card[field]:
                it[key] = card[field]
                break
    stats = card.get('interact_info') or card.get('stats') or card
    for key,fields in dict(likes=['liked_count','like_count','likes'],comments=['comment_count','comments_count'],
                           collects=['collected_count','collect_count','favorite_count']).items():
        for field in fields:
            if field in stats:
                it[key] = number(stats[field])
                break
    stamp = next((card[k] for k in ('publish_time','published_at','time','create_time','publish_timestamp') if card.get(k)),None)
    if stamp:
        try:
            if str(stamp).isdigit():
                dt = datetime.fromtimestamp(int(stamp)/(1000 if len(str(stamp))>10 else 1),CST)
            elif len(str(stamp))>10:
                dt = local_date(str(stamp))
            else:
                return True
            it.update(time_raw=dt.isoformat(),time_status='confirmed' if window.contains(dt) else 'outside')
        except (ValueError,OverflowError,OSError):
            pass
    return True


def priority(it):
    text = it['title']+' '+it.get('desc','')
    return (bool(RISK.search(text)),bool(TOPIC.search(text)),
            it['likes']+3*it.get('comments',0)+2*it.get('collects',0))


def collect(meter,notes,comments,q,keyword,window):
    original = set(notes)
    urgent = not original or not any(i.get('time_status')=='confirmed' for i in notes.values())
    queue = [(s,None) for s in ('newest','most_commented','most_liked')]
    seen = set()
    while queue and len(seen)<(10 if urgent else 5):
        sort,token = queue.pop(0)
        if (sort,token) in seen:
            continue
        seen.add((sort,token))
        data = meter.fetch('search',keyword=keyword,sort=sort,date_range='last_7_days',
                           **({'page_token':token} if token else {}))
        page,nxt = rows(data,'items','notes','list','results','note_list')
        before = len(notes)
        valid = sum(merge(notes,r,window) for r in page)
        if page and not valid:
            raise ValueError('no recognizable ids')
        q['pages'] += 1
        q['unparsed'] += len(page)-valid
        if nxt and valid and (urgent or (len(notes)-before)/valid >= .2):
            queue.append((sort,nxt))
    q['more_pages'] = bool(queue)
    ranked = lambda: sorted((x for x in notes.values() if x['time_status']!='outside'),key=priority,reverse=True)
    hot = any(priority(i)[0] for i in ranked())
    depth = 15 if urgent else 12 if hot else 6
    for it in ranked()[:depth]:
        nid = it['id']
        data = unpack(meter.fetch('get_detail',urgent or priority(it)[0],note_id=nid))
        if isinstance(data,list):
            data = data[0]
        if isinstance(data.get('items'),list):
            data = data['items'][0]
        if not merge(notes,data,window,nid) or not it.get('desc'):
            q['missing_body'] += 1
        else:
            q['bodies'] += 1
        it['checked'] = True
    replies = 0
    for it in [x for x in ranked() if x.get('checked')][:10 if urgent else 8 if hot else 4]:
        nid = it['id']
        risk = priority(it)[0]
        page,_ = rows(meter.fetch('comment_list',urgent or risk,url=it['url'],sort='default'),
                      'comments','items','list','comment_list')
        comments[nid] = []
        for c in page:
            text = c.get('content') or c.get('text') or c.get('comment_content')
            if not isinstance(text,str):
                q['unparsed'] += 1
                continue
            entry = dict(text=text,likes=number(c.get('like_count')))
            comments[nid].append(entry)
            cid = c.get('comment_id') or c.get('id')
            if risk and replies<2 and cid and number(c.get('sub_comment_count') or c.get('reply_count')):
                sub,_ = rows(meter.fetch('comment_reply_list',True,note_id=nid,comment_id=cid),
                             'comments','items','list','replies','sub_comments')
                entry['replies'] = [s.get('content') or s.get('text') for s in sub]
                replies += 1


def run(args):
    w = args.window
    if (w.end-w.start).total_seconds()!=604800 or not 0 <= (datetime.now(CST)-w.end).total_seconds()<86400:
        raise ValueError('Use the current seven-day window after cutoff')
    folder = Path(DATA)/'hybrid'/w.end.strftime('%G-W%V')
    folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (folder/'lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        spec = dict(keyword=args.keyword,start=w.start.isoformat(),end=w.end.isoformat())
        config = folder/'window.json'
        if config.exists() and json.loads(config.read_text())!=spec:
            raise ValueError('weekly ledger belongs to another window')
        dump(config,spec)
        args.top,args.rounds,args.min_likes = 0,60,100
        if not (folder/'review.json').exists():
            try:
                review(args,folder)
            except Exception:
                if not (folder/'review.json').exists():
                    dump(folder/'review.json',dict(quality=dict(status='failed'),items=[]))
        browser = json.loads((folder/'review.json').read_text())
        notes = {x['id']:dict(x,browser=True,url='https://www.xiaohongshu.com/explore/'+x['id']) for x in browser['items']}
        comments = {}
        meter = Meter(folder/'ledger.json')
        q = dict(**spec,source='hybrid',started=datetime.now(CST).isoformat(),browser=browser['quality'],
                 browser_count=len(notes),pages=0,bodies=0,unparsed=0,missing_body=0,status='partial')
        def balance():
            try:
                return float(rpc('GetAccountOverview')['credit'])
            except Exception:
                return None
        before = balance()
        try:
            collect(meter,notes,comments,q,args.keyword,w)
            if browser['quality']['status']=='ok' and not any(q[k] for k in ('unparsed','missing_body','more_pages')):
                q['status']='ok'
        except StopIteration:
            q['reason']='budget'
        except Exception as exc:
            q['reason']='AE_'+type(exc).__name__
        after = balance()
        if before is not None and after is not None:
            q['run_balance_delta'] = round(before-after, 5)
        if meter.total >= 45000 or q.get('reason')=='budget':
            print('预算提醒：本周累计预留',meter.total/100,'积分，常规500，最高1000。')
        items = [x for x in notes.values() if x['time_status']!='outside']
        q.update(reserved=meter.total/100,ae_new=sum(not i.get('browser') for i in items),
                 confirmed=sum(i['time_status']=='confirmed' for i in items),comment_pages=len(comments))
        q['unknown_time']=len(items)-q['confirmed']
        if not q['confirmed']:
            q['status']='partial' if items else 'failed'
        dump(folder/'xhs_raw.json',dict(quality=q,items=items,comments=comments))
        dump(folder/'xhs_quality.json',q)
        print(folder,q)
        return 0 if q['status']=='ok' else 2


if __name__=='__main__':
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    add_options(parser)
    parser.add_argument('--keyword',required=True)
    parser.add_argument('--execute',action='store_true',required=True)
    raise SystemExit(run(parse_window(parser)))
