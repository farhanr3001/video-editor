"""Attach Image: a picture that rides on a point of a clip at a constant size.

The picture is stored on the clip as an effect, so it follows every cut, move,
copy and retime without a layer of its own. One function, ``place``, decides
where it sits in the output frame; the viewer and every exporter use it:

* the anchor is a point of the clip's *drawn* rectangle (default: the middle of
  its bottom line), after keyframes and Visual FX;
* zooming or moving the clip moves the anchor, never the picture's size;
* the picture never leaves the output frame. If the anchor does, the picture
  rests just inside the nearest edge.
"""
import copy
import hashlib
import math
import os
from pathlib import Path

NAME = 'Attach Image'
SETTING = 'attached_image'
# key, label, low, high, default, step
CONTROLS = (('size', 'Size (% of frame width)', 1., 100., 100., .5),
            ('across', 'Left to right on clip (%)', 0., 100., 50., .5),
            ('down', 'Top to bottom on clip (%)', 0., 100., 100., .5),
            ('nudge', 'Nudge up / down (px)', -500., 500., 0., 1.))
REMEMBERED = ('image', *(row[0] for row in CONTROLS))
FILTER = 'Images (*.png *.webp *.jpg *.jpeg *.bmp)'
_sizes = {}


def image_size(path):
    """Pixel size from the file header; cached until the file changes."""
    if not path:return None
    try:
        info=os.stat(path); stamp=(info.st_size,info.st_mtime_ns)
    except OSError:return None
    cached=_sizes.get(path)
    if cached and cached[0]==stamp:return cached[1]
    from PySide6.QtGui import QImageReader
    size=QImageReader(path).size()
    result=(size.width(),size.height()) if size.width()>0 and size.height()>0 else None
    if len(_sizes)>64:_sizes.clear()
    _sizes[path]=(stamp,result); return result


def values(effect):
    result={}
    for key,_,low,high,default,_ in CONTROLS:
        try:number=float(effect.get(key,default))
        except (TypeError,ValueError):number=default
        result[key]=max(low,min(high,number)) if math.isfinite(number) else default
    return result


def new_effect(path):
    size=image_size(path)
    # Banners run the full width, as a logo strip does; anything squarer starts small.
    wide=bool(size and size[0]/size[1]>=4)
    return dict(name=NAME,enabled=True,image=str(path),**{**values({}),'size':100. if wide else 30.})


def remembered(settings):
    """The last picture with the size and position it was given, if it still exists."""
    saved=(settings or {}).get(SETTING)
    if not isinstance(saved,dict) or not image_size(saved.get('image')):return None
    return dict(name=NAME,enabled=True,image=saved['image'],**values(saved))


def remember(settings,effect):
    settings[SETTING]={key:effect[key] for key in REMEMBERED if key in effect}


def attached(item):
    return any(effect.get('name')==NAME for effect in item.effects)


def active(item):
    if item.role in ('title','graphic'):return []
    return [effect for effect in item.effects if effect.get('name')==NAME and effect.get('enabled',True) and effect.get('image')]


def stripped(item):
    if not attached(item):return item
    result=copy.copy(item); result.effects=[effect for effect in item.effects if effect.get('name')!=NAME]
    return result


def stripped_project(project):
    if not any(attached(item) for item in project.timeline):return project
    view=copy.copy(project); view.timeline=[stripped(item) for item in project.timeline]; return view


def current(item,local,width,height,project=None):
    """The clip as drawn at a clip-local time: keyframes, then Visual FX."""
    from .keyframes import evaluated
    from .visual_fx import evaluate_visual_fx,apply_visual_fx_to_transform
    shown=evaluated(item,local); fx=evaluate_visual_fx(shown,local,width,height,project)
    if fx.is_active:
        shown=copy.copy(shown); shown.transform=copy.copy(shown.transform); apply_visual_fx_to_transform(shown.transform,fx)
    return shown


