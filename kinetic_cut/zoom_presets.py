"""The user's own saved zooms: every zoom effect keeps a list of its own, shown as small pictures."""
import copy
import math

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QDialog, QGridLayout, QPushButton, QSizePolicy, QWidget

from . import zoom_timing as zt
from .editing import edit_only
from .theme_widgets import ui_color
from .video_presets import PresetNameDialog, VideoPresetStrip, named_records

KEY = 'zoom_effect_presets'             # {effect name: [{id, name, values}]}
CHOSEN = 'zoom_preset_id'               # On the effect: the preset it was last given.
NUMBERS = {'zoom_in': (zt.RAMP, 3600.), 'hold': (0., 3600.), 'zoom_out': (0., 3600.), 'zoom_start': (.1, 5.), 'zoom_target': (.1, 5.),
           'center_x': (-5., 6.), 'center_y': (-5., 6.), 'bounce_amplitude': (0., 1.), 'shake_intensity': (0., 80.)}
SHAKE = {'shake_amplitude_x': (0., 120.), 'shake_amplitude_y': (0., 120.), 'shake_rotation': (0., 25.), 'shake_frequency': (1., 50.)}   # Zoom + Shake only.
OPTIONAL = {'zoom_target_y': (.1, 5.), 'zoom_settle': (0., 1000.), **SHAKE}
CURVES = ('Smooth', 'Ease Out', 'Ease In', 'Linear', 'Snap', 'Bounce')
WORDS = {'easing': CURVES, 'zoom_out_easing': CURVES, 'shake_decay': ('Exponential', 'Linear', 'Constant')}
FLAGS = ('zoom_return', 'zoom_linked', 'fills', 'show_timeline_overlay')
LOOSE = ('zoom_aim',)                    # Flags older presets do not have.


def validate(values):
    if not isinstance(values, dict): raise ValueError('Invalid preset properties')
    result = {}
    for key, (low, high) in {**NUMBERS, **OPTIONAL}.items():
        value = values.get(key)
        if value is None and key in OPTIONAL: continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value): raise ValueError('Invalid preset value: ' + key)
        result[key] = max(low, min(high, float(value)))
    for key in FLAGS:
        if not isinstance(values.get(key), bool): raise ValueError('Invalid preset flag: ' + key)
        result[key] = values[key]
    for key in LOOSE: result[key] = values.get(key) is True
    for key, choices in WORDS.items():
        if values.get(key) in choices: result[key] = values[key]
        elif key == 'easing': raise ValueError('Invalid motion curve')
    return result


def capture(effect, clip):
    """Everything about the zoom except where on the clip it happens."""
    from .visual_fx import default_visual_fx
    effect = zt.upgrade(copy.deepcopy(effect), clip); found = zt.phases(effect, clip)
    known = {**default_visual_fx(effect['name']), 'zoom_linked': True, **effect}
    values = {key: known[key] for key in (*NUMBERS, *OPTIONAL, *WORDS, *FLAGS, *LOOSE) if key in known and (effect['name'] == 'Zoom + Shake' or key not in (*SHAKE, 'shake_decay'))}
    values.update(zoom_in=found.zoom_in, hold=found.hold, zoom_out=found.zoom_out, zoom_return=zt.eases_out(effect),
                  fills=found.total >= clip - 1e-3 and effect['name'] in zt.SLOW)
    return validate(values)


def apply(effect, clip, values):
    """The zoom stays where it is on the clip, and is shortened only if the clip is too short for it."""
    values = validate(values); start = zt.phases(effect, clip).start
    for key in ('zoom_target_y', 'zoom_settle', 'zoom_out_easing'): effect.pop(key, None)
    effect.update({key: value for key, value in values.items() if key not in ('zoom_in', 'hold', 'zoom_out', 'fills')}, zoom_phases=True, timing_mode='clip_start')
    zt.store(effect, clip, zt.Phases(start, values['zoom_in'], values['hold'], values['zoom_out']))
    return zt.fill(effect, clip) if values['fills'] else effect


def put_on(project, item, effect, values, longest=3600.):
    """A saved zoom on this clip. A zoom layer becomes as long as the saved zoom, if there is room."""
    from . import zoom_layer
    if zoom_layer.is_layer(item):
        item.duration = max(zoom_layer.SHORTEST, min(longest, values['zoom_in'] + values['hold'] + values['zoom_out']))
        apply(effect, float(item.duration), values); zoom_layer.prepare(effect); return zt.store(effect, float(item.duration), zt.phases(effect, float(item.duration)))
    return apply(effect, float(item.duration), values)


