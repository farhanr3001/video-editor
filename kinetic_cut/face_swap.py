"""Face Swap: the face in a clip becomes the face of a photo the user picks.

assets/face_swap_worker.py (graphics card only) prepares a clip once. It stores one small picture of the new face per
changed frame and six numbers saying where it goes. The viewer and the exporter lay that picture over the original video
with the pass that also places the 3D face models, so the clip keeps its quality, crop, speed and every other effect.
"""
import hashlib, json, math, os, shutil, tempfile, time
from functools import lru_cache
from pathlib import Path
import numpy as np
from . import face_filters as ff

NAME = 'Face Swap'
VERSION = 1                       # of the prepared pictures: a change makes every clip prepare again
COMPONENT = 2                     # 2: the two slow models are rewritten to run about three times faster
RELEASES = 'https://github.com/facefusion/facefusion-assets/releases/download/'
MODELS = (                        # file, release, bytes, SHA-256
    ('yoloface_8n.onnx', 'models-3.0.0', 12659761, '821cdbb1e65fbbabdde7dd0933f754797a343e56fd962729c61ffcefcd135929'),
    ('arcface_w600k_r50.onnx', 'models-3.0.0', 174388474, 'f1f79dc3b0b79a69f94799af1fffebff09fbd78fd96a275fd8f0cbbea23270d1'),
    ('xseg_1.onnx', 'models-3.1.0', 70324286, 'c4d1498b8a03b5fe2a3a5d2ef2a0402ab03bd51edaf5b2d8d5fb764702a97dd3'),
    ('hyperswap_1c_256.onnx', 'models-3.3.0', 402742682, '5528c2d76fe9986c99d829278987ef9f3a630cb606db7628d02b57b330f406a5'),
    ('gfpgan_1.4.onnx', 'models-3.0.0', 340299087, 'accc4757b26bdb89b32b4d3500d4f79c9dff97c1dd7c7104bf9dcb95e3311385'))
FAST = (('hyperswap_1c_256.onnx', 'hyperswap', 'hyperswap_fast.onnx', 402757703), ('gfpgan_1.4.onnx', 'gfpgan', 'gfpgan_fast.onnx', 217309314))          # made from the downloads by assets/face_swap_models.py
OPENCV = ('https://files.pythonhosted.org/packages/26/d0/22f68eb23eea053a31655960f133c0be9726c6a881547e6e9e7e2a946c4f/opencv_python_headless-4.10.0.84-cp37-abi3-win_amd64.whl', 38754031,
          'afcf28bd1209dd58810d33defb622b325d3cbe49dcd7a43a902982c33e5fad05')
PICTURES = 'Pictures (*.png *.jpg *.jpeg *.webp *.bmp)'


# ---- The optional download ----
def component_root():
    from .config import DATA_DIR
    return Path(os.environ.get('KINETIC_CUT_FACE_SWAP') or DATA_DIR / 'components' / 'face-swap-v1')


def ready(root=None):
    from . import face_runtime
    root = Path(root or component_root())
    try: return json.loads((root / 'ready.json').read_text())['version'] == COMPONENT and all((root / 'models' / name).stat().st_size == size for name, size in _installed()) and (root / 'site' / 'cv2').is_dir() and face_runtime.ready()
    except (OSError, ValueError, KeyError): return False


def _installed():
    """File name and size of every model the worker loads."""
    replaced = {row[0] for row in FAST}; return [(name, size) for name, _, size, _ in MODELS if name not in replaced] + [(name, size) for _, _, name, size in FAST]


