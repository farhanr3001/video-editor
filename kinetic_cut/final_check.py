"""Final Check: finds the mistakes that are easy to miss before a video goes out.

Everything is read from the timeline itself. No file is decoded and nothing is changed until a fix is
pressed. The window is in final_check_ui.
"""
from __future__ import annotations

import functools
import re
from dataclasses import dataclass, field

from PySide6.QtCore import QRectF

FIX, LOOK = 'fix', 'look'               # Almost always a mistake / can be on purpose.
FASTEST = 1.3                           # Speech above this speed gets hard to follow.
SLIVER = 3                              # Frames. A picture this short is a leftover of a cut.
OUT_OF_SYNC = 2.                        # Seconds. Sound further away than this was moved on purpose.
SILENT_FOR = 15.                        # Seconds of clip sound without a caption before it is mentioned.
COVERED = .03                           # Share of a caption that may touch an app's buttons.

# key, level, name in the passed list, title for one, title for several, what it means, the button
CHECKS = (
    ('missing', FIX, 'Files are all there', 'A file is missing', '{n} files are missing', 'These clips can’t be exported until the file is back in its folder.', ''),
    ('black', FIX, 'No black gaps', 'The screen goes black', 'The screen goes black {n} times', 'There is no picture here. Gaps without sound can be closed for you.', 'Close gaps'),
    ('tail', FIX, 'Ends with the picture', 'It runs on after the last picture', '', 'The video ends on a black screen because something is longer than the picture.', 'Trim the end'),
    ('sync', FIX, 'Sound is in sync', 'Sound is out of sync', 'Sound is out of sync in {n} places', 'The sound has slipped away from its own picture.', 'Line up'),
    ('uncaptioned', LOOK, 'Has captions', '', '', '', 'Generate captions'),
    ('curse_text', FIX, 'No curse words in text', 'A curse word is spelled out', '{n} curse words are spelled out', 'These show in full on screen.', 'Censor'),
    ('curse_heard', FIX, 'No curse words heard', 'A curse word can still be heard', '{n} curse words can still be heard', 'The word is in the captions, but its sound was not cut.', 'Cut the sound'),
    ('outside', FIX, 'Captions fit the screen', 'A caption is cut off', '{n} captions are cut off', 'Part of the text is outside the picture.', ''),
    ('buttons', LOOK, 'Captions clear of app buttons', 'A caption is under app buttons', '{n} captions are under app buttons', '', 'Show buttons'),
    ('overlap', LOOK, 'Captions take turns', 'Two captions show at once', 'Captions overlap {n} times', 'One caption is still on screen when the next one starts.', 'Separate'),
    ('sliver', LOOK, 'No leftover flashes', 'A clip flashes by', '{n} clips flash by', f'{SLIVER} frames or shorter, usually left over from a cut.', 'Remove'),
    ('hidden', LOOK, 'All layers are on', 'A layer is turned off', '{n} layers are turned off', 'It has clips on it, and they won’t be in the video.', 'Turn on'),
    ('speed', LOOK, 'Speech speed is fine', 'Speech is very fast', 'Speech is very fast in {n} places', f'Above {FASTEST:g}× it gets hard to follow.', ''),
)
KEYS = tuple(row[0] for row in CHECKS)
AUTOMATIC = ('curse_text', 'overlap', 'sync', 'sliver', 'black', 'tail')     # Fix All, in this order.


@dataclass
class Moment:
    at: float
    note: str = ''
    item: str = ''
    caption: str = ''
    fixable: bool = True
    data: tuple = ()


@dataclass
class Finding:
    key: str
    moments: list[Moment] = field(default_factory=list)
    detail: str = ''
    name: str = ''

    @property
    def row(self): return CHECKS[KEYS.index(self.key)]
    @property
    def level(self): return self.row[1]
    @property
    def title(self): return self.name or self.row[3] if len(self.moments) == 1 or not self.row[4] else self.row[4].format(n=len(self.moments))
    @property
    def text(self): return self.detail or self.row[5]
    @property
    def action(self): return self.row[6] if any(m.fixable for m in self.moments) else ''


def shown(project, track): return project.track_states.get(track, {}).get('visible', True)
def heard(project, track): return shown(project, track) and not project.track_states.get(track, {}).get('muted', False)
def locked(project, track): return bool(project.track_states.get(track, {}).get('locked'))
def captions_on(project): return shown(project, 'subtitle_1')


