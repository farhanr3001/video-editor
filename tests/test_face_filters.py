"""Tracked face filters drawn by the graphics card.

Owner request, 20 December 2026: every face filter on the graphics card in the viewer and in the export, no flicker
between a normal clip and a filtered neighbour, tracking inside the cropped picture with an optional face box, and a
Custom Face that is played and scrubbed like any clip. Owner report the same day: a visible tear where the head turned
to profile. These tests hold the arithmetic the shaders share, the tracking record rules and the wiring."""
import copy, json, re, tempfile, unittest
from pathlib import Path
import numpy as np
from PySide6.QtCore import QEvent, QThreadPool
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from kinetic_cut import face_filters as ff, face_runtime
from kinetic_cut.model import Crop, MediaItem, Project, ProjectSettings, TimelineItem, Transform

ROOT = Path(__file__).resolve().parents[1]


def face_points(scale=(.3, .4), offset=(.35, .2), squeeze=None):
    """A flat face: every landmark where a rigid placement of the chart puts it (optionally with one half folded over)."""
    uv = ff.canonical()['uv'].astype(np.float64).copy()
    if squeeze is not None: uv[:, 0] = np.where(uv[:, 0] > .5, .5 - (uv[:, 0] - .5) * squeeze, uv[:, 0])       # the far half doubles back, as in a profile
    points = np.zeros((478, 3), np.float32); points[:468, :2] = uv * scale + offset; points[468:, :2] = points[0, :2]; return points


def areas(table, fit):
    du = table[:-1, 1:] - table[:-1, :-1]; dv = table[1:, :-1] - table[:-1, :-1]
    return (du[..., 0] * dv[..., 1] - du[..., 1] * dv[..., 0]) / ((fit[0, 0] * fit[1, 1] - fit[0, 1] * fit[1, 0]) * ((1 + 2 * ff.MARGIN) / ff.GRID) ** 2)


