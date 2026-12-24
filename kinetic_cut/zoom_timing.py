"""When a zoom happens: zoom in, hold, zoom out.

One place decides this for the viewer, the export, the Inspector and the timeline, so
they cannot disagree. A zoom always lasts exactly its parts added together, and always
fits inside its clip:

* with Ease Back Out on: zoom in, hold, then a smooth zoom out;
* with it off: zoom in, hold, then a straight cut back to normal.

The length of the zoom and the length of the hold are two separate settings: changing one
never changes the other, the movement around the hold gets slower or faster instead.

Zooms made before this ("zoom_phases" missing) keep the look they were saved with until
their timing is edited; ``upgrade`` then writes the same look down in the new form.
"""
from __future__ import annotations
from typing import NamedTuple

SHORTEST = .05          # The shortest whole zoom, in seconds.
RAMP = .01              # The shortest zoom in or zoom out.

# Zoom in, hold, zoom out in seconds. Used when a zoom is added and when its length is changed.
PRESETS = {
    'Punch Zoom': (.15, .75, .30),
    'Smooth Zoom': (.90, 1.20, .90),
    'Slow Push-In': (3., 0., 0.),
    'Slow Pull-Out': (3., 0., 0.),
    'Snap Zoom': (.18, 1., .32),
    'Crash Zoom': (.20, 1., .30),
    'Zoom Bounce': (.25, 1., .35),
    'Zoom + Shake': (.25, .60, .35),
    'Zoom to Face': (.80, 1.40, .80),
    'Zoom to Object': (.80, 1.40, .80),
    'Zoom to Cursor': (.50, 1.50, .50),
    'Zoom to Tracked Region': (.80, 1.40, .80),
    'Zoom Out Reveal': (1.20, 0., 0.),
}
ZOOM_OUTS = {'Slow Pull-Out', 'Zoom Out Reveal'}        # They end at normal size, so there is nothing to hold or ease back.
SLOW = {'Slow Push-In'} | ZOOM_OUTS                     # The movement itself fills the zoom; the others keep their speed and hold longer.
OTHER = (.25, .60, .35)


class Phases(NamedTuple):
    start: float
    zoom_in: float
    hold: float
    zoom_out: float

    @property
    def total(self): return self.zoom_in + self.hold + self.zoom_out

    @property
    def end(self): return self.start + self.total


def is_zoom(effect):
    from .visual_fx import SUBSECTION_BY_EFFECT
    return bool(effect) and (effect.get('subsection') or SUBSECTION_BY_EFFECT.get(effect.get('name', ''), 'Zooms')) == 'Zooms'


def can_ease_out(effect):
    from .visual_fx import ZOOM_IN_EFFECTS
    return is_zoom(effect) and effect.get('name') in ZOOM_IN_EFFECTS


def eases_out(effect):
    return can_ease_out(effect) and bool(effect.get('zoom_return', False))


def resize(name, zoom_in, hold, zoom_out, total):
    """The same zoom made longer or shorter. The hold gives way first, so the zoom keeps its speed."""
    total = max(SHORTEST, total)
    whole, ramps = zoom_in + hold + zoom_out, zoom_in + zoom_out
    if whole <= 0: return total, 0., 0.
    if name in SLOW:
        k = total / whole
        return zoom_in * k, hold * k, zoom_out * k
    if total < ramps:
        k = total / ramps
        return zoom_in * k, 0., zoom_out * k
    if hold <= 0:           # Growing back after being squeezed: up to the usual speed first, then hold.
        preset = PRESETS.get(name, OTHER)
        usual = preset[0] + (preset[2] if zoom_out > 0 else 0.)
        if ramps < usual:
            k = min(usual, total) / ramps
            zoom_in, zoom_out = zoom_in * k, zoom_out * k
            ramps = zoom_in + zoom_out
    return zoom_in, max(0., total - ramps), zoom_out


def _number(effect, key, fallback):
    try: return max(0., float(effect.get(key, fallback)))
    except (TypeError, ValueError): return fallback


