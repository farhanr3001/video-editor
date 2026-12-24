"""Choosing the photo, preparing in the background and the Inspector controls of Face Swap.

The clip keeps playing with its own face until the swap is ready; then the new face simply appears. One clip is prepared
at a time, on the graphics card, taking turns with the face tracker."""
import copy, threading
from pathlib import Path
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImageReader, QPixmap
from PySide6.QtWidgets import QWidget, QFormLayout, QPushButton, QLabel, QHBoxLayout, QDialog, QMessageBox, QProgressBar, QFileDialog
from . import face_filters as ff, face_swap as fs

SETUP_TEXT = ('Face Swap runs on your graphics card. It needs a one-time download of about 1 GB (the face models from the FaceFusion project, for non-commercial use).\n\nDownload it now?')


def choose_photo(window, current=''):
    """The picture of the face to use, or ''. Opens where the last one was picked."""
    folder = str(Path(current).parent) if current else window.settings.get('face_swap_folder', '')
    path, _ = QFileDialog.getOpenFileName(window, 'Choose a photo of the face', folder, fs.PICTURES)
    if not path: return ''
    if not QImageReader(path).canRead(): QMessageBox.warning(window, fs.NAME, 'This picture could not be read. Choose a JPG, PNG or WebP photo.'); return ''
    window.settings['face_swap_folder'] = str(Path(path).parent); return path


def add(window, photo=None):
    """Pick a photo, add Face Swap to the selected clip and start preparing it."""
    from .effects import compatible
    item = window.project.item_by_id(window.timeline.selected_id)
    if not compatible(fs.NAME, item, window.project): window.statusBar().showMessage('Select an unlocked video or image clip to apply ' + fs.NAME, 4000); return
    photo = photo or choose_photo(window)
    if not photo or window.project.item_by_id(item.id) is not item: return
    window.flush_text_edit(); item.effects.append(fs.default_effect(photo)); window.model_changed(); window.select_item(item.id); window.inspector.tabs.setCurrentIndex(2)
    window.inspector.effect_picker.setCurrentIndex(len(item.effects) - 1)
    from .effects_library import used
    used(window, fs.NAME); start(window)


def start(window):
    """The user asked for it: try again even if it failed or was cancelled before."""
    window.__dict__.get('_swap_failed', set()).clear(); window._swap_declined = False
    from .face_ui import ensure as next_face_job
    next_face_job(window)


def _key(item, media, effect): return repr(fs.plan(media, item, effect))


def _current(project, item_id, key):
    """The effect a finished or running job still belongs to, or None when the clip, crop, box or photo changed meanwhile."""
    item = project.item_by_id(item_id); media = project.media_by_id(item.media_id) if item else None
    for effect in (fs.active(item) if media else ()):
        try:
            if _key(item, media, effect) == key: return effect
        except OSError: pass
    return None


