"""The Inspector's Audio controls: the sliders, and under them a picture of the clip's sound that answers to them."""
import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget

from .colour_ui import ColourSlider
from .theme_widgets import palette, ui_color
from .waveforms import Waveform

GREEN, AMBER, RED = '#4cbd72', '#e1c052', '#e45a51'
LOUD = .89                               # About -1 dB: close to the limit.
CONTROLS = (                             # Section, attribute, label, range, step, slider colours, what it does.
    ('sound', 'gain_db', 'Volume', -60, 18, .1, ('#39423d', '#46755a', GREEN, AMBER, RED), 'How loud the clip is, in decibels. 0 is the recording as it is'),
    ('sound', 'pan', 'Pan L / R', -1, 1, .01, ('#3d8cff', '#9aa0ab', '#b06cf0'), 'Which speaker the sound comes from: left is -1, right is 1'),
    ('pitch', 'pitch_semitones', 'Semitones', -24, 24, 1, ('#5b61e8', '#9aa0ab', '#f06aa8'), 'Deeper to the left, higher to the right. 12 is one octave'),
    ('pitch', 'pitch_cents', 'Cents', -100, 100, 1, ('#5b61e8', '#9aa0ab', '#f06aa8'), 'Fine tuning: 100 cents is one semitone'),
    ('ears', 'ear_left', 'Left ear', 0, 100, 1, ('#39423d', '#3d8cff'), 'How loud the left ear is, in percent. At 0 everything plays in the right ear'),
    ('ears', 'ear_right', 'Right ear', 0, 100, 1, ('#39423d', '#b06cf0'), 'How loud the right ear is, in percent. At 0 everything plays in the left ear'),
)


def decibels(level): return f'{20 * math.log10(level):.1f} dB' if level > 1e-5 else 'silent'


def shape(samples, item, columns):
    """Low and high of the clip in each column, as it sounds: with its volume and fades, not yet limited."""
    if not isinstance(samples, Waveform) or columns < 1: return None
    step = item.duration / columns; elapsed = np.arange(columns) * step
    values = samples.columns(item.in_point + elapsed * item.speed, step * item.speed); middle = elapsed + step / 2
    fade = np.ones(columns)
    if item.fade_in: fade *= np.clip(middle / item.fade_in, 0, 1)
    if item.fade_out: fade *= np.clip((item.duration - middle) / item.fade_out, 0, 1)
    return values * (10 ** (item.gain_db / 20) * fade)[:, None]