class ZoomTile(QAbstractButton):
    """A saved zoom as a small picture: what it shows of the clip. Without one it is the + that saves this zoom."""
    def __init__(self, strip, record=None):
        super().__init__(strip); self.strip = strip; self.record = record; self.setCheckable(record is not None); self.setCursor(Qt.PointingHandCursor); self.setFocusPolicy(Qt.TabFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed); self.setMinimumWidth(64); self.setFixedHeight(92)
        self.setAccessibleName(f"Saved zoom {record['name']}" if record else 'Save this zoom')
        self.setToolTip(f"Use “{record['name']}”: {self.words()}" if record else 'Save this zoom so you can use it again')

    def words(self):
        v = self.record['values']; closest = v['zoom_start'] if self.strip.name in zt.ZOOM_OUTS else max(v['zoom_target'], v.get('zoom_target_y', 0.))
        return f"{closest:.2f}".rstrip('0').rstrip('.') + f"× · {v['zoom_in'] + v['hold'] + v['zoom_out']:.1f} s"

    def sizeHint(self): return QSize(96, 92)

    def nextCheckState(self): pass          # The zoom decides which one is on, not the click.

    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if not self.isEnabled(): p.setOpacity(.4)
        frame = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -33); path = QPainterPath(); path.addRoundedRect(frame, 5, 5); p.fillPath(path, ui_color('bg_input')); on = self.isChecked(); near = self.underMouse() or self.hasFocus()
        if self.record is None:
            p.setPen(QPen(ui_color('accent' if near else 'text_sub'), 2)); c = frame.center(); p.drawLine(c.x() - 7, c.y(), c.x() + 7, c.y()); p.drawLine(c.x(), c.y() - 7, c.x(), c.y() + 7)
        else: self.draw_zoom(p, frame.adjusted(4, 4, -4, -4))
        p.setPen(QPen(ui_color('accent') if on or near else ui_color('border_subtle'), 2 if on else 1, Qt.SolidLine if self.record else Qt.DashLine)); p.setBrush(Qt.NoBrush); p.drawPath(path)
        font = self.font(); font.setPixelSize(11); font.setBold(on); p.setFont(font); p.setPen(ui_color('text_main' if on else 'text_sub')); line = QRectF(0, self.height() - 31, self.width(), 15)
        p.drawText(line, Qt.AlignCenter, p.fontMetrics().elidedText(self.record['name'] if self.record else 'Save zoom', Qt.ElideRight, self.width()))
        if self.record: font.setBold(False); font.setPixelSize(10); p.setFont(font); p.setPen(ui_color('text_sub')); p.drawText(line.translated(0, 14), Qt.AlignCenter, self.words())

    def draw_zoom(self, p, room):
        from . import zoom_picture as zp
        picture = self.strip.panel.zoom_controls.picture; effect = self.strip.zoom()
        if effect is None or picture.item is None: return
        trial = copy.deepcopy(effect); values = self.record['values']; trial.update({k: v for k, v in values.items() if k not in ('zoom_in', 'hold', 'zoom_out', 'fills')})
        if 'zoom_target_y' not in values: trial.pop('zoom_target_y', None)
        if len(picture.place) < 6: trial['zoom_aim'] = True
        world = picture.world; shape = world.width() * picture.aspect / world.height(); w, h = room.width(), room.height()
        if w / h > shape: w = h * shape
        else: h = w / shape
        a = QRectF(room.center().x() - w / 2, room.center().y() - h / 2, w, h); kx, ky = w / world.width(), h / world.height()
        place = lambda r: QRectF(a.left() + (r.left() - world.left()) * kx, a.top() + (r.top() - world.top()) * ky, r.width() * kx, r.height() * ky)
        p.save(); p.setClipRect(a); p.fillRect(a, QColor('#000000'))
        for clip in picture.clips: zp.draw_clip(p, self.strip.window.project, clip, picture.still(clip), place, .55)
        box = place(zp.view(trial, picture.place)); p.setPen(QPen(QColor(zp.BOX), 1.8)); p.setBrush(QColor(168, 85, 247, 45)); p.drawRoundedRect(box, 2, 2); p.restore()

    def enterEvent(self, event): self.update(); super().enterEvent(event)

    def leaveEvent(self, event): self.update(); super().leaveEvent(event)