def clip_rect(item,media,width,height):
    """Unrotated drawn rectangle in output pixels, as PreviewCanvas._layer_rect."""
    if item.role=='background':return 0.,0.,float(width),float(height)
    crop=item.crop.clamped(); t=item.transform
    full_w=max(1.,media.width or width); full_h=max(1.,media.height or height)
    factor=max(width/full_w,height/full_h)*(.92 if item.role=='facecam' else 1.)
    w=full_w*crop.width*factor*t.scale; h=full_h*crop.height*factor*t.effective_scale_y
    x=t.x*width-t.anchor_x*(t.scale-1); y=t.y*height-t.anchor_y*(t.effective_scale_y-1)
    if item.retain_image_position:
        x+=(crop.x+crop.width/2-.5)*w/crop.width; y+=(crop.y+crop.height/2-.5)*h/crop.height
    return x-w/2,y-h/2,w,h


def _inside(centre,length,limit):
    return limit/2 if length>=limit else max(length/2,min(limit-length/2,centre))


def place(item,media,effect,width,height):
    """(x, y, w, h) of the picture in output pixels for an evaluated clip, or None."""
    size=image_size(effect.get('image'))
    if not size:return None
    v=values(effect)
    w=width*v['size']/100; h=w*size[1]/size[0]
    if h>height:w,h=w*height/h,float(height)
    x,y,cw,ch=clip_rect(item,media,width,height); t=item.transform
    px=cw*(v['across']/100-.5); py=ch*(v['down']/100-.5)
    if item.role!='background' and (t.pitch or t.yaw or t.rotation):
        from PySide6.QtCore import QPointF,Qt
        from PySide6.QtGui import QTransform
        if t.pitch or t.yaw:
            point=QTransform().rotate(t.pitch,Qt.XAxis).rotate(t.yaw,Qt.YAxis).map(QPointF(px,py)); px,py=point.x(),point.y()
        a=math.radians(t.rotation); dx,dy=px-t.anchor_x,py-t.anchor_y
        px=t.anchor_x+math.cos(a)*dx-math.sin(a)*dy; py=t.anchor_y+math.sin(a)*dx+math.cos(a)*dy
    cx=_inside(x+cw/2+px,w,width); cy=_inside(y+ch/2+py+v['nudge'],h,height)
    return cx-w/2,cy-h/2,w,h


def placements(project,item,at,shown=None):
    """[(effect, rect in output pixels, alpha)] for one clip at a timeline time."""
    effects=active(item)
    if not effects or not item.start<=at<item.start+item.duration:return []
    media=project.media_by_id(item.media_id)
    if not media:return []
    s=project.settings; local=at-item.start; shown=shown or current(item,local,s.width,s.height,project)
    alpha=max(0.,min(1.,shown.opacity/100))
    if item.fade_in:alpha*=min(1.,max(0.,local/item.fade_in))
    if item.fade_out:alpha*=min(1.,max(0.,(item.duration-local)/item.fade_out))
    return [(effect,rect,alpha) for effect in effects if (rect:=place(shown,media,effect,s.width,s.height))]


def draw(painter,project,item,frame,cache):
    """Software viewer, contact sheets and review frames."""
    from PySide6.QtCore import QRectF,Qt
    factor=frame.width()/project.settings.width
    for effect,(x,y,w,h),alpha in placements(project,item,project.playhead):
        image=cache.load(effect['image'])
        if image.isNull():continue
        target=QRectF(frame.x()+x*factor,frame.y()+y*factor,w*factor,h*factor)
        if target.width()<image.width()*.75:
            image=image.scaled(max(1,round(target.width())),max(1,round(target.height())),Qt.IgnoreAspectRatio,Qt.SmoothTransformation)
        painter.save(); painter.setClipRect(frame,Qt.IntersectClip); painter.setOpacity(painter.opacity()*alpha)
        painter.drawImage(target,image); painter.restore()