def _sha(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        while chunk := handle.read(1 << 20): digest.update(chunk)
    return digest.hexdigest()


def install(progress, cancel, root=None, source=None):
    """Download the models (about 1 GB). `source` is a folder that may already hold some of them; every file is checked either way."""
    from . import face_runtime
    from .icons import resource_path
    from .vocal_component import download, unzip, monitored, check_cancel
    root = Path(root or component_root()).resolve(); source = source or root / 'models'          # an older or interrupted set-up is reused
    if ready(root): return root
    face_runtime.install(lambda value: progress((value[0] * .08, value[1])), cancel)
    if ready(root): return root
    root.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root.parent).free < 2 * 1024 ** 3: raise RuntimeError('Please free at least 2 GB to set up Face Swap.')
    wanted = [(name, RELEASES + release + '/' + name, size, digest) for name, release, size, digest in MODELS] + [('opencv.whl', *OPENCV)]; whole = sum(row[2] for row in wanted); done = 0
    with tempfile.TemporaryDirectory(prefix='face-swap-install-', dir=root.parent) as directory:
        stage = Path(directory) / 'component'; models = stage / 'models'; models.mkdir(parents=True); (stage / 'site').mkdir()
        for name, url, size, digest in wanted:
            check_cancel(cancel); target = Path(directory) / name if name.endswith('.whl') else models / name; low = 8 + 82 * done / whole; high = 8 + 82 * (done + size) / whole
            local = Path(source) / name if source else None
            if local and local.is_file() and local.stat().st_size == size and _sha(local) == digest: shutil.copyfile(local, target); progress((high, 'Copying the Face Swap models'))
            else: download(url, target, digest, progress, cancel, 'Downloading the Face Swap models', low, high)
            done += size
        unzip(Path(directory) / 'opencv.whl', stage / 'site'); python, _ = face_runtime.interpreter()
        for at, (name, kind, fast, size) in enumerate(FAST):
            monitored([str(python), '-I', str(resource_path('assets', 'face_swap_models.py')), kind, str(models / name), str(models / fast)], Path(directory) / 'models.log', progress, cancel, 'Optimising the models for your graphics card', 91 + 4 * at, timeout=600)
            if (models / fast).stat().st_size != size: raise RuntimeError('The Face Swap models could not be optimised. Please try again.')
            (models / name).unlink()
        check_cancel(cancel); (stage / 'ready.json').write_text(json.dumps({'version': COMPONENT}))
        old = root.with_name(root.name + '-old-' + str(time.time_ns()))
        if root.exists(): root.rename(old)
        stage.rename(root); shutil.rmtree(old, ignore_errors=True)
    progress((100, 'Face Swap is ready')); return root


# ---- The effect on a clip ----
def photo_id(path): return _sha(path)[:20]


def default_effect(photo=''):
    effect = dict(name=NAME, enabled=True, opacity=100.)
    if photo: set_photo(effect, photo)
    return effect


def set_photo(effect, path): effect['photo'] = str(path); effect['photo_id'] = photo_id(path); effect.pop('analysis', None)


def active(item): return [e for e in item.effects if e.get('name') == NAME and e.get('enabled', True)]


def guide_of(effect):
    """The face box the user drew (x, y, width, height in the cropped picture), or None."""
    return ff.box_of(effect)


def plan(media, item, effect):
    from . import face_runtime
    details = face_runtime.plan(media, item, guide_of(effect)); details['photo_id'] = effect.get('photo_id', ''); return details


def cache_folder(details):
    from .config import CACHE_DIR
    key = hashlib.sha1(json.dumps([VERSION] + [details[k] for k in ('source', 'crop', 'guide', 'source_start', 'source_end', 'pixels', 'photo_id')], sort_keys=True).encode()).hexdigest()[:20]
    return CACHE_DIR / 'face-swap' / key


def record(details, folder):
    info = json.loads((Path(folder) / 'info.json').read_text(encoding='utf-8'))
    return dict(version=VERSION, root=str(folder), frames=int(info['frames']), face_frames=int(info['face_frames']), **{k: details[k] for k in ('fps', 'first', 'source', 'crop', 'guide', 'photo_id', 'source_start', 'source_end')})


def usable(analysis, media, item, effect):
    try:
        return (analysis.get('version') == VERSION and analysis['frames'] > 0 and analysis['photo_id'] == effect.get('photo_id') and analysis['source'] == ff.fingerprint(media) and analysis['crop'] == vars(item.crop.clamped())
                and analysis.get('guide') == guide_of(effect) and (media.kind == 'image' or (item.in_point >= analysis['source_start'] - 1e-3 and item.in_point + item.source_duration <= analysis['source_end'] + 1e-3))
                and (Path(analysis['root']) / 'places.npy').is_file())
    except (KeyError, OSError, TypeError, AttributeError, ValueError): return False


def prepared(effect, item, media):
    """The usable prepared record of one Face Swap effect, or None while it still has to be prepared."""
    analysis = effect.get('analysis')
    return analysis if media is not None and isinstance(analysis, dict) and usable(analysis, media, item, effect) else None


_memo = {}


def prepared_now(effect, item, media):
    """prepared() for the viewer, which asks on every frame: the file checks are repeated at most twice a second."""
    if media is None: return None
    analysis = effect.get('analysis') or {}; key = (item.id, id(effect)); now = time.monotonic(); held = _memo.get(key)
    stamp = (media.path, tuple(vars(item.crop).values()), round(item.in_point, 4), round(item.duration, 4), round(item.speed, 5), analysis.get('root'), effect.get('photo_id'), json.dumps(guide_of(effect)))
    if held and held[0] == stamp and now - held[1] < .5: return held[2]
    if len(_memo) > 512: _memo.clear()
    result = prepared(effect, item, media); _memo[key] = (stamp, now, result); return result


