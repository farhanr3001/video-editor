"""Editable nested timelines, stored with their media asset; lossless render caches."""
import contextlib,copy,hashlib,json,threading,time
from pathlib import Path
from .model import Project,MediaItem,TimelineItem,Transform,uid

def content(project):
    data=project.to_dict()
    for name in ('path','playhead','created_at','modified_at','mark_in','mark_out'):data.pop(name,None)
    return data

def validate(data,ancestors=()):
    if len(ancestors)>=8:raise ValueError('Compound nesting is limited to eight levels.')
    if not isinstance(data,dict):raise ValueError('Invalid compound timeline.')
    for media in data.get('media',[]):
        if media.get('compound'):
            if media['id'] in ancestors:raise ValueError('A compound cannot contain itself.')
            validate(media['compound'],ancestors+(media['id'],))

def needs_alpha(project,media):
    """Whether anything can show through this compound where it is used.

    Without something behind it, an empty area is black either way, so the graphics
    card can render an ordinary movie instead of a slow transparent one.
    """
    order={t:n for n,t in enumerate(project.video_tracks)}
    shown=[i for i in project.timeline if i.track in order and not i.muted and project.track_states.get(i.track,{}).get('visible',True)]
    covered=None
    for item in shown:
        if item.media_id!=media.id:continue
        if item.composite_mode!='Normal':return True
        if any(order[i.track]<order[item.track] and i.start<item.start+item.duration-1e-6 and i.start+i.duration>item.start+1e-6 for i in shown):
            if covered is None:covered=fills_frame(Project.from_dict(media.compound))
            if not covered:return True
    return False

def fills_frame(child):
    """Whether solid pictures cover the whole frame for the whole duration."""
    from .exporter import _target_size
    width,height=child.settings.width,child.settings.height; solid=[]
    for i in child.timeline:
        m=child.media_by_id(i.media_id)
        if i.track not in child.video_tracks or i.muted or not child.track_states.get(i.track,{}).get('visible',True) or not m or m.kind!='video':continue
        if i.role in ('title','graphic') or m.compound or m.has_alpha or i.opacity<100 or i.fade_in or i.fade_out or i.keyframes or i.crop_softness or i.composite_mode!='Normal' or any(e.get('enabled',True) for e in i.effects):continue
        t=i.transform
        if i.role=='background':solid.append((i.start,i.start+i.duration,0,0,width,height)); continue
        if t.rotation or t.pitch or t.yaw or t.shape=='circle' or t.anchor_x or t.anchor_y or i.retain_image_position:continue
        w,h=_target_size(i,m,width,.92 if i.role=='facecam' else 1.,height)
        x,y=t.x*width-w/2,t.y*height-h/2; solid.append((i.start,i.start+i.duration,x,y,x+w,y+h))
    if child.transitions:return False
    half=.5/child.settings.fps; cuts=sorted({0.,child.duration,*(v for s in solid for v in s[:2])})
    for a,b in zip(cuts,cuts[1:]):
        if b-a<half or a>=child.duration-half:continue
        live=[s[2:] for s in solid if s[0]<=a+half and s[1]>=b-half]
        xs=sorted({0.,float(width),*(min(width,max(0,v)) for s in live for v in (s[0],s[2]))}); ys=sorted({0.,float(height),*(min(height,max(0,v)) for s in live for v in (s[1],s[3]))})
        for x0,x1 in zip(xs,xs[1:]):
            for y0,y1 in zip(ys,ys[1:]):
                if x1-x0>1 and y1-y0>1 and not any(s[0]<=(x0+x1)/2<=s[2] and s[1]<=(y0+y1)/2<=s[3] for s in live):return False
    return True

def graphics_encoder(ffmpeg='ffmpeg'):
    """Asked on the window's own thread, so the driver file is looked up, not tried."""
    import os
    return os.name=='nt' and Path(os.environ.get('SystemRoot','C:/Windows'),'System32','nvEncodeAPI64.dll').is_file()