def _old(effect, clip):
    """How a zoom saved before this behaves, including staying zoomed to the end of the clip."""
    mode = effect.get('timing_mode', 'clip_start')
    total = clip if mode == 'entire_clip' else max(RAMP, _number(effect, 'duration', 1.))
    start = max(0., clip - total) if mode == 'clip_end' else 0. if mode == 'entire_clip' else _number(effect, 'start_time', 0.)
    start = min(start, max(0., clip - SHORTEST))
    if eases_out(effect):
        hold = min(_number(effect, 'zoom_hold_duration', .15), max(0., total - .02))
        room = max(.02, total - hold)
        zoom_in = max(RAMP, min(room - RAMP, _number(effect, 'zoom_attack_duration', room / 2)))
        return Phases(start, zoom_in, hold, max(RAMP, total - hold - zoom_in))
    if effect.get('name') in ZOOM_OUTS: return Phases(start, total, 0., 0.)
    return Phases(start, total, max(0., clip - start - total), 0.)


def phases(effect, clip):
    """Where this zoom's parts are inside a clip of ``clip`` seconds."""
    clip = max(SHORTEST, float(clip))
    name = effect.get('name', '')
    if not effect.get('zoom_phases'):
        found = _old(effect, clip)
        room = clip - found.start
        return found if found.total <= room + 1e-9 else Phases(found.start, *resize(name, *found[1:], room))
    mode = effect.get('timing_mode', 'clip_start')
    preset = PRESETS.get(name, OTHER)
    total = max(SHORTEST, _number(effect, 'duration', sum(preset)))
    if name in ZOOM_OUTS:
        parts = (total, 0., 0.)
    else:
        zoom_in, hold = _number(effect, 'zoom_attack_duration', preset[0]), _number(effect, 'zoom_hold_duration', preset[1])
        zoom_in = max(RAMP, zoom_in)
        if eases_out(effect):
            zoom_out = total - zoom_in - hold
            if zoom_out < RAMP / 2:            # The numbers were set by hand and do not add up: the length wins.
                zoom_out = preset[2] or zoom_in
            parts = resize('', zoom_in, max(0., total - zoom_in - zoom_out), zoom_out, total)
        else:
            zoom_in = min(zoom_in, total)
            parts = (zoom_in, total - zoom_in, 0.)
    if mode == 'entire_clip':
        return Phases(0., *resize(name, *parts, clip))
    if mode == 'clip_end':
        start = max(0., clip - total)
    else:
        start = _number(effect, 'start_time', 0.)
        if start > clip - SHORTEST: start = max(0., clip - total)      # Outside a trimmed clip: where it goes when edited.
    if total > clip - start + 1e-9:
        parts = resize(name, *parts, clip - start)
    return Phases(start, *parts)


def outside(effect, clip):
    """True when the clip was trimmed so short that the zoom is no longer in it. Nothing zooms then."""
    return effect.get('timing_mode') not in ('entire_clip', 'clip_end') and _number(effect, 'start_time', 0.) >= max(SHORTEST, clip) - SHORTEST + 1e-9


def level(effect, elapsed, found):
    """How far zoomed in at ``elapsed`` seconds into the zoom: 0 is where it starts, 1 is all the way."""
    from .visual_fx import interpolate_progress
    easing = effect.get('easing', 'Smooth')
    if elapsed < found.zoom_in: return interpolate_progress(elapsed / found.zoom_in, easing)
    left = found.total - elapsed
    if found.zoom_out <= 0 or left >= found.zoom_out: return 1.
    return max(0., 1. - interpolate_progress(1. - left / found.zoom_out, effect.get('zoom_out_easing', 'Smooth')))


# ---- Editing -------------------------------------------------------------------------

