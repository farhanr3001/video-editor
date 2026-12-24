"""Face swap for one clip. Runs in the optional graphics-card runtime, never inside the editor.

For every source frame it finds the face, replaces it with the face of the chosen photo and stores a small picture of the
new face (with a soft mask) plus where it belongs. The clip itself is never re-encoded: the viewer and the exporter lay
that picture over the original video. All models run on the graphics card (DirectML) or not at all.
Frames where the face did not change (a 30 fps webcam inside a 60 fps recording) reuse the picture before them.
Usage: python face_swap_worker.py job.json
"""
import json, subprocess, sys, threading, time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SWAP = 256; LARGE = 512
SWAPPER = 'hyperswap_fast'; SHARPENER = 'gfpgan_fast'          # rewritten by face_swap_models.py at set-up
SHARPEN_FROM = 256            # source pixels across the face crop: smaller faces gain nothing visible from more detail
FOUR_PASSES_FROM = 420
ARCFACE_112 = ((.34191607, .46157411), (.65653393, .45983393), (.500225, .64050536), (.37097589, .82469196), (.63151696, .82325089))
ARCFACE_128 = ((.36167656, .40387734), (.63696719, .40235469), (.50019687, .56044219), (.38710391, .72160547), (.61507734, .72034453))
FFHQ = ((.37691676, .46864664), (.62285697, .46912813), (.50123859, .61331904), (.39308822, .725411), (.61150205, .72490465))
FIT_LOW, FIT_SPAN = -8., 16.  # how the face map stores placement numbers (kinetic_cut/face_filters.py FIT_RANGE)


def overlap(a, b):
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]); inter = max(0, x2 - x1) * max(0, y2 - y1)
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter + 1e-9)


def area(face): b = face['box']; return (b[2] - b[0]) * (b[3] - b[1])


def choose(faces, previous, guide):
    """Stay on the face already being swapped; otherwise the largest one (inside the box the user drew, if any)."""
    if guide: faces = [f for f in faces if guide[0] <= (f['box'][0] + f['box'][2]) / 2 <= guide[2] and guide[1] <= (f['box'][1] + f['box'][3]) / 2 <= guide[3]]
    faces = [f for f in faces if min(f['box'][2] - f['box'][0], f['box'][3] - f['box'][1]) >= 20]          # chat emotes and thumbnails
    if not faces: return None
    if previous is not None:
        best = max(faces, key=lambda f: overlap(f['box'], previous['box']))
        if overlap(best['box'], previous['box']) > .3: return best
    sure = [f for f in faces if f['score'] > .5]
    return max(sure, key=area) if sure else None


def follow(face, previous, np):
    """Steady small jitter only: a real movement or another face uses the new points as they are."""
    if previous is None: return face['marks']
    move = np.abs(face['marks'] - previous['marks']).max() / max(1., face['box'][2] - face['box'][0])
    return face['marks'] if move > .04 else .5 * face['marks'] + .5 * previous['marks']


def place(affine, size, picture, np):
    """Patch-to-picture transform as the six 16-bit words the shaders read, and the exact transform those words mean.
    The face is cut out and drawn back with the very same rounded numbers, so rounding never moves it."""
    w, h = picture; a = np.asarray(affine, np.float64); middle = a[:, :2] @ np.full(2, size / 2 - .5) + a[:, 2] + .5
    numbers = np.array([a[0, 0] * size / w, -a[0, 1] * size / w, a[1, 0] * size / h, -a[1, 1] * size / h, middle[0] / w, middle[1] / h])
    words = np.clip(np.floor((numbers - FIT_LOW) / FIT_SPAN * 65535 + .5), 0, 65535).astype(np.int64); return words, placed(words, size, picture, np)


def placed(words, size, picture, np):
    w, h = picture; n = np.asarray(words, np.float64) / 65535 * FIT_SPAN + FIT_LOW
    turn = np.array([[n[0] * w, -n[1] * w], [n[2] * h, -n[3] * h]]) / size; shift = np.array([n[4] * w, n[5] * h]) - .5 - turn @ np.full(2, size / 2 - .5)
    return np.concatenate([turn, shift[:, None]], 1)


