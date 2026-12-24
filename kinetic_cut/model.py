from __future__ import annotations

import json
import copy
import math
import time
import uuid
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any, Iterable
from .transitions import Transition
from .runtime_index import IndexedProject,IndexedRecord


def uid() -> str:
    return uuid.uuid4().hex[:12]


@dataclass
class Crop:
    x: float = 0.0
    y: float = 0.0
    width: float = 1.0
    height: float = 1.0

    def clamped(self) -> "Crop":
        w = min(1.0, max(0.02, self.width))
        h = min(1.0, max(0.02, self.height))
        x = min(1.0 - w, max(0.0, self.x))
        y = min(1.0 - h, max(0.0, self.y))
        return Crop(x, y, w, h)


@dataclass
class Transform:
    x: float = 0.5
    y: float = 0.62
    scale: float = 1.0
    scale_y: float | None = None
    scale_linked: bool = True
    rotation: float = 0.0
    shape: str = "rectangle"
    flip_horizontal: bool = False
    flip_vertical: bool = False
    anchor_x: float = 0.0
    anchor_y: float = 0.0
    pitch: float = 0.0
    yaw: float = 0.0

    @property
    def effective_scale_y(self) -> float:
        return self.scale if self.scale_y is None else self.scale_y


@dataclass
class MediaItem(IndexedRecord):
    id: str
    path: str
    kind: str
    name: str
    duration: float = 0.0
    width: int = 0
    height: int = 0
    fps: float = 0.0
    has_audio: bool = False
    thumbnail: str = ""
    timeline_preset: dict = field(default_factory=dict)
    compound: dict = field(default_factory=dict)
    has_alpha: bool = False
    pool_hidden: bool = False
    stream_durations: dict = field(default_factory=dict)
    video_codec: str = ""


@dataclass
class TimelineItem(IndexedRecord):
    id: str
    media_id: str
    track: str
    start: float
    duration: float
    in_point: float = 0.0
    group_id: str = ""
    crop: Crop = field(default_factory=Crop)
    transform: Transform = field(default_factory=Transform)
    gain_db: float = 0.0
    fade_in: float = 0.0
    fade_out: float = 0.0
    muted: bool = False
    role: str = "normal"
    link_id: str | None = None
    pan: float = 0.0
    pitch_semitones: float = 0.0
    pitch_cents: float = 0.0
    ear_left: float = 100.0   # How loud each ear is, in percent. An ear turned down hands its sound to the other.
    ear_right: float = 100.0
    opacity: float = 100.0
    composite_mode: str = "Normal"
    crop_softness: float = 0.0
    retain_image_position: bool = False
    effects: list[dict] = field(default_factory=list)
    grayscale: bool = False
    brightness: float = 0.0
    contrast: float = 1.0
    saturation: float = 1.0
    sharpen: float = 0.0
    speed: float = 1.0
    title_text: str = ""
    title_style: Any = None
    tts_enabled: bool = False
    tts_voice: str = ""
    tts_speed: int = 0
    tts_pitch: int = 0
    is_webcam: bool = False
    keyframes: dict[str,list[dict]] = field(default_factory=list)
    graphic_type: str = ""
    graphic_data: dict[str, Any] = field(default_factory=dict)
    source_mismatch: bool = False
    source_requirement: dict = field(default_factory=dict)
    video_preset_id: str = ""
    colour_grade: dict = field(default_factory=dict)
    hidden_captions: list[dict] = field(default_factory=list)  # Trimmed away with this clip. See caption_trim.

    def __post_init__(self):
        from .keyframes import clean
        self.keyframes=clean(self.keyframes)
        if self.colour_grade or not isinstance(self.colour_grade, dict):
            from .colour_grade import clean as clean_grade
            self.colour_grade=clean_grade(self.colour_grade)
        if self.role=="title":
            if self.title_style is None:self.title_style=CaptionStyle(name="Basic Title",animation="none",background_enabled=False)
            elif isinstance(self.title_style,dict):self.title_style=CaptionStyle(**self.title_style)
        elif self.role=="graphic":
            if not isinstance(self.graphic_data,dict):self.graphic_data={}
            kind=self.graphic_type.lower()
            if 'timer' in kind or 'stopwatch' in kind:
                # Stopwatch and Timer are two effects. Until 21 December 2026 one effect had a Type switch.
                if 'stopwatch' not in kind and self.graphic_data.get('mode')=='Stopwatch':self.graphic_type='Stopwatch'
                if isinstance(self.title_style,dict):self.title_style=CaptionStyle(**_known(CaptionStyle,self.title_style))
                elif self.title_style is None:self.title_style=clock_style(self.graphic_data)
            if self.graphic_type.lower() in ('motion','motion composition'):
                from .motion import validate,default_scene
                self.graphic_data['scene']=validate(self.graphic_data.get('scene',default_scene()))

    def source_time(self, timeline_time: float) -> float:
        return self.in_point+(timeline_time-self.start)*self.speed

    @property
    def source_duration(self) -> float:
        return self.duration*self.speed


