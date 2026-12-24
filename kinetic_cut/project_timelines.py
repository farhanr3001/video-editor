"""Named timeline content; assets and document identity belong to the project."""
import copy,hashlib,json,marshal
from dataclasses import asdict,is_dataclass,fields

STATE_FIELDS=('settings','timeline','captions','subtitle_style','extra_tracks','track_states',
              'video_tracks','audio_tracks','track_names','transitions','mark_in','mark_out','playhead')
IDENTITY_FIELDS=('active_timeline_id','timeline_name','timeline_number','other_timelines')
SHARED_FIELDS=('name','path','portable_media','created_at','render_history')


class Parked(dict):
    """A timeline that is not open. Its content is replaced, never edited in place,
    so every copy of the project can share it and its saved text is made only once.
    """
    def __deepcopy__(self,memo):return self
    def __copy__(self):return self


def digest(row,remembered=False):
    """Identity of one parked timeline's content, without where its playhead is.

    Periodic recovery uses the remembered one; saving and closing check the content.
    """
    names=(row['id'],row['name'],row['number'],id(row['data'])); known=getattr(row,'known',None)
    if remembered and known and known[0]==names:return known[1]
    body=(row['id'],row['name'],row['number'],{k:v for k,v in row['data'].items() if k!='playhead'})
    try:raw=marshal.dumps(body,2)
    except ValueError:raw=json.dumps(body,sort_keys=True,default=str).encode()
    value=hashlib.sha256(raw).hexdigest()
    if isinstance(row,Parked):row.known=(names,value)
    return value


def row_text(row,change=None,kind='',remembered=False):
    """JSON of one parked timeline, remembered until its content changes."""
    key=(digest(row,remembered),row['data'].get('playhead')); saved=row.__dict__.setdefault('text',{}) if isinstance(row,Parked) else {}
    if kind in saved and saved[kind][0]==key:return saved[kind][1]
    body=dict(row)
    if change:body['data']=copy.deepcopy(body['data']);change(body['data'])
    text=json.dumps(body);saved[kind]=(key,text);return text


def document_text(document,rows,indent=None):
    """The document as JSON with already prepared texts for its parked timelines."""
    if not rows:return json.dumps(document,indent=indent)
    mark='parked-timelines-'+hashlib.sha256(''.join(rows).encode()).hexdigest()
    text=json.dumps(dict(document,other_timelines=mark),indent=indent)
    return text.replace('"'+mark+'"','['+','.join(rows)+']',1)


def capture(project):
    def encode(value):
        if is_dataclass(value):return asdict(value)
        if isinstance(value,(list,tuple)):return [encode(v) for v in value]
        if isinstance(value,dict):return {k:encode(v) for k,v in value.items()}
        return copy.deepcopy(value)
    return Parked(id=project.active_timeline_id,name=project.timeline_name,number=project.timeline_number,
                data={key:encode(getattr(project,key)) for key in STATE_FIELDS})


def choices(project):
    current=dict(id=project.active_timeline_id,name=project.timeline_name,number=project.timeline_number)
    return sorted([current]+[{k:row[k] for k in ('id','name','number')} for row in project.other_timelines],key=lambda r:r['number'])


def default_name(project):
    number=max(row['number'] for row in choices(project))+1
    used={row['name'].casefold() for row in choices(project)}
    while f'Timeline {number}'.casefold() in used:number+=1
    return f'Timeline {number}'


def validated_name(project,name,identifier=None):
    name=str(name).strip()
    if not name:raise ValueError('Enter a timeline name.')
    if len(name)>120:raise ValueError('Use a timeline name of 120 characters or fewer.')
    if any(row['id']!=identifier and row['name'].casefold()==name.casefold() for row in choices(project)):
        raise ValueError('A timeline with that name already exists.')
    return name


def switch(project,identifier):
    if identifier==project.active_timeline_id:return False
    target=next((r for r in project.other_timelines if r['id']==identifier),None)
    if target is None:raise ValueError('This timeline no longer exists.')
    # Decode completely before touching the live document.
    from .model import Project
    decoded=Project.from_dict(target['data'])
    previous=capture(project)
    remaining=[r for r in project.other_timelines if r['id']!=identifier]+[previous]
    for key in STATE_FIELDS:setattr(project,key,copy.deepcopy(getattr(decoded,key)))
    project.active_timeline_id=target['id'];project.timeline_name=target['name'];project.timeline_number=target['number']
    project.other_timelines=sorted(remaining,key=lambda r:r['number'])
    project.ensure_track_model();project.touch();return True


def blank(project,name='',size=None):
    """An empty timeline that is not in the project yet: same settings and caption style, optionally another frame size."""
    from .model import Project,uid
    name=validated_name(project,name.strip() or default_name(project))
    number=max(row['number'] for row in choices(project))+1
    settings=copy.deepcopy(project.settings)
    if size:
        width,height=(int(v) for v in size)
        if not 64<=width<=8192 or not 64<=height<=8192 or width%2 or height%2:raise ValueError('Use even canvas dimensions from 64 to 8192 pixels.')
        settings.width,settings.height=width,height
    fresh=Project(settings=settings,subtitle_style=copy.deepcopy(project.subtitle_style),
                  active_timeline_id=uid(),timeline_name=name,timeline_number=number)
    return capture(fresh)


def create(project,name='',size=None):
    row=blank(project,name,size);project.other_timelines.append(row);switch(project,row['id']);return row['id']


def active_snapshot(project):
    """A detached render/history/compound snapshot without inactive timelines."""
    from .model import Project
    return Project(**{f.name:copy.deepcopy(getattr(project,f.name)) for f in fields(Project) if f.name!='other_timelines'})


