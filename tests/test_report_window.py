import argparse
import csv
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "collect"))
import collect_huyou as hy
import collect_weibo2 as wb
from huyou_lib.models import Feed
from report_window import CST, add_options, resolve, weibo_stamp


class Reports(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2025, 1, 3, 10, 30, tzinfo=CST)
        self.parser = argparse.ArgumentParser()
        add_options(self.parser)
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def window(self, *args, full=False):
        return resolve(self.parser.parse_args(args), allow_full=full, now=self.now)

    def test_defaults(self):
        w = self.window()
        self.assertEqual(w, self.window("--days", "7", full=True))
        self.assertEqual(w.end.hour, 12)
        self.assertEqual(w.end - w.start, timedelta(days=7))
        self.assertTrue(w.contains(w.start))
        self.assertFalse(w.contains(w.end))
        self.assertIsNone(self.window(full=True))
        self.assertIsNone(self.window("--days", "0", full=True))

    def test_sunday_noon_across_year(self):
        self.now = datetime(2027, 1, 3, 12, 0, tzinfo=CST)
        w = self.window("--days", "7")
        self.assertEqual(w.start, datetime(2026, 12, 27, 12, 0, tzinfo=CST))
        self.assertTrue(w.contains(w.start))
        self.assertFalse(w.contains(self.now))

    def test_comment_cutoff(self):
        w = self.window()
        rows = [{"created_at": t} for t in (w.start.isoformat(), w.end.isoformat(), "")]
        self.assertEqual(hy.window_comments({"a": rows}, w)["a"], rows[:1])

    def test_overrides(self):
        os.environ["YUQING_CUTOFF"] = "18:30"
        self.assertEqual(self.window().end.day, 2)
        self.assertEqual(self.window("--end", "now").end, self.now)
        self.assertEqual(self.window("--days", "0.5", "--cutoff", "now").start,
                         self.now - timedelta(hours=12))
        with self.assertRaises(ValueError):
            self.window("--start", "2025-01-05", "--end", "2025-01-04")
        self.assertEqual(self.window("--end", "2025-01-01", full=True).end.hour, 0)

    def test_weibo_labels(self):
        self.assertEqual(weibo_stamp("12月26日 12:00", self.now), self.window().start)
        self.assertEqual(weibo_stamp("昨天 09:12", self.now).hour, 9)
        self.assertIsNone(weibo_stamp("", self.now))

    def test_weibo_filter(self):
        cards = [dict(id=str(i), time_raw=label, text="test", comments=0)
                 for i, label in enumerate(["2025-01-01 07:59", "2025-01-01 08:00",
                                            "2025-01-02 08:00", ""])]
        save = Mock()
        with patch.object(sys, "argv", ["script", "--start", "2025-01-01 08:00",
                                       "--end", "2025-01-02 08:00"]), patch.multiple(
                wb, KEYWORDS=["test"], load_cookie=Mock(return_value={}), get=Mock(),
                parse_cards=Mock(return_value=cards), is_person_kw=Mock(return_value=False),
                fetch_hot_queries=Mock(return_value=[]), save_json=save, MAX_PAGES=1), patch.object(wb.time, "sleep"):
            wb.main()
        self.assertEqual([c["id"] for c in save.call_args.args[1]["items"]], ["1"])

    def test_huyou_and_csv(self):
        w = self.window()
        posts = [Feed.from_api({"feedId": i, "score": int(t.timestamp()*1000),
                                "exposureCount": "42"}, sort="new")
                 for i, t in enumerate([w.end, w.start, w.start - timedelta(seconds=1)], 1)]
        api = Mock()
        api.feeds.return_value = SimpleNamespace(items=posts, has_more=False)
        with tempfile.TemporaryDirectory() as tmp:
            args = SimpleNamespace(window=w, out_dir=tmp)
            feeds = hy.fetch_feeds(api, "test", args)
            self.assertEqual([f["feed_id"] for f in feeds], ["2"])
            hy.save(args, {}, feeds, {})
            with (Path(tmp) / "huyou_items.csv").open(encoding="utf-8-sig") as f:
                self.assertEqual(next(csv.DictReader(f))["exposure_count"], "42")
        self.assertIsNone(Feed.from_api({}).exposure_count)
        self.assertEqual(Feed.from_api({"exposureCount": 0}).exposure_count, 0)
