"""Every transition is drawn by the graphics card in the viewer, with the picture the export gives.

The 25 original transitions used to be painted on the processor in the viewer, which
also forced both clips onto slower decoding and flashed a wrong first frame.
"""
import os
import re
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('KINETIC_CUT_HOME', tempfile.mkdtemp(prefix='kc-transition-gpu-'))

from kinetic_cut import gpu_preview
from kinetic_cut.animated_transitions import ALL_NAMES, mode_of
from kinetic_cut.legacy_transition_gpu import NAMES as ORIGINAL
from kinetic_cut.model import Crop, MediaItem, Project, ProjectSettings, TimelineItem, Transform
from kinetic_cut.transitions import TRANSITION_NAMES, Transition, apply_easing

ROOT = Path(__file__).resolve().parents[1]


def scene(name='Cross Dissolve', left=None, right=None):
    media = [MediaItem('a', 'C:/fixtures/a.mp4', 'video', 'a', 10, 1920, 1080, 60., False),
             MediaItem('b', 'C:/fixtures/b.mp4', 'video', 'b', 10, 1920, 1080, 60., False)]
    one = TimelineItem('one', 'a', 'video_1', 0, 2, transform=left or Transform(.5, .5, 1))
    two = TimelineItem('two', 'b', 'video_1', 2, 2, transform=right or Transform(.5, .5, 1))
    joined = Transition('t', name, track='video_1', start=1.5, duration=1, left_item_id='one', right_item_id='two')
    return Project(settings=ProjectSettings(1920, 1080, 60), media=media, timeline=[one, two], transitions=[joined]), joined


class EveryTransitionOnTheGraphicsCard(unittest.TestCase):
    def test_each_listed_transition_has_a_viewer_shader(self):
        self.assertEqual(set(TRANSITION_NAMES) - set(ORIGINAL) - set(ALL_NAMES), set())
        for name in TRANSITION_NAMES:
            mode = 25 + ORIGINAL.index(name) if name in ORIGINAL else mode_of(name)
            self.assertTrue((ROOT / f'assets/shaders/transition_{mode}.frag.qsb').is_file(), name)
        self.assertTrue((ROOT / 'assets/qml/GpuLegacyTransition.qml').is_file())

    def test_each_listed_transition_is_drawn_on_the_card_between_ordinary_clips(self):
        for name in TRANSITION_NAMES:
            project, joined = scene(name)
            self.assertTrue(gpu_preview.transition_supported(project, joined), name)

    def test_webcam_sized_cropped_round_and_flipped_clips_stay_on_the_card(self):
        project, joined = scene('Cross Dissolve', Transform(.3, .7, .4, shape='circle'), Transform(.35, .65, .5, flip_horizontal=True, shape='circle'))
        project.timeline[0].crop = Crop(.1, .1, .7, .8); project.timeline[1].opacity = 60
        self.assertTrue(gpu_preview.transition_supported(project, joined))
        state = gpu_preview.legacy_pair_state(project, joined, 2.0)
        self.assertEqual(state['more'][0], 1.)                                   # Round mask is applied by the shader.
        self.assertAlmostEqual(state['tint'][3], .8, places=3)                   # Opacity blends 100 % to 60 % halfway.

    def test_the_first_frame_is_exactly_the_outgoing_clip_in_its_own_place(self):
        """The reported flash: frame one of a dissolve showed a wrongly sized picture."""
        project, joined = scene('Cross Dissolve', Transform(.3, .7, .4), Transform(.6, .4, .8))
        start = gpu_preview.legacy_pair_state(project, joined, joined.start)
        self.assertEqual(start['progress'], 0.)
        from kinetic_cut.legacy_transition_gpu import _target
        own = _target(project, project.timeline[0])
        for got, want in zip(start['rect'], (own.x(), own.y(), own.width(), own.height())):
            self.assertAlmostEqual(got, want, places=6)
        end = gpu_preview.legacy_pair_state(project, joined, joined.end)
        other = _target(project, project.timeline[1])
        for got, want in zip(end['rect'], (other.x(), other.y(), other.width(), other.height())):
            self.assertAlmostEqual(got, want, places=6)
        self.assertEqual(end['progress'], 1.)

    def test_progress_follows_the_chosen_easing_and_the_rectangle_moves_evenly(self):
        project, joined = scene('Wipe Right', Transform(.25, .5, .5), Transform(.75, .5, .5))
        joined.properties = dict(easing='Ease In')
        state = gpu_preview.legacy_pair_state(project, joined, 1.75)
        self.assertAlmostEqual(state['progress'], apply_easing(.25, 'Ease In'), places=6)
        self.assertAlmostEqual(state['rect'][0] + state['rect'][2] / 2, 1920 * (.25 + .5 * .25), places=3)
        self.assertEqual(state['mode'], 25 + ORIGINAL.index('Wipe Right'))

    def test_dip_colour_and_one_sided_transitions(self):
        project, joined = scene('Dip to Color / White Flash'); joined.properties = dict(color='#ff8000')
        tint = gpu_preview.legacy_pair_state(project, joined, 2.)['tint']
        self.assertAlmostEqual(tint[0], 1., places=3); self.assertAlmostEqual(tint[1], 128 / 255, places=3); self.assertAlmostEqual(tint[2], 0., places=3)
        project, joined = scene('Cross Dissolve'); joined.right_item_id = ''                 # A fade out at the end of a clip.
        self.assertTrue(gpu_preview.transition_supported(project, joined))
        self.assertEqual(gpu_preview.legacy_pair_state(project, joined, 2.)['flags'][:2], (1., 0.))

    def test_turned_or_tilted_clips_keep_the_exact_compatibility_picture(self):
        for change in (dict(rotation=15.), dict(pitch=20.), dict(yaw=-20.)):
            project, joined = scene('Push Left (Swipe)', Transform(.5, .5, 1, **change))
            self.assertFalse(gpu_preview.transition_supported(project, joined), change)
        project, joined = scene('Wave Sweep', Transform(.5, .5, 1, rotation=15.))         # The newer ones handle rotation themselves.
        self.assertTrue(gpu_preview.transition_supported(project, joined))

    def test_muted_or_missing_ends_are_not_claimed(self):
        project, joined = scene(); project.timeline[1].muted = True
        self.assertFalse(gpu_preview.transition_supported(project, joined))
        project, joined = scene(); joined.left_item_id = joined.right_item_id = ''
        self.assertFalse(gpu_preview.transition_supported(project, joined))

    def test_viewer_and_export_take_the_same_values_for_an_original(self):
        """The six map values and the flat colour come from one place for the viewer and for the export."""
        from kinetic_cut.legacy_transition_gpu import descriptor
        project, joined = scene('Blur Dissolve'); joined.properties = dict(blur_radius=60)
        state = gpu_preview.legacy_pair_state(project, joined, 2.); data = descriptor(joined)
        self.assertEqual(list(state['p1'][:3]) + list(state['p2'][:3]), data['params'])
        self.assertAlmostEqual(state['p1'][0], .1, places=6)                     # 60 px of 600 = a tenth of the width
        self.assertAlmostEqual(state['p2'][3], 1920 / 1080, places=6)            # maps work in the clips' own rectangle
        self.assertTrue(data['legacy'])

    def test_a_mirrored_clip_keeps_the_direction_on_screen(self):
        """The export says per frame whether the leading clip is mirrored, so a Wipe Left still travels left."""
        from kinetic_cut.legacy_transition_gpu import configure_layers
        project, joined = scene('Wipe Left', Transform(.3, .7, .4, flip_horizontal=True), Transform(.3, .7, .4))
        layers = [dict(id=i.id, path=project.media_by_id(i.media_id).path, track=i.track, start=i.start, end=i.start + i.duration, in_point=0., speed=1., operations=[], crop=[0, 0, 1, 1]) for i in project.timeline]
        pair = next(layer['pair'] for layer in configure_layers(project, layers, ValueError) if layer.get('pair'))
        self.assertEqual(len(pair['legacy_mirror']), len(pair['legacy_geometry']))
        self.assertEqual(pair['legacy_mirror'][0], [1, 0]); self.assertEqual(pair['legacy_mirror'][-1], [0, 0])
        self.assertEqual(gpu_preview.legacy_pair_state(project, joined, 1.6)['more'][1], 1.)


    def test_the_exporter_accepts_every_transition_mode(self):
        """Regression: modes 50-66 had shader code but were refused, so those 17 transitions left the graphics card at export."""
        from kinetic_cut.animated_transitions import native_names
        source = (ROOT / 'native/gpu_export.cpp').read_text(encoding='utf-8')
        limit = int(re.search(r'if\(mode<1\|\|mode>(\d+)\)throw std::runtime_error\("Unknown paired transition mode"\)', source).group(1))
        highest = max(mode_of(name) for name in ALL_NAMES)
        self.assertGreaterEqual(limit, highest)
        self.assertIn('compile(local?"legacyTransitionPixel":"transitionPixel"', source)
        self.assertEqual(int((ROOT / 'assets/native/gpu_export.modes').read_text().split()[0]), highest)
        self.assertEqual(set(native_names()), set(ALL_NAMES))


