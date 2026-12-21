"""The optional graphics-card runtime that tracks faces for the face filters.

A small private Python with ONNX Runtime DirectML (about 60 MB installed). The tracking model itself ships with the
editor (assets/face_filters/face_tracker.onnx). Nothing here is imported at editor start-up.
"""
import hashlib, json, math, os, shutil, tempfile, time
from pathlib import Path

VERSION = 1
PACKAGES = ['onnxruntime-directml==1.23.0', 'numpy==1.26.4']
ANALYSIS_SIDE = 640          # the cropped picture is never tracked larger than this
PADDING = 1.0                # seconds tracked before and after the clip, so small trims need no new tracking


def component_root():
    from .config import DATA_DIR
    return DATA_DIR / 'components' / 'face-gpu-v1'


def interpreter(root=None):
    """(python.exe, extra import folders). KINETIC_CUT_FACE_RUNTIME='python.exe|folder' points tests at a ready runtime."""
    override = os.environ.get('KINETIC_CUT_FACE_RUNTIME', '')
    if override:
        parts = override.split('|'); return Path(parts[0]), [p for p in parts[1:] if p]
    return Path(root or component_root()) / 'python.exe', []


def ready(root=None):
    if os.environ.get('KINETIC_CUT_FACE_RUNTIME'): return interpreter()[0].is_file()
    root = Path(root or component_root())
    try: return json.loads((root / 'ready.json').read_text())['version'] == VERSION and (root / 'python.exe').is_file()
    except (OSError, ValueError, KeyError): return False


def install(progress, cancel, root=None):
    from .vocal_component import download, unzip, monitored, check_cancel, PYTHON_URL, PYTHON_SHA, PIP_URL, PIP_SHA
    root = Path(root or component_root()).resolve()
    if ready(root): return root
    if os.name != 'nt': raise RuntimeError('Face tracking on the graphics card currently needs Windows.')
    root.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root.parent).free < 400 * 1024 ** 2: raise RuntimeError('Please free at least 400 MB to set up face tracking.')
    with tempfile.TemporaryDirectory(prefix='face-install-', dir=root.parent) as directory:
        stage = Path(directory) / 'runtime'; stage.mkdir()
        archive = Path(directory) / 'python.zip'; download(PYTHON_URL, archive, PYTHON_SHA, progress, cancel, 'Downloading the face tracking runtime', 0, 20); unzip(archive, stage)
        (stage / 'python311._pth').write_text('python311.zip\n.\nLib/site-packages\nimport site\n')
        wheel = Path(directory) / 'pip.whl'; download(PIP_URL, wheel, PIP_SHA, progress, cancel, 'Preparing installer', 20, 25)
        packages = stage / 'Lib' / 'site-packages'; packages.mkdir(parents=True); unzip(wheel, packages); python = str(stage / 'python.exe')
        monitored([python, '-m', 'pip', '--isolated', '--disable-pip-version-check', 'install', '--no-input', '--no-cache-dir', '--no-warn-script-location', '--only-binary=:all:', '--no-deps', *PACKAGES],
                  Path(directory) / 'install.log', progress, cancel, 'Installing graphics-card face tracking', 30)
        monitored([python, '-c', 'import numpy, onnxruntime as o; assert "DmlExecutionProvider" in o.get_available_providers(); print("ready")'],
                  Path(directory) / 'check.log', progress, cancel, 'Checking face tracking', 95)
        check_cancel(cancel); (stage / 'ready.json').write_text(json.dumps({'version': VERSION, 'packages': PACKAGES}))
        if root.exists(): root.rename(root.with_name(root.name + '-incomplete-' + str(time.time_ns())))
        stage.rename(root)
    progress((100, 'Face tracking ready')); return root


def _even(value, least=2): return max(least, int(round(value / 2)) * 2)


def plan(media, item, guide=None):
    """Everything that decides a tracking result: source file, crop, face box and the (padded) source range."""
    from .face_filters import fingerprint
    crop = item.crop.clamped(); fw, fh = int(media.width), int(media.height)
    w = min(_even(crop.width * fw), fw - fw % 2); h = min(_even(crop.height * fh), fh - fh % 2)
    x = min(max(0, int(round(crop.x * fw / 2)) * 2), fw - w); y = min(max(0, int(round(crop.y * fh / 2)) * 2), fh - h)
    scale = min(1., ANALYSIS_SIDE / max(w, h)); size = [_even(w * scale), _even(h * scale)]
    image = media.kind == 'image'; fps = 1. if image else min(240., max(1., float(media.fps or 30.)))
    start = 0. if image else max(0., item.in_point - PADDING); end = 0. if image else min(float(media.duration or item.in_point + item.source_duration), item.in_point + item.source_duration + PADDING)
    start = math.floor(start * fps) / fps
    return dict(source=fingerprint(media), crop=vars(crop), guide=guide, source_start=start, source_end=max(end, start + 1 / fps), fps=fps, first=0 if image else math.ceil(start * fps - 1e-6),
                frame=[fw, fh], pixels=[x, y, w, h], size=size, image=image)


def cache_folder(details):
    from .config import CACHE_DIR
    key = hashlib.sha1(json.dumps([details[k] for k in ('source', 'crop', 'guide', 'source_start', 'source_end', 'size')], sort_keys=True).encode()).hexdigest()[:20]
    return CACHE_DIR / 'face-track' / key


def record(details, folder):
    info = json.loads((Path(folder) / 'info.json').read_text(encoding='utf-8'))
    return dict(version=2, root=str(folder), frames=int(info['frames']), face_frames=int(info['face_frames']), fps=details['fps'], first=details['first'], source=details['source'], crop=details['crop'],
                guide=details['guide'], size=list(details['size']), source_start=details['source_start'], source_end=details['source_end'], decoder=info.get('decoder', ''))


def track(media, item, guide, ffmpeg, progress, cancel):
    """Track the face through this clip's source range on the graphics card. Returns the record stored on the effect."""
    from .icons import resource_path
    from .vocal_component import monitored, check_cancel
    details = plan(media, item, guide); folder = cache_folder(details)
    if (folder / 'info.json').is_file() and (folder / 'mesh.npy').is_file(): return record(details, folder)          # tracked before
    python, site = interpreter(); folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='face-track-', dir=folder.parent) as directory:
        out = Path(directory) / 'result'; out.mkdir(); duration = details['source_end'] - details['source_start']
        job = dict(site=site, ffmpeg=ffmpeg, path=media.path, image=details['image'], start=details['source_start'], duration=duration, fps=details['fps'], frames=max(1, round(duration * details['fps'])),
                   crop=details['pixels'], frame=details['frame'], size=details['size'], guide=guide, model=str(resource_path('assets', 'face_filters', 'face_tracker.onnx')), out=str(out))
        (Path(directory) / 'job.json').write_text(json.dumps(job), encoding='utf-8')
        monitored([str(python), '-I', str(resource_path('assets', 'face_tracker_worker.py')), str(Path(directory) / 'job.json')], Path(directory) / 'track.log', progress, cancel, 'Tracking the face on the graphics card', 3, timeout=7200)
        check_cancel(cancel)
        if not folder.exists(): out.rename(folder)
    progress((100, 'Face tracked')); return record(details, folder)
