"""Zoom effects: even scaling, separate width and height targets, and the viewer handles."""
import os
import tempfile
import unittest

os.environ.setdefault('KINETIC_CUT_HOME', tempfile.mkdtemp(prefix='kc-zoom-targets-'))

from PySide6.QtCore import QPointF, QRectF

from kinetic_cut import visual_fx, zoom_handles
from kinetic_cut.model import MediaItem, Project, TimelineItem, Transform
from kinetic_cut.visual_fx import (VISUAL_FX_SUBSECTIONS, apply_visual_fx_to_transform, default_visual_fx,
                                   evaluate_single_effect, evaluate_visual_fx, zoom_targets)

ZOOMS = VISUAL_FX_SUBSECTIONS['Zooms']


def clip(effect, transform=None):
    project = Project()
    project.media = [MediaItem('m', 'C:/fixtures/cam.mp4', 'video', 'cam.mp4', 20., 1920, 1080, 60., True)]
    item = TimelineItem('c', 'm', project.video_tracks[-1], 0., 4., transform=transform or Transform(.5, .5, 1.))
    item.effects = [effect]
    project.timeline = [item]
    return project, item


class Canvas:
    """Only what the handles use from the viewer."""
    read_only = False
    drag_mode = drag_handle = drag_item = drag_origin = drag_zoom = None

    def __init__(self, project, item, rect):
        self.project, self.selected_item_id, self.rect = project, item.id, rect

    def window(self): return None
    def composition_rect(self): return QRectF(0, 0, 1000, 1000)
    def _layer_rect(self, *_): return QRectF(self.rect)
    def update(self): pass


class EvenScaling(unittest.TestCase):
    def test_every_zoom_scales_width_and_height_together(self):
        for name in ZOOMS:
            for transform in (Transform(.5, .5, 1.), Transform(.3, .7, .4), Transform(.5, .5, .6, scale_y=.9)):
                with self.subTest(name=name, scale=transform.scale, scale_y=transform.scale_y):
                    project, item = clip(default_visual_fx(name), transform)
                    shape = item.transform.effective_scale_y / item.transform.scale
                    for moment in (0., .1, .25, 1., 2., 3.9):
                        fx = evaluate_visual_fx(item, moment, 1080, 1920, project)
                        shown = Transform(**vars(item.transform))
                        apply_visual_fx_to_transform(shown, fx)
                        self.assertAlmostEqual(shown.effective_scale_y / shown.scale, shape, places=6)

    def test_unlinked_targets_scale_each_side_on_its_own(self):
        effect = default_visual_fx('Zoom In')
        effect.update(zoom_target=2., zoom_target_y=1.5, zoom_linked=False, effect_duration=1., hold_duration=10., return_duration=1.)
        self.assertEqual(zoom_targets(effect), (2., 1.5))
        project, item = clip(effect)
        fx = evaluate_visual_fx(item, .5, 1080, 1920, project)          # During the hold.
        shown = Transform(**vars(item.transform)); apply_visual_fx_to_transform(shown, fx)
        self.assertAlmostEqual(shown.scale, 2., places=3)
        self.assertAlmostEqual(shown.effective_scale_y, 1.5, places=3)

    def test_linked_ignores_a_leftover_height_target(self):
        effect = default_visual_fx('Zoom In'); effect.update(zoom_target=1.8, zoom_target_y=3., zoom_linked=True)
        self.assertEqual(zoom_targets(effect), (1.8, 1.8))

    def test_focal_point_stays_put_on_a_small_clip(self):
        """The focal point is a place on the clip, so a small webcam does not fly off the frame."""
        effect = default_visual_fx('Zoom In'); effect.update(zoom_target=2., center_x=0., center_y=.5)
        visual_fx.HELD.add(id(effect))
        try:
            big = evaluate_single_effect(effect, 0., 4., 1080, 1920, (1., 1.))
            small = evaluate_single_effect(effect, 0., 4., 1080, 1920, (.25, .25))
        finally:
            visual_fx.HELD.discard(id(effect))
        self.assertAlmostEqual(big.delta_x, .5, places=3)          # Left edge fixed: the middle moves half a frame right.
        self.assertAlmostEqual(small.delta_x, .125, places=3)      # A quarter-size clip moves a quarter of that.
        self.assertAlmostEqual(small.delta_y, 0., places=6)

    def test_extreme_values_never_break_a_zoom(self):
        for name in ZOOMS:
            for target in (.1, 5.):
                effect = default_visual_fx(name); effect.update(zoom_target=target, zoom_target_y=5.1 - target, zoom_linked=False, center_x=1., center_y=0.)
                project, item = clip(effect, Transform(.2, .8, .3))
                for moment in (0., .01, 1., 3.99, 4.):
                    fx = evaluate_visual_fx(item, moment, 1080, 1920, project)
                    shown = Transform(**vars(item.transform)); apply_visual_fx_to_transform(shown, fx)
                    for value in (shown.scale, shown.effective_scale_y, shown.x, shown.y):
                        self.assertTrue(value == value and abs(value) < 100, (name, target, moment, value))
                    self.assertGreater(shown.scale, 0); self.assertGreater(shown.effective_scale_y, 0)


