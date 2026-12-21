"""Face tracker for the face filters. Runs in the optional graphics-card runtime, never inside the editor.

The video is decoded, cropped and resized by the graphics card (FFmpeg NVDEC); the frames arrive here as NV12 and go
straight into one ONNX graph on the graphics card (DirectML) that converts the colour, cuts out the turned face region
and runs MediaPipe Face Landmarker V2 (478 points). No processor inference: the session refuses to start if any step
would run on the processor. Usage: python face_tracker_worker.py job.json
"""
import json, math, subprocess, sys
from pathlib import Path

LEFT_EYE, RIGHT_EYE = 33, 263
LEVELS = (1., .6, .36, .22, .13)
CUVID = {'h264': 'h264_cuvid', 'hevc': 'hevc_cuvid', 'av1': 'av1_cuvid', 'vp9': 'vp9_cuvid', 'vp8': 'vp8_cuvid', 'mpeg2video': 'mpeg2_cuvid', 'mpeg4': 'mpeg4_cuvid', 'vc1': 'vc1_cuvid'}


def candidates(width, height, box, levels):
    """Square regions to try when no face is being followed: big to small, half-overlapping."""
    x0, y0, x1, y1 = box if box else (0., 0., float(width), float(height)); w, h = x1 - x0, y1 - y0; base = min(w, h); found = []
    if box: found.append((x0 + w / 2, y0 + h / 2, max(w, h) * 1.15))
    for level in levels:
        size = base * level
        if size < 40: break
        nx = max(1, math.ceil((w - size) / (size * .7)) + 1); ny = max(1, math.ceil((h - size) / (size * .7)) + 1)
        for j in range(ny):
            for i in range(nx):
                found.append((x0 + size / 2 + (w - size) * (i / (nx - 1) if nx > 1 else .5), y0 + size / 2 + (h - size) * (j / (ny - 1) if ny > 1 else .5), size * 1.25))
    return found


def region_of(points, np):
    """MediaPipe's rule: the square around the landmarks, turned with the eyes, half as big again."""
    left, right = points[LEFT_EYE, :2], points[RIGHT_EYE, :2]; angle = math.atan2(right[1] - left[1], right[0] - left[0]); c, s = math.cos(angle), math.sin(angle)
    u = points[:, 0] * c + points[:, 1] * s; v = -points[:, 0] * s + points[:, 1] * c
    cu, cv = (u.min() + u.max()) / 2, (v.min() + v.max()) / 2
    return float(cu * c - cv * s), float(cu * s + cv * c), float(max(u.max() - u.min(), v.max() - v.min()) * 1.5), angle


def smooth(mesh, fps, np):
    """Zero-lag speed-adaptive smoothing (One Euro, run forwards and backwards and averaged). Gaps restart it."""
    def run(order):
        out = np.full_like(mesh, np.nan); previous = None
        for n in order:
            current = mesh[n]
            if np.isnan(current[0, 0]): previous = None; continue
            if previous is None: out[n] = previous = current; continue
            scale = max(1e-4, float(np.linalg.norm(current[LEFT_EYE, :2] - current[RIGHT_EYE, :2])))
            speed = np.linalg.norm(current[:, :2] - previous[:, :2], axis=1, keepdims=True) * fps / scale       # eye distances per second
            cutoff = 2.5 + 30. * speed; alpha = 1 / (1 + fps / (2 * math.pi * cutoff))
            out[n] = previous = previous + alpha * (current - previous)
        return out
    count = len(mesh); return ((run(range(count)) + run(range(count - 1, -1, -1))) / 2).astype(np.float32)


def decoder(job, hardware):
    x, y, w, h = job['crop']; sw, sh = job['size']; common = [job['ffmpeg'], '-hide_banner', '-loglevel', 'error', '-nostdin']
    if job.get('image'):
        return common + ['-i', job['path'], '-frames:v', '1', '-vf', f'crop={w}:{h}:{x}:{y},scale={sw}:{sh},format=nv12', '-f', 'rawvideo', '-']
    source = ['-ss', f"{job['start']:.6f}", '-i', job['path'], '-t', f"{job['duration']:.6f}", '-an', '-sn', '-fps_mode', 'passthrough']
    if hardware:
        # The crop happens inside the hardware decoder (a crop filter is ignored by frames that stay on the card).
        fw, fh = job['frame']; cut = f'{y}x{max(0, fh - y - h)}x{x}x{max(0, fw - x - w)}'
        return common + ['-hwaccel', 'cuda', '-hwaccel_output_format', 'cuda', '-noautorotate', '-c:v', hardware, '-crop', cut] + source + ['-vf', f'scale_cuda={sw}:{sh}:format=nv12,hwdownload,format=nv12', '-f', 'rawvideo', '-']
    return common + source + ['-vf', f'crop={w}:{h}:{x}:{y},scale={sw}:{sh},format=nv12', '-f', 'rawvideo', '-']


