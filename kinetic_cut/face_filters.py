"""Tracked face filters drawn by the graphics card.

The tracker (assets/face_tracker_worker.py, graphics card only) stores 478 face points for every source frame of a
clip. For each frame this module turns the points into a small "face map": a 64x64 table that says where every place
on a flat chart of the face (eyes, nose and mouth always at the same chart position) lies in the clip's picture. Well
inside the face the map follows the skin, so it moves with expressions; outside it follows the rigid head, so things
drawn above or beside the head stay attached. One shader, the same in the viewer and the exporter, reads the map and
 - reshapes the face (sliders: eyes, nose, mouth, jaw, ...), and
 - lays artwork drawn on the chart (make-up, face paint, ears, glasses, ...) onto the face.
Only table lookups of 468 points happen here per frame; every pixel is drawn on the graphics card.
"""
import json, math, os
from functools import lru_cache
from pathlib import Path
import numpy as np

GRID = 64; MARGIN = .14
MAP_RANGE = (-1.5, 4.)            # picture positions are stored as (value + 1.5) / 4 in 16 bits
FIT_RANGE = (-8., 16.)            # rigid head placement numbers as (value + 8) / 16
MAP_SIZE = (GRID, GRID + 1)       # one extra row: rigid placement and the "face found" flag

# key, label, group, low, high. Values are percentages; 0 leaves the face alone.
SLIDERS = (
    ('face_width', 'Face width', 'Face', -100, 100), ('jaw_width', 'Jaw width', 'Face', -100, 100),
    ('chin', 'Chin length', 'Face', -100, 100), ('forehead', 'Forehead height', 'Face', -100, 100),
    ('eye_spacing', 'Eye spacing', 'Eyes', -100, 100), ('left_eye', 'Left eye size', 'Eyes', -100, 140), ('right_eye', 'Right eye size', 'Eyes', -100, 140),
    ('nose_size', 'Nose size', 'Nose', -100, 140),
    ('mouth_width', 'Mouth width', 'Mouth', -100, 100), ('mouth_height', 'Mouth height', 'Mouth', -100, 140),
    ('twist', 'Twist', 'Face', -100, 100), ('head_size', 'Head size', 'Face', -100, 100),
)
SLIDER_KEYS = tuple(s[0] for s in SLIDERS)
RESHAPE_PRESETS = {
    'Big Eyes': dict(left_eye=75, right_eye=75), 'Big Nose': dict(nose_size=95), 'Big Lips': dict(mouth_width=35, mouth_height=85),
    'Face Twist': dict(twist=60), 'Slim Face': dict(face_width=-45, jaw_width=-40), 'Tiny Face': dict(left_eye=-55, right_eye=-55, nose_size=-50, mouth_width=-45, mouth_height=-40, eye_spacing=-45),
    'Alien': dict(left_eye=120, right_eye=120, jaw_width=-80, chin=45, mouth_width=-45, nose_size=-60, forehead=50, eye_spacing=25),
    'Big Head': dict(head_size=60), 'Custom Face': {},
}


@lru_cache(maxsize=1)
def canonical():
    from .icons import resource_path
    with np.load(str(resource_path('assets', 'face_filters', 'canonical.npz'))) as data:
        chart = {key: data[key] for key in data.files}
    assert int(chart['grid']) == GRID and abs(float(chart['margin']) - MARGIN) < 1e-6
    chart['index'] = chart['index'].astype(np.intp); chart['design'] = np.concatenate([chart['cells'], np.ones((GRID * GRID, 1), np.float32)], 1)
    return chart


def face_map(points):
    """points: (>=468, 2 or 3) picture positions in 0..1 of the clip's cropped picture, or None/NaN when no face was found.
    Returns (map (GRID,GRID,2), fit (3,2)) or None."""
    if points is None: return None
    points = np.asarray(points, np.float32)[:468, :2]
    if not np.isfinite(points).all(): return None
    chart = canonical(); fit = chart['fit'] @ points; rigid = chart['design'] @ fit
    skin = (points[chart['index']] * chart['weight'][:, :, None]).sum(1)
    rigid = rigid.reshape(GRID, GRID, 2); offset = ((skin - rigid.reshape(-1, 2)) * chart['blend'][:, None]).reshape(GRID, GRID, 2)
    # Fold guard. Where the head is turned so far that the skin map doubles back on itself (the hidden cheek in a
    # profile), every picture position must still belong to one chart position: there the map eases back to the rigid one.
    for _ in range(12):                                             # repeat until nothing doubles back
        table = rigid + offset; du = table[:-1, 1:] - table[:-1, :-1]; dv = table[1:, :-1] - table[:-1, :-1]
        area = du[..., 0] * dv[..., 1] - du[..., 1] * dv[..., 0]; whole = (fit[0, 0] * fit[1, 1] - fit[0, 1] * fit[1, 0]) * ((1 + 2 * MARGIN) / GRID) ** 2
        sound = np.clip((area / whole - .45) / .45, 0, 1); keep = np.ones((GRID, GRID), np.float32)
        for dy in (0, 1):
            for dx in (0, 1): keep[dy:GRID - 1 + dy, dx:GRID - 1 + dx] = np.minimum(keep[dy:GRID - 1 + dy, dx:GRID - 1 + dx], sound)
        if sound.min() > .35: break
        for _ in range(6):                                           # spread the easing so it does not make a new crease
            padded = np.pad(keep, 1, mode='edge'); keep = np.minimum(keep, (padded[:-2, 1:-1] + padded[2:, 1:-1] + padded[1:-1, :-2] + padded[1:-1, 2:] + padded[1:-1, 1:-1]) / 5)
        offset = offset * keep[..., None]
    return rigid + offset, fit


