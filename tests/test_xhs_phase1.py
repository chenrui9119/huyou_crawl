import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'collect'))
from report_window import Window, local_date
from xhs_api import align, replay
from xhs_daily import daily
from xhs_guard import Stopped, acknowledge, attempt, exclusive
from xhs_history import DAY, connect, ingest, report
from xhs_quality import card_status, dump


class PhaseOne(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        self.root = self.data/'xhs_history'
        dump(self.root/'keywords.json', ['demo'])
        self.end = local_date('2027-01-03 08:00')
        self.window = Window(self.end-DAY, self.end)

    def record(self, source='xhs_api', status='ok'):
        return dict(quality=dict(started=self.end.isoformat(), keyword='demo',
                    source=source, status=status, start=self.window.start.isoformat(),
                    end=self.end.isoformat(), reason='coverage_incomplete', error='PRIVATE'),
                    items=[dict(id='n', title='test', time_raw='昨天 09:00',
                                time_status='confirmed', xsec_token='PRIVATE')])

    def test_migrate_same_timestamp_and_coverage(self):
        db = sqlite3.connect(self.root/'history.sqlite3')
        db.executescript("""
          CREATE TABLE runs(started,keyword,begin,stop,status,reason,PRIMARY KEY(started,keyword));
          CREATE TABLE observations(started,keyword,note,item,PRIMARY KEY(started,keyword,note));
        """)
        db.execute("INSERT INTO runs VALUES (?,?,?,?,?,?)",(self.end.isoformat(),'demo',
                   self.window.start.isoformat(),self.end.isoformat(),'partial','coverage_incomplete'))
        db.commit()
        db.close()
        db = connect(self.root)
        self.addCleanup(db.close)
        for _ in range(2):
            ingest(db,self.record())
        r = report(db,self.root,self.end,['demo'])
        self.assertEqual(r['checks'][-1]['status'],'partial')
        self.assertEqual(r['checks'][-1]['supplements'][0]['coverage_status'],'sample')
        self.assertEqual(r['gain']['added'],1)
        self.assertEqual(r['observations'],1)
        self.assertNotIn('PRIVATE', ''.join(db.iterdump()))

    def test_supplement_does_not_skip_primary(self):
        db = connect(self.root)
        ingest(db,self.record())
        db.close()
        with patch('xhs_daily.review',return_value=3) as call:
            self.assertEqual(daily(self.data,self.end),3)
            call.assert_called_once()

    def test_isolation(self):
        primary = self.record('opencli_browser','partial')
        dump(self.data/'weekly_review'/'test'/'review.json',primary)
        api = self.record()
        api['quality']['end']=(self.end+DAY/8).isoformat()
        dump(self.data/'xhs_api'/'test'/'result.json',api)
        self.assertNotIn('PRIVATE', str(align(api,self.window)))
        result = replay(self.data,self.end)
        self.assertEqual(result['gain']['overlap'],1)
        self.assertFalse((self.root/'history.sqlite3').exists())

    def test_limits_and_pause(self):
        def request(kw,day=0):
            return attempt(self.data,'opencli_browser',kw,self.end,self.end+day*DAY)
        with exclusive(self.data), self.assertRaises(Stopped), request('a'):
            self.fail()
        with request('a') as q:
            q.update(status='ok')
        with self.assertRaises(Stopped), request('a'):
            self.fail()
        with request('b') as q:
            q.update(status='partial',reason='login')
        with self.assertRaises(Stopped), request('c',1):
            self.fail()
        acknowledge(self.data)
        with self.assertRaises(Stopped), request('c'):
            self.fail()
        with self.assertRaises(Stopped), attempt(self.data,'xhs_api','d',self.end):
            self.fail()
        with self.assertRaises(ValueError), request('c',1):
            raise ValueError()
        with self.assertRaises(Stopped), request('d',2):
            self.fail()

    def test_dates(self):
        for label in ('01-02','1天前','2027-01-02','今天 09:00'):
            self.assertEqual(card_status(label,self.end,self.window),'unknown')
        self.assertEqual(card_status('2027-01-02',self.end,Window(self.end-7*DAY,self.end)),'confirmed')
        self.assertEqual(card_status('今天 08:00',self.end,self.window),'outside')