def main():
    job = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    for extra in job.get('site', []): sys.path.insert(0, extra)
    import numpy as np, onnxruntime as ort
    if 'DmlExecutionProvider' not in ort.get_available_providers(): raise RuntimeError('The graphics-card runtime (DirectML) is missing.')
    options = ort.SessionOptions(); options.log_severity_level = 3; options.enable_mem_pattern = False; options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    options.add_session_config_entry('session.disable_cpu_ep_fallback', '1')          # graphics card or nothing
    session = ort.InferenceSession(job['model'], options, providers=['DmlExecutionProvider'])
    width, height = job['size']; out = Path(job['out']); fps = float(job['fps']); total = max(1, int(job.get('frames', 1)))
    guide = job.get('guide'); box = [guide[0] * width, guide[1] * height, (guide[0] + guide[2]) * width, (guide[1] + guide[3]) * height] if guide else None

    def run(y, uv, region):
        cx, cy, size, angle = region; c, s = math.cos(angle), math.sin(angle)
        matrix = np.array([[2 * c * size / width, 2 * s * size / height], [-2 * s * size / width, 2 * c * size / height]], np.float32)
        offset = np.array([2 * cx / width - 1, 2 * cy / height - 1], np.float32)
        marks, presence = session.run(['landmarks', 'presence'], {'y': y, 'uv': uv, 'matrix': matrix, 'offset': offset})
        marks = marks.reshape(478, 3); u = (marks[:, 0] / 256 - .5) * size; v = (marks[:, 1] / 256 - .5) * size
        return np.stack([cx + c * u - s * v, cy + s * u + c * v, marks[:, 2] / 256 * size], 1), float(presence.ravel()[0])

    def inside(points):
        if not box: return True
        cx, cy = points[:, 0].mean(), points[:, 1].mean(); mx, my = (box[2] - box[0]) * .15, (box[3] - box[1]) * .15
        return box[0] - mx <= cx <= box[2] + mx and box[1] - my <= cy <= box[3] + my

    def search(y, uv, levels):
        tried = []
        for cx, cy, size in candidates(width, height, box, levels):
            points, presence = run(y, uv, (cx, cy, size, 0.)); tried.append((presence, points))
            if presence > 8: break
        tried.sort(key=lambda entry: -entry[0]); best = None
        for presence, points in tried[:3]:                           # the model pulls a rough region onto the face: settle the best few
            if presence < -12: break
            for _ in range(3):
                refined, score = run(y, uv, region_of(points, np))
                if score <= presence and score <= 0: break
                points, presence = refined, score
            if presence > 0 and inside(points) and (best is None or presence > best[0]): best = (presence, points)
            if best and best[0] > 8: break
        return best[1] if best else None

    frame_bytes = width * height * 3 // 2; meshes = []; used = None
    codec = ''
    if not job.get('image'):
        probe = subprocess.run([job['ffmpeg'], '-hide_banner', '-i', job['path']], capture_output=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stderr.decode('utf-8', 'replace')
        for line in probe.splitlines():
            if 'Video:' in line: codec = line.split('Video:')[1].split()[0].strip(','); break
    for hardware in ((CUVID.get(codec), False) if not job.get('image') else (False,)):
        if hardware is None: continue
        log = open(out / ('decode-gpu.log' if hardware else 'decode.log'), 'wb')
        process = subprocess.Popen(decoder(job, hardware), stdout=subprocess.PIPE, stderr=log, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            points = None; lost = 0
            while True:
                data = process.stdout.read(frame_bytes)
                if len(data) < frame_bytes: break
                frame = np.frombuffer(data, np.uint8); y = frame[:width * height].reshape(1, 1, height, width)
                uv = np.ascontiguousarray(frame[width * height:].reshape(height // 2, width // 2, 2).transpose(2, 0, 1)[None])
                if points is not None:
                    followed, presence = run(y, uv, region_of(points, np)); points = followed if presence > 0 and inside(followed) else None
                if points is None:
                    first = not meshes or lost == 0
                    if lost % max(1, round(fps / 2)) == 0:             # look again twice a second, thoroughly once every two seconds
                        points = search(y, uv, LEVELS if first or lost % max(1, round(fps * 2)) == 0 else LEVELS[:4])
                    lost = 0 if points is not None else lost + 1
                else: lost = 0
                meshes.append(np.full((478, 3), np.nan, np.float32) if points is None else (points / np.array([width, height, width], np.float32)).astype(np.float32))
                if len(meshes) % 15 == 0: print(f'KINETIC_PROGRESS {min(96., 4 + 92 * len(meshes) / total):.1f} Tracking face · frame {len(meshes)} / {total}', flush=True)
        finally:
            process.stdout.close(); process.kill() if process.poll() is None else None; process.wait(); log.close()
        if meshes: used = 'graphics card' if hardware else 'software'; break
        meshes = []
    if not meshes: raise RuntimeError('No video frames could be read.')
    mesh = np.stack(meshes); faces = int((~np.isnan(mesh[:, 0, 0])).sum())
    np.save(out / 'mesh.npy', smooth(mesh, fps, np) if len(mesh) > 2 else mesh)
    (out / 'info.json').write_text(json.dumps({'version': 2, 'frames': len(mesh), 'face_frames': faces, 'person_frames': 0, 'fps': fps, 'size': [width, height],
                                               'decoder': used, 'provider': session.get_providers()[0]}), encoding='utf-8')
    print('KINETIC_PROGRESS 100 Face tracking complete', flush=True)


if __name__ == '__main__': main()
