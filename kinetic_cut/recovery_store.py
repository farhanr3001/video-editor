"""Independent session/project recovery copies; source files are never deleted."""
import copy,hashlib,json,os,re,time,uuid
from pathlib import Path


def root():
    from .config import DATA_DIR
    return DATA_DIR/'recovery'

def regular(path):
    try:return path.is_file() and not path.is_symlink() and not getattr(path.lstat(),'st_file_attributes',0)&0x400
    except OSError:return False


def managed_regular(path):
    """Accept Windows spelling aliases, but never a redirected directory/file."""
    path=Path(path).absolute()
    if '..' in path.parts or not regular(path):return False
    try:
        return all(not parent.is_symlink() and not getattr(parent.lstat(),'st_file_attributes',0)&0x400 for parent in path.parents)
    except OSError:return False

_written={}  # latest file -> its stamp and fingerprint, as this process left it

def stamp(path):
    try:state=path.stat();return state.st_size,state.st_mtime_ns
    except OSError:return None

def atomic(path,body):
    if path.is_symlink() or any(p.is_symlink() for p in path.parents):raise ValueError('Unsafe recovery storage')
    path.parent.mkdir(parents=True,exist_ok=True)
    pending=path.with_suffix(path.suffix+'.pending')
    with pending.open('w',encoding='utf-8') as stream:
        stream.write(body if isinstance(body,str) else json.dumps(body,separators=(',',':')));stream.flush();os.fsync(stream.fileno())
    pending.replace(path)

def session(register=True):
    import psutil
    token=uuid.uuid4().hex
    if register:atomic(root()/'sessions'/(token+'.json'),dict(pid=os.getpid(),created=psutil.Process().create_time()))
    return token

def finish(token):
    if token and len(token)==32:
        try:(root()/'sessions'/(token+'.json')).unlink(missing_ok=True)
        except OSError:
            import logging
            logging.exception('Could not retire recovery session marker')

def alive(token):
    import psutil
    if not re.fullmatch('[a-f0-9]{32}',token):return False
    try:
        data=json.loads((root()/'sessions'/(token+'.json')).read_text())
        return abs(psutil.Process(data['pid']).create_time()-data['created'])<.01
    except (OSError,ValueError,KeyError,psutil.Error):return False

def save(document,token):
    if not re.fullmatch('[a-f0-9]{32}',token):raise ValueError('Invalid recovery session')
    marker=root()/'sessions'/(token+'.json')
    if not marker.is_file():
        import psutil
        atomic(marker,dict(pid=os.getpid(),created=psutil.Process().create_time()))
    from .project_timelines import digest,document_text,row_text
    body=document.to_dict(parked=False);origin=body.get('path','')
    identity=os.path.normcase(os.path.abspath(origin)) if origin else str(body.get('created_at'))
    key=hashlib.sha256(identity.encode()).hexdigest()[:24]
    folder=root()/token/key;latest=folder/'latest.kcut'
    comparable={k:v for k,v in body.items() if k not in ('playhead','modified_at','render_history')}
    comparable['other_timelines']=[digest(row,True) for row in document.other_timelines]
    fingerprint=hashlib.sha256(json.dumps(comparable,sort_keys=True).encode()).hexdigest()
    now=time.time();previous=None
    if regular(latest):
        known=_written.get(str(latest))
        if known and known[0]==stamp(latest):previous=known[1]
        else:
            try:previous=json.loads(latest.read_text(encoding='utf-8')).get('_recovery',{}).get('fingerprint') or 'unknown'
            except (OSError,ValueError,AttributeError):pass
    if previous==fingerprint:return latest
    # At most one historical checkpoint every five minutes; latest still saves
    # at the normal autosave cadence. No age-based removal of recovery history.
    archived=folder/'archive-clock.json'
    try:last=json.loads(archived.read_text())['time']
    except (OSError,ValueError,KeyError):last=0
    if previous and now-last>=300:
        atomic(folder/(str(time.time_ns())+'.kcut'),latest.read_text(encoding='utf-8'));atomic(archived,dict(time=now))
    body['portable_media']=False
    body['_recovery']=dict(session=token,source=origin,time=now,fingerprint=fingerprint)
    atomic(latest,document_text(body,[row_text(row,remembered=True) for row in document.other_timelines]))
    _written[str(latest)]=(stamp(latest),fingerprint);return latest

def source_of(path):
    """The saved project a recovery copy was made from, or nothing."""
    try:return str(json.loads(Path(path).read_text(encoding='utf-8')).get('_recovery',{}).get('source') or '')
    except (OSError,ValueError,AttributeError):return ''

def legacy_paths():
    from .config import AUTOSAVE_PATH,DATA_DIR,CACHE_DIR
    return [AUTOSAVE_PATH,DATA_DIR/'recovery_backup_user_work.kcut',*(CACHE_DIR/'recovered').glob('*.kcut')]