@dataclass
class CaptionStyle:
    name: str = "Impact Pop"
    font: str = "Arial"
    size: int = 72
    color: str = "#55ffff"
    highlight: str = "#E8FF4D"
    outline: str = "#000000"
    outline_width: int = 7
    shadow: int = 3
    animation: str = "pop"
    position_y: float = 0.78
    uppercase: bool = False
    font_face: str = "Bold"
    line_spacing: float = 0.0
    kerning: float = 0.0
    alignment: str = "Center"
    position_x: float = 0.5
    zoom_x: float = 1.0
    zoom_y: float = 1.0
    zoom_linked: bool = True
    opacity: float = 100.0
    anchor: str = "Center"
    shadow_enabled: bool = True
    shadow_color: str = "#000000"
    shadow_x: float = 3.0
    shadow_y: float = 3.0
    shadow_blur: float = 3.0
    shadow_opacity: float = 70.0
    background_enabled: bool = False
    background_color: str = "#000000"
    background_outline: str = "#000000"
    background_outline_width: float = 0.0
    background_radius: float = 0.01
    background_opacity: float = 50.0
    background_override: bool = False
    background_width: float = .9
    background_height: float = .15
    box_style: str = "standard"
    glow_enabled: bool = False
    glow_follow_color: bool = True
    glow_color: str = "#55ffff"
    glow_radius: float = 12.0
    glow_opacity: float = 55.0


@dataclass
class Caption(IndexedRecord):
    id: str
    start: float
    end: float
    text: str
    style: CaptionStyle = field(default_factory=CaptionStyle)
    is_hook: bool = False
    customize: bool = False
    word_timings: list[dict] = field(default_factory=list)
    highlighted_words: list[int] = field(default_factory=list)
    audio_link: dict = field(default_factory=dict)  # See caption_links.


@dataclass
class ProjectSettings:
    width: int = 1080
    height: int = 1920
    fps: int = 60
    blur: float = 28.0
    background_brightness: float = 0.62
    background_contrast: float = 1.05
    normalize_audio: bool = False
    noise_reduction: bool = False
    auto_duck: bool = False
    duck_amount_db: float = -11.0


TRACKS = ("captions", "overlay", "facecam", "main", "background", "sfx", "music")


def default_video_tracks() -> list[str]:
    return ["video_1"]


def default_audio_tracks() -> list[str]:
    return ["audio_1"]


