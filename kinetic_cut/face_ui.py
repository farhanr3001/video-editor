"""Inspector controls and background tracking for the tracked face filters.

A face filter is added like any other effect and shows live in the main viewer, so it is played and scrubbed there.
Tracking runs in the background on the graphics card; until it is ready the clip simply shows unfiltered.
"""
import copy, threading
from PySide6.QtCore import Qt, QTimer, QRectF, QPointF
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget, QFormLayout, QPushButton, QColorDialog, QLabel, QHBoxLayout, QDialog, QVBoxLayout, QDialogButtonBox, QMessageBox, QProgressBar
from . import face_filters as ff


def add(window, name):
    """Add a face filter to the selected clip and start tracking if this clip has not been tracked yet."""
    from .effects import compatible
    item = window.project.item_by_id(window.timeline.selected_id)
    if not compatible(name, item, window.project):
        window.statusBar().showMessage('Select an unlocked video or image clip to apply ' + name, 4000); return
    window.flush_text_edit(); effect = ff.default_effect(name)
    for other in item.effects:                      # one tracking record and one face box per clip
        if other.get('name') in ff.NAMES:
            for key in ('analysis', 'guide'):
                if key in other: effect[key] = copy.deepcopy(other[key])
            break
    item.effects.append(effect); window.model_changed(); window.select_item(item.id); window.inspector.tabs.setCurrentIndex(2)
    window.inspector.effect_picker.setCurrentIndex(len(item.effects) - 1)
    from .effects_library import used
    used(window, name); ensure(window)


def pending(project):
    """Clips whose face filters still need tracking, in timeline order."""
    found = []
    for item in sorted(project.timeline, key=lambda i: i.start):
        if not ff.active(item): continue
        media = project.media_by_id(item.media_id)
        try:
            if media and media.kind in ('video', 'image') and not ff.tracked(item, media): found.append((item, media))
        except OSError: pass
    return found


def ensure(window):
    """Track the next clip that needs it. One at a time, in the background, never blocking the editor."""
    from . import face_runtime
    from .ui import Worker
    if getattr(window, '_face_busy', False) or getattr(window, '_closing', False): return
    failed = window.__dict__.setdefault('_face_failed', set()); project = window.project
    todo = [(i, m) for i, m in pending(project) if (i.id, repr(face_runtime.plan(m, i, ff.guide_of(i)))) not in failed]
    if not todo:
        ff._wanted.clear()
        from .face_swap_ui import ensure as prepare_swaps          # the same card, so one after the other
        prepare_swaps(window); return
    setup = None
    if not face_runtime.ready():
        if getattr(window, '_face_declined', False): return
        answer = QMessageBox.question(window, 'Face filters', 'Face filters track the face on your graphics card. This needs a one-time download (about 60 MB, 170 MB installed: Python and ONNX Runtime DirectML from python.org and PyPI).\n\nDownload it now?')
        if answer != QMessageBox.Yes: window._face_declined = True; return
        setup = FaceSetupDialog(window); window._face_setup = setup; setup.show()
    item, media = todo[0]; snapshot = copy.deepcopy(item); asset = copy.deepcopy(media); guide = ff.guide_of(item); key = (item.id, repr(face_runtime.plan(media, item, guide)))
    ffmpeg = window.settings.get('ffmpeg', 'ffmpeg'); cancel = threading.Event(); window._face_busy = True; window._face_cancel = cancel
    window._face_progress = (item.id, 0., 'Setting up face filters' if setup else 'Starting face tracking'); window.__dict__.setdefault('_face_notes', {}).pop(item.id, None)
    share = 80. if setup else 0.          # with the one-time download, the bar spends its first 80 % on it
    if setup: setup.cancel_button.clicked.connect(cancel.set)
    panel = window.inspector.face_panel; panel.show_progress()

    def work():
        emit = lambda percent, text: worker.signals.progress.emit((min(100., max(0., float(percent))), str(text)))
        face_runtime.install(lambda value: emit(value[0] * share / 100, value[1]), cancel)
        return face_runtime.track(asset, snapshot, guide, ffmpeg, lambda value: emit(share + value[0] * (100 - share) / 100, value[1]), cancel)

    def finish():
        window._face_busy = False; window._face_cancel = None; window._face_progress = None; ff._wanted.discard(item.id)

    def done(record):
        finish()
        if getattr(window, '_closing', False) or window.project is not project: return
        current = project.item_by_id(item.id); source = project.media_by_id(current.media_id) if current else None
        if current and source and ff.usable(record, source, current):
            for effect in current.effects:
                if effect.get('name') in ff.NAMES: effect['analysis'] = copy.deepcopy(record)
            ff._tracked_memo.pop(current.id, None); window.model_changed()
            found = record['face_frames']; total = record['frames']
            window.statusBar().showMessage(f'Face tracked in {found} of {total} frames' + ('' if found else ' · draw a face box in Effects to help'), 7000)
            if setup: setup.finish(f'Face filters are ready. The face was tracked in {found} of {total} frames' + (', so the filter is now showing in the viewer.' if found else '. Draw a face box in the Effects tab to help the tracker.'))
        elif setup: setup.finish('Face filters are ready.')
        window.inspector.refresh_effect(); panel.show_progress()
        QTimer.singleShot(50, lambda: ensure(window))

    def failed_(detail):
        finish(); failed.add(key); reason = 'cancelled' if cancel.is_set() else detail.strip()[-300:]
        if getattr(window, '_closing', False): return
        window._face_notes[item.id] = 'Face tracking did not finish (' + reason.splitlines()[-1][:160] + '). Press Track again to retry.'
        window.statusBar().showMessage('Face tracking did not finish: ' + reason, 10000)
        if setup: setup.finish('Face filters could not be set up: ' + reason, failed=True)
        if window.project is project: window.inspector.refresh_effect()
        panel.show_progress()
        QTimer.singleShot(50, lambda: ensure(window))

    def update(value):
        if cancel.is_set() or getattr(window, '_closing', False): return
        window._face_progress = (item.id, value[0], value[1]); window.statusBar().showMessage(f'{str(value[1]).splitlines()[0]} · {round(value[0])}%', 15000)
        if setup: setup.report(value)
        panel.show_progress()
    worker = Worker(work); worker.cancel_callback = cancel.set; worker.signals.progress.connect(update); worker.signals.result.connect(done); worker.signals.error.connect(failed_); window.start_worker(worker)


