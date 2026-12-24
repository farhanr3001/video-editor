"""Choose where to zoom: the picture of the clip, or of everything under a zoom layer, with the zoomed-in view as a box on it."""
import copy
from collections import OrderedDict

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import zoom_layer, zoom_timing as zt
from .theme_widgets import ui_color
from .visual_fx import _zoom_transform, clip_place, fills_frame, zoom_targets

FRAME = QRectF(0., 0., 1., 1.)
WHOLE = (1., 1.)                        # A zoom layer moves the frame itself.
BOX = '#a855f7'
REACH = 9
LOW, HIGH = .1, 5.


# ---- Geometry, all in shares of the frame ----
def place_of(project, item):
    """What the zoom of ``item`` moves: the clip's own picture, or the whole frame."""
    return WHOLE if zoom_layer.is_layer(item) else clip_place(project, item)


def rect_of(place):
    if len(place) < 6: return QRectF(FRAME)
    return QRectF(place[2] - place[0] / 2, place[3] - place[1] / 2, place[0], place[1])


def zooms_out(effect): return effect.get('name') in zt.ZOOM_OUTS


def scales(effect):
    """The zoom at its closest, for width and height."""
    if zooms_out(effect): value = float(effect.get('zoom_start', 1.)); return value, value
    return zoom_targets(effect)


def view(effect, place):
    """The part of the picture that fills the screen when the zoom is all the way in."""
    tf = _zoom_transform(effect, '' if not zooms_out(effect) else effect['name'], 0. if zooms_out(effect) else 1., 0., 1., 1., 1., place)
    sx, sy = max(.01, 1. + tf.delta_scale), max(.01, 1. + tf.delta_scale_y); r = rect_of(place); off = place[4:6] if len(place) > 4 else (0., 0.)
    left = r.center().x() + tf.delta_x + off[0] * (sx - 1.) - r.width() * sx / 2; top = r.center().y() + tf.delta_y + off[1] * (sy - 1.) - r.height() * sy / 2
    return QRectF(r.left() - left / sx, r.top() - top / sy, 1. / sx, 1. / sy)


def aim(effect, place, centre, world):
    """Zoom to ``centre``, a place in the frame. The view stays on the picture as far as it is large enough."""
    sx, sy = scales(effect); r = rect_of(place); inside = world if len(place) < 6 else r
    def fit(value, size, low, high): return (low + high) / 2 if size >= high - low - 1e-9 and len(place) < 6 else max(low + size / 2, min(high - size / 2, value)) if size <= high - low else value
    x, y = fit(centre.x(), 1. / max(.01, sx), inside.left(), inside.right()), fit(centre.y(), 1. / max(.01, sy), inside.top(), inside.bottom())
    effect.update(zoom_aim=True, center_x=round((x - r.left()) / max(1e-6, r.width()), 4), center_y=round((y - r.top()) / max(1e-6, r.height()), 4))
    if len(place) == 6: effect.update(center_x=max(0., min(1., effect['center_x'])), center_y=max(0., min(1., effect['center_y'])))
    return effect


def start_from_clip(project, item, effect):
    """A new zoom goes into what the clip shows now. A small clip, such as a webcam, grows where it is."""
    if zoom_layer.is_layer(item): return zoom_layer.prepare(effect)
    place = clip_place(project, item)
    if not fills_frame(place): return effect
    x, y = float(effect.get('center_x', .5)), float(effect.get('center_y', .5)); r = rect_of(place)
    effect.update(zoom_aim=True, center_x=round(max(0., min(1., (x - r.left()) / r.width())), 4), center_y=round(max(0., min(1., (y - r.top()) / r.height())), 4))
    return effect


def below(project, item, at):
    """The clips a zoom layer moves at one moment, from the back to the front."""
    order = {t: n for n, t in enumerate(project.video_tracks)}
    return sorted((i for i in project.timeline if i.track in order and order[i.track] < order.get(item.track, 0) and i.role not in ('title', 'graphic')
                   and not i.muted and project.track_states.get(i.track, {}).get('visible', True) and i.start - 1e-6 <= at < i.start + i.duration), key=lambda i: order[i.track])