def store(effect, clip, found):
    """Write these parts to the effect. They are moved, then shortened, to stay inside the clip."""
    clip = max(SHORTEST, float(clip))
    zoom_in, hold, zoom_out = max(RAMP, found.zoom_in), max(0., found.hold), max(0., found.zoom_out)
    total = zoom_in + hold + zoom_out
    if total > clip or total < SHORTEST:
        zoom_in, hold, zoom_out = resize(effect.get('name', ''), zoom_in, hold, zoom_out, min(clip, max(SHORTEST, total)))
        total = zoom_in + hold + zoom_out
    start = max(0., min(clip - total, found.start))
    if effect.get('timing_mode') == 'entire_clip' and total >= clip - 1e-4: start = 0.
    else: effect['timing_mode'] = 'playhead' if start > 1e-6 else 'clip_start'
    effect.update(start_time=round(start, 4), duration=round(total, 4), zoom_attack_duration=round(zoom_in, 4),
                  zoom_hold_duration=round(hold, 4), zoom_phases=True)
    return effect


def upgrade(effect, clip):
    """Write a zoom from an older project in the new form. It looks the same afterwards."""
    if effect.get('zoom_phases'): return effect
    found = phases(effect, clip)
    if eases_out(effect):
        easing = effect.get('easing', 'Smooth')
        effect['zoom_out_easing'] = 'Ease Out' if easing in ('Smooth', 'Snap', 'Bounce') else easing
        effect['zoom_settle'] = found.total / found.zoom_in
    else:
        effect['zoom_settle'] = 1.
    return store(effect, clip, found)


def stretch(name, found, total):
    """A new length for the whole zoom. The hold keeps its own length; the movement around it takes the difference."""
    total = max(SHORTEST, total); ramps = found.zoom_in + found.zoom_out
    if name in SLOW and found.hold <= 0: return resize(name, *found[1:], total)
    hold = max(0., min(found.hold, total - min(ramps, _least(found))))
    zoom_in, zoom_out = _share(found, total - hold); return zoom_in, hold, zoom_out


def _least(found): return RAMP * (2 if found.zoom_out else 1)


def _share(found, room):
    """Divide ``room`` over the way in and the way out as they are now, neither shorter than a frame or so."""
    if found.zoom_out <= 0: return room, 0.
    if room <= 2 * RAMP: return room / 2, room / 2
    zoom_in = max(RAMP, min(room - RAMP, room * found.zoom_in / (found.zoom_in + found.zoom_out))); return zoom_in, room - zoom_in


def set_length(effect, clip, seconds):
    """Only the length of the whole zoom. The hold stays as it is, unless it no longer fits."""
    upgrade(effect, clip); found = phases(effect, clip)
    total = max(SHORTEST, min(clip, seconds))
    if effect.get('name') in SLOW and total >= clip - 1e-6: effect['timing_mode'] = 'entire_clip'
    return store(effect, clip, Phases(found.start, *stretch(effect.get('name', ''), found, total)))


def fill(effect, clip):
    """Stay zoomed for the whole clip, at the same speed."""
    upgrade(effect, clip); found = phases(effect, clip)
    if effect.get('name') in SLOW: effect['timing_mode'] = 'entire_clip'
    return store(effect, clip, Phases(0., *resize(effect.get('name', ''), *found[1:], clip)))


def set_zoom_in(effect, clip, seconds):
    """How fast it arrives. The zoom keeps its length: the way back out takes the difference, or the hold without one."""
    upgrade(effect, clip); found = phases(effect, clip)
    if found.zoom_out > 0:
        zoom_in = max(RAMP, min(found.total - found.hold - RAMP, seconds))
        return store(effect, clip, Phases(found.start, zoom_in, found.hold, found.total - found.hold - zoom_in))
    zoom_in = max(RAMP, min(found.total, seconds))
    return store(effect, clip, Phases(found.start, zoom_in, found.total - zoom_in, 0.))


def set_hold(effect, clip, seconds):
    """How long it stays zoomed in. The zoom keeps its length; the movement takes the difference."""
    upgrade(effect, clip); found = phases(effect, clip)
    hold = max(0., min(found.total - _least(found), seconds)); zoom_in, zoom_out = _share(found, found.total - hold)
    return store(effect, clip, Phases(found.start, zoom_in, hold, zoom_out))