class ZoomPresetStrip(VideoPresetStrip):
    """The saved zooms as tiles; the buttons are for the one that is chosen."""
    noun = 'saved zoom'

    def __init__(self, panel):
        self.name = ''; self.rename = None; self.tiles = []
        super().__init__(panel)
        self.combo.hide()               # It remembers which one is chosen; the tiles show it.
        self.host = QWidget(); self.grid = QGridLayout(self.host); self.grid.setContentsMargins(4, 2, 4, 2); self.grid.setSpacing(8); self.layout().insertWidget(0, self.host)
        for column in range(3): self.grid.setColumnStretch(column, 1)
        self.rename = QPushButton('Rename'); self.rename.setToolTip('Give this saved zoom another name.'); self.rename.clicked.connect(self.rename_preset)
        self.save.setText('Update'); self.delete.setText('Delete'); self.buttons.insertWidget(1, self.rename)
        self.save.setToolTip('Change this saved zoom to what the zoom is now.')
        self.reload()

    def stored(self):
        lists = self.window.settings.get(KEY); return named_records(lists.get(self.name) if isinstance(lists, dict) else None, validate)

    def show_effect(self, effect):
        name = effect.get('name', '') if zt.is_zoom(effect) else ''; self.setEnabled(bool(name))
        if name != self.name: self.name = name; self.reload()
        else: self.refresh()

    def reload(self, selected=None):
        super().reload(selected)
        if not hasattr(self, 'grid'): return
        for tile in self.tiles: self.grid.removeWidget(tile); tile.hide(); tile.deleteLater()
        self.tiles = [ZoomTile(self, record) for record in self.records] + [ZoomTile(self)]
        for n, tile in enumerate(self.tiles):
            self.grid.addWidget(tile, n // 3, n % 3); tile.clicked.connect(self.save_new if tile.record is None else lambda _=False, i=n + 1: self.apply_selected(i))
        self.refresh()

    @edit_only
    def save_new(self, *_):
        """Always another one; Update changes the chosen one."""
        self.combo.setCurrentIndex(0); self.save_preset(); self.refresh()

    @edit_only
    def update_preset(self, *_):
        values, current = self.capture_current(), self.current()
        if values is None or current is None: return
        records = copy.deepcopy(self.records); next(r for r in records if r['id'] == current['id'])['values'] = values; self.write(records, current['id'])

    def zoom(self):
        effect = self.panel.effect() if self.name else None
        return effect if effect and effect.get('name') == self.name else None

    def refresh(self, sync_selection=True):
        effect = self.zoom() if hasattr(self.panel, 'effect_picker') else None
        if sync_selection:
            self.combo.blockSignals(True); self.combo.setCurrentIndex(max(0, self.combo.findData(effect.get(CHOSEN)) if effect and effect.get(CHOSEN) else 0)); self.combo.blockSignals(False)
        usable = bool(effect) and getattr(self.window, 'current_page', 0) == 0
        self.save.setEnabled(usable); self.combo.setEnabled(usable and bool(self.records)); self.delete.setEnabled(usable and self.current() is not None)
        if not self.rename: return
        chosen = self.delete.isEnabled(); self.rename.setEnabled(chosen); self.save.setEnabled(chosen)
        for button in (self.save, self.rename, self.delete): button.setVisible(chosen)
        for tile in self.tiles: tile.setEnabled(usable); tile.setChecked(tile.record is not None and chosen and tile.record['id'] == self.combo.currentData()); tile.update()

    def persist(self, records, selected=None):
        lists = self.window.settings.get(KEY); lists = copy.deepcopy(lists) if isinstance(lists, dict) else {}
        lists[self.name] = records
        if not records: lists.pop(self.name)
        self.save_preferences({KEY: lists}); self.reload(selected)

    def mark(self, selected):
        effect = self.zoom()
        if effect is not None and effect.get(CHOSEN) != selected: effect[CHOSEN] = selected; self.panel.changed.emit()

    def capture_current(self):
        effect = self.zoom(); item = self.window.project.item_by_id(self.panel.item_id)
        return capture(effect, float(item.duration)) if effect and item else None

    @edit_only
    def rename_preset(self):
        current = self.current()
        if current is None: return
        dialog = PresetNameDialog(self, [r for r in self.records if r['id'] != current['id']], 'Rename saved zoom')
        dialog.name.setText(current['name']); dialog.name.selectAll()
        if dialog.exec() != QDialog.Accepted: return
        records = copy.deepcopy(self.records); next(r for r in records if r['id'] == current['id'])['name'] = dialog.name.text().strip()
        self.write(records, current['id'])

    @edit_only
    def apply_selected(self, index):
        self.combo.setCurrentIndex(index); self.refresh(sync_selection=False); current = self.current()
        if current is None: return
        targets = self.panel.effect_targets()
        if not targets: return
        self.window.flush_text_edit()
        for item, effect in targets: put_on(self.window.project, item, effect, current['values'], self.panel.zoom_controls.room(item)); effect[CHOSEN] = current['id']
        self.window.timeline.flash_vfx_overlay(self.panel.item_id); self.panel.changed.emit(); self.panel.refresh_effect()
