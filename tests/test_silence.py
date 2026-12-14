"""Automatic speech finding and curse placement: no settings, no lost words."""
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kinetic_cut import curse_words, silence


def track(*parts):
    """(seconds, level dB, voice probability) to per-10 ms arrays."""
    level = np.concatenate([np.full(round(s * 100), float(l)) for s, l, v in parts])
    voice = np.concatenate([np.full(round(s * 100), float(v)) for s, l, v in parts])
    return level, voice, sum(p[0] for p in parts)


class ChooseTests(unittest.TestCase):
    def rounded(self, *parts):
        level, voice, duration = track(*parts)
        return [(round(a, 2), round(b, 2)) for a, b in silence.choose(level, voice, duration)]

    def test_dead_air_goes_and_short_rhythm_stays(self):
        self.assertEqual(self.rounded((1, -15, .9), (.1, -50, .1), (1, -15, .9), (2, -50, 0), (1, -15, .9)),
                         [(0, 2.15), (4.07, 5.1)])

    def test_breath_and_hum_are_not_speech(self):
        self.assertEqual(self.rounded((1, -15, .9), (.5, -50, 0), (.5, -28, 0), (1, -50, 0), (1, -15, .9)),
                         [(0, 1.05), (2.97, 4)])

    def test_soft_sentence_is_kept(self):
        self.assertEqual(self.rounded((2, -15, .9), (2, -55, 0), (1, -40, .8), (2, -55, 0), (2, -15, .9)),
                         [(0, 2.05), (3.97, 5.05), (6.97, 9)])

    def test_consonant_before_voice_is_kept(self):
        self.assertEqual(self.rounded((1, -55, 0), (.15, -30, 0), (1, -15, .9), (1, -55, 0)), [(.97, 2.2)])

    def test_no_speech_and_constant_speech(self):
        self.assertEqual(self.rounded((3, -20, 0)), [])
        self.assertEqual(self.rounded((3, -15, .9)), [(0, 3)])

    def test_cancel_stops_before_work(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'tone.wav'
            with wave.open(str(path), 'wb') as out:
                out.setnchannels(1); out.setsampwidth(2); out.setframerate(16000); out.writeframes(bytes(64000))
            with self.assertRaises(InterruptedError):
                silence.speech_ranges(str(path), 0, 2, cancelled=lambda: True)
            seen = []
            self.assertEqual(silence.speech_ranges(str(path), 0, 2, progress=seen.append), [])
            self.assertEqual(seen[-1], 1.)


class CurseTests(unittest.TestCase):
    def sound(self):
        rate = 16000; t = np.arange(rate) / rate
        noise = np.random.default_rng(1).normal(0, .03, rate)
        voice = sum(np.sin(2 * np.pi * 140 * k * t) / k for k in range(1, 8)) * .2
        # "f" from 0.30, vowel from 0.40 to 0.55
        return np.where((t >= .4) & (t < .55), voice, np.where((t >= .3) & (t < .4), noise, 0)).astype('f4')

    def test_cut_starts_at_the_vowel_and_keeps_the_first_consonant(self):
        word = SimpleNamespace(text='fuck', start=.3, end=.58)
        (start, end), = curse_words.word_cuts([word, SimpleNamespace(text='goddamn', start=.6, end=.9)], self.sound())
        self.assertAlmostEqual(start, .4, delta=.025); self.assertAlmostEqual(end, .62, places=2)

    def test_cut_maps_through_speed_and_across_clips(self):
        spans = [(0, 2, 10, 1), (2, 2, 12, 2)]
        self.assertEqual(curse_words.to_timeline([(1.5, 2.5)], spans), [(11.5, 12), (12, 12.25)])


if __name__ == '__main__':
    unittest.main()
