"""Captions that stay with the audio they were made from.

Each linked caption remembers its clip, where that clip was, and where the caption
was. After any edit the two are compared once: if the clip changed and the caption
did not, the caption goes wherever its words went. If the caption changed and its
clip did not, someone placed it by hand, so it is released from the audio. If both
changed, the edit already moved them together and the link takes the new position.
That one rule covers moves, trims, splits, retiming, ripple edits, Remove Silence
and edits made through MCP, without each tool having to know about captions.
"""

import copy

TOLERANCE = 1e-6


def _state(item):
    return [item.start, item.in_point, item.speed, item.media_id, item.duration]


def _same(a, b):
    return a[3] == b[3] and all(abs(x - y) < TOLERANCE for x, y in zip(a[:3], b[:3])) and abs(a[4] - b[4]) < TOLERANCE


def _anchor(caption, item):
    link = dict(clip=item.id, state=_state(item), at=[caption.start, caption.end])
    if caption.audio_link.get('full'):
        link['full'] = caption.audio_link['full']
    if caption.audio_link != link:
        caption.audio_link = link


def _covered(project, caption, at):
    """Only shortened because another caption was put over its edge."""
    if caption.start < at[0] - TOLERANCE or caption.end > at[1] + TOLERANCE:
        return False
    others = [c for c in project.captions if c is not caption]
    left = abs(caption.start - at[0]) < TOLERANCE or any(abs(c.end - caption.start) < 1e-4 for c in others)
    return left and (abs(caption.end - at[1]) < TOLERANCE or any(abs(c.start - caption.end) < 1e-4 for c in others))


def carry(source, *pieces):
    """Captions made out of a linked one stay linked at their own position."""
    source = {k: v for k, v in source.items() if k != 'full'} if source else {}
    for piece in pieces:
        piece.audio_link = dict(copy.deepcopy(source), at=[piece.start, piece.end]) if source else {}


def speech_clips(project):
    """Audible clips that can carry a voice: audio layers, or video when there are none."""
    def voice(item):
        media = project.media_by_id(item.media_id)
        return bool(media and media.has_audio) and (item.role in {'source_audio', 'dialogue'} or media.kind == 'video' or item.role == 'normal')
    def audible(item):
        return not item.muted and not project.track_states.get(item.track, {}).get('muted') and voice(item)
    return ([i for i in project.timeline if i.track in project.audio_tracks and audible(i)]
            or [i for i in project.timeline if i.track in project.video_tracks and audible(i)])


def link(project, captions, clips=None):
    """Attach captions to the clip playing under them. Returns how many were linked."""
    clips = speech_clips(project) if clips is None else clips; count = 0
    for caption in captions:
        def shared(item):
            return min(caption.end, item.start + item.duration) - max(caption.start, item.start)
        best = max(clips, key=shared, default=None)
        if best is not None and shared(best) > 0:
            _anchor(caption, best); count += 1
    return count


def unlink(captions):
    count = 0
    for caption in captions:
        if caption.audio_link:
            caption.audio_link = {}; count += 1
    return count