VIEW_UNIT = 16.                   # centimetres of the canonical head per pose unit (keeps the stored numbers near 1)
VIEW_STEP = 5.                    # degrees between neighbouring rendered views of a 3D model


def head_pose(points, size):
    """Where the head is and how it is turned: (2x2 picture offset per view unit, anchor, yaw, pitch), or None.

    A rigid fit (rotation, scale, shift) of the canonical head to the tracked landmarks. The rotation is split into
    yaw then pitch, which pick the rendered view of a 3D model, and a roll in the picture plane, which the 2x2 holds."""
    points = np.asarray(points, np.float64)
    if not np.isfinite(points[:468]).all(): return None
    width, height = float(size[0]), float(size[1]); model = canonical()['xyz'].astype(np.float64) * (1., -1., -1.)         # into picture axes: y down, z away
    seen = points[:468] * (width, height, width); a = model - model.mean(0); b = seen - seen.mean(0)
    u, s, vt = np.linalg.svd(a.T @ b); d = np.sign(np.linalg.det(u @ vt)) or 1.; fix = np.diag([1., 1., d]); turn = (u @ fix @ vt).T
    scale = float((s * (1., 1., d)).sum() / (a * a).sum()); shift = seen.mean(0) - scale * turn @ model.mean(0)
    r = np.diag([1., -1., -1.]) @ turn @ np.diag([1., -1., -1.])                                                          # back into head axes: y up, z to the camera
    pitch = float(np.arcsin(np.clip(r[2, 1], -1., 1.))); yaw = float(np.arctan2(-r[2, 0], r[2, 2])); roll = float(np.arctan2(-r[0, 1], r[1, 1]))
    c, sn = np.cos(roll), np.sin(roll); k = scale * VIEW_UNIT
    matrix = np.array([[c * k / width, -sn * k / width], [-sn * k / height, -c * k / height]])                           # view (right, up) -> picture
    return matrix, np.array([shift[0] / width, shift[1] / height]), yaw, pitch


def _words(values, low, span):
    scaled = np.clip((np.asarray(values, np.float64) - low) / span, 0, 1) * 65535 + .5
    return scaled.astype(np.uint32)


def map_bytes(points, size=None):
    """The face map as the shaders read it: RGBA bytes, MAP_SIZE texels, 16 bits per number (R/B high, G/A low)."""
    out = np.zeros((GRID + 1, GRID, 4), np.uint8); mapped = face_map(points)
    if mapped is not None:
        table, fit = mapped; words = _words(table, *MAP_RANGE)
        out[:GRID, :, 0] = words[:, :, 0] >> 8; out[:GRID, :, 1] = words[:, :, 0] & 255; out[:GRID, :, 2] = words[:, :, 1] >> 8; out[:GRID, :, 3] = words[:, :, 1] & 255
        # texel 0: d(picture x)/d(chart u, v); texel 1: d(picture y)/d(chart u, v); texel 2: offset; texel 3: found flag
        numbers = _words([[fit[0, 0], fit[1, 0]], [fit[0, 1], fit[1, 1]], [fit[2, 0], fit[2, 1]]], *FIT_RANGE)
        out[GRID, :3, 0] = numbers[:, 0] >> 8; out[GRID, :3, 1] = numbers[:, 0] & 255; out[GRID, :3, 2] = numbers[:, 1] >> 8; out[GRID, :3, 3] = numbers[:, 1] & 255
        out[GRID, 3] = 255
        pose = head_pose(points, size) if size else None
        if pose is not None:
            # texels 4, 5: picture offset per view unit along the view's right and up; texel 6: anchor; texel 7: yaw, pitch (radians)
            matrix, anchor, yaw, pitch = pose; numbers = _words([[matrix[0, 0], matrix[0, 1]], [matrix[1, 0], matrix[1, 1]], [anchor[0], anchor[1]], [yaw, pitch]], *FIT_RANGE)
            out[GRID, 4:8, 0] = numbers[:, 0] >> 8; out[GRID, 4:8, 1] = numbers[:, 0] & 255; out[GRID, 4:8, 2] = numbers[:, 1] >> 8; out[GRID, 4:8, 3] = numbers[:, 1] & 255
    return out.tobytes()