@dataclass
class Project(IndexedProject):
    name: str = "Untitled Short"
    path: str = ""
    portable_media: bool = False
    settings: ProjectSettings = field(default_factory=ProjectSettings)
    media: list[MediaItem] = field(default_factory=list)
    timeline: list[TimelineItem] = field(default_factory=list)
    captions: list[Caption] = field(default_factory=list)
    subtitle_style: CaptionStyle = field(default_factory=lambda: __import__('kinetic_cut.caption_templates',fromlist=['x']).default_caption_style())
    extra_tracks: list[str] = field(default_factory=list)
    track_states: dict[str, dict[str, bool]] = field(default_factory=dict)
    video_tracks: list[str] = field(default_factory=default_video_tracks)
    audio_tracks: list[str] = field(default_factory=default_audio_tracks)
    track_names: dict[str, str] = field(default_factory=dict)
    transitions: list[Transition] = field(default_factory=list)
    render_history: list[dict] = field(default_factory=list)
    mark_in: float = 0.0
    mark_out: float = 0.0
    playhead: float = 0.0
    created_at: float = field(default_factory=time.time)
    modified_at: float = field(default_factory=time.time)
    active_timeline_id: str = 'timeline_1'
    timeline_name: str = 'Timeline 1'
    timeline_number: int = 1
    other_timelines: list[dict] = field(default_factory=list)

    def __post_init__(self):
        self.ensure_track_model()

    def timeline_choices(self):
        from .project_timelines import choices
        return choices(self)

    def create_timeline(self,name='',size=None):
        from .project_timelines import create
        return create(self,name,size)

    def switch_timeline(self,identifier):
        from .project_timelines import switch
        return switch(self,identifier)

    def active_snapshot(self):
        from .project_timelines import active_snapshot
        return active_snapshot(self)

    @property
    def duration(self) -> float:
        return self.runtime_index.duration

    def add_transition(self, transition: Transition) -> None:
        self.transitions = [t for t in self.transitions if t.id != transition.id]
        self.transitions.append(transition)
        self.touch()

    def remove_transition(self, transition_id: str) -> bool:
        before = len(self.transitions)
        self.transitions = [t for t in self.transitions if t.id != transition_id]
        if len(self.transitions) != before:
            self.touch()
            return True
        return False

    def transition_by_id(self, transition_id: str) -> Transition | None:
        return next((t for t in self.transitions if t.id == transition_id), None)

    def transitions_for_track(self, track: str) -> list[Transition]:
        return [t for t in self.transitions if t.track == track]

    def transitions_for_item(self, item_id: str) -> list[Transition]:
        return [t for t in self.transitions if t.left_item_id == item_id or t.right_item_id == item_id]

    def transition_at_time(self, track: str, t: float) -> Transition | None:
        return next((tr for tr in self.runtime_index.active('transitions',t) if tr.track == track),None)

    def media_by_id(self, media_id: str) -> MediaItem | None:
        return self.runtime_index.media.get(media_id)

    def item_by_id(self, item_id: str) -> TimelineItem | None:
        return self.runtime_index.items.get(item_id)

    def add_media(self, media: MediaItem) -> None:
        if not any(Path(m.path) == Path(media.path) for m in self.media):
            self.media.append(media)
            self.touch()

    def split(self, item_id: str, at: float) -> list[TimelineItem]:
        item = self.item_by_id(item_id)
        if not item or at <= item.start + 0.03 or at >= item.start + item.duration - 0.03:
            return []
        offset = at - item.start
        right = TimelineItem(**asdict(item))
        right.id = uid()
        right.start = at
        right.duration = item.duration - offset
        right.in_point = item.in_point + offset*item.speed
        right.crop = Crop(**right.crop)
        right.transform = Transform(**right.transform)
        from .keyframes import shift
        shift(right,offset)
        item.duration = offset
        # A blade cut does not add another pair of fade handles. Keep the
        # owner's fades on the original fragment, bounded by its new length.
        item.fade_in=min(item.fade_in,offset);item.fade_out=min(item.fade_out,offset)
        right.fade_in=right.fade_out=0.
        if item.effects:
            from .zoom_timing import split
            split(item,right,offset)
        self.timeline.append(right)
        # The new right fragment owns the original outgoing edge. Incoming
        # transitions remain attached to the original left fragment.
        for transition in self.transitions:
            if transition.left_item_id == item.id:transition.left_item_id = right.id
        self.touch()
        return [item, right]

    def linked_items(self, item: TimelineItem) -> list[TimelineItem]:
        key = item.group_id if item.link_id is None else item.link_id
        if not key:
            return [item]
        return [candidate for candidate in self.timeline
                if (candidate.group_id if candidate.link_id is None else candidate.link_id) == key
                and (candidate is item or not self.is_hidden(candidate.track))]

    # A hidden layer still plays and exports. It is locked while it is off the
    # timeline, so no selection, cut or edit of the other layers can reach it.
    def is_hidden(self, track: str) -> bool:
        return bool(self.track_states.get(track,{}).get("hidden"))

    def hidden_tracks(self) -> list[str]:
        return [t for t in [*self.video_tracks,*self.audio_tracks,"subtitle_1"] if self.is_hidden(t)]

    def hide_track(self, track: str) -> bool:
        if track not in [*self.video_tracks,*self.audio_tracks,"subtitle_1"] or self.is_hidden(track):return False
        state=self.track_states.setdefault(track,{"visible":True,"locked":False,"muted":False})
        state["locked_before_hiding"]=bool(state.get("locked")); state["hidden"]=state["locked"]=True
        self.touch(); return True

    def show_track(self, track: str) -> bool:
        if not self.is_hidden(track):return False
        state=self.track_states[track]; state.pop("hidden",None); state["locked"]=bool(state.pop("locked_before_hiding",False))
        self.touch(); return True

    def link_selection(self, ids: Iterable[str], unlink=False) -> None:
        selected=set(ids); key="" if unlink else uid()
        for item in self.timeline:
            if item.id in selected:item.link_id=key
        self.touch()

    def split_selection(self, ids: Iterable[str], at: float, linked=True) -> list[str]:
        ids=set(ids); selected={i.id for i in self.timeline if i.id in ids}
        if linked:
            keys={i.group_id if i.link_id is None else i.link_id for i in self.timeline if i.id in selected}
            keys.discard(""); keys.discard(None)
            selected.update(i.id for i in self.timeline if (i.group_id if i.link_id is None else i.link_id) in keys)
        right_links={}; result=[]; cut=set()
        for item in list(self.timeline):
            if item.id not in selected:continue
            if self.track_states.get(item.track,{}).get("locked",False):continue
            key=item.group_id if item.link_id is None else item.link_id
            pair=self.split(item.id,at)
            if not pair and linked and key and item.start>=at-1e-6:
                # A linked piece already wholly after the cut belongs to the right half.
                item.link_id=right_links.setdefault(key,uid()); item.group_id=item.link_id
            if pair:
                pair[1].link_id=right_links.setdefault(key,uid()) if key and linked else ""
                pair[1].group_id=pair[1].link_id or uid()
                result.append(pair[1].id); cut.add(item.id)
        if cut and linked:
            from .caption_links import split
            split(self,cut,at)
        return result

    def caption_style(self, caption: Caption) -> CaptionStyle:
        return caption.style if caption.customize or caption.is_hook else self.subtitle_style

    def trim_items(self, ids: Iterable[str], delta: float, edge: str, primary: str = "") -> None:
        ids=set(ids); items=[i for i in self.timeline if i.id in ids and not self.track_states.get(i.track,{}).get("locked")]
        # Audio with a word cut out is several linked pieces on one lane. Only the
        # outer piece follows the trimmed edge; moving the others would refill the hole.
        lanes={}
        for item in items:
            key=item.group_id if item.link_id is None else item.link_id
            lanes.setdefault((key or item.id,item.track),[]).append(item)
        dragged=next((lane for lane in lanes.values() if len(lane)>1 and any(i.id==primary for i in lane)),None)
        if dragged and (min if edge=="left" else max)(dragged,key=lambda i:i.start).id!=primary:
            items=[i for i in dragged if i.id==primary]  # An inner piece is resized on its own.
        else:items=[(min if edge=="left" else max)(lane,key=lambda i:i.start) for lane in lanes.values()]
        if not items:return
        low=-float("inf"); high=float("inf")
        for item in items:
            media=self.media_by_id(item.media_id); still=item.role in {"title", "graphic"} or bool(media and media.kind=="image")
            if edge=="left":
                low=max(low,-item.start if still else -min(item.start,item.in_point/item.speed)); high=min(high,item.duration-.05)
            else:
                low=max(low,.05-item.duration)
                high=min(high,36000-item.duration if still else max(0,(media.duration-item.in_point)/item.speed-item.duration) if media else 0)
        delta=max(low,min(high,delta))
        for item in items:
            if edge=="left":
                from .keyframes import shift
                shift(item,delta)
                item.start+=delta; item.duration-=delta
                media=self.media_by_id(item.media_id)
                if (item.role=='graphic' and item.graphic_type.lower() in ('motion','motion composition')) or (item.role not in {"title", "graphic"} and media and media.kind!="image"):
                    item.in_point=max(0,item.in_point+delta*item.speed)
            else:item.duration+=delta
            item.fade_in=min(item.fade_in,item.duration); item.fade_out=min(item.fade_out,item.duration)
        self.touch()

    def retime_items(self, ids: Iterable[str], speed: float, anchor="left", room=False) -> None:
        """`room` lets clips grow past the start of the timeline; the caller moves them back."""
        ids=set(ids); speed=max(.1,min(8.,speed))
        items=[i for i in self.timeline if i.id in ids and not self.track_states.get(i.track,{}).get("locked")]
        # Linked pieces on one lane (audio with words cut out) keep their holes in step.
        lanes={}
        for item in items:
            key=item.group_id if item.link_id is None else item.link_id
            if key:lanes.setdefault((key,item.track),[]).append(item)
        for lane in lanes.values():
            if len(lane)<2:continue
            if anchor=="right":
                pivot=max(i.start+i.duration for i in lane)
                for item in lane:
                    end=pivot-(pivot-item.start-item.duration)*item.speed/speed; item.start=end-item.duration if room else max(0.,end-item.duration)
            else:
                pivot=min(i.start for i in lane)
                for item in lane:item.start=pivot+(item.start-pivot)*item.speed/speed
        for item in items:
            end=item.start+item.duration; source_duration=item.source_duration
            duration=max(.05,source_duration/speed)
            if anchor=="right":
                if not room:duration=min(duration,end)
                item.start=end-duration
            ratio=duration/item.duration; item.duration=duration; item.speed=source_duration/duration
            from .keyframes import stretch
            stretch(item,ratio)
            item.fade_in=min(duration,item.fade_in*ratio); item.fade_out=min(duration,item.fade_out*ratio)
        self.touch()

    def overwrite(self, placed_ids: Iterable[str]) -> None:
        """Subtract placed intervals from other clips on their destination lanes."""
        placed=set(placed_ids); cutters=[i for i in self.timeline if i.id in placed]
        if all(math.isfinite(c.start) and math.isfinite(c.duration) and c.duration>=0 for c in cutters):
            affected={id(item) for cutter in cutters for item in self.runtime_index.query('timeline',cutter.start,cutter.start+cutter.duration)
                      if item.track==cutter.track and item.id not in placed}
        else:affected={id(item) for item in self.timeline if item.id not in placed}
        survivors=[]; fragments=[]; edge_replacements={}
        for original in self.timeline:
            if id(original) not in affected or self.track_states.get(original.track,{}).get("locked"):
                survivors.append(original); continue
            spans=[(original.start,original.start+original.duration)]
            for cutter in cutters:
                if cutter.track!=original.track:continue
                lo,hi=cutter.start,cutter.start+cutter.duration; remaining=[]
                for a,b in spans:
                    if hi<=a+1e-7 or lo>=b-1e-7:remaining.append((a,b)); continue
                    if lo>a+1e-7:remaining.append((a,lo))
                    if hi<b-1e-7:remaining.append((hi,b))
                spans=remaining
            if spans==[(original.start,original.start+original.duration)]:survivors.append(original); continue
            key=original.group_id if original.link_id is None else original.link_id
            for n,(a,b) in enumerate(spans):
                if b-a<.0001:continue
                item=copy.deepcopy(original); item.id=original.id if n==0 else uid(); item.start=a; item.duration=b-a
                from .keyframes import shift
                shift(item,a-original.start)
                media=self.media_by_id(item.media_id)
                item.in_point=0 if media and media.kind=="image" else original.source_time(a)
                item.fade_in=min(item.duration,original.fade_in) if abs(a-original.start)<1e-7 else 0
                item.fade_out=min(item.duration,original.fade_out) if abs(b-original.start-original.duration)<1e-7 else 0
                item.link_id=""; survivors.append(item); fragments.append((item,key,round(a,6),round(b,6)))
                if abs(a-original.start)<1e-7:edge_replacements[(original.id,'right')]=item.id
                if abs(b-original.start-original.duration)<1e-7:edge_replacements[(original.id,'left')]=item.id
            edge_replacements.setdefault((original.id,'right'),'')
            edge_replacements.setdefault((original.id,'left'),'')
        # Symmetric AV fragments remain paired; asymmetric overwrites unlink them.
        groups={}
        for item,key,a,b in fragments:
            if key:groups.setdefault((key,a,b),[]).append(item)
        for group in groups.values():
            if len(group)>1:
                link=uid()
                for item in group:item.link_id=link
        self.timeline=survivors
        transitions=[]
        for transition in self.transitions:
            left=edge_replacements.get((transition.left_item_id,'left'),transition.left_item_id)
            right=edge_replacements.get((transition.right_item_id,'right'),transition.right_item_id)
            if (transition.left_item_id and not left) or (transition.right_item_id and not right):continue
            transition.left_item_id=left; transition.right_item_id=right; transitions.append(transition)
        self.transitions=transitions; self.touch()

    def overwrite_captions(self,placed_ids,notify=True):
        """Subtract placed subtitle intervals while retaining unaffected tails."""
        if self.track_states.get('subtitle_1',{}).get('locked'):return
        placed=set(placed_ids); cutters=sorted((c for c in self.captions if c.id in placed),key=lambda c:c.start); survivors=[]
        priority={c.id:n for n,c in enumerate(cutters)}
        for original in self.captions:
            spans=[(original.start,original.end)]
            for cutter in cutters:
                if original.id in placed and priority[cutter.id]<=priority[original.id]:continue
                remaining=[]
                for a,b in spans:
                    if cutter.end<=a+1e-7 or cutter.start>=b-1e-7:remaining.append((a,b)); continue
                    if cutter.start>a+1e-7:remaining.append((a,cutter.start))
                    if cutter.end<b-1e-7:remaining.append((cutter.end,b))
                spans=remaining
            if spans==[(original.start,original.end)]:survivors.append(original); continue
            for n,(a,b) in enumerate(spans):
                if b-a<.0001:continue
                part=copy.deepcopy(original); part.id=original.id if n==0 else uid(); part.start=a; part.end=b; survivors.append(part)
                from .caption_words import shift_origin
                shift_origin(part,a-original.start)
        self.captions=survivors
        if notify:self.touch()

    def delete(self, item_ids: Iterable[str], ripple: bool = False, caption_ids: Iterable[str] = ()) -> None:
        ids = set(item_ids)
        removed = [i for i in self.timeline if i.id in ids and not self.track_states.get(i.track,{}).get("locked")]
        caption_ids=set(caption_ids) if not self.track_states.get("subtitle_1",{}).get("locked") else set()
        removed_captions=[c for c in self.captions if c.id in caption_ids]
        if not removed and not removed_captions:
            return
        ids={i.id for i in removed}
        self.timeline = [i for i in self.timeline if i.id not in ids]
        self.transitions = [t for t in self.transitions if t.left_item_id not in ids and t.right_item_id not in ids]
        self.captions = [c for c in self.captions if c.id not in caption_ids]
        if ripple:
            from .ripple_delete import deletion_clock
            unlocked_items = [i for i in self.timeline if not self.track_states.get(i.track, {}).get("locked")]
            unlocked_captions = self.captions if not self.track_states.get("subtitle_1", {}).get("locked") else []
            clock = deletion_clock(
                [(i.start, i.start + i.duration) for i in removed] + [(c.start, c.end) for c in removed_captions if c.audio_link.get('clip') not in ids],  # Part of its clip, even where a word hangs over its edge.
                [(i.start, i.start + i.duration) for i in unlocked_items] + [(c.start, c.end) for c in unlocked_captions],
            )
            for item in self.timeline:
                if not self.track_states.get(item.track,{}).get("locked"):
                    item.start = clock(item.start)
            for caption in self.captions:
                if not self.track_states.get("subtitle_1",{}).get("locked"):
                    delta = clock(caption.start) - caption.start
                    caption.start += delta
                    caption.end += delta
            from .timeline_actions import transition_edges
            self.transitions = [mapped for transition in self.transitions for mapped in (
                [transition] if self.track_states.get(transition.track, {}).get("locked")
                else transition_edges([transition], {}, time_map=clock)
            )]
        self.touch()

    def ripple_ranges(self, group_id: str, keep: list[tuple[float, float]], item_id=None) -> None:
        """Pack timeline-relative keep ranges, preserving each clip's source speed."""
        main=self.item_by_id(item_id) if item_id else None
        linked = self.linked_items(main) if main else [i for i in self.timeline if i.group_id == group_id]
        if main:linked=[i for i in linked if abs(i.start-main.start)<.001 and abs(i.duration-main.duration)<.001]
        if not linked or not keep:
            return
        base_start = min(i.start for i in linked)
        ids = {i.id for i in linked}
        self.timeline = [i for i in self.timeline if i.id not in ids]
        cursor = base_start
        for keep_start, keep_end in keep:
            length = keep_end - keep_start
            if length <= 0.025:
                continue
            new_group = uid()
            for original in linked:
                payload = asdict(original)
                payload.update(id=uid(), start=cursor,
                               duration=length,
                                 in_point=original.in_point + keep_start*original.speed,
                                 group_id=new_group,link_id=new_group)
                payload["crop"] = Crop(**payload["crop"])
                payload["transform"] = Transform(**payload["transform"])
                self.timeline.append(TimelineItem(**payload))
            cursor += length
        removed = max(i.duration for i in linked) - (cursor - base_start)
        original_end = base_start + max(i.duration for i in linked)
        for item in self.timeline:
            if item.start >= original_end - 0.001 and item.group_id not in {i.group_id for i in linked}:
                item.start = max(base_start, item.start - max(0, removed))
        self.touch()

    def touch(self) -> None:
        self.modified_at = time.time()
        self._edit_revision=self.__dict__.get('_edit_revision',0)+1

    def ensure_track_model(self) -> None:
        """Migrate older semantic-track projects to ordered generic NLE tracks."""
        legacy_map = {"background": ("video_1", "background"), "main": ("video_2", "content"),
                      "facecam": ("video_3", "facecam"), "overlay": ("video_4", "normal"),
                      "sfx": ("audio_1", "sfx"), "music": ("audio_2", "music")}
        index=self.__dict__.get('_runtime_index')
        candidates=self.timeline if index is None else [item for track in legacy_map for item in list(index.track_items.get(track,{}).values())]
        for item in candidates:
            if item.track in legacy_map:
                item.track, migrated_role = legacy_map[item.track]
                if item.role == "normal": item.role = migrated_role
        used_tracks={i.track for i in self.timeline} if index is None else set(index.track_items)
        used_video = {track for track in used_tracks if track.startswith("video_")}
        used_audio = {track for track in used_tracks if track.startswith("audio_")}
        for track in sorted(used_video, key=_track_number):
            if track not in self.video_tracks:self.video_tracks.append(track)
        for track in sorted(used_audio, key=_track_number):
            if track not in self.audio_tracks:self.audio_tracks.append(track)
        self.video_tracks = list(dict.fromkeys(self.video_tracks)) or ["video_1"]
        self.audio_tracks = list(dict.fromkeys(self.audio_tracks)) or ["audio_1"]
        for index, track in enumerate(self.video_tracks, 1):self.track_names.setdefault(track, f"Video {index}")
        for index, track in enumerate(self.audio_tracks, 1):self.track_names.setdefault(track, f"Audio {index}")
        for track in [*self.video_tracks, *self.audio_tracks]:
            self.track_states.setdefault(track, {"visible": True, "locked": False, "muted": False})
        for track in self.audio_tracks:
            state=self.track_states[track]
            if not state.get("visible",True):state["muted"]=True; state["visible"]=True

    def add_track(self, kind: str) -> str:
        tracks = self.video_tracks if kind == "video" else self.audio_tracks
        prefix = "video" if kind == "video" else "audio"
        number = max((_track_number(x) for x in tracks), default=0) + 1
        track = f"{prefix}_{number}"; tracks.append(track)
        self.track_names[track] = f"{'Video' if kind == 'video' else 'Audio'} {len(tracks)}"
        self.track_states[track] = {"visible": True, "locked": False, "muted": False}
        self.touch(); return track

    def move_track(self, track: str, direction: int) -> bool:
        tracks = self.video_tracks if track in self.video_tracks else self.audio_tracks if track in self.audio_tracks else []
        if not tracks:return False
        index=tracks.index(track); target=index+direction
        if target < 0 or target >= len(tracks):return False
        tracks[index],tracks[target]=tracks[target],tracks[index]; self.touch(); return True

    def duplicate_track(self, track: str) -> str:
        """Copy a lane above its source; never attach copies to original links."""
        if track not in self.video_tracks+self.audio_tracks:return ""
        video=track in self.video_tracks; tracks=self.video_tracks if video else self.audio_tracks
        at=tracks.index(track)+(1 if video else 0)
        target=self.add_track("video" if video else "audio"); tracks.remove(target); tracks.insert(at,target)
        self.track_names[target]=self.track_names.get(track,track)+" Copy"
        self.track_states[target]=copy.deepcopy(self.track_states.get(track,{})); self.track_states[target]["locked"]=False
        for key in ("hidden","locked_before_hiding"):self.track_states[target].pop(key,None)
        originals=[i for i in self.timeline if i.track==track]; groups={}
        for item in originals:
            clone=copy.deepcopy(item); clone.id=uid(); clone.track=target
            key=item.group_id if item.link_id is None else item.link_id
            members=[i for i in originals if (i.group_id if i.link_id is None else i.link_id)==key] if key else []
            clone.link_id=groups.setdefault(key,uid()) if len(members)>1 else ""
            clone.group_id=clone.link_id or uid()
            self.timeline.append(clone)
        self.touch(); return target

    def delete_track(self, track: str) -> bool:
        if track=='subtitle_1':
            self.captions=[]
            for item in self.timeline:item.hidden_captions=[]
            self.track_states.pop(track,None); self.track_names.pop(track,None); self.touch(); return True
        tracks = self.video_tracks if track in self.video_tracks else self.audio_tracks if track in self.audio_tracks else []
        if not tracks:return False
        if len(tracks)==1:
            # The final lane remains an empty default lane. Only its contents
            # are removed; linked counterparts on other lanes are preserved.
            default='video_1' if track in self.video_tracks else 'audio_1'
            self.timeline=[i for i in self.timeline if i.track!=track]
            self.transitions=[t for t in self.transitions if t.track!=track]
            self.track_states.pop(track,None);self.track_names.pop(track,None)
            tracks[0]=default
            self.track_names[default]='Video 1' if default=='video_1' else 'Audio 1'
            self.track_states[default]={'visible':True,'locked':False,'muted':False}
            self.touch();return True
        tracks.remove(track); self.timeline=[i for i in self.timeline if i.track != track]
        self.transitions=[t for t in self.transitions if t.track != track]
        self.track_states.pop(track,None); self.track_names.pop(track,None); self.touch(); return True

    def to_dict(self, parked: bool = True) -> dict[str, Any]:
        # Timelines that are not open can outweigh the open one many times over.
        # Saving and change detection read them from their own remembered text.
        rows=self.other_timelines; document=copy.copy(self); document.other_timelines=[]
        payload=asdict(document)
        if parked:payload['other_timelines']=[copy.deepcopy(dict(row)) for row in rows]
        # Runtime-observed lists are never part of the document/wire format.
        # dataclasses.asdict preserves list subclasses, whose mutation hooks
        # cannot be reconstructed by the composition process's unpickler.
        for key in ('media','timeline','captions','transitions'):
            payload[key]=list(payload[key])
        return payload

    def save(self, path: str | Path | None = None) -> Path:
        destination = path or self.path
        if not destination or not str(destination).strip():
            raise ValueError("A project path is required")
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        pending = target.with_suffix(target.suffix + ".tmp")
        document = self.to_dict(parked=False); change=None
        # Save As is a publication transaction. A denied/full destination must
        # not re-associate the live edit with a file that was never written.
        document['path'] = str(target)
        document['modified_at'] = time.time()
        if self.portable_media:
            import os
            def relative_sources(body):
                for timeline in body.get('other_timelines',[]):relative_sources(timeline['data'])
                for item in body.get('timeline',body.get('items',[])):
                    from .motion_audio import rebase
                    rebase(item.get('graphic_data',{}).get('scene',{}),target.parent,True)
                    for effect in item.get('effects',[]):
                        if effect.get('name') in ('Object Tracking','Attach Image'):
                            for marker in [effect]+effect.get('markers',[]):
                                if marker.get('image'):
                                    try:marker['image']=os.path.relpath(marker['image'],target.parent)
                                    except ValueError:pass
                    for node in item.get('graphic_data',{}).get('scene',{}).get('nodes',[]):
                        if node.get('kind')=='image' and node.get('source'):
                            try:node['source']=os.path.relpath(node['source'],target.parent)
                            except ValueError:pass
                    data=item.get('graphic_data',{}); parameters=data.get('parameters',{})
                    if data.get('preset') and isinstance(parameters,dict) and isinstance(parameters.get('image'),str) and parameters['image']:
                        try:parameters['image']=os.path.relpath(parameters['image'],target.parent)
                        except ValueError:pass
                for media in body.get("media", []):
                    if media.get("compound"):
                        relative_sources(media["compound"])
                        media["path"] = ""  # disposable compound render cache
                    if media.get("timeline_preset"):
                        relative_sources(media["timeline_preset"])
                    if not media.get("compound") and media.get("path"):
                        try:media["path"] = os.path.relpath(media["path"], target.parent)
                        except ValueError:pass  # a Save As on another Windows volume
                    if media.get("thumbnail"):
                        try:media["thumbnail"] = os.path.relpath(media["thumbnail"], target.parent)
                        except ValueError:pass
            relative_sources(document); change=relative_sources
        from .project_timelines import document_text,row_text
        rows=[row_text(row,change,str(target.parent) if change else '') for row in self.other_timelines]
        pending.write_text(document_text(document,rows,2), encoding="utf-8")
        pending.replace(target)
        self.path = document['path']
        self.modified_at = document['modified_at']
        return target

    @classmethod
    def load(cls, path: str | Path) -> "Project":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if raw.get("portable_media"):
            base = Path(path).resolve().parent
            def absolute_sources(body):
                for timeline in body.get('other_timelines',[]):absolute_sources(timeline['data'])
                for item in body.get('timeline',body.get('items',[])):
                    from .motion_audio import rebase
                    rebase(item.get('graphic_data',{}).get('scene',{}),base)
                    for effect in item.get('effects',[]):
                        if effect.get('name') in ('Object Tracking','Attach Image'):
                            for marker in [effect]+effect.get('markers',[]):
                                if marker.get('image') and not Path(marker['image']).is_absolute():marker['image']=str((base/marker['image']).resolve())
                    for node in item.get('graphic_data',{}).get('scene',{}).get('nodes',[]):
                        if node.get('kind')=='image' and node.get('source') and not Path(node['source']).is_absolute():node['source']=str((base/node['source']).resolve())
                    data=item.get('graphic_data',{}); parameters=data.get('parameters',{})
                    if data.get('preset') and isinstance(parameters,dict) and isinstance(parameters.get('image'),str) and parameters['image'] and not Path(parameters['image']).is_absolute():parameters['image']=str((base/parameters['image']).resolve())
                for media in body.get("media", []):
                    if media.get("compound"):
                        absolute_sources(media["compound"])
                    if media.get("timeline_preset"):
                        absolute_sources(media["timeline_preset"])
                    if not media.get("compound") and media.get("path") and not Path(media["path"]).is_absolute():
                        media["path"] = str((base / media["path"]).resolve())
                    if media.get("thumbnail") and not Path(media["thumbnail"]).is_absolute():
                        media["thumbnail"] = str((base / media["thumbnail"]).resolve())
            absolute_sources(raw)
        project = cls.from_dict(raw)
        project.path = str(path)
        return project

    @classmethod
    def from_dict(cls, raw: dict) -> "Project":
        raw = copy.deepcopy(raw)
        if 'active_timeline_id' in raw:raw['active_timeline_id']=str(raw['active_timeline_id'] or 'timeline_1')
        if 'timeline_name' in raw:raw['timeline_name']=str(raw['timeline_name'] or 'Timeline 1').strip()[:120]
        if 'timeline_number' in raw:
            try:raw['timeline_number']=max(1,int(raw['timeline_number']))
            except (TypeError,ValueError):raise ValueError('Invalid saved timeline order.')
        from .render_history import records
        raw['render_history']=records(raw.get('render_history',[]))
        raw["settings"] = ProjectSettings(**_known(ProjectSettings, raw.get("settings", {})))
        raw["subtitle_style"] = CaptionStyle(**_known(CaptionStyle,raw.get("subtitle_style",{})))
        raw["media"] = [MediaItem(**_known(MediaItem, x)) for x in raw.get("media", [])]
        items = []
        for x in raw.get("timeline", []):
            x = _known(TimelineItem, x)
            if x.get("effects"):x["effects"]=[e for e in x["effects"] if not (isinstance(e,dict) and e.get("name") in REMOVED_EFFECTS)]
            x["crop"] = Crop(**_known(Crop, x.get("crop", {})))
            x["transform"] = Transform(**_known(Transform, x.get("transform", {})))
            items.append(TimelineItem(**x))
        raw["timeline"] = items
        captions = []
        for x in raw.get("captions", []):
            x = _known(Caption, x)
            x.setdefault("customize",True)
            x["style"] = CaptionStyle(**_known(CaptionStyle, x.get("style", {})))
            captions.append(Caption(**x))
        raw["captions"] = captions
        transitions = []
        for x in raw.get("transitions", []):
            try:
                transitions.append(Transition.from_dict(x))
            except Exception:
                pass
        raw["transitions"] = transitions
        if 'other_timelines' in raw:
            from .project_timelines import decode_states
            raw['other_timelines']=decode_states(raw)
        project = cls(**_known(cls, raw))
        project.ensure_track_model()
        return project