class SoundPicture(QWidget):
    """The whole clip from left to right. Green is fine, amber is close to the limit, red distorts."""
    seek = Signal(float)

    def __init__(self, panel):
        super().__init__(panel); self.panel = panel; self.item_id = ''; self.key = None; self.values = None; self.peak = 0.; self.levels = (0., 0.)
        self.setFixedHeight(112); self.setMinimumWidth(150); self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName('Sound of this clip'); self.setToolTip('The sound of this clip. Click to move the playhead there'); self.setCursor(Qt.PointingHandCursor)
        self.clock = QTimer(self); self.clock.setInterval(80); self.clock.timeout.connect(self.follow)

    def item(self): return self.panel.window.project.item_by_id(self.item_id) if self.item_id else None

    def show_item(self, item): self.item_id = item.id if item else ''; self.follow()

    def showEvent(self, event): self.clock.start(); super().showEvent(event); self.follow()

    def hideEvent(self, event): self.clock.stop(); super().hideEvent(event)

    def track(self): return QRectF(1, 1, max(1., self.width() - 2), 76)

    def follow(self):
        """Look again only when the clip, its sound, the width or the playhead changed."""
        item = self.item(); window = self.panel.window; samples = window.timeline.waveforms.get(item.media_id) if item else None
        sound = (item.id, id(samples), item.media_id in window.timeline.waveform_pending, item.in_point, item.duration, item.speed, item.gain_db, item.fade_in, item.fade_out, item.muted, item.ear_left, item.ear_right, self.width()) if item else None
        key = (sound, window.project.playhead)
        if key == self.key: return
        if not self.key or sound != self.key[0]:
            self.values = shape(samples, item, int(self.track().width())) if item else None
            self.peak = float(np.abs(self.values).max(initial=0.)) if self.values is not None else 0.
        self.key = key; self.update()

    def set_levels(self, left, right):
        if (left, right) != self.levels: self.levels = (left, right); self.update()

    def mousePressEvent(self, event): self.go(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton: self.go(event)

    def go(self, event):
        item = self.item(); r = self.track()
        if item: self.seek.emit(item.start + max(0., min(1., (event.position().x() - r.left()) / r.width())) * item.duration)

    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); r = self.track(); item = self.item(); mid = r.center().y(); reach = r.height() / 2 - 5
        p.setPen(QPen(ui_color('border_subtle'), 1)); p.setBrush(ui_color('bg_input')); p.drawRoundedRect(r, 5, 5)
        font = self.font(); font.setPixelSize(11); p.setFont(font)
        if self.values is None:
            waiting = bool(item) and item.media_id in self.panel.window.timeline.waveform_pending
            p.setPen(ui_color('text_sub')); p.drawText(r, Qt.AlignCenter, 'Reading the sound…' if waiting else 'No sound to show')
        else:
            limit = QColor(ui_color('text_sub')); limit.setAlpha(80); p.setPen(QPen(limit, 1, Qt.DashLine))
            for y in (mid - reach, mid + reach): p.drawLine(QPointF(r.left() + 2, y), QPointF(r.right() - 2, y))
            paint = QLinearGradient(0, mid - reach, 0, mid + reach); green, amber = ('#1f8a48', '#b07a12') if palette().get('is_light') else (GREEN, AMBER)
            for at, colour in ((0, amber), (.12, amber), (.3, green), (.7, green), (.88, amber), (1, amber)): paint.setColorAt(at, QColor(colour))
            seen = np.clip(self.values, -1, 1); path = QPainterPath(QPointF(r.left(), mid))
            for n, value in enumerate(seen[:, 1]): path.lineTo(r.left() + n + .5, mid - max(.6, float(value) * reach))
            for n in range(len(seen) - 1, -1, -1): path.lineTo(r.left() + n + .5, mid + max(.6, float(-seen[n, 0]) * reach))
            path.closeSubpath(); p.setPen(Qt.NoPen); p.fillPath(path, ui_color('text_sub') if item.muted else paint)
            if not item.muted:
                p.setPen(QPen(QColor(RED), 1.2))
                for n in np.flatnonzero(np.abs(self.values).max(axis=1) > 1.): x = r.left() + n + .5; p.drawLine(QPointF(x, mid - reach - 3), QPointF(x, mid + reach + 3))
        if item:
            at = (self.panel.window.project.playhead - item.start) / max(.001, item.duration)
            if 0 <= at <= 1: x = r.left() + at * r.width(); p.setPen(QPen(ui_color('accent'), 1.5)); p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
        # Live level while playing: left above right.
        for n, level in enumerate(self.levels):
            bar = QRectF(r.left(), r.bottom() + 6 + n * 6, r.width(), 4); p.setPen(Qt.NoPen); p.setBrush(ui_color('bg_input')); p.drawRoundedRect(bar, 2, 2)
            part = max(0., min(1., (20 * math.log10(max(level, 1e-7)) + 60) / 60))
            if part > 0:
                fill = QLinearGradient(bar.topLeft(), bar.topRight())
                for at, colour in ((0, GREEN), (.75, GREEN), (.9, AMBER), (1, RED)): fill.setColorAt(at, QColor(colour))
                p.setBrush(fill); p.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * part, 4), 2, 2)
        line = QRectF(r.left(), r.bottom() + 18, r.width(), 15); text, colour = self.verdict(item)
        p.setPen(QColor(colour) if colour else ui_color('text_sub')); p.drawText(line, Qt.AlignLeft | Qt.AlignVCenter, text)

    def verdict(self, item):
        if not item or self.values is None: return '', None
        if item.muted: return 'This clip is muted', None
        danger = ui_color('danger').name()
        if self.peak > 1.: return f'Too loud by {decibels(self.peak)}. The red parts will distort', danger
        ear = '. Right ear only' if item.ear_left <= 0 < item.ear_right else '. Left ear only' if item.ear_right <= 0 < item.ear_left else ''
        return f'Loudest point {decibels(self.peak)}' + (', close to the limit' if self.peak > LOUD else '') + ear, None


class AudioPanel(QWidget):
    """Volume and Pan, Pitch, the closed Left / Right Ear section, then the picture of the sound."""
    def __init__(self, panel, row):
        """`panel` is the Inspector, `row` its slider row class."""
        super().__init__(panel); root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0); self.rows = {}; self.sections = {}
        forms = {name: panel.section(root, title, lambda _=False, keys=keys: panel.reset_audio_section(*keys), expanded=name != 'ears') for name, title, keys in
                 (('sound', 'Sound', ('gain_db', 'pan')), ('pitch', 'Pitch', ('pitch_semitones', 'pitch_cents')), ('ears', 'Left / Right Ear', ('ear_left', 'ear_right')))}
        self.sections = {name: form.holder for name, form in forms.items()}
        self.picture = SoundPicture(panel); self.picture.seek.connect(lambda at: panel.window.seek(at))
        for section, attr, label, low, high, step, colours, tip in CONTROLS:
            value = row(low, high, 100 if section == 'ears' else 0, step, slider=lambda parent, c=colours: ColourSlider(c, parent)); value.spin.setFixedWidth(70); value.setToolTip(tip); value.linear = section == 'ears'
            name = QLabel(label); name.setMinimumWidth(64); name.setAlignment(Qt.AlignRight | Qt.AlignVCenter); name.setToolTip(tip); forms[section].addRow(name, value)
            value.edited.connect(lambda number, delta, a=attr, r=value: panel.edit_property(a, number, delta, r.mixed)); self.rows[attr] = value
        foot = QVBoxLayout(); foot.setContentsMargins(12, 12, 8, 12); foot.addWidget(self.picture); root.addLayout(foot); root.addStretch()

    def refresh(self, items): self.picture.show_item(items[0] if items else None)
