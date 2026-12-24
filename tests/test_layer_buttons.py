"""The lock, eye, mute and hide buttons at the left of every timeline layer."""
import os, unittest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter
from PySide6.QtWidgets import QApplication, QToolTip
from kinetic_cut.model import Caption, Project
from kinetic_cut.theme import PALETTES
from kinetic_cut.timeline import TimelineWidget


class LayerButtonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.t = TimelineWidget(); self.t.resize(900, 600); self.p = Project(captions=[Caption('c', 0., 1., 'Hi')]); self.t.set_project(self.p); self.t.show(); self.app.processEvents()

    def tearDown(self): self.t.close(); self.t.deleteLater(); self.app.processEvents()

    def buttons(self, track): return [*self.t.header_controls(track), self.t.hide_control(track)]

    def mouse(self, kind, pos, button=Qt.NoButton):
        event = QMouseEvent(kind, pos, QPointF(self.t.viewport().mapToGlobal(pos)), button, button, Qt.NoModifier)
        {QEvent.MouseMove: self.t.mouseMoveEvent, QEvent.MouseButtonPress: self.t.mousePressEvent, QEvent.MouseButtonRelease: self.t.mouseReleaseEvent}[kind](event)

    def test_nothing_overlaps_at_any_layer_height(self):
        for height in (28, 38, 45, 46, 62, 140):
            for section in ('video', 'audio', 'subtitle'): self.t.section_track_heights[section] = height
            self.t._range()
            for track in ('video_1', 'audio_1', 'subtitle_1'):
                row = self.t.track_rect(track); shown = self.buttons(track) + ([self.t.meter_rect(track)] if track == 'audio_1' else [])
                for n, rect in enumerate(shown):
                    self.assertTrue(row.contains(rect), (height, track, n)); self.assertLess(rect.right(), self.t.LABEL_WIDTH); self.assertGreaterEqual(rect.height(), 12)
                    if self.t._titled(track): self.assertGreaterEqual(rect.top(), row.top() + 26)
                    for other in shown[n + 1:]: self.assertFalse(rect.intersects(other), (height, track))

    def test_hover_tooltip_press_and_leave(self):
        at = self.t.header_controls('audio_1')[1].center(); self.mouse(QEvent.MouseMove, at)
        self.assertEqual(self.t.header_hover, ('audio_1', 'muted')); self.assertEqual(self.t.viewport().cursor().shape(), Qt.PointingHandCursor); self.assertTrue(self.t._header_tip_timer.isActive())
        self.assertIn('Mute', self.t.header_tip(self.t.header_hover))
        self.mouse(QEvent.MouseButtonPress, at, Qt.LeftButton); self.assertTrue(self.p.track_states['audio_1']['muted']); self.assertEqual(self.t.header_pressed, ('audio_1', 'muted'))
        self.assertIn('Unmute', self.t.header_tip(self.t.header_hover)); self.mouse(QEvent.MouseButtonRelease, at, Qt.LeftButton); self.assertIsNone(self.t.header_pressed)
        self.t.leaveEvent(QEvent(QEvent.Leave)); self.assertIsNone(self.t.header_hover); self.assertFalse(self.t._header_tip_timer.isActive())

    def test_rest_hover_press_and_on_look_different_in_every_theme(self):
        def look(palette):
            self.t._theme_palette = palette; rect = self.t.header_controls('audio_1')[1]
            image = QImage(self.t.LABEL_WIDTH, self.t.viewport().height(), QImage.Format_RGB32); image.fill(0); p = QPainter(image); self.t.paint_track_header(p, 'audio_1'); p.end()
            return image.pixelColor(round(rect.left()) + 4, round(rect.top()) + 4).name()
        button = ('audio_1', 'muted')
        for name, palette in PALETTES.items():
            seen = []
            for hover, pressed, muted in ((None, None, False), (button, None, False), (button, button, False), (None, None, True), (button, None, True)):
                self.t.header_hover, self.t.header_pressed = hover, pressed; self.p.track_states.setdefault('audio_1', {})['muted'] = muted; seen.append(look(palette))
            self.assertEqual(len(set(seen)), 5, (name, seen))


if __name__ == '__main__': unittest.main()
