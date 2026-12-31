"""Review visible weekly search cards and a limited sample of public notes."""
import argparse
import json
import re
import time
from datetime import datetime
from pathlib import Path

from common import DATA
from collect_xhs import norm_note
from report_window import CST, add_options, parse_window
from xhs_quality import dump, card_status, reason
from xhs_session import open_page, PAGE, notify

DETAIL = """(() => {
 const pane = document.querySelector('.note-detail-mask, .note-container, #noteContainer');
 if (!pane) return null;
 const text = s => pane.querySelector(s)?.innerText || '';
 return {body:text('#detail-desc'), title:text('#detail-title'), date:text('.date'),
 comments:[...pane.querySelectorAll('.comment-item .content')].map(e=>e.innerText).filter(Boolean).slice(0,30)};
})()"""


def rank(items, minimum, limit, keyword=""):
    return sorted((it for it in items if keyword in it.get('title', '') and it['time_status']=='confirmed' and it['likes'] >= minimum),
                  key=lambda it: -it["likes"])[:limit]


def review(args, folder):
    from xhs_guard import attempt, Stopped
    source = 'opencli_browser' if getattr(args, 'opencli', False) else 'manual_browser'
    try:
        with attempt(DATA, source, args.keyword, args.window.end) as outcome:
            return _review(args, folder, outcome)
    except Stopped as exc:
        print(exc)
        return 3


def _review(args, folder, outcome):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    items, details, positions = {}, {}, {}
    quality = dict(keyword=args.keyword, status='running', start=args.window.start.isoformat(),
                   end=args.window.end.isoformat(), started=datetime.now(CST).isoformat())
    def save():
        quality.update(unique=len(items), confirmed=sum(it["time_status"]=="confirmed"
                       for it in items.values()), opened=len(details))
        dump(folder/'review.json', dict(quality=quality, items=list(items.values()), details=details))

    def visit(read, command, page):
        def guard():
            current = read(PAGE)
            if current.get("blocked"):
                raise RuntimeError(current["blocked"])
            return current

        quality['stage'] = 'list'
        command('Input.dispatchMouseEvent', type='mouseMoved', x=5, y=5)
        read('window.scrollTo(0,0);true')
        time.sleep(1)
        title = read('document.title')
        stale = 0
        quality["stop"] = "limit"
        for index in range(args.rounds+1):
            page = guard()
            if read('document.title') != title or not read("location.pathname.startsWith('/search_result')"):
                raise RuntimeError('page changed')
            position = read("window.scrollY")
            before = len(items)
            now = datetime.now(CST)
            for row in page["cards"]:
                it = norm_note(row)
                nid = it['id']
                if not re.fullmatch('[a-zA-Z0-9_-]+',nid or '') or nid in items:
                    continue
                status = card_status(it["time_raw"], now, args.window)
                if status == 'outside':
                    continue
                positions[nid] = position
                items[nid] = dict(id=nid, title=it['title'], likes=it['likes'],
                                  time_raw=it['time_raw'], time_status=status, observed=now.isoformat())
            quality["rounds"] = index
            save()
            stale = stale + 1 if before == len(items) else 0
            if read("document.body.innerText.split('\\n').some(x=>/^(没有更多了|没有更多内容|到底了|已展示全部结果)$/.test(x.trim()))"):
                quality['stop']='end'
                break
            if stale >= 3:
                quality['stop']='no_growth'
                break
            if index < args.rounds:
                read("window.scrollBy(0,window.innerHeight*0.9);true")
                time.sleep(2)
        quality["stage"] = "details"
        quality["missing_cards"] = 0
        for it in rank(items.values(),args.min_likes,args.top,args.keyword):
            guard()
            nid=it["id"]
            link = "document.querySelector('section.note-item a[href*=\"/search_result/"+nid+"\"]')"
            read(f"window.scrollTo(0,{positions[nid]});true")
            time.sleep(1)
            guard()
            if not read("!!"+link):
                quality["missing_cards"] += 1
                continue
            read(link+".scrollIntoView({block:'center'});true")
            time.sleep(0.6)
            if not read("(()=>{const a="+link+"; if(!a || !a.href.includes('/search_result/"+nid+"'))return false;a.click();return true})()"):
                continue
            time.sleep(3)
            guard()
            detail=read(DETAIL)
            if not detail or not read("location.pathname.endsWith('/"+nid+"')"):
                raise RuntimeError("detail unavailable")
            detail["comment_status"] = "sample" if detail["comments"] else "unconfirmed"
            details[nid]=detail
            save()
            if not read("""(()=>{const close=document.querySelector('.note-detail-mask .close, .note-detail-mask .close-circle, .close-circle');if(!close)return false;close.click();return true})()"""):
                raise RuntimeError("close manually")
            time.sleep(1.2)
            if read('location.pathname.endsWith("/'+nid+'")'):
                raise RuntimeError('close manually')
        time.sleep(1)
        guard()
        return True

    try:
        quality["stage"]="filter"
        if getattr(args, "opencli", False):
            from xhs_opencli import search_tab
            quality.update(source="opencli_browser", sort_requested="latest")
            quality["stage"] = "opencli_search"
            with search_tab(args.keyword) as tab:
                quality["stage"] = "filter"
                result = open_page(args.keyword, True, visit, target_id=tab)
        else:
            result=open_page(args.keyword,True,visit)
        if result is not True:
            raise RuntimeError((result or {}).get('blocked','week_filter_required'))
        quality["status"] = "ok" if items else "no_candidates"
        if quality["missing_cards"] or quality["stop"] != "end":
            quality.update(status="partial", reason="coverage_incomplete")
    except Exception as exc:
        quality.update(status="partial" if items else "failed",reason=reason(exc))
    quality["finished"]=datetime.now(CST).isoformat()
    save()
    if quality.get("source") == "opencli_browser":
        from xhs_history import archive
        archive(dict(quality=quality, items=list(items.values()), details=details), DATA)
    outcome.update(quality)
    print(quality)
    if quality["status"]!="ok":
        notify(folder,quality)
        return 2
    return 0


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    add_options(parser)
    parser.add_argument("--opencli", action="store_true", help="自动搜索最新、一周内并复核页面")
    parser.add_argument("--keyword",required=True)
    parser.add_argument("--rounds",type=int,choices=range(81),default=60)
    parser.add_argument("--top",type=int,choices=range(6),default=3)
    parser.add_argument("--min-likes",type=int,default=100)
    args=parse_window(parser)
    directory=Path(DATA)/"weekly_review"/datetime.now(CST).strftime("%Y%m%d_%H%M%S_%f")
    raise SystemExit(review(args,directory))
