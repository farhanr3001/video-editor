"""Preview copies of only the stretches of a recording that the open timeline uses.

A part copy keeps the recording's own times: second 3000 is still at second 3000, with
nothing in between. It is only used while it covers every clip on the open timeline.
"""
import json,os,tempfile
from pathlib import Path

HANDLE=5.       # seconds copied beyond each cut, so small trims need no new work
WHOLE=.6        # above this share of the recording the ordinary whole copy is simpler
SHORT=120.      # recordings this short are always copied whole
TAG='kinetic-parts:'


def merged(ranges,gap=0.):
    out=[]
    for a,b in sorted((float(a),float(b)) for a,b in ranges if b>a):
        if out and a<=out[-1][1]+gap:out[-1][1]=max(out[-1][1],b)
        else:out.append([a,b])
    return [tuple(r) for r in out]


def covers(have,need,slack=.02):
    return all(any(a<=x+slack and y<=b+slack for a,b in have) for x,y in need)


def without(need,have):
    """The stretches of `need` that `have` lacks."""
    out=[]
    for a,b in need:
        for x,y in have:
            if y<=a or x>=b:continue
            if x>a:out.append((a,x))
            a=max(a,y)
            if a>=b:break
        if a<b:out.append((a,b))
    return [(a,b) for a,b in out if b-a>1e-6]


def used_ranges(project):
    """Source seconds each video shows on the open timeline, also through compounds."""
    found={}
    def add(media_id,a,b):found.setdefault(media_id,[]).append((max(0.,min(a,b)),max(a,b)))
    media={m.id:m for m in project.media};video=set(project.video_tracks)
    for item in project.timeline:
        if item.track not in video or not item.media_id:continue
        add(item.media_id,item.in_point,item.in_point+item.duration*item.speed)
        source=media.get(item.media_id)
        if source is not None and source.compound:
            for row in source.compound.get('timeline',[]):
                if row.get('media_id'):
                    start=float(row.get('in_point',0));add(row['media_id'],start,start+float(row.get('duration',0))*float(row.get('speed',1)))
    return {key:merged(rows) for key,rows in found.items()}


def plan(media,need,have=()):
    """Stretches to hold in a part copy, or None when a whole copy is the better choice."""
    length=float(media.duration or 0)
    if length<=SHORT or not need:return None
    fps=float(media.fps or 30)
    # Cut half way between two frames, so a frame belongs to exactly one part.
    snap=lambda t:(int(t*fps)+.5)/fps
    padded=[(snap(a-HANDLE) if a>HANDLE else 0.,min(length,snap(b+HANDLE))) for a,b in need]
    padded=merged(padded+[(0.,snap(.1))],gap=2*HANDLE)  # the first frame anchors the copy's clock
    if sum(b-a for a,b in padded)>=WHOLE*length:return None
    return merged(padded+list(have))


def base(media,seek):
    from .media import proxy_path
    return proxy_path(media,seek_cache=seek)


def read(path):
    import av
    try:
        with av.open(str(path)) as source:note=source.metadata.get('comment','')
        return merged(json.loads(note[len(TAG):])) if note.startswith(TAG) else []
    except Exception:return []


def existing(media,seek):
    """Finished part copies of this recording as [(path, stretches)]."""
    target=base(media,seek);found=[]
    for path in target.parent.glob(target.stem+'-parts-*.mp4'):
        if path.name.endswith('.pending.mp4') or path.is_symlink():continue
        ranges=read(path)
        if ranges:found.append((str(path),ranges))
    return found


def generate_parts(media,ranges,seek=False,ffmpeg='ffmpeg',cancel=None,progress=None,sources=(),protected=()):
    """Copy `ranges` into one file, taking what earlier part copies already hold from them."""
    import av,hashlib
    from .export_process import render
    from .media import copy_codec,check_seek_copy
    target=base(media,seek)
    if seek:check_seek_copy(media,target,protected)
    target=target.with_name(f"{target.stem}-parts-{hashlib.sha1(json.dumps(ranges).encode()).hexdigest()[:10]}.mp4")
    if target.exists():os.utime(target);return str(target)
    kept=[];left=list(ranges)
    for path,held in sources:
        take=[r for r in held if covers(ranges,[r]) and covers(left,[r])]
        if take and Path(path).is_file():
            kept+=[(a,b,path) for a,b in take];left=without(left,take)
    done=[(a,b) for a,b,_ in kept];total=max(.01,sum(b-a for a,b in ranges))
    def report(extra,message,at=0.):
        if progress:progress(min(.99,(sum(b-a for a,b in done)+extra)/total),message,merged(done+[(at,at+extra)]))
    def limit():
        if seek and sum(Path(path).stat().st_size for _,_,path in pieces if Path(path).is_file())>512*1024**2:
            raise ValueError('Keeping original preview: per-source seek-cache budget reached')
    def stopped():
        if cancel and cancel.is_set():raise InterruptedError('Preview preparation cancelled')
    try:
        with tempfile.TemporaryDirectory(dir=target.parent,prefix=target.stem+'-') as folder:
            pieces=list(kept)
            for index,(a,b) in enumerate(left):
                stopped();report(0,'Copying');piece=Path(folder)/f'{index}.mp4'
                args=[ffmpeg,'-hide_banner','-loglevel','error','-y','-threads','2','-copyts','-ss',f'{a:.6f}','-t',f'{b-a:.6f}','-i',media.path,'-map','0:v:0']
                args+=['-fps_mode','passthrough'] if seek else ['-fps_mode','passthrough','-vf',"scale='min(960,iw)':-2"]
                args+=['-an']+copy_codec(ffmpeg,seek)+['-g','15','-bf','0','-pix_fmt','yuv420p','-video_track_timescale','90000','-movie_timescale','90000','-avoid_negative_ts','disabled','-progress','pipe:1','-nostats',str(piece)]
                code,tail=render(args,b-a,lambda fraction,message:report(fraction*(b-a),message,a),cancel)
                stopped()
                if code:raise RuntimeError('Preview preparation stopped: '+'\n'.join(tail)[-1500:])
                pieces.append((a,b,str(piece)));done.append((a,b));limit()
            pending=Path(folder)/'joined.mp4'
            with av.open(media.path) as source:first=source.streams.video[0];began=float((first.start_time or 0)*first.time_base)
            join(pieces,pending,ranges,{path for _,_,path in kept},began);stopped()
            os.replace(pending,target)
    except RuntimeError:
        stopped();raise
    return str(target)


