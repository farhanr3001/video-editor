"""Show and export a compound through its own clips instead of a rendered copy.

A compound that is only placed, trimmed or split looks exactly like its inner clips
on lanes of their own. The viewer and the exporter can then use those clips directly:
nothing has to be prepared first and nothing is encoded twice. A speed change on the
compound is passed on to those temporary copies, and so are its position, size and crop
when plain pictures are inside. The stored compound is never changed by this. With an
effect on the compound itself, or when something would stack differently, it needs one
rendered picture and `can_expand` says no.
"""
import copy
from .model import Crop, Project, Transform

MARK = '~'
EDGE = 1e-6
SLOWEST, FASTEST = .05, 16.


def _plain(item):
    """Can be cut at the compound's edge without changing how the rest of it looks."""
    return item.role not in ('title', 'graphic') and not item.keyframes and not any(e.get('enabled', True) for e in item.effects)


def untouched(item):
    t, crop = item.transform, item.crop
    return not (item.keyframes or item.colour_grade or item.grayscale or item.sharpen or item.brightness or item.crop_softness
                or item.fade_in or item.fade_out or any(e.get('enabled', True) for e in item.effects)
                or item.contrast != 1 or item.saturation != 1 or item.opacity != 100 or item.composite_mode != 'Normal' or item.role == 'background'
                or abs(item.speed - 1) > EDGE or (crop.x, crop.y, crop.width, crop.height) != (Crop().x, Crop().y, 1., 1.)
                or (t.x, t.y, t.scale, t.effective_scale_y) != (.5, .5, 1, 1) or t.rotation or t.pitch or t.yaw or t.shape != 'rectangle'
                or t.flip_horizontal or t.flip_vertical or t.anchor_x or t.anchor_y)


def _placed(item):
    """Moved, resized or cropped as a whole."""
    t, crop = item.transform, item.crop
    return (crop.x, crop.y, crop.width, crop.height) != (Crop().x, Crop().y, 1., 1.) or (t.x, t.y, t.scale, t.effective_scale_y) != (.5, .5, 1, 1)


def _carried(item):
    """Nothing on the compound except what its clips can take over: speed, place, size, crop."""
    t = item.transform
    if abs(t.effective_scale_y - t.scale) > EDGE or t.scale <= 0 or item.role == 'facecam':
        return untouched(item)
    plain = copy.copy(item); plain.speed = 1.; plain.crop = Crop(0., 0., 1., 1.)
    plain.transform = copy.copy(t); plain.transform.x = plain.transform.y = .5; plain.transform.scale = 1.; plain.transform.scale_y = None
    return untouched(plain)


def _clips(child):
    """Every visible clip inside, also those inside nested compounds."""
    for inner in child.timeline:
        if not _shown(child, inner):continue
        yield inner
        media = child.media_by_id(inner.media_id)
        if media and media.compound:yield from _clips(Project.from_dict(media.compound))


def _retimes(child, speed):
    """Whether every clip inside looks the same played faster or slower as a rendered copy would."""
    from .attached_image import NAME as ATTACHED
    from .creative_effects import ANIMATED, NAMES as CREATIVE
    from .effects import MATRICES
    from .visual_fx import VISUAL_FX_SET
    still = set(MATRICES) | set(CREATIVE) - set(ANIMATED) | {ATTACHED, 'Gaussian Blur', 'Chroma Key', 'Green Screen', 'Black & White', 'Light Boost', 'Cinematic Contrast', 'Circle Facecam', 'Fade In / Out'}
    for inner in _clips(child):
        if not SLOWEST <= inner.speed * speed <= FASTEST:return False
        for effect in inner.effects:
            # Grain, flashes and prepared AI pictures run on clocks of their own.
            if effect.get('enabled', True) and effect.get('name') not in still and effect.get('name') not in VISUAL_FX_SET and effect.get('category') != 'Visual FX':return False
    return True