def graphics_driver():
    """Names and driver versions of the display adapters: the shortcut test is repeated when they change."""
    import winreg
    found = []
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}') as group:
        for index in range(16):
            try:
                with winreg.OpenKey(group, f'{index:04d}') as entry: found.append(winreg.QueryValueEx(entry, 'DriverDesc')[0] + ' ' + winreg.QueryValueEx(entry, 'DriverVersion')[0])
            except OSError: pass
    return ', '.join(found)


def main():
    job = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')); started = time.time()
    for extra in job.get('site', []): sys.path.insert(0, extra)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import numpy as np, cv2, onnxruntime as ort
    from face_tracker_worker import decoder, CUVID
    cv2.setNumThreads(2)
    if 'DmlExecutionProvider' not in ort.get_available_providers(): raise RuntimeError('The graphics-card runtime (DirectML) is missing.')
    sessions = {}; shortcuts = set(); opening = threading.Lock(); card = threading.Lock()

    class Model:
        """One model on the graphics card. DirectML takes one caller at a time, even with separate models (it crashes otherwise)."""
        def __init__(self, session): self.session = session; self.get_inputs = session.get_inputs

        def run(self, *feeds):
            with card: return self.session.run(*feeds)

    def model(name, shortcut=None):
        shortcut = name in shortcuts if shortcut is None else shortcut
        with opening: return sessions.get((name, shortcut)) or sessions.setdefault((name, shortcut), load(name, shortcut))

    def load(name, shortcut):
        options = ort.SessionOptions(); options.log_severity_level = 3; options.enable_mem_pattern = False; options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        options.add_session_config_entry('session.disable_cpu_ep_fallback', '1')          # graphics card or nothing
        # Driver metacommands ("shortcuts") are up to three times faster but can corrupt a model (once: a pale stripe over
        # the eyes, a smeared mouth). They are only used where trust_shortcuts() saw the same picture with and without.
        with card: return Model(ort.InferenceSession(str(Path(job['models']) / (name + '.onnx')), options, providers=[('DmlExecutionProvider', {} if shortcut else {'disable_metacommands': 'true'})]))

    def trust_shortcuts(tests):
        """Compare every model with and without the shortcut on the photo, once per graphics driver."""
        store = Path(job['models']).parent / 'shortcuts.json'; driver = graphics_driver()
        try:
            known_good = json.loads(store.read_text(encoding='utf-8'))
            if known_good['driver'] == driver and known_good['version'] == 1: shortcuts.update(known_good['models']); return
        except (OSError, ValueError, KeyError, TypeError): pass
        print('KINETIC_PROGRESS 2 Testing the graphics card (first time only)', flush=True)
        for name, make in tests.items():
            try: feeds = make(); plain, quick = (np.asarray(model(name, way).run(None, feeds)[0], np.float64) for way in (False, True)); difference = np.abs(plain - quick) * 127.5
            except Exception: continue
            sessions.pop((name, False), None)
            if np.isfinite(difference).all() and difference.mean() < .5 and difference.max() < 12: shortcuts.add(name)
            else: sessions.pop((name, True), None)
        try: store.write_text(json.dumps({'version': 1, 'driver': driver, 'models': sorted(shortcuts)}), encoding='utf-8')
        except OSError: pass

    def fit(marks, template, size): return cv2.estimateAffinePartial2D(np.asarray(marks, np.float32), np.array(template, np.float32) * size, method=cv2.RANSAC, ransacReprojThreshold=100)[0]
    def cut(image, matrix, size): return cv2.warpAffine(image, matrix, (size, size), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    def tensor(image): return ((image[:, :, ::-1].astype(np.float32) / 255 - .5) / .5).transpose(2, 0, 1)[None]

    def detect(image, scale=1., least=.5):
        pad = np.zeros((640, 640, 3), np.float32); pad[:image.shape[0], :image.shape[1]] = image; net = model('yoloface_8n')
        rows = np.squeeze(net.run(None, {net.get_inputs()[0].name: pad.transpose(2, 0, 1)[None] / 255})[0]).T; found = []
        for row in sorted(rows[rows[:, 4] > least], key=lambda r: -r[4]):
            cx, cy, bw, bh = row[:4] / scale; box = np.array([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2])
            if all(overlap(box, other['box']) < .4 for other in found): found.append(dict(box=box, score=float(row[4]), marks=(row[5:].reshape(5, 3)[:, :2] / scale).astype(np.float32)))
        return found

    def identity(image, marks):
        net = model('arcface_w600k_r50'); x = (cut(image, fit(marks, ARCFACE_112, 112), 112).astype(np.float32) / 127.5 - 1)[:, :, ::-1].transpose(2, 0, 1)[None]
        vector = net.run(None, {net.get_inputs()[0].name: x})[0].ravel(); return (vector / np.linalg.norm(vector))[None].astype(np.float32)

    def sharpener_feeds(face):
        names = [entry.name for entry in model(SHARPENER, False).get_inputs()]; return {names[0]: tensor(face), **{name: np.array([1.], np.float64) for name in names[1:]}}

    # ---- the photo ----
    print('KINETIC_PROGRESS 1 Reading the photo', flush=True)
    photo = cv2.imdecode(np.fromfile(job['photo'], np.uint8), cv2.IMREAD_COLOR)
    if photo is None: raise SystemExit('The photo could not be read. Choose a JPG, PNG or WebP picture.')
    known = None
    for border in (0, .35):                                         # a face that fills the whole photo is only found with some room around it
        edge = round(max(photo.shape[:2]) * border); room = cv2.copyMakeBorder(photo, edge, edge, edge, edge, cv2.BORDER_CONSTANT) if edge else photo
        scale = min(1., 640 / max(room.shape[:2])); small = cv2.resize(room, (max(1, int(room.shape[1] * scale)), max(1, int(room.shape[0] * scale))), interpolation=cv2.INTER_AREA) if scale < 1 else room
        faces = detect(small, scale)
        if faces: marks = max(faces, key=area)['marks']; known = identity(room, marks); break
    if known is None: raise SystemExit('No face was found in the photo. Choose a clear photo that looks towards the camera.')
    trust_shortcuts({SWAPPER: lambda: {'source': known, 'target': tensor(cut(room, fit(marks, ARCFACE_128, SWAP), SWAP))}, SHARPENER: lambda: sharpener_feeds(cut(room, fit(marks, FFHQ, 512), 512))})

    # ---- the clip ----
    x0, y0, width, height = job['crop']; job['size'] = [width, height]; out = Path(job['out']); total = max(1, int(job['frames'])); box = job.get('guide')
    guide = [box[0] * width, box[1] * height, (box[0] + box[2]) * width, (box[1] + box[3]) * height] if box else None
    codec = ''; info = ''
    probe = subprocess.run([job['ffmpeg'], '-hide_banner', '-i', job['path']], capture_output=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stderr.decode('utf-8', 'replace')
    for line in probe.splitlines():
        if 'Video:' in line: info = line.split('Video:')[1]; codec = info.split()[0].strip(','); break
    old = any(tag in info for tag in ('smpte170m', 'bt470bg', 'bt601')); hd = 'bt709' in info or not old and (job['frame'][1] >= 720 and not job.get('image')); full = 'yuvj' in info or '(pc' in info
    if job.get('image'): hd = False; full = False                      # FFmpeg converts pictures to ordinary (BT.601, limited) video colours here
    kr, kb = (.2126, .0722) if hd else (.299, .114); kg = 1 - kr - kb; luma = 1. if full else 255 / 219; chroma = 1. if full else 255 / 224; black = 0. if full else 16.
    rows = np.array([[luma, 2 * (1 - kb) * chroma, 0], [luma, -2 * (1 - kb) * kb / kg * chroma, -2 * (1 - kr) * kr / kg * chroma], [luma, 0, 2 * (1 - kr) * chroma]], np.float32)
    colour = np.concatenate([rows, -(rows @ np.array([black, 128, 128], np.float32))[:, None]], 1).astype(np.float32)          # Y, Cb, Cr -> B, G, R

    def picture(y, uv, size=None, region=None):
        """The frame (or a part of it, or a small copy of it) as BGR."""
        if region: a, b, c, d = region; y = y[b:d, a:c]; uv = uv[b // 2:d // 2, a // 2:c // 2]
        w, h = size or (y.shape[1], y.shape[0]); y = cv2.resize(y, (w, h), interpolation=cv2.INTER_AREA) if size else y
        return cv2.transform(cv2.merge([y, *cv2.split(cv2.resize(uv, (w, h), interpolation=cv2.INTER_LINEAR))]).astype(np.float32), colour).clip(0, 255).astype(np.uint8)

    def edges(size):
        amount = int(size * .15); m = np.ones((size, size), np.float32); a = max(amount // 2, 1); m[:a] = 0; m[-a:] = 0; m[:, :a] = 0; m[:, -a:] = 0
        return cv2.GaussianBlur(m, (0, 0), amount * .25)
    frames_mask = {SWAP: edges(SWAP), LARGE: edges(LARGE)}

    def visible(crop):
        """1 where the face can be seen, 0 where a hand, hair or a microphone is in front of it."""
        net = model('xseg_1'); small = cv2.resize(crop, (256, 256), interpolation=cv2.INTER_AREA)[None].astype(np.float32) / 255
        m = net.run(None, {net.get_inputs()[0].name: small})[0][0].reshape(256, 256).clip(0, 1).astype(np.float32); m = cv2.resize(m, crop.shape[:2][::-1])
        return (cv2.GaussianBlur(m, (0, 0), 5 * crop.shape[0] / 256).clip(.5, 1) - .5) * 2

    def swapped(tile):
        y = model(SWAPPER).run(['output'], {'source': known, 'target': tensor(tile)})[0][0].transpose(1, 2, 0)
        return ((y * .5 + .5).clip(0, 1)[:, :, ::-1] * 255).astype(np.float32)

    def sharpened(region, marks):
        net = model(SHARPENER); matrix = fit(marks, FFHQ, 512); feeds = {net.get_inputs()[0].name: tensor(cut(region, matrix, 512))}
        for entry in net.get_inputs()[1:]: feeds[entry.name] = np.array([1.], np.float64)
        y = net.run(None, feeds)[0][0].clip(-1, 1).transpose(1, 2, 0); return ((y + 1) * 127.5)[:, :, ::-1].astype(np.float32), matrix

    def whole(matrix): return np.vstack([matrix, [0, 0, 1]])

    def new_face(y, uv, marks):
        """(words, BGRA patch) of the swapped face for one frame."""
        across = SWAP / float(np.sqrt(abs(np.linalg.det(fit(marks, ARCFACE_128, SWAP)[:, :2])))); size = LARGE if across > SHARPEN_FROM else SWAP
        words, back = place(cv2.invertAffineTransform(fit(marks, ARCFACE_128, size)), size, (width, height), np)
        reach = np.array([[a, b, 1.] for a in (-.12 * size, 1.12 * size) for b in (-.2 * size, 1.12 * size)]) @ back.T          # room for the sharpening crop
        left, top = (np.floor(reach.min(0)).astype(int) // 2 * 2).tolist(); right, bottom = (np.ceil(reach.max(0)).astype(int) // 2 * 2 + 2).tolist()
        left, top = max(0, min(left, width - 2)), max(0, min(top, height - 2)); right, bottom = min(width, max(right, left + 2)), min(height, max(bottom, top + 2))
        region = picture(y, uv, region=(left, top, right, bottom)); back = back.copy(); back[:, 2] -= (left, top); matrix = cv2.invertAffineTransform(back); crop = cut(region, matrix, size)
        mask = np.minimum(frames_mask[size], visible(crop)).clip(0, 1)
        if across > FOUR_PASSES_FROM:
            tiles = crop.reshape(SWAP, 2, SWAP, 2, 3).transpose(1, 3, 0, 2, 4).reshape(4, SWAP, SWAP, 3)
            face = np.stack([swapped(t) for t in tiles]).reshape(2, 2, SWAP, SWAP, 3).transpose(2, 0, 3, 1, 4).reshape(size, size, 3)
        elif size == LARGE: face = cv2.resize(swapped(cv2.resize(crop, (SWAP, SWAP), interpolation=cv2.INTER_AREA)), (size, size), interpolation=cv2.INTER_CUBIC)
        else: face = swapped(crop)
        if size == LARGE:
            shape = (region.shape[1], region.shape[0]); alpha = cv2.warpAffine(mask, back, shape)[..., None]
            shown = (region * (1 - alpha) + cv2.warpAffine(face, back, shape, borderMode=cv2.BORDER_REPLICATE) * alpha).clip(0, 255).astype(np.uint8)
            fine, there = sharpened(shown, marks - np.array([left, top], np.float32)); onto = (whole(matrix) @ np.linalg.inv(whole(there)))[:2]
            face = face * .5 + cut(fine, onto, size) * .5
        alpha = (mask * 255 + .5).astype(np.uint8); face = face.clip(0, 255).astype(np.uint8); face[cv2.dilate(alpha, np.ones((7, 7), np.uint8)) == 0] = 0
        ok, coded = cv2.imencode('.png', np.dstack([face, alpha]), [cv2.IMWRITE_PNG_COMPRESSION, 1])
        if not ok: raise RuntimeError('A swapped face could not be stored.')
        return words.tolist(), coded.tobytes()

    places = []; swaps = shown_frames = 0; used = None; frame_bytes = width * height * 3 // 2; small_scale = min(1., 640 / max(width, height)); small = (max(2, int(width * small_scale)), max(2, int(height * small_scale)))
    empty = [-1, 0] + [0] * 6
    for hardware in ((CUVID.get(codec), False) if not job.get('image') else (False,)):
        if hardware is None: continue
        log = open(out / ('decode-gpu.log' if hardware else 'decode.log'), 'wb'); pack = open(out / 'patches.bin', 'wb')
        # Two faces are in progress at once, so the card works on one while the other is cut out, blended and stored.
        team = ThreadPoolExecutor(2); pending = deque()

        def collect(limit):
            while len(pending) > limit: entry, work = pending.popleft(); words, coded = work.result(); entry[:] = [pack.tell(), len(coded)] + words; pack.write(coded)
        process = subprocess.Popen(decoder(job, hardware), stdout=subprocess.PIPE, stderr=log, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            previous = None; held = None; missed = 0; seen = None; began = time.time()
            while True:
                data = process.stdout.read(frame_bytes)
                if len(data) < frame_bytes: break
                raw = np.frombuffer(data, np.uint8); y = raw[:width * height].reshape(height, width); uv = raw[width * height:].reshape(height // 2, width // 2, 2); entry = empty
                same = False
                if held is not None and previous is not None and not missed:
                    a, b, c, d = seen[0]; now = y[b:d, a:c].astype(np.int16); change = np.abs(now - seen[1]); blocks = cv2.resize(change.astype(np.float32), (8, 8), interpolation=cv2.INTER_AREA)
                    same = change.mean() < .6 and blocks.max() < 3.
                if same: entry = held
                else:
                    face = choose(detect(picture(y, uv, size=small), small_scale, .25 if previous else .5), previous, guide)
                    if face is not None: marks = follow(face, previous, np); previous = dict(box=face['box'], marks=marks); missed = 0
                    else:
                        missed += 1
                        if missed > 4: previous = None                          # a frame or two without a detection must not flash the old face
                    if previous is not None:
                        entry = held = [0]; pending.append((entry, team.submit(new_face, y, uv, previous['marks']))); collect(4); swaps += 1          # filled in when its face is ready
                        a, b, c, d = (int(v) for v in previous['box']); a, b = max(0, min(a, width - 9)), max(0, min(b, height - 9)); seen = ((a, b, min(width, max(c, a + 8)), min(height, max(d, b + 8))), None)
                        a, b, c, d = seen[0]; seen = (seen[0], y[b:d, a:c].astype(np.int16))
                    else: held = None
                places.append(entry); shown_frames += entry is not empty
                if len(places) % 10 == 0:
                    left = (time.time() - began) / len(places) * max(0, total - len(places)); eta = f'{left / 60:.0f} min' if left > 90 else f'{max(1, round(left))} s'
                    print(f'KINETIC_PROGRESS {min(98., 4 + 94 * len(places) / total):.1f} Swapping the face · about {eta} left', flush=True)
            collect(0)
        finally:
            team.shutdown(cancel_futures=True); process.stdout.close(); process.kill() if process.poll() is None else None; process.wait(); log.close(); pack.close()
        if places: used = 'graphics card' if hardware else 'software'; break
    if not places: raise SystemExit('No video frames could be read.')
    np.save(out / 'places.npy', np.array(places, np.int64))
    (out / 'info.json').write_text(json.dumps({'version': 1, 'frames': len(places), 'face_frames': int(shown_frames), 'swaps': swaps, 'decoder': used, 'shortcuts': sorted(shortcuts), 'seconds': round(time.time() - started, 1)}), encoding='utf-8')
    print('KINETIC_PROGRESS 100 Face swap ready', flush=True)


if __name__ == '__main__': main()