class FaceSetupDialog(QDialog):
    """The one-time download: shows each step with a bar, and says plainly when face filters are ready. Never blocks the editor."""
    def __init__(self, parent):
        super().__init__(parent); self.setWindowTitle('Setting up face filters'); self.setModal(False); self.resize(480, 190); self.done_ = False; layout = QVBoxLayout(self)
        self.status = QLabel('Starting the download…'); self.status.setWordWrap(True); layout.addWidget(self.status)
        self.bar = QProgressBar(); self.bar.setRange(0, 100); self.bar.setFormat('%p%'); layout.addWidget(self.bar)
        note = QLabel('You can keep editing. The filter appears on the clip when this finishes.'); note.setWordWrap(True); note.setObjectName('emptyState'); layout.addWidget(note); self.note = note
        row = QHBoxLayout(); layout.addLayout(row); row.addStretch()
        self.cancel_button = QPushButton('Cancel'); self.cancel_button.clicked.connect(lambda: self.status.setText('Cancelling…')); row.addWidget(self.cancel_button)
        self.close_button = QPushButton('Hide'); self.close_button.clicked.connect(self.close); row.addWidget(self.close_button)

    def report(self, value):
        if not self.done_: self.bar.setValue(round(value[0])); self.status.setText(str(value[1]))

    def finish(self, text, failed=False):
        self.done_ = True; self.status.setText(text); self.note.hide(); self.cancel_button.hide(); self.close_button.setText('Close'); self.close_button.setDefault(True)
        if not failed: self.bar.setValue(100)
        self.setWindowTitle('Face filters could not be set up' if failed else 'Face filters are ready'); self.show(); self.raise_()


class _BoxCanvas(QWidget):
    def __init__(self, image, box):
        super().__init__(); self.image = image; self.box = QRectF(*box) if box else QRectF(); self.origin = None
        scale = min(1., 720 / max(1, image.width()), 520 / max(1, image.height())); self.setFixedSize(max(80, round(image.width() * scale)), max(80, round(image.height() * scale))); self.setCursor(Qt.CrossCursor)

    def _point(self, event): return QPointF(min(1., max(0., event.position().x() / self.width())), min(1., max(0., event.position().y() / self.height())))

    def mousePressEvent(self, event): self.origin = self._point(event); self.box = QRectF(self.origin, self.origin); self.update()

    def mouseMoveEvent(self, event):
        if self.origin is not None: self.box = QRectF(self.origin, self._point(event)).normalized(); self.update()

    def mouseReleaseEvent(self, event): self.origin = None

    def paintEvent(self, event):
        painter = QPainter(self); painter.drawImage(self.rect(), self.image)
        if self.box.width() > .01 and self.box.height() > .01:
            rect = QRectF(self.box.x() * self.width(), self.box.y() * self.height(), self.box.width() * self.width(), self.box.height() * self.height())
            painter.fillRect(self.rect(), QColor(0, 0, 0, 90)); painter.drawImage(rect, self.image, QRectF(self.box.x() * self.image.width(), self.box.y() * self.image.height(), self.box.width() * self.image.width(), self.box.height() * self.image.height()))
            painter.setPen(QPen(QColor('#ffd24a'), 2)); painter.drawRect(rect)