def picture(width=160, height=120):
    y, x = np.mgrid[:height, :width]; pixels = np.stack([x * 255 // width, y * 255 // height, (x * 7 + y * 13) % 256, np.full_like(x, 255)], -1).astype(np.uint8); return pixels


class FaceMap(unittest.TestCase):
    def test_a_rigid_face_gives_the_rigid_map_and_survives_the_16_bit_packing(self):
        points = face_points(); table, fit = ff.face_map(points)
        np.testing.assert_allclose(fit, [[.3, 0], [0, .4], [.35, .2]], atol=1e-5)
        np.testing.assert_allclose(table, ff.canonical()['cells'].reshape(64, 64, 2) * (.3, .4) + (.35, .2), atol=1e-5)
        raw = np.frombuffer(ff.map_bytes(points), np.uint8).reshape(65, 64, 4).astype(np.float64)
        decoded = np.stack([raw[:64, :, 0] * 256 + raw[:64, :, 1], raw[:64, :, 2] * 256 + raw[:64, :, 3]], -1) / 65535 * 4 - 1.5
        np.testing.assert_allclose(decoded, table, atol=4 / 65535)
        numbers = (raw[64, :3, 0] * 256 + raw[64, :3, 1]) / 65535 * 16 - 8
        np.testing.assert_allclose(numbers, [.3, 0., .35], atol=16 / 65535); self.assertEqual(raw[64, 3, 0], 255)

    def test_no_face_is_flagged_and_changes_nothing(self):
        missing = np.full((478, 3), np.nan, np.float32); self.assertIsNone(ff.face_map(missing)); self.assertEqual(set(ff.map_bytes(missing)), {0})
        pixels = picture(); self.assertIs(ff.reference(pixels, missing, ff.default_effect('Big Eyes')), pixels)

    def test_the_map_never_doubles_back_when_the_head_turns_to_profile(self):
        # The tear the owner saw: the hidden half of the face folded over the visible half.
        for squeeze in (.2, .6, 1.):
            table, fit = ff.face_map(face_points(squeeze=squeeze)); self.assertGreater(float(areas(table, fit).min()), .3, squeeze)
        pixels = picture(); p = np.stack(np.meshgrid((np.arange(160) + .5) / 160, (np.arange(120) + .5) / 120), -1).astype(np.float32)
        table, fit = ff.face_map(face_points(squeeze=.6)); table = table.astype(np.float32); fit = fit.astype(np.float32); q = ff.inverse(p, table, fit)
        self.assertEqual(float(ff.certainty(p, q, table, fit).min()), 1.)                      # every pixel found its place
        self.assertLess(float(np.abs(np.diff(q, axis=1)).max()), .15)                             # and neighbours stay neighbours: a seam jumps by .3 or more

    def test_picture_to_chart_and_back(self):
        points = face_points(); points[:468, 1] += .02 * np.sin(points[:468, 0] * 40)              # a non-rigid face
        table, fit = ff.face_map(points); table = table.astype(np.float32); fit = fit.astype(np.float32)
        q = np.stack(np.meshgrid(np.linspace(.1, .9, 30), np.linspace(.1, .9, 30)), -1).astype(np.float32)
        np.testing.assert_allclose(ff.inverse(ff._forward(q, table, fit)[0], table, fit), q, atol=2e-4)


class Reshape(unittest.TestCase):
    def test_zero_sliders_leave_the_picture_alone_and_presets_move_only_their_feature(self):
        pixels = picture(); points = face_points()
        np.testing.assert_array_equal(ff.reference(pixels, points, ff.default_effect('Custom Face')), pixels)
        changed = np.abs(ff.reference(pixels, points, ff.default_effect('Big Eyes')).astype(int) - pixels).sum(-1) > 6
        ys, xs = np.nonzero(changed); eye_y = (.2 + .378 * .4) * 120; self.assertTrue(len(ys)); self.assertLess(abs(ys.mean() - eye_y), 4); self.assertLess(ys.max() - ys.min(), .4 * 120 * .3)
        off = dict(ff.default_effect('Big Head'), mix=0); np.testing.assert_array_equal(ff.reference(pixels, points, off), pixels)

    def test_presets_sliders_and_old_saved_values(self):
        self.assertEqual(ff.sliders(dict(name='Big Eyes'))[5:7], [.75, .75])                      # an effect saved before the sliders existed
        self.assertEqual(ff.sliders(dict(name='Custom Face', nose_size=140, left_eye=999))[5], 1.4); self.assertEqual(ff.sliders(dict(name='Custom Face', nose_size='x')), [0.] * 12)
        data = ff.descriptor(ff.default_effect('Alien')); self.assertEqual(len(data['f0'] + data['f1'] + data['f2']), 12); self.assertEqual(data['f4'], [1., 0., 1., 0.])


class Artwork(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def test_only_the_three_kept_drawings_exist(self):
        # Owner, 20 December 2026: keep the pixel glasses, blush and lipstick; every other drawing goes.
        self.assertEqual(set(ff.ART), {'Lipstick', 'Blush', 'Pixel Glasses', 'AR Pixel Glasses'}); self.assertEqual(ff.LIBRARY[-5:-2], ('Lipstick', 'Blush', 'Pixel Glasses'))

    def test_artwork_lands_on_its_feature_and_follows_the_colour(self):
        pixels = np.full((120, 160, 4), 200, np.uint8); pixels[..., 3] = 255; points = face_points()
        for name, (u, v) in (('Lipstick', (.5, .665)), ('Blush', (.24, .585)), ('Pixel Glasses', (.5, .32))):
            effect = ff.default_effect(name); out = ff.reference(pixels, points, effect, ff.artwork_pixels(effect)); changed = np.abs(out.astype(int) - pixels).sum(-1) > 20
            x = round((.35 + u * .3) * 160); y = round((.2 + v * .4) * 120); self.assertTrue(changed[y - 1:y + 2, x - 1:x + 2].any(), name); self.assertFalse(changed[:10].any() or changed[-8:].any(), name)
        red = ff.artwork(dict(ff.default_effect('Lipstick'), color='#00ff00'))[0]; self.assertIsNot(red, ff.artwork(ff.default_effect('Lipstick'))[0])
        self.assertIs(ff.artwork(ff.default_effect('Blush'))[0], ff.artwork(ff.default_effect('Blush'))[0])       # one texture per look


class Models(unittest.TestCase):
    """Real 3D models (owner, 20 December 2026: "high quality model type filters which augment literally on his face"):
    rendered from every head angle, picked by the head's yaw and pitch, placed by its position, size and roll."""
    def turned(self, yaw, pitch, roll, scale=9., shift=(210., 150.)):
        cy, sy, cp, sp, cr, sr = np.cos(yaw), np.sin(yaw), np.cos(pitch), np.sin(pitch), np.cos(roll), np.sin(roll)
        turn = np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]]) @ np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]]) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
        head = ff.canonical()['xyz'].astype(np.float64) @ turn.T * scale                       # head axes: x right, y up, z to the camera
        points = np.zeros((478, 3), np.float32); points[:468] = np.stack([(head[:, 0] + shift[0]) / 442, (shift[1] - head[:, 1]) / 342, -head[:, 2] / 442], -1); points[468:] = points[0]; return points

    def test_the_head_pose_is_recovered_from_the_tracked_mesh(self):
        for yaw, pitch, roll in ((0., 0., 0.), (.6, .2, -.15), (-1.1, -.3, .25)):
            matrix, anchor, got_yaw, got_pitch = ff.head_pose(self.turned(yaw, pitch, roll), (442, 342))
            self.assertAlmostEqual(got_yaw, yaw, 4); self.assertAlmostEqual(got_pitch, pitch, 4); np.testing.assert_allclose(anchor, [210 / 442, 150 / 342], atol=1e-5)
            k = 9. * ff.VIEW_UNIT; np.testing.assert_allclose(matrix, [[np.cos(roll) * k / 442, -np.sin(roll) * k / 442], [-np.sin(roll) * k / 342, -np.cos(roll) * k / 342]], atol=1e-5)
        self.assertIsNone(ff.head_pose(np.full((478, 3), np.nan, np.float32), (442, 342)))

    def test_the_pose_rides_in_the_face_map_for_both_shaders(self):
        points = self.turned(.6, .2, -.15); raw = np.frombuffer(ff.map_bytes(points, (442, 342)), np.uint8).reshape(65, 64, 4).astype(np.float64)
        numbers = np.stack([raw[64, 4:8, 0] * 256 + raw[64, 4:8, 1], raw[64, 4:8, 2] * 256 + raw[64, 4:8, 3]], -1) / 65535 * 16 - 8; matrix, anchor, yaw, pitch = ff.head_pose(points, (442, 342))
        np.testing.assert_allclose(numbers, [matrix[0], matrix[1], anchor, [yaw, pitch]], atol=16 / 65535)
        self.assertEqual(set(np.frombuffer(ff.map_bytes(points), np.uint8).reshape(65, 64, 4)[64, 4:8].ravel()), {0})      # no picture size: no pose, models stay hidden
        body = (ROOT / 'assets/shaders/face_body.glsl').read_text(encoding='utf-8'); self.assertIn('#define FACE_VIEW_STEP %.10f' % np.radians(ff.VIEW_STEP), body)

    def test_every_model_ships_its_sheet_of_views(self):
        app = QApplication.instance() or QApplication([])
        for name, (file, columns, rows, half, centre, opacity, text) in ff.MODELS.items():
            effect = ff.default_effect(name); data = ff.descriptor(effect); self.assertEqual(data['f3'], [columns, rows, half / ff.VIEW_UNIT, centre / ff.VIEW_UNIT]); self.assertEqual(data['f4'], [1., 1., 1., 3.])
            sheet, layout = ff.artwork(effect); self.assertEqual(sheet.width() % columns, 0); self.assertEqual(sheet.width() // columns, sheet.height() // rows); self.assertIs(sheet, ff.artwork(effect)[0])
            self.assertEqual(columns, 2 * round(70 / ff.VIEW_STEP) + 1); self.assertTrue(Path(ff.artwork_file(effect, '.')).is_file()); self.assertIn(name, ff.LIBRARY)
            picture = np.full((171, 221, 4), 255, np.uint8); points = self.turned(.5, .1, 0.); shown = ff.reference(picture, points, effect, None, (442, 342))
            self.assertGreater(int((shown[..., :3] < 250).any(-1).sum()), 200, name); np.testing.assert_array_equal(ff.reference(picture, points, effect), picture)      # the stills renderer draws it too
            self.assertGreater(sheet.pixelColor(sheet.width() // 2, sheet.height() // 2 - sheet.height() // rows // 4).alpha() + sheet.pixelColor(sheet.width() // 2 - 20, sheet.height() // 2).alpha(), 0, name)


class Tracking(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name); path = self.root / 'clip.png'; QImage(64, 48, QImage.Format_RGB32).save(str(path))
        self.media = MediaItem('m', str(path), 'video', 'clip', 20., 1920, 1080, 60.)
        self.item = TimelineItem('a', 'm', 'video_2', 3., 4., in_point=5., speed=2., crop=Crop(0., 0., .23, .316), effects=[ff.default_effect('Big Eyes')])

    def tearDown(self): ff._mesh_file.cache_clear(); ff._map_image.cache_clear(); ff._tracked_memo.clear(); self.temp.cleanup()

    def record(self, guide=None):
        details = face_runtime.plan(self.media, self.item, guide); folder = self.root / 'track'; folder.mkdir(exist_ok=True); frames = round((details['source_end'] - details['source_start']) * 60)
        self.assertEqual(face_runtime.record.__code__.co_argcount, 2); mesh = np.repeat(face_points()[None], frames, 0); mesh[:, :, 0] += np.arange(frames)[:, None] * 1e-4; np.save(folder / 'mesh.npy', mesh)
        (folder / 'info.json').write_text(json.dumps(dict(frames=frames, face_frames=frames, decoder='graphics card'))); return face_runtime.record(details, folder)

    def test_the_plan_tracks_the_cropped_picture_with_room_for_small_trims(self):
        details = face_runtime.plan(self.media, self.item)
        self.assertEqual(details['pixels'], [0, 0, 442, 342]); self.assertEqual(details['size'], [442, 342]); self.assertEqual(details['frame'], [1920, 1080])
        self.assertAlmostEqual(details['source_start'], 4.); self.assertAlmostEqual(details['source_end'], 14.); self.assertEqual(details['first'], 240)   # 8 s of source at 2x, a second either side
        boxed = face_runtime.plan(self.media, self.item, [.1, .1, .5, .5]); self.assertNotEqual(face_runtime.cache_folder(details), face_runtime.cache_folder(boxed))
        wide = copy.deepcopy(self.item); wide.crop = Crop(); self.assertEqual(face_runtime.plan(self.media, wide)['size'], [640, 360])

    def test_a_record_is_used_until_the_crop_the_box_or_the_range_stop_matching(self):
        record = self.record(); self.item.effects[0]['analysis'] = record
        self.assertIs(ff.tracked(self.item, self.media), record); self.assertIs(ff.tracked_now(self.item, self.media), record)
        self.item.in_point = 4.5; self.assertTrue(ff.usable(record, self.media, self.item))        # a small trim needs no new tracking
        self.item.in_point = 2.; self.assertFalse(ff.usable(record, self.media, self.item)); self.item.in_point = 5.
        self.item.crop.width = .5; self.assertFalse(ff.usable(record, self.media, self.item)); self.item.crop.width = .23
        self.item.effects[0]['guide'] = [.2, .2, .4, .4]; self.assertFalse(ff.usable(record, self.media, self.item)); self.assertIsNone(ff.tracked(self.item, self.media))
        self.assertFalse(ff.usable(dict(record, version=1), self.media, self.item))

    def test_every_source_frame_has_its_own_map_and_the_viewer_gets_the_same_image_twice(self):
        record = self.record(); self.assertEqual(ff.frame_number(record, 4.), 0); self.assertEqual(ff.frame_number(record, 5.), 60); self.assertEqual(ff.frame_number(record, 5. + .9 / 60), 60)
        self.assertEqual(ff.frame_number(record, 5. + 1 / 60), 61); self.assertEqual(ff.frame_number(record, 99.), record['frames'] - 1)
        first = ff.map_image(record, 5.); self.assertIs(first, ff.map_image(record, 5.004)); self.assertIsNot(first, ff.map_image(record, 5.02)); self.assertEqual((first.width(), first.height()), ff.MAP_SIZE)
        track = ff.write_export_track(record, [5., 5.5, 6.], self.root / 'x.maps'); self.assertEqual(Path(track).stat().st_size, 3 * 64 * 65 * 4)

    def test_the_processor_path_ignores_names_the_graphics_card_took_over(self):
        from kinetic_cut.vision_effects import active
        from kinetic_cut.gpu_preview import shader_supported
        self.item.effects.append(dict(name='Remove Person Background', enabled=True))
        self.assertEqual([e['name'] for e in active(self.item)], ['Remove Person Background']); self.item.effects.pop()
        self.assertTrue(shader_supported(self.item))                                             # same route as an unfiltered clip: nothing to flicker

    def test_the_export_recipe_hands_the_card_one_map_per_output_frame(self):
        from kinetic_cut.gpu_export import recipe, face_pass_available
        from kinetic_cut.exporter import PRESETS
        self.assertTrue(face_pass_available()); self.media.kind = 'image'; self.item.speed = 1.; self.item.effects = [dict(ff.default_effect('Pixel Glasses'), analysis=self.record())]
        self.media.kind = 'video'; self.item.effects[0]['analysis'] = self.record(); self.item.speed = 1.
        project = Project(settings=ProjectSettings(1080, 1920, 60), media=[self.media], timeline=[self.item])
        made = recipe(project, PRESETS['YouTube Shorts · Quality'], str(self.root), False, {}); op = next(o for o in made['layers'][0]['operations'] if o['kind'] == 'face')
        self.assertEqual(Path(op['track']).stat().st_size, 240 * 64 * 65 * 4); self.assertTrue(Path(op['art']).is_file()); self.assertEqual(op['rect'], list(ff.WIDE)); self.assertEqual(op['amount'], 1.)
        with self.assertRaisesRegex(ValueError, 'cannot share a clip'): recipe(project, PRESETS['YouTube Shorts · Quality'], str(self.root), False, {self.item.id: str(self.root / 'prepared.mkv')})     # never dropped silently
        self.item.effects[0].pop('analysis'); made = recipe(project, PRESETS['YouTube Shorts · Quality'], str(self.root), False, {})
        self.assertFalse(any(o['kind'] == 'face' for o in made['layers'][0]['operations']))        # never tracked: unfiltered, exactly like the viewer


class OldProjects(unittest.TestCase):
    def test_the_removed_face_effects_are_dropped_when_a_project_opens(self):
        from kinetic_cut.model import Project, REMOVED_EFFECTS
        old = ('Party Hat', 'Face Mask', 'Puppy Ears & Nose', 'Cat Ears & Whiskers', 'AR Plague Mask')
        self.assertTrue(set(old) <= set(REMOVED_EFFECTS))
        raw = dict(timeline=[dict(id='a', media_id='m', track='video_1', start=0, duration=1,
                                  effects=[dict(name=n) for n in old + ('Big Eyes', 'AR Pixel Glasses')])])
        self.assertEqual([e['name'] for e in Project.from_dict(raw).timeline[0].effects], ['Big Eyes', 'AR Pixel Glasses'])
        from kinetic_cut.effects import EFFECT_ICONS, DESCRIPTIONS
        self.assertFalse(set(old) & (set(EFFECT_ICONS) | set(DESCRIPTIONS)))


class Shaders(unittest.TestCase):
    def test_viewer_and_exporter_are_generated_from_the_one_shared_source(self):
        body = (ROOT / 'assets/shaders/face_body.glsl').read_text(encoding='utf-8'); self.assertIn(body, (ROOT / 'assets/shaders/face.frag').read_text(encoding='utf-8'))
        self.assertTrue((ROOT / 'assets/shaders/face.frag.qsb').stat().st_size > 2000)
        native = (ROOT / 'native/gpu_export.cpp').read_text(encoding='utf-8'); block = native[native.index('// BEGIN GENERATED FACE FILTER'):native.index('// END GENERATED FACE FILTER')]
        converted = body
        for old, new in (('vec2', 'float2'), ('vec3', 'float3'), ('vec4', 'float4'), ('mix', 'lerp'), ('fract', 'frac')): converted = re.sub(r'\b%s\b' % old, new, converted)
        self.assertIn(converted, block); self.assertIn('face1', (ROOT / 'assets/native/gpu_export.modes').read_text().split())
        self.assertIn('#define FACE_GRID %.1f' % ff.GRID, body); self.assertIn('#define FACE_MARGIN %.2f' % ff.MARGIN, body)

    def test_the_tracker_refuses_the_processor_and_ships_with_its_model(self):
        worker = (ROOT / 'assets/face_tracker_worker.py').read_text(encoding='utf-8')
        self.assertIn("'session.disable_cpu_ep_fallback', '1'", worker); self.assertIn("providers=['DmlExecutionProvider']", worker); self.assertNotIn('CPUExecutionProvider', worker)
        self.assertGreater((ROOT / 'assets/face_filters/face_tracker.onnx').stat().st_size, 4_000_000); self.assertTrue((ROOT / 'assets/face_filters/canonical.npz').is_file())


class Inspector(unittest.TestCase):
    def setUp(self):
        from kinetic_cut.ui import MainWindow
        self.app = QApplication.instance() or QApplication([]); self.temp = tempfile.TemporaryDirectory(); path = Path(self.temp.name) / 'clip.png'; QImage(64, 48, QImage.Format_RGB32).save(str(path))
        self.w = MainWindow(); self.w.show(); self.w.autosave_timer.stop(); self.w._face_declined = True          # no download question in tests
        self.w.project.media.append(MediaItem('m', str(path), 'image', 'clip', 5., 64, 48)); self.item = TimelineItem('a', 'm', 'video_2', 0., 4.); self.w.project.timeline.append(self.item)
        self.w.model_changed(); self.w.select_item('a'); self.app.processEvents()

    def tearDown(self):
        ff.tracking_request = None; self.w.close(); QThreadPool.globalInstance().waitForDone(10000); self.w.deleteLater()
        self.app.sendPostedEvents(None, QEvent.DeferredDelete); self.app.processEvents(); self.temp.cleanup()

    def test_a_filter_is_added_like_any_effect_and_edited_with_sliders_in_the_inspector(self):
        from kinetic_cut.effects import CATALOG, FACE_FILTER_SUBSECTIONS
        self.assertEqual(tuple(CATALOG['Face Filters']), ff.LIBRARY); self.assertEqual({n for names in FACE_FILTER_SUBSECTIONS.values() for n in names}, set(ff.LIBRARY))
        self.w.apply_effect('Custom Face') if hasattr(self.w, 'apply_effect') else __import__('kinetic_cut.face_ui', fromlist=['add']).add(self.w, 'Custom Face'); self.app.processEvents()
        self.assertEqual([e['name'] for e in self.item.effects], ['Custom Face']); panel = self.w.inspector.face_panel
        self.assertFalse(panel.isHidden()); self.assertFalse(hasattr(self.item.effects[0], 'analysis')); self.assertEqual(set(ff.SLIDER_KEYS) | {'mix'}, {k for k in panel.rows if not k.startswith('head:')})
        self.assertEqual([k for k in panel.rows if k.startswith('head:')], ['head:' + s for s in ff.SECTIONS])
        panel.rows['nose_size'].change(80.); self.assertEqual(self.item.effects[0]['nose_size'], 80.); self.assertIn('Not tracked yet', panel.status.text())
        panel.set_box([.2, .1, .5, .6]); self.assertEqual(ff.guide_of(self.item), [.2, .1, .5, .6]); self.assertTrue(panel.clear.isEnabled()); panel.set_box(None); self.assertIsNone(ff.guide_of(self.item))
        __import__('kinetic_cut.face_ui', fromlist=['add']).add(self.w, 'Lipstick'); self.app.processEvents()
        self.assertEqual(set(panel.rows), {'opacity', 'color'}); panel.reset_effect(); self.assertEqual(self.item.effects[1]['color'], '#c2184a')

    def test_every_filter_shows_only_its_own_controls_and_switching_leaves_nothing_behind(self):
        from kinetic_cut.face_ui import add
        from PySide6.QtWidgets import QLabel
        panel = self.w.inspector.face_panel; fixed = None
        for name in ff.LIBRARY[1:] * 2:                      # twice round: every switch, in both directions
            self.item.effects.clear(); add(self.w, name); self.app.processEvents(); keys = {k for k in panel.rows if not k.startswith('head:')}
            if name == 'Custom Face': wanted = set(ff.SLIDER_KEYS) | {'mix'}
            elif name in ff.RESHAPE_PRESETS: wanted = set(ff.RESHAPE_PRESETS[name]) | {'mix'}
            else: wanted = {'opacity'} | {key for key, _, _ in (ff.ART[name][3] if name in ff.ART else ())}
            self.assertEqual(keys, wanted, name); self.assertEqual(len(panel.built), len(panel.rows), name)
            fixed = panel.form.rowCount() - len(panel.built) if fixed is None else fixed
            self.assertEqual(panel.form.rowCount(), fixed + len(panel.built), name)          # no stray rows from the filter before
            headers = [w.text() for w in panel.findChildren(QLabel) if w.property('formGroup') and not w.isHidden()]
            self.assertEqual(len(headers), len(set(headers)), name)
            sections = {s for k, _, s, _, _ in ff.SLIDERS if k in wanted}
            self.assertEqual(set(headers), sections if len(sections) > 1 else set(), name)
        self.item.effects.clear(); add(self.w, 'Big Nose'); self.item.effects[0]['chin'] = 30.; self.w.inspector.refresh_effect()
        self.assertEqual({k for k in panel.rows if not k.startswith('head:')}, {'nose_size', 'chin', 'mix'})          # a slider moved earlier is never hidden

    def test_download_and_tracking_show_a_bar_and_say_when_they_are_done(self):
        from kinetic_cut.face_ui import add, FaceSetupDialog
        add(self.w, 'Big Eyes'); self.app.processEvents(); panel = self.w.inspector.face_panel; self.assertTrue(panel.bar.isHidden())
        self.w._face_progress = ('a', 42., 'Tracking face · frame 10 / 24\nextra'); panel.show_progress()
        self.assertFalse(panel.bar.isHidden()); self.assertEqual(panel.bar.value(), 42); self.assertEqual(panel.status.text(), 'Tracking face · frame 10 / 24…')
        self.w._face_progress = ('other', 5., 'x'); panel.show_progress(); self.assertIn('next', panel.status.text())
        self.w._face_progress = None; self.w.inspector.refresh_effect(); self.assertTrue(panel.bar.isHidden()); self.assertIn('Not tracked yet', panel.status.text())
        self.w._face_notes = {'a': 'Face tracking did not finish (x). Press Track again to retry.'}; self.w.inspector.refresh_effect(); self.assertIn('did not finish', panel.status.text())
        from kinetic_cut.theme_widgets import apply_application_theme
        for theme in ('ableton_gray', 'final_cut_obsidian', 'default'):
            apply_application_theme(theme); self.app.processEvents()
            dialog = FaceSetupDialog(self.w); dialog.show(); dialog.report((37.4, 'Downloading the face tracking runtime')); self.app.processEvents()
            self.assertEqual(dialog.bar.value(), 37); self.assertIn('Downloading', dialog.status.text()); self.assertFalse(dialog.cancel_button.isHidden()); self.assertFalse(dialog.isModal())
            dialog.finish('Face filters are ready. The face was tracked in 24 of 24 frames, so the filter is now showing in the viewer.'); dialog.report((5, 'late'))
            self.assertEqual(dialog.bar.value(), 100); self.assertEqual(dialog.windowTitle(), 'Face filters are ready'); self.assertTrue(dialog.cancel_button.isHidden()); self.assertEqual(dialog.close_button.text(), 'Close')
            self.assertIn('ready', dialog.status.text()); dialog.close(); dialog.deleteLater()


if __name__ == '__main__':
    unittest.main()
