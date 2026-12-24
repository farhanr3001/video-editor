"""Dropping media or a moved clip below the lowest audio lane makes a new lane, also when the lanes fill the panel."""
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt
from PySide6.QtGui import QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from kinetic_cut.model import MediaItem, Project, TimelineItem


class NewAudioLaneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from kinetic_cut.ui import MainWindow
        self.w = MainWindow(); self.w.autosave_timer.stop(); self.w.resize(1400, 950); self.w.show(); self.addCleanup(self.close)

    def close(self): self.w.dirty = False; self.w.close(); self.w.deleteLater(); self.app.processEvents()

    def load(self, count):
        lanes = [f'audio_{n + 1}' for n in range(count)]
        p = Project(media=[MediaItem('s', 'C:/x/song.mp3', 'audio', 'song', 20.), MediaItem('v', 'C:/x/v.mp4', 'video', 'v', 20., 1920, 1080)], audio_tracks=lanes,
                    timeline=[TimelineItem('i' + lane, 's', lane, 0., 8., role='music') for lane in lanes])
        for media in p.media: media.has_audio = True
        self.w.set_project(p); self.settle(); t = self.w.timeline; t.audio_scroll.setValue(t.audio_scroll.maximum()); return t

    def settle(self):
        for _ in range(4): self.app.processEvents()

    def over(self, t, media, pos):
        mime = QMimeData(); mime.setData('application/x-kinetic-media-id', media.encode()); t.dragMoveEvent(QDragMoveEvent(pos.toPoint(), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)); return mime

    def test_the_bottom_edge_makes_one_lane_with_any_number_of_lanes(self):
        for count in (1, 2, 5):
            for media in 'sv':
                with self.subTest(lanes=count, media=media):
                    t = self.load(count); pos = QPointF(t.x_for_time(2.), t._sections()['audio'].bottom() - 4)
                    for _ in range(3): mime = self.over(t, media, pos); self.assertEqual(t.incoming_drop[1], '__new_audio')        # It does not flicker while held there.
                    steps = len(self.w._history); t.dropEvent(QDropEvent(pos, Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)); self.settle(); p = self.w.project
                    self.assertEqual(len(p.audio_tracks), count + 1); self.assertEqual(len(self.w._history), steps + 1); self.assertEqual([i.media_id for i in p.timeline if i.track == p.audio_tracks[-1]], [media])
                    self.assertTrue(all(i.duration == 8. for i in p.timeline if i.id.startswith('iaudio')), 'nothing was overwritten')

    def test_the_middle_of_a_lane_is_still_that_lane_and_leaving_adds_nothing(self):
        t = self.load(2); low = QPointF(t.x_for_time(9.), t._sections()['audio'].bottom() - 4); self.over(t, 's', low); self.over(t, 's', low - QPointF(0, 75)); self.over(t, 's', low - QPointF(0, 31))
        self.assertEqual(t.incoming_drop[1], 'audio_2'); t.clear_incoming(); self.assertEqual(self.w.project.audio_tracks, ['audio_1', 'audio_2'])

    def test_held_at_the_bottom_scrolls_to_lanes_further_down_first(self):
        t = self.load(6); t.audio_scroll.setValue(0); self.assertGreater(t.audio_scroll.maximum(), 0); pos = QPointF(t.x_for_time(9.), t._sections()['audio'].bottom() - 4); self.over(t, 's', pos); self.assertNotEqual(t.incoming_drop[1], '__new_audio')
        for _ in range(60): self.over(t, 's', pos)
        self.assertEqual(t.incoming_drop[1], '__new_audio')

    def test_moving_a_clip_to_the_bottom_edge_makes_a_lane(self):
        t = self.load(3); r = t.item_rect(self.w.project.item_by_id('iaudio_3')); start = QPoint(round(r.left() + 60), round(r.center().y())); view = t.viewport(); low = round(t._sections()['audio'].bottom() - 4)
        QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, start); QTest.mouseMove(view, start + QPoint(12, 0)); QTest.mouseMove(view, QPoint(start.x() + 14, low)); QTest.mouseMove(view, QPoint(start.x() + 15, low))
        QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, QPoint(start.x() + 15, low)); self.settle(); p = self.w.project
        self.assertEqual(p.audio_tracks.index(p.item_by_id('iaudio_3').track), len(p.audio_tracks) - 1); self.assertNotEqual(p.item_by_id('iaudio_3').track, 'audio_3')


if __name__ == '__main__': unittest.main()
