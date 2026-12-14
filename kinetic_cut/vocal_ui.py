"""Simple first-use download -> save -> optional replacement workflow."""
import copy,threading
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog,QMessageBox,QProgressDialog
from . import vocal_component as component


def same_audio(project,item):
    """Every clip on this clip's layer that plays the same file, this one included."""
    return sorted((i for i in project.timeline if i.track==item.track and i.media_id==item.media_id),key=lambda i:i.start)


def ask_scope(window,media,count):
    """'all', 'one' or '' when the user cancels."""
    box=QMessageBox(window); box.setWindowTitle("Vocal Only"); box.setIcon(QMessageBox.Question)
    box.setText(f"This layer has {count} clips cut from the same audio.")
    box.setInformativeText(f"{media.name}\n\nAll of them can be made vocal-only together. Each one keeps its exact place, length and settings on the timeline.")
    every=box.addButton(f"All {count} clips",QMessageBox.AcceptRole); one=box.addButton("Only this clip",QMessageBox.ActionRole)
    box.addButton(QMessageBox.Cancel); box.setDefaultButton(every); box.exec()
    chosen=box.clickedButton(); box.deleteLater()
    return 'all' if chosen is every else 'one' if chosen is one else ''


def begin(window):
    from .ui import Worker
    from .media import probe
    from .media_insert import source_key
    item=window.project.item_by_id(window.timeline.selected_id)
    if getattr(window,"_vocal_busy",False):QMessageBox.information(window,"Vocal Only","A Vocal Only job is already running."); return
    if not item or item.track not in window.project.audio_tracks or window.project.track_states.get(item.track,{}).get("locked"):
        QMessageBox.information(window,"Vocal Only","Drop Vocal Only onto an unlocked audio clip."); return
    media=window.project.media_by_id(item.media_id)
    if not media or not media.has_audio:QMessageBox.information(window,"Vocal Only","The selected clip has no audio stream."); return
    root=component.component_root(); needs_download=not component.ready(root)
    if needs_download:
        from .component_ui import offer
        if not offer(window,'vocals'):return
        needs_download=False
    if not component.graphics_runtime():
        from .component_ui import offer
        from .enhance_component import default_acceleration,ready as enhance_ready
        if default_acceleration()!='CUDA' or enhance_ready():
            QMessageBox.information(window,"Vocal Only","Vocal Only runs on an NVIDIA graphics card and needs the AI Enhance component installed with CUDA acceleration."); return
        if not offer(window,'enhance') or not component.graphics_runtime():return
    project=window.project; pieces=same_audio(project,item); scope='one'
    if len(pieces)>1:
        scope=ask_scope(window,media,len(pieces))
        if not scope or window.project is not project or project.item_by_id(item.id) is not item:return
    if scope=='one':pieces=[item]
    # Joined pieces start part-way into the file, which only a lossless file seeks to exactly.
    suffix,kind=(".flac","FLAC audio (*.flac)") if scope=='all' else (".mp3","MP3 audio (*.mp3)")
    folder=Path(media.path); n=1; suggested=folder.with_name(folder.stem+"-vocals"+suffix)
    while suggested.exists():n+=1; suggested=folder.with_name(f"{folder.stem}-vocals {n}{suffix}")
    output,_=QFileDialog.getSaveFileName(window,"Save vocal-only audio",str(suggested),kind)
    if not output:return
    if Path(output).suffix.lower()!=suffix:output+=suffix
    if source_key(output)==source_key(media.path):QMessageBox.warning(window,"Vocal Only","Choose a different filename; the original media cannot be overwritten."); return
    if any(m.path and source_key(m.path)==source_key(output) and any(i.media_id==m.id for i in project.timeline) for m in project.media):
        QMessageBox.warning(window,"Vocal Only","That file is already used on the timeline. Choose a different filename."); return
    snapshots={i.id:copy.deepcopy(i) for i in pieces}; settings=copy.deepcopy(window.settings); source=media.path
    if scope=='all':ranges,offsets=component.plan_ranges([(i.id,i.in_point,i.source_duration) for i in pieces],media.duration)
    else:ranges,offsets=[(item.in_point,item.source_duration)],{item.id:0}
    progress=QProgressDialog("Preparing Vocal Only…","Cancel",0,100,window); progress.setWindowTitle("Vocal Only"); progress.setWindowModality(Qt.NonModal); progress.setMinimumDuration(0); progress.setAutoClose(False); progress.setAutoReset(False); progress.resize(480,150); progress.show()
    cancel=threading.Event(); window._vocal_busy=True; window._vocal_cancel=cancel
    def cancelling():
        cancel.set(); window.statusBar().showMessage("Cancelling Vocal Only; cleaning up temporary files…")
    progress.canceled.connect(cancelling)
    def work():
        report=lambda value:worker.signals.progress.emit(value)
        if needs_download:component.install(report,cancel,root)
        component.process_ranges(root,source,ranges,output,settings.get("ffmpeg","ffmpeg"),report,cancel)
        return probe(output,settings.get("ffprobe","ffprobe"),settings.get("ffmpeg","ffmpeg"))
    worker=Worker(work)
    def updated(value):
        if window.transport.closed:return
        percent,text=value; progress.setValue(max(0,min(100,int(percent)))); progress.setLabelText(text); window.statusBar().showMessage(text.splitlines()[0])
    worker.signals.progress.connect(updated)
    def finish():
        window._vocal_busy=False; window._vocal_cancel=None
        if not window.transport.closed:progress.close()
    def done(asset):
        finish()
        if window.transport.closed:return
        def unchanged():
            if window.project is not project or window.current_page!=0:return []
            return [i for i in (project.item_by_id(key) for key in snapshots) if i and i==snapshots[i.id] and not project.track_states.get(i.track,{}).get("locked")]
        if not unchanged():
            QMessageBox.information(window,"Vocal Only saved",f"Saved to:\n{output}\n\nThe original audio changed or is locked, so it was not replaced. Import the file when you are ready."); return
        # Choosing every clip already said yes to replacing them.
        if scope=='one' and QMessageBox.question(window,"Vocal Only ready",f"Saved to:\n{output}\n\nReplace this audio clip in the timeline with the vocal-only MP3?\n\nVideo, clip timing and existing audio settings will stay unchanged. You can Undo the replacement.",QMessageBox.Yes|QMessageBox.No,QMessageBox.Yes)!=QMessageBox.Yes:return
        ready=unchanged()
        if not ready:return
        existing=next((m for m in project.media if source_key(m.path)==source_key(asset.path)),None)
        if existing:
            # A pool entry whose file was just written again: its length and waveform are new.
            for key in ('duration','has_audio','stream_durations'):setattr(existing,key,getattr(asset,key))
            asset=existing; window.request_waveform(asset)
        else:project.media.append(asset)
        for current in ready:current.media_id=asset.id; current.in_point=offsets[current.id]
        window.model_changed(); window.refresh_media(); window.seek(project.playhead)
        from .effects_library import used
        used(window, 'Vocal Only')
        skipped=len(snapshots)-len(ready)
        window.statusBar().showMessage((f"{len(ready)} audio clips replaced" if scope=='all' else "Audio replaced")+" with Vocal Only · linked video unchanged"+(f" · {skipped} changed meanwhile and left alone" if skipped else "")+" · Undo available",6000)
    def failed(detail):
        was_cancelled=cancel.is_set(); finish()
        if window.transport.closed:return
        if was_cancelled:window.statusBar().showMessage("Vocal Only cancelled · timeline unchanged",5000)
        else:QMessageBox.warning(window,"Vocal Only could not finish",detail[-2200:]+"\n\nYour timeline and original media were not changed. You can retry Vocal Only.")
    worker.signals.result.connect(done); worker.signals.error.connect(failed); window.start_worker(worker)
