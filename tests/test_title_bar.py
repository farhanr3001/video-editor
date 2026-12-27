"""Pop-up windows get theme-coloured native title bars; the editor window and frameless windows are left alone.

Owner request, 21 December 2026: only the title bar's colours change; the native Windows frame (move, resize,
snap, maximise, close) stays. On a real Windows desktop the test also checks that Windows still reports the
resize edges, caption and close button for a themed window (WM_NCHITTEST), with the window off-screen.
"""
import os
import sys
import tempfile
import unittest

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QWidget

THEMES = ('default', 'final_cut_obsidian', 'ableton_gray')


def wait(ms):
    loop = QEventLoop(); QTimer.singleShot(ms, loop.quit); loop.exec()


class TitleBarColours(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('KINETIC_CUT_HOME', tempfile.mkdtemp())
        cls.app = QApplication.instance() or QApplication([])

    def test_each_theme_colours_the_bar_like_the_window_body(self):
        from kinetic_cut.theme import get_active_theme_palette
        from kinetic_cut import title_bar
        for theme in THEMES:
            p = get_active_theme_palette(theme)
            caption, text, border, dark = title_bar.colours(p)
            self.assertEqual((caption, text, border), (p['bg_panel'], p['text_main'], p['border_subtle']), theme)
            self.assertEqual(dark, theme != 'ableton_gray', theme)      # light grey theme gets dark buttons and text
        self.assertEqual(title_bar._colorref('#112233'), 0x332211)

    def test_windows_with_their_own_header_have_no_windows_bar(self):
        from PySide6.QtCore import QPoint
        from kinetic_cut import title_bar
        from kinetic_cut.social_ui import SocialDialog
        dialog = SocialDialog(None, 'Own header', 'Test'); dialog.setAttribute(Qt.WA_ShowWithoutActivating); dialog.setGeometry(-5000, -5000, 420, 300); dialog.show(); wait(60)
        self.addCleanup(dialog.close); self.assertTrue(dialog.windowFlags() & Qt.FramelessWindowHint); self.assertFalse(title_bar.wants_theme_bar(dialog))
        self.assertEqual(dialog.geometry().topLeft(), dialog.frameGeometry().topLeft())
        edge = next(e for e in dialog.own_bar.edges if (e.x_side, e.y_side) == (1, 1))
        before = dialog.size(); edge.start = (QPoint(0, 0), dialog.geometry())
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QMouseEvent
        def drag(x, y): edge.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, QPointF(0, 0), QPointF(x, y), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
        drag(50, 40); self.assertEqual((dialog.width(), dialog.height()), (before.width() + 50, before.height() + 40)); drag(-4000, -4000); self.assertGreaterEqual(dialog.width(), dialog.minimumSizeHint().width())
        dialog.setFixedSize(300, 200); wait(20); self.assertFalse(any(e.isVisible() for e in dialog.own_bar.edges))

    def test_which_windows_are_themed(self):
        from kinetic_cut import title_bar
        main = QWidget(); main.setProperty('kineticMainWindow', True)
        dialog = QDialog(main); tool = QWidget(None, Qt.Tool); bare = QWidget()
        frameless = QDialog(main, Qt.FramelessWindowHint); popup = QWidget(None, Qt.Popup); child = QWidget(dialog)
        self.assertFalse(title_bar.wants_theme_bar(main))
        self.assertTrue(title_bar.wants_theme_bar(dialog)); self.assertTrue(title_bar.wants_theme_bar(tool)); self.assertTrue(title_bar.wants_theme_bar(bare))
        for widget in (frameless, popup, child): self.assertFalse(title_bar.wants_theme_bar(widget))

    def test_shown_dialogs_follow_the_theme_and_theme_changes(self):
        from kinetic_cut.theme_widgets import apply_application_theme
        main = QWidget(); main.setProperty('kineticMainWindow', True); main.setGeometry(-6000, -6000, 200, 100)
        apply_application_theme('ableton_gray')
        dialog = QDialog(main); dialog.setAttribute(Qt.WA_ShowWithoutActivating); dialog.setGeometry(-5000, -5000, 420, 180)
        try:
            dialog.show(); wait(80)
            from kinetic_cut import title_bar
            if not QApplication.instance().property('kineticTitleBarHook'): title_bar.window_shown(dialog)   # the Windows hook's job
            self.assertEqual(dialog.property('kineticTitleBar'), 'ableton_gray')
            apply_application_theme('final_cut_obsidian'); wait(30)
            self.assertEqual(dialog.property('kineticTitleBar'), 'final_cut_obsidian')
            hidden = QDialog(main); hidden.setGeometry(-5000, -5000, 300, 120); hidden.setAttribute(Qt.WA_ShowWithoutActivating)
            hidden.show(); wait(30); title_bar.window_shown(hidden); hidden.hide(); apply_application_theme('default')
            self.assertIsNone(hidden.property('kineticTitleBar'))                    # marked stale while hidden
            hidden.show(); wait(50)
            if not QApplication.instance().property('kineticTitleBarHook'): title_bar.window_shown(hidden)
            self.assertEqual(hidden.property('kineticTitleBar'), 'default')         # recoloured when shown again
            hidden.close()
            if sys.platform == 'win32' and QApplication.platformName() == 'windows':
                import ctypes, ctypes.wintypes as wt
                u32 = ctypes.windll.user32; hwnd = int(dialog.winId())
                dialog.resize(600, 260); wait(80); self.assertEqual((dialog.width(), dialog.height()), (600, 260))
                r = wt.RECT(); u32.GetWindowRect(hwnd, ctypes.byref(r)); mid = (r.top + r.bottom) // 2
                hit = lambda x, y: u32.SendMessageW(hwnd, 0x84, 0, (y & 0xFFFF) << 16 | (x & 0xFFFF))
                # Native frame: left/right/bottom resize edges, a draggable caption and the close button.
                self.assertEqual(hit(r.left + 2, mid), 10); self.assertEqual(hit(r.right - 3, mid), 11)
                self.assertEqual(hit((r.left + r.right) // 2, r.bottom - 3), 15)
                self.assertEqual(hit(r.left + 80, r.top + 15), 2); self.assertEqual(hit(r.right - 20, r.top + 15), 20)
        finally:
            dialog.close(); main.close(); apply_application_theme('default')


if __name__ == '__main__':
    unittest.main()
