"""Saved zoom presets: a separate list for every zoom effect."""
import os, unittest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox
from kinetic_cut import zoom_timing as zt
from kinetic_cut.config import load_settings
from kinetic_cut.model import MediaItem, Project, TimelineItem
from kinetic_cut.video_presets import PresetNameDialog
from kinetic_cut.visual_fx import default_visual_fx
from kinetic_cut.zoom_presets import CHOSEN, KEY, apply, capture


class ZoomPresetValueTests(unittest.TestCase):
    def test_every_zoom_comes_back_the_same(self):
        for name in zt.PRESETS:
            source = default_visual_fx(name); source.update(zoom_target=1.7, center_x=.3)
            zt.set_length(source, 8., 3.)
            other = default_visual_fx(name); apply(other, 8., capture(source, 8.))
            self.assertEqual([round(v, 3) for v in zt.phases(other, 8.)[1:]], [round(v, 3) for v in zt.phases(source, 8.)[1:]], name)
            for key in ('zoom_start', 'zoom_target', 'center_x', 'easing', 'zoom_return'): self.assertEqual(other.get(key), source.get(key), (name, key))

    def test_place_on_the_clip_is_kept_and_short_clips_fit(self):
        values = capture(zt.set_length(default_visual_fx('Punch Zoom'), 9., 4.), 9.)
        target = default_visual_fx('Punch Zoom'); zt.store(target, 9., zt.Phases(2., .15, .7, .3)); apply(target, 9., values)
        self.assertAlmostEqual(zt.phases(target, 9.).start, 2., 3); self.assertAlmostEqual(zt.phases(target, 9.).total, 4., 3)
        short = default_visual_fx('Punch Zoom'); apply(short, 1.5, values); self.assertLessEqual(zt.phases(short, 1.5).end, 1.5 + 1e-6)

    def test_a_push_in_that_fills_its_clip_fills_the_next_one(self):
        values = capture(default_visual_fx('Slow Push-In'), 5.); other = default_visual_fx('Slow Push-In'); apply(other, 12., values)
        self.assertAlmostEqual(zt.phases(other, 12.).total, 12., 2)


class ZoomPresetStripTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from kinetic_cut.ui import MainWindow
        self.w = MainWindow(); self.w.autosave_timer.stop(); self.w.settings.pop(KEY, None)
        self.w.set_project(Project(media=[MediaItem('m', 'missing.mp4', 'video', 'clip', 30, 1920, 1080)],
            timeline=[TimelineItem(n, 'm', 'video_1', at, 6, effects=[default_visual_fx(fx)]) for n, at, fx in (('a', 0, 'Punch Zoom'), ('b', 6, 'Punch Zoom'), ('c', 12, 'Smooth Zoom'))]))
        self.w.show(); self.strip = self.w.inspector.zoom_presets; self.pick('a')

    def tearDown(self): self.w.dirty = False; self.w.close(); self.w.deleteLater(); self.app.processEvents()

    def pick(self, *ids): self.w.timeline.select_ids(set(ids), ids[0]); self.w.inspector.select(ids[0]); self.w.inspector.tabs.setCurrentIndex(2)

    def fx(self, clip): return self.w.project.item_by_id(clip).effects[0]

    def name(self, text, action):
        def enter(): dialog = self.app.activeModalWidget(); self.assertIsInstance(dialog, PresetNameDialog); dialog.name.setText(text); dialog.save.click()
        QTimer.singleShot(0, enter); action()

    def press(self, label, action):
        def click(): dialog = self.app.activeModalWidget(); self.assertIsInstance(dialog, QMessageBox); next(b for b in dialog.buttons() if b.text().replace('&', '') == label).click()
        QTimer.singleShot(0, click); action()

    def test_save_apply_rename_overwrite_and_delete(self):
        self.w.inspector.edit_effect('zoom_target', 2.2); self.w.inspector.zoom_controls.duration.change(3.); self.w.inspector.zoom_controls.hold.change(2.); self.name('Big', self.strip.tiles[-1].click)
        self.assertEqual(self.strip.combo.currentText(), 'Big'); self.assertEqual(load_settings()[KEY], self.w.settings[KEY])
        self.pick('c'); self.assertEqual(self.strip.combo.count(), 1); self.assertFalse(self.strip.combo.isEnabled())     # Smooth Zoom has its own, empty list.
        self.name('Big', self.strip.tiles[-1].click); self.assertEqual(set(self.w.settings[KEY]), {'Punch Zoom', 'Smooth Zoom'})
        self.pick('b'); self.assertEqual(self.strip.combo.currentText(), 'No preset selected'); before = len(self.w._history)
        self.assertFalse(self.strip.save.isVisible()); self.strip.tiles[0].click(); self.assertTrue(self.strip.tiles[0].isChecked() and self.strip.save.isVisible())
        self.assertAlmostEqual(self.fx('b')['zoom_target'], 2.2); self.assertAlmostEqual(self.fx('b')['zoom_hold_duration'], 2., 2); self.assertEqual(self.fx('b')[CHOSEN], self.fx('a')[CHOSEN])
        self.assertAlmostEqual(self.w.inspector.vfx_zoom_target.spin.value(), 2.2); self.assertEqual(len(self.w._history), before + 1)
        self.w.undo(); self.assertAlmostEqual(self.fx('b')['zoom_target'], 1.35); self.pick('a')
        self.name('Huge', self.strip.rename.click); self.assertEqual(self.strip.combo.currentText(), 'Huge')
        self.w.inspector.edit_effect('zoom_target', 3.); self.strip.save.click(); self.assertEqual(self.strip.current()['values']['zoom_target'], 3.)
        self.press('Yes', self.strip.delete.click); self.assertEqual(set(self.w.settings[KEY]), {'Smooth Zoom'}); self.assertAlmostEqual(self.fx('a')['zoom_target'], 3.)

    def test_choosing_sets_every_selected_clip_with_that_zoom(self):
        self.w.inspector.edit_effect('zoom_target', 1.9); self.name('Mine', self.strip.tiles[-1].click); self.w.inspector.reset_vfx_defaults(); self.assertNotIn(CHOSEN, self.fx('a'))
        self.pick('a', 'b', 'c'); self.strip.combo.setCurrentIndex(1); self.strip.combo.activated.emit(1)
        self.assertEqual([round(self.fx(n)['zoom_target'], 2) for n in 'abc'], [1.9, 1.9, 1.25])

    def test_only_zooms_show_the_row_and_damaged_lists_are_ignored(self):
        self.assertTrue(self.w.inspector.zoom_preset_section.isVisible())
        self.w.settings[KEY] = {'Punch Zoom': [{'id': 'x', 'name': 'Bad', 'values': {'hold': 'no'}}, None]}; self.strip.reload(); self.assertEqual(self.strip.records, [])
        self.fx('a').clear(); self.fx('a').update(default_visual_fx('Camera Shake')); self.pick('a'); self.assertFalse(self.w.inspector.zoom_preset_section.isVisible())


if __name__ == '__main__': unittest.main()
