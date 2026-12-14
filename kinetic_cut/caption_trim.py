"""Captions hide where their clip is trimmed and come back when it is extended again.

What is trimmed away is kept in source time: whole captions on the clip itself
(`hidden_captions`), and for a caption that was cut through, its complete version in
its link (`full`). So it survives saving, undo, moving, splitting and copying.
"""
import copy
from dataclasses import asdict

from .model import Caption, CaptionStyle, _known, uid

EDGE = 1e-4
CONTENT = ('text', 'word_timings', 'highlighted_words')


def _window(item):
    return item.in_point, item.in_point + item.source_duration


def _record(caption, state):
    """The complete caption in source seconds, and the clip edges it was complete with."""
    full = caption.audio_link.get('full')
    if full and full['shown'] == caption.text:  # Otherwise its text was edited since; keep the edit.
        return {k: v for k, v in full.items() if k != 'shown'}
    start, in_point, speed, _, duration = state
    source = lambda t: in_point + (t - start) * speed
    words = [dict(w, start=w['start'] * speed, end=w['end'] * speed) if all(isinstance(w.get(k), (int, float)) for k in ('start', 'end')) else dict(w)
             for w in caption.word_timings]
    return dict(text=caption.text, word_timings=words, highlighted_words=list(caption.highlighted_words),
                source=[source(caption.start), source(caption.end)], edges=[in_point, in_point + duration * speed])


def _bounds(record, item):
    """Only an edge that moved inwards hides anything: a caption may hang over the original one."""
    low, high = _window(item); left, right = record['edges']
    return low if low > left + EDGE else -float('inf'), high if high < right - EDGE else float('inf')


def _units(record):
    """(middle, word) of each word in source seconds; evenly spread when they have no times."""
    words = record['text'].split(); times = record['word_timings']; begin, end = record['source']
    if len(words) == len(times) and all(isinstance(w.get(k), (int, float)) for w in times for k in ('start', 'end')):
        return [begin + (w['start'] + w['end']) / 2 for w in times], words, times
    count = max(1, len(words))
    return [begin + (end - begin) * (n + .5) / count for n in range(count)], words, []


def _show(caption, record, item):
    """Give the caption what is heard of it in this clip. False when that is nothing."""
    low, high = _bounds(record, item); middles, words, times = _units(record); begin, end = record['source']
    chosen = [n for n, middle in enumerate(middles) if low - EDGE <= middle <= high + EDGE]
    if not chosen:
        return False
    first, last = max(begin, low), min(end, high)
    whole = len(chosen) == len(middles)
    start = max(0., item.start + (first - item.in_point) / item.speed)
    caption.start, caption.end = start, start + max(.05, (last - first) / item.speed)
    length = caption.end - start
    def timed(word):
        if not all(isinstance(word.get(k), (int, float)) for k in ('start', 'end')):return dict(word)
        a, b = (min(length, max(0., (begin + word[k] - first) / item.speed)) for k in ('start', 'end'))
        return dict(word, start=a, end=max(a, b))
    caption.text = record['text'] if whole else ' '.join(words[n] for n in chosen)
    caption.word_timings = [timed(w) for w in (record['word_timings'] if whole else [times[n] for n in chosen] if times else [])]
    caption.highlighted_words = list(record['highlighted_words']) if whole else [k for k, n in enumerate(chosen) if n in record['highlighted_words']]
    complete = whole and first <= begin + EDGE and last >= end - EDGE
    link = {k: v for k, v in caption.audio_link.items() if k != 'full'}
    if not complete:
        link['full'] = dict(record, shown=caption.text)
    caption.audio_link = link
    return True


def _continues(project, item, source):
    """Another clip that plays this moment of the recording at the same place (a moved cut)."""
    place = item.start + (source - item.in_point) / item.speed
    for other in project.timeline:
        if other is item or other.media_id != item.media_id or (other.track in project.audio_tracks) != (item.track in project.audio_tracks):
            continue
        low, high = _window(other)
        if low - EDGE <= source <= high + EDGE and abs(other.start + (source - other.in_point) / other.speed - place) < .02:
            return other


def trimmed(project, caption, item, state):
    """After a change to the caption's clip: None when trimming does not concern it."""
    from .caption_links import _anchor
    record = _record(caption, state); low, high = _bounds(record, item); begin, end = record['source']
    if begin >= low - EDGE and end <= high + EDGE and not caption.audio_link.get('full'):
        return None
    lost = (begin + min(end, low)) / 2 if begin < low - EDGE else (max(begin, high) + end) / 2 if end > high + EDGE else None
    if lost is not None:
        middle = (begin + end) / 2; heir = _continues(project, item, lost)
        if heir is not None:
            _anchor(caption, item if low <= middle <= high else heir); return 'kept'
    before = (caption.start, caption.end, caption.text)
    if not _show(caption, record, item):
        data = {k: v for k, v in asdict(caption).items() if k not in ('audio_link', 'start', 'end', *CONTENT)}
        item.hidden_captions = item.hidden_captions + [dict(copy.deepcopy(record), caption=data)]
        return 'hidden'
    _anchor(caption, item)
    return 'changed' if before != (caption.start, caption.end, caption.text) else 'kept'


def restore(project, items):
    """Bring back what these clips cover again, unless other captions are there by now."""
    from .caption_links import _anchor
    used = {c.id for c in project.captions}; added = set()
    for item in items:
        left = []
        for stored in item.hidden_captions:
            try:
                data = _known(Caption, stored['caption']); record = {k: v for k, v in stored.items() if k != 'caption'}
                data['style'] = CaptionStyle(**_known(CaptionStyle, data.get('style', {})))
                caption = Caption(**dict(data, start=0., end=1., text=''))
                shown = _show(caption, record, item)
            except (KeyError, TypeError, ValueError):
                continue
            if not shown:
                left.append(stored); continue
            if sum(max(0., min(c.end, caption.end) - max(c.start, caption.start)) for c in project.captions) > (caption.end - caption.start) / 2:
                continue  # Captioned anew meanwhile.
            if caption.id in used:
                caption.id = uid()
            used.add(caption.id); _anchor(caption, item); project.captions.append(caption); added.add(caption.id)
        if len(left) != len(item.hidden_captions):
            item.hidden_captions = left
    return added


def preview(view):
    """Captions disappearing and returning while the edge is still being dragged."""
    from .caption_links import follow
    view.caption_painted = None; project = view.project
    if not view.linked_selection or project.track_states.get('subtitle_1', {}).get('locked'):
        return
    if not any(c.audio_link.get('clip') in view.snapshots for c in project.captions) and not any(i.hidden_captions for i in view.snapshots.values()):
        return
    stage = copy.copy(project); known = {i.id for i in project.timeline}
    stage.timeline = [copy.copy(i) for i in project.timeline]; stage.captions = [copy.copy(c) for c in project.captions]
    stage.overwrite(view.snapshots)
    follow(stage, known); view.caption_painted = stage.captions
