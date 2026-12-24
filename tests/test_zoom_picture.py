"""Choosing where to zoom: the box on the picture is what the viewer shows when the zoom is all the way in."""
import os
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from kinetic_cut import zoom_picture as zp
from kinetic_cut.model import Crop, MediaItem, Project, TimelineItem, Transform
from kinetic_cut.visual_fx import (bake_visual_fx_to_keyframes, clip_place, default_visual_fx, evaluate_single_effect, evaluate_visual_fx,
                                   fills_frame)


def project(**clip):
    """A wide clip that fills a 9:16 frame: more than two thirds of it are outside the frame."""
    clip = {'transform': Transform(.5, .5, 1.), 'role': 'content', **clip}
    p = Project(media=[MediaItem('m', 'x.mp4', 'video', 'x', 30., 1920, 1080)], timeline=[TimelineItem('a', 'm', 'video_1', 0., 10., **clip)])
    p.settings.width, p.settings.height = 1080, 1920; return p


def filling():
    p = project(); item = p.timeline[0]; k = 1. / clip_place(p, item)[1]; item.transform.scale = item.transform.scale_y = k; return p, item


def shown(p, item, t):
    """The clip's rectangle in the frame at ``t``."""
    x = clip_place(p, item); v = evaluate_visual_fx(item, t, 1080., 1920., p); w, h = x[0] * (1 + v.delta_scale), x[1] * (1 + v.delta_scale_y)
    return QRectF(x[2] + v.delta_x + x[4] * v.delta_scale - w / 2, x[3] + v.delta_y + x[5] * v.delta_scale_y - h / 2, w, h)


class AimTests(unittest.TestCase):
    def test_every_place_of_a_wide_clip_can_be_reached_without_black(self):
        p, item = filling(); self.assertTrue(fills_frame(clip_place(p, item)))
        for scale in (1., 1.4, 3.):
            for x in (0., .1, .5, .9, 1.):
                effect = dict(default_visual_fx('Smooth Zoom'), zoom_target=scale, zoom_aim=True, center_x=x, center_y=.2); item.effects = [effect]
                for t in (0., .2, .5, .9, 1.4, 2.2, 2.9):
                    r = shown(p, item, t); self.assertLess(r.left(), 1e-6); self.assertGreater(r.right(), 1 - 1e-6); self.assertLess(r.top(), 1e-6); self.assertGreater(r.bottom(), 1 - 1e-6)
                r = shown(p, item, 1.2); at = (.5 - r.left()) / r.width(); edge = .5 / r.width(); self.assertAlmostEqual(at, max(edge, min(1 - edge, x)), places=5)

    def test_the_view_moves_steadily_and_starts_where_the_clip_is(self):
        p, item = filling(); item.effects = [dict(default_visual_fx('Smooth Zoom'), zoom_target=2., zoom_aim=True, center_x=.8, center_y=.5)]
        centres = [(.5 - r.left()) / r.width() for r in (shown(p, item, n * .05) for n in range(19))]
        self.assertAlmostEqual(centres[0], .5, places=4); self.assertEqual(centres, sorted(centres)); self.assertAlmostEqual(centres[-1], .8, places=3)

    def test_the_box_is_what_the_viewer_shows(self):
        for p, item in (filling(), (lambda q: (q, q.timeline[0]))(project(transform=Transform(.5, .22, .7, anchor_x=40.), crop=Crop(.1, .1, .4, .5)))):
            for name in ('Punch Zoom', 'Zoom Bounce', 'Zoom + Shake', 'Zoom Out Reveal'):
                effect = dict(default_visual_fx(name), zoom_aim=True, center_x=.4, center_y=.6); item.effects = [effect]; place = clip_place(p, item); box = zp.view(effect, place)
                r = shown(p, item, 0. if name == 'Zoom Out Reveal' else .8); b = zp.rect_of(place)
                if name in ('Punch Zoom', 'Zoom Out Reveal'):
                    self.assertAlmostEqual((0 - r.left()) / r.width(), (box.left() - b.left()) / b.width(), places=4); self.assertAlmostEqual((1 - r.top()) / r.height(), (box.bottom() - b.top()) / b.height(), places=4)

    def test_new_zooms_go_into_what_the_clip_shows_and_webcams_grow_in_place(self):
        p, item = filling(); item.transform.x = .9; effect = zp.start_from_clip(p, item, default_visual_fx('Punch Zoom')); self.assertTrue(effect['zoom_aim'])
        self.assertAlmostEqual(zp.view(effect, clip_place(p, item)).center().x(), .5, places=3)
        cam = project(transform=Transform(.5, .2, .4)); self.assertNotIn('zoom_aim', zp.start_from_clip(cam, cam.timeline[0], default_visual_fx('Punch Zoom')))

    def test_old_zooms_look_the_same(self):
        effect = default_visual_fx('Punch Zoom'); effect.update(center_x=.2, zoom_target=2.)
        v = evaluate_single_effect(effect, .5, 10., box=(1., 1.)); self.assertAlmostEqual(v.delta_x, .3); self.assertAlmostEqual(v.delta_scale, 1.)

    def test_keyframes_follow_the_same_way(self):
        p, item = filling(); effect = dict(default_visual_fx('Punch Zoom'), zoom_target=2., zoom_aim=True, center_x=.8); item.effects = [effect]; r = shown(p, item, .5)
        x = r.center().x(); self.assertTrue(bake_visual_fx_to_keyframes(item, effect, project=p)); key = min(item.keyframes['x'], key=lambda k: abs(k['time'] - .5)); self.assertAlmostEqual(key['value'], x, places=2)


class PictureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from kinetic_cut.ui import MainWindow
        self.folder = tempfile.TemporaryDirectory(); self.addCleanup(self.folder.cleanup); path = os.path.join(self.folder.name, 'p.png'); QImage(1920, 1080, QImage.Format_RGB32).save(path)
        p, item = filling(); p.media[0].kind = 'image'; p.media[0].path = path
        self.w = MainWindow(); self.w.autosave_timer.stop(); self.w.resize(1400, 950); self.w.show(); self.w.set_project(p); self.addCleanup(self.close)
        self.w.timeline.select_ids({'a'}, 'a'); self.w.apply_effect('Punch Zoom'); self.settle(); self.picture = self.w.inspector.zoom_controls.picture

    def close(self): self.w.dirty = False; self.w.close(); self.w.deleteLater(); self.app.processEvents()

    def settle(self):
        for _ in range(4): self.app.processEvents()

    @property
    def fx(self): return self.w.project.item_by_id('a').effects[0]

    def drag(self, start, stop):
        p = self.picture; QTest.mousePress(p, Qt.LeftButton, Qt.NoModifier, start.toPoint()); QTest.mouseMove(p, stop.toPoint()); QTest.mouseRelease(p, Qt.LeftButton, Qt.NoModifier, stop.toPoint()); self.settle()

    def test_the_whole_media_is_there_in_its_own_shape_and_the_box_has_the_shape_of_the_video(self):
        a = self.picture.area(); self.assertAlmostEqual(a.width() / a.height(), 16 / 9, delta=.03); b = self.picture.box(); self.assertAlmostEqual(b.width() / b.height(), 9 / 16, delta=.02)

    def test_dragging_the_box_aims_and_its_corner_zooms_closer_in_one_step_each(self):
        steps = len(self.w._history); b = self.picture.box(); a = self.picture.area(); self.drag(b.center() + QPointF(0, 8), QPointF(a.left() + 5, a.center().y()))
        self.assertAlmostEqual(self.picture.box().left(), a.left(), delta=1.5); self.assertLess(self.fx['center_x'], .2); self.assertEqual(len(self.w._history), steps + 1)
        self.assertAlmostEqual(self.w.inspector.vfx_center_x.spin.value(), self.fx['center_x'], places=2)
        b = self.picture.box(); before = self.fx['zoom_target']; self.drag(b.bottomRight(), b.center() + (b.bottomRight() - b.center()) * .6)
        self.assertGreater(self.fx['zoom_target'], before * 1.4); self.assertEqual(self.fx['zoom_target'], self.fx['zoom_target_y']); self.assertEqual(len(self.w._history), steps + 2)
        self.assertAlmostEqual(self.w.inspector.vfx_zoom_target.spin.value(), self.fx['zoom_target'], places=2)
        self.w.undo(); self.settle(); self.assertAlmostEqual(self.fx['zoom_target'], before, places=3)

    def test_unlinked_sides_change_one_direction_and_numbers_move_the_box(self):
        i = self.w.inspector; i.vfx_zoom_link.setChecked(False); self.settle(); b = self.picture.box(); self.drag(QPointF(b.right(), b.center().y()), QPointF(b.center().x() + b.width() * .3, b.center().y()))
        self.assertGreater(self.fx['zoom_target'], self.fx['zoom_target_y'] * 1.2); i.vfx_zoom_link.setChecked(True); i.vfx_zoom_target.change(3.); i.vfx_center_x.change(.7); self.settle()
        b, a = self.picture.box(), self.picture.area(); self.assertAlmostEqual(b.center().x(), a.left() + a.width() * .7, delta=1.5); self.assertAlmostEqual(b.height(), a.height() / 3, delta=1.5)

    def test_play_goes_to_the_start_and_stops_after_the_zoom(self):
        from kinetic_cut import zoom_timing as zt
        zt.store(self.fx, 10., zt.Phases(3., .1, .1, .1)); z = self.w.inspector.zoom_controls; z.refresh(self.fx); self.w.seek(8.); z.play.click()
        self.assertAlmostEqual(self.w.transport.position, 3., delta=.3); self.assertTrue(self.w.transport.playing); self.assertEqual(z.play.text(), 'Stop'); QTest.qWait(2500)
        self.assertFalse(self.w.transport.playing); self.assertEqual(z.play.text(), 'Play Zoom'); self.assertAlmostEqual(self.w.transport.position, 3.65, delta=.3)
        z.play.click(); QTest.qWait(60); z.play.click(); self.assertFalse(self.w.transport.playing)


if __name__ == '__main__': unittest.main()