def asset_path(media):
    """The preview file for this compound in its current form, solid or transparent."""
    path=cache_path(media.compound)
    if not media.has_alpha:return path.with_name(path.stem+'-solid.mkv')
    from .matte import path_for
    return path_for(path) if graphics_encoder() else path

def audio_path(media):
    path=cache_path(media.compound)
    return path.with_name(path.stem+'-audio.mkv')

_reuse=threading.local()
@contextlib.contextmanager
def reusing(known):
    """Within this block, ask `known` first: naming a large compound's file takes a while."""
    previous=getattr(_reuse,'known',None); _reuse.known=known
    try:yield
    finally:_reuse.known=previous

def cache_path(data,_include_history=False):
    known=getattr(_reuse,'known',None)
    if known is None or _include_history:return _cache_path(data,_include_history)
    row=known.get(id(data)); now=time.monotonic()
    # Short, because a source file inside may be replaced outside the editor.
    if row is None or row[0] is not data or now>row[1]:
        for key in [k for k,r in known.items() if now>r[1]]:known.pop(key)
        row=known[id(data)]=(data,now+3.,_cache_path(data))
    return row[2]

def _cache_path(data,_include_history=False):
    from .config import CACHE_DIR
    validate(data)
    stamps=[]
    def sources(body):
        for item in body.get('timeline',body.get('items',[])):
            scene=item.get('graphic_data',{}).get('scene',{})
            paths=[c.get('source','') for c in scene.get('sound_cues',[])]
            paths += [n.get('source','') for n in scene.get('nodes',[]) if n.get('kind')=='image']
            for path in paths:
                if not path:continue
                try:
                    stat=Path(path).stat(); stamps.append((path,stat.st_size,stat.st_mtime_ns))
                except OSError:stamps.append((path,'missing'))
        for m in body.get('media',[]):
            if m.get('compound'):sources(m['compound'])
            elif m.get('path'):
                try:
                    s=Path(m['path']).stat(); stamps.append((m['path'],s.st_size,s.st_mtime_ns))
                except OSError:stamps.append((m['path'],'missing'))
    sources(data)
    canonical=copy.deepcopy(data)
    def nonvisual(body):
        if 'render_history' in body:body['render_history']=[]
        for media in body.get('media',[]):
            if media.get('compound'):nonvisual(media['compound'])
    if not _include_history:nonvisual(canonical)
    key=hashlib.sha256(json.dumps((canonical,stamps,'compound-alpha-v3'),sort_keys=True).encode()).hexdigest()
    return CACHE_DIR/'compounds'/(key+'.mkv')

def first_child_thumbnail(child):
    visual_items=sorted([i for i in child.timeline if i.track in child.video_tracks],key=lambda i:i.start)
    for item in visual_items:
        m=child.media_by_id(item.media_id)
        if m:
            if m.thumbnail and Path(m.thumbnail).exists():return m.thumbnail
            if m.kind=='image' and Path(m.path).exists():return m.path
    for m in child.media:
        if m.thumbnail and Path(m.thumbnail).exists():return m.thumbnail
        if m.kind=='image' and Path(m.path).exists():return m.path
    return ''

def update_asset(media,child):
    media.compound=content(child); validate(media.compound,(media.id,))
    media.duration=child.duration; media.width=child.settings.width; media.height=child.settings.height
    media.fps=child.settings.fps; target=asset_path(media); media.path=str(target)
    if target.is_file():
        from .media import make_thumbnail
        media.thumbnail=make_thumbnail(str(target),'video')
    if not media.thumbnail or not Path(media.thumbnail).exists():
        media.thumbnail=first_child_thumbnail(child)
    from .motion_audio import project_cues
    media.has_audio=any(i.track in child.audio_tracks for i in child.timeline) or bool(project_cues(child)[0])

