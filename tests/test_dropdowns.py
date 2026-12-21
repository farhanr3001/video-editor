"""Drop-down lists open below (or, without room, above) their box and never cover it; the Inspector's empty state.

Owner rule, 21 December 2026: every drop-down in the app opens like a menu, below its button. The app stylesheet's
`combobox-popup: 0` gives every QComboBox that behaviour; these tests open real drop-downs in the editor and its
windows in all three themes and fail if any list sits on top of its box.
"""
import os
import re
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QEvent, QRect, QThreadPool
from PySide6.QtWidgets import QApplication, QComboBox

ROOT = Path(__file__).resolve().parents[1]
THEMES = ('default', 'final_cut_obsidian', 'ableton_gray')


def overlap(combo):
    """Rows of the open list that sit over the box itself (0 when the list opens clear of it)."""
    view = combo.view(); popup = view.window()
    if not popup.isVisible(): return None
    box = QRect(combo.mapToGlobal(combo.rect().topLeft()), combo.size())
    shown = QRect(popup.mapToGlobal(popup.rect().topLeft()), popup.size())
    # Qt starts a below-list on the box's last pixel row, so 2 px of contact is the normal 'opens below'.
    return max(0, min(box.bottom(), shown.bottom()) - max(box.top(), shown.top()) + 1 - 2)


class StylesheetRule(unittest.TestCase):
    def test_every_theme_opens_lists_below_and_nothing_overrides_it(self):
        from kinetic_cut.theme import get_theme_stylesheet
        for theme in THEMES:
            self.assertRegex(get_theme_stylesheet(theme), r'QComboBox \{ combobox-popup: 0;', theme)
        offenders = []
        for path in (ROOT / 'kinetic_cut').glob('*.py'):
            text = path.read_text(encoding='utf-8', errors='replace')
            if re.search(r'combobox-popup\s*:\s*1', text): offenders.append(path.name + ': combobox-popup: 1')
            for line in text.splitlines():
                if re.search(r'combo\w*\.setStyle\(|QComboBox\([^)]*\)\.setStyle\(', line, re.I): offenders.append(path.name + ': ' + line.strip()[:80])
        self.assertEqual(offenders, [], 'A drop-down must use the shared rule in theme.py')


class OpenLists(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.TemporaryDirectory(); os.environ['KINETIC_CUT_HOME'] = cls.home.name
        cls.app = QApplication.instance() or QApplication([]); cls.app.setStyle('Fusion')

    @classmethod
    def tearDownClass(cls): cls.home.cleanup()

    def setUp(self):
        from kinetic_cut.ui import MainWindow
        self.w = MainWindow(); self.w.autosave_timer.stop(); self.w.resize(1200, 760); self.w.show(); self.app.processEvents()

    def tearDown(self):
        self.w.close(); QThreadPool.globalInstance().waitForDone(10000); self.w.deleteLater()
        self.app.sendPostedEvents(None, QEvent.DeferredDelete); self.app.processEvents()

    def check(self, combos, where):
        opened = 0
        for combo in combos:
            if not combo.isVisible() or not combo.isEnabled() or combo.count() < 2: continue
            combo.showPopup(); self.app.processEvents()
            rows = overlap(combo); combo.hidePopup(); self.app.processEvents()
            if rows is None: continue
            opened += 1
            self.assertEqual(rows, 0, f'{where}: the list of "{combo.currentText()}" ({type(combo).__name__}) covers its box')
        return opened

    def test_editor_and_deliver_page_lists_open_clear_of_their_box_in_every_theme(self):
        from kinetic_cut.workspace import set_page
        for theme in THEMES:
            self.w.apply_theme(theme, save=False); self.app.processEvents()
            total = 0
            for page in (0, 1):
                set_page(self.w, page); self.app.processEvents()
                total += self.check(self.w.findChildren(QComboBox), f'{theme} page {page}')
            set_page(self.w, 0); self.app.processEvents()
            self.assertGreaterEqual(total, 4, theme)          # preview quality, safe zone, timeline picker, render settings at least

    def test_window_lists_open_clear_of_their_box(self):
        from kinetic_cut.settings_dialog import SettingsDialog
        from kinetic_cut.downloader_dialog import MediaDownloaderDialog
        from kinetic_cut.ui import ExportDialog
        total = 0
        for make in (SettingsDialog, MediaDownloaderDialog, ExportDialog):
            try: dialog = make(self.w)
            except TypeError: continue
            dialog.show(); self.app.processEvents()
            total += self.check(dialog.findChildren(QComboBox), make.__name__)
            dialog.close(); dialog.deleteLater(); self.app.processEvents()
        self.assertGreaterEqual(total, 2)


class InspectorEmptyState(unittest.TestCase):
    def test_nothing_selected_shows_the_video_tab_with_an_explanation(self):
        from kinetic_cut.ui import MainWindow
        from PySide6.QtWidgets import QLabel
        app = QApplication.instance() or QApplication([])
        w = MainWindow(); w.autosave_timer.stop(); w.show(); app.processEvents()
        try:
            inspector = w.inspector
            inspector.tabs.setCurrentIndex(3); inspector.select(''); app.processEvents()
            self.assertEqual(inspector.tabs.currentIndex(), 0)
            self.assertTrue(inspector.tabs.isTabEnabled(0))
            self.assertIs(inspector.video_stack.currentWidget(), inspector.empty_page)
            text = ' '.join(label.text() for label in inspector.empty_page.findChildren(QLabel))
            for words in ('No clip selected', 'Select a clip', 'Video', 'Audio', 'Effects', 'Colours'): self.assertIn(words, text)
        finally:
            w.close(); QThreadPool.globalInstance().waitForDone(10000); w.deleteLater(); app.processEvents()


if __name__ == '__main__':
    unittest.main()
