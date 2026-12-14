"""Social-app safe-zone guide: viewer chrome only, 9:16 only, never exported."""
import unittest
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QWidget

from kinetic_cut import safe_zone
from kinetic_cut.icons import resource_path
from kinetic_cut.model import Project

ROOT = Path(__file__).resolve().parents[1]


def project(width, height):
    p = Project(); p.settings.width = width; p.settings.height = height
    return p


def painted(key, p, frame, size=(300, 400)):
    image = QImage(*size, QImage.Format_ARGB32_Premultiplied); image.fill(Qt.transparent)
    painter = QPainter(image)
    try: drawn = safe_zone.draw(painter, key, p, frame)
    finally: painter.end()
    return drawn, image


def alpha_in(image, rect):
    return sum(image.pixelColor(x, y).alpha() > 0 for x in range(int(rect.left()), int(rect.right()), 3)
               for y in range(int(rect.top()), int(rect.bottom()), 3))


class SafeZoneTest(unittest.TestCase):
    def test_bundled_guides_are_transparent_full_frame_pictures(self):
        for key, _, name in safe_zone.ZONES:
            image = QImage(str(resource_path('assets', 'safezones', name)))
            self.assertFalse(image.isNull(), name)
            self.assertEqual((image.width(), image.height()), (1080, 1920), name)
            self.assertTrue(image.hasAlphaChannel(), name)
            # Mostly empty: the middle of the frame stays visible.
            self.assertEqual(image.pixelColor(540, 700).alpha(), 0, name)
            self.assertFalse(safe_zone.source_image(key).isNull())

    def test_draws_inside_a_portrait_frame_only(self):
        frame = QRectF(60, 20, 180, 320)
        for key in safe_zone.KEYS:
            drawn, image = painted(key, project(1080, 1920), frame)
            self.assertTrue(drawn, key)
            self.assertGreater(alpha_in(image, frame), 200, key)
            # Nothing outside the composition rectangle.
            self.assertEqual(alpha_in(image, QRectF(0, 0, 58, 400)), 0, key)
            self.assertEqual(alpha_in(image, QRectF(242, 0, 58, 400)), 0, key)
            self.assertEqual(alpha_in(image, QRectF(0, 342, 300, 58)), 0, key)

    def test_tall_phone_side_crop_is_marked(self):
        frame = QRectF(0, 0, 180, 320)
        _, image = painted('tiktok', project(1080, 1920), frame, (180, 320))
        lost = 180 * (1 - safe_zone.TALL_PHONE_KEEP) / 2
        self.assertAlmostEqual(lost / 180, .0897, places=3)
        # Dimmed strip at both sides, clear centre column (picked where no app button sits).
        self.assertGreater(image.pixelColor(3, 120).alpha(), 0)
        self.assertGreater(image.pixelColor(176, 120).alpha(), 0)
        self.assertEqual(image.pixelColor(90, 120).alpha(), 0)

    def test_off_unknown_and_other_shapes_draw_nothing(self):
        frame = QRectF(0, 0, 180, 320)
        for key, p in (('', project(1080, 1920)), ('snapchat', project(1080, 1920)),
                       ('tiktok', project(1920, 1080)), ('tiktok', project(1080, 1080)), ('tiktok', None)):
            drawn, image = painted(key, p, frame, (180, 320))
            self.assertFalse(drawn, (key, p))
            self.assertEqual(alpha_in(image, frame), 0)

    def test_choice_reaches_the_viewer_and_is_remembered(self):
        saved = []
        original = safe_zone.save_settings; safe_zone.save_settings = lambda settings: saved.append(dict(settings))
        try:
            window = QWidget(); window.settings = {'safe_zone': 'youtube_shorts'}
            window.preview = SimpleNamespace(safe_zone='', update=lambda: None)
            combo = safe_zone.SafeZone(window)
            self.assertEqual([combo.itemText(i) for i in range(combo.count())],
                             ['Safe zone: Off', 'Safe zone: TikTok', 'Safe zone: Instagram Reels', 'Safe zone: YouTube Shorts'])
            self.assertEqual(combo.currentData(), 'youtube_shorts')
            self.assertEqual(window.preview.safe_zone, 'youtube_shorts')
            self.assertEqual(saved, [])  # Restoring a saved choice writes nothing.
            combo.setCurrentIndex(1)
            self.assertEqual(window.preview.safe_zone, 'tiktok')
            self.assertEqual(saved[-1]['safe_zone'], 'tiktok')
            combo.setCurrentIndex(0)
            self.assertEqual(window.preview.safe_zone, '')
            self.assertEqual(saved[-1]['safe_zone'], '')
            window.settings = {'safe_zone': 'not-a-zone'}
            self.assertEqual(safe_zone.SafeZone(window).currentIndex(), 0)
            window.deleteLater()
        finally:
            safe_zone.save_settings = original

    def test_both_viewer_painters_and_the_renderer_process_carry_the_guide(self):
        read = lambda name: (ROOT / 'kinetic_cut' / name).read_text(encoding='utf-8')
        self.assertIn('self._draw_safe_zone(painter,frame_rect)', read('widgets.py'))
        self.assertIn('c._draw_safe_zone(painter,frame)', read('gpu_preview.py'))
        # The isolated renderer only knows canvas fields that are sent to it.
        self.assertIn("'read_only','safe_zone')", read('remote_preview.py'))
        self.assertIn('w.safe_zone=SafeZone(w); head.addWidget(w.safe_zone)', read('workspace.py'))

    def test_guide_cannot_reach_an_export(self):
        for name in ('rendergraph.py', 'export_process.py', 'gpu_export.py', 'render_queue.py', 'model.py'):
            self.assertNotIn('safe_zone', (ROOT / 'kinetic_cut' / name).read_text(encoding='utf-8'), name)


if __name__ == '__main__':
    unittest.main()
