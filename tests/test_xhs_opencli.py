import sys
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'collect'))
import xhs_opencli as x


class Search(unittest.TestCase):
    @patch.object(x.Path, 'mkdir')
    @patch.object(x.Path, 'is_file', return_value=True)
    @patch.object(x, 'browser', return_value=b'{"id":"test-tab"}')
    @patch.object(x.subprocess, 'run')
    def test_filter_and_cleanup(self, run, browser, *_):
        run.return_value = Mock(returncode=0, stdout=b'{"ok":true,"data":[{}]}')
        with x.search_tab('示例') as tab:
            self.assertEqual(tab, 'test-tab')
            self.assertEqual(run.call_args.args[0][-4:], ['--sort','latest','--publish-time','week'])
        browser.assert_called_with('close/test-tab')
        run.return_value = Mock(returncode=1, stdout=b'{}')
        with self.assertRaises(RuntimeError):
            with x.search_tab('示例'):
                self.fail('failed searches must stop')
        self.assertEqual(browser.call_count, 4)