def held_until(project):
    """Where the last clip on a locked layer ends. Closing up anything before it would pull the layers apart."""
    ends = [i.start + i.duration for i in project.timeline if locked(project, i.track)]
    if locked(project, 'subtitle_1'): ends += [c.end for c in project.captions]
    return max(ends, default=0.)


def length_text(seconds, fps):
    frames = round(seconds * fps)
    return f'{seconds:.1f} s' if seconds >= .95 else f"{frames} frame{'' if frames == 1 else 's'}"


def pictures(project):
    """Every clip that puts something on screen."""
    from .zoom_layer import is_layer
    lanes = {t for t in project.video_tracks if shown(project, t)}
    return [i for i in project.timeline if i.track in lanes and not i.muted and not is_layer(i) and (i.opacity > 0 or i.keyframes)]


# ---------------------------------------------------------------- the checks

def missing(project):
    from .missing_media import label, unavailable
    seen = {}
    for item in project.timeline:
        on = shown(project, item.track) if item.track in project.video_tracks else heard(project, item.track)
        if item.muted or not on or item.role in {'title', 'graphic'}: continue
        media = project.media_by_id(item.media_id)
        if unavailable(media, item):
            name = label(media, item).removesuffix(' is missing')
            if name not in seen or item.start < seen[name].at: seen[name] = Moment(item.start, name, item.id)
    return list(seen.values())


def black_spans(project):
    """(gaps between pictures, end of the last picture)."""
    edge = 0.; gaps = []; frame = 1 / max(1, project.settings.fps)
    for start, end in sorted((max(0., i.start), i.start + i.duration) for i in pictures(project)):
        if start - edge > frame / 2: gaps.append((edge, start))
        edge = max(edge, end)
    return gaps, edge


def black(project):
    from .timeline_actions import narrative_gaps
    gaps, _ = black_spans(project)
    if not gaps: return []
    fps = project.settings.fps; near = .5 / max(1, fps); silent = narrative_gaps(project); held = held_until(project); result = []
    for start, end in gaps:
        closing = tuple(g for g in silent if g[0] >= max(held, start - near) and g[1] <= end + near)
        result.append(Moment(start, length_text(end - start, fps), fixable=bool(closing), data=closing))
    return result


def tail(project):
    _, edge = black_spans(project)
    over = project.duration - edge
    return [Moment(edge, length_text(over, project.settings.fps) + ' of black', fixable=held_until(project) <= edge + 1e-6, data=(edge,))] if edge and over > .1 else []


def voices(project):
    """Clips whose own sound is heard. Turned-off audio layers mean silence, not that the picture layers are heard instead."""
    from .caption_links import speech_clips
    apart = any(i.track in project.audio_tracks for i in project.timeline)
    return [i for i in speech_clips(project) if shown(project, i.track) and i.role not in {'music', 'sfx'} and (not apart or i.track in project.audio_tracks)]


def uncaptioned(project):
    """Long stretches where a clip can be heard and nothing is captioned. One moment without a note: no captions at all."""
    clips = sorted(voices(project), key=lambda i: i.start)
    if not clips: return []
    if not project.captions: return [Moment(clips[0].start, '', clips[0].id)]
    spoken = sorted((c.start, c.end) for c in project.captions); result = []; edge = 0.; blocks = []
    for clip in clips:
        end = clip.start + clip.duration
        if blocks and clip.start <= blocks[-1][1] + .1: blocks[-1][1] = max(blocks[-1][1], end)
        else: blocks.append([clip.start, end])
    for start, end in blocks:
        edge = start
        for a, b in [*[s for s in spoken if s[1] > start and s[0] < end], (end, end)]:
            if a - edge >= SILENT_FOR: result.append(Moment(edge, length_text(a - edge, project.settings.fps)))
            edge = max(edge, b)
    return result


