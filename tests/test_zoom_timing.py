"""A zoom's parts always add up, stay inside the clip and return to normal; old projects keep their look."""
import copy
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from kinetic_cut import zoom_timing as zt
from kinetic_cut.model import MediaItem, Project, TimelineItem, Transform
from kinetic_cut.visual_fx import (VISUAL_FX_SUBSECTIONS, bake_visual_fx_to_keyframes, default_visual_fx,
                                   evaluate_single_effect, visual_fx_synthetic_keyframes)

ZOOMS = VISUAL_FX_SUBSECTIONS['Zooms']


def grown(effect, t, clip=10.):
    return evaluate_single_effect(effect, t, clip).delta_scale


def old_zoom(name='Punch Zoom', **changes):
    """As saved by 1.1.37: no zoom_phases."""
    effect = dict(name=name, category='Visual FX', subsection='Zooms', enabled=True, timing_mode='clip_start', start_time=0., duration=.45,
                  easing='Snap', zoom_start=1., zoom_target=1.35, zoom_return=False, zoom_hold_duration=.15, zoom_attack_duration=.25,
                  center_x=.5, center_y=.5, bounce_amplitude=.2, shake_intensity=15.)
    effect.update(changes); return effect


class TimingTests(unittest.TestCase):
    def check(self, effect, clip):
        f = zt.phases(effect, clip)
        self.assertGreaterEqual(f.start, 0); self.assertLessEqual(f.end, clip + 1e-6)
        self.assertGreater(f.zoom_in, 0); self.assertGreaterEqual(f.hold, 0); self.assertGreaterEqual(f.zoom_out, 0)
        self.assertEqual(f.zoom_out > 0, zt.eases_out(effect)); return f

    def test_every_zoom_is_normal_again_after_its_duration_with_and_without_ease_out(self):
        for name in ZOOMS:
            for ease in (True, False):
                with self.subTest(name=name, ease=ease):
                    effect = default_visual_fx(name); zt.set_length(effect, 10., 2.); zt.set_ease_out(effect, 10., ease)
                    self.check(effect, 10.)
                    self.assertTrue(evaluate_single_effect(effect, 1., 10.).is_active)
                    for t in (2.01, 5., 10.): self.assertFalse(evaluate_single_effect(effect, t, 10.).is_active)

    def test_ease_out_off_holds_to_the_end_then_cuts(self):
        effect = default_visual_fx('Punch Zoom'); total = effect['duration']; zt.set_ease_out(effect, 10., False)
        self.assertAlmostEqual(effect['duration'], total)
        self.assertAlmostEqual(grown(effect, total - .001), .35, places=4); self.assertEqual(grown(effect, total + .001), 0)
        zt.set_ease_out(effect, 10., True)
        self.assertAlmostEqual(effect['duration'], total); self.assertAlmostEqual(zt.phases(effect, 10.).zoom_out, .3, places=3)

    def test_length_and_hold_never_change_each_other(self):
        for name in ('Punch Zoom', 'Smooth Zoom', 'Zoom to Face'):
            for ease in (True, False):
                effect = default_visual_fx(name); zt.set_length(effect, 20., 6.); zt.set_ease_out(effect, 20., ease); zt.set_hold(effect, 20., 2.); f = self.check(effect, 20.)
                self.assertAlmostEqual(f.total, 6., places=3); self.assertAlmostEqual(f.hold, 2., places=3)
                zt.set_hold(effect, 20., 3.); self.assertAlmostEqual(self.check(effect, 20.).total, 6., places=3)
                for total in (9., 4.): zt.set_length(effect, 20., total); f = self.check(effect, 20.); self.assertAlmostEqual(f.hold, 3., places=3); self.assertAlmostEqual(f.total, total, places=3)
                zt.set_length(effect, 20., 2.); self.assertLess(zt.phases(effect, 20.).hold, 2.)         # It no longer fits.

    def test_zoom_in_keeps_the_length_and_the_hold(self):
        effect = default_visual_fx('Smooth Zoom'); before = zt.phases(effect, 20.); zt.set_zoom_in(effect, 20., .4); after = self.check(effect, 20.)
        self.assertAlmostEqual(after.total, before.total, places=3); self.assertAlmostEqual(after.hold, before.hold, places=3); self.assertAlmostEqual(after.zoom_in, .4, places=3)

    def test_fill_clip_stays_zoomed_at_the_same_speed(self):
        effect = default_visual_fx('Punch Zoom'); before = zt.phases(effect, 20.); zt.fill(effect, 20.); after = self.check(effect, 20.)
        self.assertAlmostEqual(after.total, 20., places=3); self.assertAlmostEqual(after.zoom_in, before.zoom_in, places=3); self.assertAlmostEqual(after.zoom_out, before.zoom_out, places=3)

    def test_any_edit_with_any_value_fits_any_clip(self):
        for name in ZOOMS:
            for clip in (.04, .3, 1., 5., 90.):
                for change in (zt.set_length, zt.set_zoom_in, zt.set_hold):
                    for ease in (True, False):
                        for value in (0., .02, .4, 3., 500.):
                            with self.subTest(name=name, clip=clip, change=change.__name__, ease=ease, value=value):
                                effect = default_visual_fx(name)
                                if name not in zt.ZOOM_OUTS: zt.set_ease_out(effect, clip, ease)
                                if name in zt.ZOOM_OUTS and change is not zt.set_length: continue
                                total = zt.phases(effect, clip).total; change(effect, clip, value); self.check(effect, max(.05, clip))
                                if change is not zt.set_length: self.assertAlmostEqual(zt.phases(effect, clip).total, total, delta=.002)
                                if change is zt.set_hold and clip > .1: self.assertAlmostEqual(zt.phases(effect, clip).hold, min(value, total), delta=.035)

    def test_a_slow_zoom_moves_for_its_whole_length(self):
        slow = default_visual_fx('Slow Push-In'); zt.set_length(slow, 20., 6.); self.assertAlmostEqual(zt.phases(slow, 20.).zoom_in, 6.)

    def test_whole_clip_zoom_follows_the_clip(self):
        effect = default_visual_fx('Slow Push-In')
        for clip in (2., 7., 30.): self.assertAlmostEqual(zt.phases(effect, clip).total, clip); self.assertAlmostEqual(grown(effect, clip, clip), .18, places=4)
        zt.set_length(effect, 30., 5.); self.assertNotEqual(effect['timing_mode'], 'entire_clip')
        zt.set_length(effect, 30., 30.); self.assertEqual(effect['timing_mode'], 'entire_clip')
        zt.set_hold(effect, 30., 10.); f = zt.phases(effect, 30.); self.assertAlmostEqual(f.hold, 10., places=3); self.assertAlmostEqual(f.total, 30., places=3)

    def test_each_grip_changes_only_its_own_part(self):
        f = zt.Phases(2., .5, 1., .5)
        self.assertEqual(zt.drag(f, 'Punch Zoom', 'move', 99., 10.), zt.Phases(8., .5, 1., .5))
        self.assertEqual(zt.drag(f, 'Punch Zoom', 'end', 1., 10.), zt.Phases(2., 1., 1., 1.))
        self.assertEqual(zt.drag(f, 'Punch Zoom', 'start', -1., 10.), zt.Phases(1., 1., 1., 1.))
        self.assertEqual(zt.drag(f, 'Punch Zoom', 'hold', .25, 10.), zt.Phases(2., .75, 1., .25))
        self.assertEqual(zt.drag(f, 'Punch Zoom', 'hold_start', .25, 10.), zt.Phases(2., .75, .75, .5))
        self.assertEqual(zt.drag(f, 'Punch Zoom', 'hold_end', -.25, 10.), zt.Phases(2., .5, .75, .75))
        for grip in ('move', 'start', 'end', 'hold', 'hold_start', 'hold_end'):
            for by in (-50., 50.):
                moved = zt.drag(f, 'Punch Zoom', grip, by, 10.)
                self.assertTrue(moved.start >= 0 and moved.end <= 10.0001 and min(moved[1:]) >= 0 and moved.total >= .0499, (grip, by, moved))

    def test_bounce_and_shake_stay_at_the_arrival_however_long_the_hold(self):
        for name in ('Zoom Bounce', 'Zoom + Shake'):
            effect = default_visual_fx(name); zt.fill(effect, 30.); moves = [evaluate_single_effect(effect, t, 30.) for t in (5., 6.13, 12.7)]
            self.assertEqual(len({(round(m.delta_scale, 6), round(m.delta_x, 6)) for m in moves}), 1)

    def test_old_projects_keep_their_look_until_and_after_the_first_edit(self):
        # The old rules: without a return it stays zoomed for the rest of the clip.
        effect = old_zoom(); self.assertAlmostEqual(grown(effect, .45), .35); self.assertAlmostEqual(grown(effect, 9.9), .35)
        cases = [old_zoom(), old_zoom(start_time=2., timing_mode='playhead'), old_zoom(zoom_return=True, duration=1.2), old_zoom(zoom_return=True, easing='Linear', duration=2.),
                 old_zoom('Zoom Bounce', zoom_return=True, duration=.6, easing='Bounce'), old_zoom('Zoom + Shake', duration=.4), old_zoom(timing_mode='entire_clip', easing='Linear'),
                 old_zoom(timing_mode='clip_end', duration=2.), old_zoom('Zoom Out Reveal', zoom_start=2.2, zoom_target=1., duration=1.2)]
        for effect in cases:
            with self.subTest(**effect):
                new = zt.upgrade(copy.deepcopy(effect), 10.); self.assertTrue(new['zoom_phases'])
                for n in range(0, 1000, 7):
                    a, b = evaluate_single_effect(effect, n / 100, 10.), evaluate_single_effect(new, n / 100, 10.)
                    self.assertAlmostEqual(a.delta_scale, b.delta_scale, places=3, msg=n); self.assertAlmostEqual(a.delta_x, b.delta_x, places=3, msg=n)

    def test_trimmed_and_split_clips(self):
        effect = default_visual_fx('Punch Zoom'); zt.store(effect, 10., zt.Phases(5., .15, .75, .3))
        self.assertFalse(any(evaluate_single_effect(effect, t / 50, 3.).is_active for t in range(151)), 'trimmed away')
        for at, left, right in ((4., 0, 1), (7., 1, 0), (5.5, 1, 1)):
            p = Project(media=[MediaItem('m', 'x.mp4', 'video', 'x', 10.)], timeline=[TimelineItem('a', 'm', 'video_1', 0., 10., effects=[copy.deepcopy(effect)])])
            p.split('a', at); a, b = sorted(p.timeline, key=lambda i: i.start)
            self.assertEqual((len(a.effects), len(b.effects)), (left, right), at)
            if at == 4.: self.assertAlmostEqual(zt.phases(b.effects[0], b.duration).start, 1.)

    def test_only_some_settings_given_still_add_up(self):
        def made(name='Punch Zoom', **given):
            effect = default_visual_fx(name); effect.update(given); return self.check(zt.configure(effect, given), 60.)
        self.assertEqual([round(v, 3) for v in made(duration=4.)[1:]], [.15, 3.55, .3])
        self.assertAlmostEqual(made(zoom_hold_duration=3.).total, 3.45); self.assertAlmostEqual(made(zoom_attack_duration=1., zoom_hold_duration=1.).total, 2.3)
        self.assertEqual([round(v, 3) for v in made(duration=2., zoom_attack_duration=.5, zoom_hold_duration=.5)[1:]], [.5, .5, 1.])
        self.assertEqual([round(v, 3) for v in made(duration=2., zoom_return=False)[1:]], [.15, 1.85, 0.])
        self.assertAlmostEqual(made('Slow Push-In', duration=4., timing_mode='clip_start').zoom_in, 4.)

    def test_keyframes_for_export_and_baking_cut_back_exactly(self):
        item = TimelineItem('a', 'm', 'video_1', 0., 6., transform=Transform(x=.5, y=.5, scale=1.)); effect = default_visual_fx('Punch Zoom')
        zt.store(effect, 6., zt.Phases(1.013, .15, 2., .3)); zt.set_ease_out(effect, 6., False); item.effects = [effect]
        from kinetic_cut.keyframes import value
        baked = copy.deepcopy(item); bake_visual_fx_to_keyframes(baked, baked.effects[0])
        for keys in (visual_fx_synthetic_keyframes(item)['scale'], baked.keyframes['scale']):
            for t, wanted in ((0., 1.), (1.01, 1.), (1.2, 1.35), (3.46, 1.35), (3.465, 1.), (5., 1.)): self.assertAlmostEqual(value(keys, t, 1.), wanted, places=2, msg=t)


class PanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def window(self, clip=5., effect='Punch Zoom'):
        from kinetic_cut.ui import MainWindow
        w = MainWindow(); w.resize(1300, 850); w.show(); self.addCleanup(w.close)
        w.set_project(Project(media=[MediaItem('m', 'x.mp4', 'video', 'x', 100., 1920, 1080)], timeline=[TimelineItem('a', 'm', 'video_1', 0., clip, role='video')]))
        w.timeline.select_ids({'a'}, 'a'); w.apply_effect(effect); w.inspector.tabs.setCurrentIndex(2); self.app.processEvents(); return w

    def effect(self, w): return w.project.item_by_id('a').effects[0]

    def pull(self, strip, x, y, by):
        QTest.mousePress(strip, Qt.LeftButton, Qt.NoModifier, QPoint(round(x), y)); QTest.mouseMove(strip, QPoint(round(x + by), y))
        QTest.mouseRelease(strip, Qt.LeftButton, Qt.NoModifier, QPoint(round(x + by), y)); self.app.processEvents()

    def test_every_zoom_opens_with_only_the_simple_rows(self):
        w = self.window(); z = w.inspector.zoom_controls
        for name in ZOOMS:
            w.project.item_by_id('a').effects = [default_visual_fx(name)]; w.inspector.select('a'); out = name in zt.ZOOM_OUTS
            self.assertTrue(z.picture.isVisible() and z.strip.isVisible() and z.duration.isVisible() and w.inspector.vfx_zoom_target.isVisible() and w.inspector.vfx_center_x.isVisible(), name)
            self.assertEqual([r.isVisible() for r in (z.hold, z.ease_out)], [not out] * 2, name)
            self.assertFalse(w.inspector.vfx_easing.isVisible() or w.inspector.vfx_timing_mode.isVisible() or z.zoom_in.isVisible(), name)
            self.assertFalse(z.grab().isNull())

    def test_rows_are_independent_and_the_slider_is_even(self):
        w = self.window(90.); z = w.inspector.zoom_controls; e = self.effect(w)
        steps = [z.duration.slider_to_value(n) for n in range(0, 1001, 100)]; gaps = [b - a for a, b in zip(steps, steps[1:])]
        self.assertAlmostEqual(min(gaps), max(gaps)); self.assertLessEqual(max(gaps), 1.01)
        z.duration.change(4.); self.assertAlmostEqual(z.hold.spin.value(), .75, places=2); z.hold.change(1.75); self.assertAlmostEqual(e['duration'], 4., places=3); self.assertAlmostEqual(z.duration.spin.value(), 4., places=2)
        z.zoom_in.change(.65); self.assertAlmostEqual(self.effect(w)['duration'], 4., places=3); self.assertAlmostEqual(z.hold.spin.value(), 1.75, places=2)
        z.ease_out.setChecked(False); self.assertFalse(self.effect(w)['zoom_return']); self.assertAlmostEqual(self.effect(w)['duration'], 4., places=3)
        z.fill.click(); self.assertAlmostEqual(self.effect(w)['duration'], 90., places=2); self.assertFalse(z.fill.isEnabled())
        z.reset_time(); self.assertAlmostEqual(self.effect(w)['duration'], 1.2); self.assertTrue(z.ease_out.isChecked())

    def test_dragging_the_picture_is_one_undo_step(self):
        w = self.window(); s = w.inspector.zoom_controls.strip
        for _ in range(4): self.app.processEvents()          # A window that just opened is still settling its widths.
        for grip, y, place in (('end', 60, lambda f: f.end), ('hold', 55, lambda f: f.start + f.zoom_in + f.hold / 2), ('move', 8, lambda f: f.start + f.total / 2)):
            with self.subTest(grip=grip):
                before, steps = s.found, len(w._history); by = {'end': 60, 'hold': 8, 'move': 40}[grip]
                self.pull(s, s.x(place(before)), y, by); after = zt.phases(self.effect(w), 5.)
                self.assertEqual(len(w._history), steps + 1); self.assertNotEqual(after, before); self.assertFalse(w._property_scrubbing)
                moved = by / s.track().width() * 5
                if grip == 'end': self.assertAlmostEqual(after.total, before.total + moved, delta=.06)
                elif grip == 'move': self.assertAlmostEqual(after.start, before.start + moved, delta=.06); self.assertAlmostEqual(after.total, before.total, places=3)
                else: self.assertAlmostEqual(after.hold, before.hold, places=3); self.assertGreater(after.zoom_in, before.zoom_in)
        total = self.effect(w)['duration']; w.undo(); self.assertAlmostEqual(zt.phases(self.effect(w), 5.).start, 0., places=3); self.assertAlmostEqual(self.effect(w)['duration'], total, places=3)

    def test_the_end_stays_under_the_pointer_while_the_picture_widens(self):
        w = self.window(90.); s = w.inspector.zoom_controls.strip; right = round(s.track().right()); at = QPoint(round(s.x(s.found.end)), 60); wide = s.view[1]
        QTest.mousePress(s, Qt.LeftButton, Qt.NoModifier, at); QTest.mouseMove(s, QPoint(right - 30, 60)); self.assertAlmostEqual(s.x(s.found.end), right - 30, delta=2)
        QTest.mouseMove(s, QPoint(right + 25, 60)); self.assertTrue(s.pull.isActive()); QTest.qWait(400)
        self.assertGreater(s.view[1], wide); self.assertLessEqual(s.x(s.found.end), s.track().right() + 26); self.assertGreater(self.effect(w)['duration'], wide - 1)
        self.assertAlmostEqual(s.found.hold, .75, places=2)
        QTest.mouseRelease(s, Qt.LeftButton, Qt.NoModifier, QPoint(right + 25, 60)); self.assertFalse(s.pull.isActive()); self.assertLessEqual(s.x(s.found.end), s.track().right() + 1)

    def test_long_clip_shows_a_close_up_and_the_map_moves_the_zoom(self):
        w = self.window(90.); s = w.inspector.zoom_controls.strip
        self.assertTrue(s.close_up); self.assertGreater(s.x(s.found.end) - s.x(s.found.start), 80)
        r = s.map(); QTest.mouseClick(s, Qt.LeftButton, Qt.NoModifier, QPoint(round(r.center().x()), 94)); self.app.processEvents()
        self.assertAlmostEqual(self.effect(w)['start_time'], 45., delta=2.); self.assertTrue(s.view[0] < 45 < s.view[1])

    def test_looking_at_an_old_zoom_does_not_change_it(self):
        w = self.window(); item = w.project.item_by_id('a'); item.effects = [old_zoom()]; saved = copy.deepcopy(item.effects); w.inspector.select('a'); self.app.processEvents()
        self.assertEqual(w.project.item_by_id('a').effects, saved); self.assertAlmostEqual(w.inspector.zoom_controls.strip.found.end, 5.)
        w.inspector.zoom_controls.duration.change(2.); self.assertFalse(evaluate_single_effect(self.effect(w), 3., 5.).is_active)

    def test_playhead_follows_a_click_beside_the_zoom(self):
        w = self.window(); s = w.inspector.zoom_controls.strip
        QTest.mouseClick(s, Qt.LeftButton, Qt.NoModifier, QPoint(round(s.x(4.)), 45)); self.assertAlmostEqual(w.project.playhead, 4., delta=.05)


if __name__ == '__main__':
    unittest.main()