def _place(inner, media, item, project):
    """`inner` as the moved, resized or cropped compound shows it.

    Returns (clip,), () when it is outside the visible part, or None when only a
    rendered picture can show it.
    """
    from .exporter import _target_size
    t, outer = inner.transform, item.transform; scale = outer.scale; width, height = project.settings.width, project.settings.height
    effects = [e for e in inner.effects if e.get('enabled', True)]
    if (not media or media.kind not in ('video', 'image') or media.compound or inner.role in ('title', 'graphic', 'background') or any(name != 'opacity' and keys for name, keys in inner.keyframes.items())
            or t.pitch or t.yaw or t.anchor_x or t.anchor_y or inner.sharpen or any(e.get('category') == 'Visual FX' or e.get('name') in ('Attach Image', 'Object Tracking') for e in effects)):
        return None
    w, h = _target_size(inner, media, width, .92 if inner.role == 'facecam' else 1., height)
    crop = inner.crop.clamped(); x, y = t.x, t.y
    if inner.retain_image_position:
        x += (crop.x + crop.width / 2 - .5) * w / crop.width / width; y += (crop.y + crop.height / 2 - .5) * h / crop.height / height
    box = [x - w / width / 2, y - h / height / 2, x + w / width / 2, y + h / height / 2]
    seen = item.crop.clamped(); view = [max(0., seen.x), max(0., seen.y), min(1., seen.x + seen.width), min(1., seen.y + seen.height)]
    left, top, right, bottom = max(box[0], view[0]), max(box[1], view[1]), min(box[2], view[2]), min(box[3], view[3])
    slack = 1.5 / min(width, height)
    if t.rotation:
        # The corners of a turned picture must all be inside: it cannot be cut straight.
        from math import cos, hypot, sin, radians
        reach = hypot(w, h) / 2
        if x * width - reach < view[0] * width or x * width + reach > view[2] * width or y * height - reach < view[1] * height or y * height + reach > view[3] * height:return None
        left, top, right, bottom = box
    elif right - left <= 1 / width or bottom - top <= 1 / height:return ()
    piece = copy.copy(inner); piece.transform = copy.copy(t); cut = max(left - box[0], top - box[1], box[2] - right, box[3] - bottom) > slack
    if cut:
        # Blur, masks and prepared pictures depend on the whole clip, not on the part left over.
        from .effects import MATRICES
        if t.shape != 'rectangle' or inner.crop_softness or any(e.get('name') not in MATRICES for e in effects):return None
        cx, cy, cw, ch = crop.x, crop.y, crop.width, crop.height; bw, bh = box[2] - box[0], box[3] - box[1]
        near, far = (left - box[0]) / bw, (box[2] - right) / bw; over, under = (top - box[1]) / bh, (box[3] - bottom) / bh
        if t.flip_horizontal:near, far = far, near
        if t.flip_vertical:over, under = under, over
        piece.crop = Crop(cx + near * cw, cy + over * ch, cw * (1 - near - far), ch * (1 - over - under))
        if piece.crop.width < .01 or piece.crop.height < .01 or (right - left) * width * scale < 32 or (bottom - top) * height * scale < 32:return None
        x, y = (left + right) / 2, (top + bottom) / 2
    piece.retain_image_position = False
    # A crop is shown centred on the clip's position unless it keeps its place in the picture.
    about = (.5, .5) if item.retain_image_position else (seen.x + seen.width / 2, seen.y + seen.height / 2)
    piece.transform.x = outer.x + (x - about[0]) * scale; piece.transform.y = outer.y + (y - about[1]) * scale
    piece.transform.scale = t.scale * scale
    if t.scale_y is not None:piece.transform.scale_y = t.scale_y * scale
    if abs(scale - 1) > EDGE:
        piece.effects = [dict(e, horizontal=float(e.get('horizontal', 12)) * scale, vertical=float(e.get('vertical', 12)) * scale) if e.get('name') == 'Gaussian Blur' else e for e in inner.effects]
    return (piece,)


def _caption_band(child, caption):
    """Generous top and bottom of a caption, in output pixels."""
    style = child.caption_style(caption); width, height = child.settings.width, child.settings.height
    size = style.size * max(style.zoom_y, .1) * width / 1080 * 1.6
    lines = 1 + int(len(caption.text) * style.size * max(style.zoom_x, .1) * .7 / 1080 / .8)
    half = size * lines / 2 + (style.background_height * height / 2 if style.background_enabled else 0) + style.glow_radius * style.glow_enabled
    return style.position_y * height - half, style.position_y * height + half