def sliders(effect):
    """Slider values of a reshape effect as 12 numbers in -1..1.4 (preset values first, the effect's own on top)."""
    values = dict(RESHAPE_PRESETS.get(effect.get('name'), {}))
    for key, _, _, low, high in SLIDERS:
        if key in effect:
            try: values[key] = min(high, max(low, float(effect[key])))
            except (TypeError, ValueError): pass
    return [float(values.get(key, 0)) / 100 for key in SLIDER_KEYS]


# ---- The reference: the shader's exact arithmetic in numpy. Used for stills, tests and to check the shaders. ----
EYE_L = (.343, .378); EYE_R = (.657, .378); NOSE = (.5, .53); MOUTH = (.5, .695)


def _fall(q, centre, radius):
    t = (q - np.asarray(centre, np.float32)) / np.asarray(radius, np.float32); d = (t * t).sum(-1)
    return np.where(d < 1, (1 - d) ** 2, 0.)[..., None]


def _gain(a): return a / (1 + a) * .9 if a > 0 else a * .7


def shift(q, s):
    """Where on the chart the reshaped picture takes its colour from, minus q (the shader's faceShift)."""
    face_width, jaw, chin, forehead, spacing, left, right, nose, mouth_w, mouth_h, twist, head = s; d = np.zeros_like(q)
    d -= (q - EYE_L) * _gain(left) * _fall(q, EYE_L, (.13, .105)); d -= (q - EYE_R) * _gain(right) * _fall(q, EYE_R, (.13, .105))
    d -= (q - NOSE) * _gain(nose) * _fall(q, NOSE, (.15, .17))
    fall = _fall(q, MOUTH, (.21, .125)); d[..., 0:1] -= (q[..., 0:1] - MOUTH[0]) * _gain(mouth_w) * fall; d[..., 1:2] -= (q[..., 1:2] - MOUTH[1]) * _gain(mouth_h) * fall
    d[..., 0:1] -= (q[..., 0:1] - .5) * face_width * .35 * _fall(q, (.5, .52), (.85, .9))
    d[..., 0:1] -= (q[..., 0:1] - .5) * jaw * .45 * _fall(q, (.5, .88), (.75, .38))
    d[..., 1:2] -= chin * .08 * _fall(q, (.5, .97), (.5, .34)); d[..., 1:2] += forehead * .07 * _fall(q, (.5, .08), (.6, .32))
    d[..., 0:1] += spacing * .05 * (_fall(q, EYE_L, (.17, .13)) - _fall(q, EYE_R, (.17, .13)))
    d -= (q - (.5, .5)) * _gain(head) * .8 * _fall(q, (.5, .5), (1.25, 1.35))
    angle = twist * 1.3 * _fall(q, NOSE, (.6, .66))[..., 0]; c, sn = np.cos(angle), np.sin(angle); r = q - NOSE
    d += np.stack([c * r[..., 0] - sn * r[..., 1], sn * r[..., 0] + c * r[..., 1]], -1) - r
    return d


def _forward(q, table, fit):
    """Chart position -> picture position and its two partial derivatives (the shader's faceForward)."""
    f = (q + MARGIN) / (1 + 2 * MARGIN) * GRID - .5; outside = (f < 0).any(-1) | (f > GRID - 1).any(-1)
    i = np.clip(np.floor(f), 0, GRID - 2).astype(np.intp); w = np.clip(f - i, 0, 1); ix, iy = i[..., 0], i[..., 1]; wx, wy = w[..., 0:1], w[..., 1:2]
    s00, s10, s01, s11 = table[iy, ix], table[iy, ix + 1], table[iy + 1, ix], table[iy + 1, ix + 1]; k = GRID / (1 + 2 * MARGIN)
    p = (s00 * (1 - wx) + s10 * wx) * (1 - wy) + (s01 * (1 - wx) + s11 * wx) * wy
    du = ((s10 - s00) * (1 - wy) + (s11 - s01) * wy) * k; dv = ((s01 - s00) * (1 - wx) + (s11 - s10) * wx) * k
    rigid = q @ fit[:2] + fit[2]; o = outside[..., None]
    return np.where(o, rigid, p), np.where(o, fit[0], du), np.where(o, fit[1], dv)