class ViewerHandles(unittest.TestCase):
    def setUp(self):
        self.effect = default_visual_fx('Zoom In'); self.effect.update(zoom_target=2., center_x=.5, center_y=.5)
        self.project, self.item = clip(self.effect)
        self.canvas = Canvas(self.project, self.item, QRectF(100, 100, 400, 200))
        self.addCleanup(lambda: visual_fx.HELD.discard(id(self.effect)))

    def test_box_shows_the_arrived_size_around_the_focal_point(self):
        _, rect = zoom_handles.box(self.canvas, self.item)
        self.assertEqual((rect.x(), rect.y(), rect.width(), rect.height()), (-100., 0., 800., 400.))
        self.effect.update(center_x=0., center_y=0.)
        _, rect = zoom_handles.box(self.canvas, self.item)
        self.assertEqual((rect.x(), rect.y(), rect.width(), rect.height()), (100., 100., 800., 400.))

    def test_dragging_the_circle_sets_the_focal_point_and_stays_on_the_clip(self):
        self.assertTrue(zoom_handles.over_focal(self.canvas, QPointF(302, 198)))
        self.assertFalse(zoom_handles.over_focal(self.canvas, QPointF(360, 200)))
        self.assertTrue(zoom_handles.begin(self.canvas, 'zoom_focal', None, QPointF(300, 200)))
        zoom_handles.drag(self.canvas, QPointF(200, 250))
        self.assertEqual((self.effect['center_x'], self.effect['center_y']), (.25, .75))
        zoom_handles.drag(self.canvas, QPointF(-900, 5000))
        self.assertEqual((self.effect['center_x'], self.effect['center_y']), (0., 1.))
        zoom_handles.end(self.canvas)
        self.assertIsNone(self.canvas.drag_zoom)

    def test_a_corner_keeps_the_shape(self):
        zoom_handles.begin(self.canvas, 'zoom_scale', 'br', QPointF(700, 400))     # Corner of the arrived box.
        self.assertIn(id(self.effect), visual_fx.HELD)                              # The arrived zoom shows while dragging.
        zoom_handles.drag(self.canvas, QPointF(500, 300))                           # Half the distance to the focal point.
        self.assertEqual(zoom_targets(self.effect), (1., 1.))
        self.assertTrue(self.effect.get('zoom_linked', True))
        zoom_handles.drag(self.canvas, QPointF(90000, 90000))
        self.assertEqual(zoom_targets(self.effect), (5., 5.))                       # Stops at the same limit as the boxes.
        zoom_handles.end(self.canvas)
        self.assertNotIn(id(self.effect), visual_fx.HELD)

    def test_side_grips_change_one_direction_and_unlink(self):
        zoom_handles.begin(self.canvas, 'zoom_scale_x', 'r', QPointF(700, 200))
        zoom_handles.drag(self.canvas, QPointF(900, 260))
        self.assertEqual(zoom_targets(self.effect), (3., 2.))
        self.assertFalse(self.effect['zoom_linked'])
        zoom_handles.end(self.canvas)
        zoom_handles.begin(self.canvas, 'zoom_scale_y', 'b', QPointF(300, 400))
        zoom_handles.drag(self.canvas, QPointF(300, 250))
        self.assertEqual(zoom_targets(self.effect), (3., .5))
        zoom_handles.drag(self.canvas, QPointF(300, 199))                           # Past the focal point: smallest, never negative.
        self.assertEqual(zoom_targets(self.effect), (3., .1))

    def test_no_handles_without_a_zoom_or_on_a_locked_or_keyframed_clip(self):
        self.project.track_states.setdefault(self.item.track, {})['locked'] = True
        self.assertIsNone(zoom_handles.editing(self.canvas))
        self.project.track_states[self.item.track]['locked'] = False
        self.assertIsNotNone(zoom_handles.editing(self.canvas))
        self.item.effects = [dict(name='Gaussian Blur', enabled=True)]
        self.assertIsNone(zoom_handles.editing(self.canvas))
        self.assertFalse(zoom_handles.begin(self.canvas, 'zoom_focal', None, QPointF(300, 200)))