def create(project,item_ids,caption_ids,name):
    item_ids=set(item_ids); caption_ids=set(caption_ids)
    if not project.track_states.get('subtitle_1',{}).get('locked'):
        # Captions linked to a chosen clip belong to it, selected or not.
        caption_ids|={c.id for c in project.captions if c.audio_link.get('clip') in item_ids}
    selected=[i for i in project.timeline if i.id in item_ids]
    captions=[c for c in project.captions if c.id in caption_ids]
    if not selected and not captions:raise ValueError('Select clips or captions first.')
    if any(project.track_states.get(i.track,{}).get('locked') for i in selected) or captions and project.track_states.get('subtitle_1',{}).get('locked'):
        raise ValueError('Unlock the selected tracks first.')
    start=min([i.start for i in selected]+[c.start for c in captions])
    end=max([i.start+i.duration for i in selected]+[c.end for c in captions])
    remaining=[i for i in project.timeline if i not in selected]
    selected_ids={i.id for i in selected}; selected_tracks={i.track for i in selected}
    def contained(transition):return transition.start>=start-1e-7 and transition.end<=end+1e-7
    transferred=set()
    boundaries=[]
    for transition in project.transitions:
        references={x for x in (transition.left_item_id,transition.right_item_id) if x}
        if ((references and references<=selected_ids) or (not references and transition.track in selected_tracks)) and contained(transition):
            transferred.add(transition.id)
        elif references.intersection(selected_ids):boundaries.append(transition)
    # A transition to an unselected neighbour can stay on the outer compound
    # edge, provided it is still on the same compositing lane. Reject unsupported
    # interior/cross-lane edges before adding lanes or changing the parent.
    chosen=[i.track for i in selected if i.track in project.video_tracks]
    outer_lane=max(chosen,key=project.video_tracks.index) if chosen else project.video_tracks[-1]
    new_lane=project.track_states.get(outer_lane,{}).get('locked') or any(i.track==outer_lane and i.start<end and i.start+i.duration>start for i in remaining)
    for transition in boundaries:
        if new_lane or transition.track!=outer_lane:
            raise ValueError('Select both sides of the transition, or keep its clips on the same outer lane before creating a compound.')
        left=project.item_by_id(transition.left_item_id); right=project.item_by_id(transition.right_item_id)
        if (left and left.id in selected_ids and abs(left.start+left.duration-end)>1e-7) or (right and right.id in selected_ids and abs(right.start-start)>1e-7):
            raise ValueError('Select both sides of an interior transition before creating a compound.')
    child=project.active_snapshot(); child.name=name.strip() or 'Compound Clip'; child.path=''; child.playhead=0
    child.timeline=[copy.deepcopy(i) for i in selected]; child.captions=[copy.deepcopy(c) for c in captions]
    # Parent transitions use parent time and clip identities. Only complete
    # selected edges belong inside the child; unrelated transitions must remain
    # outside or they extend child duration and target absent clips.
    child.transitions=[]
    for transition in project.transitions:
        if transition.id in transferred:
            clone=copy.deepcopy(transition); clone.start-=start; child.transitions.append(clone)
    for i in child.timeline:i.start-=start
    for c in child.captions:
        c.start-=start; c.end-=start
        if c.audio_link.get('clip') in item_ids:c.audio_link=dict(c.audio_link,at=[c.start,c.end],state=[c.audio_link['state'][0]-start,*c.audio_link['state'][1:]])
        else:c.audio_link={}
    used={i.media_id for i in child.timeline}; child.media=[m for m in child.media if m.id in used]
    from .motion_audio import project_cues
    asset=MediaItem(uid(),'','video',child.name,has_alpha=True,has_audio=any(i.track in child.audio_tracks for i in child.timeline) or bool(project_cues(child)[0]))
    update_asset(asset,child)
    # Collapse onto the first layer. Never overwrite an unselected clip in an
    # intervening gap, and never slip under one the selection was shown above;
    # allocate a lane when the enclosing span conflicts.
    def lane(kind):
        tracks=getattr(project,kind+'_tracks'); chosen=[i.track for i in selected if i.track in tracks]
        taken={i.track for i in remaining if i.start<end-1e-6 and i.start+i.duration>start+1e-6}
        def usable(track):
            state=project.track_states.get(track,{})
            return track not in taken and not state.get('locked') and not state.get('muted') and state.get('visible',True)
        if kind=='audio' or not boundaries:  # A transition to a neighbour holds it on its own lane.
            lowest=0
            if kind=='video':
                top=tracks.index(outer_lane); lowest=max((n+1 for n,t in enumerate(tracks[:top+1]) if t in taken),default=0)
            first=next((t for t in tracks[lowest:] if usable(t)),None)
            if first and (kind=='audio' or tracks.index(first)<=top):return first
        target=max(chosen,key=tracks.index) if chosen and kind=='video' else chosen[0] if chosen else tracks[-1] if tracks else project.add_track(kind)
        if project.track_states.get(target,{}).get('locked') or any(i.track==target and i.start<end and i.start+i.duration>start for i in remaining):target=project.add_track(kind)
        return target
    video_lane=lane('video'); audio_lane=lane('audio') if asset.has_audio else None
    link=uid(); clips=[TimelineItem(uid(),asset.id,video_lane,start,end-start,transform=Transform(.5,.5,1),link_id=link)]
    if audio_lane:clips.append(TimelineItem(uid(),asset.id,audio_lane,start,end-start,link_id=link,role='source_audio'))
    project.transitions=[t for t in project.transitions if t.id not in transferred]
    for transition in boundaries:
        if transition.left_item_id in selected_ids:transition.left_item_id=clips[0].id
        if transition.right_item_id in selected_ids:transition.right_item_id=clips[0].id
    project.media.append(asset); project.timeline=remaining+clips; project.captions=[c for c in project.captions if c not in captions]; project.touch()
    return asset,clips