class FaceBoxDialog(QDialog):
    """Drag a box around the face in the clip's cropped picture. Tracking then only looks inside it."""
    def __init__(self, parent, image, box):
        super().__init__(parent); self.setWindowTitle('Draw a box around the face'); layout = QVBoxLayout(self)
        note = QLabel('Drag a box around the face to track. The tracker only looks inside the box.'); note.setWordWrap(True); layout.addWidget(note)
        self.canvas = _BoxCanvas(image, box); layout.addWidget(self.canvas, 0, Qt.AlignCenter)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel); buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); layout.addWidget(buttons)

    def box(self):
        b = self.canvas.box
        return [round(b.x(), 4), round(b.y(), 4), round(b.width(), 4), round(b.height(), 4)] if b.width() > .03 and b.height() > .03 else None


def ask_for_box(window, item, media, box):
    """Show the clip's picture at the playhead and return the box drawn on it, or None."""
    from .still_frame import decode_frame
    try: frame = decode_frame(media.path, media.kind, item.source_time(min(max(window.project.playhead, item.start), item.start + item.duration - .001)), window.settings.get('ffmpeg', 'ffmpeg'))
    except Exception as error: QMessageBox.warning(window, 'Face box', 'The frame could not be read: ' + str(error)[-300:]); return None
    crop = item.crop.clamped(); frame = frame.copy(round(crop.x * frame.width()), round(crop.y * frame.height()), max(2, round(crop.width * frame.width())), max(2, round(crop.height * frame.height())))
    dialog = FaceBoxDialog(window, frame, box); return dialog.box() if dialog.exec() == QDialog.Accepted else None