def prepare(media, item, effect, ffmpeg, progress, cancel):
    """Swap the face through this clip's source range on the graphics card. Returns the record stored on the effect."""
    from . import face_runtime
    from .icons import resource_path
    from .vocal_component import monitored, check_cancel
    details = plan(media, item, effect); folder = cache_folder(details)
    if (folder / 'info.json').is_file() and (folder / 'places.npy').is_file(): return record(details, folder)          # prepared before
    if not effect.get('photo_id') or not Path(effect.get('photo', '')).is_file(): raise RuntimeError('The face photo is missing. Choose it again in the Effects tab.')
    if photo_id(effect['photo']) != effect['photo_id']: raise RuntimeError('The face photo has changed. Choose it again in the Effects tab.')
    if shutil.disk_usage(folder.parents[1] if folder.parents[1].is_dir() else Path(folder.anchor)).free < 1024 ** 3: raise RuntimeError('Please free at least 1 GB of disk space for Face Swap.')
    python, site = face_runtime.interpreter(); folder.parent.mkdir(parents=True, exist_ok=True); root = component_root()
    with tempfile.TemporaryDirectory(prefix='face-swap-', dir=folder.parent) as directory:
        out = Path(directory) / 'result'; out.mkdir(); duration = details['source_end'] - details['source_start']
        job = dict(site=[*site, str(root / 'site')], models=str(root / 'models'), ffmpeg=ffmpeg, path=media.path, photo=effect['photo'], image=details['image'], start=details['source_start'], duration=duration,
                   frames=max(1, round(duration * details['fps'])), crop=details['pixels'], frame=details['frame'], guide=details['guide'], out=str(out))
        (Path(directory) / 'job.json').write_text(json.dumps(job), encoding='utf-8')
        monitored([str(python), '-I', str(resource_path('assets', 'face_swap_worker.py')), str(Path(directory) / 'job.json')], Path(directory) / 'swap.log', progress, cancel, 'Preparing the face swap on the graphics card', 1, timeout=14400)
        check_cancel(cancel)
        if not folder.exists(): out.rename(folder)
    progress((100, 'Face swap ready')); return record(details, folder)


# ---- What the viewer and the exporter draw ----
@lru_cache(maxsize=8)
def _places(path, size, modified):
    data = np.load(path, allow_pickle=False)
    if data.ndim != 2 or data.shape[1] != 8: raise ValueError('Invalid face swap data')
    return data


def entry_at(analysis, source_time):
    """(offset, length, six placement words) for one source time, or None where no face was found."""
    path = Path(analysis['root']) / 'places.npy'; stat = path.stat(); places = _places(str(path), stat.st_size, stat.st_mtime_ns)
    row = places[min(len(places) - 1, ff.frame_number(analysis, source_time))]; return None if row[0] < 0 else row


@lru_cache(maxsize=1)
def _blank_map():
    """A face map that bends nothing: only its placement numbers (texels 4 to 6 of the last row) differ per frame."""
    grid = ff.GRID; table = ff.canonical()['cells'].reshape(grid, grid, 2); out = np.zeros((grid + 1, grid, 4), np.uint8); words = ff._words(table, *ff.MAP_RANGE)
    out[:grid, :, 0] = words[:, :, 0] >> 8; out[:grid, :, 1] = words[:, :, 0] & 255; out[:grid, :, 2] = words[:, :, 1] >> 8; out[:grid, :, 3] = words[:, :, 1] & 255
    fit = ff._words([[1, 0], [0, 1], [0, 0]], *ff.FIT_RANGE); out[grid, :3, 0] = fit[:, 0] >> 8; out[grid, :3, 1] = fit[:, 0] & 255; out[grid, :3, 2] = fit[:, 1] >> 8; out[grid, :3, 3] = fit[:, 1] & 255
    out[grid, 3] = 255; return out


def map_bytes(row):
    if row is None: return bytes((ff.GRID + 1) * ff.GRID * 4)          # the "no face" flag: nothing is drawn
    out = _blank_map().copy(); words = np.append(np.asarray(row[2:8], np.int64), [32768, 32768]).reshape(4, 2)
    out[ff.GRID, 4:8, 0] = words[:, 0] >> 8; out[ff.GRID, 4:8, 1] = words[:, 0] & 255; out[ff.GRID, 4:8, 2] = words[:, 1] >> 8; out[ff.GRID, 4:8, 3] = words[:, 1] & 255
    return out.tobytes()


