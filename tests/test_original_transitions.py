"""The 25 original transitions do what their names say.

Until 20 December 2026 they were placeholders (a Blur Dissolve without blur, a Pixelate without pixels, a Whip Pan
that zoomed through black, a Cross Dissolve that dimmed in the middle). They are now maps in animated_transitions,
and these checks look at the picture each one makes, not only at whether it runs.
"""
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from kinetic_cut import animated_transitions as maps
from kinetic_cut.animated_transitions import CLASSIC_NAMES, classic_values, colour_of, composite, mode_of
from kinetic_cut.transitions import TRANSITION_NAMES, Transition, default_transition_properties

APP = QApplication.instance() or QApplication([])
W, H = 160, 90


def picture(kind):
    """A: fine black-and-white checks on warm colours. B: smooth cool gradient. Easy to tell apart, and A shows blur."""
    y, x = np.mgrid[:H, :W]
    if kind == 'a':
        check = ((x // 4 + y // 4) % 2) * 120
        rgb = np.stack((120 + check, 40 + check * .5, 20 + 200 * x / W), axis=-1)   # the blue ramp makes a sideways move visible
    else:
        rgb = np.stack((20 + x * 0, 60 + 120 * y / H, 100 + 150 * x / W), axis=-1)
    data = np.concatenate((rgb, np.full((H, W, 1), 255)), axis=-1).astype(np.uint8)
    return QImage(data.tobytes(), W, H, W * 4, QImage.Format_RGBA8888).copy()


def pixels(image):
    image = image.convertToFormat(QImage.Format_RGBA8888)
    return np.frombuffer(image.constBits(), np.uint8).reshape(H, image.bytesPerLine() // 4, 4)[:, :W, :3].astype(float)


A_IMAGE, B_IMAGE = picture('a'), picture('b')
A, B = pixels(A_IMAGE), pixels(B_IMAGE)


def frame(name, progress, **properties):
    transition = Transition('t', name, properties=dict(default_transition_properties(name), easing='Linear', **properties))
    return pixels(composite(A_IMAGE, B_IMAGE, transition, progress, (W, H)))


def apart(one, two):
    return float(np.abs(one - two).mean())


class EveryOriginalTransition(unittest.TestCase):
    def test_all_sixty_six_listed_transitions_are_maps(self):
        self.assertEqual(len(TRANSITION_NAMES), 66)
        self.assertEqual(set(TRANSITION_NAMES), set(maps.MAPPED_NAMES))
        self.assertEqual([mode_of(n) for n in CLASSIC_NAMES], list(range(25, 50)))

    def test_each_starts_on_the_old_clip_and_ends_on_the_new_one(self):
        for name in CLASSIC_NAMES:
            self.assertLess(apart(frame(name, .002), A), 6., name + ' start')
            self.assertLess(apart(frame(name, .998), B), 6., name + ' end')

    def test_none_is_a_hard_cut(self):
        """Somewhere inside the transition the picture is clearly neither clip."""
        for name in CLASSIC_NAMES:
            best = max(min(apart(frame(name, p), A), apart(frame(name, p), B)) for p in (.25, .4, .5, .6, .75))
            self.assertGreater(best, 12., name)

    def test_each_is_its_own_look(self):
        """No two of them give the same pictures (Smooth Dissolve used to be Cross Dissolve, Whip Pan the Whoosh)."""
        looks = {name: np.concatenate([frame(name, p) for p in (.25, .5, .75)]) for name in CLASSIC_NAMES}
        names = list(looks)
        for i, one in enumerate(names):
            for two in names[i + 1:]:
                self.assertGreater(apart(looks[one], looks[two]), 1.5, one + ' / ' + two)


class WhatEachOneDoes(unittest.TestCase):
    def test_cross_dissolve_is_an_even_blend_with_no_dark_dip(self):
        for p in (.25, .5, .75):
            self.assertLess(apart(frame('Cross Dissolve', p), A * (1 - p) + B * p), 1.2, p)
        self.assertGreaterEqual(frame('Cross Dissolve', .5).mean() + 1, min(A.mean(), B.mean()))

    def test_smooth_dissolve_starts_and_lands_more_gently(self):
        self.assertLess(apart(frame('Smooth Dissolve', .2), A), apart(frame('Cross Dissolve', .2), A) - 3)
        self.assertLess(apart(frame('Smooth Dissolve', .5), A * .5 + B * .5), 1.2)

    def test_additive_dissolve_blooms_bright_and_finishes(self):
        self.assertGreater(frame('Additive Dissolve', .5).mean(), max(A.mean(), B.mean()) + 20)
        self.assertLess(apart(frame('Additive Dissolve', .999), B), 2.)

    def test_dips_reach_their_colour_in_the_middle(self):
        self.assertLess(frame('Dip to Black', .5).max(), 3.)
        self.assertGreater(frame('Dip to Color / White Flash', .5).min(), 252.)
        orange = frame('Dip to Color / White Flash', .5, color='#ff8000')
        self.assertLess(apart(orange, np.zeros_like(A) + (255, 128, 0)), 1.5)
        self.assertLess(apart(frame('Dip to Black', .25), A * .5), 1.5)        # half way down, still the old clip

    def test_blur_dissolve_really_blurs(self):
        def detail(image):
            return float(np.abs(np.diff(image, axis=1)).mean())
        sharp = detail(A * .7 + B * .3)
        self.assertLess(detail(frame('Blur Dissolve', .35)), sharp * .4)
        self.assertLess(detail(frame('Blur Dissolve', .35, blur_radius=60)), detail(frame('Blur Dissolve', .35, blur_radius=6)))

    def test_wipes_travel_the_way_their_names_say(self):
        left, right = frame('Wipe Left', .5, intensity=0), frame('Wipe Right', .5, intensity=0)
        self.assertLess(apart(left[:, W * 3 // 4:], B[:, W * 3 // 4:]), 3.); self.assertLess(apart(left[:, :W // 4], A[:, :W // 4]), 3.)
        self.assertLess(apart(right[:, :W // 4], B[:, :W // 4]), 3.); self.assertLess(apart(right[:, W * 3 // 4:], A[:, W * 3 // 4:]), 3.)
        up, down = frame('Wipe Up', .5, intensity=0), frame('Wipe Down', .5, intensity=0)
        self.assertLess(apart(up[H * 3 // 4:], B[H * 3 // 4:]), 3.); self.assertLess(apart(up[:H // 4], A[:H // 4]), 3.)
        self.assertLess(apart(down[:H // 4], B[:H // 4]), 3.); self.assertLess(apart(down[H * 3 // 4:], A[H * 3 // 4:]), 3.)

    def test_split_and_clock_wipes_open_from_the_middle_and_from_twelve(self):
        split = frame('Split Wipe', .5, intensity=0)
        self.assertLess(apart(split[:, W // 2 - 8:W // 2 + 8], B[:, W // 2 - 8:W // 2 + 8]), 3.)
        self.assertLess(apart(split[:, :12], A[:, :12]), 3.)
        tall = frame('Split Wipe', .5, direction='Vertical', intensity=0)
        self.assertLess(apart(tall[H // 2 - 5:H // 2 + 5], B[H // 2 - 5:H // 2 + 5]), 3.); self.assertLess(apart(tall[:6], A[:6]), 3.)
        clock = frame('Clock Wipe', .25, intensity=0)                      # a quarter turn: top right is new, the rest old
        self.assertLess(apart(clock[4:H // 2 - 8, W // 2 + 12:], B[4:H // 2 - 8, W // 2 + 12:]), 4.)
        self.assertLess(apart(clock[H // 2 + 8:], A[H // 2 + 8:]), 3.)

    def test_a_reveal_shows_even_between_two_cuts_of_the_same_shot(self):
        """Owner report: Split Wipe 'does nothing' on a webcam cut. A reveal between near-identical pictures was invisible."""
        from kinetic_cut.animated_transitions import LIT_REVEALS, MAPPED_NAMES
        self.assertTrue(set(LIT_REVEALS) <= set(MAPPED_NAMES))
        for name in LIT_REVEALS:
            transition = Transition('t', name, properties=dict(default_transition_properties(name), easing='Linear'))
            seen = max(apart(pixels(composite(A_IMAGE, A_IMAGE, transition, p, (W, H))), A) for p in (.2, .35, .5, .65))
            self.assertGreater(seen, 2.5, name)                       # the same picture on both sides, and it still shows
            self.assertLess(apart(pixels(composite(A_IMAGE, A_IMAGE, transition, .999, (W, H))), A), 1.5, name)   # and it settles
        self.assertLess(apart(frame('Wipe Left', .5, intensity=0), np.where(np.arange(W)[None, :, None] >= W // 2, B, A)), 6.)   # Intensity 0: plain wipe

    def test_pushes_move_both_clips_as_one_strip(self):
        left = frame('Push Left (Swipe)', .5, motion_blur=False)
        self.assertLess(apart(left[:, :W // 2], A[:, W // 2:]), 4.); self.assertLess(apart(left[:, W // 2:], B[:, :W // 2]), 4.)
        right = frame('Push Right (Swipe)', .5, motion_blur=False)
        self.assertLess(apart(right[:, W // 2:], A[:, :W // 2]), 4.); self.assertLess(apart(right[:, :W // 2], B[:, W // 2:]), 4.)
        up = frame('Push Up (Swipe)', .5, motion_blur=False)
        self.assertLess(apart(up[:H // 2], A[H // 2:]), 4.); self.assertLess(apart(up[H // 2:], B[:H // 2]), 4.)
        down = frame('Push Down (Swipe)', .5, motion_blur=False)
        self.assertLess(apart(down[H // 2:], A[:H // 2]), 4.); self.assertLess(apart(down[:H // 2], B[H // 2:]), 4.)
        blurred = frame('Push Left (Swipe)', .5)
        self.assertGreater(apart(blurred, left), 1.)                      # the motion blur switch does something
        self.assertGreater(blurred[:, W // 2 - 2:W // 2 + 2].mean(), 30)   # and the seam is not a black bar

    def test_slides_keep_one_clip_still(self):
        slide_in = frame('Slide In', .5, shadow=False)
        self.assertLess(apart(slide_in[:, :W // 2], A[:, :W // 2]), 3.); self.assertLess(apart(slide_in[:, W // 2:], B[:, :W // 2]), 4.)
        slide_out = frame('Slide Out', .5)
        self.assertLess(apart(slide_out[:, W // 2:], B[:, W // 2:]), 3.); self.assertLess(apart(slide_out[:, :W // 2], A[:, W // 2:]), 4.)
        self.assertGreater(apart(frame('Slide In', .5), slide_in), .2)   # the shadow in front of the arriving clip
        from_left = frame('Slide In', .5, direction='Right', shadow=False)
        self.assertLess(apart(from_left[:, :W // 2], B[:, W // 2:]), 4.)

    def test_whoosh_zooms_in_and_whip_pan_pans(self):
        early = frame('Zoom In (Whoosh)', .3, motion_blur=False)
        self.assertGreater(apart(early, A), 10.)                                  # the old clip has grown
        self.assertGreater(apart(frame('Zoom In (Whoosh)', .3), early), 1.)        # zoom blur on top
        self.assertGreater(apart(frame('Zoom In (Whoosh)', .3, zoom_scale=4.), early), 3.)
        whip = frame('Whip Pan Transition', .5)
        self.assertGreater(whip.mean(), 40.)                                       # no trip through black any more
        self.assertGreater(apart(whip, frame('Push Left (Swipe)', .5)), 3.)        # heavier streaks than a push
        self.assertGreater(apart(whip, frame('Zoom In (Whoosh)', .5)), 10.)

    def test_pixelate_makes_blocks(self):
        image = frame('Pixelate', .5)
        block = image[:, :32]                                 # 20 cells across 160 px: each cell is 8 px wide
        self.assertLess(float(np.abs(block[:, 1:8] - block[:, 0:7]).mean()), .5)
        self.assertGreater(apart(frame('Pixelate', .5, max_pixel_size=80), image), 2.)

    def test_rgb_split_pulls_red_and_blue_apart(self):
        image = frame('RGB Split Glitch', .3, shake=False); plain = A * .0 + frame('Cross Dissolve', 0.)
        self.assertGreater(float(np.abs(image[..., 0] - plain[..., 0]).mean()), 8.)     # red moved
        self.assertLess(float(np.abs(image[..., 1] - plain[..., 1]).mean()), 2.)        # green stayed
        self.assertGreater(apart(frame('RGB Split Glitch', .3, shake=False, offset_px=40), image), 2.)

    def test_glitch_film_roll_and_flare_change_the_picture_their_own_way(self):
        glitch = frame('Digital Glitch', .5)
        rows = [apart(glitch[y:y + 1], A[y:y + 1]) for y in range(0, H, 4)]
        self.assertGreater(max(rows) - min(rows), 8.)                              # rows are shoved by different amounts
        roll = frame('Film Roll', .2)
        self.assertGreater(apart(roll, A), 10.)                                    # the frame has slipped upward
        self.assertLess(apart(np.sort(roll.reshape(-1, 3), axis=0)[::40], np.sort(A.reshape(-1, 3), axis=0)[::40]), 14.)  # same picture, moved
        flare = frame('Lens Flare Flash', .5)
        self.assertGreater(flare[H // 2 - 1:H // 2 + 1].mean(), 240.)              # the streak across the middle
        self.assertGreater(flare.mean(), (A.mean() + B.mean()) / 2 + 25)
        self.assertGreater(apart(frame('Lens Flare Flash', .5, color='#ff0000'), flare), 5.)


class PanelValuesReachThePicture(unittest.TestCase):
    def test_values_are_bounded_and_survive_bad_input(self):
        for name in CLASSIC_NAMES:
            for properties in (None, {}, default_transition_properties(name),
                               dict(blur_radius='x', intensity=float('nan'), zoom_scale=1e9, offset_px=-5, feather=None, direction='Sideways', color='nope')):
                values = classic_values(name, properties)
                self.assertEqual(len(values), 6, name); self.assertTrue(all(np.isfinite(values)), name)
                self.assertEqual(len(colour_of(Transition('t', name, properties=properties or {}))), 3)

    def test_named_directions_ignore_a_stale_direction_property(self):
        self.assertEqual(classic_values('Wipe Right', dict(direction='Up'))[3:5], [-1., 0.])
        self.assertEqual(classic_values('Push Down (Swipe)', dict(direction='Left'))[3:5], [0., -1.])
        self.assertEqual(classic_values('Whip Pan Transition', dict(direction='Up'))[3:5], [0., 1.])


class ShadersComeFromTheSameMaps(unittest.TestCase):
    def test_viewer_and_export_shaders_exist_for_every_original(self):
        native = (ROOT / 'native/legacy_transitions.inc').read_text(encoding='utf-8')
        self.assertEqual({int(n) for n in re.findall(r'#if KINETIC_TRANSITION_MODE == (\d+)', native)}, set(range(1, 67)) - set())
        for name in CLASSIC_NAMES:
            mode = mode_of(name)
            viewer = (ROOT / f'assets/shaders/transition_{mode}.frag').read_text(encoding='utf-8')
            self.assertIn(maps.shader_map(name, 'glsl'), viewer, name)
            self.assertIn(maps.shader_finish(name, 'glsl'), viewer, name)
            self.assertIn(maps.shader_map(name, 'hlsl'), native, name)
            self.assertTrue((ROOT / f'assets/shaders/transition_{mode}.frag.qsb').is_file(), name)

    def test_the_exporter_only_takes_the_originals_from_a_matching_build(self):
        recorded = (ROOT / 'assets/native/gpu_export.modes').read_text().split()
        self.assertGreaterEqual(int(recorded[0]), 66); self.assertGreaterEqual(int(recorded[1]), 2)
        self.assertEqual(maps.classic_native_names(), CLASSIC_NAMES)
        self.assertFalse(set(maps.native_names()) & set(CLASSIC_NAMES))   # they are placed crop-local, not as whole frames


if __name__ == '__main__':
    unittest.main()