def decompose(project,item_id):
    """Put the clips inside back on the timeline, where they are seen now."""
    from .compound_live import untouched
    from .keyframes import shift as shift_keys
    item=project.item_by_id(item_id); media=project.media_by_id(item.media_id) if item else None
    if not media or not media.compound:raise ValueError('Select a compound clip first.')
    pieces=[i for i in project.timeline if i.media_id==media.id and (i.id==item.id or i in project.linked_items(item))]
    if any(project.track_states.get(i.track,{}).get('locked') for i in pieces):raise ValueError('Unlock the compound tracks first.')
    def changed(i):
        if i.track in project.video_tracks:return not untouched(i) or i.muted
        return bool(i.gain_db or i.pan or i.ear_left!=100 or i.ear_right!=100 or i.pitch_semitones or i.pitch_cents or i.muted or i.fade_in or i.fade_out or i.keyframes or i.effects or abs(i.speed-1)>1e-6)
    if any(changed(i) for i in pieces):raise ValueError('Remove the crop, effects, speed and volume changes on the compound first; its clips cannot carry them.')
    if any(i.id in (t.left_item_id,t.right_item_id) for t in project.transitions for i in pieces):raise ValueError('Remove the transition on the compound first.')
    if project.track_states.get('subtitle_1',{}).get('locked') and media.compound.get('captions'):raise ValueError('Unlock the subtitle layer first.')
    child=Project.from_dict(copy.deepcopy(media.compound)); begin=item.in_point; end=begin+item.duration; offset=item.start-begin
    project.timeline=[i for i in project.timeline if i not in pieces]
    known={m.id:m for m in project.media}; names={}
    for m in child.media:
        if m.id not in known:project.media.append(m)
        elif known[m.id].path!=m.path and not m.compound:names[m.id]=m.id=uid(); project.media.append(m)
    renamed={old:new for old,new in names.items()}; ids={}; links={}; lanes={}; placed=[]
    for kind in ('video','audio'):
        tracks=getattr(project,kind+'_tracks'); home=next((i.track for i in pieces if i.track in tracks),None); at=tracks.index(home) if home else 0
        for track in getattr(child,kind+'_tracks'):
            inside=[i for i in child.timeline if i.track==track and i.start<end-1e-6 and i.start+i.duration>begin+1e-6]
            if not inside:continue
            free=next((t for t in tracks[at:] if t not in lanes.values() and not project.track_states.get(t,{}).get('locked') and not any(i.track==t and i.start<item.start+item.duration-1e-6 and i.start+i.duration>item.start+1e-6 for i in project.timeline)),None)
            if free is None:
                free=project.add_track(kind); tracks=getattr(project,kind+'_tracks')
            lanes[track]=free; at=tracks.index(free)+1 if kind=='video' else 0
            state=child.track_states.get(track,{})
            for inner in inside:
                left=max(begin,inner.start); right=min(end,inner.start+inner.duration); cut=left-inner.start; m=child.media_by_id(inner.media_id) or next((x for x in child.media if x.id==inner.media_id),None)
                if cut>1e-6:
                    shift_keys(inner,cut); inner.fade_in=0
                    if not m or m.kind!='image':inner.in_point+=cut*inner.speed
                if right<inner.start+inner.duration-1e-6:inner.fade_out=0
                fresh=uid(); ids[inner.id]=fresh; inner.id=fresh; inner.start=left+offset; inner.duration=right-left; inner.track=free
                inner.media_id=renamed.get(inner.media_id,inner.media_id)
                key=inner.group_id if inner.link_id is None else inner.link_id
                inner.link_id=links.setdefault(key,uid()) if key else ''; inner.group_id=inner.link_id or uid()
                inner.muted=inner.muted or bool(state.get('muted')) or not state.get('visible',True); placed.append(inner)
    project.timeline.extend(placed)
    for t in child.transitions:
        if t.start<begin-1e-6 or t.end>end+1e-6 or t.track not in lanes:continue
        t.id=uid(); t.start+=offset; t.track=lanes[t.track]; t.left_item_id=ids.get(t.left_item_id,''); t.right_item_id=ids.get(t.right_item_id,''); project.transitions.append(t)
    captions=[]
    for c in child.captions:
        left=max(begin,c.start); right=min(end,c.end)
        if right-left<.02:continue
        from .caption_words import shift_origin
        if left>c.start:shift_origin(c,left-c.start)
        c.style=copy.deepcopy(child.caption_style(c)); c.customize=True; c.id=uid(); c.start=left+offset; c.end=right+offset; c.audio_link={}; captions.append(c)
    project.captions.extend(captions)
    from .caption_links import link
    link(project,captions,[i for i in placed if i.track in project.audio_tracks and not i.muted])
    if not any(i.media_id==media.id for i in project.timeline):project.media=[m for m in project.media if m.id!=media.id]
    project.touch(); return {i.id for i in placed},{c.id for c in captions}

