"""Drop-and-done audio editing actions. Original files are never touched.

Remove Silence: cuts the dead air out of the dropped audio clip and everything linked
to it, on every layer together, then closes the gaps.
Cut curse words: cuts only the curse out of the audio. Nothing else is cut or moved.
"""
import copy
import threading
from PySide6.QtCore import QObject,Qt,QTimer,Signal
from PySide6.QtWidgets import QMessageBox,QProgressDialog
from .timeline_actions import (continuous_runs,curse_targets,cut_audio,merge_ranges,
    pack_linked,silence_targets)

DONE_MS=900  # long enough to read the result


class ActionProgress(QProgressDialog):
    """Small progress window that closes itself when the work is done."""
    advanced=Signal(float,str)

    def __init__(self,title,message,parent):
        super().__init__(message,"Cancel",0,100,parent)
        self.setWindowTitle(title); self.setMinimumWidth(380)
        self.setWindowModality(Qt.WindowModal)
        self.setAutoClose(False); self.setAutoReset(False); self.setMinimumDuration(0)
        self.stopped=threading.Event(); self.settled=False
        self.canceled.connect(self._cancel)
        self.advanced.connect(self._advance,Qt.QueuedConnection)  # Emitted from the worker thread.
        self.setValue(0); self.show()

    def _cancel(self):
        if not self.settled:self.stopped.set()

    def _advance(self,value,message):
        if self.settled or self.stopped.is_set():return
        self.setValue(max(self.value(),min(99,round(value*100))))
        if message:self.setLabelText(message)

    def finish(self,message=""):
        self.settled=True
        if not message:self.close(); self.deleteLater(); return
        self.setCancelButton(None); self.setLabelText(message); self.setValue(100)
        QTimer.singleShot(DONE_MS,self,self._leave)

    def _leave(self):
        self.close(); self.deleteLater()


def _frames(ranges,fps,length):
    """Cut on whole frames so picture and sound stay exactly together."""
    fps=fps or 60
    return merge_ranges((round(a*fps)/fps,length if length-b<1/fps else round(b*fps)/fps) for a,b in ranges)


def run_action(window,cut_words=False,on_complete=None):
    from .ui import Worker
    project=window.project; audio=project.item_by_id(window.timeline.selected_id)
    title="Cut curse words" if cut_words else "Remove Silence"
    def refuse(message):window.statusBar().showMessage(title+": "+message,7000)
    try:
        if cut_words:main,linked=curse_targets(project,audio); targets=main+linked
        else:targets=silence_targets(project,audio); main=[i for i in targets if i.track==audio.track]; linked=[]
        for item in main:
            media=project.media_by_id(item.media_id)
            if not media or not media.has_audio:
                if item is audio:raise ValueError("that clip has no audio.")
                main=[i for i in main if i is not item]
    except ValueError as error:refuse(str(error)); return
    snapshots=copy.deepcopy(targets); settings=copy.deepcopy(window.settings); selected=audio.id
    paths={m.id:m.path for m in project.media}
    origin=min(i.start for i in targets); group_end=max(i.start+i.duration for i in targets)
    clips=[copy.copy(i) for i in main]; fps=project.settings.fps
    progress=ActionProgress(title,"Preparing the audio…" if cut_words else "Finding the dead space…",window)
    report=progress.advanced.emit; cancelled=progress.stopped.is_set

    def work():
        ffmpeg=settings.get("ffmpeg","ffmpeg")
        if cut_words:
            from .curse_words import find
            return merge_ranges(find([(paths[i.media_id],i.in_point,i.source_duration,i.start,i.speed)
                for i in sorted(clips,key=lambda i:i.start)],settings,cancelled,report))
        from .silence import speech_ranges
        runs=continuous_runs(clips); total=sum(r[2] for r in runs) or 1.; done=0.; keep=[]; heard=False
        # Stretches of the group with no audio of their own are the user's choice: keep them.
        covered=[]
        for media,start,length,at,speed in runs:
            base=done
            ranges=speech_ranges(paths[media],start,length,ffmpeg,cancelled,
                lambda value:report((base+value*length)/total,"Finding the dead space…"))
            heard=heard or bool(ranges); done+=length; covered.append((at-origin,at-origin+length/speed))
            keep+=[(at-origin+a/speed,at-origin+b/speed) for a,b in ranges]
        if not heard:return None
        from .timeline_actions import complement
        return merge_ranges(keep+complement(group_end-origin,covered))
    worker=Worker(work); worker.cancel_callback=progress.stopped.set

    def ready(result):
        if cancelled():progress.finish(); return
        if window.current_page!=0 or window.project is not project or any(project.item_by_id(i.id)!=i for i in snapshots):
            progress.finish(); refuse("stopped because the clips changed while it was working. Nothing was edited."); return
        if result is None:progress.finish("No speech was found, so nothing was cut."); return
        if cut_words and not result:progress.finish("No curse words were found."); return
        before=group_end-origin
        try:
            if cut_words:ids=cut_audio(project,[project.item_by_id(i.id) for i in targets],result)
            else:ids=pack_linked(project,project.item_by_id(selected),_frames(result,fps,group_end-origin))
        except ValueError as error:progress.finish(); refuse(str(error)); return
        if not ids:progress.finish("No dead space was found."); return finished()
        if cut_words:
            window.timeline.select_ids(set()); message=f"Cut {len(result)} curse word{'' if len(result)==1 else 's'}."
        else:
            made=[project.item_by_id(i) for i in ids]; after=max(i.start+i.duration for i in made)-min(i.start for i in made)
            window.timeline.select_ids(set(ids),ids[0]); message=f"Removed {before-after:.1f} s of dead space."
        window.model_changed(); window.seek(min(project.playhead,project.duration))
        from .effects_library import used
        used(window,title)
        window.statusBar().showMessage(title+": "+message+" Ctrl+Z undoes it.",6000)
        progress.finish(message); finished()
    def finished():
        # Follow-up work may open its own progress window: start it after this one is gone.
        if on_complete:QTimer.singleShot(DONE_MS+100,window,on_complete)
    def failed(detail):
        stopped=cancelled(); progress.finish()
        if not stopped:QMessageBox.warning(window,title,detail[-1800:])
    worker.signals.result.connect(ready); worker.signals.error.connect(failed); window.start_worker(worker)