def inverse(p, table, fit):
    """Picture position -> chart position (the shader's faceInverse: rigid guess, then four Newton steps)."""
    m = fit[:2]; det = m[0, 0] * m[1, 1] - m[0, 1] * m[1, 0]; r = p - fit[2]
    q = np.stack([m[1, 1] * r[..., 0] - m[1, 0] * r[..., 1], -m[0, 1] * r[..., 0] + m[0, 0] * r[..., 1]], -1) / det
    near = ((q > -MARGIN) & (q < 1 + MARGIN)).all(-1)[..., None]
    for _ in range(6):
        s, du, dv = _forward(q, table, fit); e = p - s; d = du[..., 0] * dv[..., 1] - dv[..., 0] * du[..., 1]; d = np.where(np.abs(d) < 1e-9, 1e-9, d)
        step = np.stack([dv[..., 1] * e[..., 0] - dv[..., 0] * e[..., 1], -du[..., 1] * e[..., 0] + du[..., 0] * e[..., 1]], -1) / d[..., None]
        q = np.where(near, q + np.clip(step, -.25, .25), q)
    return q


def certainty(p, q, table, fit):
    """1 where the chart position really lands on this picture position, 0 where the search did not settle."""
    miss = p - _forward(q, table, fit)[0]; size = math.sqrt(abs(float(fit[0, 0] * fit[1, 1] - fit[0, 1] * fit[1, 0]))) + 1e-6
    return np.clip(2 - np.sqrt((miss * miss).sum(-1)) / (size * .03), 0, 1)[..., None]


def _model_over(p, points, size, effect):
    """The nearest rendered view of a 3D model laid over picture positions p: premultiplied RGBA 0..1, or None."""
    pose = head_pose(points, size) if size else None
    if pose is None: return None
    matrix, anchor, yaw, pitch = pose; sheet, (columns, rows, half, centre) = artwork(effect); columns = int(columns); rows = int(rows)
    v = (p - anchor.astype(np.float32)) @ np.linalg.inv(matrix).T.astype(np.float32); uv = np.stack([v[..., 0] / (2 * half) + .5, .5 - (v[..., 1] - centre) / (2 * half)], -1)
    inside = ((uv > 0) & (uv < 1)).all(-1); step = np.radians(VIEW_STEP); cell = sheet.width() // columns
    i = int(np.clip(round(yaw / step + (columns - 1) / 2), 0, columns - 1)); j = int(np.clip(round(pitch / step + (rows - 1) / 2), 0, rows - 1))
    view = np.frombuffer(sheet.constBits(), np.uint8).reshape(sheet.height(), sheet.bytesPerLine())[j * cell:(j + 1) * cell, i * cell * 4:(i + 1) * cell * 4].reshape(cell, cell, 4).astype(np.float32)
    x = np.clip(uv[..., 0] * cell - .5, 0, cell - 1); y = np.clip(uv[..., 1] * cell - .5, 0, cell - 1); x0 = np.floor(x).astype(np.intp); y0 = np.floor(y).astype(np.intp)
    x1 = np.minimum(x0 + 1, cell - 1); y1 = np.minimum(y0 + 1, cell - 1); fx = (x - x0)[..., None]; fy = (y - y0)[..., None]
    return ((view[y0, x0] * (1 - fx) + view[y0, x1] * fx) * (1 - fy) + (view[y1, x0] * (1 - fx) + view[y1, x1] * fx) * fy) / 255 * inside[..., None]


