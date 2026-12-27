"""The AI Assistant window: each app's state comes from its own settings file, and nothing is called connected before it spoke."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QEvent, QThreadPool
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from kinetic_cut import assistant, assistant_ui as ui
from kinetic_cut.ai_logos import LOGOS


class AssistantWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from kinetic_cut.ui import MainWindow
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup); self.home = Path(folder.name); ui._read.clear()
        for patcher in (patch.dict(os.environ, APPDATA=str(self.home / 'AppData'), CODEX_HOME=str(self.home / '.codex'), CLAUDE_CONFIG_DIR=str(self.home)), patch('pathlib.Path.home', return_value=self.home), patch('kinetic_cut.config.save_settings')): patcher.start(); self.addCleanup(patcher.stop)
        self.w = MainWindow(); self.w.autosave_timer.stop(); self.c = self.w.assistant_connection; self.c.config['port'] = 0; self.c.start(); self.addCleanup(self.close); self.c.show(); self.d = self.c.dialog

    def close(self):
        self.d.close(); self.c.stop(); self.w.close(); QThreadPool.globalInstance().waitForDone(10000); self.w.deleteLater(); self.app.sendPostedEvents(None, QEvent.DeferredDelete)

    def state(self, key): return ui.state(next(a for a in ui.APPS if a.key == key), self.c)
    def word(self, key): self.d.refresh(); return self.d.rows[key].word.text()
    def write(self, path, text): path.parent.mkdir(parents=True, exist_ok=True); path.write_text(text, encoding='utf-8'); ui._read.clear()

    def test_nothing_is_set_up_at_first(self):
        self.assertEqual({k: self.word(k) for k in self.d.rows}, dict.fromkeys(('claude', 'codex', 'antigravity'), 'Not connected')); self.assertEqual(self.d.rows['codex'].detail.text(), 'Not found on this PC'); self.assertIn('waiting', self.d.status.text()); self.assertFalse(any(r.ready_word.isVisibleTo(r) for r in self.d.rows.values()))

    def test_connect_writes_the_app_settings_and_says_what_to_do_next(self):
        other = self.home / 'AppData/Claude/claude_desktop_config.json'; self.write(other, '{"mcpServers": {"mine": {"command": "keep"}}}')
        with patch('kinetic_cut.assistant.register_antigravity', lambda: assistant.__dict__['antigravity_config'] and self.write(self.home / '.gemini/config/mcp_config.json', assistant.antigravity_snippet())):
            for key in ('claude', 'codex', 'antigravity'):
                row = self.d.rows[key]; self.assertEqual(row.button.text(), 'Connect'); row.button.click(); self.assertEqual((self.word(key), row.ready_word.isVisibleTo(row), row.button.isVisibleTo(row)), ('Not connected', True, False)); self.assertIn(row.app.after, self.d.notice_text.text())
        self.assertIn('mine', json.loads(other.read_text(encoding='utf-8'))['mcpServers']); self.assertTrue(self.d.auto.isChecked())

    def test_claude_code_set_up_in_a_terminal_counts_as_claude(self):
        self.write(self.home / '.claude.json', assistant.claude_snippet()); self.assertEqual(self.state('claude'), ui.READY)

    def test_old_or_broken_settings_are_told_apart(self):
        path = self.home / 'AppData/Claude/claude_desktop_config.json'; self.write(path, '{"mcpServers": {"kinetic-cut": {"command": "C:/old/KineticCut.exe", "args": ["--mcp-bridge"]}}}')
        self.assertEqual((self.word('claude'), self.d.rows['claude'].button.text()), ('Not connected', 'Update')); self.assertFalse(self.d.rows['claude'].ready_word.isVisibleTo(self.d)); self.write(path, '{oops'); self.assertEqual(self.state('claude'), ui.BROKEN)
        self.d.rows['claude'].button.click(); self.assertIn('was not changed', self.d.notice_text.text()); self.assertEqual(path.read_text(encoding='utf-8'), '{oops')
        self.write(self.home / '.codex/config.toml', assistant.codex_snippet('http://127.0.0.1:1/mcp', 'x' * 40)); self.assertEqual(self.state('codex'), ui.OTHER)

    def test_connected_only_after_the_app_spoke_and_only_for_that_app(self):
        self.assertEqual([ui.which(n) for n in ('claude-ai', 'Claude Desktop', 'claude-code', 'codex-mcp-client', 'antigravity-client', 'cursor')], ['claude', 'claude', 'claude', 'codex', 'antigravity', ''])
        self.c.client_seen('claude-code'); self.c.client = 'claude-code'; self.c.last_seen = time.time(); self.assertEqual((self.word('claude'), self.word('codex')), ('Connected', 'Not connected')); self.assertTrue(self.d.status_icon.isVisible())
        self.c.stop(); self.assertEqual(self.word('claude'), 'Not connected'); self.assertEqual((self.d.status.text(), self.d.toggle.text()), ('The connection is off', 'Turn on'))

    def test_the_bridge_tells_which_app_every_request_is_from(self):
        import concurrent.futures
        from kinetic_cut.mcp_bridge import send_mcp_request
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            job = pool.submit(send_mcp_request, self.c.server.url, self.c.config['token'], dict(jsonrpc='2.0', id=1, method='tools/list'), client='codex-mcp-client'); end = time.time() + 10
            while not job.done() and time.time() < end: self.app.processEvents()
        self.assertIn('codex-mcp-client', self.c.clients); self.assertEqual(self.c.client, 'codex-mcp-client'); self.assertEqual(self.word('codex'), 'Connected')

    def test_instructions_are_complete_and_hold_no_key(self):
        self.d.copy_button.click(); text = QApplication.clipboard().text(); entry = assistant.claude_config()
        for part in (entry['command'], '--mcp-bridge', assistant.claude_snippet(), assistant.claude_code_command(), '[mcp_servers.kinetic_cut]', 'backup', 'get_state'): self.assertIn(part, text)
        self.assertNotIn(self.c.config['token'], text); self.assertIn('Paste', self.d.notice_text.text())

    def test_menus_logos_and_themes(self):
        for key, svg in LOGOS.items(): self.assertTrue(QSvgRenderer(svg.encode()).isValid(), key)
        for row in self.d.rows.values(): menu = row.menu(); self.assertGreaterEqual(len([a for a in menu.actions() if a.text()]), 2); menu.close()
        for theme in ('final_cut_obsidian', 'ableton_gray', 'default'): self.w.apply_theme(theme, save=False); self.d.refresh(); self.assertTrue(all(not r.logo.pixmap().isNull() and r.mark.toolTip() for r in self.d.rows.values()))
        self.d.show_activity(); self.assertTrue(self.d.log.isVisibleTo(self.d)); self.assertIn('enabled', self.d.log.toPlainText())


if __name__ == '__main__': unittest.main()