if __name__ == '__main__':
    unittest.main()


class EveryTransitionWorksInsideTheClip(unittest.TestCase):
    """Owner report, 20 December 2026: on a webcam layer the spin and zoom transitions turned about the middle of the
    whole frame, so the webcam swung away. All 66 now work inside the two clips' own rectangle."""
    def test_a_small_layer_uses_the_rectangle_version_of_every_transition(self):
        from kinetic_cut.legacy_transition_gpu import box_ok, local
        for name in TRANSITION_NAMES:
            project, joined = scene(name, Transform(.3, .7, .4), Transform(.3, .7, .4))
            self.assertTrue(box_ok(project, joined) and local(project, joined), name)
            state = gpu_preview.legacy_pair_state(project, joined, 2.)
            self.assertAlmostEqual(state['box'][2], .4, places=3, msg=name)        # the webcam's own width, not the frame's
            suffix = '' if name in ORIGINAL else '_box'
            self.assertTrue((ROOT / f'assets/shaders/transition_{state["mode"]}{suffix}.frag.qsb').is_file(), name)

    def test_a_turned_clip_keeps_the_whole_frame_version_of_the_newer_ones(self):
        from kinetic_cut.legacy_transition_gpu import local
        project, joined = scene('Spin Zoom', Transform(.5, .5, 1, rotation=15.))
        self.assertFalse(local(project, joined)); self.assertTrue(gpu_preview.transition_supported(project, joined))

    def test_export_takes_the_same_route_and_falls_back_when_a_clip_is_prepared(self):
        from kinetic_cut.legacy_transition_gpu import local
        project, joined = scene('Spin Zoom', Transform(.3, .7, .4), Transform(.3, .7, .4))
        layers = {i.id: dict(id=i.id, path=project.media_by_id(i.media_id).path) for i in project.timeline}
        self.assertTrue(local(project, joined, layers))
        layers['two']['path'] = 'C:/cache/prepared.mkv'                    # an effect was baked into a temporary file
        self.assertFalse(local(project, joined, layers))
        joined.name = 'Cross Dissolve'; self.assertTrue(local(project, joined, layers))   # the originals have no other version


if __name__ == '__main__':
    unittest.main()