def reference(pixels, points, effect, art=None, size=None):
    """pixels: (H,W,4) uint8 premultiplied RGBA of the clip's cropped picture. Returns the filtered picture the same way."""
    mapped = face_map(points)
    if mapped is None: return pixels
    table, fit = mapped; table = table.astype(np.float32); fit = fit.astype(np.float32); h, w = pixels.shape[:2]
    p = np.stack(np.meshgrid((np.arange(w, dtype=np.float32) + .5) / w, (np.arange(h, dtype=np.float32) + .5) / h), -1); q = inverse(p, table, fit)
    sure = certainty(p, q, table, fit); amount = float(effect.get('mix', 100)) / 100; d = shift(q, sliders(effect)).astype(np.float32) * amount * sure
    source = p + (_forward(q + d, table, fit)[0] - _forward(q, table, fit)[0])
    x = np.clip(source[..., 0] * w - .5, 0, w - 1); y = np.clip(source[..., 1] * h - .5, 0, h - 1); x0 = np.floor(x).astype(np.intp); y0 = np.floor(y).astype(np.intp)
    x1 = np.minimum(x0 + 1, w - 1); y1 = np.minimum(y0 + 1, h - 1); fx = (x - x0)[..., None]; fy = (y - y0)[..., None]; img = pixels.astype(np.float32)
    out = (img[y0, x0] * (1 - fx) + img[y0, x1] * fx) * (1 - fy) + (img[y1, x0] * (1 - fx) + img[y1, x1] * fx) * fy
    if effect.get('name') in MODELS:
        over = _model_over(p, points, size, effect)
        if over is not None: over = over * descriptor(effect)['f4'][2]; out[..., :3] = out[..., :3] * (1 - over[..., 3:4]) + over[..., :3] * out[..., 3:4]
    elif art is not None:
        picture, rect = art; ah, aw = picture.shape[:2]; a = (q - rect[:2]) / (np.asarray(rect[2:]) - rect[:2]); inside = ((a >= 0) & (a <= 1)).all(-1)
        ax = np.clip(a[..., 0] * aw - .5, 0, aw - 1); ay = np.clip(a[..., 1] * ah - .5, 0, ah - 1); bx = np.floor(ax).astype(np.intp); by = np.floor(ay).astype(np.intp)
        cx = np.minimum(bx + 1, aw - 1); cy = np.minimum(by + 1, ah - 1); gx = (ax - bx)[..., None]; gy = (ay - by)[..., None]; pic = picture.astype(np.float32)
        over = ((pic[by, bx] * (1 - gx) + pic[by, cx] * gx) * (1 - gy) + (pic[cy, bx] * (1 - gx) + pic[cy, cx] * gx) * gy) / 255 * inside[..., None] * sure * descriptor(effect)['f4'][2]
        alpha = out[..., 3:4] / 255; blend = ART[effect['name']][1] if effect.get('name') in ART else 0
        if blend == 0: out[..., :3] = out[..., :3] * (1 - over[..., 3:4]) + over[..., :3] * 255 * alpha
        elif blend == 1: out[..., :3] = out[..., :3] * (1 - over[..., 3:4]) + out[..., :3] * over[..., :3]
        else: out[..., :3] = np.minimum(out[..., :3] + over[..., :3] * 255 * alpha, out[..., 3:4])
    return np.clip(out + .5, 0, 255).astype(np.uint8)


# ---- Artwork: drawn once on the flat face chart, laid onto the face by the shader. ----
ART_SIZE = 1024
FACE = (0., 0., 1., 1.); WIDE = (-.7, -1.1, 1.7, 1.5)             # chart rectangles the artwork canvas covers
LIPS_OUT = (61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146)
LIPS_IN = (78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95)


def _path(indices, grow=1., shift=(0., 0.)):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath, QPolygonF
    uv = canonical()['uv'][list(indices)]; centre = uv.mean(0); uv = centre + (uv - centre) * grow + shift
    path = QPainterPath(); path.addPolygon(QPolygonF([QPointF(float(x), float(y)) for x, y in uv])); path.closeSubpath(); return path


def _pen(colour, width, alpha=1.):
    from PySide6.QtGui import QColor, QPen
    from PySide6.QtCore import Qt
    c = QColor(colour); c.setAlphaF(alpha); return QPen(c, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)


def _soft(painter, path, colour, alpha, spread, steps=6):
    """Fill with a soft edge: the shape, plus ever wider, ever fainter outlines."""
    from PySide6.QtGui import QColor
    from PySide6.QtCore import Qt
    c = QColor(colour); c.setAlphaF(alpha); painter.setPen(Qt.NoPen); painter.setBrush(c); painter.drawPath(path); painter.setBrush(Qt.NoBrush)
    for n in range(1, steps + 1):
        painter.setPen(_pen(colour, spread * n / steps * 2, alpha * (1 - n / (steps + 1)) / steps * 1.6)); painter.drawPath(path)
    painter.setPen(Qt.NoPen)


def _glow(painter, x, y, rx, ry, colour, alpha):
    from PySide6.QtGui import QColor, QRadialGradient, QBrush
    from PySide6.QtCore import Qt, QPointF
    painter.save(); painter.translate(x, y); painter.scale(rx, ry); g = QRadialGradient(QPointF(0, 0), 1); a = QColor(colour); a.setAlphaF(alpha); b = QColor(colour); b.setAlphaF(0)
    m = QColor(colour); m.setAlphaF(alpha * .55); g.setColorAt(0, a); g.setColorAt(.55, m); g.setColorAt(1, b); painter.setPen(Qt.NoPen); painter.setBrush(QBrush(g)); painter.drawEllipse(QPointF(0, 0), 1, 1); painter.restore()










def _lips(p, c): _soft(p, _path(LIPS_OUT, .98).subtracted(_path(LIPS_IN, 1.)), c['color'], .7, .004, 4)


