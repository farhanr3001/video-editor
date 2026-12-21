"""Cached face/person analysis and deterministic Qt preview/export effects."""
import json,hashlib,math,os,time,tempfile,subprocess
from pathlib import Path
from functools import lru_cache
from PySide6.QtCore import Qt,QPointF,QRectF
from PySide6.QtGui import QImage,QPainter,QPainterPath,QColor,QPen,QPolygonF
import numpy as np

# Person background removal is the only effect left on this prepared-frame path. Every face filter is tracked and
# drawn by the graphics card (face_filters.py); the processor-drawn accessories, masks and warps were retired on
# 20 December 2026. Their names in old projects are ignored: the clip shows unfiltered.
NAMES={'Remove Person Background'}

def fingerprint(media):
    path=Path(media.path).resolve(); stat=path.stat()
    return [os.path.normcase(str(path)),stat.st_size,stat.st_mtime_ns]

def active(item):return [e for e in item.effects if e.get('name') in NAMES and e.get('enabled',True)]

def valid(analysis,media,item,require_geometry=False,require_mesh=False):
    try:
        return (isinstance(analysis['frames'],int) and analysis['frames']>0 and 0<analysis['fps']<=60 and analysis['source']==fingerprint(media) and analysis['crop']==vars(item.crop.clamped()) and item.in_point>=analysis['source_start']-1e-5 and item.in_point+item.source_duration<=analysis['source_end']+1e-4 and len(face_data(analysis['root']))==analysis['frames'] and (Path(analysis['root'])/'masks'/'00000000.png').is_file() and (not require_geometry or len(geometry_data(analysis['root']))==analysis['frames']) and (not require_mesh or mesh_data(analysis['root']).shape==(analysis['frames'],478,3)))
    except (KeyError,OSError,TypeError,AttributeError,ValueError):return False

@lru_cache(maxsize=8)
def _face_data(path,size,modified):
    records=json.loads(Path(path).read_text())
    if not isinstance(records,list):raise ValueError('Invalid face cache')
    for points in records:
        if points is None:continue
        if not isinstance(points,list) or len(points)!=10 or any(not isinstance(p,list) or len(p)!=2 or any(not isinstance(v,(int,float)) or not math.isfinite(v) for v in p) for p in points):raise ValueError('Invalid face landmarks')
    return records

def face_data(root):
    path=Path(root)/'faces.json'; stat=path.stat()
    return _face_data(str(path),stat.st_size,stat.st_mtime_ns)

@lru_cache(maxsize=4)
def _geometry_data(path,size,modified):
    records=json.loads(Path(path).read_text())
    if not isinstance(records,list):raise ValueError('Invalid face geometry')
    for pose in records:
        if pose is None:continue
        if (not isinstance(pose,dict) or not isinstance(pose.get('points'),list) or len(pose['points'])!=10
            or any(not isinstance(p,list) or len(p)!=3 or any(not isinstance(v,(int,float)) or not math.isfinite(v) for v in p) for p in pose['points'])
            or not isinstance(pose.get('matrix'),list) or len(pose['matrix'])!=4
            or any(not isinstance(row,list) or len(row)!=4 or any(not isinstance(v,(int,float)) or not math.isfinite(v) for v in row) for row in pose['matrix'])):
            raise ValueError('Invalid face pose')
    return records

def geometry_data(root):
    path=Path(root)/'geometry.json'; stat=path.stat()
    return _geometry_data(str(path),stat.st_size,stat.st_mtime_ns)

@lru_cache(maxsize=2)
def _mesh_data(path,size,modified):
    # Loaded arrays do not hold an open Windows file mapping, so regenerating
    # or removing an analysis cache cannot fail merely because it was viewed.
    data=np.load(path,allow_pickle=False)
    if data.ndim!=3 or data.shape[1:]!=(478,3) or data.dtype!=np.float16:
        raise ValueError('Invalid face mesh')
    return data

def mesh_data(root):
    path=Path(root)/'mesh.npy'; stat=path.stat()
    return _mesh_data(str(path),stat.st_size,stat.st_mtime_ns)

def valid_effect(effect,media,item):
    analysis=effect.get('analysis',{})
    name=effect.get('name')
    return valid(analysis,media,item)

from .image_cache import FileImageCache

_mask_cache=FileImageCache(32*1024*1024, max_entries=512)

def mask_image(root,index):return _mask_cache.load(Path(root)/'masks'/f'{index:08d}.png')