# Dropped when an older project is opened; the saved file is left as it is.
REMOVED_EFFECTS = ("AI Enhance", "Party Hat", "Face Mask", "Puppy Ears & Nose", "Cat Ears & Whiskers", "AR Plague Mask")


def clock_style(data: dict[str, Any]) -> CaptionStyle:
    """The text style of a Timer or Stopwatch: the same settings a title has. Older timers kept a few loose
    values (font, size, colour, glow, card); those are carried over once."""
    return CaptionStyle(name="Timer",animation="none",position_x=.5,position_y=.5,font=str(data.get("font","Arial")),font_face="Bold",
        size=round(float(data.get("font_size",72.))),color=str(data.get("color","#ffffff")),outline_width=0,shadow=0,shadow_enabled=False,
        glow_enabled=bool(data.get("glow_enabled",False)),glow_follow_color=False,glow_color=str(data.get("glow_color","#55ffff")),
        glow_radius=float(data.get("glow_radius",12.)),glow_opacity=float(data.get("glow_opacity",55.)),
        background_enabled=bool(data.get("bg_enabled",True)),background_color=str(data.get("bg_color","#15181f")),
        background_opacity=float(data.get("bg_opacity",88.)),background_outline=str(data.get("border_color","#3d8cff")),
        background_outline_width=float(data.get("border_width",2.5)),background_radius=float(data.get("corner_radius",16.))/1080.)