def unchecked(project) -> dict:
    """Checks that have nothing to go on here, so they must not be shown as passed: {key: why}."""
    result = {}; quiet = not voices(project)
    if quiet: result.update(uncaptioned='No clip sound', sync='No clip sound', speed='No clip sound', curse_heard='No clip sound')
    if not project.captions or not captions_on(project):
        why = 'Needs captions' if not project.captions else 'Captions are turned off'
        result.update(outside=why, buttons=why, overlap=why)
        if not any(i.role == 'title' for i in pictures(project)): result['curse_text'] = why
    if not quiet and not project.captions: result['curse_heard'] = 'Needs captions'
    elif not quiet and uncaptioned(project): result['curse_heard'] = 'Only where there are captions'
    from .safe_zone import applies
    if not applies(project): result['buttons'] = 'Only for upright videos'
    return result


def unit(item): return (item.group_id if item.link_id is None else item.link_id) or ''


def sync(project):
    """Linked sound that no longer lines up with its own recording. Early and late cuts of the sound are fine."""
    films = {}
    for item in project.timeline:
        if unit(item) and item.track in project.video_tracks and item.role not in {'title', 'graphic', 'background'} and not item.muted:
            films.setdefault((unit(item), item.media_id), []).append(item)
    result = []; frame = 1 / max(1, project.settings.fps)
    for item in project.timeline:
        if item.track not in project.audio_tracks or item.muted or not heard(project, item.track): continue
        origin = item.in_point - item.start * item.speed
        apart = [(origin - (f.in_point - f.start * f.speed)) / item.speed for f in films.get((unit(item), item.media_id), ())
                 if abs(f.speed - item.speed) < 1e-4 and min(f.start + f.duration, item.start + item.duration) > max(f.start, item.start)]
        if not apart: continue
        off = min(apart, key=abs)
        if not 1.5 * frame < abs(off) < OUT_OF_SYNC: continue
        media = project.media_by_id(item.media_id); start = item.in_point - off * item.speed
        fits = start >= -1e-6 and bool(media) and start + item.source_duration <= media.duration + .02 and not locked(project, item.track)
        result.append(Moment(item.start, f"{length_text(abs(off), project.settings.fps)} {'early' if off > 0 else 'late'}", item.id, fixable=fits, data=(max(0., start),)))
    return result


def curse_text(project):
    from .profanity import censor_text
    result = []
    if captions_on(project):
        result = [Moment(c.start, censor_text(c.text), caption=c.id, fixable=not locked(project, 'subtitle_1')) for c in project.captions if censor_text(c.text) != c.text]
    result += [Moment(i.start, censor_text(i.title_text), i.id, fixable=not locked(project, i.track)) for i in pictures(project)
               if i.role == 'title' and censor_text(i.title_text) != i.title_text]
    return result


def cursed(word):
    """A curse word, spelled out or already masked like f***, dips*** and b****es."""
    from .profanity import contains_curse
    return contains_curse(word) or bool(re.match(r'[^\w*]*[^\W\d_]+\*{2,}', word))


def curse_heard(project):
    """Curse words in the captions whose sound plays on without a cut."""
    from .caption_links import speech_clips
    from .caption_words import timings
    from .profanity import censor_text
    marked = [c for c in project.captions if cursed(c.text)]
    if not marked: return []
    clips = [i for i in speech_clips(project) if shown(project, i.track) and i.role not in {'music', 'sfx'}]
    by_id = {i.id: i for i in clips}; lanes = {}
    for clip in clips: lanes.setdefault(clip.track, []).append(clip)
    result = []
    for caption in marked:
        words = caption.text.split()
        if len(caption.word_timings) != len(words): continue        # Without real word times this would be a guess.
        under = by_id.get(caption.audio_link.get('clip')) or max(clips, default=None, key=lambda i: min(caption.end, i.start + i.duration) - max(caption.start, i.start))
        if under is None: continue
        for word, (start, end) in zip(words, timings(caption)):
            if not cursed(word): continue
            a, b = start - .12, end + .12; playing = [i for i in lanes[under.track] if i.start < b and i.start + i.duration > a]
            if not any(i.start < end and i.start + i.duration > start for i in playing): continue
            cursor = a; cut = 0.
            for left, right in sorted((i.start, i.start + i.duration) for i in playing):
                cut = max(cut, left - cursor); cursor = max(cursor, right)
            if max(cut, b - cursor) >= .03: continue
            clip = next(i for i in playing if i.start < end and i.start + i.duration > start)
            result.append(Moment(start, censor_text(word.strip('.,!?')), clip.id, fixable=not locked(project, clip.track)))
    return result


