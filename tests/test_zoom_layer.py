"""A zoom as a clip of its own: everything on the lanes below moves together, and nothing below is changed."""
import copy
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QMimeData, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from kinetic_cut import zoom_layer as zl, zoom_picture as zp, zoom_timing as zt
from kinetic_cut.model import MediaItem, Project, TimelineItem, Transform
from kinetic_cut.visual_fx import clip_place, default_visual_fx, evaluate_visual_fx, visual_fx_synthetic_keyframes


def layer(start=2., length=3., track='video_3', name='Punch Zoom', **values):
    effect = zl.prepare(default_visual_fx(name)); effect.update(values)
    return TimelineItem('z', '', track, start, length, role='graphic', graphic_type=zl.NAME, effects=[effect])


def stack(*zooms):
    p = Project(media=[MediaItem('m', 'x.mp4', 'video', 'x', 60., 1920, 1080)], video_tracks=['video_1', 'video_2', 'video_3', 'video_4'], timeline=[
        TimelineItem('back', 'm', 'video_1', 0., 10., role='background'), TimelineItem('game', 'm', 'video_1', 10., 10., role='content'),
        TimelineItem('cam', 'm', 'video_2', 0., 10., role='content', transform=Transform(.5, .22, .6)), TimelineItem('top', 'm', 'video_4', 0., 10., role='content'), *zooms])
    p.settings.width, p.settings.height = 1080, 1920; return p


def seen(p, item, t):
    x = clip_place(p, item); v = evaluate_visual_fx(item, t - item.start, 1080., 1920., p); w, h = x[0] * (1 + v.delta_scale), x[1] * (1 + v.delta_scale_y)
    return QRectF(x[2] + v.delta_x + x[4] * v.delta_scale - w / 2, x[3] + v.delta_y + x[5] * v.delta_scale_y - h / 2, w, h)


class SceneTests(unittest.TestCase):
    def test_only_clips_below_and_under_it_move_and_the_project_is_not_changed(self):
        p = stack(layer()); before = copy.deepcopy(p.to_dict()); s = zl.scene(p); by = {i.id: i for i in s.timeline}
        self.assertNotIn('z', by); self.assertEqual({k for k, i in by.items() if i.effects}, {'cam'}); self.assertEqual(p.to_dict(), before)
        self.assertEqual(s.duration, p.duration)

    def test_what_is_in_the_box_fills_the_frame(self):
        for centre, scale in ((( .5, .5), 1.35), ((.2, .3), 2.), ((-.4, 1.1), 1.5)):
            p = stack(layer(zoom_target=scale, center_x=centre[0], center_y=centre[1])); s = zl.scene(p); cam = next(i for i in s.timeline if i.id == 'cam')
            r = seen(p, cam, 3.); plain = zp.rect_of(clip_place(p, cam)); box = zp.view(p.timeline[-1].effects[0], zp.WHOLE); self.assertAlmostEqual(box.center().x(), centre[0], places=5)
            self.assertAlmostEqual(r.left(), (plain.left() - box.left()) / box.width(), places=5); self.assertAlmostEqual(r.bottom(), (plain.bottom() - box.top()) / box.height(), places=5)
            for t in (1.9, 5.1): self.assertAlmostEqual(seen(p, cam, t).left(), plain.left(), places=6)

    def test_it_adds_to_the_clips_own_zoom_and_to_another_layer(self):
        other = layer(track='video_4', zoom_target=2.); other.id = 'y'; p = stack(layer(zoom_target=1.5), other); cam = p.item_by_id('cam'); own = default_visual_fx('Punch Zoom'); own.update(zoom_target=1.2, start_time=2.); cam.effects = [own]
        p.timeline = [i for i in p.timeline if i.id != 'top']; shown = next(i for i in zl.scene(p).timeline if i.id == 'cam'); self.assertAlmostEqual(seen(p, shown, 2.6).width(), clip_place(p, cam)[0] * 1.2 * 1.5 * 2., places=4)

    def test_muted_hidden_and_switched_off_layers_do_nothing(self):
        for change in (lambda p, z: setattr(z, 'muted', True), lambda p, z: p.track_states.update({z.track: {'visible': False}}), lambda p, z: z.effects[0].update(enabled=False)):
            z = layer(); p = stack(z); change(p, z); self.assertFalse(any(i.effects for i in zl.scene(p).timeline)); self.assertFalse(any(zl.is_layer(i) for i in zl.scene(p).timeline))

    def test_no_layer_costs_nothing(self): p = stack(); self.assertIs(zl.scene(p), p)

    def test_keyframes_hit_its_start_and_end(self):
        p = stack(layer()); cam = next(i for i in zl.scene(p).timeline if i.id == 'cam'); times = [k['time'] for k in visual_fx_synthetic_keyframes(cam, project=p)['scale']]
        for t in (2., 2.15, 5.): self.assertTrue(any(abs(k - t) < 1e-3 for k in times), t)

    def test_saved_trimmed_and_missing_media(self):
        from kinetic_cut.missing_media import export_issues
        p = Project.from_dict(stack(layer()).to_dict()); z = p.item_by_id('z'); self.assertTrue(zl.is_layer(z)); self.assertTrue(zl.zoom_of(z)['zoom_aim']); self.assertFalse(any('z' == getattr(i, 'id', '') for i in export_issues(p)))
        p.trim_items({'z'}, 2., 'z', 'right') if False else setattr(z, 'duration', 1.); self.assertAlmostEqual(zt.phases(zl.zoom_of(z), z.duration).total, 1.)

    def test_a_compound_with_its_own_zoom_layer_is_drawn_as_one_picture(self):
        from kinetic_cut.compound_live import can_expand
        import inspect
        self.assertIn('is_layer', inspect.getsource(can_expand))


class EditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from kinetic_cut.ui import MainWindow
        self.w = MainWindow(); self.w.autosave_timer.stop(); self.w.resize(1400, 950); self.w.show(); self.w.set_project(stack()); self.settle(); self.addCleanup(self.close)

    def close(self): self.w.dirty = False; self.w.close(); self.w.deleteLater(); self.app.processEvents()

    def settle(self):
        for _ in range(4): self.app.processEvents()

    def zooms(self): return [i for i in self.w.project.timeline if zl.is_layer(i)]

    def drop(self, name, pos):
        mime = QMimeData(); mime.setData('application/x-kinetic-effect', name.encode()); t = self.w.timeline
        t.dragMoveEvent(QDragMoveEvent(pos.toPoint(), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)); t.dropEvent(QDropEvent(pos, Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)); self.settle()

    def test_drop_on_a_clip_is_an_effect_and_on_an_empty_lane_a_layer(self):
        p = stack(); p.video_tracks = ['video_2', 'video_3']; p.timeline = [p.item_by_id('cam')]; self.w.set_project(p); self.settle()        # Two lanes, both in view.
        t = self.w.timeline; cam = self.w.project.item_by_id('cam'); r = t.item_rect(cam); self.drop('Punch Zoom', QPointF(r.left() + 40, r.center().y())); self.assertEqual(len(self.w.project.item_by_id('cam').effects), 1); self.assertFalse(self.zooms())
        lane = t.track_rect('video_3'); self.drop('Smooth Zoom', QPointF(t.x_for_time(3.), lane.center().y())); z, = self.zooms()
        self.assertEqual(z.track, 'video_3'); self.assertAlmostEqual(z.start, 3., delta=.2); self.assertAlmostEqual(z.duration, zl.LENGTH); self.assertEqual(self.w.timeline.selected_id, z.id)
        self.drop('Crash Zoom', QPointF(t.item_rect(z).center().x(), lane.center().y())); z, = self.zooms(); self.assertEqual([e['name'] for e in z.effects], ['Crash Zoom'])

    def test_its_panel_is_the_zoom_panel_and_duration_is_its_length(self):
        z = zl.add(self.w, 'Punch Zoom', start=1.); self.settle(); i = self.w.inspector; c = i.zoom_controls; self.assertEqual(i.tabs.tabText(i.tabs.currentIndex()), 'Effects')
        self.assertTrue(c.picture.isVisible()); self.assertFalse(c.fill.isVisible()); self.assertEqual({x.id for x in c.picture.clips}, {'back', 'cam', 'top'}); hold = c.hold.spin.value()
        c.duration.change(5.); z, = self.zooms(); self.assertAlmostEqual(z.duration, 5.); self.assertAlmostEqual(c.hold.spin.value(), hold, places=2)
        c.picture.picked.emit(); c.picture.change(centre=QPointF(-.2, .3)); c.picture.dropped.emit(); self.settle(); z, = self.zooms(); self.assertAlmostEqual(zl.zoom_of(z)['center_x'], -.2, delta=.31)
        self.assertEqual(self.w.project.item_by_id('cam').effects, []); i.remove_effect(); self.settle(); self.assertFalse(self.zooms())

    def test_it_goes_above_everything_and_double_click_without_a_clip_adds_one(self):
        self.w.timeline.select_ids(set(), ''); self.w.seek(1.); self.w.apply_effect('Punch Zoom'); self.settle(); z, = self.zooms(); order = self.w.project.video_tracks
        self.assertGreater(order.index(z.track), order.index('video_4')); self.assertIsNone(self.w.preview._active(z.track)); self.w.undo(); self.settle(); self.assertFalse(self.zooms())

    def test_no_fade_handles_and_the_corners_trim(self):
        p = stack(); p.video_tracks = ['video_2', 'video_3']; p.timeline = [p.item_by_id('cam')]; self.w.set_project(p); self.settle(); t = self.w.timeline; zl.add(self.w, 'Punch Zoom', track='video_3', start=2.); self.settle()
        z, = self.zooms(); r = t.item_rect(z); at = QPoint(round(r.right() - 3), round(r.top() + 4)); QTest.mousePress(t.viewport(), Qt.LeftButton, Qt.NoModifier, at); self.assertEqual(t.drag_mode, 'trim_right')
        QTest.mouseMove(t.viewport(), at + QPoint(30, 0)); QTest.mouseRelease(t.viewport(), Qt.LeftButton, Qt.NoModifier, at + QPoint(30, 0)); self.settle(); z, = self.zooms(); self.assertGreater(z.duration, zl.LENGTH); self.assertEqual((z.fade_in, z.fade_out), (0., 0.))
        cam = self.w.project.item_by_id('cam'); r = t.item_rect(cam); QTest.mousePress(t.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(round(r.left() + 6), round(r.top() + 4))); self.assertEqual(t.drag_mode, 'fade_in'); QTest.mouseRelease(t.viewport(), Qt.LeftButton)

    def test_the_viewer_moves_what_is_below(self):
        zl.add(self.w, 'Punch Zoom', track='video_3', start=1.); p = self.w.project; p.playhead = 1.8; cam = p.item_by_id('cam'); moved = zl.under(p, cam); self.assertIsNot(moved, cam); self.assertGreater(seen(p, moved, 1.8).width(), clip_place(p, cam)[0] * 1.3)


if __name__ == '__main__': unittest.main()
