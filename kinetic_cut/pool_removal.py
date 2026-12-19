"""Bin removal. Media Pool removal goes through the project's deletion (with confirmation when clips use it).

Power Bin entries are saved templates: adding one to a timeline imports its own Media Pool item with the
saved settings, so removing the bin entry never touches the project, its Media Pool or any timeline."""
from PySide6.QtWidgets import QMessageBox


def remove(panel,ids,folder):
    window=panel.window
    if window.current_page!=0 or not ids:return False
    project=window.project
    if folder=='project':
        media_ids={m.id for m in project.media if m.id in ids}
    else:
        if not any(e['folder']==folder and e['media']['id'] in ids for e in panel.power.data['media']):return False
        panel.power.data['media']=[e for e in panel.power.data['media'] if not(e['folder']==folder and e['media']['id'] in ids)]
        panel.power.save();panel.refresh(preserve=True)
        return True
    from .project_timelines import inactive_media_ids
    if media_ids & inactive_media_ids(project):
        QMessageBox.information(window,'Media used in another timeline','This media is used in another timeline. Remove its clips there before removing it from the shared Media Pool.')
        return False
    clips=[i for i in project.timeline if i.media_id in media_ids]
    if any(project.track_states.get(i.track,{}).get('locked') for i in clips):
        QMessageBox.information(window,'Media on locked tracks','Unlock the affected timeline tracks before removing this media.')
        return False
    if clips:
        answer=QMessageBox.warning(window,'Remove media used in timeline',
            f'{len(ids)} selected media item(s) detected. Removing them from the Media Pool'+
            f' will also remove {len(clips)} timeline clip(s).\n\nOriginal source files will stay on disk.',
            QMessageBox.Ok|QMessageBox.Cancel,QMessageBox.Cancel)
        if answer!=QMessageBox.Ok:return False
    window.timeline.cancel_drag()
    project.delete({i.id for i in clips})
    project.media=[m for m in project.media if m.id not in media_ids]
    if window.current_media_id in media_ids:window.current_media_id=''
    window.model_changed()
    panel.refresh(preserve=True)
    return True
