"""Unsaved document protection before any editor shutdown actions."""
import json
from PySide6.QtWidgets import QApplication, QMessageBox
DIAGNOSTIC_CLEANUP = False


def document_key(project):
    from .project_timelines import digest
    data = project.to_dict(parked=False)
    def clean(body):
        for field in ('modified_at', 'playhead', 'path', 'render_history'):
            body.pop(field, None)
        for media in body.get('media', []):
            for derived in ('thumbnail', 'video_codec', 'stream_durations'):
                media.pop(derived, None)        # filled in by background probing; not an edit
            if media.get('compound'):
                media.pop('path', None)  # Regenerated preview, not the source.
                clean(media['compound'])
    clean(data)
    data['other_timelines'] = [digest(row) for row in project.other_timelines]
    return json.dumps(data, sort_keys=True, default=str)


UNNAMED = {'', 'Untitled Short', 'Untitled Project'}


def title(document):
    """What the project is called on screen: its file, or its own name before the first save."""
    from pathlib import Path
    return Path(document.path).stem if document.path else document.name


def name_after_file(document, path):
    """A saved project never keeps calling itself 'Untitled Short'."""
    from pathlib import Path
    if document.name.strip() in UNNAMED:
        document.name = Path(path).stem


def mark_saved(window, document=None):
    window._saved_close_key = document_key(document or window.compounds.root())


def has_unsaved(window):
    """True when closing now would lose work: a saved project that changed, or an unsaved one with content."""
    window.flush_text_edit()
    document = window.compounds.root()
    if not document.path and not (document.timeline or document.captions or document.other_timelines):
        return False
    if document.path and getattr(window, '_saved_close_key', None) == document_key(document):
        return False
    return True


def confirm_close(window):
    # Explicit fixture cleanup only; normal launches never set this property.
    if DIAGNOSTIC_CLEANUP or QApplication.instance().property('kineticTestDiscardUnsaved'):
        return True
    if getattr(window, '_exit_confirmed', False):      # an exit the user's assistant already checked (saved or explicitly discarded)
        return True
    if not has_unsaved(window):
        return True
    document = window.compounds.root()
    box = QMessageBox(window)
    box.setWindowTitle('Save changes before closing?')
    box.setIcon(QMessageBox.Warning)
    box.setText(f'Save changes to “{title(document)}”?')
    box.setInformativeText('Your unsaved changes will be lost if you close without saving.')
    box.setStandardButtons(QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
    box.setDefaultButton(QMessageBox.Save)
    box.setEscapeButton(QMessageBox.Cancel)
    answer = box.exec()
    if answer == QMessageBox.Save:
        return bool(window.save_project())
    return answer == QMessageBox.Discard