def _meets(project, item, bands):
    media = project.media_by_id(item.media_id)
    if item.role in ('title', 'graphic', 'background') or not media or media.kind not in ('video', 'image') or item.keyframes or item.transform.rotation or any(e.get('category') == 'Visual FX' for e in item.effects):
        return True
    from .exporter import _target_size
    height = project.settings.height; tall = _target_size(item, media, project.settings.width, .92 if item.role == 'facecam' else 1., height)[1]
    middle = item.transform.y * height; return any(middle - tall / 2 < low and middle + tall / 2 > high for high, low in bands)


def can_expand(project, item, child, needs_effects=True):
    """`needs_effects=False` asks only for a stand-in while the real picture renders."""
    a, b = child.settings, project.settings
    from .zoom_layer import is_layer
    if needs_effects and any(is_layer(i) for i in child.timeline):
        return False                    # Its own zoom layers move only what is inside: one rendered picture.
    if (a.width, a.height) != (b.width, b.height) or not SLOWEST <= item.speed <= FASTEST:
        return False
    if needs_effects and (not _carried(item) or abs(a.fps - b.fps) > EDGE or (a.blur, a.background_brightness, a.background_contrast) != (b.blur, b.background_brightness, b.background_contrast)):
        return False
    # A transition on the compound plays live on the clips inside it (see expand). Until 20 December 2026 any
    # transition forced a complete render of the compound, and a black viewer until that finished.
    for t in project.transitions:
        if item.id in (t.left_item_id, t.right_item_id):
            other = project.item_by_id(t.right_item_id if t.left_item_id == item.id else t.left_item_id) if (t.left_item_id and t.right_item_id) else None
            if other and other.track != item.track:
                return False
    if not needs_effects:
        return True
    speed = item.speed; begin, end = item.in_point, item.in_point + item.duration * speed
    if abs(speed - 1) > EDGE and not _retimes(child, speed):
        return False
    if _placed(item):
        if child.transitions or child.captions and child.track_states.get('subtitle_1', {}).get('visible', True):
            return False
        if any(_shown(child, i) and i.start < end - EDGE and i.start + i.duration > begin + EDGE and _place(i, child.media_by_id(i.media_id), item, project) is None for i in child.timeline):
            return False
    for inner in child.timeline:
        if inner.track not in child.video_tracks or inner.start >= end - EDGE or inner.start + inner.duration <= begin + EDGE:
            continue
        if inner.composite_mode != 'Normal':
            return False  # Would blend with the layers below the compound as well.
        if inner.start < begin - EDGE and not (_plain(inner) and not inner.fade_in) or inner.start + inner.duration > end + EDGE and not (_plain(inner) and not inner.fade_out):
            return False
    if any(t.start < end - EDGE and t.end > begin + EDGE and (t.start < begin - EDGE or t.end > end + EDGE) for t in child.transitions):
        return False
    spoken = [c for c in child.captions if c.start < end and c.end > begin] if child.track_states.get('subtitle_1', {}).get('visible', True) else []
    if spoken:
        # Captions are drawn above every lane, so nothing over the compound may touch them.
        if not project.track_states.get('subtitle_1', {}).get('visible', True):
            return False
        above = set(project.video_tracks[project.video_tracks.index(item.track) + 1:])
        at = lambda value: item.start + (value - begin) / speed
        for top in project.timeline:
            if top.track not in above or not _shown(project, top):continue
            near = [c for c in spoken if at(c.start) < top.start + top.duration and at(c.end) > top.start]
            if near and _meets(project, top, [_caption_band(child, c) for c in near]):return False
        if any(c.start < begin - EDGE or c.end > end + EDGE for c in spoken):
            if any((child.caption_style(c).animation or 'none') != 'none' for c in spoken if c.start < begin - EDGE):
                return False  # Would play its entrance again at the cut.
    return True


