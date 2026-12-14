"""Edits on many clips at once, shared by the MCP batch and the timeline menus.

Every function changes the project it is given and nothing else, refuses before it
would overwrite a clip that was not part of the edit (unless told to), and carries
linked clips, transitions and the captions linked to moved audio along.
"""
import copy

from .model import uid

NEAR = 1e-6
SUBTITLES = 'subtitle_1'


def _locked(project, track):
    return bool(project.track_states.get(track, {}).get('locked'))


def _key(item):
    return item.group_id if item.link_id is None else item.link_id


def number(value, name, low=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(name + ' must be a number (seconds)')
    if low is not None and value < low:
        raise ValueError(f'{name} must be at least {low:g}')
    return float(value)


def _tracks(project, tracks):
    if tracks is None:
        return None
    if not isinstance(tracks, list) or not tracks:
        raise ValueError('tracks must be a nonempty list of track IDs')
    unknown = set(tracks) - {*project.video_tracks, *project.audio_tracks, SUBTITLES}
    if unknown:
        raise ValueError('Unknown track: ' + ', '.join(sorted(map(str, unknown))))
    locked = [t for t in tracks if _locked(project, t)]
    if locked:
        raise ValueError('Unlock or show these tracks first: ' + ', '.join(locked))
    return set(tracks)


def _rows(project, ids, collection, kind):
    if not isinstance(ids, list):
        raise ValueError(f'{kind} IDs must be a list')
    known = {row.id: row for row in collection}
    missing = [i for i in ids if i not in known]
    if missing:
        raise ValueError(f'Unknown {kind}: ' + ', '.join(map(str, missing[:5])))
    return [known[i] for i in dict.fromkeys(ids)]


def _with_links(project, items):
    """The clips linked to these ones too; a linked clip on a locked track stops the edit."""
    keys = {_key(i) for i in items} - {'', None}; ids = {i.id for i in items}
    return [i for i in project.timeline if i.id in ids or _key(i) in keys]


def _unlock_check(project, items, captions=()):
    locked = sorted({i.track for i in items if _locked(project, i.track)})
    if captions and _locked(project, SUBTITLES):
        locked.append(SUBTITLES)
    if locked:
        raise ValueError('Unlock or show these tracks first: ' + ', '.join(locked))


def _collisions(project, placed, captions):
    """Clips and captions outside the edit that the placed ones now lie over."""
    hits = [i.id for i in project.timeline if i.id not in placed
            and any(p.track == i.track and i.start < p.start + p.duration - 1e-4 and i.start + i.duration > p.start + 1e-4
                    for p in placed.values())]
    hits += [c.id for c in project.captions if c.id not in captions
             and any(c.start < p.end - 1e-4 and c.end > p.start + 1e-4 for p in captions.values())]
    return hits


def _settle(project, placed, captions, overwrite):
    """Refuse, or cut away what lies under, exactly like a drag on the timeline."""
    hits = _collisions(project, placed, captions)
    if hits and not overwrite:
        raise ValueError(f'This would cover {len(hits)} clip(s) or caption(s) that are not part of the edit '
                         f'({", ".join(hits[:5])}). Include them, choose another time, or pass overwrite=true to cut them away.')
    if hits:
        if placed:project.overwrite(set(placed))
        if captions:project.overwrite_captions(set(captions))
    return hits


def shift(project, deltas, caption_deltas=None, overwrite=False, loose_transitions=None):
    """Move clips by their own delta, with their transitions and linked captions."""
    from .timeline_actions import transition_edges
    caption_deltas = dict(caption_deltas or {})
    items = {i.id: i for i in project.timeline if i.id in deltas}
    if not _locked(project, SUBTITLES):
        for caption in project.captions:
            if caption.audio_link.get('clip') in deltas:
                caption_deltas.setdefault(caption.id, deltas[caption.audio_link['clip']])
    captions = {c.id: c for c in project.captions if c.id in caption_deltas}
    _unlock_check(project, items.values(), captions)
    if any(i.start + deltas[i.id] < -NEAR for i in items.values()) or any(c.start + caption_deltas[c.id] < -NEAR for c in captions.values()):
        raise ValueError('The move would start before the beginning of the timeline')
    before = {t.id for t in project.transitions}; loose = loose_transitions or {}
    edges = {(key, edge): (key, delta) for key, delta in deltas.items() for edge in ('left', 'right')}
    for item in items.values():
        item.start = max(0., item.start + deltas[item.id])
    for caption in captions.values():
        length = caption.end - caption.start
        caption.start = max(0., caption.start + caption_deltas[caption.id]); caption.end = caption.start + length
    project.transitions = transition_edges(project.transitions, edges)
    for transition in project.transitions:
        if transition.id in loose and not (transition.left_item_id or transition.right_item_id):
            transition.start = max(0., transition.start + loose[transition.id])
    hits = _settle(project, items, captions, overwrite)
    project.touch()
    return dict(clips_moved=len(items), captions_moved=len(captions), covered=len(hits),
                transitions_removed=len(before - {t.id for t in project.transitions}))


def move(project, delta, ids=(), caption_ids=(), start=None, tracks=None, linked=True, overwrite=False):
    """Move the named clips and captions, or everything that begins at or after a time."""
    delta = number(delta, 'delta')
    if start is None:
        if tracks is not None:
            raise ValueError('tracks only applies together with from')
        items = _rows(project, list(ids), project.timeline, 'clip')
        captions = _rows(project, list(caption_ids), project.captions, 'caption')
        if not items and not captions:
            raise ValueError('Name clips (ids) or captions (caption_ids), or pass from')
        if linked:
            items = _with_links(project, items)
        return shift(project, {i.id: delta for i in items}, {c.id: delta for c in captions}, overwrite)
    if ids or caption_ids:
        raise ValueError('Use either ids/caption_ids or from, not both')
    start = number(start, 'from', 0.); chosen = _tracks(project, tracks)
    late = [i for i in project.timeline if i.start >= start - NEAR and (chosen is None or i.track in chosen)]
    items = [i for i in late if not _locked(project, i.track)]
    captions = [c for c in project.captions if c.start >= start - NEAR and not _locked(project, SUBTITLES)
                and (chosen is None or SUBTITLES in chosen)]
    loose = {t.id: delta for t in project.transitions if t.start >= start - NEAR and not _locked(project, t.track)
             and (chosen is None or t.track in chosen)}
    if not items and not captions:
        raise ValueError('Nothing starts at or after that time on the chosen tracks')
    result = shift(project, {i.id: delta for i in items}, {c.id: delta for c in captions}, overwrite, loose)
    result['locked_tracks_not_moved'] = sorted({i.track for i in late if _locked(project, i.track)}
                                               | ({SUBTITLES} if _locked(project, SUBTITLES) and any(c.start >= start - NEAR for c in project.captions) else set()))
    return result


def insert_space(project, at, duration, tracks=None):
    """Open an empty stretch: clips and captions crossing the time are split there."""
    at = number(at, 'at', 0.); duration = number(duration, 'duration', .01); chosen = _tracks(project, tracks)
    def included(track):
        return not _locked(project, track) and (chosen is None or track in chosen)
    known = {i.id for i in project.timeline}
    crossing = [i.id for i in project.timeline if included(i.track) and i.start + .03 < at < i.start + i.duration - .03]
    if crossing:
        # Pieces on other chosen tracks are in the list already; leave the rest whole.
        project.split_selection(crossing, at, linked=chosen is None)
    if included(SUBTITLES):
        from .range_edit import split_caption_at
        for caption in list(project.captions):
            if caption.start + .02 < at < caption.end - .02:
                project.captions = [c for c in project.captions if c.id != caption.id] + split_caption_at(caption, at)
    # A clip that begins a hair before the time still belongs to what follows it.
    items = [i for i in project.timeline if included(i.track) and i.start >= at - .03 - NEAR and i.start + i.duration > at + .03]
    captions = [c for c in project.captions if included(SUBTITLES) and c.start >= at - .02 - NEAR and c.end > at + .02]
    if not items and not captions:
        raise ValueError('Nothing follows that time on the chosen tracks')
    from .caption_links import follow
    follow(project, known)  # Give split captions their new piece before anything moves.
    loose = {t.id: duration for t in project.transitions if included(t.track) and t.start >= at - NEAR}
    result = shift(project, {i.id: duration for i in items}, {c.id: duration for c in captions}, False, loose)
    result.update(clips_split=len(crossing), locked_tracks_not_moved=sorted(
        {i.track for i in project.timeline if _locked(project, i.track) and i.start + i.duration > at}))
    return result


def close_gaps(project, track, start=None, end=None, longest=None, overwrite=False):
    """Pull the clips of one layer together. Holes inside linked audio (cut words) stay."""
    if track not in project.video_tracks + project.audio_tracks:
        raise ValueError('Close gaps needs a video or audio track')
    if _locked(project, track):
        raise ValueError('Unlock or show this track first: ' + track)
    start = None if start is None else number(start, 'start', 0.); end = None if end is None else number(end, 'end', 0.)
    longest = None if longest is None else number(longest, 'max_gap', 0.)
    lane = sorted((i for i in project.timeline if i.track == track), key=lambda i: i.start)
    deltas = {}; shift_by = 0.; closed = []; reach = start if start is not None else (lane[0].start if lane else 0.); last = None
    for item in lane:
        if item.start + item.duration <= (start or 0.) + NEAR:
            last = item; continue
        gap = item.start - reach
        deliberate = last is not None and _key(last) and _key(last) == _key(item)
        if gap > 1e-4 and not deliberate and (end is None or item.start <= end + NEAR) and (longest is None or gap <= longest + NEAR):
            shift_by -= gap; closed.append([round(reach, 3), round(item.start, 3)])
        if shift_by:
            deltas[item.id] = shift_by
        if item.start + item.duration > reach:
            reach = item.start + item.duration; last = item
    if not closed:
        return dict(gaps_closed=0, seconds_removed=0., clips_moved=0)
    by_key = {_key(i): deltas[i.id] for i in lane if i.id in deltas and _key(i)}
    for item in project.timeline:
        if item.track != track and _key(item) in by_key:
            deltas[item.id] = by_key[_key(item)]
    result = shift(project, deltas, None, overwrite)
    result.update(track=track, gaps_closed=len(closed), closed=closed, seconds_removed=round(-shift_by, 3))
    return result


def duplicate(project, ids=(), caption_ids=(), start=None, linked=True, overwrite=False):
    """Copy clips with their links, transitions and captions; the earliest copy lands at `start`."""
    from .caption_links import carry
    items = _rows(project, list(ids), project.timeline, 'clip')
    captions = _rows(project, list(caption_ids), project.captions, 'caption')
    if not items and not captions:
        raise ValueError('Name clips (ids) or captions (caption_ids) to duplicate')
    if linked:
        items = _with_links(project, items)
    _unlock_check(project, items, captions)
    sources = {i.id for i in items}; chosen = {c.id for c in captions}
    if not _locked(project, SUBTITLES):
        captions += [c for c in project.captions if c.id not in chosen and c.audio_link.get('clip') in sources]
    first = min([i.start for i in items] + [c.start for c in captions])
    last = max([i.start + i.duration for i in items] + [c.end for c in captions])
    delta = (last if start is None else number(start, 'start', 0.)) - first
    new = {}; links = {}; groups = {}; copies = {}; texts = {}
    for item in items:
        clone = copy.deepcopy(item); clone.id = new[item.id] = uid(); clone.start = max(0., clone.start + delta)
        key = _key(item); clone.link_id = links.setdefault(key, uid()) if key else ''
        clone.group_id = groups.setdefault(item.group_id, uid()); copies[clone.id] = clone
    for caption in captions:
        clone = copy.deepcopy(caption); clone.id = uid(); clone.start = max(0., clone.start + delta); clone.end += delta
        clone.audio_link = {}; source = caption.audio_link
        if source.get('clip') in new:
            owner = copies[new[source['clip']]]; state = list(source['state']); state[0] = owner.start
            carry(dict(source, clip=owner.id, state=state), clone)
        texts[clone.id] = clone
    for transition in list(project.transitions):
        ends = [x for x in (transition.left_item_id, transition.right_item_id) if x]
        if ends and all(x in new for x in ends):
            clone = copy.deepcopy(transition); clone.id = uid(); clone.start = max(0., clone.start + delta)
            clone.left_item_id = new.get(transition.left_item_id, ''); clone.right_item_id = new.get(transition.right_item_id, '')
            project.transitions.append(clone)
    project.timeline.extend(copies.values()); project.captions.extend(texts.values())
    hits = _settle(project, copies, texts, overwrite); project.touch()
    return [*copies, *texts], dict(clips=len(copies), captions=len(texts), covered=len(hits), id_map=new)


def rename_compound(project, media_id, name):
    """Rename a compound without throwing its prepared preview away."""
    import os
    from pathlib import Path
    from .compounds import asset_path
    item = project.item_by_id(media_id)
    media = project.media_by_id(media_id) or (project.media_by_id(item.media_id) if item else None)
    if media is None or not media.compound:
        raise ValueError('Not a compound clip: ' + str(media_id))
    name = str(name or '').strip()[:120]
    if not name:
        raise ValueError('Give the compound a name')
    old = Path(media.path) if media.path else None; current = asset_path(media)
    media.compound = copy.deepcopy(media.compound); media.compound['name'] = name; media.name = name
    target = asset_path(media)
    if old is not None and old == current and old.is_file() and not target.exists():
        try:os.link(old, target)
        except OSError:pass  # It is simply prepared again.
    media.path = str(target); project.touch()
    return dict(media_id=media.id, name=name)
