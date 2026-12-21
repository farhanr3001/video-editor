"""Atomic, source-preserving timeline operations used by audio actions and menus."""
import copy
from .model import uid


def merge_ranges(ranges):
    result=[]
    for start,end in sorted(ranges):
        if end<=start:continue
        if result and start<=result[-1][1]+1e-7:result[-1]=(result[-1][0],max(end,result[-1][1]))
        else:result.append((start,end))
    return result


def complement(duration, cuts):
    cursor=0.; keep=[]
    for start,end in merge_ranges((max(0,a),min(duration,b)) for a,b in cuts):
        if start>cursor:keep.append((cursor,start))
        cursor=max(cursor,end)
    if cursor<duration:keep.append((cursor,duration))
    return keep


def fragment(item,a,b,start):
    result=copy.deepcopy(item); result.id=uid(); result.start=start; result.duration=b-a
    result.in_point=item.in_point+a*item.speed
    from .keyframes import shift
    shift(result,a)
    result.fade_in=min(result.duration,item.fade_in) if a<1e-7 else 0.
    result.fade_out=min(result.duration,item.fade_out) if b>=item.duration-1e-7 else 0.
    return result


def transition_edges(transitions,replacements,time_map=None):
    """Keep transitions attached to surviving outer edges of replaced clips.

    Each replacement stores the new clip ID and the timeline shift of its
    edge. Local packing can separate a clip from an unchanged neighbour; that
    former joining transition has no valid cut after the edit.
    """
    result=[]
    for original in transitions:
        clone=copy.deepcopy(original); deltas=[]; missing=False
        for attr,edge in (('left_item_id','left'),('right_item_id','right')):
            identifier=getattr(original,attr)
            if not identifier:continue
            replacement=replacements.get((identifier,edge),(identifier,0.))
            if replacement is None:missing=True; break
            setattr(clone,attr,replacement[0]); deltas.append(replacement[1])
        if missing:continue
        if time_map:
            clone.start=time_map(original.start)
            clone.duration=time_map(original.start+original.duration)-clone.start
            if clone.duration<.05-1e-7:continue
            clone.duration=max(.05,clone.duration)
        elif deltas:
            if max(deltas)-min(deltas)>1e-7:continue
            clone.start=max(0.,clone.start+deltas[0])
        result.append(clone)
    return result


def silence_targets(project,audio):
    """The dropped audio clip and everything linked to it, on every layer."""
    if not audio or audio.track not in project.audio_tracks:
        raise ValueError("Drop Remove Silence onto an audio clip in the timeline.")
    linked=project.linked_items(audio)
    if any(project.track_states.get(i.track,{}).get("locked") for i in linked):
        raise ValueError("Unlock all linked video and audio layers before removing silence.")
    return linked


def curse_targets(project,audio):
    """Every voice clip on the dropped clip's audio layer, plus audio linked to them."""
    if not audio or audio.track not in project.audio_tracks:
        raise ValueError("Drop Cut curse words onto an audio clip in the timeline.")
    main=[i for i in project.timeline if i.track==audio.track and (i.id==audio.id or (not i.muted and i.role not in {"music","sfx"}))]
    main.sort(key=lambda i:i.start); ids={i.id for i in main}; linked=[]
    for item in main:
        for other in project.linked_items(item):
            if other.track in project.audio_tracks and other.id not in ids:ids.add(other.id); linked.append(other)
    if any(project.track_states.get(i.track,{}).get("locked") for i in main+linked):
        raise ValueError("Unlock the audio layers first.")
    return main,linked


def continuous_runs(items):
    """Group clips that play one source without a jump, even across holes cut out of it.

    A clip with a curse word cut out is several pieces of the same recording. Listening
    to the whole recording keeps such a hole from being mistaken for dead air.
    Returns (media id, source start, source duration, timeline start, speed) per run.
    """
    runs=[]
    for item in sorted(items,key=lambda i:i.start):
        origin=item.in_point-item.start*item.speed
        last=runs[-1] if runs else None
        if last and last[0]==item.media_id and abs(last[4]-item.speed)<1e-6 and abs(last[1]-last[3]*last[4]-origin)<.002:
            last[2]=max(last[2],item.in_point+item.source_duration-last[1])
        else:runs.append([item.media_id,item.in_point,item.source_duration,item.start,item.speed])
    return [tuple(run) for run in runs]