def missing(project):
    """Pictures an export would silently lose."""
    return sorted({effect['image'] for item in project.timeline if item.track in project.video_tracks and not item.muted
                   and project.track_states.get(item.track,{}).get('visible',True) for effect in active(item) if not image_size(effect['image'])})


def _simplify(points,tolerance):
    """Fewest samples whose straight joins stay within tolerance of every frame."""
    if len(points)<3:return points
    keep={0,len(points)-1}; stack=[(0,len(points)-1)]
    while stack:
        a,b=stack.pop()
        if b-a<2:continue
        ta,va=points[a]; tb,vb=points[b]; slope=(vb-va)/(tb-ta)
        worst,at=max((abs(points[n][1]-va-slope*(points[n][0]-ta)),n) for n in range(a+1,b))
        if worst>tolerance:keep.add(at); stack+=[(a,at),(at,b)]
    return [points[n] for n in sorted(keep)]


def expanded(project):
    """Export view: each attached picture becomes an ordinary image layer directly
    above its clip. Saved and edited projects never contain these layers."""
    if not any(attached(item) for item in project.timeline):return project
    from .model import MediaItem,TimelineItem,Transform
    s=project.settings; media={}; items=[]; lanes={}
    for item in project.timeline:
        if item.track not in project.video_tracks or item.muted or item.duration<=0:continue
        source=project.media_by_id(item.media_id)
        if not source:continue
        for n,effect in enumerate(active(item)):
            size=image_size(effect['image'])
            if not size:raise ValueError('Attached image not found: '+effect['image'])
            key='attached:'+hashlib.sha256(effect['image'].encode('utf-8')).hexdigest()[:16]
            media.setdefault(key,MediaItem(key,effect['image'],'image',Path(effect['image']).name,width=size[0],height=size[1]))
            animated=bool(item.keyframes) or any(e.get('enabled',True) and e.get('category')=='Visual FX' for e in item.effects)
            samples=[]
            if animated:
                first=math.ceil(item.start*s.fps-1e-7); last=math.ceil((item.start+item.duration)*s.fps-1e-7)
                times=[max(0.,f/s.fps-item.start) for f in range(first,last)]
            else:times=[0.]
            for local in times or [0.]:
                rect=place(current(item,local,s.width,s.height,project),source,effect,s.width,s.height)
                samples.append((local,(rect[0]+rect[2]/2)/s.width,(rect[1]+rect[3]/2)/s.height))
            keys={}
            for axis,column,extent in (('x',1,s.width),('y',2,s.height)):
                points=_simplify([(row[0],row[column]) for row in samples],.1/extent)
                if len(points)>1 and max(p[1] for p in points)-min(p[1] for p in points)>1e-9:
                    keys[axis]=[dict(time=t,value=v,interpolation='Linear') for t,v in points]
            if item.keyframes.get('opacity'):keys['opacity']=copy.deepcopy(item.keyframes['opacity'])
            lane=lanes.setdefault((item.track,n),f'attached_{item.track}_{n+1}')
            scale=rect[2]/(size[0]*max(s.width/size[0],s.height/size[1]))
            items.append(TimelineItem(f'{item.id}:attached:{n}',key,lane,item.start,item.duration,
                transform=Transform(x=samples[0][1],y=samples[0][2],scale=scale),opacity=item.opacity,
                fade_in=item.fade_in,fade_out=item.fade_out,keyframes=keys))
    view=stripped_project(project)
    if not items:return view
    view.timeline=list(view.timeline)+items; view.media=list(project.media)+list(media.values())
    tracks=[]
    for track in project.video_tracks:
        tracks.append(track); tracks+=[lanes[key] for key in sorted(lanes) if key[0]==track]
    view.video_tracks=tracks; view.audio_tracks=list(project.audio_tracks)
    view.track_names=dict(project.track_names); view.track_states=copy.deepcopy(project.track_states)
    for (track,_),lane in lanes.items():
        view.track_states[lane]=dict(visible=project.track_states.get(track,{}).get('visible',True)); view.track_names[lane]='Attached image'
    return view
