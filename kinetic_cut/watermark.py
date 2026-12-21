"""Roaming Watermark: one small text that changes place every few seconds.

The places are stored in the graphic's own data as ``spots`` (source time of the
clip plus a normalized centre), so preview, export and split clips all read the
same answer. Only planning needs the rest of the timeline. There is no movement
between places: the text holds still and then appears somewhere else, on a cut
when one is close to the chosen moment.
"""
import copy
import math
import random

NAME = 'Roaming Watermark'
OPACITY = 45.
SHORTEST_STAY = 2.          # Seconds; closer cuts would look like flicker.
MOST_SPOTS = 400
EVERY = 8.                  # Seconds between moves, unless the owner sets another.
REMEMBERED = ('text', 'font', 'font_size', 'color', 'shadow_enabled')
DEFAULTS = dict(text='@yourname', font='Segoe UI', font_size=36., color='#ffffff',
                shadow_enabled=True, every=EVERY, seed=1, spots=[])
# Parts of a 9:16 frame covered by the apps' own buttons and text (x, y, w, h).
APP_AREAS = ((0., 0., 1., .075), (.83, .44, .17, .56), (0., .8, 1., .2))


def is_watermark(item):
    return bool(item) and item.role == 'graphic' and item.graphic_type == NAME


def source_time(item, elapsed):
    return item.in_point + elapsed * item.speed


def timeline_time(item, time):
    return item.start + (time - item.in_point) / max(1e-6, item.speed)


def spots(item):
    rows = item.graphic_data.get('spots')
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def spot_at(item, elapsed):
    """The stored place in force at a clip-local time, or None."""
    rows = sorted(spots(item), key=lambda r: float(r.get('time', 0)))
    now = source_time(item, elapsed) + 1e-4
    return next((r for r in reversed(rows) if float(r.get('time', 0)) <= now), rows[0] if rows else None)


def visible_spots(item):
    """(timeline start, spot) for each place this clip actually shows, in order."""
    rows = sorted(spots(item), key=lambda r: float(r.get('time', 0)))
    result = []
    for n, row in enumerate(rows):
        begin = item.start if n == 0 else max(item.start, timeline_time(item, row['time']))
        end = timeline_time(item, rows[n + 1]['time']) if n + 1 < len(rows) else math.inf
        if end > item.start + 1e-4 and begin < item.start + item.duration - 1e-4:
            result.append((begin, row))
    return result


def placed(item, elapsed):
    """The item with its transform at the current place; the original is untouched."""
    spot = spot_at(item, elapsed) if is_watermark(item) else None
    if spot is None:
        return item
    result = copy.copy(item)
    result.transform = copy.copy(item.transform)
    result.transform.x, result.transform.y = float(spot['x']), float(spot['y'])
    return result


class Handle:
    """Reads and writes one place like a transform, for viewer drags and number boxes."""
    def __init__(self, spot):
        object.__setattr__(self, 'spot', spot)

    def __getattr__(self, name):
        return float(self.spot[name])

    def __setattr__(self, name, value):
        self.spot[name] = round(float(value), 5)


def position(project, item):
    """Where x/y edits made at the playhead belong."""
    if is_watermark(item):
        spot = spot_at(item, min(max(0., project.playhead - item.start), item.duration))
        if spot is not None:
            return Handle(spot)
    return item.transform


def jump_times(item):
    """Clip-local times at which the text changes place."""
    return [begin - item.start for begin, _ in visible_spots(item)[1:]]


def _pictures(project):
    media = {m.id: m for m in project.media}
    for item in project.timeline:
        source = media.get(item.media_id)
        if (item.track in project.video_tracks and item.role not in ('title', 'graphic', 'background') and not item.muted
                and source and source.kind in ('video', 'image')
                and project.track_states.get(item.track, {}).get('visible', True)):
            yield item, source


def _box(project, item, source):
    """Normalized rectangle a picture clip covers."""
    W, H = project.settings.width, project.settings.height
    sw, sh = source.width or W, source.height or H
    base = max(W / sw, H / sh)
    w = sw * item.crop.width * base * item.transform.scale / W
    h = sh * item.crop.height * base * item.transform.effective_scale_y / H
    return item.transform.x - w / 2, item.transform.y - h / 2, w, h


def cuts(project):
    """Timeline times where the picture really changes, on whole frames."""
    fps = max(1., project.settings.fps)
    frames = set()
    for item, source in _pictures(project):
        _, _, w, h = _box(project, item, source)
        if w * h >= .15:                      # A logo starting or ending is not a cut.
            frames.add(round(item.start * fps))
    return [f / fps for f in sorted(frames)]


def _overlap(a, b):
    return max(0., min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(0., min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))


