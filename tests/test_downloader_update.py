"""The video downloader offers its own update and only switches to a file that matches the release checksum."""
import hashlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('KINETIC_CUT_HOME', tempfile.mkdtemp(prefix='kc-downloader-update-'))

from kinetic_cut import downloader_update as U


class Reply(io.BytesIO):
    def __init__(self, data, url=''):
        super().__init__(data); self.headers = {'Content-Length': str(len(data))}; self.url = url
    def geturl(self): return self.url
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


class DownloaderUpdate(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        patcher = patch.object(U, 'folder', return_value=self.home / 'downloader'); patcher.start(); self.addCleanup(patcher.stop)
        U._checked = None

    def release(self, program=b'new downloader', listed=None):
        digest = listed or hashlib.sha256(program).hexdigest()
        sums = f'{"0" * 64}  yt-dlp\n{digest}  yt-dlp.exe\n'.encode()
        return lambda url, timeout: Reply(sums if url.endswith(U.SUMS) else program)

    def test_versions_compare_by_date(self):
        self.assertTrue(U.newer('2026.12.12', '2026.09.16'))
        self.assertTrue(U.newer('2026.12.12', '2026.09.16.232911'))
        self.assertFalse(U.newer('2026.09.16', '2026.09.16.232911'))
        self.assertFalse(U.newer('', '2026.09.16'))

    def test_offers_only_a_newer_release_and_asks_once_an_hour(self):
        asked = []
        def reply(url, timeout): asked.append(url); return Reply(b'{"tag_name": "2099.01.02"}')
        with patch.object(U, '_open', reply), patch.object(U, 'built_in_version', return_value='2026.09.16'):
            self.assertEqual(U.available(), '2099.01.02'); self.assertEqual(U.available(), '2099.01.02')
        self.assertEqual(len(asked), 1)
        U._checked = None
        with patch.object(U, '_open', reply), patch.object(U, 'built_in_version', return_value='2099.01.02'):
            self.assertEqual(U.available(), '')

    def test_no_connection_or_a_strange_answer_offers_nothing(self):
        def offline(url, timeout): raise OSError('offline')
        with patch.object(U, '_open', offline): self.assertEqual(U.available(), '')
        with patch.object(U, '_open', lambda url, timeout: Reply(b'{"tag_name": "rm -rf"}')): self.assertEqual(U.latest_version(fresh=True), '')

    def test_api_limit_falls_back_to_the_release_page(self):
        def reply(url, timeout):
            if url == U.RELEASE_API: raise OSError('rate limited')
            return Reply(b'', 'https://github.com/yt-dlp/yt-dlp/releases/tag/2099.03.04')
        with patch.object(U, '_open', reply): self.assertEqual(U.latest_version(fresh=True), '2099.03.04')

    @unittest.skipUnless(os.name == 'nt', 'Windows program')
    def test_install_checks_the_file_then_downloads_use_it(self):
        self.assertIsNone(U.program())
        seen = []
        with patch.object(U, '_open', self.release()):
            path = U.install('2099.01.02', seen.append)
        self.assertEqual(path.read_bytes(), b'new downloader'); self.assertEqual(seen[-1], 100)
        self.assertEqual(U.program(), path); self.assertEqual(U.installed_version(), '2099.01.02')
        self.assertFalse((self.home / 'downloader' / 'yt-dlp.exe.part').exists())
        from kinetic_cut import downloader_dialog
        self.assertEqual(downloader_dialog.ytdlp_command(), [str(path)])

    @unittest.skipUnless(os.name == 'nt', 'Windows program')
    def test_a_wrong_file_changes_nothing(self):
        with patch.object(U, '_open', self.release()): U.install('2099.01.02')
        with patch.object(U, '_open', self.release(b'tampered', 'f' * 64)), self.assertRaises(RuntimeError):
            U.install('2099.05.06')
        self.assertEqual((self.home / 'downloader' / 'yt-dlp.exe').read_bytes(), b'new downloader')
        self.assertEqual(U.installed_version(), '2099.01.02')
        with patch.object(U, '_open', self.release()), self.assertRaises(RuntimeError): U.install('../../evil')

    @unittest.skipUnless(os.name == 'nt', 'Windows program')
    def test_cancel_stops_and_leaves_no_part_file(self):
        with patch.object(U, '_open', self.release()), self.assertRaises(InterruptedError):
            U.install('2099.01.02', cancel=lambda: True)
        self.assertIsNone(U.program()); self.assertFalse((self.home / 'downloader' / 'yt-dlp.exe.part').exists())


class UpdateBanner(unittest.TestCase):
    """The Download Media window offers the update and never goes online in tests."""
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        from kinetic_cut.downloader_dialog import MediaDownloaderDialog
        self.app = QApplication.instance() or QApplication([])
        with patch.object(MediaDownloaderDialog, '_run_update') as online:
            self.dialog = MediaDownloaderDialog(None)
        online.assert_not_called()
        self.addCleanup(self.dialog.close)

    def test_banner_appears_only_when_an_update_exists(self):
        d = self.dialog
        self.assertTrue(d.update_bar.isHidden())
        d._update_found('')
        self.assertTrue(d.update_bar.isHidden())
        d._update_found('2099.01.02')
        self.assertFalse(d.update_bar.isHidden()); self.assertIn('2099.01.02', d.update_lbl.text()); self.assertTrue(d.update_btn.isEnabled())

    def test_progress_failure_and_success_are_shown(self):
        d = self.dialog; d._update_found('2099.01.02')
        with patch.object(d, '_run_update') as run:
            d._install_update(); run.assert_called_once_with('2099.01.02')
        self.assertFalse(d.update_btn.isEnabled()); d._update_progress(40); self.assertIn('40%', d.update_btn.text())
        d._update_failed('no connection'); self.assertIn('no connection', d.update_lbl.text()); self.assertTrue(d.update_btn.isEnabled())
        d._update_installed('2099.01.02')
        self.assertTrue(d.update_btn.isHidden()); self.assertIn('updated to 2099.01.02', d.update_lbl.text()); self.assertEqual(d._update_version, '')

    def test_banner_uses_the_theme_colours_of_the_window(self):
        import re
        from kinetic_cut import downloader_dialog
        source = Path(downloader_dialog.__file__).read_text(encoding='utf-8')
        for name in ('updateBar', 'updateText'):
            block = re.search('#' + name + r' \{(.*?)\}', source, re.S).group(1)
            self.assertIn('@', block); self.assertNotRegex(block, r'#[0-9a-fA-F]{6}')          # Theme tokens only, no fixed colours.


if __name__ == '__main__':
    unittest.main()