def ensure(window):
    """Prepare the next clip that needs it. Called by face_ui.ensure when no face is waiting to be tracked."""
    from . import face_runtime
    from .face_ui import FaceSetupDialog, ensure as next_face_job
    from .ui import Worker
    if getattr(window, '_face_busy', False) or getattr(window, '_closing', False): return
    failed = window.__dict__.setdefault('_swap_failed', set()); project = window.project
    todo = [row for row in fs.waiting(project) if _key(*row) not in failed]
    if not todo: return
    setup = None
    if not fs.ready():
        if getattr(window, '_swap_declined', False): return
        if QMessageBox.question(window, fs.NAME, SETUP_TEXT) != QMessageBox.Yes: window._swap_declined = True; window.inspector.refresh_effect(); return
        setup = FaceSetupDialog(window); setup.setWindowTitle('Setting up Face Swap'); setup.note.setText('You can keep editing. The clip is prepared as soon as this finishes.'); window._face_setup = setup; setup.show()
    item, media, effect = todo[0]; key = _key(item, media, effect); snapshot = copy.deepcopy(item); asset = copy.deepcopy(media); chosen = copy.deepcopy(effect)
    ffmpeg = window.settings.get('ffmpeg', 'ffmpeg'); cancel = threading.Event(); stale = threading.Event(); window._face_busy = True; window._face_cancel = cancel; notes = window.__dict__.setdefault('_swap_notes', {}); notes.pop(item.id, None)
    window._swap_progress = (item.id, 0., 'Setting up Face Swap' if setup else 'Starting'); panel = window.inspector.swap_panel; panel.show_progress()
    if setup: setup.cancel_button.clicked.connect(cancel.set)

    def work():
        def emit(value): worker.signals.progress.emit((min(100., max(0., float(value[0]))), str(value[1])))
        if setup: fs.install(emit, cancel); worker.signals.progress.emit((-1., ''))
        return fs.prepare(asset, snapshot, chosen, ffmpeg, emit, cancel)

    def finish():
        window._face_busy = False; window._face_cancel = None; window._swap_progress = None; ff._wanted.discard(item.id)

    def done(record):
        finish()
        if getattr(window, '_closing', False) or window.project is not project: return
        used = 0
        for other in project.timeline:                       # both halves of a clip that was split meanwhile
            source = project.media_by_id(other.media_id)
            for entry in fs.active(other):
                if source and entry.get('photo_id') and not fs.prepared(entry, other, source) and fs.usable(record, source, other, entry): entry['analysis'] = copy.deepcopy(record); used += 1
        fs._memo.clear()
        if used: window.model_changed(); window.statusBar().showMessage(_result(record), 7000)
        window.inspector.refresh_effect(); panel.show_progress(); QTimer.singleShot(50, lambda: next_face_job(window))

    def failed_(detail):
        finish(); cancelled = cancel.is_set()
        if getattr(window, '_closing', False): return
        if not stale.is_set():
            failed.add(key); reason = 'cancelled' if cancelled else (detail.strip().splitlines() or ['unknown error'])[-1][-220:]
            notes[item.id] = 'Cancelled. Press Prepare to start again.' if cancelled else 'Face Swap did not finish: ' + reason
            window.statusBar().showMessage('Face Swap ' + ('cancelled' if cancelled else 'did not finish: ' + reason), 10000)
            if setup and not setup.done_: setup.finish('Face Swap could not be set up: ' + reason, failed=True); setup.setWindowTitle('Face Swap could not be set up')
        if window.project is project: window.inspector.refresh_effect()
        panel.show_progress(); QTimer.singleShot(50, lambda: next_face_job(window))

    def update(value):
        if cancel.is_set() or getattr(window, '_closing', False): return
        if value[0] < 0:
            setup.finish('Face Swap is ready. Your clip is being prepared now.'); setup.setWindowTitle('Face Swap is ready'); return
        if window.project is project and _current(project, item.id, key) is None: stale.set(); cancel.set(); return          # changed or removed: do not finish work nobody needs
        text = str(value[1]).splitlines()[0]; window._swap_progress = (item.id, value[0], text); window.statusBar().showMessage(f'{text} · {round(value[0])}%', 15000)
        if setup and not setup.done_: setup.report(value)
        panel.show_progress()
    worker = Worker(work); worker.cancel_callback = cancel.set; worker.signals.progress.connect(update); worker.signals.result.connect(done); worker.signals.error.connect(failed_); window.start_worker(worker)


def _result(record):
    found, total = record['face_frames'], record['frames']
    if not found: return 'No face was found in this clip. Draw a face box to help.'
    return 'Face swapped in every frame.' if found == total else f'Face swapped in {round(100 * found / total)}% of the frames. The rest show no clear face.'