def _font(data):
    from PySide6.QtGui import QFont
    font = QFont(data.get('font', 'Segoe UI'))
    font.setPixelSize(max(1, round(float(data.get('font_size', 36.)))))
    font.setWeight(QFont.DemiBold)
    return font


def _size(data):
    """Pixel width and height of the text; a plain estimate without a running app."""
    from PySide6.QtGui import QFontMetricsF, QGuiApplication
    text = str(data.get('text', ''))
    if QGuiApplication.instance() is None:
        size = float(data.get('font_size', 36.))
        return max(1, len(text)) * size * .6, size * 1.4
    metrics = QFontMetricsF(_font(data))
    return max(1., metrics.horizontalAdvance(text)), metrics.height()


def _choose(project, item, begin, end, previous, rng):
    """A quiet place for one stretch. Faces are assumed near the middle of each picture."""
    data = item.graphic_data
    W, H = project.settings.width, project.settings.height
    w, h = _size(data)
    w, h = min(.9, w * item.transform.scale / W), h * item.transform.effective_scale_y / H
    hard, soft = [], []
    if H > W:
        hard += [(area, 12.) for area in APP_AREAS]
    for clip, source in _pictures(project):
        if clip.start < end and clip.start + clip.duration > begin:
            x, y, bw, bh = _box(project, clip, source)
            if bw * bh < .15:
                hard.append(((x - .01, y - .01, bw + .02, bh + .02), 10.))
            else:
                soft.append(((x + bw * .27, y + bh * .08, bw * .46, bh * .8), 3.))
    for title in project.timeline:
        if title.role == 'title' and title.start < end and title.start + title.duration > begin:
            hard.append(((.1, title.title_style.position_y - .07, .8, .14), 8.))
    lines = {}
    for caption in project.captions:
        if caption.start < end and caption.end > begin:
            style = project.caption_style(caption)
            lines[(round(style.position_y, 2), style.size)] = style
    for style in lines.values():
        tall = style.size * 2.6 * style.zoom_y / H
        hard.append(((.1, style.position_y - tall / 2, .8, tall), 8.))
    edge_x, edge_y = w / 2 + .045, h / 2 + .03
    best = None
    for side in (0, 1):
        for step in range(25):
            x = edge_x if side == 0 else 1 - edge_x
            x += rng.uniform(0, .05) * (1 if side == 0 else -1)
            y = edge_y + (1 - 2 * edge_y) * step / 24
            rect = (x - w / 2, y - h / 2, w, h)
            # A share of the text's own area, so any real overlap counts.
            cost = sum(weight * min(1., 4 * _overlap(rect, area) / (w * h)) for area, weight in hard)
            cost += max((weight * _overlap(rect, area) / (w * h) for area, weight in soft), default=0.)
            for n, (px, py) in enumerate(reversed(previous)):
                if math.hypot((x - px) * W / H, y - py) < .2:
                    cost += 6. if n == 0 else 3.
                if abs(y - py) < .22:         # Not three times along the same edge.
                    cost += 2.
            if previous and (previous[-1][0] < .5) == (side == 0):
                cost += .8
            cost += rng.uniform(0, 2.2)
            if best is None or cost < best[0]:
                best = (cost, x, y)
    return round(best[1], 4), round(best[2], 4)


def _every(item):
    """Seconds between moves."""
    try:
        return min(600., max(SHORTEST_STAY, float(item.graphic_data.get('every', EVERY))))
    except (TypeError, ValueError):
        return EVERY


def _seed(item):
    try:
        return int(item.graphic_data.get('seed', 1))
    except (TypeError, ValueError):
        return 1


def _key(item):
    """What the stored places were planned for; a change means planning again."""
    return [_seed(item), _every(item)]


def _reach(item):
    """How far a move may shift to land on a cut."""
    return _every(item) * .35


def _moments(project, item, begin, end, rng):
    """Times inside (begin, end) at which the text moves: on a nearby cut when there is one."""
    fps = max(1., project.settings.fps)
    count = min(MOST_SPOTS, max(1, round((end - begin) / _every(item))))
    step = (end - begin) / count
    edge = min(SHORTEST_STAY, step / 2)
    available = [t for t in cuts(project) if begin + edge <= t <= end - edge]
    times = []
    for n in range(1, count):
        wanted = begin + step * (n + rng.uniform(-.2, .2))
        near = [t for t in available if abs(t - wanted) <= _reach(item)]
        moment = min(near, key=lambda t: abs(t - wanted)) if near else round(wanted * fps) / fps
        if begin + edge <= moment <= end - edge and (not times or moment - times[-1] >= edge):
            times.append(moment)
    return times


