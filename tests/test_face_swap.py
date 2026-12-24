"""Face Swap (owner, 22 December 2026): the face in a clip becomes the face of a photo the user picks.

Prepared once per clip on the graphics card, then drawn over the untouched video by the viewer and the exporter. These
tests hold the placement arithmetic, the rules for when a prepared swap may be used, the export wiring and the controls.
The models themselves are not run here."""
import copy, hashlib, importlib.util, json, tempfile, threading, unittest
from pathlib import Path
from unittest import mock
import numpy as np
from PySide6.QtCore import QBuffer, QEvent, QIODevice, QThreadPool
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from kinetic_cut import face_filters as ff, face_runtime, face_swap as fs
from kinetic_cut.model import Crop, MediaItem, Project, ProjectSettings, TimelineItem

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('face_swap_models', ROOT / 'assets/face_swap_models.py'); models = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(models)
_spec = importlib.util.spec_from_file_location('face_swap_worker', ROOT / 'assets/face_swap_worker.py'); worker = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(worker)


def png(colour, size=256):
    image = QImage(size, size, QImage.Format_RGBA8888); image.fill(QColor(colour)); buffer = QBuffer(); buffer.open(QIODevice.WriteOnly); image.save(buffer, 'PNG'); return bytes(buffer.data())


class Clip(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([]); self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        clip = self.root / 'clip.png'; QImage(64, 48, QImage.Format_RGB32).save(str(clip)); self.photo = self.root / 'face.png'; self.photo.write_bytes(png('#cc8855', 96))
        self.media = MediaItem('m', str(clip), 'video', 'clip', 20., 1920, 1080, 60.); self.effect = fs.default_effect(str(self.photo))
        self.item = TimelineItem('a', 'm', 'video_1', 3., 4., in_point=5., speed=1., crop=Crop(0., 0., .5, .5), effects=[self.effect])

    def tearDown(self): fs._memo.clear(); fs._places.cache_clear(); fs._images.cache_clear(); self.temp.cleanup()

    def record(self, affine=((.5, 0., 300.), (0., .5, 100.))):
        """A prepared clip: a red face for the first 90 frames, none for ten, a green one after that."""
        details = fs.plan(self.media, self.item, self.effect); folder = self.root / 'swap'; folder.mkdir(exist_ok=True); w, h = details['pixels'][2:]
        self.words, _ = worker.place(affine, 256, (w, h), np); red, green = png('#ff0000'), png('#00ff00'); (folder / 'patches.bin').write_bytes(red + green); count = round((details['source_end'] - details['source_start']) * 60)
        rows = [[0, len(red), *self.words] if n < 90 else [-1, 0] + [0] * 6 if n < 100 else [len(red), len(green), *self.words] for n in range(count)]; np.save(folder / 'places.npy', np.array(rows, np.int64))
        (folder / 'info.json').write_text(json.dumps(dict(frames=count, face_frames=count - 10))); return fs.record(details, folder)


class Placement(Clip):
    def test_the_face_is_cut_out_and_drawn_back_with_the_same_rounded_numbers(self):
        turned = np.array([[.41, -.12, 233.37], [.12, .41, 88.81]]); words, exact = worker.place(turned, 256, (1920, 1080), np)
        self.assertTrue(((words >= 0) & (words <= 65535)).all()); np.testing.assert_allclose(worker.placed(words, 256, (1920, 1080), np), exact)
        corners = np.array([[0, 0, 1], [255, 0, 1], [0, 255, 1], [255, 255, 1]]); self.assertLess(np.abs(corners @ turned.T - corners @ exact.T).max(), .8)          # rounding is under a pixel
        self.assertEqual((worker.FIT_LOW, worker.FIT_SPAN), ff.FIT_RANGE)

    def test_the_shader_numbers_put_the_picture_where_the_worker_cut_it(self):
        affine = np.array([[.5, 0., 300.], [0., .5, 100.]]); words, exact = worker.place(affine, 256, (960, 540), np); raw = np.frombuffer(fs.map_bytes([0, 1, *words]), np.uint8).reshape(65, 64, 4).astype(np.float64)
        value = lambda x: np.array([raw[64, x, 0] * 256 + raw[64, x, 1], raw[64, x, 2] * 256 + raw[64, x, 3]]) / 65535 * 16 - 8
        m0, m1, anchor = value(4), value(5), value(6); self.assertEqual(raw[64, 3, 0], 255)
        for px in ((0., 0.), (255., 0.), (40., 200.)):                      # the shader's faceView, run backwards from the patch pixel's picture position
            p = (exact @ np.array([*px, 1.]) + .5) / (960, 540); d = p - anchor; det = m0[0] * m1[1] - m0[1] * m1[0]; v = np.array([m1[1] * d[0] - m0[1] * d[1], m0[0] * d[1] - m1[0] * d[0]]) / det
            np.testing.assert_allclose(np.array([v[0] + .5, .5 - v[1]]) * 256 - .5, px, atol=.01)
        self.assertEqual(fs.descriptor(self.effect)['f3'], [1., 1., .5, 0.]); self.assertEqual(fs.descriptor(self.effect)['f4'], [0., 1., 1., 3.])
        self.assertEqual(set(fs.map_bytes(None)), {0})                       # no face in this frame: nothing is drawn

    def test_the_stills_renderer_draws_it_in_the_same_place(self):
        self.effect['analysis'] = self.record(); base = QImage(960, 540, QImage.Format_RGB32); base.fill(QColor('#0000ff')); shown = fs.apply_reference(base, self.item, self.media, 5.)
        self.assertEqual(shown.pixelColor(364, 164).name(), '#ff0000'); self.assertEqual(shown.pixelColor(296, 164).name(), '#0000ff'); self.assertEqual(shown.pixelColor(432, 232).name(), '#0000ff')
        self.assertEqual(fs.apply_reference(base, self.item, self.media, 5.55).pixelColor(364, 164).name(), '#0000ff')          # the frames without a face
        self.assertEqual(fs.apply_reference(base, self.item, self.media, 6.).pixelColor(364, 164).name(), '#00ff00'); self.effect['opacity'] = 0
        self.assertEqual(fs.apply_reference(base, self.item, self.media, 6.).pixelColor(364, 164).name(), '#0000ff')


class FollowingTheFace(unittest.TestCase):
    def face(self, x, y, size, score=.9): return dict(box=np.array([x, y, x + size, y + size], float), score=score, marks=np.full((5, 2), x, np.float32))

    def test_it_stays_on_the_same_person_and_ignores_chat_emotes(self):
        # Prototype fault: a chat emote left of the streamer was picked and the new face slid over the cheek.
        emote, streamer, friend = self.face(10, 10, 18), self.face(600, 300, 190), self.face(1000, 300, 240)
        self.assertIsNone(worker.choose([emote], None, None)); self.assertIs(worker.choose([emote, streamer], None, None), streamer)
        moved = self.face(604, 298, 190); self.assertIs(worker.choose([emote, moved, friend], streamer, None), moved)
        self.assertIs(worker.choose([streamer, friend], None, [500, 200, 900, 600]), streamer)                 # only inside the drawn box
        self.assertIsNone(worker.choose([self.face(50, 50, 100, .3)], None, None))                              # an unsure face never starts a swap

    def test_jitter_is_steadied_but_movement_is_not_delayed(self):
        previous = self.face(100, 100, 100); near = self.face(102, 100, 100); far = self.face(130, 100, 100)
        np.testing.assert_allclose(worker.follow(near, previous, np), 101); np.testing.assert_allclose(worker.follow(far, previous, np), 130); self.assertIs(worker.follow(near, None, np), near['marks'])


class Rules(Clip):
    def test_a_prepared_swap_is_used_until_photo_crop_box_or_range_change(self):
        record = self.record(); self.effect['analysis'] = record; self.assertIs(fs.prepared(self.effect, self.item, self.media), record); self.assertIs(fs.prepared_now(self.effect, self.item, self.media), record)
        self.item.in_point = 4.5; self.assertTrue(fs.usable(record, self.media, self.item, self.effect)); self.item.in_point = 2.; self.assertFalse(fs.usable(record, self.media, self.item, self.effect)); self.item.in_point = 5.
        for change in (lambda: self.item.crop.__setattr__('width', .4), lambda: self.effect.__setitem__('guide', [.1, .1, .5, .5]), lambda: self.effect.__setitem__('photo_id', 'other')):
            saved = copy.deepcopy((self.item.crop.width, self.effect)); change(); self.assertIsNone(fs.prepared(self.effect, self.item, self.media)); self.item.crop.width = saved[0]; self.effect.clear(); self.effect.update(saved[1])
        self.assertIsNotNone(fs.prepared(self.effect, self.item, self.media)); self.photo.unlink(); self.assertIsNotNone(fs.prepared(self.effect, self.item, self.media))          # the finished swap no longer needs the photo

    def test_what_still_has_to_be_prepared(self):
        project = Project(media=[self.media], timeline=[self.item]); self.assertEqual([e is self.effect for _, _, e in fs.waiting(project)], [True])
        self.effect['analysis'] = self.record(); self.assertEqual(fs.waiting(project), []); self.effect.pop('analysis'); self.effect.pop('photo_id'); self.assertEqual(fs.waiting(project), [])

    def test_every_other_photo_box_and_range_has_its_own_cache(self):
        first = fs.cache_folder(fs.plan(self.media, self.item, self.effect)); other = self.root / 'other.png'; other.write_bytes(png('#112233', 96)); effect = fs.default_effect(str(other)); self.assertNotEqual(first, fs.cache_folder(fs.plan(self.media, self.item, effect)))
        self.assertNotEqual(first, fs.cache_folder(fs.plan(self.media, self.item, dict(self.effect, guide=[.1, .1, .5, .5])))); self.assertEqual(first.parent.name, 'face-swap')
        from kinetic_cut.cache_manager import CATEGORIES
        self.assertIn('face-swap', [row[0] for row in CATEGORIES])

    def test_the_viewer_gets_one_picture_per_change_and_filters_ignore_it(self):
        record = self.record(); self.assertIs(fs.images_at(record, 5.), fs.images_at(record, 5.2)); self.assertIsNone(fs.images_at(record, 5.55)); self.assertIsNot(fs.images_at(record, 5.), fs.images_at(record, 6.))
        from kinetic_cut.gpu_preview import shader_supported
        self.assertTrue(shader_supported(self.item)); self.assertEqual(ff.active(self.item), []); self.assertEqual(ff.on_card(self.item), [self.effect])          # never sent to the face tracker

    def test_a_missing_or_replaced_photo_is_said_plainly(self):
        with mock.patch.object(face_runtime, 'interpreter', return_value=(Path('none'), [])), mock.patch.object(fs, 'cache_folder', return_value=self.root / 'cache' / 'x'):
            self.photo.write_bytes(png('#000000', 96))
            with self.assertRaisesRegex(RuntimeError, 'photo has changed'): fs.prepare(self.media, self.item, self.effect, 'ffmpeg', lambda v: None, threading.Event())
            self.photo.unlink()
            with self.assertRaisesRegex(RuntimeError, 'photo is missing'): fs.prepare(self.media, self.item, self.effect, 'ffmpeg', lambda v: None, threading.Event())


class Export(Clip):
    def make(self, prepared=None):
        from kinetic_cut.gpu_export import recipe
        from kinetic_cut.exporter import PRESETS
        return recipe(Project(settings=ProjectSettings(1080, 1920, 60), media=[self.media], timeline=[self.item]), PRESETS['YouTube Shorts · Quality'], str(self.root), False, prepared or {})

    def test_the_exporter_gets_a_map_and_a_picture_for_every_output_frame(self):
        self.effect['analysis'] = record = self.record(); op = next(o for o in self.make()['layers'][0]['operations'] if o['kind'] == 'face'); index = np.fromfile(op['patch_index'], '<i8').reshape(-1, 2)
        self.assertEqual(len(index), 240); self.assertEqual(Path(op['track']).stat().st_size, 240 * 64 * 65 * 4); self.assertEqual(op['patches'], str(Path(record['root']) / 'patches.bin'))
        self.assertEqual(index[0].tolist(), [0, len(png('#ff0000'))]); self.assertEqual(index[35].tolist(), [-1, 0]); self.assertEqual(index[-1][0], len(png('#ff0000')))          # clip starts 60 frames into the prepared range
        self.assertEqual((op['blend'], op['rect'], op['amount']), (3., [1., 1., .5, 0.], 0.))

    def test_it_is_never_dropped_silently(self):
        self.effect['analysis'] = self.record()
        with self.assertRaisesRegex(ValueError, 'Face Swap cannot share a clip'): self.make({self.item.id: str(self.root / 'x.mkv')})
        with mock.patch('kinetic_cut.gpu_export.swap_pass_available', return_value=False), self.assertRaisesRegex(ValueError, 'missing from this installation'): self.make()
        self.effect.pop('analysis'); project = Project(media=[self.media], timeline=[self.item])
        with mock.patch.object(fs, 'ready', return_value=False), self.assertRaisesRegex(ValueError, 'not set up'): fs.prepare_export(project, 'ffmpeg', None, None)
        with mock.patch.object(fs, 'ready', return_value=True), mock.patch.object(fs, 'prepare', return_value=dict(done=1)): fs.prepare_export(project, 'ffmpeg', None, None); self.assertEqual(self.effect['analysis'], dict(done=1))
        self.assertIn('patch1', (ROOT / 'assets/native/gpu_export.modes').read_text().split()); self.assertIn('patch_index', (ROOT / 'native/gpu_export.cpp').read_text(encoding='utf-8'))


class Setup(unittest.TestCase):
    def test_the_worker_refuses_the_processor_and_keeps_the_driver_shortcut_off(self):
        # With driver metacommands on, the models drew a pale stripe over the eyes and a smeared mouth (22 December 2026).
        text = (ROOT / 'assets/face_swap_worker.py').read_text(encoding='utf-8'); self.assertIn("'session.disable_cpu_ep_fallback', '1'", text); self.assertIn("'disable_metacommands': 'true'", text); self.assertNotIn('CPUExecutionProvider', text)
        self.assertIn('trust_shortcuts({SWAPPER', text); self.assertIn('with card: return self.session.run', text)          # tested on this card first; two models at once crash DirectML

    def test_every_downloaded_file_is_checked_and_local_copies_are_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / 'have'; source.mkdir(); (source / 'a.onnx').write_bytes(b'model a'); (source / 'b.onnx').write_bytes(b'damaged'); sha = lambda b: hashlib.sha256(b).hexdigest(); fetched = []
            import zipfile
            with zipfile.ZipFile(root / 'cv.whl', 'w') as wheel: wheel.writestr('cv2/__init__.py', '')
            wheel = (root / 'cv.whl').read_bytes(); files = (('a.onnx', 'r1', 7, sha(b'model a')), ('b.onnx', 'r1', 7, sha(b'model b')))
            def download(url, target, digest, *_): fetched.append(url); data = wheel if url.endswith('.whl') else b'model b'; self.assertEqual(sha(data), digest); Path(target).write_bytes(data)
            with mock.patch.object(fs, 'MODELS', files), mock.patch.object(fs, 'FAST', (('b.onnx', 'gfpgan', 'b_fast.onnx', 4),)), mock.patch.object(face_runtime, 'interpreter', return_value=('python', [])), mock.patch('kinetic_cut.vocal_component.monitored', side_effect=lambda args, *_, **k: Path(args[-1]).write_bytes(b'fast')), mock.patch.object(fs, 'OPENCV', ('https://x/cv.whl', len(wheel), sha(wheel))), mock.patch.object(face_runtime, 'install'), mock.patch.object(face_runtime, 'ready', return_value=True), mock.patch('kinetic_cut.vocal_component.download', download):
                self.assertFalse(fs.ready(root / 'c')); seen = []; fs.install(seen.append, threading.Event(), root / 'c', source); self.assertTrue(fs.ready(root / 'c')); self.assertEqual(fetched, [fs.RELEASES + 'r1/b.onnx', 'https://x/cv.whl'])
                self.assertEqual([v[0] for v in seen], sorted(v[0] for v in seen)); self.assertEqual(sorted(p.name for p in (root / 'c/models').iterdir()), ['a.onnx', 'b_fast.onnx'])          # the slow original is not kept
                (root / 'c/ready.json').write_text('{"version": 1}'); self.assertFalse(fs.ready(root / 'c')); fetched.clear(); fs.install(seen.append, threading.Event(), root / 'c'); self.assertTrue(fs.ready(root / 'c')); self.assertNotIn(fs.RELEASES + 'r1/a.onnx', fetched)          # an older set-up is reused
                self.assertEqual([p.name for p in root.iterdir() if p.name.startswith('c-old')], []); (root / 'c/models/a.onnx').write_bytes(b'x'); self.assertFalse(fs.ready(root / 'c'))
        self.assertTrue(all(len(digest) == 64 for _, _, _, digest in fs.MODELS))


class FastModels(unittest.TestCase):
    def model(self, nodes, tensors, end):
        value = lambda name: models.build([[1, 2, name.encode()], [2, 2, models.build([[1, 2, models.build([[1, 0, 1]])]])]])
        graph = [[1, 2, n.data()] for n in nodes] + [[5, 2, models.build(t)] for t in tensors] + [[11, 2, value('x')], [12, 2, value(end)], [13, 2, value('old')]]; path = Path(self.temp.name) / 'm.onnx'; path.write_bytes(models.build([[1, 0, 8], [7, 2, models.build(graph)]])); return models.Model(path)

    def setUp(self): self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)

    def test_the_faulty_normalisation_is_written_out_and_the_file_survives_saving(self):
        ones = np.ones(4, np.float16); nodes = [models.node('InstanceNormalization', [f'v{i}' if i else 'x', 's', 'b'], [f'v{i + 1}']) for i in range(16)]; model = self.model(nodes, [models.tensor('s', ones), models.tensor('b', ones)], 'v16')
        models.hyperswap(model); path = Path(self.temp.name) / 'out.onnx'; model.save(path); again = models.Model(path); self.assertNotIn('InstanceNormalization', [n.op for n in again.nodes]); self.assertEqual(again.nodes[-1].outputs, ['v16']); self.assertEqual((again.nodes[-1].op, again.nodes[-1].value('to', 3)), ('Cast', models.HALF))
        self.assertEqual([n.op for n in again.nodes[:14]].count('ReduceMean'), 2); self.assertEqual(again.ends, ['v16'])
        with self.assertRaisesRegex(ValueError, 'Unexpected'): models.hyperswap(again)

    def test_the_weight_scaling_stays_in_full_precision_without_round_trips(self):
        # Sums there reach 77,000; half precision ends at 65,504 (a ruined face, 22 December 2026).
        nodes = [models.node('LeakyRelu', ['x'], ['h'])]; tensors = [models.tensor('w', np.ones((2, 2, 1, 1), np.float32)), models.tensor('two', np.array(2, np.float32)), models.tensor('axes', np.array([1], np.int64))]; last = 'h'
        for i in range(25): nodes += [models.node('Mul', ['w', 'two'], [f'm{i}']), models.node('Pow', [f'm{i}', 'two'], [f'p{i}']), models.node('ReduceSum', [f'p{i}', 'axes'], [f'r{i}']), models.node('Div', [f'm{i}', f'r{i}'], [f'd{i}']), models.node('Conv', [last, f'd{i}'], [f'c{i}'])]; last = f'c{i}'
        model = self.model(nodes, tensors, last); models.gfpgan(model); made = {o: n for n in model.nodes for o in n.outputs}
        self.assertEqual(made['r3'].inputs, ['p3', 'axes']); self.assertEqual(made['p3'].inputs[0], 'm3'); weight = made[made['c3'].inputs[1]]; self.assertEqual((weight.op, weight.inputs, weight.value('to', 3)), ('Cast', ['d3'], models.HALF)); self.assertEqual(made[last].op, 'Cast'); self.assertEqual(made[last].value('to', 3), models.FLOAT)
        self.assertEqual({models.tensor_name(t): models.tensor_kind(t) for t in model.tensors}, {'w': models.FLOAT, 'two': models.FLOAT, 'axes': models.INT64})

    def test_tensors_become_half_precision_whichever_way_they_are_stored(self):
        values = np.array([[1.5, -2.], [3.25, 0.]], np.float32); packed = [[1, 2, models.number(2) + models.number(2)], [2, 0, 1], [4, 2, values.tobytes()], [8, 2, b'a']]
        for stored in (packed, models.tensor('a', values)): out = models.halved(stored, 'b'); self.assertEqual(models.dimensions(out), [2, 2]); np.testing.assert_array_equal(np.frombuffer(next(f[2] for f in out if f[0] == 9), np.float16).reshape(2, 2), values)


