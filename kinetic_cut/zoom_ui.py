"""The Inspector's zoom panel: a picture of the zoom on its clip to drag, and the few numbers behind it."""
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from . import zoom_layer, zoom_timing as zt
from .icons import lucide_icon
from .theme_widgets import ui_color

MOVE, HOLD = '#3d8cff', '#50df74'       # The same blue and green as the line on the timeline clip.
EDGE = 9                                # Room at both sides so a grip at the very edge can be grabbed.
REACH = 7                               # Pixels around a grip that still take hold of it.
TIPS = {
    'move': 'Drag to move the zoom along the clip',
    'start': 'Drag to change where the zoom starts',
    'end': 'Drag to change how long the zoom lasts',
    'hold': 'Drag to move the hold earlier or later in the zoom',
    'hold_start': 'Drag to change how long it takes to zoom in',
    'hold_end': 'Drag to change how long it takes to zoom back out',
    'map': 'The whole clip. Drag to move the zoom to another part of it',
    'seek': 'Click to move the playhead here',
}


def seconds(value):
    return f'{value:.2f}'.rstrip('0').rstrip('.') + 's' if value < 60 else f'{int(value // 60)}:{value % 60:04.1f}'


class ZoomStrip(QWidget):
    """The clip from end to end with the zoom drawn on it: up is zoomed in.

    A zoom that is tiny next to its clip would be too small to grab, so then the picture
    shows the part of the clip around the zoom and a thin bar below shows the whole clip.
    """
    picked = Signal()
    moved = Signal(object)
    dropped = Signal()
    seek = Signal(float)

    def __init__(self, parent=None, playhead=lambda: None):
        super().__init__(parent)
        self.found = zt.Phases(0., .25, .6, .35); self.clip = 5.; self.name = ''; self.playhead = playhead
        self.layer = False              # The zoom is a clip of its own: it always fills it, and its end is the clip's end.
        self.view = (0., 5.); self.grip = None; self._pointer = 0.; self.hover = None; self._from = None; self._shown = None
        self.setMouseTracking(True); self.setFixedHeight(90); self.setMinimumWidth(150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed); self.setAccessibleName('Zoom on this clip')
        self.clock = QTimer(self); self.clock.setInterval(80); self.clock.timeout.connect(self._follow)
        self.pull = QTimer(self); self.pull.setInterval(30); self.pull.timeout.connect(self._pull)

    # ---- What is shown ----
    def show_zoom(self, found, clip, name, layer=False):
        self.found, self.clip, self.name, self.layer = found, max(zt.SHORTEST, float(clip)), name, layer
        if self.grip is None: self._frame()
        else: self._keep_in_view()
        self.setFixedHeight(104 if self.close_up else 90); self.update()

    def _frame(self):
        if self.found.total >= self.clip * .12:
            self.view = (0., self.clip); return
        length = min(self.clip, self.found.total / .4)
        first = max(0., min(self.clip - length, self.found.start - (length - self.found.total) / 2))
        self.view = (first, first + length)

    def _keep_in_view(self):
        """While dragging, the picture widens so the zoom never runs off its edge."""
        a, b = self.view; low = min(a, self.found.start); high = max(b, self.found.end)
        self.view = (max(0., low), high if self.layer else min(self.clip, high))

    @property
    def close_up(self): return self.view[1] - self.view[0] < self.clip - 1e-6 and not self.layer

    def showEvent(self, event): self.clock.start(); super().showEvent(event)

    def hideEvent(self, event): self.clock.stop(); self.pull.stop(); super().hideEvent(event)

    def _follow(self):
        now = self.playhead()
        if now != self._shown: self.update()

    # ---- Places ----
    def track(self): return QRectF(EDGE, 22, max(1., self.width() - 2 * EDGE), 46)

    def map(self): return QRectF(EDGE, 91, max(1., self.width() - 2 * EDGE), 7)

    def x(self, t):
        a, b = self.view; r = self.track()
        return r.left() + (t - a) / (b - a) * r.width()

    def time(self, x):
        a, b = self.view; r = self.track()
        return a + (x - r.left()) / r.width() * (b - a)

    def grip_at(self, pos):
        f = self.found; begin, end = self.x(f.start), self.x(f.end)
        if self.close_up and pos.y() >= 86: return 'map'
        if pos.y() > 72: return None
        upper = 18 <= pos.y() < 45                  # The hold's own grips sit at the top of the picture.
        near = []
        if f.hold > 0 or f.zoom_out > 0:
            if upper:
                near.append((abs(pos.x() - self.x(f.start + f.zoom_in)) - 1, 'hold_start'))
                if f.zoom_out > 0: near.append((abs(pos.x() - self.x(f.start + f.zoom_in + f.hold)) - 1, 'hold_end'))
        near += [(abs(pos.x() - begin), 'start'), (abs(pos.x() - end), 'end')]
        distance, grip = min(near)
        if self.layer and (distance > REACH or grip == 'start'): return 'hold' if f.zoom_out > 0 and self.x(f.start + f.zoom_in) < pos.x() < self.x(f.start + f.zoom_in + f.hold) and pos.y() >= 20 else 'seek' if pos.y() >= 20 else None
        if distance <= REACH: return grip
        if not begin <= pos.x() <= end: return 'seek' if pos.y() >= 20 else None
        inside = self.x(f.start + f.zoom_in) < pos.x() < self.x(f.start + f.zoom_in + f.hold)
        return 'hold' if inside and f.zoom_out > 0 and pos.y() >= 20 else 'move'

    # ---- Dragging ----
    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton: return
        grip = self.grip_at(event.position())
        if not grip: return
        self.grip = grip
        if grip == 'seek': self.seek.emit(max(0., min(self.clip, self.time(event.position().x())))); return
        self._from = (event.position().x(), self.found); self._pointer = event.position().x(); self._hold = self._grabbed()
        self.picked.emit()
        if grip == 'map':
            r = self.map(); at = (event.position().x() - r.left()) / r.width() * self.clip
            if not self.found.start <= at <= self.found.end:          # Clicked elsewhere on the clip: the zoom jumps there.
                self._from = (event.position().x(), zt.drag(self.found, self.name, 'move', at - self.found.total / 2 - self.found.start, self.clip)); self._hold = self._grabbed()
                self.moved.emit(self._from[1])
        self.update()

    def mouseMoveEvent(self, event):
        if self.grip is None:
            hover = self.grip_at(event.position())
            if hover != self.hover:
                self.hover = hover; self.setToolTip(TIPS.get(hover, ''))
                self.setCursor(Qt.SizeHorCursor if hover in ('start', 'end', 'hold_start', 'hold_end') else Qt.PointingHandCursor if hover == 'seek'
                               else Qt.OpenHandCursor if hover else Qt.ArrowCursor)
                self.update()
            return
        if self.grip == 'seek':
            self.seek.emit(max(0., min(self.clip, self.time(event.position().x())))); return
        self._pointer = event.position().x(); self._drag(); r = self.track()
        beyond = self.grip != 'map' and (self._pointer >= r.right() - 1 and self.view[1] < self._limit() - 1e-6 or self._pointer <= r.left() + 1 and self.view[0] > 1e-6)
        if beyond != self.pull.isActive(): self.pull.start() if beyond else self.pull.stop()

    def _limit(self): return 3600. if self.layer else self.clip

    def _grabbed(self):
        """How far from its own place the grip was taken hold of, in pixels."""
        f = self.found; at = {'start': f.start, 'move': f.start, 'end': f.end, 'hold_start': f.start + f.zoom_in, 'hold': f.start + f.zoom_in, 'hold_end': f.start + f.zoom_in + f.hold}.get(self.grip)
        return (0., 0.) if at is None else (self._from[0] - self.x(at), at)

    def _drag(self):
        """The grip stays under the pointer, also when the picture widened meanwhile."""
        x, found = self._from
        if self.grip == 'map': shift = (self._pointer - x) * self.clip / self.map().width()
        else: shift = self.time(self._pointer - self._hold[0]) - self._hold[1]
        self.moved.emit(zt.drag(found, self.name, 'move' if self.grip == 'map' else self.grip, shift, self._limit()))

    def _pull(self):
        """Held against an edge: more of the clip comes into the picture and the zoom goes along."""
        if self.grip is None: self.pull.stop(); return
        a, b = self.view; step = (b - a) * .025
        if self._pointer >= self.track().right() - 1 and b < self._limit(): self.view = (a, min(self._limit(), b + step))
        elif self._pointer <= self.track().left() + 1 and a > 0: self.view = (max(0., a - step), b)
        else: self.pull.stop(); return
        self._drag()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self.grip is None: return
        grip, self.grip, self._from = self.grip, None, None; self.pull.stop()
        self._frame()
        if grip != 'seek': self.dropped.emit()
        self.setFixedHeight(104 if self.close_up else 90); self.update()

    def leaveEvent(self, event):
        if self.grip is None: self.hover = None; self.update()

    # ---- Drawing ----
    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled(): p.setOpacity(.45)
        r, f = self.track(), self.found; active = self.grip or self.hover
        p.setPen(QPen(ui_color('border_subtle'), 1)); p.setBrush(ui_color('bg_input')); p.drawRoundedRect(r, 4, 4)
        x0, x1, x2, x3 = (self.x(t) for t in (f.start, f.start + f.zoom_in, f.start + f.zoom_in + f.hold, f.end))
        low, high = r.bottom() - 5, r.top() + 7
        p.save(); p.setClipRect(QRectF(0, 0, self.width(), r.bottom() + 1))

        def part(points, colour, strong):
            fill = QColor(colour); fill.setAlpha(150 if strong else 95); p.setPen(Qt.NoPen); p.setBrush(fill)
            p.drawPolygon(QPolygonF([QPointF(*point) for point in points]))
        line = [(r.left(), low)] if x0 > r.left() else []
        if self.name in zt.ZOOM_OUTS:
            part([(x0, low), (x0, high), (x3, low)], MOVE, active == 'move'); line += [(x0, low), (x0, high), (x3, low)]
        else:
            part([(x0, low), (x1, high), (x1, low)], MOVE, active == 'move')
            if f.hold > 0: part([(x1, low), (x1, high), (x2, high), (x2, low)], HOLD, active == 'hold')
            if f.zoom_out > 0: part([(x2, low), (x2, high), (x3, low)], MOVE, active == 'move')
            line += [(x0, low), (x1, high), (x2, high), (x3, low)]
        if x3 < r.right(): line.append((r.right(), low))
        p.setPen(QPen(ui_color('text_main'), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); p.setBrush(Qt.NoBrush)
        p.drawPolyline(QPolygonF([QPointF(*point) for point in line]))

        # The bar above: the zoom as one piece, with its length.
        bar = QRectF(x0, 2, max(6., x3 - x0), 15); colour = QColor(MOVE)
        p.setPen(Qt.NoPen); p.setBrush(colour.lighter(112) if active == 'move' else colour); p.drawRoundedRect(bar, 4, 4)
        font = QFont(self.font()); font.setPixelSize(10); font.setBold(True); p.setFont(font); metrics = p.fontMetrics()
        text = seconds(f.total); need = metrics.horizontalAdvance(text) + 8
        if bar.width() >= need:
            p.setPen(QColor('#ffffff')); p.drawText(bar, Qt.AlignCenter, text)
        else:
            right = bar.right() + need <= self.width()
            p.setPen(ui_color('text_main')); p.drawText(QRectF(bar.right() + 4 if right else bar.left() - need, 2, need, 15), Qt.AlignVCenter | (Qt.AlignLeft if right else Qt.AlignRight), text)

        # Names inside the parts, as far as they fit.
        ink = ui_color('text_main'); p.setPen(ink)
        for left, right, title, value in ((x0, x1, 'In', f.zoom_in), (x1, x2, 'Hold', f.hold), (x2, x3, 'Out', f.zoom_out)):
            if self.name in zt.ZOOM_OUTS or value <= 0: continue
            for words in (f'{title} {seconds(value)}', title):
                if metrics.horizontalAdvance(words) + 14 <= right - left:
                    p.drawText(QRectF(left, r.bottom() - 21, right - left, 14), Qt.AlignCenter, words); break

        def grip(x, top, bottom, name):
            p.setPen(QPen(QColor(0, 0, 0, 110), 1)); p.setBrush(QColor('#ffffff')); wide = 3.2 if active == name else 2.4
            p.drawRoundedRect(QRectF(x - wide, top, 2 * wide, bottom - top), 2, 2)
        if self.name not in zt.ZOOM_OUTS:
            for x, name, there in ((x1, 'hold_start', f.hold > 0 or f.zoom_out > 0), (x2, 'hold_end', f.zoom_out > 0)):
                if there:
                    size = 5. if active == name else 4.
                    p.setPen(QPen(QColor(0, 0, 0, 130), 1)); p.setBrush(QColor('#ffffff')); p.drawEllipse(QPointF(x, high), size, size)
        grip(x0, r.bottom() - 20, r.bottom() - 1, 'start'); grip(x3, r.bottom() - 20, r.bottom() - 1, 'end')

        self._shown = now = self.playhead()
        if now is not None and self.view[0] - 1e-6 <= now <= self.view[1] + 1e-6:
            p.setPen(QPen(ui_color('accent'), 1.4)); x = self.x(now); p.drawLine(QPointF(x, r.top() - 3), QPointF(x, r.bottom()))
        p.restore()

        font.setBold(False); p.setFont(font); p.setPen(ui_color('text_sub')); under = QRectF(r.left(), r.bottom() + 3, r.width(), 14)
        p.drawText(under, Qt.AlignLeft | Qt.AlignVCenter, seconds(self.view[0]) if self.view[0] > 0 else '0s')
        p.drawText(under, Qt.AlignRight | Qt.AlignVCenter, seconds(self.view[1]))
        if self.close_up:
            m = self.map(); p.setPen(QPen(ui_color('border_subtle'), 1)); p.setBrush(ui_color('bg_input')); p.drawRoundedRect(m, 3, 3)
            width = max(8., f.total / self.clip * m.width()); left = m.left() + min(m.width() - width, f.start / self.clip * m.width())
            p.setPen(Qt.NoPen); p.setBrush(colour.lighter(112) if active == 'map' else colour); p.drawRoundedRect(QRectF(left, m.top() - 1, width, m.height() + 2), 3, 3)
            if now is not None and 0 <= now <= self.clip:
                p.setPen(QPen(ui_color('accent'), 1.4)); x = m.left() + now / self.clip * m.width(); p.drawLine(QPointF(x, m.top() - 2), QPointF(x, m.bottom() + 2))
        p.end()


class ZoomControls(QWidget):
    """Where a zoom goes and how close, then how long it lasts and holds."""
    def __init__(self, panel):
        super().__init__(panel)
        from .properties import ValueRow
        from .zoom_picture import ZoomPicture
        self.panel = panel; self.updating = False
        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)
        where = self.where = panel.section(root, 'Where to Zoom', self.reset_place)
        self.play = QPushButton('Play Zoom'); self.play.setIcon(lucide_icon('play', '@icon_color', 14)); self.play.setToolTip('Go to where the zoom starts and play it'); self.play.clicked.connect(self.toggle_play)
        self.hint = QLabel(); self.hint.setObjectName('emptyHint'); self.hint.setWordWrap(True)
        top = QWidget(); line = QHBoxLayout(top); line.setContentsMargins(0, 0, 0, 0); line.setSpacing(8); line.addWidget(self.hint, 1); line.addWidget(self.play, 0, Qt.AlignTop); where.addRow(top)
        self.picture = ZoomPicture(self); where.addRow(self.picture)
        self.watch = QTimer(self); self.watch.setInterval(60); self.watch.timeout.connect(self.playing)
        # Target Scale and Focal Point are added here by the Inspector.
        form = self.form = panel.section(root, 'Timing', self.reset_time)
        self.strip = ZoomStrip(self, self.playhead); form.addRow(self.strip)

        def row(label, tip, change, low, where=form):
            value = ValueRow(low, 3600., 1., .05, True); value.linear = True; value.setToolTip(tip); where.addRow(label, value)
            value.edited.connect(lambda v, d: self.apply(lambda item, effect: change(effect, float(item.duration), v), value)); return value
        self.duration = ValueRow(zt.SHORTEST, 3600., 1., .05, True); self.duration.linear = True; form.addRow('Zoom Duration', self.duration)
        self.duration.setToolTip('How long the whole zoom lasts, in seconds. The hold keeps its own length')
        self.duration.edited.connect(lambda v, d: self.apply(lambda item, effect: self.set_length(item, effect, v), self.duration))
        self.hold = row('Hold', 'How long it stays zoomed in, in seconds. The zoom keeps its length', zt.set_hold, 0.)
        ends = QWidget(); line = QHBoxLayout(ends); line.setContentsMargins(0, 0, 0, 0); line.setSpacing(6)
        self.ease_out = QCheckBox('Ease Back Out'); self.ease_out.setToolTip('On: zooms smoothly back out at the end. Off: cuts straight back to normal')
        self.ease_out.toggled.connect(lambda on: self.apply(lambda item, effect: zt.set_ease_out(effect, float(item.duration), on)))
        self.fill = QPushButton('Fill Clip'); self.fill.setFixedHeight(22); self.fill.setProperty('compact', True); self.fill.setToolTip('Stay zoomed in for the whole clip')
        self.fill.clicked.connect(lambda: self.apply(lambda item, effect: zt.fill(effect, float(item.duration))))
        line.addWidget(self.ease_out); line.addStretch(1); line.addWidget(self.fill); form.addRow('', ends)
        self.make_row = row
        self.picture.picked.connect(self.show_closest)
        for picture in (self.strip, self.picture): picture.picked.connect(lambda: self.scrub(True)); picture.dropped.connect(lambda: self.scrub(False))
        self.strip.moved.connect(lambda found: self.apply(lambda item, effect: self.place(item, effect, found)))
        self.picture.changed.connect(self.apply)
        self.strip.seek.connect(self.go)

    # ---- The clip being edited ----
    def item(self):
        return self.panel.window.project.item_by_id(self.panel.item_id)

    def playhead(self):
        item = self.item()
        return self.panel.window.project.playhead - item.start if item else None

    def go(self, at):
        item = self.item()
        if item: self.panel.window.seek(item.start + at)

    def show_closest(self):
        """The viewer goes to a moment when the zoom is all the way in, so dragging the box shows the result there too."""
        item, effect = self.item(), self.panel.effect()
        if not item or not effect: return
        found = zt.phases(effect, item.duration); out = effect.get('name') in zt.ZOOM_OUTS; at = self.playhead()
        first, last = (found.start, found.start) if out else (found.start + found.zoom_in, found.start + found.zoom_in + found.hold)
        if not first - 1e-3 <= at <= last + 1e-3 or at >= item.duration: self.go(min(first, max(0., item.duration - .02)))

    # ---- Playing just the zoom ----
    def toggle_play(self):
        """From the start of the zoom to just after its end."""
        window = self.panel.window; item, effect = self.item(), self.panel.effect()
        if self.watch.isActive(): window.transport.pause(); self.stopped(); return
        if not item or not effect: return
        if window.transport.playing: window.transport.pause()
        found = zt.phases(effect, item.duration); self._until = item.start + found.end + .35; window.seek(item.start + found.start)
        self._started = False; self._tries = 0; window.transport.play(); self.watch.start(); self.play.setText('Stop'); self.play.setIcon(lucide_icon('square', '@icon_color', 14))

    def playing(self):
        transport = self.panel.window.transport; self._tries += 1
        if transport.playing: self._started = True
        if transport.playing and transport.position >= self._until: transport.pause(); self.stopped()
        elif not transport.playing and (self._started or self._tries > 50): self.stopped()      # Stopped by the user, or nothing to play.

    def stopped(self):
        self.watch.stop(); self.play.setText('Play Zoom'); self.play.setIcon(lucide_icon('play', '@icon_color', 14))

    # ---- Changing it ----
    def scrub(self, active):
        window = self.panel.window; window._property_scrubbing = active
        if not active: window.commit_history(); self.panel.select(self.panel.item_id)

    def set_length(self, item, effect, seconds):
        if not zoom_layer.is_layer(item): return zt.set_length(effect, float(item.duration), seconds)
        found = zt.phases(effect, float(item.duration)); total = max(zoom_layer.SHORTEST, min(self.room(item), seconds)); item.duration = total
        return zt.store(effect, total, zt.Phases(0., *zt.stretch(effect.get('name', ''), found, total)))

    def room(self, item):
        """How long a zoom layer can get before the next clip on its lane."""
        after = [i.start for i in self.panel.window.project.timeline if i.track == item.track and i.id != item.id and i.start >= item.start + item.duration - 1e-6]
        return max(item.duration, min(after) - item.start) if after else 3600.

    def place(self, item, effect, found):
        clip = float(item.duration); zt.upgrade(effect, clip)
        if zoom_layer.is_layer(item): item.duration = clip = max(zoom_layer.SHORTEST, min(self.room(item), found.total))
        return zt.store(effect, clip, found)

    def apply(self, change, source=None):
        if self.updating or self.panel.updating: return
        window = self.panel.window; window.flush_text_edit(); targets = self.panel.effect_targets()
        if not targets: return
        for item, effect in targets: change(item, effect)
        window.timeline.flash_vfx_overlay(self.panel.item_id)
        self.refresh(self.panel.effect(), source); self.panel.show_zoom_place(self.panel.effect()); self.panel.changed.emit()

    def reset_place(self):
        from .visual_fx import default_visual_fx
        from .zoom_picture import start_from_clip
        project = self.panel.window.project
        def back(item, effect):
            usual = default_visual_fx(effect['name']); effect.pop('zoom_target_y', None); effect.pop('zoom_aim', None)
            effect.update({key: usual[key] for key in ('zoom_start', 'zoom_target', 'center_x', 'center_y')}, zoom_linked=True); start_from_clip(project, item, effect)
        self.apply(back)

    def reset_time(self):
        from .visual_fx import default_visual_fx
        def back(item, effect):
            usual = default_visual_fx(effect['name']); start = zt.phases(effect, float(item.duration)).start; layer = zoom_layer.is_layer(item)
            for key in ('zoom_out_easing', 'zoom_settle'): effect.pop(key, None)
            effect.update({key: value for key, value in usual.items() if key in ('duration', 'zoom_attack_duration', 'zoom_hold_duration', 'zoom_return', 'zoom_phases', 'easing', 'zoom_settle', 'timing_mode')})
            if layer: item.duration = min(self.room(item), usual['duration']); effect['timing_mode'] = 'entire_clip'
            elif effect['timing_mode'] != 'entire_clip': zt.store(effect, float(item.duration), zt.phases(effect, float(item.duration))._replace(start=start))
        self.apply(back)

    # ---- Showing it ----
    def refresh(self, effect, source=None):
        item = self.item(); shown = bool(item) and zt.is_zoom(effect); self.setVisible(shown)
        if not shown:
            if self.watch.isActive(): self.stopped()
            return
        clip = max(zt.SHORTEST, float(item.duration)); name = effect.get('name', ''); found = zt.phases(effect, clip); layer = zoom_layer.is_layer(item)
        self.updating = True
        try:
            self.hint.setText('Drag the box over what you want to zoom to. It zooms everything on the layers below.' if layer else 'Drag the box over what you want to zoom to.')
            self.picture.show_zoom(item, effect)
            self.strip.show_zoom(found, clip, name, layer)
            preset = zt.PRESETS.get(name, zt.OTHER); most = max(zt.RAMP, found.total - (2 if found.zoom_out else 1) * zt.RAMP)
            for row, value, usual, short, high in ((self.duration, found.total, clip if name in zt.SLOW - {'Zoom Out Reveal'} and not layer else sum(preset), 10., self.room(item) if layer else clip),
                                                   (self.hold, found.hold, preset[1], 10., most), (self.zoom_in, found.zoom_in, preset[0], 3., max(zt.RAMP * 2, found.total - (found.hold + zt.RAMP if found.zoom_out else 0.)))):
                if row is not source or row is self.duration: row.set_maximum(high); row.default = min(high, usual)
                if row is source: continue
                if not getattr(self.panel.window, '_property_scrubbing', False): row.top = slider_top(value, high, short)
                row.set_values([value])
            out = name in zt.ZOOM_OUTS
            self.form.setRowVisible(self.hold, not out)
            self.ease_out.setVisible(not out); self.ease_out.setChecked(zt.eases_out(effect))
            self.fill.setVisible(not layer); self.fill.setEnabled(found.total < clip - 1e-3)
            for tile in self.panel.zoom_presets.tiles: tile.update()
        finally: self.updating = False


def slider_top(value, clip, short):
    """The slider's right end: the clip, or a few seconds of a long clip so that small steps stay easy."""
    return min(clip, short if value <= short * .8 else value * 1.5)