def _rows(project, item, starts, end, used, rng):
    rows = []
    for n, begin in enumerate(starts):
        finish = starts[n + 1] if n + 1 < len(starts) else end
        x, y = _choose(project, item, begin, finish, used[-3:], rng)
        used.append((x, y))
        rows.append(dict(time=round(source_time(item, begin - item.start), 6), x=x, y=y))
    return rows


def plan(project, item):
    """Choose new places for the whole clip."""
    rng = random.Random(_seed(item) * 7919 + round(_every(item) * 10))
    end = item.start + item.duration
    starts = [item.start, *_moments(project, item, item.start, end, rng)]
    item.graphic_data['spots'] = _rows(project, item, starts, end, [], rng)
    item.graphic_data['planned'] = _key(item)


def _extend(project, item):
    """A clip made longer keeps its places and gets more for the new part."""
    rows = sorted(spots(item), key=lambda r: float(r.get('time', 0)))
    last = timeline_time(item, float(rows[-1].get('time', 0)))
    end = item.start + item.duration
    if end - last <= _every(item) * 1.6 or len(rows) >= MOST_SPOTS:
        return False
    rng = random.Random(_seed(item) * 7919 + len(rows))
    times = _moments(project, item, last, end, rng)
    if not times:
        return False
    used = [(float(r['x']), float(r['y'])) for r in rows[-3:]]
    item.graphic_data['spots'] = rows + _rows(project, item, times, end, used, rng)
    return True


def sync(project):
    """After any edit: plan when the settings changed, add places to a longer clip, pull moves onto cuts now close."""
    marks = [i for i in project.timeline if is_watermark(i)]
    if not marks:
        return False
    changed = False
    available = None
    frame = 1 / max(1., project.settings.fps)
    for item in marks:
        if project.track_states.get(item.track, {}).get('locked'):
            continue
        if item.graphic_data.get('planned') != _key(item) or not spots(item):
            plan(project, item)
            changed = True
            continue
        changed = _extend(project, item) or changed
        if available is None:
            available = cuts(project)
        shown = visible_spots(item)[1:]
        taken = {round(begin, 4) for begin, _ in shown if any(abs(begin - t) < frame / 2 for t in available)}
        for begin, row in shown:
            if round(begin, 4) in taken:
                continue
            free = [t for t in available if item.start < t < item.start + item.duration
                    and round(t, 4) not in taken and abs(t - begin) <= _reach(item)]
            if not free:
                continue
            nearest = min(free, key=lambda t: abs(t - begin))
            taken.add(round(nearest, 4))
            row['time'] = round(source_time(item, nearest - item.start), 6)
            changed = True
    if changed:
        project.touch()
    return changed


def cover(project, item):
    """Span the rest of the video, so one clip marks all of it."""
    others = [i for i in project.timeline if i is not item and not is_watermark(i)]
    end = max([i.start + i.duration for i in others] + [c.end for c in project.captions] + [0.])
    if end <= 0:
        return False
    item.start, item.duration, item.in_point = 0., end, 0.
    item.graphic_data['planned'] = None
    return True


def free_track(project, item_start, item_end, wanted=''):
    """The wanted lane if it is empty there, else the top empty lane, else ''."""
    def empty(track):
        return not project.track_states.get(track, {}).get('locked') and not any(
            i.track == track and i.start < item_end and i.start + i.duration > item_start for i in project.timeline)
    if wanted in project.video_tracks and empty(wanted):
        return wanted
    top = project.video_tracks[-1] if project.video_tracks else ''
    return top if top and empty(top) else ''


def look(settings):
    """The look last used, so the name is typed once."""
    saved = settings.get('watermark') if isinstance(settings, dict) else None
    return {k: saved[k] for k in (*REMEMBERED, 'opacity') if k in saved} if isinstance(saved, dict) else {}


def remember(settings, item):
    value = {k: item.graphic_data[k] for k in REMEMBERED if k in item.graphic_data}
    value['opacity'] = item.opacity
    if settings.get('watermark') == value:
        return False
    settings['watermark'] = value
    return True


def paint(painter, data):
    """Draw around the local origin and return the text's bounds.

    The letters are drawn as outlines: glyph bitmaps made for one size turn soft
    or blocky as soon as the viewer shows the frame smaller or larger.
    """
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPainterPath
    text = str(data.get('text', ''))
    w, h = _size(data)
    bounds = QRectF(-w / 2, -h / 2, w, h)
    font = _font(data)
    path = QPainterPath()
    path.addText(-w / 2, -h / 2 + QFontMetricsF(font).ascent(), font, text)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setPen(Qt.NoPen)
    if data.get('shadow_enabled', True):
        offset = max(1., h * .035)
        painter.setBrush(QColor(0, 0, 0, 150))
        painter.drawPath(path.translated(offset, offset))
    painter.setBrush(QColor(data.get('color', '#ffffff')))
    painter.drawPath(path)
    return bounds