class SwapControls(QWidget):
    def __init__(self, inspector):
        from .properties import ValueRow
        super().__init__(inspector); self.inspector = inspector; self.form = QFormLayout(self); self.form.setContentsMargins(0, 0, 0, 0)
        row = QWidget(); line = QHBoxLayout(row); line.setContentsMargins(0, 0, 0, 0)
        self.photo = QLabel(); self.photo.setFixedSize(64, 64); self.photo.setAlignment(Qt.AlignCenter); self.photo.setAccessibleName('Face photo'); line.addWidget(self.photo)
        self.pick = QPushButton('Choose photo…'); self.pick.setToolTip('A sharp photo that looks towards the camera works best.'); self.pick.clicked.connect(self.pick_photo); line.addWidget(self.pick, 1); self.form.addRow('Face', row)
        self.opacity = ValueRow(0, 100, 100, 1); self.opacity.edited.connect(lambda value, delta: self.inspector.updating or self.inspector.edit_effect('opacity', value)); self.form.addRow('Opacity (%)', self.opacity)
        self.status = QLabel(); self.status.setWordWrap(True); self.status.setObjectName('emptyState'); self.form.addRow(self.status)
        self.bar = QProgressBar(); self.bar.setRange(0, 100); self.bar.setFormat('%p%'); self.bar.hide(); self.form.addRow(self.bar)
        row = QWidget(); line = QHBoxLayout(row); line.setContentsMargins(0, 0, 0, 0)
        self.draw = QPushButton('Draw face box…'); self.draw.setToolTip('Swap only the face inside a box. Useful when several people are in the picture.'); self.draw.clicked.connect(self.draw_box)
        self.clear = QPushButton('Clear box'); self.clear.clicked.connect(lambda: self.set_box(None))
        self.go = QPushButton('Prepare'); self.go.clicked.connect(self.prepare_or_cancel)
        for button in (self.draw, self.clear, self.go): line.addWidget(button)
        self.form.addRow(row); self.shown = None; self.hide()

    def _item(self):
        window = self.inspector.window; item = window.project.item_by_id(self.inspector.item_id)
        return window, item, (window.project.media_by_id(item.media_id) if item else None)

    def running(self):
        state = getattr(self.inspector.window, '_swap_progress', None); return state if state and state[0] == self.inspector.item_id else None

    def refresh(self, effect):
        mine = bool(effect and effect.get('name') == fs.NAME); self.setVisible(mine)
        if not mine: return
        window, item, media = self._item(); self.setEnabled(effect.get('enabled', True)); previous = self.inspector.updating; self.inspector.updating = True
        try: self.opacity.set_values([fs.descriptor(effect)['f4'][2] * 100])
        finally: self.inspector.updating = previous
        path = effect.get('photo', '')
        if self.shown != path:
            reader = QImageReader(path); reader.setAutoTransform(True); image = reader.read() if path else None
            self.photo.setPixmap(QPixmap.fromImage(image.scaled(64, 64, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation).copy(0, 0, 64, 64)) if image and not image.isNull() else QPixmap()); self.shown = path
        name = Path(path).name if path else 'Choose photo…'; self.pick.setText(self.pick.fontMetrics().elidedText(name, Qt.ElideMiddle, 150)); self.pick.setToolTip((path + '\n' if path else '') + 'A sharp photo that looks towards the camera works best.')
        try: record = fs.prepared(effect, item, media) if item else None
        except OSError: record = None
        box = fs.guide_of(effect); self.clear.setEnabled(bool(box)); note = getattr(window, '_swap_notes', {}).get(item.id if item else '')
        self.settled = _result(record) if record else 'Choose a photo of the face to use.' if not path else note or 'Not prepared yet. The clip shows its own face until it is ready.'
        if box: self.settled += ' Face box set.'
        self.done = bool(record); self.show_progress()

    def show_progress(self):
        """The bar, the time left and Cancel while this clip is being prepared; otherwise what the state is."""
        if self.isHidden() or not hasattr(self, 'settled'): return
        state = self.running(); self.bar.setVisible(bool(state)); self.go.setText('Cancel' if state else 'Prepare'); self.go.setVisible(bool(state) or not self.done)
        other = getattr(self.inspector.window, '_face_busy', False) and not state and not self.done
        self.status.setText(state[2] if state else 'Another clip is being prepared first. This one is next.' if other else self.settled)
        if state: self.bar.setValue(round(state[1]))

    def pick_photo(self):
        owner = self.inspector; effect = owner.effect(); window = owner.window
        if not effect or effect.get('name') != fs.NAME or getattr(window, 'current_page', 0) != 0: return
        path = choose_photo(window, effect.get('photo', ''))
        if path and owner.effect() is effect: self.use_photo(path)

    def use_photo(self, path):
        owner = self.inspector; window = owner.window; targets = [entry for _, entry in owner.effect_targets()] or [owner.effect()]
        window.flush_text_edit()
        for effect in targets: fs.set_photo(effect, path)
        self.shown = None; window.__dict__.get('_swap_notes', {}).clear(); window.model_changed(); owner.refresh_effect(); start(window)

    def draw_box(self):
        window, item, media = self._item(); effect = self.inspector.effect()
        if not item or not media or not effect or getattr(window, 'current_page', 0) != 0: return
        from .face_ui import ask_for_box
        box = ask_for_box(window, item, media, fs.guide_of(effect))
        if box: self.set_box(box)

    def set_box(self, box):
        window, item, _ = self._item(); effect = self.inspector.effect()
        if not item or not effect or effect.get('name') != fs.NAME: return
        window.flush_text_edit()
        if box: effect['guide'] = list(box)
        else: effect.pop('guide', None)
        window.__dict__.get('_swap_notes', {}).pop(item.id, None); window.model_changed(); self.inspector.refresh_effect(); start(window)

    def prepare_or_cancel(self):
        window = self.inspector.window; effect = self.inspector.effect()
        if self.running():
            cancel = getattr(window, '_face_cancel', None)
            if cancel: cancel.set(); self.status.setText('Cancelling…')
            return
        if effect and not effect.get('photo_id'): self.pick_photo(); return
        window.__dict__.get('_swap_notes', {}).pop(self.inspector.item_id, None); self.inspector.refresh_effect(); start(window)