@lru_cache(maxsize=48)
def _images(root, offset, length, words):
    from PySide6.QtGui import QImage
    with open(Path(root) / 'patches.bin', 'rb') as handle: handle.seek(offset); data = handle.read(length)
    patch = QImage.fromData(data, 'PNG')
    if patch.isNull(): raise OSError('A prepared face could not be read')
    table = QImage(map_bytes((offset, length, *words)), ff.MAP_SIZE[0], ff.MAP_SIZE[1], ff.MAP_SIZE[0] * 4, QImage.Format_RGBA8888_Premultiplied).copy()
    return table, patch.convertToFormat(QImage.Format_RGBA8888_Premultiplied)


def images_at(analysis, source_time):
    """(face map, face picture) for the viewer, or None. Repeated frames return the same objects."""
    row = entry_at(analysis, source_time)
    return None if row is None else _images(str(analysis['root']), int(row[0]), int(row[1]), tuple(int(v) for v in row[2:]))


def descriptor(effect, item=None):
    """Drawn as a 3D model with a single view (blend 3), filling the square the placement numbers describe."""
    try: opacity = min(100., max(0., float(effect.get('opacity', 100)))) / 100
    except (TypeError, ValueError): opacity = 1.
    return dict(shader='../shaders/face.frag.qsb', f0=[0.] * 4, f1=[0.] * 4, f2=[0.] * 4, f3=[1., 1., .5, 0.], f4=[0., 1., opacity, 3.],
                flip_x=bool(item and item.transform.flip_horizontal), flip_y=bool(item and item.transform.flip_vertical))


def write_export(analysis, source_times, path):
    """Per output frame: the face map (path.maps) and where its picture lies in patches.bin (path.index, two 64-bit numbers)."""
    rows = [entry_at(analysis, moment) for moment in source_times]
    with open(str(path) + '.maps', 'wb') as handle:
        for row in rows: handle.write(map_bytes(row))
    np.array([(-1, 0) if row is None else (row[0], row[1]) for row in rows], '<i8').tofile(str(path) + '.index')
    return str(path) + '.maps', str(path) + '.index', str(Path(analysis['root']) / 'patches.bin')


def apply_reference(image, item, media, source_time):
    """Stills and the compatibility renderer: the same picture in the same place, drawn by Qt."""
    from PySide6.QtGui import QImage, QPainter, QTransform
    for effect in active(item):
        analysis = prepared(effect, item, media); row = entry_at(analysis, source_time) if analysis and not image.isNull() else None
        if row is None: continue
        patch = _images(str(analysis['root']), int(row[0]), int(row[1]), tuple(int(v) for v in row[2:]))[1]; n = np.asarray(row[2:8], np.float64) / 65535 * ff.FIT_RANGE[1] + ff.FIT_RANGE[0]
        w, h = image.width(), image.height(); size = patch.width(); xx, xy, yx, yy = n[0] * w / size, -n[1] * w / size, n[2] * h / size, -n[3] * h / size
        image = image.convertToFormat(QImage.Format_RGBA8888_Premultiplied); painter = QPainter(image); painter.setRenderHint(QPainter.SmoothPixmapTransform); painter.setCompositionMode(QPainter.CompositionMode_SourceAtop)
        painter.setTransform(QTransform(xx, yx, xy, yy, n[4] * w - (xx + xy) * size / 2, n[5] * h - (yx + yy) * size / 2)); painter.setOpacity(descriptor(effect)['f4'][2]); painter.drawImage(0, 0, patch); painter.end()
    return image


def waiting(project):
    """Visible clips whose Face Swap has a photo but is not prepared, in timeline order: [(item, media, effect)]."""
    found = []
    for item in sorted(project.timeline, key=lambda i: i.start):
        media = project.media_by_id(item.media_id) if active(item) else None
        if not media or media.kind not in ('video', 'image') or not Path(media.path).is_file(): continue
        found += [(item, media, effect) for effect in active(item) if effect.get('photo_id') and not prepared(effect, item, media)]
    return found


def prepare_export(project, ffmpeg, progress, cancel):
    """Before rendering: a clip is never exported with the wrong face. What is not prepared yet is prepared now."""
    import threading
    for item, media, effect in waiting(project):
        if item.muted or not project.track_states.get(item.track, {}).get('visible', True): continue
        if not ready(): raise ValueError('Face Swap is not set up on this computer. Click the clip, open Effects and press Prepare, or switch Face Swap off to export.')
        try: effect['analysis'] = prepare(media, item, effect, ffmpeg, lambda value: progress and progress(min(2., value[0] * .02), str(value[1])), cancel or threading.Event())
        except (OSError, RuntimeError, TimeoutError) as error: raise ValueError('Face Swap could not be prepared for this export: ' + str(error)[-400:]) from error