def world_of(project, item, clips):
    """Everything there is to zoom to, also what the frame cuts off."""
    world = QRectF(FRAME)
    for clip in clips if zoom_layer.is_layer(item) else [item]:
        if clip.role != 'background': world = world.united(rect_of(clip_place(project, clip)))
    limit = 3.6             # A clip enlarged far beyond the frame would make the frame itself too small to use.
    return world.intersected(QRectF(.5 - limit, .5 - limit, 2 * limit, 2 * limit))


class Stills:
    """One frame of each source around a zoom, decoded on the graphics card and kept while the editor is open."""
    KEEP = 40

    def __init__(self): self.known = OrderedDict(); self.asked = set()

    def get(self, window, media, at, ready):
        if media is None: return QImage()
        if media.kind == 'image': key = (media.path, 0.)
        else: key = (media.path, round(max(0., at) * 2) / 2)
        if key in self.known: self.known.move_to_end(key); return self.known[key]
        fallback = QImage(media.thumbnail) if media.thumbnail else QImage()
        if key not in self.asked and not getattr(window, '_closing', False):
            from .missing_media import is_missing
            if media.kind in ('video', 'image') and media.path and not is_missing(media) and not (media.compound and not str(media.path)): self.fetch(window, media, key, ready)
        return fallback

    def fetch(self, window, media, key, ready):
        from .ui import Worker
        self.asked.add(key); source = copy.copy(media); ffmpeg = window.settings.get('ffmpeg', 'ffmpeg')
        def work():
            from .review_frames import decode_on_card
            image = QImage(source.path) if source.kind == 'image' else decode_on_card(source, key[1], ffmpeg)
            return image.scaled(960, 960, Qt.KeepAspectRatio, Qt.SmoothTransformation) if image is not None and max(image.width(), image.height()) > 960 else image
        def done(image):
            if image is not None and not image.isNull():
                self.known[key] = image
                while len(self.known) > self.KEEP: self.asked.discard(self.known.popitem(last=False)[0])
            ready()
        worker = Worker(work); worker.maintenance = True; worker.signals.result.connect(done); worker.signals.error.connect(lambda _: None); window.start_worker(worker)


STILLS = Stills()


def draw_clip(p, project, clip, image, to_screen, dim=1.):
    """One clip where the frame shows it before any zoom."""
    if image.isNull(): return
    if clip.role == 'background':
        rect = to_screen(FRAME); size = image.size().toSizeF(); k = max(rect.width() / size.width(), rect.height() / size.height()); w, h = rect.width() / k, rect.height() / k
        source = QRectF((size.width() - w) / 2, (size.height() - h) / 2, w, h); soft = True
    else:
        rect = to_screen(rect_of(clip_place(project, clip))); c = clip.crop.clamped(); w, h = image.width(), image.height(); source = QRectF(c.x * w, c.y * h, c.width * w, c.height * h)
        soft = any(e.get('enabled', True) and e.get('name') == 'Gaussian Blur' for e in clip.effects)
    if soft:
        image = image.copy(source.toAlignedRect()).scaled(26, 26, Qt.KeepAspectRatio, Qt.SmoothTransformation); source = QRectF(image.rect())
    t = clip.transform; p.save(); p.setOpacity(p.opacity() * dim * max(0., min(1., clip.opacity / 100)))
    if clip.role != 'background':
        p.translate(rect.center()); p.rotate(t.rotation); p.scale(-1 if t.flip_horizontal else 1, -1 if t.flip_vertical else 1); p.translate(-rect.center())
    p.drawImage(rect, image, source); p.restore()


