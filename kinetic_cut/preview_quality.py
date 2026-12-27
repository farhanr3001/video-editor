"""Optional seek proxies and automatic, source-preserving codec compatibility."""
from pathlib import Path

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QComboBox

from .config import save_settings
from .job_pause import JobToken
from . import preview_parts


class PreviewQuality(QComboBox):
    PARKED=3  # unfinished copies kept for other timelines; each holds some graphics memory
    def __init__(self,w):
        super().__init__(w)
        self.w=w
        self.busy=False
        self.job_kind=''
        self.failed=set()
        self.ready={}              # Optional 960px optimized previews.
        self.compat_ready={}       # Full-size H.264 previews for AV1 sources.
        self.ready_signatures={}
        self.compat_signatures={}
        self.seek_ready={}; self.seek_signatures={}
        self.inspected_codecs={}
        self.token=None
        # Copies hold only the stretches the open timeline uses (preview_parts), unless that is most of the recording.
        self.worker=None; self.parked={}    # (kind, media id, signature, stretches or None) -> (token, worker), oldest first
        self._key=None; self._home=''; self.parts={}; self.partial=set(); self._copied={}
        self._playing=False; self._pool=QThreadPool(self); self._pool.setMaxThreadCount(8)   # a paused copy keeps its thread
        self.extra_ids=set()
        self._timeline_seen=set(); self._document_identity=None; self._job_media_id=None
        self.addItems(['Preview: Full','Preview: Optimized'])
        self.setCurrentIndex(int(w.settings.get('optimized_preview',False)))
        self.setToolTip('Full keeps source resolution and all effects, with background short-GOP seek copies for faster playback.\nOptimized uses 960px previews. Audio and exports always use originals.')
        self.currentIndexChanged.connect(self.changed)

    @staticmethod
    def _signature(media):
        try:
            stat=Path(media.path).stat()
            return media.path,stat.st_size,stat.st_mtime_ns
        except OSError:
            return None

    def _codec(self,media,signature):
        cached=self.inspected_codecs.get(media.id)
        if cached and cached[0]==signature:return cached[1]
        return str(getattr(media,'video_codec','') or '').lower()

    def _ready(self,media,signature,paths,signatures):
        path=paths.get(media.id)
        return path if path and signatures.get(media.id)==signature and Path(path).is_file() else ''

    def needs_compatible(self,media):
        # Called by the timeline's hot playback/scrub path: never stat a file
        # here. Source signatures are checked in request()/apply() instead.
        inspected=self.inspected_codecs.get(media.id)
        codec=inspected[1] if inspected else str(getattr(media,'video_codec','') or '').lower()
        return codec=='av1' and media.id not in self.w.proxies

    def changed(self):
        if not self.currentIndex():
            self.cancel(optimized_only=True)
            for key in [key for key in self.parked if key[0]=='optimized']:self._drop(key)
        self.failed.clear()
        self.w.settings['optimized_preview']=bool(self.currentIndex())
        save_settings(self.w.settings)
        self.apply()
        self.request()

    def apply(self,force=False):
        w=self.w
        if not hasattr(w,'transport') or (w.transport.playing and not force):return
        wanted={};need=preview_parts.used_ranges(w.project)
        for media in w.project.media:
            if media.kind!='video':continue
            signature=self._signature(media)
            if not signature:continue
            codec=self._codec(media,signature)
            compatible=self._ready(media,signature,self.compat_ready,self.compat_signatures)
            optimized=self._ready(media,signature,self.ready,self.ready_signatures) or self._part('optimized',media,signature,need)
            seek=self._ready(media,signature,self.seek_ready,self.seek_signatures) or self._part('seek',media,signature,need)
            # A prepared optimized H.264 copy remains a temporary AV1 fallback
            # while the full-resolution compatibility copy is being built.
            if self.currentIndex():path=optimized or compatible
            elif codec=='av1':path=seek or compatible or optimized
            else:path=seek
            if path:wanted[media.id]=path
        self.partial={id for id,path in wanted.items() if '-parts-' in Path(path).name}
        if wanted==w.proxies:return
        saved=dict(w.preview.frames)
        changed={id for id in set(wanted)|set(w.proxies) if wanted.get(id)!=w.proxies.get(id)}
        for key in list(w.transport.decoders):
            if key[3]=='video' and key[0] in changed:w.transport.retire_decoder(key)
        w.preview.frames.update(saved)
        w.proxies=wanted
        w.transport.sync(False)

    def _part_files(self,kind,media,signature):
        cached=self.parts.get((kind,media.id))
        if not cached or cached[0]!=signature:cached=self.parts[(kind,media.id)]=(signature,preview_parts.existing(media,kind=='seek'))
        return cached[1]

    def _part(self,kind,media,signature,need):
        """A part copy that holds everything the open timeline shows of this recording."""
        from .video_worker import enabled_for
        if media.id not in need or media.duration<=preview_parts.SHORT or not enabled_for(self.w,media.id):return ''
        return next((path for path,ranges in self._part_files(kind,media,signature) if preview_parts.covers(ranges,need[media.id]) and Path(path).is_file()),'')

    def _stretches(self,kind,media,signature,need):
        """What the next job should copy; None means the whole recording."""
        from .media import proxy_path
        from .video_worker import enabled_for
        if kind not in ('optimized','seek') or media.id not in need or not enabled_for(self.w,media.id):return None
        if proxy_path(media,seek_cache=kind=='seek').is_file():return None
        held=max((ranges for _,ranges in self._part_files(kind,media,signature)),key=lambda rows:sum(b-a for a,b in rows),default=())
        chosen=preview_parts.plan(media,need[media.id],held)
        return tuple(chosen) if chosen else None

    def forget_part(self,media,path):
        """An unreadable part copy: use the original instead of making it again and again."""
        for (kind,media_id),(signature,files) in list(self.parts.items()):
            if media_id==media.id and any(row[0]==path for row in files):
                self.parts[(kind,media_id)]=(signature,[row for row in files if row[0]!=path]);self.failed.add((kind,signature))

    def _copy_kind(self,media,signature):
        """The copy this recording gets in the chosen mode, or nothing."""
        from .video_worker import enabled_for
        codec=self._codec(media,signature);worker=enabled_for(self.w,media.id)
        if media.kind!='video' or media.compound:return ''
        if codec=='av1' and not worker and (not self.currentIndex() or media.width<=960):return 'compat'
        if self.currentIndex():return 'optimized' if media.width>960 else ''
        return 'seek' if worker and codec in ('h264','av1') and not media.has_alpha else ''

    def update_line(self):
        """Green where the open timeline has its preview copy, grey where it does not yet."""
        timeline=getattr(self.w,'timeline',None)
        if timeline is None:return
        need=preview_parts.used_ranges(self.w.project);wanted={}
        for media in self.w.project.media:
            if media.id not in need:continue
            signature=self._signature(media);kind=self._copy_kind(media,signature) if signature else ''
            if not kind or (kind,signature) in self.failed:continue
            paths,signatures={'optimized':(self.ready,self.ready_signatures),'seek':(self.seek_ready,self.seek_signatures),'compat':(self.compat_ready,self.compat_signatures)}[kind]
            if self._ready(media,signature,paths,signatures) or kind!='compat' and self._part(kind,media,signature,need):wanted[media.id]=None;continue
            done=[r for key,rows in self._copied.items() if key[:3]==(kind,media.id,signature) for r in rows]
            if kind!='compat' and media.duration>preview_parts.SHORT:done+=[r for _,rows in self._part_files(kind,media,signature) for r in rows]
            wanted[media.id]=preview_parts.merged(done)
        line=preview_parts.segments(self.w.project,wanted)
        if line==getattr(timeline,'copy_segments',[]):return
        timeline.copy_segments=line;timeline.viewport().update()
        gpu=getattr(timeline,'gpu',None)
        if gpu:gpu.schedule()
        bottom=getattr(getattr(self.w,'timeline_workspace',None),'bottom',None)
        if bottom is not None and bottom.ruler.isVisible():bottom.ruler.update()

    def request(self):
        if getattr(getattr(self.w,'transport',None),'closed',False):return
        self._request()
        # Only now: the job this timeline came back for has been picked up again.
        while len(self.parked)>self.PARKED:     # flicking through timelines gives up the one that got least far
            self._drop(min(self.parked,key=lambda key:sum(b-a for a,b in self._copied.get(key,()))))
        self.update_line()

    def _request(self):
        w=self.w
        identity=w.project.created_at
        if identity!=self._document_identity:
            self._document_identity=identity;self._timeline_seen.clear()
            for key in list(self.parked):self._drop(key)
        placed={i.media_id for i in w.project.timeline if i.track in w.project.video_tracks}
        # A compound is shown through its own clips, so their sources are in use too.
        for media in w.project.media:
            if media.compound and media.id in placed:placed=placed|{i.get('media_id') for i in media.compound.get('timeline',[])}
        self._timeline_seen.update(placed)
        elsewhere={i.get('media_id') for row in w.project.other_timelines for i in row['data'].get('timeline',[])}
        for media in w.project.media:
            if media.compound and media.id in elsewhere:elsewhere=elsewhere|{i.get('media_id') for i in media.compound.get('timeline',[])}
        self._timeline_seen.update(elsewhere)
        used=placed | (self.extra_ids-self._timeline_seen)
        # Cuts keep using the same whole-source job/cache. Only removal of the
        # final video use cancels unfinished preparation; never delete a cache.
        # A source only another timeline uses waits there, and carries on when it is opened.
        if self.busy and self._job_media_id not in used:
            if self._job_media_id in elsewhere and self.job_kind!='inspect':self._park()
            else:self.cancel()
        need=preview_parts.used_ranges(w.project);here=w.project.active_timeline_id
        if self.busy and self._key and self._key[3] and self._job_media_id in need and self._home!=here:
            # The same recording, but the stretches another timeline shows.
            if preview_parts.covers(self._key[3],need[self._job_media_id]):self._home=here
            else:self._park()
        if any(id in need and not any(path==w.proxies.get(id) and preview_parts.covers(ranges,need[id])
                for (_,media_id),(_,files) in self.parts.items() if media_id==id for path,ranges in files) for id in self.partial):
            self.apply(force=True)      # an edit reached beyond the copy: show the original meanwhile
        for key in [key for key in self.parked if key[1] not in used|elsewhere]:self._drop(key)
        from .video_worker import enabled_for
        from .media import proxy_path
        restored=False
        for media in w.project.media:
            if media.id not in used or media.kind!='video' or not enabled_for(w,media.id):continue
            signature=self._signature(media)
            if not signature:continue
            cached=proxy_path(media,seek_cache=True)
            if cached.is_file() and self.seek_signatures.get(media.id)!=signature:
                self.seek_ready[media.id]=str(cached); self.seek_signatures[media.id]=signature; restored=True
        if restored:self.apply()
        # A project switch can retire a decoder just as a cached compatibility
        # worker reports success. Reconcile the path on every request so a
        # ready preview cannot remain black until the user toggles quality.
        active={i.media_id for i in w.project.timeline if i.track in w.project.video_tracks and i.start<=w.project.playhead<i.start+i.duration}
        for media in sorted(w.project.media,key=lambda m:m.id not in active):
            if media.id not in used or media.kind!='video' or media.id in w.proxies:continue
            signature=self._signature(media)
            if signature and self._codec(media,signature)=='av1' and self._ready(media,signature,self.compat_ready,self.compat_signatures):
                self.apply(force=True)
                break
        if self.busy:return
        def missing(kind,media,signature):
            return (kind,signature) not in self.failed and not self._part(kind,media,signature,need)
        for media in sorted(w.project.media,key=lambda m:m.id not in active):
            if media.id not in used or media.kind!='video' or media.compound:continue
            signature=self._signature(media)
            if not signature:continue
            codec=self._codec(media,signature)
            inspected=self.inspected_codecs.get(media.id)
            if not codec and not (inspected and inspected[0]==signature) and ('inspect',signature) not in self.failed:
                self._start('inspect',media,signature)
                return
            from .video_worker import enabled_for
            needs_compat=not enabled_for(w,media.id)
            if codec=='av1' and needs_compat and (not self.currentIndex() or media.width<=960) and not self._ready(media,signature,self.compat_ready,self.compat_signatures) and ('compat',signature) not in self.failed:
                self._start('compat',media,signature)
                return
            if (enabled_for(w,media.id) and not self.currentIndex() and codec in ('h264','av1')
                    and not media.has_alpha and not self._ready(media,signature,self.seek_ready,self.seek_signatures)
                    and missing('seek',media,signature)):
                self._start('seek',media,signature,self._stretches('seek',media,signature,need))
                return
            if self.currentIndex() and media.width>960 and not self._ready(media,signature,self.ready,self.ready_signatures) and missing('optimized',media,signature):
                self._start('optimized',media,signature,self._stretches('optimized',media,signature,need))
                return

    def _show_paused(self,token,worker):
        show=getattr(self.w,'set_worker_paused',None)
        if show and worker is not None:show(worker,token.paused)

    def _park(self):
        if self.token.is_set():return      # already stopping
        self.token.hold('away');self._show_paused(self.token,self.worker)
        self.parked[self._key]=(self.token,self.worker)
        self.busy=False;self.job_kind='';self.token=self.worker=self._job_media_id=None

    def _drop(self,key):
        token,worker=self.parked.pop(key);self._copied.pop(key,None);token.set();self._show_paused(token,worker)

    def playback(self,playing):
        """Playing needs the computer more than a copy does. An AV1 copy keeps going:
        without it there is no picture to play."""
        self._playing=playing
        if self.token and self.job_kind in ('optimized','seek'):self._yield_to_playback()

    def _yield_to_playback(self):
        (self.token.hold if self._playing else self.token.release)('playing');self._show_paused(self.token,self.worker)

    def _start(self,kind,media,signature,ranges=None):
        need=preview_parts.used_ranges(self.w.project).get(media.id,[]);self._home=self.w.project.active_timeline_id
        # A waiting job is as good as a new one when it holds what this timeline shows.
        key=next((key for key in self.parked if key[:3]==(kind,media.id,signature) and (key[3] is None or preview_parts.covers(key[3],need))),(kind,media.id,signature,ranges))
        if key in self.parked:
            self.token,self.worker=self.parked.pop(key)
            self.busy=True;self.job_kind=kind;self._job_media_id=media.id;self._key=key
            self.token.release('away')
            if kind in ('optimized','seek'):self._yield_to_playback()
            else:self._show_paused(self.token,self.worker)
            return
        from .ui import Worker
        from .media import generate_proxy,video_codec
        import copy

        snapshot=copy.deepcopy(media)
        self.busy=True
        self.job_kind=kind
        self._job_media_id=media.id
        token=JobToken()
        self.token=token;self._key=key
        if kind=='inspect':
            worker=Worker(video_codec,snapshot.path,self.w.settings.get('ffprobe','ffprobe'))
        else:
            def report_progress(fraction,message,copied=None):
                worker.signals.progress.emit((fraction,message,[(0.,fraction*snapshot.duration)] if copied is None else copied))
            protected=set(self.seek_ready.values())|set(self.w.proxies.values())|{m.path for m in self.w.project.media}
            if ranges:worker=Worker(preview_parts.generate_parts,snapshot,list(ranges),seek=kind=='seek',ffmpeg=self.w.settings.get('ffmpeg','ffmpeg'),
                                    cancel=token,progress=report_progress,sources=list(self._part_files(kind,media,signature)),protected=protected)
            else:worker=Worker(generate_proxy,snapshot,self.w.settings.get('ffmpeg','ffmpeg'),
                          cancel=token,compatibility=kind=='compat',progress=report_progress,seek_cache=kind=='seek',
                          protected=protected)
            worker.task_label='Prepare preview copy'
            def copied(update):
                if token.is_set() or not (self.token is token or key in self.parked):return
                self._copied[key]=update[2]
                if self.token is token:self.update_line()
            worker.signals.progress.connect(copied)
            if kind=='seek':worker.maintenance=True
            worker.pool=self._pool
        self.worker=worker

        def current():
            live=self.w.project.media_by_id(snapshot.id)
            return live if live and self._signature(live)==signature else None

        def ready(value):
            live=current()
            if token.is_set() or not live:return
            if kind=='inspect':
                self.inspected_codecs[snapshot.id]=(signature,value)
                live.video_codec=value
                if value=='av1':
                    for key in list(self.w.transport.decoders):
                        if key[0]==snapshot.id and key[3]=='video':self.w.transport.retire_decoder(key)
                    self.w.transport.sync(True)
            elif kind=='compat':
                self.compat_ready[snapshot.id]=value
                self.compat_signatures[snapshot.id]=signature
                # The existing AV1 decoder is black; switch as soon as the
                # compatible copy is ready, even while the timeline is playing.
                self.apply(force=True)
                self.w.statusBar().showMessage('AV1 preview ready · '+snapshot.name,5000)
            elif ranges:
                self.parts.pop((kind,snapshot.id),None);self.apply(force=kind=='optimized' and self._codec(live,signature)=='av1')
                self._remove_superseded(kind,live,signature,value)
            elif kind=='seek':
                self.seek_ready[snapshot.id]=value; self.seek_signatures[snapshot.id]=signature
                # Optional seek copies must not flush a healthy playing decoder
                # mid-clip. The existing pause handler applies them when idle.
                self.apply()
            else:
                self.ready[snapshot.id]=value
                self.ready_signatures[snapshot.id]=signature
                self.apply(force=self._codec(live,signature)=='av1')

        def failed(error):
            if not token.is_set():
                self.failed.add((kind,signature))
                if kind=='compat':
                    self.w.statusBar().showMessage('AV1 preview preparation failed. Original media and export are unchanged; check FFmpeg settings.',10000)
                elif kind=='optimized':
                    self.w.statusBar().showMessage('Optimized preview failed; using the available original/compatible video.',10000)

        def finished():
            self._copied.pop(key,None)
            if self.token is token:
                self.busy=False
                self.job_kind=''
                self.token=self.worker=None
                self._job_media_id=None
            elif self.parked.get(key,(None,))[0] is token:self.parked.pop(key)
            self.request()

        worker.signals.result.connect(ready)
        worker.signals.error.connect(failed)
        worker.signals.finished.connect(finished)
        if kind=='compat':
            def show_progress(update):
                if not token.is_set() and current():
                    self.w.statusBar().showMessage(
                        f'Preparing AV1 preview: {round(update[0]*100)}% · {snapshot.name} · original retained for export')
            worker.signals.progress.connect(show_progress)
        self.w.start_worker(worker)
        if kind in ('optimized','seek') and self._playing:self._yield_to_playback()
        if kind=='compat':
            self.w.statusBar().showMessage('Preparing H.264 preview for AV1 video · '+snapshot.name+' · original retained for export')
        elif kind=='optimized':
            self.w.statusBar().showMessage('Preparing optimized preview · '+snapshot.name+' · original retained for export')

    def _remove_superseded(self,kind,media,signature,newest):
        files=dict(self._part_files(kind,media,signature));held=files.get(newest,[])
        for path,ranges in files.items():
            if path!=newest and path not in self.w.proxies.values() and preview_parts.covers(held,ranges):
                try:Path(path).unlink()
                except OSError:pass       # still open somewhere; the daily cleanup takes it
        self.parts.pop((kind,media.id),None)

    def cancel(self,optimized_only=False):
        if self.token and (not optimized_only or self.job_kind=='optimized'):
            self.token.set()

    def close(self):
        self.cancel()
        for key in list(self.parked):self._drop(key)
