import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "collect"))
from report_window import local_date
from xhs_history import DAY, connect, ingest, report, sunday
from xhs_daily import daily


class History(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.root = self.data/'xhs_history'
        self.db = connect(self.root)
        self.addCleanup(self.db.close)
        self.end = local_date('2027-01-03 08:00')
        (self.root/'keywords.json').write_text('["a","b"]')

    def record(self, days=0, kw='a', status='ok', likes=1, label='昨天 15:00'):
        end = self.end - days * DAY
        return dict(quality=dict(started=end.isoformat(), keyword=kw, source='opencli_browser',
                                 start=(end-DAY).isoformat(), end=end.isoformat(), status=status),
                    items=[dict(id='one', title='sample', likes=likes, time_status='unknown',
                                time_raw=label, xsec_token='secret')])

    def summary(self):
        return report(self.db, self.root, self.end, ['a','b'])

    def test_replay_and_cross_keyword(self):
        for n in reversed(range(7)):
            for kw in ['a','b']:
                for _ in range(2):
                    ingest(self.db, self.record(n,kw,likes=10-n))
        r = self.summary()
        self.assertEqual((r['status'],r['observations'],r['duplicates'],r['unique']),('ok',14,13,1))
        self.assertEqual(r['items'][0]['likes'],10)
        self.assertEqual(r['items'][0]['keywords'],['a','b'])
        self.assertNotIn('secret', str(r))
        self.assertEqual(sunday(self.end),self.end)
        self.assertEqual(sunday(self.end+DAY),self.end+7*DAY)

    def test_boundaries_and_failure(self):
        ingest(self.db,self.record(7))
        ingest(self.db,self.record(-1))
        ingest(self.db,self.record(6,label='1天前'))
        ingest(self.db,self.record(0,'b',status='failed'))
        r=self.summary()
        self.assertEqual((r['confirmed'],r['unknown'],r['status']),(0,1,'partial'))
        self.assertEqual(r['checks'][-1]['status'],'failed')

    def test_daily_skip_and_stop(self):
        first = self.record(status='partial')
        first['quality']['reason']='coverage_incomplete'
        ingest(self.db,first)
        def fail(args,folder):
            folder.mkdir(parents=True)
            (folder/'review.json').write_text(json.dumps(self.record(kw=args.keyword,status='failed')))
        with patch('xhs_daily.review', side_effect=fail) as search:
            self.assertEqual(daily(self.data,self.end),2)
            self.assertEqual(daily(self.data,self.end),2)
            self.assertEqual(search.call_count,1)
            self.assertEqual(search.call_args.args[0].keyword,'b')
        self.assertEqual(self.summary()['unique'],1)