class ZoomPicture(QWidget):
    """Drag the box to choose the place, its corners to choose how close."""
    picked = Signal(); changed = Signal(object); dropped = Signal()

    def __init__(self, controls):
        super().__init__(controls); self.controls = controls; self.effect = None; self.item = None; self.clips = []; self.world = QRectF(FRAME); self.place = WHOLE; self.aspect = 9 / 16
        self.grip = None; self.hover = None; self._from = None; self.ratio = 9 / 16; self.at = 0.
        self.setMouseTracking(True); self.setMinimumWidth(150); self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed); self.setFixedHeight(180)
        self.setAccessibleName('Where to zoom')

    # ---- What is shown ----
    def show_zoom(self, item, effect):
        project = self.controls.panel.window.project; self.item, self.effect = item, effect; s = project.settings; self.aspect = s.width / max(1, s.height); found = zt.phases(effect, item.duration)
        self.at = item.start + min(item.duration - 1e-3, found.start if zooms_out(effect) else found.start + found.zoom_in)
        self.clips = below(project, item, self.at) if zoom_layer.is_layer(item) else [item]
        self.place = place_of(project, item)
        if self.grip is None: self.world = world_of(project, item, self.clips)
        self.fit(); self.update()

    def resizeEvent(self, event): super().resizeEvent(event); self.fit()

    def fit(self):
        shape = self.world.width() * self.aspect / max(1e-6, self.world.height()); height = max(90, min(230, round((self.width() - 2) / max(.05, shape)) + 2))
        if height != self.height(): self.setFixedHeight(height)

    def area(self):
        """The picture inside this widget."""
        w, h = self.width() - 2., self.height() - 2.; shape = self.world.width() * self.aspect / max(1e-6, self.world.height())
        if w / h > shape: w = h * shape
        else: h = w / shape
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def to_screen(self, rect):
        a, w = self.area(), self.world; kx, ky = a.width() / w.width(), a.height() / w.height()
        return QRectF(a.left() + (rect.left() - w.left()) * kx, a.top() + (rect.top() - w.top()) * ky, rect.width() * kx, rect.height() * ky)

    def to_frame(self, point):
        a, w = self.area(), self.world; return QPointF(w.left() + (point.x() - a.left()) / a.width() * w.width(), w.top() + (point.y() - a.top()) / a.height() * w.height())

    def box(self): return self.to_screen(view(self.effect, self.place)) if self.effect else QRectF()

    # ---- Dragging ----
    def grip_at(self, pos):
        if not self.effect: return None
        r = self.box(); near = lambda a, b: abs(a - b) <= REACH
        across = r.left() - REACH <= pos.x() <= r.right() + REACH; down = r.top() - REACH <= pos.y() <= r.bottom() + REACH
        side_x = near(pos.x(), r.left()) or near(pos.x(), r.right()); side_y = near(pos.y(), r.top()) or near(pos.y(), r.bottom())
        if side_x and side_y and across and down: return 'corner'
        if not self.effect.get('zoom_linked', True) and not zooms_out(self.effect):
            if side_x and down: return 'width'
            if side_y and across: return 'height'
        return 'move' if r.contains(pos) else 'jump' if self.area().contains(pos) else None

    TIPS = {'move': 'Drag to choose where it zooms', 'corner': 'Drag to choose how close it zooms', 'width': 'Drag to zoom only the width', 'height': 'Drag to zoom only the height', 'jump': 'Click to zoom here'}

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton: return
        grip = self.grip_at(event.position())
        if not grip: return
        self.picked.emit(); at = self.to_frame(event.position()); r = view(self.effect, self.place)
        if grip == 'jump': self.change(centre=at); grip = 'move'; r = view(self.effect, self.place)
        self.grip = grip; self._from = (at, r, scales(self.effect)); self.update()

    def mouseMoveEvent(self, event):
        if self.grip is None:
            hover = self.grip_at(event.position())
            if hover != self.hover:
                self.hover = hover; self.setToolTip(self.TIPS.get(hover, '')); r = self.box().center(); pos = event.position()
                self.setCursor(Qt.OpenHandCursor if hover == 'move' else Qt.PointingHandCursor if hover == 'jump' else Qt.SizeHorCursor if hover == 'width' else Qt.SizeVerCursor if hover == 'height'
                               else (Qt.SizeFDiagCursor if (pos.x() < r.x()) == (pos.y() < r.y()) else Qt.SizeBDiagCursor) if hover else Qt.ArrowCursor); self.update()
            return
        at = self.to_frame(event.position()); start, r, (sx, sy) = self._from; c = r.center()
        if self.grip == 'move': self.change(centre=c + (at - start)); return
        # The box follows the pointer around its own middle: a smaller box is a closer zoom.
        def grown(now, before, middle): return max(.02, abs(now - middle)) / max(.02, abs(before - middle))
        kx, ky = grown(at.x(), start.x(), c.x()), grown(at.y(), start.y(), c.y())
        if self.grip == 'corner': k = max(kx, ky); k = max(max(sx, sy) / HIGH, min(min(sx, sy) / LOW, k)); self.change(centre=c, scale=(sx / k, sy / k))
        elif self.grip == 'width': self.change(centre=c, scale=(max(LOW, min(HIGH, sx / kx)), sy))
        else: self.change(centre=c, scale=(sx, max(LOW, min(HIGH, sy / ky))))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.grip: self.grip = None; self._from = None; self.dropped.emit(); self.update()

    def leaveEvent(self, event):
        if self.grip is None: self.hover = None; self.update()

    def change(self, centre=None, scale=None):
        """Tell the panel what to do to every selected zoom."""
        def edit(item, effect):
            project = self.controls.panel.window.project; own = item is self.item
            if scale:
                if zooms_out(effect): effect['zoom_start'] = round(scale[0], 3)
                else: effect['zoom_target'], effect['zoom_target_y'] = round(scale[0], 3), round(scale[1], 3)
            place = self.place if own else place_of(project, item)
            aim(effect, place, centre, self.world if own else world_of(project, item, below(project, item, item.start) if zoom_layer.is_layer(item) else [item]))
        self.changed.emit(edit)

    # ---- Drawing ----
    def still(self, clip):
        window = self.controls.panel.window; media = window.project.media_by_id(clip.media_id)
        return STILLS.get(window, media, clip.source_time(max(clip.start, min(clip.start + clip.duration - .001, self.at))), self.ready)

    def ready(self):
        try: self.update()
        except RuntimeError: pass       # The panel was closed while the picture loaded.

    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform); a = self.area()
        if not self.isEnabled(): p.setOpacity(.45)
        p.fillRect(a, QColor('#000000'))
        if self.effect is None: return
        project = self.controls.panel.window.project; p.save(); p.setClipRect(a)
        for clip in self.clips: draw_clip(p, project, clip, self.still(clip), self.to_screen)
        frame, box = self.to_screen(FRAME), self.box(); active = self.grip or self.hover
        shade = QColor(0, 0, 0, 105); p.setPen(Qt.NoPen); p.setBrush(shade)     # Everything outside the box steps back.
        inside = box.intersected(a)
        for part in (QRectF(a.left(), a.top(), a.width(), inside.top() - a.top()), QRectF(a.left(), inside.bottom(), a.width(), a.bottom() - inside.bottom()),
                     QRectF(a.left(), inside.top(), inside.left() - a.left(), inside.height()), QRectF(inside.right(), inside.top(), a.right() - inside.right(), inside.height())):
            if part.width() > 0 and part.height() > 0: p.drawRect(part)
        if self.world != FRAME:
            p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor(255, 255, 255, 120), 1, Qt.DashLine)); p.drawRect(frame.adjusted(.5, .5, -.5, -.5))
        p.setPen(QPen(QColor(0, 0, 0, 150), 4)); p.setBrush(Qt.NoBrush); p.drawRoundedRect(box, 3, 3)
        p.setPen(QPen(QColor(BOX).lighter(118) if active else QColor(BOX), 2.2)); p.drawRoundedRect(box, 3, 3)
        c = box.center(); p.setPen(QPen(QColor('#ffffff'), 1.4)); p.drawLine(c - QPointF(5, 0), c + QPointF(5, 0)); p.drawLine(c - QPointF(0, 5), c + QPointF(0, 5))
        p.setPen(QPen(QColor(0, 0, 0, 140), 1)); p.setBrush(QColor('#ffffff'))
        for corner in (box.topLeft(), box.topRight(), box.bottomLeft(), box.bottomRight()): size = 5. if active == 'corner' else 4.; p.drawEllipse(corner, size, size)
        p.restore(); p.setPen(QPen(ui_color('border_subtle'), 1)); p.setBrush(Qt.NoBrush); p.drawRect(a)
        if zoom_layer.is_layer(self.item) and not self.clips:
            p.setPen(QColor('#d5d8de')); p.drawText(a, Qt.AlignHCenter | Qt.AlignBottom | Qt.TextWordWrap, 'Nothing under this zoom yet')