mask_image.cache_clear=_mask_cache.clear

def frame_index(analysis,source_time):return max(0,min(analysis['frames']-1,round((source_time-analysis['source_start'])*analysis['fps'])))

def status(item,media,source_time):
    effects=active(item)
    if not effects:return ''
    if any(not valid_effect(e,media,item) for e in effects):return 'Effect needs analysis â€” use Re-analyse in Effects'
    a=effects[0]['analysis']
    if any(e['name']=='Remove Person Background' for e in effects) and mask_image(a['root'],frame_index(a,source_time)).isNull():return 'Background cache missing â€” use Re-analyse in Effects'
    return ''

def apply(image,item,media,source_time):
    effects=active(item)
    if not effects or any(not valid_effect(e,media,item) for e in effects):return image
    if image.isNull():return image
    a=effects[0]['analysis']; index=frame_index(a,source_time); names={e['name'] for e in effects}
    result=image.convertToFormat(QImage.Format_RGBA8888).copy(); width=result.width(); height=result.height()
    if 'Remove Person Background' in names:
        mask=mask_image(a['root'],index)
        if not mask.isNull():
            if mask.size()!=result.size():
                mask=mask.scaled(width,height,Qt.IgnoreAspectRatio,Qt.SmoothTransformation)
            mask=mask.convertToFormat(QImage.Format_Grayscale8)
            pixels=np.frombuffer(result.bits(),dtype=np.uint8).reshape(height,width,4)
            bpl=mask.bytesPerLine()
            values=np.frombuffer(mask.constBits(),dtype=np.uint8).reshape(height,bpl)[:,:width] if bpl!=width else np.frombuffer(mask.constBits(),dtype=np.uint8).reshape(height,width)
            pixels[:,:,3]=(pixels[:,:,3].astype(np.uint16)*values//255).astype(np.uint8)
    return result


def decoded_frames(stream,size,cancel,timeout=90):
    """Bounded reads keep Cancel responsive even when a decoder emits nothing."""
    import threading,queue
    from .vocal_component import check_cancel
    output=queue.Queue(maxsize=2); finished=threading.Event()
    def read():
        while not finished.is_set():
            try:value=stream.read(size)
            except Exception as error:value=error
            while not finished.is_set():
                try:output.put(value,timeout=.1); break
                except queue.Full:pass
            if not value or isinstance(value,Exception):break
    reader=threading.Thread(target=read,daemon=True); reader.start()
    try:
        started=time.monotonic()
        while True:
            check_cancel(cancel)
            try:value=output.get(timeout=.1)
            except queue.Empty:
                if time.monotonic()-started>timeout:raise TimeoutError('Video decoding stopped advancing. Cancelled effect preparation safely; please re-analyse the clip.')
                continue
            if isinstance(value,Exception):raise value
            if not value:return
            if len(value)!=size:raise RuntimeError('Incomplete video frame during effect rendering.')
            yield value
            started=time.monotonic()
    finally:finished.set()

def prepare_export(project,ffmpeg,progress,cancel,cached_only=False):
    from .tracking_effect import render_effects as tracking_active, apply as apply_tracking, export_error as tracking_export_error, prune as prune_tracking, follow_effect, effective_crop, crop_source, VISION_CONFLICT_ERROR
    if not any(active(item) or tracking_active(item) for item in project.timeline):return {}
    import threading
    cancel=cancel or threading.Event()
    from .config import CACHE_DIR
    from .process import popen
    from .export_process import ChildJob,stop
    from .vocal_component import check_cancel
    from .exporter import _crop_filter
    import av
    from fractions import Fraction
    result={}
    for item in project.timeline:
        if item.id in result:continue
        effects=active(item)
        tracking=tracking_active(item)
        if not (effects or tracking) or item.muted or not project.track_states.get(item.track,{}).get('visible',True):continue
        if effects and follow_effect(item):raise ValueError(VISION_CONFLICT_ERROR)
        media=project.media_by_id(item.media_id)
        if not media or any(not valid_effect(e,media,item) for e in effects):raise ValueError('Face/background analysis is missing or the crop/source changed. Select the clip and click Re-analyse in Effects before exporting.')
        for effect in tracking:
            error=tracking_export_error(effect,media,item)
            if error:raise ValueError(error)
        if not cached_only and any(e['name']=='Remove Person Background' for e in effects):
            analysis=effects[0]['analysis']
            for index in range(frame_index(analysis,item.in_point),frame_index(analysis,item.in_point+item.source_duration)+1):
                check_cancel(cancel)
                if mask_image(analysis['root'],index).isNull():raise ValueError('Background analysis cache is missing or damaged. Select the clip and click Re-analyse in Effects.')
        fps=max(1,project.settings.fps/max(.05,item.speed)) if tracking else max(1,min(60,project.settings.fps/max(.05,item.speed)))
        from .model import Crop
        crop=Crop() if tracking and item.role=='background' and not effects else item.crop.clamped()
        width=max(2,int(media.width*crop.width)//2*2); height=max(2,int(media.height*crop.height)//2*2)
        assets=[]
        from .tracking_effect import render_effects
        for effect in render_effects(item):
            if effect.get('image'):
                asset=Path(effect['image']); stat=asset.stat(); assets.append((str(asset),stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns))
        follow=bool(follow_effect(item))
        key=hashlib.sha256(json.dumps([fingerprint(media),vars(crop),item.in_point,item.source_duration,fps,effects]+([2,tracking,assets] if tracking else []),sort_keys=True).encode()).hexdigest()
        target=CACHE_DIR/'vision-renders'/(('track-' if tracking else '')+key+'.mkv'); target.parent.mkdir(parents=True,exist_ok=True)
        if target.is_file():result[item.id]=str(target); continue
        if cached_only:continue
        import shutil
        needed=max(50*1024**2,int(width*height*4*item.source_duration*fps/3))
        if shutil.disk_usage(target.parent).free<needed:raise RuntimeError(f'Please free about {needed/1024**3:.1f} GB for this lossless effect render cache.')
        if progress:progress(0,'Preparing object tracking framesâ€¦' if tracking else 'Preparing cached face/background framesâ€¦')
        inputs=['-loop','1'] if media.kind=='image' else ['-ss',str(item.in_point)]
        decode_width,decode_height=(media.width,media.height) if follow else (width,height)
        crop_filter='null' if follow or crop==Crop() else _crop_filter(item)
        from .matte import packed,unpack_filter
        if packed(media.path):crop_filter=unpack_filter()+','+crop_filter
        command=[ffmpeg,'-v','error']+inputs+['-i',media.path,'-t',str(item.source_duration),'-vf',crop_filter+f',scale={decode_width}:{decode_height},fps={fps:.6f}','-an','-pix_fmt','rgba','-f','rawvideo','pipe:1']
        with tempfile.TemporaryDirectory(prefix='vision-render-',dir=target.parent) as directory:
            pending=Path(directory)/'effect.mkv'
            with (Path(directory)/'decode.log').open('wb') as log:
                decoder=popen(command,stdout=subprocess.PIPE,stderr=log); job=ChildJob(decoder)
                try:
                    with av.open(str(pending),'w') as movie:
                        stream=movie.add_stream('ffv1',rate=Fraction(str(round(fps,6)))); stream.width=width; stream.height=height; stream.pix_fmt='bgra'; stream.options={'level':'3'}
                        n=0
                        for raw in decoded_frames(decoder.stdout,decode_width*decode_height*4,cancel):
                            source_time=item.in_point+n/fps
                            image=QImage(raw,decode_width,decode_height,decode_width*4,QImage.Format_RGBA8888).copy()
                            if follow:image=crop_source(image,item,media,source_time,crop,(width,height))
                            image=apply(image,item,media,source_time)
                            if tracking:image=apply_tracking(image,item,media,source_time,effective_crop(item,media,source_time,crop))
                            pixels=np.frombuffer(image.constBits(),dtype=np.uint8).reshape(height,width,4); frame=av.VideoFrame.from_ndarray(pixels,format='rgba'); frame.pts=n
                            for packet in stream.encode(frame):movie.mux(packet)
                            n+=1
                            if n%15==0 and progress:progress(0,f'Preparing {"object tracking" if tracking else "face/background"} frames Â· {n/fps:.1f}s / {item.source_duration:.1f}s')
                        for packet in stream.encode():movie.mux(packet)
                    if decoder.wait(timeout=15) or n==0:raise RuntimeError('Could not decode this clip for effect rendering.')
                finally:
                    if decoder.poll() is None:stop(decoder,job)
                    job.close(); decoder.stdout.close()
            check_cancel(cancel); pending.replace(target)
        result[item.id]=str(target)
    if any(tracking_active(item) for item in project.timeline):prune_tracking(CACHE_DIR/'vision-renders',set(result.values()))
    return result
