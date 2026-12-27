import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "collect"))
import collect_xhs as x
from report_window import Window, local_date


class Platforms(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "data"
        self.folder.mkdir()
        self.raw = self.folder / "xhs_raw.json"
        self.raw.write_text('{"items":[]}')
        self.window = Window(local_date("2025-01-01"), local_date("2025-01-08"))
        self.api = Mock()
        note = dict(id="sample", xsec_token="test", note_card={"interact_info": {"comment_count": 3}})
        self.api.search_some_note.return_value = True, "", [note, note]
        self.api.get_note_out_comment.return_value = True, "", {"data": {"comments": [{"content": "demo"}]}}

    def collect(self):
        with patch.object(x.time, "sleep"), patch.object(x, "KEYWORDS", ["test"]), patch.object(x, "is_person_kw", return_value=False):
            x.run(self.window, self.folder, lambda: self.api, 1)
        return json.loads((self.folder / "xhs_quality.json").read_text())

    def test_login(self):
        self.api.bootstrap.side_effect = RuntimeError("登录已过期")
        self.assertEqual(self.collect()["reason"], "login")
        self.api.search_some_note.assert_not_called()
        self.assertEqual(self.raw.read_text(), '{"items":[]}')

    def test_restricted(self):
        self.api.get_note_out_comment.return_value = False, "429", None
        q = self.collect()
        self.assertEqual((q["status"], q["failed"], q["reason"]), ("partial", 1, "restricted"))
        self.assertEqual(self.raw.read_text(), '{"items":[]}')
        self.assertTrue((self.folder / "xhs_partial.json").exists())

    def test_cache_and_unknown(self):
        q = self.collect()
        self.assertEqual((q["unknown_time"], q["duplicates"], q["sampled"]), (1, 1, 1))
        self.assertEqual(self.collect()["cached"], 1)
        self.api.get_note_out_comment.assert_called_once()

    def test_window(self):
        self.api.search_some_note.return_value = True, "", [
            dict(id=i, note_card={"time": f"2025-01-{i} 00:00"}) for i in ("01", "08")]
        q = self.collect()
        self.assertEqual((q["confirmed"], q["outside"]), (1, 1))

    def test_error_vs_empty_comments(self):
        self.api.get_note_out_comment.return_value = True, "", {"data": {"comments": []}}
        self.assertEqual(self.collect()["empty"], 1)
        self.api.get_note_out_comment.return_value = True, "", {"data": {}}
        self.assertEqual(self.collect()["failed"], 1)

    def test_search_failure(self):
        self.api.search_some_note.return_value = False, "验证码", []
        self.assertEqual(self.collect()["reason"], "restricted")
        self.api.search_some_note.assert_called_once()
        self.api.get_note_out_comment.assert_not_called()

    def test_search_permission(self):
        self.api.search_some_note.return_value = False, "您当前登录的账号没有权限访问", []
        q = self.collect()
        self.assertEqual((q["stage"], q["reason"]), ("search", "permission_denied"))
        self.assertIn("无需重复扫码", q["action"])
        self.api.search_some_note.assert_called_once()
        self.api.get_note_out_comment.assert_not_called()
        self.assertEqual(x.reason("登录检查 timeout"), "network")
        self.assertEqual(x.reason("登录已过期"), "login")

    def test_empty(self):
        self.api.search_some_note.return_value = True, "", []
        self.assertEqual(self.collect()["status"], "no_candidates")
        self.assertEqual(self.raw.read_text(), '{"items":[]}')

    def test_digest_missing_platform(self):
        dest = self.folder.parent / "collect"
        dest.mkdir()
        shutil.copy(ROOT / "collect/digest.py", dest)
        self.api.bootstrap.side_effect = RuntimeError("login")
        self.collect()
        subprocess.run([sys.executable, str(dest / "digest.py")], check=True)
        text = (self.folder / "digest.md").read_text()
        self.assertIn("不引用旧快照", text)
        self.assertIn("数据不可用", text)

    def test_douyin(self):
        with patch.object(os, "chdir"):
            import collect_douyin as dy
        save = Mock()
        fake = Mock()
        fake.search_general_work.return_value = {"data": [{"aweme_info": {"aweme_id": "demo", "create_time": self.window.start.timestamp()}},
            {"aweme_info": {"aweme_id": "late", "create_time": self.window.end.timestamp()}}]}
        with patch.multiple(dy, KEYWORDS=["demo"], DouyinAPI=fake, DouyinAuth=Mock(),
                            load_cookie=Mock(return_value={}), is_person_kw=Mock(return_value=False),
                            save_json=save, write_items_csv=Mock()), patch.object(dy.time, "sleep"):
            dy.main(self.window)
        self.assertEqual(len(save.call_args.args[1]["items"]), 1)