class InTheRealViewer(unittest.TestCase):
    """Mouse drags in the preview, with the Effects tab open, in every theme."""
    def setUp(self):
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QImage
        from PySide6.QtWidgets import QApplication
        from kinetic_cut.ui import MainWindow
        self.app = QApplication.instance() or QApplication([])
        self.folder = tempfile.TemporaryDirectory(); self.addCleanup(self.folder.cleanup)
        path = os.path.join(self.folder.name, 'picture.png'); image = QImage(1920, 1080, QImage.Format_RGB32); image.fill(0x808080); image.save(path)
        self.w = MainWindow(); self.w.resize(1480, 900); self.w.show(); self.w.autosave_timer.stop(); self.app.processEvents()
        def close():
            self.w.close(); self.w.deleteLater(); self.app.sendPostedEvents(None, QEvent.DeferredDelete); self.app.processEvents()
        self.addCleanup(close)
        self.effect = default_visual_fx('Zoom In'); self.effect.update(zoom_target=2.)
        item = TimelineItem('c', 'm', 'video_1', 0., 5., transform=Transform(.5, .5, .5)); item.effects = [self.effect]
        project = Project(media=[MediaItem('m', path, 'image', 'picture', 5, 1920, 1080)], timeline=[item])
        self.w.set_project(project); self.item = self.w.project.item_by_id('c'); self.effect = self.item.effects[0]
        self.w.timeline.select_ids({'c'}, 'c'); self.app.processEvents()
        tabs = self.w.inspector.tabs
        tabs.setCurrentIndex(next(n for n in range(tabs.count()) if tabs.tabText(n) == 'Effects')); self.app.processEvents()
        self.view = self.w.preview; self.view.grab()

    def mouse(self, kind, point, button=None, buttons=None):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QMouseEvent
        self.app.sendEvent(self.view, QMouseEvent(kind, point, self.view.mapToGlobal(point.toPoint()),
                                                  button or Qt.NoButton, buttons or Qt.NoButton, Qt.NoModifier))
        self.app.processEvents()

    def drag(self, start, stop):
        from PySide6.QtCore import QEvent, Qt
        self.mouse(QEvent.MouseButtonPress, start, Qt.LeftButton, Qt.LeftButton)
        mode = self.view.drag_mode
        self.mouse(QEvent.MouseMove, stop, Qt.NoButton, Qt.LeftButton)
        self.mouse(QEvent.MouseButtonRelease, stop, Qt.LeftButton)
        return mode

    def test_circle_and_grips_edit_the_zoom_and_the_boxes_follow(self):
        found = zoom_handles.editing(self.view)
        self.assertIsNotNone(found); self.assertIs(found[1], self.effect)
        rect = zoom_handles.base_rect(self.view, self.item)
        before_scale = (self.item.transform.scale, self.item.transform.scale_y)
        focal = zoom_handles.focal_point(rect, self.effect)
        mode = self.drag(focal, QPointF(rect.left() + rect.width() * .25, rect.top() + rect.height() * .75))
        self.assertEqual(mode, 'zoom_focal')
        self.assertAlmostEqual(self.effect['center_x'], .25, delta=.02); self.assertAlmostEqual(self.effect['center_y'], .75, delta=.02)
        inspector = self.w.inspector
        self.assertAlmostEqual(inspector.vfx_center_x.spin.value(), self.effect['center_x'], places=2)
        # A corner of the arrived box: both sides change together and stay linked.
        box = zoom_handles.box(self.view, self.item)[1]
        corners = self.view._transform_geometry(self.item, box)[1]
        focal = zoom_handles.focal_point(rect, self.effect)
        corner = max(corners, key=lambda c: (c - focal).manhattanLength())
        mode = self.drag(QPointF(corner), QPointF(focal + (QPointF(corner) - focal) * .75))
        self.assertEqual(mode, 'zoom_scale')
        x, y = zoom_targets(self.effect)
        self.assertAlmostEqual(x, 1.5, delta=.05); self.assertEqual(x, y); self.assertTrue(self.effect.get('zoom_linked', True))
        self.assertAlmostEqual(inspector.vfx_zoom_target.spin.value(), x, places=2); self.assertTrue(inspector.vfx_zoom_link.isChecked())
        # A side grip: one direction only, and the link opens.
        box = zoom_handles.box(self.view, self.item)[1]
        sides = self.view._transform_geometry(self.item, box)[2]
        focal = zoom_handles.focal_point(rect, self.effect)
        side = max(sides, key=lambda c: abs(c.x() - focal.x()))
        mode = self.drag(QPointF(side), QPointF(side.x() + (side.x() - focal.x()) * .2, side.y()))
        self.assertEqual(mode, 'zoom_scale_x')
        x2, y2 = zoom_targets(self.effect)
        self.assertGreater(x2, x + .1); self.assertAlmostEqual(y2, y, places=3); self.assertFalse(self.effect['zoom_linked'])
        self.assertFalse(inspector.vfx_zoom_link.isChecked()); self.assertAlmostEqual(inspector.vfx_zoom_target_y.spin.value(), y2, places=2)
        # The clip's own size was never touched, and nothing stays "held" after the drags.
        self.assertEqual((self.item.transform.scale, self.item.transform.scale_y), before_scale)
        self.assertFalse(visual_fx.HELD)
        self.w.undo(); self.app.processEvents()
        self.assertTrue(self.w.project.item_by_id('c').effects[0].get('zoom_linked', True))       # One drag is one undo step.

    def test_relinking_makes_both_sides_equal_and_other_tabs_keep_the_normal_box(self):
        inspector = self.w.inspector
        inspector.vfx_zoom_link.setChecked(False); inspector.vfx_zoom_target_y.spin.setValue(3.)
        self.assertEqual(zoom_targets(self.w.project.item_by_id('c').effects[0]), (2., 3.))
        self.app.processEvents()
        inspector.vfx_zoom_link.setChecked(True); self.app.processEvents()
        x, y = zoom_targets(self.w.project.item_by_id('c').effects[0]); self.assertEqual(x, y)
        tabs = inspector.tabs; tabs.setCurrentIndex(0); self.app.processEvents()
        self.assertIsNone(zoom_handles.editing(self.view))                                         # Video tab: grips resize the clip as before.

    def test_zoom_rows_are_readable_in_every_theme_and_size(self):
        inspector = self.w.inspector
        inspector.vfx_zoom_form.holder.toggle.setChecked(True)          # These live under More.
        for theme in ('default', 'final_cut_obsidian', 'ableton_gray'):
            self.w.apply_theme(theme, save=False); self.app.processEvents()
            for box in (inspector.vfx_zoom_target, inspector.vfx_zoom_target_y, inspector.vfx_center_x, inspector.vfx_center_y, inspector.vfx_zoom_link):
                with self.subTest(theme=theme, box=box.accessibleName() or box.objectName()):
                    self.assertTrue(box.isVisible()); self.assertGreaterEqual(box.width(), 24); self.assertGreaterEqual(box.height(), 18)
        self.w.apply_theme('default', save=False)


if __name__ == '__main__':
    unittest.main()