_locks={}; _lock_guard=threading.Lock()
def render_asset(media,ffmpeg='ffmpeg',progress=None,cancel=None,audio_only=False,gentle=False):
    """`gentle` lets the editor use the graphics card first."""
    target=audio_path(media) if audio_only else asset_path(media)
    target.parent.mkdir(parents=True,exist_ok=True)
    with _lock_guard:lock=_locks.setdefault(str(target),threading.Lock())
    while not lock.acquire(timeout=.1):
        if cancel and cancel.is_set():raise RuntimeError('Compound preparation cancelled')
    try:
        if not target.is_file():
            legacy=cache_path(media.compound,_include_history=True)
            from .matte import packed
            if not audio_only and media.has_alpha and not packed(target) and legacy!=target and legacy.is_file():
                # Same visual inputs and dependency stamps; only job-history
                # metadata differed. Reuse closed bytes without another render.
                try:target.hardlink_to(legacy)
                except OSError:
                    import shutil
                    shutil.copy2(legacy,target)
        if not target.is_file():
            from .exporter import export,PRESETS
            child=Project.from_dict(media.compound)
            if child.duration<=0:raise ValueError('The compound timeline is empty.')
            if audio_only:
                from .motion_audio import expanded
                from .rendergraph import append_audio
                from .export_process import render
                import tempfile
                duration=child.duration;child=expanded(child)
                child.timeline=[i for i in child.timeline if i.track in child.audio_tracks];child.captions=[];child.transitions=[]
                child=prepare(child,ffmpeg,progress,cancel)
                args=[ffmpeg,'-hide_banner','-y'];filters=[];final=append_audio(child,args,filters,0,duration)
                with tempfile.TemporaryDirectory(prefix='compound-audio-',dir=target.parent) as directory:
                    pending=Path(directory)/'audio.mkv'
                    command=args+['-filter_complex_threads','2','-filter_complex',';'.join(filters),'-map',f'[{final}]','-vn','-c:a','pcm_s16le','-t',str(duration),'-progress','pipe:1','-nostats',str(pending)]
                    code,tail=render(command,duration,progress,cancel)
                    if code:raise RuntimeError('Nested audio render failed: '+'\n'.join(tail)[-2000:])
                    if cancel and cancel.is_set():raise RuntimeError('Compound preparation cancelled')
                    pending.replace(target)
            elif not media.has_alpha or packed(target):render_graphics(media,child,target,ffmpeg,progress,cancel,gentle)
            else:export(child,str(target),PRESETS['YouTube Shorts · Quality'],True,'CPU',ffmpeg,progress,cancel,True,lossless=True)
        return str(target)
    finally:lock.release()