def _blush(p, c):
    for x in (.24, .76): _glow(p, x, .585, .13, .09, c['color'], .55)




















def _pixel_glasses(p, c):
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor
    u = .0345; p.setPen(Qt.NoPen)
    def block(x, y, w=1, h=1): p.drawRect(QRectF(.5 + x * u, .378 + y * u * .95, w * u + .0006, h * u * .95 + .0006))
    p.setBrush(QColor(c['color'])); block(-14, -2, 28, 1)                  # top bar, ear to ear
    for x0 in (1, -11): block(x0, -1, 10, 2); block(x0 + 1, 1, 8, 1); block(x0 + 2, 2, 6, 1)
    p.setBrush(QColor('#ffffff'))
    for x0 in (1, -11): block(x0 + 1, -1); block(x0 + 2, 0); block(x0 + 3, -1); block(x0 + 4, 0)










# name: chart rectangle, blend (0 normal, 1 multiply, 2 add), default opacity %, colours, painter, description
ART = {
    'Lipstick': (FACE, 1, 85, [('color', 'Lip colour', '#c2184a')], _lips, 'Colours the lips. Follows the mouth as it moves.'),
    'Blush': (FACE, 0, 60, [('color', 'Blush colour', '#ff6f91')], _blush, 'Soft colour on both cheeks.'),
    'Pixel Glasses': (WIDE, 0, 100, [('color', 'Glasses colour', '#0b0b0d')], _pixel_glasses, 'The "deal with it" pixel sunglasses, attached to the eyes.'),
}
ART['AR Pixel Glasses'] = ART['Pixel Glasses']          # the name older projects saved
# Real 3D models: rendered once from every head angle (scripts/build_face_model.py, Blender) into one sheet of views.
# The shader picks the views for the head's yaw and pitch and places them with the head's position, size and roll.
# file, columns (yaw), rows (pitch), half-size and centre height of each view in centimetres, opacity, description
MODELS = {
    'Gold Crown': ('crown.png', 29, 11, 13.0, 13.5, 100, 'A 3D gold crown that sits on the head and turns with it.'),
    'Aviator Sunglasses': ('aviators.png', 29, 11, 11.5, 2.5, 100, '3D aviator sunglasses on the nose; the arms disappear behind the head.'),
}
RESHAPE_NAMES = tuple(RESHAPE_PRESETS)
RESHAPE_TEXT = {'Big Eyes': 'Enlarges both eyes.', 'Big Nose': 'Enlarges the nose.', 'Big Lips': 'Makes the mouth wider and fuller.', 'Face Twist': 'Swirls the face around the nose.',
                'Slim Face': 'Narrows the face and jaw.', 'Tiny Face': 'Shrinks the eyes, nose and mouth towards the middle.', 'Alien': 'Huge eyes, tiny mouth and a pointed chin.',
                'Big Head': 'Enlarges the whole head.', 'Custom Face': 'Every face slider at zero: shape the face yourself.'}
NAMES = RESHAPE_NAMES + tuple(ART) + tuple(MODELS)
DESCRIPTIONS = {'Face Swap': 'Replaces the face with the face from a photo you choose. Prepared once per clip.', **RESHAPE_TEXT, **{name: entry[5] for name, entry in ART.items()}, **{name: entry[6] for name, entry in MODELS.items()}}
SWAP = 'Face Swap'                 # its own module (face_swap.py), drawn by the same pass
LIBRARY = (SWAP, 'Custom Face', 'Big Eyes', 'Big Nose', 'Big Lips', 'Slim Face', 'Tiny Face', 'Big Head', 'Alien', 'Face Twist', 'Lipstick', 'Blush', 'Pixel Glasses', 'Aviator Sunglasses', 'Gold Crown')


def colours(effect):
    from PySide6.QtGui import QColor
    out = {}
    for key, _, default in (ART[effect['name']][3] if effect.get('name') in ART else []):
        colour = QColor(str(effect.get(key, default))); out[key] = colour.name() if colour.isValid() else default
    return out


@lru_cache(maxsize=24)
def _artwork(name, chosen):
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtCore import Qt
    rect, _, _, _, paint, _ = ART[name]; image = QImage(ART_SIZE, ART_SIZE, QImage.Format_RGBA8888_Premultiplied); image.fill(Qt.transparent)
    painter = QPainter(image); painter.setRenderHint(QPainter.Antialiasing); painter.scale(ART_SIZE / (rect[2] - rect[0]), ART_SIZE / (rect[3] - rect[1])); painter.translate(-rect[0], -rect[1])
    paint(painter, dict(chosen)); painter.end(); return image


def model_file(name):
    from .icons import resource_path
    return resource_path('assets', 'face_filters', 'models', MODELS[name][0])


