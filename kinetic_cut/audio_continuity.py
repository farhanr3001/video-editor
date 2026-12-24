"""Runtime-only continuous audio spans; blade cuts never restart a source.

The editable clips remain independent. Only playback/export see a joined span,
and only when both timeline and source samples are continuous with unchanged
processing. Deleted source ranges and real timeline gaps always remain separate.
"""
import copy


def compatible(left, right):
    return (left.track == right.track and left.media_id == right.media_id
            and not left.muted and not right.muted
            and abs(left.start + left.duration - right.start) < 1e-7
            and abs(left.in_point + left.source_duration - right.in_point) < 1e-7
            and left.speed == right.speed and left.role == right.role
            and left.gain_db == right.gain_db and left.pan == right.pan
            and left.ear_left == right.ear_left and left.ear_right == right.ear_right
            and left.pitch_semitones == right.pitch_semitones
            and left.pitch_cents == right.pitch_cents
            and left.effects == right.effects
            and not left.keyframes and not right.keyframes
            and not left.fade_out and not right.fade_in)


def spans(project):
    """Map clip IDs to shared, detached spans. No project edits or file I/O."""
    tracks = {}
    for item in project.timeline:
        if item.track in project.audio_tracks:
            tracks.setdefault(item.track, []).append(item)
    result = {}
    for items in tracks.values():
        items.sort(key=lambda item: (item.start, item.id))
        current = None
        for item in items:
            if current is not None and compatible(current, item):
                current.duration = round(item.start + item.duration - current.start, 9)
                current.fade_out = item.fade_out
            else:
                current = copy.copy(item)
                # Source-cache signatures must also stay identical after cuts.
                # A sub-nanosecond sum error is far below one audio sample,
                # but its repr otherwise creates a different prepared file.
                current.duration = round(float(current.duration), 9)
            result[item.id] = current
    return result


def cached_spans(project, previous=None):
    revision = (id(project), project.__dict__.get('_edit_revision', 0))
    if previous is not None and previous[0] == revision:
        return previous[1], previous
    values = spans(project)
    return values, (revision, values)


def interval_key(item):
    # Stable through a blade cut, including ordinary floating-point roundoff.
    # A trim, new run or removed interval still gets a different identity.
    return item.id, round(item.in_point, 9), round(item.duration, 9)


def export_items(project):
    joined = spans(project)
    seen = set()
    for original in project.timeline:
        item = joined.get(original.id)
        if item is not None and id(item) not in seen:
            seen.add(id(item))
            yield item
