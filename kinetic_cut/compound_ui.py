"""Nested-timeline navigation and asynchronous, revision-safe compound caches."""
import copy,os,threading,time
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QWidget,QHBoxLayout,QPushButton,QLabel,QInputDialog,QMessageBox
from .model import Project
from .job_pause import JobToken
from .compounds import create,content,update_asset,choose_form,audio_path,render_asset,validate,reusing

class CompoundController:
    def __init__(self,w):
        self.w=w; self.stack=[]; self.navigating=False; self.pending=set(); self.failed=set(); self.cancellations={}
        self.homes={}; self.workers={}  # target -> the timeline it was asked for, and its job
        self.decoded={}; self.generation=0; self._scene=None; self._names={}
        self._seen=set(); self._current={}  # preview file names wanted this session, and now
        # A picture render starts once the editing pauses, so it never competes with it.
        self._waiting=None; self._quiet=QTimer(w); self._quiet.setSingleShot(True); self._quiet.timeout.connect(self._settled)
        w.preview.compound_failures=self.failed
        self.bar=QWidget(); self.layout=QHBoxLayout(self.bar); self.layout.setContentsMargins(4,0,4,0)
        w.timeline.parentWidget().layout().addWidget(self.bar); self.bar.hide()
    def switched(self):
        if not self.navigating:self.stack=[]
        self.refresh_bar(); self.request_caches()
    def synchronize(self):
        child=self.w.project
        for parent,media_id,_,_ in reversed(self.stack):
            media=parent.media_by_id(media_id)
            if media and media.compound!=content(child):update_asset(media,child); parent.touch()
            child=parent
        return child
    def root(self):return self.synchronize()
    def refresh_bar(self):
        while self.layout.count():
            item=self.layout.takeAt(0)
            if item.widget():item.widget().deleteLater()
        self.bar.setVisible(bool(self.stack))
        for index,(parent,_,_,_) in enumerate(self.stack):
            button=QPushButton(parent.name if index else 'Main Timeline'); button.clicked.connect(lambda _,n=index:self.back(n)); self.layout.addWidget(button); self.layout.addWidget(QLabel('›'))
        self.layout.addWidget(QLabel(self.w.project.name)); self.layout.addStretch()
    def new(self,name=None):
        w=self.w
        if w.current_page!=0:return
        w.flush_text_edit(); w.transport.pause()
        if name is None:
            name,ok=QInputDialog.getText(w,'New Compound Clip','Name',text='Compound Clip')
            if not ok:return
        try:asset,clips=create(w.project,w.timeline.selected_ids,w.timeline.selected_caption_ids,name)
        except ValueError as error:QMessageBox.warning(w,'Compound clip',str(error)); return
        w.model_changed(); w.refresh_media(); w.timeline.select_ids({i.id for i in clips},clips[0].id); self.request_caches()
    def open(self,item_id):
        w=self.w; item=w.project.item_by_id(item_id); media=w.project.media_by_id(item.media_id) if item else None
        if w.current_page!=0 or not media or not media.compound:return
        if w.project.track_states.get(item.track,{}).get('locked'):
            QMessageBox.information(w,'Compound clip','Unlock this track before editing its compound.'); return
        try:validate(media.compound,(media.id,))
        except ValueError as error:QMessageBox.warning(w,'Compound clip',str(error)); return
        w.flush_text_edit(); w.transport.pause(); self.stack.append((w.project,media.id,w._history,w._history_index))
        child=Project.from_dict(media.compound); child.playhead=max(0,min(child.duration,item.source_time(w.project.playhead)))
        self.navigating=True
        try:w.set_project(child)
        finally:self.navigating=False
        self.refresh_bar()
    def decompose(self,item_id):
        w=self.w
        if w.current_page!=0:return
        w.flush_text_edit(); w.transport.pause(); stage=copy.deepcopy(w.project)
        from .compounds import decompose
        try:items,captions=decompose(stage,item_id)
        except ValueError as error:QMessageBox.information(w,'Compound clip',str(error)); return
        for name in ('timeline','captions','media','transitions','video_tracks','audio_tracks','track_names','track_states'):setattr(w.project,name,getattr(stage,name))
        w.project.touch(); w.timeline.select_ids(items); w.model_changed(); w.refresh_media()
    def back(self,index):
        w=self.w
        if w.current_page!=0 or index>=len(self.stack):return
        w.flush_text_edit(); w.transport.pause(); self.synchronize()
        for level,media_key,*_ in self.stack[index:]:
            # A compound can never be longer than what is inside it. Longer contents
            # stay available by dragging its edge, as with any clip.
            inside=level.media_by_id(media_key)
            for item in level.timeline:
                if inside and item.media_id==media_key and not level.track_states.get(item.track,{}).get('locked'):
                    longest=(inside.duration-item.in_point)/item.speed
                    if longest<item.duration-1e-6:item.in_point=min(item.in_point,max(0.,inside.duration-.05)); item.duration=max(.05,(inside.duration-item.in_point)/item.speed); item.fade_out=min(item.fade_out,item.duration); level.touch()
        parent,media_id,history,history_index=self.stack[index]; self.stack=self.stack[:index]
        self.navigating=True
        try:w.set_project(parent)
        finally:self.navigating=False
        w._history=history; w._history_index=history_index; w.commit_history()
        self.refresh_bar(); self.request_caches()
    def live_supported(self):
        """Only the separate graphics renderer draws a compound from its own clips."""
        from .remote_preview import RemotePreview
        return isinstance(getattr(self.w.preview,'gpu',None),RemotePreview)
    def _decode(self,project):
        """Inner timelines, decoded once per change of the compound itself."""
        result={}
        for media in project.media:
            if not media.compound:continue
            known=self.decoded.get(media.id)
            if known is None or known[0] is not media.compound:known=self.decoded[media.id]=(media.compound,Project.from_dict(media.compound))
            result[media.id]=known[1]
        return result
    def plan(self,project):
        with reusing(self._names):return self._plan(project)
    def _plan(self,project):
        """Choose the file behind every compound and list the ones still missing."""
        from .compound_live import expand,shown_compounds
        ffmpeg=self.w.settings.get('ffmpeg','ffmpeg'); used={i.media_id for i in project.timeline}
        strict,_=expand(project,decoded=self._decode(project)) if self.live_supported() else (project,{})
        pictures=shown_compounds(strict); jobs=[]
        for media in pictures:
            target=str(choose_form(strict,media,ffmpeg))
            if not Path(target).is_file():
                # Mixing the sound takes a moment, so it does not wait for the picture.
                if media.has_audio:jobs.append((media,True,str(audio_path(media))))
                jobs.append((media,False,target))
            self.assign(media,target); self._note(media,audio_path(media),target)
        rendered={m.id for m in pictures}
        for media in project.media:
            # Shown through its clips, or only heard: the mixed sound is all it needs.
            if media.compound and media.id in used and media.id not in rendered:
                media.path=str(audio_path(media)); self._note(media,media.path); jobs.append((media,True,media.path))
        return strict,[row for row in jobs if (row[0].has_audio or not row[1]) and not Path(row[2]).is_file()]
    def _note(self,media,*paths):
        """Remember which previews are current, and mark them as used today."""
        names={Path(path).name for path in paths}; self._current[media.id]=names
        for path in paths:
            if Path(path).name not in self._seen:
                self._seen.add(Path(path).name)
                try:os.utime(path)
                except OSError:pass
    def superseded(self):
        """Previews replaced by later edits of the same compound during this session."""
        return self._seen-set().union(*self._current.values())
    @staticmethod
    def assign(media,target):
        sound=str(audio_path(media)) if media.has_audio else target
        media.path=target if Path(target).is_file() or not Path(sound).is_file() else sound
    def scene(self,project):
        """The project as the viewer should draw it, and the compounds drawn from their clips."""
        if not self.live_supported() or not any(m.compound for m in project.media):return project,()
        key=(id(project),project.__dict__.get('_edit_revision',0),self.generation)
        if self._scene is None or self._scene[0]!=key:
            from .compound_live import expand,shown_compounds
            try:
                _,jobs=self.plan(project); waiting={m.id for m,sound,_ in jobs if not sound}
                scene,live=expand(project,(lambda m:m.id in waiting) if waiting else None,self._decode(project))
                with reusing(self._names):
                    for media in shown_compounds(scene):self.assign(media,str(choose_form(scene,media,self.w.settings.get('ffmpeg','ffmpeg'))))
            except ValueError:scene,live=project,()
            self._scene=(key,scene,tuple(live),project)
        return self._scene[1],self._scene[2]
    PAUSE,PATIENCE=1500,10.
    HELD=2  # paused previews kept for other timelines; each holds some graphics memory
    def _hold_other_timelines(self,wanted):
        """Pause a preview another timeline asked for, resume ours, stop outdated ones."""
        project=self.w.project; others={(project.created_at,row['id']) for row in project.other_timelines}
        running=any(target in wanted and not token.paused and not token.is_set() for target,token in self.cancellations.items())
        for target,token in self.cancellations.items():
            if token.is_set():continue
            if target in wanted:
                if token.paused and not running:token.release('away'); running=True
            elif self.homes.get(target) in others:token.hold('away')
            else:token.set()
        held=[token for target,token in self.cancellations.items() if token.paused and target not in wanted]
        for token in held[:max(0,len(held)-self.HELD)]:token.set()
        for target,token in self.cancellations.items():
            if target in self.workers:self.w.set_worker_paused(self.workers[target],token.paused)
    def _settled(self):
        transport=self.w.transport
        if getattr(transport,'closed',False):return
        if (transport.playing or getattr(transport,'scrubbing',False)) and time.monotonic()-(self._waiting or 0)<self.PATIENCE:self._quiet.start(500); return
        self.request_caches(True)
    def request_caches(self,settled=False):
        from .ui import Worker
        w=self.w; project=w.project
        if getattr(w.transport,'closed',False):return
        from .missing_media import is_missing
        if not any(m.compound for m in project.media):
            for token in self.cancellations.values():token.set()
            return
        try:_,jobs=self.plan(project)
        except ValueError:return
        used={i.media_id for i in project.timeline}  # the open timeline only
        for media in project.media:
            if not media.compound or media.id not in used:continue
            if media.has_audio:w.request_waveform(media)
            if Path(media.path).is_file() and not media.path.endswith('-audio.mkv') and (not media.thumbnail or not Path(media.thumbnail).exists()):
                from .media import make_thumbnail
                thumb=make_thumbnail(media.path,'video',w.settings.get('ffmpeg','ffmpeg'))
                if thumb:media.thumbnail=thumb; w.refresh_media()
        wanted={target for _,_,target in jobs}
        self._hold_other_timelines(wanted)
        if any(not token.paused for token in self.cancellations.values()):return
        for media,sound,target in sorted(jobs,key=lambda row:not row[1]):
            if is_missing(media):continue
            if target in self.pending or target in self.failed:continue
            if not sound and not settled:
                if self._waiting is None or not self._quiet.isActive():self._waiting=time.monotonic()
                self._quiet.start(self.PAUSE); break
            self.pending.add(target); snapshot=copy.deepcopy(media)
            token=JobToken(); self.cancellations[target]=token; self.homes[target]=(project.created_at,project.active_timeline_id)
            worker=Worker(render_asset,snapshot,w.settings.get('ffmpeg','ffmpeg'),cancel=token,audio_only=sound,gentle=not sound)
            def ready(path,m=snapshot,p=project,sound=sound):
                self.generation+=1
                # Another visit to the same project counts: the job may have waited meanwhile.
                current=w.project.media_by_id(m.id)
                if w.project.created_at!=p.created_at:return
                if current and current.compound==m.compound:
                    # The same compound now comes from another file: reopen it.
                    for key in list(w.transport.decoders):
                        if key[0]==m.id:w.transport.retire_decoder(key)
                    if not sound:
                        from .media import make_thumbnail
                        thumb=make_thumbnail(path,'video',w.settings.get('ffmpeg','ffmpeg'))
                        if thumb:
                            current.thumbnail=thumb
                            w.timeline.thumbnails.pop(thumb,None)
                            w.timeline._scaled_thumbnails.clear()
                    current.path=path
                    if current.has_audio and m.id not in w.timeline.waveforms:w.request_waveform(current)
                    w.refresh_media()
                w.transport.sync(True); w.timeline.viewport().update()
                if not sound:w.statusBar().showMessage('Compound preview ready · '+m.name,4000)
            def failed(error,t=target,cancel=token):
                if cancel.is_set():return
                for current in w.project.media:
                    if current.path==t:
                        w.timeline.waveform_pending.discard(current.id); w.timeline.waveform_failures.add(current.id)
                w.timeline.viewport().update()
                self.failed.add(t); w.statusBar().showMessage('Compound preparation failed: '+str(error)[-350:],15000)
            def finished(t=target):
                self.pending.discard(t); self.cancellations.pop(t,None); self.homes.pop(t,None); self.workers.pop(t,None); self.request_caches()
            worker.signals.result.connect(ready); worker.signals.error.connect(failed)
            worker.signals.finished.connect(finished); self.workers[target]=worker; w.start_worker(worker)
            if not sound:w.statusBar().showMessage('Rendering the changes on '+media.name+' · its clips are shown without them until it is ready')
            break
    def retry(self):self.failed.clear(); self.request_caches()
    def cancel(self):
        self._quiet.stop()
        for token in self.cancellations.values():token.set()
