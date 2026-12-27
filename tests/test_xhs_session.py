import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "collect"))
import collect_xhs as x
import xhs_session as session
from report_window import Window, local_date


class SessionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.w = Window(local_date("2026-01-01"), local_date("2026-01-08"))

    def test_browser_wall(self):
        with patch.object(session, "open_page", return_value={"blocked": "登录后查看搜索结果"}):
            x.run(self.w, self.folder, Mock(), 0, browser=True)
        q = json.loads((self.folder / "xhs_quality.json").read_text())
        self.assertEqual(q["reason"], "login")
        self.assertFalse((self.folder / "xhs_raw.json").exists())

    def test_alert(self):
        with patch.object(session.subprocess, "run") as send, patch.object(sys, "platform", "darwin"):
            session.notify(self.folder, dict(status="failed", reason="login", stage="search", finished="now"))
            send.assert_called_once()
        self.assertEqual(json.loads((self.folder / "xhs_alert.json").read_text())["reason"], "login")

    @patch.object(x.time, "sleep")
    @patch.object(x, "KEYWORDS", ["example", "demo"])
    @patch.object(x, "is_person_kw", return_value=False)
    def test_resume(self, person, sleep):
        api = Mock()
        def note(n):
            return True, "", [dict(id=n, xsec_token="test", note_card={"interact_info": {"comment_count": 1}})]
        api.search_some_note.side_effect = [note("1"), (False, "timeout", []), note("2")]
        empty = True, "", {"data": {"comments": []}}
        api.get_note_out_comment.side_effect = [empty, (False, "connection", None), empty]
        def collect(resume, limit=2):
            return x.run(self.w, self.folder, lambda: api, limit, resume=resume)
        self.assertEqual(collect(False), 2)
        self.assertEqual(collect(True, 1), 2)
        self.assertEqual(collect(True), 2)
        self.assertEqual(collect(True), 0)
        self.assertEqual(api.search_some_note.call_count, 3)
        self.assertEqual(api.get_note_out_comment.call_count, 3)
        q = json.loads((self.folder / "xhs_quality.json").read_text())
        self.assertEqual((q["reused_searches"], q["reused_comments"]), (2, 1))
        self.assertFalse((self.folder / "xhs_checkpoint.json").exists())

    def test_expired(self):
        path = self.folder / "checkpoint.json"
        with patch.object(session.time, "time", return_value=1):
            session.Checkpoint(path, [], False).save()
        with self.assertRaises(ValueError):
            session.Checkpoint(path, [], True)

    def test_filter_required(self):
        with patch.object(session, "open_page", return_value={"week": False, "cards": [{}]}):
            with self.assertRaisesRegex(RuntimeError, "week_filter_required"):
                session.check_page("test", True)

    def test_rounded_date(self):
        from xhs_quality import card_status
        now = local_date("2026-01-07 12:00")
        self.assertEqual(card_status("6天前", now, self.w), "unknown")
        self.assertEqual(card_status("昨天 22:16", now, self.w), "confirmed")
        self.assertEqual(card_status("8天前", now, self.w), "outside")