def set_ease_out(effect, clip, on):
    """Swap between a smooth zoom out and a cut back. The zoom keeps its length either way."""
    upgrade(effect, clip); found = phases(effect, clip)
    if not can_ease_out(effect): return effect
    effect['zoom_return'] = bool(on)
    if not on:
        return store(effect, clip, Phases(found.start, found.zoom_in, found.hold + found.zoom_out, 0.))
    if found.zoom_out > 0: return effect
    zoom_out = PRESETS.get(effect.get('name'), OTHER)[2] or found.total / 4
    hold = found.hold - zoom_out
    if hold >= 0: parts = (found.zoom_in, hold, zoom_out)
    else:
        k = found.total / (found.zoom_in + zoom_out)
        parts = (found.zoom_in * k, 0., zoom_out * k)
    effect['zoom_out_easing'] = 'Smooth'
    return store(effect, clip, Phases(found.start, *parts))


def drag(found, name, grip, seconds, clip):
    """The parts after dragging one grip of the zoom picture by ``seconds`` from where it was picked up."""
    start, zoom_in, hold, zoom_out = found
    if grip == 'move':
        return found._replace(start=max(0., min(clip - found.total, start + seconds)))
    if grip == 'start':
        begin = max(0., min(found.end - SHORTEST, start + seconds))
        return Phases(begin, *stretch(name, found, found.end - begin))
    if grip == 'end':
        return Phases(start, *stretch(name, found, max(SHORTEST, min(clip - start, found.total + seconds))))
    if grip == 'hold':
        shift = max(RAMP - zoom_in, min(zoom_out - RAMP, seconds))
        return Phases(start, zoom_in + shift, hold, zoom_out - shift)
    if grip == 'hold_start':
        shift = max(RAMP - zoom_in, min(hold, seconds))
        return Phases(start, zoom_in + shift, hold - shift, zoom_out)
    if grip == 'hold_end':
        shift = max(-hold, min(zoom_out - RAMP, seconds))
        return Phases(start, zoom_in, hold + shift, zoom_out - shift)
    return found


def split(left, right, offset):
    """After a clip is cut in two at ``offset``, each zoom stays where it was instead of playing twice."""
    kept = []
    for one, two in zip(left.effects, right.effects):
        if one.get('category') == 'Visual FX' and one.get('zoom_phases') and one.get('timing_mode') not in ('entire_clip', 'clip_end'):
            found = phases(one, offset + right.duration)
            if found.start >= offset - 1e-6:
                two['start_time'] = round(max(0., found.start - offset), 4); kept.append((None, two)); continue
            if found.end <= offset + 1e-6: kept.append((one, None)); continue
        kept.append((one, two))
    left.effects = [one for one, _ in kept if one is not None]
    right.effects = [two for _, two in kept if two is not None]


def configure(effect, given):
    """Make a new zoom add up after a caller set only some of its timing (``given`` keys)."""
    if not is_zoom(effect): return effect
    name, preset = effect.get('name', ''), PRESETS.get(effect.get('name', ''), OTHER)
    zoom_in, hold = _number(effect, 'zoom_attack_duration', preset[0]), _number(effect, 'zoom_hold_duration', preset[1])
    zoom_out = (preset[2] or zoom_in) if eases_out(effect) else 0.
    set_in, set_hold_, set_total = 'zoom_attack_duration' in given, 'zoom_hold_duration' in given, 'duration' in given
    if name in ZOOM_OUTS:
        return effect
    if set_total:
        total = max(SHORTEST, _number(effect, 'duration', sum(preset)))
        if set_in and set_hold_:
            total = max(total, zoom_in + hold + (RAMP if zoom_out else 0.))
        elif set_in: hold = max(0., total - zoom_in - zoom_out)
        elif set_hold_:
            k = min(1., max(RAMP, total - hold) / (zoom_in + zoom_out)); zoom_in *= k
        else: zoom_in, hold, zoom_out = resize(name, zoom_in, hold, zoom_out, total)
    else:
        total = zoom_in + hold + zoom_out
    effect.update(duration=round(total, 4), zoom_attack_duration=round(zoom_in, 4), zoom_hold_duration=round(hold, 4))
    return effect
