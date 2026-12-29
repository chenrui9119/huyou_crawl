"""Read the open search page, record progress and notify locally."""
import json
import subprocess
import sys
import time
import urllib.request
from contextlib import closing

from xhs_quality import dump

PAGE = """(() => {
 const text = document.body.innerText;
 const cards = [...document.querySelectorAll('section.note-item')];
 if (/扫码验证身份|请完成安全验证|访问受限|请通过验证/.test(text)) return {blocked:'安全验证'};
 const blocked = ['登录后查看搜索结果','手机号登录','请完成验证','安全验证','没有权限访问','访问频繁']
   .find(label => text.split('\\n').some(line => line.trim() === label));
 if (blocked) return {blocked};
 const week = [...document.querySelectorAll('.filters')].some(group =>
   group.innerText.trim().startsWith('发布时间') &&
   [...group.querySelectorAll('.tags.active')].some(tag => tag.innerText.trim() === '一周内'));
 return {week, empty: text.includes('没找到相关内容'), cards: cards.map(e => ({
   id: e.querySelector("a[href*='/search_result/']")?.pathname.split('/')[2],
   note_card: {time: e.querySelector('.time')?.innerText.trim() || '', display_title: e.querySelector('.title')?.innerText || '',
               interact_info: {liked_count: e.querySelector('.count')?.innerText || ''}}
 }))};
})()"""


def open_page(keyword, weekly=False, visit=None, *, target_id=None):
    import websocket
    with urllib.request.urlopen("http://127.0.0.1:9222/json", timeout=3) as stream:
        tabs = json.load(stream)
    for tab in tabs:
        if target_id is not None and tab.get("id") != target_id:
            continue
        if (tab.get("type") != "page" or not tab["title"].startswith(keyword + " - ")
                or not tab["url"].startswith("https://www.xiaohongshu.com/search_result")):
            continue
        with closing(websocket.create_connection(tab["webSocketDebuggerUrl"],
                                                 suppress_origin=True, timeout=4)) as ws:
            def command(method, **params):
                ws.send(json.dumps(dict(id=1, method=method, params=params)))
                for _ in range(20):
                    event = json.loads(ws.recv())
                    if event.get("id") == 1:
                        return event["result"]
                raise RuntimeError("page unavailable")

            def read(expr):
                return command("Runtime.evaluate", expression=expr, returnByValue=True)["result"]["value"]

            if weekly:
                command("Page.bringToFront")
            page = read(PAGE)
            if not weekly or page.get("blocked"):
                return page
            if not page["week"]:
                read("document.querySelector('.filter')?.scrollIntoView({block:'center'}); true")
                time.sleep(0.5)
                point = read("""(() => {
                  const button = [...document.querySelectorAll('.filter')].find(e =>
                    e.offsetWidth && ['筛选','已筛选'].includes(e.innerText.trim()));
                  if (!button) return null;
                  const r = button.getBoundingClientRect();
                  return {x:r.x+r.width/2,y:r.y+r.height/2};
                })()""")
                if point:
                    command("Input.dispatchMouseEvent", type="mouseMoved", x=1, y=1)
                    time.sleep(0.25)
                    command("Input.dispatchMouseEvent", type="mouseMoved", **point)
                    time.sleep(0.8)
                    page = read(PAGE)
            if visit and page.get("week"):
                return visit(read, command, page)
            return page
    return None


def check_page(keyword, required=False):
    try:
        page = open_page(keyword, required)
    except (ImportError, OSError, KeyError, ValueError):
        if required:
            raise
        return None
    if page and page.get("blocked"):
        raise RuntimeError(page["blocked"])
    if required and page and not page.get("week"):
        raise RuntimeError("week_filter_required")
    if required and (not page or not (page["cards"] or page["empty"])):
        raise RuntimeError("page unavailable")
    return page


class Checkpoint:
    def __init__(self, path, config, resume):
        self.path = path
        self.data = dict(config=config, created=time.time(), searches=[], comments={})
        if resume:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved["config"] != config or time.time() - saved["created"] > 86400:
                raise ValueError("checkpoint mismatch")
            self.data = saved

    def save(self):
        dump(self.path, self.data)


def notify(folder, q):
    message = q.get("action") or {
        "week_filter": "请展开筛选并确认发布时间为一周内，等列表更新后再运行。",
        "login": "请在浏览器中正常登录并确认搜索页可用。",
        "restricted": "请在官方页面核实验证或访问限制，任务已停止。",
        "network": "请检查网络连接。",
        "checkpoint": "断点缺失、过期或参数不匹配，请检查原任务参数。",
        "no_candidates": "未取得可用候选，旧快照已保留。",
    }.get(q.get("reason", q["status"]), "请查看本地质量报告。")
    alert = dict(time=q["finished"], stage=q["stage"], reason=q.get("reason", q["status"]),
                 action=message)
    dump(folder / "xhs_alert.json", alert)
    print("小红书采集提醒", message, file=sys.stderr)
    if sys.platform == "darwin":
        try:
            subprocess.run(["osascript", "-e", 'display notification "' + message +
                            '" with title "小红书采集提醒"'], timeout=5, check=True)
        except (OSError, subprocess.SubprocessError):
            print("桌面通知不可用，请查看 xhs_alert.json", file=sys.stderr)