def join(pieces,target,ranges,finished=(),began=0.):
    """Put the pieces at their own source time without encoding again.

    The viewer counts from the recording's first picture, so `began` is taken off new
    pieces; `finished` part copies already count that way."""
    import av
    from fractions import Fraction
    clock=Fraction(1,90000);last=-1
    with av.open(str(target),'w',options={'movflags':'faststart'}) as output:
        output.metadata['comment']=TAG+json.dumps(ranges)
        stream=None
        for a,b,path in sorted(pieces):
            with av.open(path) as source:
                video=source.streams.video[0];own=path in finished
                if stream is None:stream=output.add_stream_from_template(video);stream.time_base=clock
                if own:source.seek(int(a/video.time_base),stream=video,backward=True)
                for packet in source.demux(video):
                    if packet.pts is None:continue
                    at=float(packet.pts*packet.time_base)-(0 if own else began)
                    if own and at<a-1e-4:continue
                    if own and at>=b-1e-4:break
                    pts=round(at/clock)
                    if pts<=last:
                        if packet.is_keyframe:pts=last+1
                        else:continue
                    packet.time_base=clock;packet.pts=packet.dts=pts;packet.duration=0;last=pts
                    packet.stream=stream;output.mux(packet)
    if last<0:raise RuntimeError('No pictures could be copied from this recording.')


# --- the line above the times in the timeline ruler ---------------------------------

READY,WAITING='#35c46a','#8b8d94'
ON_LIGHT='#128a3c','#5f6269'     # the grey theme's ruler is light


def paint_line(p,timeline,width):
    from PySide6.QtCore import QRectF,Qt
    from PySide6.QtGui import QColor
    segments=getattr(timeline,'copy_segments',())
    if not segments:return
    ruler=QColor(timeline._palette().get('timeline_ruler_bg','#26272c'));colours=ON_LIGHT if ruler.lightness()>120 else (READY,WAITING)
    p.save();p.setClipRect(QRectF(timeline.LABEL_WIDTH+1,0,max(0,width-timeline.LABEL_WIDTH-1),4),Qt.IntersectClip)
    shift=timeline.LABEL_WIDTH-timeline.horizontalScrollBar().value()+getattr(timeline,'_paint_x_offset',0)
    for a,b,ready in segments:
        x=round(a*timeline.pixels_per_second)+shift;end=round(b*timeline.pixels_per_second)+shift
        if end>=timeline.LABEL_WIDTH and x<=width:p.fillRect(QRectF(x,0,max(1,end-x),3),QColor(colours[0 if ready else 1]))
    p.restore()


def segments(project,wanted):
    """[(start, end, ready)] along the open timeline.

    `wanted` maps each recording that gets a preview copy to the stretches copied so far;
    None means all of it. Where layers overlap, one unfinished layer makes the time grey."""
    ready=[];waiting=[];media={m.id:m for m in project.media};tracks=set(project.video_tracks)
    def clip(media_id,start,duration,speed,source):
        if media_id not in wanted or duration<=0:return
        done=wanted[media_id];end=start+duration
        if done is None:ready.append((start,end));return
        speed=speed or 1.;lo,hi=sorted((source,source+duration*speed))
        for a,b in without([(lo,hi)],done):
            x,y=sorted((start+(a-source)/speed,start+(b-source)/speed));waiting.append((max(start,x),min(end,y)))
        for a,b in done:
            a,b=max(a,lo),min(b,hi)
            if b>a:x,y=sorted((start+(a-source)/speed,start+(b-source)/speed));ready.append((x,y))
    for item in project.timeline:
        if item.track not in tracks or not project.track_states.get(item.track,{}).get('visible',True):continue
        clip(item.media_id,item.start,item.duration,item.speed,item.in_point)
        source=media.get(item.media_id)
        if source is not None and source.compound:
            for row in source.compound.get('timeline',[]):
                rate=item.speed or 1.;speed=float(row.get('speed',1)) or 1.
                a=max(float(row.get('start',0)),item.in_point);b=min(float(row.get('start',0))+float(row.get('duration',0)),item.in_point+item.duration*rate)
                if b>a:clip(row.get('media_id'),item.start+(a-item.in_point)/rate,(b-a)/rate,speed*rate,float(row.get('in_point',0))+(a-float(row.get('start',0)))*speed)
    grey=merged(waiting,gap=.001);green=without(merged(ready,gap=.001),grey)
    return sorted([(a,b,False) for a,b in grey]+[(a,b,True) for a,b in green])