def _shown(project, item):
    from .zoom_layer import is_layer
    return item.track in project.video_tracks and not item.muted and not is_layer(item) and project.track_states.get(item.track, {}).get('visible', True)


def children(project):
    """Decoded compounds used on visible video lanes."""
    result = {}
    for item in project.timeline:
        media = project.media_by_id(item.media_id)
        if media and media.compound and media.id not in result and _shown(project, item):
            result[media.id] = Project.from_dict(media.compound)
    return result


def expand(project, stand_in=None, decoded=None):
    """Return (scene, ids shown through their clips). `project` itself is never changed.

    `stand_in(media)` may allow a compound whose rendered picture is not ready yet to
    be shown without its own effects in the meantime.
    """
    decoded = children(project) if decoded is None else decoded
    from .keyframes import stretch
    live = {}
    for item in project.timeline:
        child = decoded.get(item.media_id)
        if child is None or not _shown(project, item):
            continue
        if can_expand(project, item, child) or stand_in and stand_in(project.media_by_id(item.media_id)) and can_expand(project, item, child, False):
            live[item.id] = child
    # Both sides of a transition are shown the same way: live on both, or rendered on both.
    while True:
        alone = {side for t in project.transitions for side, other in ((t.left_item_id, t.right_item_id), (t.right_item_id, t.left_item_id))
                 if side in live and other and other not in live and decoded.get(getattr(project.item_by_id(other), 'media_id', None)) is not None}
        if not alone:break
        for key in alone:live.pop(key)
    if not live:
        return project, {}
    edges = {}
    scene = copy.copy(project)
    scene.media = list(project.media); scene.captions = list(project.captions); scene.transitions = list(project.transitions)
    scene.video_tracks = list(project.video_tracks); scene.track_states = dict(project.track_states); scene.timeline = []
    lanes = {}; known = {m.id: m for m in scene.media}
    for item in project.timeline:
        child = live.get(item.id)
        if child is None:
            scene.timeline.append(item); continue
        inner_scene, _ = expand(child, stand_in)
        ghost = copy.copy(item); ghost.muted = True; scene.timeline.append(ghost)  # Keeps its selection frame.
        prefix = item.id + MARK; speed = item.speed if abs(item.speed - 1) > EDGE else 1.; end = item.start + item.duration; moved = _placed(item) and can_expand(project, item, child)
        at = lambda value, item=item, speed=speed: item.start - item.in_point + value if speed == 1. else item.start + (value - item.in_point) / speed
        def lane(track):
            name = f'{item.track}{MARK}{track}'
            if name not in lanes:
                lanes[name] = (item.track, track); scene.track_states[name] = {}
            return name
        renamed = {}
        for media in inner_scene.media:
            current = known.get(media.id)
            if current is None:known[media.id] = media; scene.media.append(media)
            elif current.path != media.path or current.compound != media.compound:
                other = copy.copy(media); other.id = prefix + media.id; renamed[media.id] = other.id; scene.media.append(other)
        wanted = [t for t in inner_scene.video_tracks if inner_scene.track_states.get(t, {}).get('visible', True)]
        for track in wanted:lane(track)
        for inner in inner_scene.timeline:
            if inner.track not in wanted:continue
            opening = at(inner.start); start = max(item.start, opening); stop = min(end, opening + inner.duration if speed == 1. else at(inner.start + inner.duration))
            if stop - start <= EDGE:continue
            media = inner_scene.media_by_id(inner.media_id); piece = copy.copy(inner); cut = start - opening
            if moved:
                # A hidden copy keeps the clip known to anything that refers to it.
                placed = _place(inner, media, item, project)
                if placed:piece = placed[0]
                else:piece.muted = True
            if speed != 1.:
                piece.speed = inner.speed * speed; piece.fade_in = inner.fade_in / speed; piece.fade_out = inner.fade_out / speed
                stretch(piece, 1 / speed)
                piece.effects = [dict(e, _rate=e.get('_rate', 1.) * speed) if e.get('category') == 'Visual FX' else e for e in piece.effects]
            if cut > EDGE and not (media and media.kind == 'image'):piece.in_point = inner.in_point + cut * piece.speed
            piece.id = prefix + inner.id; piece.start = start; piece.duration = stop - start; piece.track = lane(inner.track)
            piece.media_id = renamed.get(inner.media_id, inner.media_id); scene.timeline.append(piece)
            if not piece.muted:
                if start - item.start <= EDGE:edges.setdefault(item.id, ({}, {}))[0][piece.track] = piece.id
                if end - stop <= EDGE:edges.setdefault(item.id, ({}, {}))[1][piece.track] = piece.id
        for transition in inner_scene.transitions:
            if transition.track not in wanted or at(transition.start) >= end or at(transition.end) <= item.start:continue
            piece = copy.copy(transition); piece.id = prefix + transition.id; piece.start = at(transition.start); piece.duration = transition.duration / speed; piece.track = lane(transition.track)
            piece.left_item_id = prefix + transition.left_item_id if transition.left_item_id else ''; piece.right_item_id = prefix + transition.right_item_id if transition.right_item_id else ''
            scene.transitions.append(piece)
        if inner_scene.track_states.get('subtitle_1', {}).get('visible', True):
            for caption in inner_scene.captions:
                opening = at(caption.start); start = max(item.start, opening); stop = min(end, at(caption.end))
                if stop - start <= EDGE:continue
                piece = copy.copy(caption); piece.id = prefix + caption.id; piece.start = start; piece.end = stop
                if speed != 1.:piece.word_timings = [dict(w, start=w['start'] / speed, end=w['end'] / speed) if 'start' in w and 'end' in w else w for w in caption.word_timings]
                if opening < start - EDGE:
                    cut = start - opening
                    piece.word_timings = [dict(w, start=max(0., w['start'] - cut), end=max(0., w['end'] - cut)) if 'start' in w and 'end' in w else w for w in piece.word_timings]
                piece.style = copy.copy(inner_scene.caption_style(caption)); piece.customize = True; scene.captions.append(piece)
    # A transition on a live compound moves to the clips that open and close it, one copy per lane inside.
    moved_transitions = []
    for transition in scene.transitions:
        if transition.left_item_id not in live and transition.right_item_id not in live:
            moved_transitions.append(transition); continue
        closing = edges.get(transition.left_item_id, ({}, {}))[1]; opening_clips = edges.get(transition.right_item_id, ({}, {}))[0]
        names = sorted(set(closing) | set(opening_clips))
        # An ordinary clip on the other side joins the compound's lane in this scene only, so the two can blend.
        for ordinary, table in ((transition.left_item_id, 'closing'), (transition.right_item_id, 'opening')):
            if ordinary and ordinary not in live and names:
                for index, entry in enumerate(scene.timeline):
                    if entry.id == ordinary:
                        entry = copy.copy(entry); entry.track = names[0]; scene.timeline[index] = entry
                        if table == 'closing':closing = {names[0]: ordinary}
                        else:opening_clips = {names[0]: ordinary}
                        break
        for n, name in enumerate(names):
            piece = copy.copy(transition); piece.track = name; piece.left_item_id = closing.get(name, ''); piece.right_item_id = opening_clips.get(name, '')
            if n:piece.id = transition.id + MARK + str(n)
            moved_transitions.append(piece)
    scene.transitions = moved_transitions
    ordered = []
    for track in project.video_tracks:
        ordered.append(track); inner_lanes = [(n, v[1]) for n, v in lanes.items() if v[0] == track]
        # Two compounds on one lane may use different lanes inside; keep each one's order.
        rank = {}
        for item_id, child in live.items():
            if project.item_by_id(item_id).track == track:
                for n, t in enumerate(expand(child, stand_in)[0].video_tracks):rank[t] = max(rank.get(t, -1), n)
        ordered += [n for n, t in sorted(inner_lanes, key=lambda row: rank.get(row[1], 0))]
    scene.video_tracks = ordered
    return scene, live


def shown_compounds(project):
    """Compounds that still need a rendered picture in this scene."""
    used = {i.media_id for i in project.timeline if _shown(project, i)}
    return [m for m in project.media if m.compound and m.id in used]
