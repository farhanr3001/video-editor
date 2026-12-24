"""The Inspector's Colours tab, and one colour arithmetic for viewer, stills and export."""
import os, re, unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import numpy as np
from PySide6.QtCore import Qt, QPoint
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from kinetic_cut import colour_ui as cu
from kinetic_cut.model import MediaItem, Project, TimelineItem
from kinetic_cut.visuals import grade_image


class ColourValueTests(unittest.TestCase):
    def test_sliders_and_saved_values_agree(self):
        item = TimelineItem('a', 'm', 'video_1', 0, 3)
        for key in cu.CONTROLS:
            self.assertEqual(cu.shown(item, key), 0, key)
            for value in (100, 37, 0) if key == 'sharpen' else (-100, 37, 100, 0):
                cu.put(item, key, value); self.assertAlmostEqual(cu.shown(item, key), value, 3)
        self.assertEqual(item.colour_grade, {}); self.assertEqual(cu.worn(item), 'Original')

    def test_a_look_replaces_all_colour_and_original_clears_it(self):
        item = TimelineItem('a', 'm', 'video_1', 0, 3, brightness=.3, colour_grade={'exposure': 1.})
        for look in cu.LOOKS:
            cu.wear(item, look); self.assertEqual(cu.worn(item), look[0])
        cu.put(item, 'contrast', 40); self.assertEqual(cu.worn(item), '')
        cu.wear(item, cu.LOOKS[0]); self.assertEqual((item.grayscale, item.brightness, item.contrast, item.saturation, item.sharpen, item.colour_grade), (False, 0., 1., 1., 0., {}))

    def test_warmth_keeps_the_wheels_and_section_resets_stay_apart(self):
        item = TimelineItem('a', 'm', 'video_1', 0, 3, brightness=.2, colour_grade={'lift': [.1, .2, 0.]})
        cu.put(item, 'temperature', 30); self.assertEqual(set(item.colour_grade), {'lift', 'temperature'}); self.assertTrue(cu.advanced_in_use(item))
        cu.reset(item, 'colour'); self.assertEqual(set(item.colour_grade), {'lift'}); self.assertEqual(item.brightness, .2)
        cu.reset(item, 'picture'); self.assertEqual(item.brightness, 0.)

    def test_stills_use_the_export_arithmetic(self):
        ramp = np.zeros((1, 256, 4), np.uint8); ramp[0, :, :3] = np.arange(256)[:, None]; ramp[0, :, 3] = 255
        image = QImage(ramp.tobytes(), 256, 1, 1024, QImage.Format_RGBA8888)
        for brightness, contrast in ((.2, 1.), (-.2, 1.), (0., 1.5), (.1, .7)):
            out = grade_image(image, False, brightness, contrast, 1., 0.); got = np.array([out.pixelColor(n, 0).green() for n in range(256)])
            light = np.clip(((16 + 219 * np.arange(256) / 255) / 255 - .5) * contrast + .5 + brightness, 0, 1)
            np.testing.assert_allclose(got, np.clip((light * 255 - 16) / 219, 0, 1) * 255, atol=1.6)

    def test_viewer_shader_is_compiled_and_keeps_the_exporters_formula(self):
        root = Path(__file__).resolve().parents[1]
        shader = re.sub(r'\s', '', (root / 'assets/shaders/layer.frag').read_text()); native = re.sub(r'\s', '', (root / 'native/gpu_export.cpp').read_text(encoding='utf-8', errors='replace'))
        self.assertIn('((16.0+219.0*y)/255.0-0.5)*grade.y+0.5+grade.x', shader); self.assertIn('((16+219*y)/255-.5)*grade.y+.5+grade.x', native)
        for name in ('layer', 'matrix'): self.assertGreater((root / f'assets/shaders/{name}.frag.qsb').stat().st_size, 500)


class ColourTabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from kinetic_cut.ui import MainWindow
        self.w = MainWindow(); self.w.autosave_timer.stop()
        self.w.set_project(Project(media=[MediaItem('m', 'missing.mp4', 'video', 'clip', 9, 1920, 1080)], timeline=[TimelineItem(n, 'm', 'video_1', at, 3) for n, at in (('a', 0), ('b', 3))]))
        self.w.timeline.select_ids({'a', 'b'}, 'a'); self.w.inspector.select('a'); self.w.inspector.tabs.setCurrentIndex(3); self.panel = self.w.inspector.colors

    def tearDown(self):
        self.w.dirty = False; self.w.close(); self.w.deleteLater(); self.app.processEvents()

    def test_every_control_edits_all_selected_clips_and_undoes(self):
        clips = lambda: self.w.project.timeline
        self.panel.rows['contrast'].change(50); self.assertEqual([i.contrast for i in clips()], [1.5, 1.5])
        self.panel.rows['temperature'].change(-20); self.assertEqual([i.colour_grade for i in clips()], [{'temperature': -20.}] * 2)
        self.panel.grayscale.click(); self.assertTrue(all(i.grayscale for i in clips()))
        self.panel.tiles[4].click(); self.assertEqual({cu.worn(i) for i in clips()}, {'Teal & Amber'}); self.assertEqual([t.name for t in self.panel.tiles if t.isChecked()], ['Teal & Amber'])
        self.w.undo(); self.assertEqual([(i.contrast, i.grayscale) for i in clips()], [(1.5, True)] * 2)

    def test_advanced_colours_is_last_and_looks_have_pictures(self):
        self.panel.draw(); self.panel.setParent(None); self.panel.resize(340, 760); self.panel.show(); self.app.processEvents()
        self.assertFalse(any(t.picture.isNull() for t in self.panel.tiles))
        last = max(self.panel.tiles, key=lambda t: t.mapTo(self.panel, QPoint()).y())
        self.panel.layout().activate(); self.assertGreater(self.panel.advanced_button.mapTo(self.panel, QPoint()).y(), last.mapTo(self.panel, QPoint()).y())


if __name__ == '__main__': unittest.main()