def decode_states(raw):
    from .model import Project,uid
    rows=raw.get('other_timelines',[])
    if not isinstance(rows,list):raise ValueError('Invalid project timelines.')
    seen={raw.get('active_timeline_id','timeline_1')};result=[]
    for index,row in enumerate(rows,2):
        if not isinstance(row,dict) or not isinstance(row.get('data'),dict):raise ValueError('Invalid saved timeline.')
        identifier=str(row.get('id') or uid())
        if identifier in seen:raise ValueError('Duplicate timeline identity in project.')
        seen.add(identifier)
        data={key:copy.deepcopy(row['data'][key]) for key in STATE_FIELDS if key in row['data']}
        decoded=Project.from_dict(data)
        decoded.active_timeline_id=identifier;decoded.timeline_name=str(row.get('name') or f'Timeline {index}')[:120]
        try:decoded.timeline_number=max(1,int(row.get('number',index)))
        except (TypeError,ValueError):decoded.timeline_number=index
        result.append(capture(decoded))
    return result


def inactive_media_ids(project):
    return {item.get('media_id') for row in project.other_timelines for item in row['data'].get('timeline',[])}


def _replace_row(project,identifier,**changes):
    """Parked rows are shared between project copies: replace one, never edit it."""
    rows=[]
    for row in project.other_timelines:
        if row['id']==identifier:
            row=Parked(id=row['id'],name=changes.get('name',row['name']),number=changes.get('number',row['number']),data=row['data'])
        rows.append(row)
    project.other_timelines=sorted(rows,key=lambda r:r['number'])


def reorder(project,ordered_ids):
    """Number the timelines 1..n in the given order (the Timelines window list order)."""
    known=[row['id'] for row in choices(project)]
    if sorted(ordered_ids)!=sorted(known):raise ValueError('The timeline list changed. Open the Timelines window again.')
    for number,identifier in enumerate(ordered_ids,1):
        if identifier==project.active_timeline_id:project.timeline_number=number
        else:_replace_row(project,identifier,number=number)
    project.touch()


def swap(project,first,second):
    order=[row['id'] for row in choices(project)]
    a,b=order.index(first),order.index(second);order[a],order[b]=order[b],order[a]
    reorder(project,order)


def rename(project,identifier,name):
    name=validated_name(project,name,identifier)
    if identifier==project.active_timeline_id:project.timeline_name=name
    elif any(row['id']==identifier for row in project.other_timelines):_replace_row(project,identifier,name=name)
    else:raise ValueError('This timeline no longer exists.')
    project.touch();return name


def remove(project,identifiers):
    """Delete closed timelines. The open one must be switched away from first."""
    identifiers=set(identifiers)
    if project.active_timeline_id in identifiers:raise ValueError('Switch to another timeline before deleting the open one.')
    project.other_timelines=[row for row in project.other_timelines if row['id'] not in identifiers]
    project.touch()


def first_frame(project,identifier):
    """What is on screen when one timeline's picture starts: (project data holding only those layers, time), or None.

    Read without opening the timeline. The second after it is included for a picture that fades in from black."""
    if identifier==project.active_timeline_id:
        source={key:getattr(project,key) for key in STATE_FIELDS}
    else:source=next(r for r in project.other_timelines if r['id']==identifier)['data']
    read=lambda value,name,default=None:value.get(name,default) if isinstance(value,dict) else getattr(value,name,default)
    plain=lambda value:asdict(value) if is_dataclass(value) else copy.deepcopy(value)
    items=source.get('timeline',[]);tracks=source.get('video_tracks') or [];states=source.get('track_states') or {}
    shown=[i for i in items if read(i,'track') in tracks and not read(i,'muted') and states.get(read(i,'track'),{}).get('visible',True)]
    if not shown:return None
    at=max(0.,float(min(read(i,'start',0.) for i in shown)));until=at+1
    near=[i for i in shown if read(i,'start',0.)<=until and read(i,'start',0.)+read(i,'duration',0.)>at]
    ids={read(i,'id') for i in near}
    joins=[t for t in source.get('transitions') or [] if ids&{read(t,'left_item_id'),read(t,'right_item_id')}]
    ids|={read(t,side) for t in joins for side in ('left_item_id','right_item_id')}
    data={key:plain(source[key]) for key in STATE_FIELDS if key in source and key not in ('timeline','captions','transitions','playhead','mark_in','mark_out')}
    data.update(timeline=[plain(i) for i in shown if read(i,'id') in ids],transitions=[plain(t) for t in joins],
        captions=[plain(c) for c in source.get('captions') or [] if read(c,'start',0.)<=until and read(c,'end',0.)>at])
    used={i.get('media_id') for i in data['timeline']}
    data['media']=[plain(m) for m in project.media if m.id in used]
    return data,at


def summary(project,identifier):
    """Name, length, clip count and frame size of one timeline."""
    if identifier==project.active_timeline_id:
        items=[dict(start=i.start,duration=i.duration) for i in project.timeline]
        name,number=project.timeline_name,project.timeline_number
        width,height=project.settings.width,project.settings.height
    else:
        row=next(r for r in project.other_timelines if r['id']==identifier)
        items=row['data'].get('timeline',[]);name,number=row['name'],row['number']
        settings=row['data'].get('settings') or {}
        width,height=int(settings.get('width',project.settings.width)),int(settings.get('height',project.settings.height))
    return dict(id=identifier,name=name,number=number,active=identifier==project.active_timeline_id,
        duration=max((float(i.get('start',0))+float(i.get('duration',0)) for i in items),default=0.),clips=len(items),
        width=width,height=height)