@functools.lru_cache(maxsize=4)
def button_mask(app):
    """Where an app draws its own buttons and text, as a small grid."""
    import numpy as np
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage
    from .safe_zone import source_image
    image = source_image(app)
    if image.isNull(): return None
    small = image.scaled(108, 192, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format_Alpha8)
    return np.frombuffer(small.constBits(), 'u1').reshape(192, small.bytesPerLine())[:, :108] > 90


@functools.lru_cache(maxsize=8192)
def _bounds(key):
    from .visuals import caption_geometry
    project, caption = key.pair
    return QRectF(caption_geometry(project, caption, QRectF(0, 0, project.settings.width, project.settings.height))[2])


class _Shape:
    """One look of one text. The same words in the same style take the same room, so they are measured once."""
    __slots__ = ('pair', 'key')

    def __init__(self, project, caption):
        style = project.caption_style(caption)
        self.key = (caption.text, repr(style), caption.is_hook, project.settings.width, project.settings.height); self.pair = (project, caption)

    def __hash__(self): return hash(self.key)
    def __eq__(self, other): return self.key == other.key


def caption_places(project):
    """(captions cut off by the edge, captions under app buttons)."""
    from .safe_zone import ZONES, applies
    if not captions_on(project): return [], []
    width, height = project.settings.width, project.settings.height; frame = QRectF(0, 0, width, height)
    allowed = frame.adjusted(-.01 * width, -.01 * height, .01 * width, .01 * height)
    masks = [(name, button_mask(key)) for key, name, _ in ZONES] if applies(project) else []
    outside, under = [], []
    for caption in project.captions:
        if not caption.text.strip(): continue
        box = _bounds(_Shape(project, caption))
        if not allowed.contains(box): outside.append(Moment(caption.start, caption.text, caption=caption.id)); continue
        left, right = int(box.left() / width * 108), int(box.right() / width * 108) + 1; top, bottom = int(box.top() / height * 192), int(box.bottom() / height * 192) + 1
        apps = tuple(name for name, mask in masks if mask is not None and mask[max(0, top):bottom, max(0, left):right].mean() > COVERED)
        if apps: under.append(Moment(caption.start, caption.text, caption=caption.id, data=apps))
    return outside, under


def overlap(project):
    if not captions_on(project): return []
    result = []; ordered = sorted(project.captions, key=lambda c: (c.start, c.end))
    for first, second in zip(ordered, ordered[1:]):
        if second.start >= first.end - .05: continue
        a, b = project.caption_style(first), project.caption_style(second)
        if abs(a.position_x - b.position_x) + abs(a.position_y - b.position_y) > .04: continue      # Two places at once is a choice.
        result.append(Moment(second.start, second.text, caption=second.id, fixable=second.start > first.start + .05 and not locked(project, 'subtitle_1'), data=(first.id, second.start)))
    return result


def sliver(project):
    limit = (SLIVER + .5) / max(1, project.settings.fps); held = held_until(project)
    return [Moment(i.start, length_text(i.duration, project.settings.fps), i.id, fixable=held <= i.start + 1e-6)
            for i in pictures(project) if i.duration < limit and i.role not in {'title', 'graphic', 'background'}]


def hidden(project):
    result = []
    for track in [*project.video_tracks, *project.audio_tracks]:
        on = shown(project, track) if track in project.video_tracks else heard(project, track)
        items = [i for i in project.timeline if i.track == track and not i.muted]
        if not on and items: result.append(Moment(min(i.start for i in items), project.track_names.get(track) or track_name(project, track), min(items, key=lambda i: i.start).id, data=(track,)))
    if project.captions and not captions_on(project): result.append(Moment(min(c.start for c in project.captions), 'Captions', data=('subtitle_1',)))
    return result


def track_name(project, track):
    lanes = project.video_tracks if track in project.video_tracks else project.audio_tracks
    return f"{'Video' if lanes is project.video_tracks else 'Audio'} {lanes.index(track) + 1}"


