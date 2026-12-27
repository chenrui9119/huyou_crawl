import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'collect'))
from xhs_hybrid import Meter, collect, local_date
from report_window import Window

class Hybrid(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'ledger.json'
        self.calls=[]
        self.window=Window(local_date('2026-12-27 12:00'),local_date('2027-01-03 12:00'))

    def api(self,name,**args):
        if name=='GetToolDetail':
            url='https://agentearth.ai/agent-api/v1/tool/execute?tool_name='+args['tool_name']
            return dict(tools=[dict(tool_url=url,credit=('21.1' if url.endswith('search') else '21.2')+' AE credits')])
        self.calls.append(args['params'])
        if 'keyword' in args['params']:
            return dict(data=dict(notes=[dict(note_id='a',title='投诉',publish_time='2026-12-27 12:00'),
                                         dict(note_id='b',title='热门',like_count=500,publish_time='2027-01-03 12:00')]))
        if 'note_id' in args['params']:
            return dict(data=dict(desc='正文'))
        return dict(comments=[dict(content='评论')])

    def test_fallback_resume(self):
        for _ in range(2):
            m=Meter(self.path,self.api)
            q=dict(pages=0,bodies=0,unparsed=0,missing_body=0)
            notes,comments={},{}
            collect(m,notes,comments,q,'test',self.window)
            self.assertEqual(m.total,10570)
            self.assertEqual(notes['b']['time_status'],'outside')
            self.assertEqual(notes['a']['time_status'],'confirmed')
            self.assertEqual(comments['a'][0]['text'],'评论')
            self.assertEqual(len(self.calls),5)

    def test_merge_risk_first(self):
        notes={'c':dict(id='c',title='热门',likes=500,time_status='confirmed',url='test')}
        collect(Meter(self.path,self.api),notes,{},dict(pages=0,bodies=0,unparsed=0,missing_body=0),'test',self.window)
        self.assertEqual(self.calls[3]['note_id'],'a')
        self.assertEqual(len(notes),3)

    def test_budget(self):
        m=Meter(self.path,self.api)
        m.log['old']=dict(cost=49000)
        with self.assertRaises(StopIteration):
            m.fetch('search')
        m.fetch('search',True)
        m.log['old']['cost']=97000
        with self.assertRaises(StopIteration):
            m.fetch('get_detail',True)
        self.assertEqual(len(self.calls),1)

    def test_pending(self):
        def fail(name,**args):
            if name=='ExecuteTool':
                raise TimeoutError
            return self.api(name,**args)
        with self.assertRaises(TimeoutError):
            Meter(self.path,fail).fetch('search')
        with self.assertRaises(KeyError):
            Meter(self.path,self.api).fetch('search')
        self.assertFalse(self.calls)

    def test_cross_year_digest(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        import shutil,subprocess,json
        import xhs_hybrid as hybrid
        root=self.path.parent
        scripts=root/'collect'
        scripts.mkdir()
        for name in ('digest.py','report_window.py'):
            shutil.copy(Path(hybrid.__file__).with_name(name),scripts)
        def browser(args,folder):
            hybrid.dump(folder/'review.json',dict(quality=dict(status='failed'),items=[]))
        def free(name,**kwargs):
            self.assertEqual(name,'GetAccountOverview')
            return dict(credit=500)
        with patch.object(hybrid,'DATA',str(root/'data')),patch.object(hybrid,'review',browser), \
             patch.object(hybrid,'Meter',lambda path:Meter(path,self.api)),patch.object(hybrid,'rpc',free), \
             patch.object(hybrid,'datetime',wraps=hybrid.datetime) as clock:
            clock.now.return_value=self.window.end
            self.assertEqual(hybrid.run(SimpleNamespace(window=self.window,keyword='test')),2)
        q=json.loads((root/'data/hybrid/2026-W53/xhs_quality.json').read_text())
        self.assertEqual(q['confirmed'],1)
        subprocess.run([sys.executable,str(scripts/'digest.py'),'--hybrid-end','2027-01-03 12:00'],check=True)
        body=(root/'data/digest.md').read_text()
        self.assertIn('投诉',body)
        self.assertIn('正文',body)
        self.assertNotIn('热门',body)