def cut_audio(project,items,cuts):
    """Cut timeline ranges out of these audio clips. Nothing else changes or moves.

    The remaining pieces stay linked to their video, so the group still moves together.
    """
    generated=[]; replacements={}; removed=set()
    for item in items:
        keep=complement(item.duration,[(a-item.start,b-item.start) for a,b in cuts])
        if keep==[(0.,item.duration)]:continue
        removed.add(item.id); replacements[(item.id,'left')]=None; replacements[(item.id,'right')]=None
        for a,b in keep:
            clip=fragment(item,a,b,item.start+a); generated.append(clip)
            if a<1e-7:replacements[(item.id,'right')]=(clip.id,0.)
            if b>=item.duration-1e-7:replacements[(item.id,'left')]=(clip.id,0.)
    if not removed:return []
    transitions=transition_edges(project.transitions,replacements)
    project.timeline=[i for i in project.timeline if i.id not in removed]+generated
    project.transitions=transitions
    project.touch(); return [i.id for i in generated]


def pack_linked(project,audio,keep):
    """Keep only these ranges of a linked group and close it up, on every layer at once.

    Ranges are seconds from the group's earliest start. Layers may start or end at
    different times; each keeps exactly the part that lies inside a kept range.
    """
    targets=silence_targets(project,audio)
    origin=min(i.start for i in targets); length=max(i.start+i.duration for i in targets)-origin
    keep=merge_ranges((max(0,a),min(length,b)) for a,b in keep)
    if keep==[(0,length)]:return []
    generated=[]; cursor=origin; replacements={}
    for item in targets:
        replacements[(item.id,'left')]=None
        replacements[(item.id,'right')]=None
    for a,b in keep:
        group=uid()
        for item in targets:
            offset=item.start-origin; left=max(0.,a-offset); right=min(item.duration,b-offset)
            if right-left<1e-6:continue
            clip=fragment(item,left,right,cursor+offset+left-a)
            clip.group_id=group; clip.link_id=group
            generated.append(clip)
            if left<1e-7:replacements[(item.id,'right')]=(clip.id,clip.start-item.start)
            if right>=item.duration-1e-7:
                replacements[(item.id,'left')]=(clip.id,clip.start+clip.duration-item.start-item.duration)
        cursor+=b-a
    ids={i.id for i in targets}
    transitions=transition_edges(project.transitions,replacements)
    project.timeline=[i for i in project.timeline if i.id not in ids]+generated
    project.transitions=transitions
    project.touch(); return [i.id for i in generated]


def narrative_gaps(project):
    """Lowest story-video lane guides cuts; still/title/music overlays do not.

    Source audio and sound effects protect audible material inside a candidate
    gap. A long logo therefore cannot prevent closing a genuine story gap.
    """
    media={m.id:m for m in project.media}
    videos=[i for i in project.timeline if i.track in project.video_tracks and i.role not in {"title","background","facecam"} and media.get(i.media_id) and media[i.media_id].kind=="video"]
    if videos:
        content=[i for i in videos if i.role=="content"]
        candidates=content or videos
        lane=min((i.track for i in candidates),key=project.video_tracks.index)
        anchors=[i for i in videos if i.track==lane]
    else:
        audio=[i for i in project.timeline if i.track in project.audio_tracks and i.role!="music"]
        lane=min((i.track for i in audio),key=project.audio_tracks.index) if audio else None
        anchors=[i for i in audio if i.track==lane]
        if not anchors:
            lane=next((t for t in project.video_tracks if any(i.track==t for i in project.timeline)),None)
            anchors=[i for i in project.timeline if i.track==lane]
    if not anchors:return []
    end=max(i.start+i.duration for i in anchors)
    protected=anchors+[i for i in project.timeline if i.track in project.audio_tracks and i.role!="music" and not i.muted]
    return complement(end,[(i.start,i.start+i.duration) for i in protected])


def unit_key(item):return (item.group_id if item.link_id is None else item.link_id) or item.id
def several(items):return len({unit_key(i) for i in items})>1


def finish_retime(project,before,edge):
    """Settle a released speed change. Returns nothing; overwrite() still follows it.

    Several clips made longer never cover each other. Pulled from the left they also
    push everything that is in their way; from the right, other clips are covered.
    Extending or trimming an edge never comes here: it moves no other clip.
    """
    before=list(before); close_retimed(project,before,"right" if edge=="left" else "left")
    if edge=="left":push_outward(project,before)