def speed(project):
    from .caption_links import speech_clips
    result = []
    for item in sorted((i for i in speech_clips(project) if i.speed > FASTEST + .01 and i.role not in {'music', 'sfx'} and shown(project, i.track)), key=lambda i: i.start):
        last = result[-1] if result else None
        if last and abs(last.data[1] - item.speed) < 1e-3 and item.start - last.data[0] < .1: last.data = (max(last.data[0], item.start + item.duration), item.speed); continue
        result.append(Moment(item.start, f'{item.speed:.2f}'.rstrip('0').rstrip('.') + '×', item.id, data=(item.start + item.duration, item.speed)))
    return result


def run(project, off=()) -> list[Finding]:
    """Everything found, most important first. Checks named in ``off`` are left out."""
    if not project.timeline and not project.captions: return []
    outside, under = caption_places(project) if not {'outside', 'buttons'} <= set(off) else ([], [])
    ready = {'outside': outside, 'buttons': under}; result = []
    for key in KEYS:
        if key in off: continue
        moments = ready[key] if key in ready else globals()[key](project)
        if not moments: continue
        found = Finding(key, sorted(moments, key=lambda m: m.at))
        if key == 'buttons':
            apps = sorted({a for m in moments for a in m.data}); names = ' and '.join([', '.join(apps[:-1]), apps[-1]] if len(apps) > 1 else apps)
            found.detail = f"{names} put{'' if len(apps) > 1 else 's'} buttons and text over this spot."
        if key == 'uncaptioned':
            if not project.captions: found.name, found.detail = 'There are no captions', 'Curse words and caption mistakes can’t be found without them.'
            else: found.name, found.detail = 'Part of it has no captions', 'Curse words can’t be found there. Fine if nobody talks.'
        result.append(found)
    return sorted(result, key=lambda f: f.level != FIX)


# ---------------------------------------------------------------- the fixes

def fix(project, finding) -> int:
    """Apply one finding's fix to the project. Returns how many moments were changed; undo is up to the caller."""
    moments = [m for m in finding.moments if m.fixable]
    if not finding.action or not moments: return 0
    globals()['fix_' + finding.key](project, moments); project.touch()
    return len(moments)


def fix_black(project, moments):
    from .timeline_actions import delete_gaps
    delete_gaps(project, [gap for m in moments for gap in m.data])


def fix_tail(project, moments):
    edge = moments[0].data[0]
    late = {i.id for i in project.timeline if i.start >= edge - 1e-6}
    if late: project.delete(late)
    for item in project.timeline:
        if item.start + item.duration > edge + 1e-6 and not locked(project, item.track):
            item.duration = edge - item.start; item.fade_in = min(item.fade_in, item.duration); item.fade_out = min(item.fade_out, item.duration)
    if not locked(project, 'subtitle_1'):
        project.captions = [c for c in project.captions if c.start < edge - .02]
        for caption in project.captions: caption.end = min(caption.end, edge)


def fix_sync(project, moments):
    for moment in moments: project.item_by_id(moment.item).in_point = moment.data[0]


def fix_curse_text(project, moments):
    from .profanity import censor_text
    captions = {c.id: c for c in project.captions}
    for moment in moments:
        if moment.caption:
            caption = captions[moment.caption]; caption.text = censor_text(caption.text)
            for word, text in zip(caption.word_timings, caption.text.split()): word['text'] = text
        else:
            item = project.item_by_id(moment.item); item.title_text = censor_text(item.title_text)


def fix_overlap(project, moments):
    captions = {c.id: c for c in project.captions}
    for moment in moments:
        first, end = moment.data; captions[first].end = min(captions[first].end, end)


def fix_sliver(project, moments):
    ids = {o.id for m in moments for i in [project.item_by_id(m.item)] if i for o in project.linked_items(i)}
    project.delete(ids, ripple=True)


def fix_hidden(project, moments):
    for moment in moments:
        state = project.track_states.setdefault(moment.data[0], {}); state['visible'] = True
        if state.get('muted'): state['muted'] = False


def fix_all(project, off=()) -> int:
    """Every fix that can't be a matter of taste, checked again between steps because each one moves clips."""
    total = 0
    for key in AUTOMATIC:
        if key in off: continue
        moments = globals()[key](project)
        if moments: total += fix(project, Finding(key, moments))
    return total


def automatic(findings) -> int:
    return sum(sum(m.fixable for m in f.moments) for f in findings if f.key in AUTOMATIC and f.action)
