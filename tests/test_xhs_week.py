from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "collect"))
from xhs_week import rank


class Ranking(unittest.TestCase):
    def test_only_in_window(self):
        rows = [dict(likes=n, time_status=s) for n, s in
                [(4, "confirmed"), (499, "unknown"), (100, "confirmed"), (130, "confirmed")]]
        self.assertEqual(rank(rows, 100, 2), [rows[3], rows[2]])
        self.assertEqual(rank(rows, 100, 0), [])

    def test_relevance_before_likes(self):
        rows = [dict(likes=500, title="other", time_status="confirmed"),
                dict(likes=120, title="example", time_status="confirmed")]
        self.assertEqual(rank(rows, 100, 1, "example"), [rows[1]])