def render_graphics(media,child,target,ffmpeg,progress,cancel,gentle=False):
    """Composite and encode on the graphics card; the sound stays uncompressed."""
    import tempfile
    from .exporter import ExportPreset,export
    from .process import run_cancellable
    from .matte import packed,TALLEST
    from .gpu_export import yielding
    matte=packed(target); tall=child.settings.height*(2 if matte else 1)
    if tall>TALLEST:raise RuntimeError(f'See-through compounds can be at most {TALLEST//2} pixels tall on the graphics card.')
    with tempfile.TemporaryDirectory(prefix='compound-',dir=target.parent) as directory:
        picture=Path(directory)/'picture.mp4'; pending=Path(directory)/'compound.mkv'
        with yielding(gentle):export(child,str(picture),ExportPreset('Compound','h265' if matte and max(tall,child.settings.width)>4096 else 'h264',100.,192,''),True,'NVIDIA',ffmpeg,progress,cancel,False,matte=matte)
        args=[ffmpeg,'-hide_banner','-loglevel','error','-y','-i',str(picture)]
        if media.has_audio:args+=['-i',render_asset(media,ffmpeg,progress,cancel,audio_only=True),'-map','0:v:0','-map','1:a:0']
        run_cancellable(args+['-c','copy',str(pending)],check=True,capture_output=True,cancel_check=cancel.is_set if cancel else None)
        pending.replace(target)

def choose_form(project,media,ffmpeg='ffmpeg'):
    media.has_alpha=not graphics_encoder(ffmpeg) or needs_alpha(project,media)
    return asset_path(media)

def prepare(project,ffmpeg,progress,cancel):
    if not any(m.compound for m in project.media):return project
    from .compound_live import expand
    stage,live=expand(copy.deepcopy(project))
    if live:
        from .attached_image import expanded as attach_images
        stage=attach_images(stage)
    used={i.media_id for i in stage.timeline if not i.muted and (i.track not in stage.video_tracks or stage.track_states.get(i.track,{}).get('visible',True))}
    video={i.media_id for i in stage.timeline if i.track in stage.video_tracks and not i.muted and stage.track_states.get(i.track,{}).get('visible',True)}
    for m in stage.media:
        if m.compound and m.id in used:
            if m.id in video:choose_form(stage,m,ffmpeg)
            m.path=render_asset(m,ffmpeg,progress,cancel,audio_only=m.id not in video)
    return stage