def follow(project, known=None, enabled=True):
    """Reconcile after an edit. `known` are the clip ids that existed before it."""
    from . import caption_trim
    linked = [c for c in project.captions if c.audio_link]
    stored = [i for i in project.timeline if i.hidden_captions]
    if not linked and not stored:
        return set()
    if project.track_states.get('subtitle_1', {}).get('locked'):
        enabled = False  # A locked or hidden caption layer never moves.
    items = {i.id: i for i in project.timeline}; fresh = {}
    for item in project.timeline:
        if known is None or item.id not in known:
            fresh.setdefault(item.media_id, []).append(item)
    moved = set(); hidden = set()
    for caption in linked:
        data = caption.audio_link
        try:
            clip, state, at = data['clip'], data['state'], data['at']; start, in_point, speed, media, _ = state
        except (KeyError, TypeError, ValueError):
            caption.audio_link = {}; continue
        item = items.get(clip)
        others = [i for i in fresh.get(media, []) if i.id != clip]
        # A new picture half of the same recording is not where the voice went.
        if item is not None:others = [i for i in others if (i.track in project.audio_tracks) == (item.track in project.audio_tracks)]
        elif any(i.track in project.audio_tracks for i in others):others = [i for i in others if i.track in project.audio_tracks]
        pieces = ([item] if item is not None and item.media_id == media else []) + others
        def holder(source, where):
            inside = [i for i in pieces if i.in_point - 1e-4 <= source < i.in_point + i.source_duration - 1e-4]
            return next((i for i in inside if i.id == clip), None) or min(inside, key=lambda i: abs(i.start + (source - i.in_point) / i.speed - where), default=None)
        middle = (caption.start + caption.end) / 2
        touched = any(abs(a - b) > TOLERANCE for a, b in zip(at, (caption.start, caption.end)))
        if touched or not enabled:
            if touched and item is not None and _same(state, _state(item)) and not _covered(project, caption, at):
                pasted = [i for i in others if i.start - 1e-4 <= middle < i.start + i.duration + 1e-4
                          and abs(i.in_point + (middle - i.start) * i.speed - in_point - (sum(at) / 2 - start) * speed) < .05]
                if pasted:_anchor(caption, pasted[0])  # Copied together with its clip.
                else:caption.audio_link = {}  # Moved or resized by hand.
                continue
            # Already placed by this edit, or not following: take the clip under it now.
            here = [i for i in pieces if i.start - 1e-4 <= middle < i.start + i.duration + 1e-4]
            target = next((i for i in here if i.id == clip), here[0] if here else item)
            if target is None:caption.audio_link = {}
            else:_anchor(caption, target)
            continue
        if item is not None and _same(state, _state(item)):
            if holder(in_point + (middle - start) * speed, middle) is item:
                continue  # Otherwise its words are in a new piece, or were cut out.
        if item is not None and item.media_id == media and not others:
            outcome = caption_trim.trimmed(project, caption, item, state)
            if outcome == 'hidden':
                hidden.add(caption.id); continue
            if outcome:
                if outcome == 'changed':moved.add(caption.id)
                continue
        if item is not None and item.media_id != media:
            # Its file was swapped (Vocal Only, relink): the same words at the same place.
            shift = item.start - start; ratio = speed / item.speed
            place = lambda value: start + shift + (value - start) * ratio
            target = item
        else:
            if not pieces:
                caption.audio_link = {}; continue
            ordered = sorted(pieces, key=lambda i: i.in_point)
            def place(value):
                source = in_point + (value - start) * speed; inside = holder(source, value)
                if inside is not None:
                    return inside.start + (source - inside.in_point) / inside.speed
                before = [i for i in ordered if i.in_point + i.source_duration <= source + 1e-4]; after = [i for i in ordered if i.in_point > source]
                if not before:
                    return after[0].start + (source - after[0].in_point) / after[0].speed if after else value
                last = before[-1]; result = last.start + (source - last.in_point) / last.speed
                # Inside a piece that was cut out and closed up: the join is the place.
                return min(result, after[0].start) if after and after[0].start >= last.start else result
            target = holder(in_point + (middle - start) * speed, middle) or holder(in_point + (caption.start - start) * speed, caption.start) or item or ordered[0]
        began, ended = place(caption.start), place(caption.end)
        ratio = speed / target.speed
        if ended - began < .05:
            ended = began + max(.05, (caption.end - caption.start) * ratio)
        began = max(0., began); ended = max(began + .05, ended)
        if abs(began - caption.start) > TOLERANCE or abs(ended - caption.end) > TOLERANCE:
            words = []
            for word in caption.word_timings:
                if not all(isinstance(word.get(k), (int, float)) for k in ('start', 'end')):words.append(word); continue
                a = max(0., place(caption.start + word['start']) - began); b = min(ended - began, place(caption.start + word['end']) - began)
                words.append(dict(word, start=min(a, ended - began), end=max(min(a, ended - began), b)))
            caption.word_timings = words; caption.start, caption.end = began, ended; moved.add(caption.id)
        _anchor(caption, target)
    if hidden:
        project.captions = [c for c in project.captions if c.id not in hidden]
    if enabled and stored:
        moved |= caption_trim.restore(project, stored)
    if moved:
        project.overwrite_captions(moved)
    return moved | hidden


def split(project, clips, at):
    """Cut the captions of these clips where the clips were cut. Each half keeps its own words.

    A caption whose words all fall on one side stays whole: half a word cannot be read."""
    if project.track_states.get('subtitle_1', {}).get('locked'):
        return
    from .range_edit import split_caption_at
    result = []
    for caption in project.captions:
        inside = caption.audio_link.get('clip') in clips and caption.start + .05 < at < caption.end - .05
        pieces = split_caption_at(caption, at) if inside else []
        result.extend(pieces if len(pieces) == 2 else [caption])
    project.captions = result


def preview(view, delta):
    """Show linked captions moving with the clips while they are being dragged."""
    captions = [c for c in view.project.captions if c.audio_link.get('clip') in view.snapshots]
    if not captions or view.alt_drag or not view.linked_selection or view._state('subtitle_1').get('locked'):
        return
    view.caption_preview = []
    for caption in captions:
        ghost = copy.copy(caption); ghost.start += delta; ghost.end += delta; view.caption_preview.append(ghost)
    stage = copy.copy(view.project); moving = {c.id for c in captions}
    stage.captions = [c for c in view.project.captions if c.id not in moving] + view.caption_preview
    stage.overwrite_captions(moving, notify=False); view.caption_painted = stage.captions
