"""A zoom that is a clip of its own and moves everything under it.

It sits on a video lane like a graphic. Nothing draws it: the viewer and the exporter ask
``carried`` for the clips under it, which get the zoom as one more movement. So both show
the same thing, on the graphics card, and the clips themselves are never changed.
Text and graphics keep their place, so a title stays readable during a zoom.
"""
import copy

NAME = 'Zoom Layer'                     # graphic_type of the clip on the timeline.
MOVE = 'Under a Zoom'                   # Name of the movement handed to a clip. Never saved.
COLOUR = '#b0357f'
SHORTEST = .1
LENGTH = 2.                             # Seconds a new one lasts.


def is_layer(item):
    return bool(item) and getattr(item, 'role', '') == 'graphic' and getattr(item, 'graphic_type', '') == NAME


def zoom_of(item):
    """The zoom on this layer."""
    from .zoom_timing import is_zoom
    return next((e for e in item.effects if e.get('category') == 'Visual FX' and is_zoom(e)), None) if is_layer(item) else None


def label(item):
    effect = zoom_of(item); return 'Zoom · ' + effect['name'] if effect else 'Zoom'


def prepare(effect):
    """A zoom on a layer fills it and aims at a place in the frame."""
    effect.update(timing_mode='entire_clip', start_time=0., zoom_aim=True); return effect


def room(project, track, start):
    """Free time on a lane from ``start`` to the next clip, 0 when a clip is there."""
    lane = [i for i in project.timeline if i.track == track]
    if project.track_states.get(track, {}).get('locked') or any(i.start - 1e-6 <= start < i.start + i.duration - 1e-6 for i in lane): return 0.
    return min((i.start - start for i in lane if i.start > start), default=3600.)


def add(window, name, track='', start=None, seconds=LENGTH):
    """Put a zoom on a lane of its own at ``start``: on ``track`` when it is free there, else above everything."""
    from .model import TimelineItem, uid
    from .visual_fx import default_visual_fx
    from . import zoom_timing as zt
    project = window.project; start = project.playhead if start is None else max(0., float(start))
    if track not in project.video_tracks or room(project, track, start) < .3:
        busy = [n for n, t in enumerate(project.video_tracks) if any(i.track == t and i.start < start + seconds and i.start + i.duration > start for i in project.timeline)]
        track = next((t for n, t in enumerate(project.video_tracks) if n > max(busy, default=0) and room(project, t, start) >= seconds), '') or project.add_track('video')
    effect = default_visual_fx(name); length = min(seconds, room(project, track, start)); found = zt.phases(effect, sum(zt.PRESETS.get(name, zt.OTHER)))
    zt.store(prepare(effect), length, zt.Phases(0., *zt.resize(name, *found[1:], length)))
    item = TimelineItem(uid(), '', track, start, length, group_id=uid(), role='graphic', graphic_type=NAME, effects=[effect])
    project.timeline.append(item); window.timeline.select_ids({item.id}, item.id); window.model_changed(); window.select_item(item.id)
    return item


def change(window, items, name):
    """Another kind of zoom on the same layer: it keeps its place and how close it goes."""
    from .visual_fx import default_visual_fx
    from . import zoom_timing as zt
    for item in items:
        before = zoom_of(item) or {}; effect = prepare(default_visual_fx(name))
        if name not in zt.ZOOM_OUTS and before.get('name') not in zt.ZOOM_OUTS: effect.update({k: before[k] for k in ('zoom_target', 'zoom_target_y', 'zoom_linked') if k in before})
        effect.update({k: before[k] for k in ('center_x', 'center_y') if k in before})
        item.effects = [zt.store(effect, item.duration, zt.phases(effect, item.duration))]
    window.model_changed(); window.select_item(items[0].id)


def works(project, item):
    effect = zoom_of(item)
    return bool(effect and effect.get('enabled', True) and not item.muted and item.track in project.video_tracks
                and project.track_states.get(item.track, {}).get('visible', True))


def layers(project, items=None):
    return [i for i in (project.timeline if items is None else items) if is_layer(i) and works(project, i)]


def carried(project, items, zooms=None):
    """``items`` as they look under the zoom layers of ``project``, without the layers themselves."""
    items = list(items); found = layers(project, items if zooms is None else zooms); order = {t: n for n, t in enumerate(project.video_tracks)}
    if not found: return [i for i in items if not is_layer(i)] if any(is_layer(i) for i in items) else items
    found.sort(key=lambda z: order[z.track]); result = []
    for item in items:
        if is_layer(item): continue
        above = [z for z in found if item.track in order and order[z.track] > order[item.track] and z.start < item.start + item.duration and item.start < z.start + z.duration
                 ] if item.role not in ('title', 'graphic', 'background') else []
        if above:
            item = copy.copy(item)
            item.effects = [*item.effects, *(dict(category='Visual FX', subsection=MOVE, name=MOVE, enabled=True, offset=z.start - item.start, length=z.duration, zoom=zoom_of(z)) for z in above)]
        result.append(item)
    return result


def under(project, item):
    """One playing clip with the zoom layers above it."""
    return carried(project, [item], project.runtime_index.playback(project.playhead)[0])[0]


def scene(project):
    """The project as it is drawn. The same object when it has no zoom layer."""
    if not any(is_layer(i) for i in project.timeline): return project
    shown = copy.copy(project); shown.timeline = carried(project, project.timeline); return shown


def apply(moves, transform, combined, local_time, width, height, place):
    """Add the movement of the layers above to ``combined``, the clip's own movement at this moment."""
    from .visual_fx import evaluate_single_effect
    grown_x, grown_y = 1. + combined.delta_scale, 1. + combined.delta_scale_y
    x, y = place[2] + combined.delta_x + place[4] * (grown_x - 1.), place[3] + combined.delta_y + place[5] * (grown_y - 1.)     # Middle of the picture in the frame.
    for move in moves:
        at = local_time - float(move['offset']); length = float(move['length'])
        if not -1e-9 <= at < length + 1e-9: continue
        tf = evaluate_single_effect(move['zoom'], max(0., at), length, width, height)
        if not tf.is_active: continue
        sx, sy = 1. + tf.delta_scale, 1. + tf.delta_scale_y
        x, y = .5 + tf.delta_x + (x - .5) * sx, .5 + tf.delta_y + (y - .5) * sy; grown_x *= sx; grown_y *= sy; combined.is_active = True
    combined.delta_scale, combined.delta_scale_y = grown_x - 1., grown_y - 1.
    combined.delta_x, combined.delta_y = x - place[2] - place[4] * (grown_x - 1.), y - place[3] - place[5] * (grown_y - 1.)
    return combined
