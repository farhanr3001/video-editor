"""The Inspector's Audio controls and the picture of the clip's sound."""
import os, unittest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from kinetic_cut.audio_ui import shape
from kinetic_cut.model import MediaItem, Project, TimelineItem
from kinetic_cut.waveforms import Waveform


def tone(seconds=10, level=.5):
    peak = round(level * 32768); return Waveform(np.tile([[-peak, peak]], (seconds * 1000, 1)))


class ShapeTests(unittest.TestCase):
    def test_volume_fades_and_trim_show_as_they_sound(self):
        item = TimelineItem('a', 'm', 'audio_1', 0, 4, in_point=2.)
        self.assertAlmostEqual(float(shape(tone(), item, 100)[50, 1]), .5, 2)
        item.gain_db = 6.0206; self.assertAlmostEqual(float(shape(tone(), item, 100)[50, 1]), 1., 2)
        item.gain_db = 0.; item.fade_in = item.fade_out = 1.; faded = shape(tone(), item, 100)[:, 1]
        self.assertLess(faded[0], .02); self.assertLess(faded[-1], .02); self.assertAlmostEqual(float(faded[50]), .5, 2)
        item.fade_in = item.fade_out = 0.; item.in_point = 8.; self.assertEqual(float(shape(tone(), item, 100)[-1, 1]), 0.)       # Past the end of the sound.
        self.assertIsNone(shape([], item, 100))


class EarTests(unittest.TestCase):
    """Real FFmpeg output: a low tone recorded on the left, a high one on the right."""
    def heard(self, **values):
        import subprocess
        from kinetic_cut.process import run as run_process
        from kinetic_cut.rendergraph import audio_filters
        item = TimelineItem('a', 'm', 'audio_1', 0, .5, **values)
        done = run_process(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'aevalsrc=.4*sin(2*PI*400*t)|.4*sin(2*PI*2000*t):s=48000:d=0.5', '-af', audio_filters(item), '-f', 'f32le', '-'], stdout=subprocess.PIPE, check=True, timeout=60)
        sound = np.frombuffer(done.stdout, np.float32).reshape(-1, 2)[:24000]; freq = np.abs(np.fft.rfft(sound, axis=0)) / 12000
        return [[round(float(freq[hz // 2, ear]), 2) for hz in (400, 2000)] for ear in (0, 1)]      # Per ear: low tone, high tone.

    def test_one_ear_off_moves_everything_to_the_other(self):
        self.assertEqual(self.heard(), [[.4, 0.], [0., .4]])
        self.assertEqual(self.heard(ear_left=0.), [[0., 0.], [.2, .2]]); self.assertEqual(self.heard(ear_right=0.), [[.2, .2], [0., 0.]])
        self.assertEqual(self.heard(ear_left=50., ear_right=50.), [[.2, 0.], [0., .2]]); self.assertEqual(self.heard(ear_left=0., ear_right=0.), [[0., 0.], [0., 0.]])

    def test_saved_with_the_clip_and_old_projects_keep_both_ears(self):
        import json, tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'p.kcut'; p = Project(timeline=[TimelineItem('a', 'm', 'audio_1', 0, 1, ear_left=0.)]); p.save(path); self.assertEqual(Project.load(path).timeline[0].ear_left, 0.)
            data = json.loads(path.read_text('utf-8')); data['timeline'][0].pop('ear_left'); path.write_text(json.dumps(data), 'utf-8'); self.assertEqual(Project.load(path).timeline[0].ear_left, 100.)


class AudioTabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from kinetic_cut.ui import MainWindow
        self.w = MainWindow(); self.w.autosave_timer.stop(); self.w.request_waveform = lambda media: None
        self.w.set_project(Project(media=[MediaItem('m', 'missing.wav', 'audio', 'Sound', 10., has_audio=True)], timeline=[TimelineItem(n, 'm', 'audio_1', at, 4) for n, at in (('a', 1), ('b', 6))]))
        self.w.timeline.waveforms['m'] = tone(); self.w.show(); self.w.timeline.select_ids({'a'}, 'a'); self.w.inspector.select('a'); self.w.inspector.tabs.setCurrentIndex(1)
        for _ in range(4): self.app.processEvents()
        self.panel = self.w.inspector.audio; self.picture = self.panel.picture; self.picture.follow()

    def tearDown(self): self.w.dirty = False; self.w.close(); self.w.deleteLater(); self.app.processEvents()

    def clip(self, n='a'): return self.w.project.item_by_id(n)

    def test_volume_changes_the_picture_and_warns_before_distorting(self):
        self.assertAlmostEqual(self.picture.peak, .5, 2); self.assertIn('-6.0 dB', self.picture.verdict(self.clip())[0])
        self.panel.rows['gain_db'].change(12.); self.picture.follow(); self.assertGreater(self.picture.peak, 1.9); self.assertIn('Too loud', self.picture.verdict(self.clip())[0])
        self.w.undo(); self.picture.follow(); self.assertAlmostEqual(self.picture.peak, .5, 2)
        self.clip().muted = True; self.assertIn('muted', self.picture.verdict(self.clip())[0]); self.assertFalse(self.picture.grab().isNull())

    def test_click_moves_the_playhead_to_that_moment(self):
        r = self.picture.track(); QTest.mouseClick(self.picture, Qt.LeftButton, Qt.NoModifier, QPoint(round(r.left() + r.width() * .75), 30))
        self.assertAlmostEqual(self.w.project.playhead, 4., delta=.05)

    def test_sliders_edit_every_selected_clip_and_sections_reset(self):
        self.w.timeline.select_ids({'a', 'b'}, 'a'); self.w.inspector.select('a')
        for key, value in (('pan', -.5), ('pitch_semitones', 3), ('pitch_cents', 20)): self.panel.rows[key].change(value, True)
        for n in 'ab': self.assertEqual((self.clip(n).pan, self.clip(n).pitch_semitones, self.clip(n).pitch_cents), (-.5, 3, 20))
        self.panel.sections['pitch'].reset_button.click(); self.assertEqual((self.clip().pitch_semitones, self.clip().pitch_cents, self.clip().pan), (0, 0, -.5))

    def test_ears_start_closed_edit_and_reset(self):
        ears = self.panel.sections['ears']; self.assertFalse(ears.toggle.isChecked()); self.assertTrue(self.panel.sections['pitch'].toggle.isChecked())
        self.assertEqual((self.panel.rows['ear_left'].spin.value(), self.panel.rows['ear_left'].slider.value()), (100, 1000))
        self.panel.rows['ear_left'].change(0, True); self.assertEqual((self.clip().ear_left, self.clip().ear_right), (0, 100)); self.assertIn('Right ear only', self.picture.verdict(self.clip())[0])
        ears.reset_button.click(); self.assertEqual((self.clip().ear_left, self.clip().ear_right), (100, 100))

    def test_no_sound_yet_and_live_levels(self):
        self.w.timeline.waveforms.clear(); self.picture.follow(); self.assertIsNone(self.picture.values); self.assertFalse(self.picture.grab().isNull())
        self.w.inspector.set_audio_levels({'audio_1': (.5, .25, False)}); self.assertEqual(self.picture.levels, (.5, .25))
        self.assertGreater(self.picture.y(), max(section.y() for section in self.panel.sections.values()))


if __name__ == '__main__': unittest.main()