def inactive():
    """(path, size) of every copy that may be cleared. The folder names its session, so nothing is opened."""
    states={};result=[]
    for path in root().glob('*/*/*.kcut'):
        token=path.parent.parent.name
        if not re.fullmatch('[a-f0-9]{32}',token) or not managed_regular(path):continue
        if token not in states:states[token]=alive(token)
        if not states[token]:result.append(path)
    if not legacy_active():result+=[path for path in legacy_paths() if managed_regular(path)]
    rows=[]
    for path in result:
        try:rows.append((path,path.stat().st_size))
        except OSError:pass
    return rows

def entries(include_legacy=True,only=None):
    paths=list(root().glob('*/*/*.kcut'))
    if include_legacy:paths+=legacy_paths()
    if only is not None:paths=[path for path in paths if path.resolve()==only]
    result=[];sessions={};availability={}
    for path in paths:
        if not managed_regular(path):continue
        try:
            body=json.loads(path.read_text(encoding='utf-8'));meta=body.get('_recovery',{})
            if not isinstance(body.get('timeline',[]),list):continue
            token=meta.get('session','')
            if token not in sessions:sessions[token]=alive(token) if token else False
            def media_paths(document):
                for media in document.get('media',[]):
                    if media.get('compound'):yield from media_paths(media['compound'])
                    elif media.get('path'):yield media['path']
            missing=0
            for raw in set(media_paths(body)):
                source=Path(raw)
                if not source.is_absolute():source=Path(meta.get('source','')).parent/source
                if str(source).startswith('\\\\'):continue  # Avoid I/O on disconnected network shares.
                if os.name=='nt':
                    import ctypes
                    if ctypes.windll.kernel32.GetDriveTypeW(str(source.anchor))==4:continue
                if str(source) not in availability:availability[str(source)]=source.is_file()
                missing+=not availability[str(source)]
            result.append(dict(path=path,name=body.get('name','Untitled'),time=meta.get('time',path.stat().st_mtime),
                               source=meta.get('source',''),size=path.stat().st_size,
                               active=sessions[token] if token else legacy_active(),missing=missing,
                               crashed=session_crashed(token) if token else legacy_crashed()))
        except (OSError,ValueError,KeyError,TypeError,AttributeError):continue
    return sorted(result,key=lambda row:row['time'],reverse=True)

def legacy_crashed():
    from .config import SESSION_LOCK_PATH,AUTOSAVE_PATH
    import psutil
    if not SESSION_LOCK_PATH.is_file() or not AUTOSAVE_PATH.is_file():return False
    try:
        match=re.search(r'pid=(\d+)',SESSION_LOCK_PATH.read_text())
        return not match or not psutil.pid_exists(int(match[1]))
    except OSError:return False

def legacy_active():
    from .config import SESSION_LOCK_PATH
    import psutil
    try:
        match=re.search(r'pid=(\d+)',SESSION_LOCK_PATH.read_text())
        return bool(match and psutil.pid_exists(int(match[1])))
    except OSError:return False

def has_crashed():
    return legacy_crashed() or any(session_crashed(p.stem) and any((root()/p.stem).glob('*/*.kcut')) for p in (root()/'sessions').glob('*.json'))

def session_crashed(token):
    if not re.fullmatch('[a-f0-9]{32}',token):return False
    try:marker=json.loads((root()/'sessions'/(token+'.json')).read_text())
    except (OSError,ValueError):return False
    return not marker.get('reviewed',False) and not alive(token)

def acknowledge(path):
    body=json.loads(Path(path).read_text(encoding='utf-8'));token=body.get('_recovery',{}).get('session','')
    if session_crashed(token):
        marker=root()/'sessions'/(token+'.json');data=json.loads(marker.read_text());data['reviewed']=True;atomic(marker,data)

def finish_legacy():
    from .config import SESSION_LOCK_PATH
    import psutil
    try:
        match=re.search(r'pid=(\d+)',SESSION_LOCK_PATH.read_text())
        if not match or int(match[1])==os.getpid() or not psutil.pid_exists(int(match[1])):SESSION_LOCK_PATH.unlink(missing_ok=True)
    except OSError:pass

def remove(path):
    path=Path(path)
    if not managed_regular(path):raise ValueError('Unsafe recovery file')
    row=next(iter(entries(only=path.resolve())),None)
    if row is None or row['active']:raise ValueError('This recovery copy is in use or is not managed by Kinetic Cut')
    if not managed_regular(row['path']):raise ValueError('Unsafe recovery file')
    row['path'].unlink()

def clear_inactive(progress=None):
    count=size=0;rows=inactive()
    for number,(path,length) in enumerate(rows):
        if progress and number%25==0:progress(number,len(rows))
        if not managed_regular(path):continue
        try:path.unlink()
        except OSError:continue
        count+=1;size+=length
    return count,size
