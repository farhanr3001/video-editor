"""Roaming Watermark: places, cuts, controls, dragging and export frames."""
import copy
import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QEvent, QRectF, QThreadPool
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from kinetic_cut import watermark as W
from kinetic_cut.graphics import default_graphic_data, draw_graphic
from kinetic_cut.model import MediaItem, Project, TimelineItem, Transform


def project_with_cuts(starts=(0, 7, 13, 20, 26, 33, 41, 48, 55), end=60.):
    p = Project(name='Watermark')
    p.media = [MediaItem('v', 'missing.mp4', 'video', 'v', 600., 1920, 1080, 60.),
               MediaItem('logo', 'missing.png', 'image', 'logo', 5., 200, 100, 0.)]
    for n, start in enumerate(starts):
        finish = starts[n + 1] if n + 1 < len(starts) else end
        p.timeline.append(TimelineItem(f'c{n}', 'v', p.video_tracks[0], float(start), float(finish - start), role='content'))
    return p


def mark(p, start=0., duration=60., **data):
    track = p.add_track('video')
    item = TimelineItem('mark', '', track, start, duration, role='graphic', graphic_type=W.NAME,
                        graphic_data={**default_graphic_data(W.NAME), **data}, opacity=W.OPACITY)
    p.timeline.append(item)
    W.sync(p)
    return item


class PlanTests(unittest.TestCase):
    def test_default_moves_about_every_eight_seconds_and_lands_on_close_cuts(self):
        p = project_with_cuts()
        for seed in range(1, 25):
            item = mark(p, seed=seed)
            shown = W.visible_spots(item)
            self.assertIn(len(shown), (6, 7, 8, 9))
            self.assertEqual(shown[0][0], 0.)
            begins = [begin for begin, _ in shown]
            for earlier, later in zip(begins, begins[1:]):
                self.assertGreaterEqual(later - earlier, W.SHORTEST_STAY)
            on_cut = [begin for begin in begins[1:] if any(abs(begin - t) < 1e-4 for t in W.cuts(p))]
            self.assertGreaterEqual(len(on_cut), 2, begins)             # Cuts are 6-8 s apart here.
            places = [(s['x'], s['y']) for _, s in shown]
            for one, two in zip(places, places[1:]):
                self.assertNotEqual(one, two)
            p.timeline.remove(item)

    def test_a_longer_gap_between_moves_gives_fewer_places(self):
        p = project_with_cuts()
        self.assertEqual(len(W.visible_spots(mark(p, every=20.))), 3)

    def test_lengthening_keeps_the_places_and_adds_more(self):
        p = project_with_cuts()
        item = mark(p, duration=30.)
        before = copy.deepcopy(W.spots(item))
        item.duration = 60.
        self.assertTrue(W.sync(p))
        self.assertEqual(W.spots(item)[:len(before)], before)
        self.assertGreater(len(W.spots(item)), len(before))
        self.assertGreater(W.visible_spots(item)[-1][0], 45.)
        self.assertFalse(W.sync(p))

    def test_places_avoid_app_buttons_logo_captions_and_picture_middle(self):
        from kinetic_cut.model import Caption
        p = project_with_cuts()
        logo = TimelineItem('l', 'logo', p.add_track('video'), 0., 60., role='normal', transform=Transform(x=.15, y=.5, scale=.12))
        p.timeline.append(logo)
        p.captions = [Caption('a', 0., 60., 'words')]
        p.subtitle_style.position_y = .45
        for seed in range(1, 25):
            item = mark(p, seed=seed)
            for _, spot in W.visible_spots(item):
                self.assertGreater(spot['y'], .075)
                self.assertLess(spot['y'], .8)
                self.assertFalse(spot['x'] > .83 and spot['y'] > .44, spot)
                self.assertGreater(abs(spot['y'] - .45), .02)
                self.assertTrue(spot['x'] < .3 or spot['x'] > .7, spot)
            p.timeline.remove(item)

    def test_same_settings_same_places_and_shuffle_changes_them(self):
        p = project_with_cuts()
        item = mark(p)
        first = copy.deepcopy(W.spots(item))
        W.plan(p, item)
        self.assertEqual(W.spots(item), first)
        item.graphic_data['seed'] += 1
        self.assertTrue(W.sync(p))
        self.assertNotEqual(W.spots(item), first)
        self.assertFalse(W.sync(p))

    def test_one_long_clip_still_moves_and_a_close_cut_is_used(self):
        one = mark(project_with_cuts((0,)))
        self.assertGreaterEqual(len(W.visible_spots(one)), 6)
        two = mark(project_with_cuts((0, 30)))
        self.assertIn(30., [b for b, _ in W.visible_spots(two)])

    def test_logo_start_is_not_a_cut(self):
        p = project_with_cuts((0,))
        p.timeline.append(TimelineItem('l', 'logo', p.add_track('video'), 30., 30., role='normal', transform=Transform(scale=.1)))
        self.assertEqual(W.cuts(p), [0.])

    def test_moved_cut_takes_the_jump_with_it_and_keeps_the_place(self):
        p = project_with_cuts((0, 30))
        item = mark(p)
        index = [b for b, _ in W.visible_spots(item)].index(30.)
        place = W.visible_spots(item)[index][1]['x']
        p.timeline[0].duration = 28.5
        p.timeline[1].start = 28.5
        self.assertTrue(W.sync(p))
        begin, spot = W.visible_spots(item)[index]
        self.assertAlmostEqual(begin, 28.5)
        self.assertEqual(spot['x'], place)

    def test_split_keeps_every_place_at_its_time(self):
        p = project_with_cuts()
        item = mark(p)
        before = [(round(b, 3), s['x'], s['y']) for b, s in W.visible_spots(item)]
        left, right = p.split(item.id, 31.)
        W.sync(p)
        for at in (.5, 15., 30.9, 31., 45., 59.9):
            part = left if at < 31 else right
            spot = W.spot_at(part, at - part.start)
            expected = [row for row in before if row[0] <= at + 1e-4][-1]
            self.assertEqual((spot['x'], spot['y']), expected[1:], at)

    def test_roundtrip_and_damaged_data(self):
        p = project_with_cuts()
        item = mark(p)
        loaded = Project.from_dict(p.to_dict())
        self.assertEqual(W.spots(loaded.item_by_id(item.id)), W.spots(item))
        self.assertFalse(W.sync(loaded))
        item.graphic_data.update(spots='bad', every='x', seed=None)
        W.sync(p)
        self.assertGreaterEqual(len(W.spots(item)), 6)

    def test_locked_lane_is_left_alone(self):
        p = project_with_cuts()
        item = mark(p)
        before = copy.deepcopy(item.graphic_data)
        item.graphic_data['seed'] = before['seed'] = 9
        p.track_states[item.track]['locked'] = True
        self.assertFalse(W.sync(p))
        self.assertEqual(item.graphic_data, before)


class DrawTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def draw(self, p, item, at):
        image = QImage(540, 960, QImage.Format_RGBA8888)
        image.fill(0)
        painter = QPainter(image)
        bounds = draw_graphic(painter, p, item, QRectF(0, 0, 540, 960), at)
        painter.end()
        return image, bounds

    def test_holds_still_then_cuts_at_partial_opacity(self):
        p = project_with_cuts()
        item = mark(p)
        shown = W.visible_spots(item)
        jump = shown[1][0]
        images = [self.draw(p, item, t) for t in (1., jump - .02, jump, jump + .02)]
        self.assertEqual(images[0][0], images[1][0])
        self.assertNotEqual(images[1][0], images[2][0])
        self.assertEqual(images[2][0], images[3][0])
        for (_, spot), (image, bounds) in ((shown[0], images[0]), (shown[1], images[2])):
            self.assertAlmostEqual(bounds.center().x() / 540, spot['x'], 2)
            self.assertAlmostEqual(bounds.center().y() / 960, spot['y'], 2)
            self.assertGreaterEqual(bounds.left(), 0)
            self.assertLessEqual(bounds.right(), 540)
            self.assertLess(bounds.width() / 540, .31)  # The test font is wide.
            alpha = [image.pixelColor(x, y).alpha() for y in range(int(bounds.top()), int(bounds.bottom()) + 1)
                     for x in range(int(bounds.left()), int(bounds.right()) + 1)]
            self.assertGreater(max(alpha), 70)
            self.assertLess(max(alpha), 175)   # Text and its shadow together stay see-through.

    def test_text_stays_sharp_when_the_viewer_shows_it_larger(self):
        # Outlines scale with the picture; a glyph bitmap made for one size would leave soft, grey edges.
        p = project_with_cuts()
        item = mark(p, color='#ffffff', shadow_enabled=False)
        item.opacity = 100.
        image = QImage(2160, 3840, QImage.Format_RGBA8888)
        image.fill(0)
        painter = QPainter(image)
        bounds = draw_graphic(painter, p, item, QRectF(0, 0, 2160, 3840), 1.)
        painter.end()
        alpha = [image.pixelColor(x, y).alpha() for y in range(int(bounds.top()), int(bounds.bottom()), 2)
                 for x in range(int(bounds.left()), int(bounds.right()), 2)]
        inked = [a for a in alpha if a > 0]
        solid = sum(a > 240 for a in inked)
        self.assertGreater(solid / len(inked), .8)

    def test_export_samples_hold_between_jumps_and_cover_each_jump(self):
        from kinetic_cut.motion_export_stream import samples
        from kinetic_cut.native_animation import frame
        p = project_with_cuts()
        p.settings.width, p.settings.height, p.settings.fps = 270, 480, 30
        item = mark(p)
        total = 1800
        chosen = samples(p, item, total)
        self.assertLess(len(chosen), 40)
        for jump in W.jump_times(item):
            first = round(jump * 30)
            for n in (first - 1, first):
                held = max(c for c in chosen if c <= n)
                self.assertEqual(frame(p, item, n / 30), frame(p, item, held / 30))


class EditorTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.app = QApplication.instance() or QApplication([])
        from kinetic_cut.ui import MainWindow
        self.saved = patch('kinetic_cut.watermark_ui.save_settings')
        self.save = self.saved.start()
        self.w = MainWindow()
        self.w.settings.pop('watermark', None)
        self.w.set_project(project_with_cuts())
        self.w.resize(1300, 820)
        self.w.show()
        self.app.processEvents()

    def tearDown(self):
        self.w.close()
        QThreadPool.globalInstance().waitForDone(10000)
        self.w.deleteLater()
        self.app.sendPostedEvents(None, QEvent.DeferredDelete)
        self.app.processEvents()
        self.saved.stop()

    def test_drop_covers_the_video_on_its_own_lane_and_is_one_undo(self):
        w = self.w
        lanes = len(w.project.video_tracks)
        w.apply_effect(W.NAME)
        item = next(i for i in w.project.timeline if W.is_watermark(i))
        self.assertEqual((item.start, item.duration, item.opacity), (0., 60., W.OPACITY))
        self.assertFalse(any(i.track == item.track and i is not item for i in w.project.timeline))
        self.assertGreaterEqual(len(w.project.video_tracks), lanes)
        self.assertGreaterEqual(len(W.visible_spots(item)), 6)
        w.undo()
        self.assertFalse(any(W.is_watermark(i) for i in w.project.timeline))

    def test_panel_edits_shuffle_navigation_and_remembered_look(self):
        w = self.w
        w.apply_effect(W.NAME)
        item = next(i for i in w.project.timeline if W.is_watermark(i))
        panel = w.inspector.watermark
        self.assertFalse(panel.section.isHidden())
        self.assertTrue(w.inspector.sec_badge.isHidden())
        panel.text.setText('@handle'); panel.text.textEdited.emit('@handle')
        panel.size.spin.setValue(40)
        panel.opacity.spin.setValue(28)
        panel.every.spin.setValue(20)
        panel.shadow.setChecked(False)
        item = w.project.item_by_id(item.id)
        self.assertEqual(item.graphic_data['text'], '@handle')
        self.assertEqual(item.graphic_data['font_size'], 40)
        self.assertEqual(item.opacity, 28)
        self.assertFalse(item.graphic_data['shadow_enabled'])
        self.assertEqual(item.graphic_data['every'], 20)
        self.assertEqual(len(W.visible_spots(item)), 3)
        before = copy.deepcopy(W.spots(item))
        panel.shuffle_button.click()
        self.assertNotEqual(W.spots(item), before)
        panel.next.click()
        self.assertAlmostEqual(w.project.playhead, W.visible_spots(item)[1][0], 3)
        self.assertTrue(panel.where.text().startswith('2 of 3'), panel.where.text())
        self.assertTrue(self.save.called)
        w.project.timeline.remove(item); w.model_changed()
        w.apply_effect(W.NAME)
        again = next(i for i in w.project.timeline if W.is_watermark(i))
        self.assertEqual((again.graphic_data['text'], again.opacity), ('@handle', 28))

    def test_position_boxes_and_viewer_drag_move_only_the_place_shown(self):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtTest import QTest
        w = self.w
        w.apply_effect(W.NAME)
        item = next(i for i in w.project.timeline if W.is_watermark(i))
        w.seek(W.visible_spots(item)[1][0] + 1)
        before = copy.deepcopy(W.spots(item))
        w.inspector.edit_graphic_transform_pos('x', -200)
        self.assertEqual(W.spots(item)[0], before[0])
        self.assertAlmostEqual(W.spots(item)[1]['x'], .5 - 200 / 1080, 4)
        view = w.preview
        view.transform_controls_visible = True
        view.selected_item_id = item.id      # Its own grips must not win over moving it.
        frame = view.composition_rect()
        center = view._graphic_rect(item, frame).center()
        old = dict(W.spots(item)[1])
        QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, center.toPoint())
        self.assertIs(view.drag_item, item)
        self.assertEqual(view.drag_mode, 'move')
        QTest.mouseMove(view, (center + QPointF(0, 40)).toPoint())
        self.app.processEvents()
        QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, (center + QPointF(0, 40)).toPoint())
        moved = W.spots(item)[1]
        self.assertAlmostEqual(moved['y'] - old['y'], 40 / frame.height(), 2)
        self.assertEqual(W.spots(item)[0], before[0])
        self.assertEqual((item.transform.x, item.transform.y), (.5, Transform().y))

    def test_cover_button_after_the_video_gets_longer(self):
        w = self.w
        w.apply_effect(W.NAME)
        item = next(i for i in w.project.timeline if W.is_watermark(i))
        w.project.timeline.append(TimelineItem('x', 'v', w.project.video_tracks[0], 60., 40., role='content'))
        w.model_changed()
        w.inspector.watermark.cover_button.click()
        self.assertEqual((item.start, item.duration), (0., 100.))
        self.assertGreaterEqual(len(W.visible_spots(item)), 10)
        self.assertGreater(W.visible_spots(item)[-1][0], 80.)


if __name__ == '__main__':
    unittest.main()