@lru_cache(maxsize=2)
def _model_sheet(path, modified):
    from PySide6.QtGui import QImage
    image = QImage(path)
    if image.isNull(): raise OSError('Face filter model could not be read: ' + path)
    return image.convertToFormat(QImage.Format_RGBA8888_Premultiplied)


def artwork(effect):
    """(QImage premultiplied RGBA, chart rectangle) for an artwork filter, (view sheet, layout) for a 3D model, or None."""
    name = effect.get('name')
    if name in MODELS:
        path = model_file(name); return _model_sheet(str(path), path.stat().st_mtime_ns), _layout(name)
    return (_artwork(name, tuple(sorted(colours(effect).items()))), ART[name][0]) if name in ART else None


def _layout(name): entry = MODELS[name]; return (float(entry[1]), float(entry[2]), entry[3] / VIEW_UNIT, entry[4] / VIEW_UNIT)


def artwork_pixels(effect):
    art = artwork(effect)
    if not art or effect.get('name') in MODELS: return None
    image, rect = art; return np.frombuffer(image.constBits(), np.uint8).reshape(ART_SIZE, image.bytesPerLine())[:, :ART_SIZE * 4].reshape(ART_SIZE, ART_SIZE, 4).copy(), rect


SECTIONS = ('Face', 'Eyes', 'Nose', 'Mouth')


def shown_sliders(effect):
    """The sliders a reshape filter shows: the ones its preset uses, plus any the clip has moved. Custom Face shows all."""
    name = effect.get('name'); preset = RESHAPE_PRESETS.get(name)
    if preset is None: return ()
    if not preset: return SLIDER_KEYS
    return tuple(key for key, value in zip(SLIDER_KEYS, sliders(effect)) if key in preset or abs(value) > 1e-6)


def default_effect(name):
    if name not in NAMES: raise ValueError(name)
    effect = dict(name=name, enabled=True, mix=100)
    if name in RESHAPE_PRESETS: effect.update({key: float(RESHAPE_PRESETS[name].get(key, 0)) for key in SLIDER_KEYS})
    if name in ART: effect.update(opacity=ART[name][2], **{key: default for key, _, default in ART[name][3]})
    if name in MODELS: effect.update(opacity=MODELS[name][5])
    return effect


def active(item): return [e for e in item.effects if e.get('name') in NAMES and e.get('enabled', True)]


def on_card(item):
    """Everything on this clip that the face pass draws: tracked filters and Face Swap."""
    return [e for e in item.effects if (e.get('name') in NAMES or e.get('name') == SWAP) and e.get('enabled', True)]


def descriptor(effect, item=None):
    """What the shader needs besides the face map: f0-f2 sliders, f3 artwork rectangle, f4 amount/art/opacity/blend."""
    name = effect['name']; s = sliders(effect) if name in RESHAPE_PRESETS else [0.] * 12; art = ART.get(name)
    if name in MODELS: art = (_layout(name), 3, MODELS[name][5])          # blend 3: views of a 3D model, placed by the head pose
    def number(key, default):
        try: return min(100., max(0., float(effect.get(key, default)))) / 100
        except (TypeError, ValueError): return default / 100
    return dict(shader='../shaders/face.frag.qsb', f0=s[0:4], f1=s[4:8], f2=s[8:12], f3=list(art[0]) if art else [0., 0., 1., 1.],
                f4=[number('mix', 100), 1. if art else 0., number('opacity', art[2] if art else 100), float(art[1]) if art else 0.],
                flip_x=bool(item and item.transform.flip_horizontal), flip_y=bool(item and item.transform.flip_vertical))


# ---- Tracking data ----
def fingerprint(media):
    path = Path(media.path).resolve(); stat = path.stat(); return [os.path.normcase(str(path)), stat.st_size, stat.st_mtime_ns]


def box_of(effect):
    box = effect.get('guide')
    if isinstance(box, (list, tuple)) and len(box) == 4:
        try: return [round(min(1., max(0., float(v))), 4) for v in box]
        except (TypeError, ValueError): pass
    return None


def guide_of(item):
    """The face box the user drew on this clip (x, y, width, height in the cropped picture), or None."""
    for effect in item.effects:
        box = box_of(effect) if effect.get('name') in NAMES else None
        if box: return box
    return None


def usable(analysis, media, item):
    try:
        return (analysis.get('version') == 2 and analysis['frames'] > 0 and analysis['source'] == fingerprint(media) and analysis['crop'] == vars(item.crop.clamped())
                and analysis.get('guide') == guide_of(item) and (media.kind == 'image' or (item.in_point >= analysis['source_start'] - 1e-3 and item.in_point + item.source_duration <= analysis['source_end'] + 1e-3))
                and (Path(analysis['root']) / 'mesh.npy').is_file())
    except (KeyError, OSError, TypeError, AttributeError, ValueError): return False