def push_outward(project,before):
    """Move whatever several lengthened clips now cover to the right, in its old order.

    `before` holds those clips as they were. A clip in front of them is never moved:
    they keep their place behind it and grow to the right. Later clips only move as far
    as needed, so empty space is used first. Linked picture and sound move as one, and
    layers and unlinked captions over a pushed clip go with it.
    """
    olds={i.id:i for i in before}; near=.5/max(1.,project.settings.fps); units={}; lanes={}
    if not several(olds.values()):return
    if not any(i.id in olds and i.duration>olds[i.id].duration+1e-6 for i in project.timeline):return
    for item in project.timeline:
        if project.track_states.get(item.track,{}).get("locked"):continue
        old=olds.get(item.id,item); key=(item.id in olds,unit_key(old))
        unit=units.setdefault(key,dict(chosen=item.id in olds,items=[],old=[],shift=0.,hosts=[]))
        span=(old.start,old.start+old.duration); unit["items"].append(item); unit["old"].append(span)
        lanes.setdefault(item.track,[]).append((*span,item,unit))
    blocks={}                                                             # unit -> clips directly in front of its own
    for lane in lanes.values():
        lane.sort(key=lambda row:row[:2])
        for (_,end,front,owner),(start,_,item,unit) in zip(lane,lane[1:]):
            if owner is not unit and end<=start+near:blocks.setdefault(id(unit),[]).append((front,owner,item))
    rows=sorted(units.values(),key=lambda u:min(u["old"])); active=[]
    spans=sorted(((a,b,u) for u in rows if not all(i.role=="music" for i in u["items"]) for a,b in u["old"]),key=lambda s:s[:2]); n=0
    for unit in rows:
        at=min(a for a,_ in unit["old"])
        while n<len(spans) and spans[n][0]<=at+near:active.append(spans[n]); n+=1
        active=[s for s in active if s[1]>at+near]
        unit["hosts"]=[u for _,_,u in active if u is not unit and u["chosen"]==unit["chosen"]]
    for _ in range(100):
        changed=False
        for unit in rows:
            need=max([unit["shift"]]+[h["shift"] for h in unit["hosts"]]+[front.start+front.duration+owner["shift"]-item.start for front,owner,item in blocks.get(id(unit),())])
            if need>unit["shift"]+1e-6:unit["shift"]=need; changed=True
        if not changed:break
    pushed=[(a,b,u["shift"]) for u in rows if u["shift"] and not u["chosen"] for a,b in u["old"]]
    for unit in rows:
        for item in unit["items"]:item.start+=unit["shift"]
    now={i.id:(a,b,i) for u in rows for (a,b),i in zip(u["old"],u["items"])}
    for transition in project.transitions:                                # Each stays on its own cut.
        if transition.right_item_id in now:a,_,item=now[transition.right_item_id]; transition.start=max(0.,transition.start+item.start-a)
        elif transition.left_item_id in now:_,b,item=now[transition.left_item_id]; transition.start=max(0.,transition.start+item.start+item.duration-b)
    if pushed and not project.track_states.get("subtitle_1",{}).get("locked"):
        for caption in project.captions:
            if caption.audio_link:continue                                # Linked ones follow their clip by themselves.
            by=max((s for a,b,s in pushed if a-near<=caption.start<b-near),default=0.)
            caption.start+=by; caption.end+=by
    project.touch()