class FaceControls(QWidget):
    def __init__(self, inspector):
        super().__init__(inspector); self.inspector = inspector; self.rows = {}; self.built = []; self.current_layout = None; self.is_tracked = False
        self.form = QFormLayout(self); self.form.setContentsMargins(0, 0, 0, 0)
        self.status = QLabel(); self.status.setWordWrap(True); self.status.setObjectName('emptyState'); self.form.addRow(self.status)
        self.bar = QProgressBar(); self.bar.setRange(0, 100); self.bar.setFormat('%p%'); self.bar.hide(); self.form.addRow(self.bar)
        row = QWidget(); buttons = QHBoxLayout(row); buttons.setContentsMargins(0, 0, 0, 0)
        self.draw = QPushButton('Draw face box…'); self.draw.setToolTip('Show the tracker where the face is. Useful with several faces or a small face.'); self.draw.clicked.connect(self.draw_box)
        self.clear = QPushButton('Clear box'); self.clear.clicked.connect(lambda: self.set_box(None))
        self.again = QPushButton('Track again'); self.again.clicked.connect(self.track_again)
        for button in (self.draw, self.clear, self.again): buttons.addWidget(button)
        self.form.addRow(row); self.reset = QPushButton('Reset effect'); self.reset.clicked.connect(self.reset_effect); self.form.addRow(self.reset); self.hide()
        window = inspector.window; ff.tracking_request = lambda item_id: QTimer.singleShot(300, lambda: ensure(window))

    def layout_of(self, effect): return (effect['name'], ff.shown_sliders(effect))

    def build(self, effect):
        """Only this filter's own controls: the sliders its preset uses (all of them for Custom Face), or opacity and colours."""
        from .properties import ValueRow
        for widget in self.built: self.form.removeRow(widget)
        name = effect['name']; self.rows = {}; self.built = []; self.current_layout = self.layout_of(effect); rows = []
        if name in ff.RESHAPE_PRESETS:
            shown = self.current_layout[1]; sections = [s for s in ff.SECTIONS if any(section == s and key in shown for key, _, section, _, _ in ff.SLIDERS)]
            for wanted in sections:
                if len(sections) > 1: header = QLabel(wanted); header.setProperty('formGroup', True); rows.append(('head:' + wanted, None, header))
                rows += [(key, label, ValueRow(low, high, 0, 1)) for key, label, section, low, high in ff.SLIDERS if section == wanted and key in shown]
            rows.append(('mix', 'Amount (%)', ValueRow(0, 100, 100, 1)))
        else:
            rows.append(('opacity', 'Opacity (%)', ValueRow(0, 100, 100, 1)))
            for key, label, _ in (ff.ART[name][3] if name in ff.ART else ()): button = QPushButton(); button.clicked.connect(lambda _=False, k=key: self.pick(k)); rows.append((key, label, button))
        for key, label, widget in rows:
            if isinstance(widget, ValueRow): widget.edited.connect(lambda value, delta, k=key: self.inspector.edit_effect(k, value))
            position = self.form.rowCount() - 1
            self.form.insertRow(position, label, widget) if label else self.form.insertRow(position, widget)
            self.rows[key] = widget; self.built.append(widget)

    def show_progress(self):
        """The bar and step text while the download or tracking runs; hidden again the moment it is done."""
        window = self.inspector.window; state = getattr(window, '_face_progress', None); self.bar.setVisible(bool(state))
        if not state: return
        self.bar.setValue(round(state[1]))
        if not self.is_tracked: self.status.setText(str(state[2]).splitlines()[0] + '…' if state[0] == self.inspector.item_id else 'Another clip is being tracked first. This one is next.')

    def refresh(self, effect):
        name = (effect or {}).get('name'); self.setVisible(name in ff.NAMES)
        if name not in ff.NAMES: return
        self.setEnabled(effect.get('enabled', True)); previous = self.inspector.updating; self.inspector.updating = True
        try:
            if self.current_layout != self.layout_of(effect): self.build(effect)
            values = dict(zip(ff.SLIDER_KEYS, (v * 100 for v in ff.sliders(effect)))); shades = ff.colours(effect); data = ff.descriptor(effect)
            for key, widget in self.rows.items():
                if isinstance(widget, QPushButton):
                    colour = shades[key]; widget.setText(colour.upper()); widget.setStyleSheet(f'background:{colour};color:{"#111" if QColor(colour).lightnessF() > .5 else "#fff"}')
                elif isinstance(widget, QLabel): pass
                elif key == 'mix': widget.set_values([data['f4'][0] * 100])
                elif key == 'opacity': widget.set_values([data['f4'][2] * 100])
                else: widget.set_values([values[key]])
        finally: self.inspector.updating = previous
        window = self.inspector.window; item = window.project.item_by_id(self.inspector.item_id); media = window.project.media_by_id(item.media_id) if item else None
        box = ff.guide_of(item) if item else None; self.clear.setEnabled(bool(box)); record = None
        try: record = ff.tracked(item, media) if item and media else None
        except OSError: pass
        if record: text = f"Face tracked in {record['face_frames']} of {record['frames']} frames on the graphics card." + ('' if record['face_frames'] else ' Draw a face box to help the tracker.')
        elif getattr(window, '_face_busy', False): text = 'Tracking the face on the graphics card…'
        else: text = getattr(window, '_face_notes', {}).get(item.id if item else '', 'Not tracked yet. The filter shows as soon as tracking finishes.')
        self.is_tracked = bool(record); self.status.setText(text + (' Face box set.' if box else '')); self.show_progress()

    def pick(self, key):
        owner = self.inspector; effect = owner.effect()
        if not effect or effect.get('name') not in ff.ART: return
        colour = QColorDialog.getColor(QColor(ff.colours(effect)[key]), self, 'Choose colour')
        if colour.isValid(): owner.edit_effect(key, colour.name()); owner.refresh_effect()

    def _item(self):
        window = self.inspector.window; item = window.project.item_by_id(self.inspector.item_id)
        return window, item, (window.project.media_by_id(item.media_id) if item else None)

    def draw_box(self):
        window, item, media = self._item()
        if not item or not media or getattr(window, 'current_page', 0) != 0: return
        box = ask_for_box(window, item, media, ff.guide_of(item))
        if box: self.set_box(box)

    def set_box(self, box):
        window, item, _ = self._item()
        if not item: return
        window.flush_text_edit()
        for effect in item.effects:
            if effect.get('name') in ff.NAMES:
                if box: effect['guide'] = list(box)
                else: effect.pop('guide', None)
        window.model_changed(); self.inspector.refresh_effect(); ensure(window)

    def track_again(self):
        window, item, media = self._item()
        if not item or not media: return
        from . import face_runtime
        import shutil
        folder = face_runtime.cache_folder(face_runtime.plan(media, item, ff.guide_of(item)))
        if folder.is_dir() and folder.parent.name == 'face-track': shutil.rmtree(folder, ignore_errors=True)
        ff._mesh_file.cache_clear(); ff._map_image.cache_clear(); ff._tracked_memo.clear(); window.__dict__.get('_face_failed', set()).clear()
        for effect in item.effects:
            if effect.get('name') in ff.NAMES: effect.pop('analysis', None)
        window.model_changed(); self.inspector.refresh_effect(); ensure(window)

    def reset_effect(self):
        owner = self.inspector; effect = owner.effect()
        if getattr(owner.window, 'current_page', 0) != 0 or not effect or effect.get('name') not in ff.NAMES: return
        targets = owner.effect_targets()
        if not targets: return
        owner.window.flush_text_edit()
        for item, entry in targets:
            defaults = ff.default_effect(entry['name']); defaults.pop('enabled'); entry.update(defaults)
        owner.window.model_changed(); owner.refresh_effect()