def _known(dataclass_type: type, values: dict[str, Any]) -> dict[str, Any]:
    allowed = {f.name for f in fields(dataclass_type)}
    return {k: v for k, v in values.items() if k in allowed}


def _track_number(track: str) -> int:
    try:return int(track.rsplit("_",1)[1])
    except (IndexError,ValueError):return 9999


def make_vertical_group(media: MediaItem, start: float = 0.0,
                        in_point: float = 0.0, duration: float | None = None,
                        video_tracks: list[str] | None = None, audio_track: str = "audio_1") -> list[TimelineItem]:
    duration = duration or max(0.1, media.duration - in_point)
    video_tracks=video_tracks or default_video_tracks()
    while len(video_tracks)<3:video_tracks.append(f"video_{len(video_tracks)+1}")
    group = uid()
    base = dict(media_id=media.id, start=start, duration=duration,
                in_point=in_point, group_id=group)
    return [
        TimelineItem(uid(), track=video_tracks[0], crop=Crop(), role="background",
                     transform=Transform(0.5, 0.5, 1.0), **base),
        TimelineItem(uid(), track=video_tracks[1], crop=Crop(), role="content",
                     transform=Transform(0.5, 0.67, 1.0), **base),
        TimelineItem(uid(), track=video_tracks[2], role="facecam", is_webcam=True,
                     crop=Crop(0.0, 0.0, 1.0, 0.48),
                     transform=Transform(0.5, 0.18, 1.0, shape="rectangle"), **base),
    ] + ([TimelineItem(uid(), track=audio_track, role="source_audio", transform=Transform(), **base)] if media.has_audio else [])