def close_retimed(project,before,anchor="left"):
    """Keep clips that touched before a speed change touching after it.

    `before` holds the clips as they were. Linked picture and sound move as one, the
    first clip stays put (the last one with anchor="right"), spaces that were already
    there stay, and other re-timed clips keep their place over the clip they sat on.
    """
    now={i.id:i for i in project.timeline}; units={}; right=anchor=="right"; near=.5/max(1.,project.settings.fps)
    for old in before:
        item=now.get(old.id)
        if item is None or project.track_states.get(old.track,{}).get("locked"):continue
        units.setdefault(unit_key(old),[]).append((old,item))
    if all(abs(old.speed-item.speed)<1e-9 for rows in units.values() for old,item in rows):return
    def spans(items):
        found={}
        for i in items:
            low,high=found.get(i.track,(i.start,i.start+i.duration)); found[i.track]=(min(low,i.start),max(high,i.start+i.duration))
        return found
    def whole(parts):return min(a for a,_ in parts.values()),max(b for _,b in parts.values())
    rows=sorted((dict(items=[i for _,i in pair],old=spans(o for o,_ in pair),new=spans(i for _,i in pair),joined=False) for pair in units.values()),
                key=lambda u:whole(u["old"])[1 if right else 0],reverse=right)
    def slide(unit,by):
        for item in unit["items"]:item.start+=by
        unit["new"]={t:(a+by,b+by) for t,(a,b) in unit["new"].items()}
    facing,meeting=(0,1) if right else (1,0); last={}
    for unit in rows:
        needed=[]
        for track,edges in unit["old"].items():
            previous=last.get(track)
            if previous and abs(previous["old"][track][facing]-edges[meeting])<=near:
                needed.append(previous["new"][track][facing]-unit["new"][track][meeting]); previous["joined"]=unit["joined"]=True
        if needed:slide(unit,min(needed) if right else max(needed))
        last.update(dict.fromkeys(unit["old"],unit))
    joined=[u for u in rows if u["joined"]]
    for unit in rows:
        if unit["joined"]:continue
        at=whole(unit["old"])[meeting]
        for owner in joined:
            low,high=whole(owner["old"])
            if low-1e-6<=at<=high+1e-6 and high>low:
                first,end=whole(owner["new"]); place=first+(at-low)*(end-first)/(high-low)
                slide(unit,place-whole(unit["new"])[meeting]); break
    lowest=min((i.start for u in rows for i in u["items"]),default=0.)
    if lowest<0:
        for unit in rows:slide(unit,-lowest)
    project.touch()


def delete_gaps(project,chosen=None):
    """Close every gap, or only the `chosen` (start, end) ones."""
    gaps=narrative_gaps(project)
    if chosen is not None:gaps=[gap for gap in gaps if gap in set(chosen)]
    if not gaps:return 0.,[]
    def mapped(time):return time-sum(max(0,min(time,b)-a) for a,b in gaps if time>a)
    affected=[i for i in project.timeline if i.start+i.duration>gaps[0][0]]
    if any(project.track_states.get(i.track,{}).get("locked") for i in affected) or (project.track_states.get("subtitle_1",{}).get("locked") and any(c.end>gaps[0][0] for c in project.captions)):
        raise ValueError("Unlock the affected layers before deleting gaps; nothing was changed.")
    timeline=[]; media={m.id:m for m in project.media}; replacements={}
    for item in project.timeline:
        cuts=[(a-item.start,b-item.start) for a,b in gaps]
        keep=complement(item.duration,cuts)
        if keep==[(0,item.duration)]:
            clip=copy.deepcopy(item); clip.start=mapped(item.start); timeline.append(clip); continue
        if item.role in {"title", "graphic"} or (media.get(item.media_id) and media[item.media_id].kind=="image"):
            replacements[(item.id,'left')]=None; replacements[(item.id,'right')]=None
            if mapped(item.start+item.duration)>mapped(item.start):
                clip=copy.deepcopy(item); clip.start=mapped(item.start); clip.duration=mapped(item.start+item.duration)-clip.start
                from .keyframes import clean
                clip.keyframes=clean({name:[dict(k,time=mapped(item.start+k['time'])-clip.start) for k in keys] for name,keys in item.keyframes.items()})
                clip.fade_in=min(clip.fade_in,clip.duration); clip.fade_out=min(clip.fade_out,clip.duration); timeline.append(clip)
                replacements[(item.id,'right')]=(clip.id,clip.start-item.start)
                replacements[(item.id,'left')]=(clip.id,clip.start+clip.duration-item.start-item.duration)
        else:
            replacements[(item.id,'left')]=None; replacements[(item.id,'right')]=None
            for a,b in keep:
                clip=fragment(item,a,b,mapped(item.start+a)); timeline.append(clip)
                if a<1e-7:replacements[(item.id,'right')]=(clip.id,clip.start-item.start)
                if b>=item.duration-1e-7:
                    replacements[(item.id,'left')]=(clip.id,clip.start+clip.duration-item.start-item.duration)
    captions=[]
    for original in project.captions:
        cap=copy.deepcopy(original); cap.start=mapped(cap.start); cap.end=mapped(cap.end)
        for word in cap.word_timings:
            word['start']=mapped(original.start+word['start'])-cap.start
            word['end']=mapped(original.start+word['end'])-cap.start
        if cap.end>cap.start:captions.append(cap)
    transitions=transition_edges(project.transitions,replacements,mapped)
    project.timeline=timeline; project.captions=captions; project.transitions=transitions; project.playhead=mapped(project.playhead)
    project.mark_in=mapped(project.mark_in); project.mark_out=mapped(project.mark_out); project.touch()
    return sum(b-a for a,b in gaps),gaps