_tracked_memo = {}; _wanted = set(); tracking_request = None       # tracking_request(item_id) is set by the window


def tracked_now(item, media):
    """tracked() for the viewer, which asks on every frame: the file checks are repeated at most twice a second."""
    import time
    if media is None: return None
    key = item.id; stamp = (media.path, tuple(vars(item.crop).values()), round(item.in_point, 4), round(item.duration, 4), round(item.speed, 5), json.dumps([e.get('analysis', {}).get('root') for e in active(item)]), json.dumps(guide_of(item)))
    held = _tracked_memo.get(key); now = time.monotonic()
    if held and held[0] == stamp and now - held[1] < .5: return held[2]
    try: result = tracked(item, media)
    except OSError: result = None
    if len(_tracked_memo) > 512: _tracked_memo.clear()
    _tracked_memo[key] = (stamp, now, result); return result


def ask_for_tracking(item_id):
    if tracking_request and item_id not in _wanted: _wanted.add(item_id); tracking_request(item_id)


def tracked(item, media):
    """The usable tracking record of this clip's face filters, or None while it still has to be tracked."""
    for effect in active(item):
        analysis = effect.get('analysis')
        if isinstance(analysis, dict) and usable(analysis, media, item): return analysis
    return None


@lru_cache(maxsize=6)
def _mesh_file(path, size, modified):
    data = np.load(path, allow_pickle=False)
    if data.ndim != 3 or data.shape[1:] != (478, 3): raise ValueError('Invalid face tracking data')
    return data.astype(np.float32, copy=False)


def frame_number(analysis, source_time):
    return max(0, min(analysis['frames'] - 1, math.floor(source_time * analysis['fps'] + 1e-4) - analysis.get('first', 0)))


def points_at(analysis, source_time):
    path = Path(analysis['root']) / 'mesh.npy'; stat = path.stat(); mesh = _mesh_file(str(path), stat.st_size, stat.st_mtime_ns)
    return mesh[min(len(mesh) - 1, frame_number(analysis, source_time))]


@lru_cache(maxsize=256)
def _map_image(root, index, size, modified, picture):
    from PySide6.QtGui import QImage
    mesh = _mesh_file(str(Path(root) / 'mesh.npy'), size, modified); data = map_bytes(mesh[min(len(mesh) - 1, index)], picture)
    return QImage(data, MAP_SIZE[0], MAP_SIZE[1], MAP_SIZE[0] * 4, QImage.Format_RGBA8888_Premultiplied).copy()


def map_image(analysis, source_time):
    """The face map texture for one source time. The same QImage object comes back for the same frame."""
    stat = (Path(analysis['root']) / 'mesh.npy').stat(); return _map_image(str(analysis['root']), frame_number(analysis, source_time), stat.st_size, stat.st_mtime_ns, tuple(analysis.get('size') or ()) or None)


def write_export_track(analysis, source_times, path):
    """One face map per output frame, back to back, for the exporter."""
    with open(path, 'wb') as handle:
        for moment in source_times: handle.write(map_bytes(points_at(analysis, moment), analysis.get('size')))
    return str(path)


def artwork_file(effect, directory):
    """The artwork as a PNG for the exporter ('' for reshape filters)."""
    if effect.get('name') in MODELS: return str(model_file(effect['name']))
    art = artwork(effect)
    if not art: return ''
    import hashlib
    key = hashlib.sha1(json.dumps([effect['name'], sorted(colours(effect).items())]).encode()).hexdigest()[:16]; target = Path(directory) / f'face-art-{key}.png'
    if not target.is_file() and not art[0].save(str(target), 'PNG'): raise OSError('Face filter artwork could not be written')
    return str(target)


def apply_reference(image, item, media, source_time):
    """Processor fallback for single stills and the compatibility renderer only: the shader's arithmetic in numpy."""
    from PySide6.QtGui import QImage
    effects = active(item); analysis = tracked(item, media) if effects else None
    if not analysis or image.isNull(): return image
    result = image.convertToFormat(QImage.Format_RGBA8888_Premultiplied); w, h = result.width(), result.height(); points = points_at(analysis, source_time)
    pixels = np.frombuffer(result.constBits(), np.uint8).reshape(h, result.bytesPerLine())[:, :w * 4].reshape(h, w, 4).copy()
    for effect in effects: pixels = reference(pixels, points, effect, artwork_pixels(effect), analysis.get('size'))
    return QImage(pixels.tobytes(), w, h, w * 4, QImage.Format_RGBA8888_Premultiplied).copy()