class Controls(unittest.TestCase):
    def setUp(self):
        from kinetic_cut.ui import MainWindow
        self.app = QApplication.instance() or QApplication([]); self.temp = tempfile.TemporaryDirectory(); root = Path(self.temp.name); path = root / 'clip.png'; QImage(64, 48, QImage.Format_RGB32).save(str(path)); self.photo = root / 'a face with a long file name for the button.png'; self.photo.write_bytes(png('#cc8855', 96))
        self.w = MainWindow(); self.w.show(); self.w.autosave_timer.stop(); self.w._face_declined = True; patch = mock.patch.object(fs, 'ready', return_value=False); patch.start(); self.addCleanup(patch.stop)
        ask = mock.patch('kinetic_cut.face_swap_ui.QMessageBox.question'); self.ask = ask.start(); self.addCleanup(ask.stop)          # answers anything but Yes: no download in tests
        self.w.project.media.append(MediaItem('m', str(path), 'image', 'clip', 5., 64, 48)); self.item = TimelineItem('a', 'm', 'video_2', 0., 4.); self.w.project.timeline.append(self.item); self.w.model_changed(); self.w.select_item('a'); self.app.processEvents()

    def tearDown(self):
        ff.tracking_request = None; self.w.close(); QThreadPool.globalInstance().waitForDone(10000); self.w.deleteLater(); self.app.sendPostedEvents(None, QEvent.DeferredDelete); self.app.processEvents(); self.temp.cleanup()

    def workers(self, started):
        """Collect the swap jobs instead of running them; every other background job runs as usual."""
        real = self.w.start_worker
        return mock.patch.object(self.w, 'start_worker', side_effect=lambda job, *a, **k: started.append(job) if 'face_swap_ui' in getattr(getattr(job, 'fn', None) or getattr(job, 'function', None), '__module__', '') else real(job, *a, **k))

    def add(self):
        from kinetic_cut import face_swap_ui
        with mock.patch.object(face_swap_ui, 'choose_photo', return_value=str(self.photo)): self.w.apply_effect(fs.NAME) if hasattr(self.w, 'apply_effect') else face_swap_ui.add(self.w)
        self.app.processEvents(); return self.w.inspector.swap_panel

    def test_the_photo_is_picked_first_and_cancelling_adds_nothing(self):
        from kinetic_cut import face_swap_ui
        with mock.patch.object(face_swap_ui, 'choose_photo', return_value=''): face_swap_ui.add(self.w)
        self.assertEqual(self.item.effects, []); panel = self.add(); self.assertEqual([e['name'] for e in self.item.effects], ['Face Swap']); self.assertEqual(self.item.effects[0]['photo_id'], fs.photo_id(self.photo))
        self.assertFalse(panel.isHidden()); self.assertTrue(self.w.inspector.face_panel.isHidden()); self.assertFalse(panel.photo.pixmap().isNull()); self.assertEqual(panel.pick.toolTip().splitlines()[0], str(self.photo)); self.assertIn('Not prepared yet', panel.status.text())
        self.assertEqual(self.ask.call_count, 1); self.assertIn('1 GB', self.ask.call_args[0][2]); self.w.inspector.refresh_effect(); self.assertEqual(self.ask.call_count, 1)          # declined: not asked again until Prepare is pressed
        panel.go.click(); self.assertEqual(self.ask.call_count, 2)

    def test_opacity_box_progress_and_cancel(self):
        panel = self.add(); effect = self.item.effects[0]; panel.opacity.change(60.); self.assertEqual(effect['opacity'], 60.); panel.set_box([.2, .1, .5, .6]); self.assertEqual(fs.guide_of(effect), [.2, .1, .5, .6]); self.assertIn('Face box set', panel.status.text()); panel.set_box(None); self.assertIsNone(fs.guide_of(effect))
        self.w._face_busy = True; self.w._face_cancel = cancel = threading.Event(); self.w._swap_progress = ('a', 42., 'Swapping the face · about 20 s left'); panel.show_progress()
        self.assertFalse(panel.bar.isHidden()); self.assertEqual(panel.bar.value(), 42); self.assertIn('20 s left', panel.status.text()); self.assertEqual(panel.go.text(), 'Cancel'); panel.go.click(); self.assertTrue(cancel.is_set())
        self.w._swap_progress = ('b', 5., 'x'); panel.show_progress(); self.assertTrue(panel.bar.isHidden()); self.assertIn('next', panel.status.text()); self.w._face_busy = False; self.w._swap_progress = None; self.w.inspector.refresh_effect(); self.assertEqual(panel.go.text(), 'Prepare')

    def test_the_finished_swap_lands_on_both_halves_of_a_split_clip(self):
        from kinetic_cut import face_swap_ui
        record = dict(version=fs.VERSION, frames=10, face_frames=10); started = []
        with mock.patch.object(fs, 'ready', return_value=True), mock.patch.object(fs, 'prepare', side_effect=lambda *a: record), mock.patch.object(fs, 'usable', side_effect=lambda r, m, i, e: bool(r.get('frames'))), mock.patch.object(fs, 'prepared', side_effect=lambda e, i, m: e.get('analysis')), self.workers(started):
            self.add(); self.assertEqual(len(started), 1); twin = copy.deepcopy(self.item); twin.id = 'b'; twin.start = 4.; self.w.project.timeline.append(twin); started[0].signals.result.emit(record); self.app.processEvents()
            self.assertEqual([i.effects[0].get('analysis') for i in self.w.project.timeline], [record, record]); self.assertFalse(self.w._face_busy); self.assertIn('every frame', self.w.inspector.swap_panel.status.text()); self.assertTrue(self.w.inspector.swap_panel.go.isHidden())

    def test_changing_the_clip_meanwhile_stops_the_useless_work_without_an_error(self):
        started = []
        with mock.patch.object(fs, 'ready', return_value=True), self.workers(started):
            self.add(); cancel = self.w._face_cancel; started[0].signals.progress.emit((5., 'x')); self.app.processEvents(); self.assertFalse(cancel.is_set()); self.item.crop = Crop(0, 0, .5, .5)
            started[0].signals.progress.emit((6., 'x')); self.app.processEvents(); self.assertTrue(cancel.is_set()); started[0].signals.error.emit('Cancelled'); self.app.processEvents(); self.assertEqual(self.w._swap_notes, {}); self.assertEqual(self.w._swap_failed, set())

    def test_the_controls_fit_and_stay_readable_in_every_theme(self):
        from kinetic_cut.theme_widgets import apply_application_theme
        panel = self.add()
        for theme in ('ableton_gray', 'final_cut_obsidian', 'default'):
            apply_application_theme(theme); self.app.processEvents(); picture = panel.grab().toImage(); self.assertGreater(picture.width(), 100, theme)
            for button in (panel.pick, panel.draw, panel.clear, panel.go): self.assertGreaterEqual(button.width(), button.fontMetrics().horizontalAdvance(button.text()), f'{theme}: {button.text()}')


if __name__ == '__main__':
    unittest.main()
