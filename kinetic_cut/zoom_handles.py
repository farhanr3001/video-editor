"""Viewer handles for a zoom effect.

While the Effects tab shows a zoom of the selected clip (and playback is paused),
the blue circle is the zoom's focal point and the clip's box shows the size the zoom
arrives at. Dragging the circle sets Focal Point; dragging the box grips sets Target
Scale: corners keep the shape, side grips change only the width or only the height.
"""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen

from . import visual_fx

MODES = ('zoom_focal', 'zoom_scale', 'zoom_scale_x', 'zoom_scale_y')
LOW, HIGH = .1, 5.          # The same limits as the Target Scale boxes.
REACH = 16                  # Pixels around the circle's middle that grab it.


def is_zoom(effect):
    return bool(effect) and effect.get('category') == 'Visual FX' and effect.get('enabled', True) and (
        effect.get('subsection') or visual_fx.SUBSECTION_BY_EFFECT.get(effect.get('name', ''), '')) == 'Zooms'


def editing(canvas):
    """(clip, effect) the viewer handles belong to, or None."""
    project = canvas.project
    if not project or canvas.read_only or not canvas.selected_item_id:
        return None
    window = canvas.window()
    transport = getattr(window, 'transport', None)
    if transport is not None and getattr(transport, 'playing', False):
        return None
    toggle = getattr(window, 'inspector_toggle', None)
    if toggle is not None and not toggle.isChecked():
        return None
    inspector = getattr(window, 'inspector', None)
    tabs = getattr(inspector, 'tabs', None)
    if tabs is not None and tabs.tabText(tabs.currentIndex()) != 'Effects':
        return None
    timeline = getattr(window, 'timeline', None)
    if timeline is not None and canvas.selected_item_id not in getattr(timeline, 'selected_ids', {canvas.selected_item_id}):
        return None
    item = project.item_by_id(canvas.selected_item_id)
    if (not item or item.role in ('title', 'graphic') or item.keyframes
            or project.track_states.get(item.track, {}).get('locked')
            or not item.start <= project.playhead <= item.start + item.duration):
        return None
    chosen = None
    if inspector is not None and getattr(inspector, 'item_id', '') == item.id and hasattr(inspector, 'effect'):
        chosen = inspector.effect()
    effect = chosen if is_zoom(chosen) else next((e for e in item.effects if is_zoom(e)), None)
    return (item, effect) if effect else None


def base_rect(canvas, item, frame=None):
    """Where the clip's picture sits in the viewer before any Visual FX."""
    frame = frame or canvas.composition_rect()
    if item.role == 'background':
        return QRectF(frame)
    media = canvas.project.media_by_id(item.media_id)
    if not media or not media.width or not media.height:
        return None
    rect = canvas._layer_rect(item, QImage(2, 2, QImage.Format_RGB32), frame, item.role == 'facecam')
    return rect if rect.width() > 1 and rect.height() > 1 else None


def focal_point(rect, effect):
    return QPointF(rect.left() + float(effect.get('center_x', .5)) * rect.width(),
                   rect.top() + float(effect.get('center_y', .5)) * rect.height())


def target_rect(rect, effect, canvas=None, item=None):
    """The clip's box once the zoom has arrived."""
    zoom_x, zoom_y = visual_fx.zoom_targets(effect)
    if effect.get('zoom_aim') and canvas is not None:
        from .zoom_picture import view
        frame = canvas.composition_rect(); seen = view(effect, visual_fx.clip_place(canvas.project, item))
        left, top = ((r - s) / size for r, s, size in ((rect.left(), frame.left() + seen.left() * frame.width(), seen.width()), (rect.top(), frame.top() + seen.top() * frame.height(), seen.height())))
        return QRectF(frame.left() + left, frame.top() + top, rect.width() / seen.width(), rect.height() / seen.height())
    focal = focal_point(rect, effect)
    return QRectF(focal.x() - (focal.x() - rect.left()) * zoom_x, focal.y() - (focal.y() - rect.top()) * zoom_y,
                  rect.width() * zoom_x, rect.height() * zoom_y)


def box(canvas, item):
    """(clip, rect) to draw the transform box at, when this clip's zoom is being edited."""
    found = editing(canvas)
    if not found or found[0].id != getattr(item, 'id', None):
        return None
    rect = base_rect(canvas, found[0])
    return (found[0], target_rect(rect, found[1], canvas, found[0])) if rect else None


def draw_focal(canvas, painter):
    found = editing(canvas)
    rect = base_rect(canvas, found[0]) if found else None
    if not rect:
        return
    point = focal_point(rect, found[1])
    active = canvas.drag_mode == 'zoom_focal'
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor(61, 140, 255, 255 if active else 200), 1.5, Qt.SolidLine if active else Qt.DashLine))
    painter.setBrush(QColor(61, 140, 255, 70 if active else 30))
    painter.drawEllipse(point, 16, 16)
    painter.setPen(QPen(QColor('#3d8cff'), 1.5))
    painter.drawLine(QPointF(point.x() - 8, point.y()), QPointF(point.x() + 8, point.y()))
    painter.drawLine(QPointF(point.x(), point.y() - 8), QPointF(point.x(), point.y() + 8))
    painter.restore()


def over_focal(canvas, point):
    found = editing(canvas)
    rect = base_rect(canvas, found[0]) if found else None
    return bool(rect) and (QPointF(point) - focal_point(rect, found[1])).manhattanLength() <= REACH


def begin(canvas, mode, handle, point):
    """Start a drag. Returns False when no zoom is being edited."""
    found = editing(canvas)
    rect = base_rect(canvas, found[0]) if found else None
    if not rect:
        return False
    item, effect = found
    canvas.drag_item = item
    canvas.drag_mode = mode
    canvas.drag_handle = handle
    canvas.drag_origin = QPointF(point).toPoint()
    canvas.drag_zoom = dict(effect=effect, rect=QRectF(rect), start=visual_fx.zoom_targets(effect),
                            press=QPointF(point), centre=target_rect(rect, effect, canvas, item).center())
    if mode != 'zoom_focal':
        visual_fx.HELD.add(id(effect))      # Show the arrived zoom while its size is dragged.
    canvas.update()
    return True


def _unturned(canvas, point):
    """The pointer in the clip's own axes, for a rotated clip."""
    state = canvas.drag_zoom
    angle = math.radians(-canvas.drag_item.transform.rotation)
    if not angle:
        return QPointF(point)
    centre = state['centre']
    dx, dy = point.x() - centre.x(), point.y() - centre.y()
    return QPointF(centre.x() + math.cos(angle) * dx - math.sin(angle) * dy,
                   centre.y() + math.sin(angle) * dx + math.cos(angle) * dy)


def _ratio(now, press, focal, centre):
    """How much one axis grew: measured from the focal point, or from the middle when the grip sits on it."""
    origin = focal if abs(press - focal) >= 6 else centre
    if abs(press - origin) < 1:
        return 1.
    return (now - origin) / (press - origin)


def drag(canvas, point):
    state = canvas.drag_zoom
    effect, rect = state['effect'], state['rect']
    if canvas.drag_mode == 'zoom_focal':
        effect['center_x'] = round(min(1., max(0., (point.x() - rect.left()) / rect.width())), 3)
        effect['center_y'] = round(min(1., max(0., (point.y() - rect.top()) / rect.height())), 3)
        return
    now, press = _unturned(canvas, point), _unturned(canvas, state['press'])
    # What a clip grows around in the viewer: the focal point, or the middle of the frame for a zoom that travels to it.
    focal, centre = canvas.composition_rect().center() if effect.get('zoom_aim') else focal_point(rect, effect), state['centre']
    start_x, start_y = state['start']
    limit = lambda value: round(min(HIGH, max(LOW, value)), 3)
    if canvas.drag_mode == 'zoom_scale':
        # A corner keeps the shape: one factor from the distance to the fixed point.
        origin = focal if math.hypot(press.x() - focal.x(), press.y() - focal.y()) >= 8 else centre
        before = math.hypot(press.x() - origin.x(), press.y() - origin.y())
        factor = math.hypot(now.x() - origin.x(), now.y() - origin.y()) / max(1., before)
        factor = min(HIGH / max(start_x, start_y), max(LOW / min(start_x, start_y), factor))
        effect['zoom_target'] = limit(start_x * factor)
        effect['zoom_target_y'] = limit(start_y * factor)
    elif canvas.drag_mode == 'zoom_scale_x':
        effect['zoom_linked'] = False
        effect['zoom_target_y'] = limit(start_y)
        effect['zoom_target'] = limit(start_x * max(.01, _ratio(now.x(), press.x(), focal.x(), centre.x())))
    else:
        effect['zoom_linked'] = False
        effect['zoom_target_y'] = limit(start_y * max(.01, _ratio(now.y(), press.y(), focal.y(), centre.y())))


def end(canvas):
    state = getattr(canvas, 'drag_zoom', None)
    if state:
        visual_fx.HELD.discard(id(state['effect']))
    canvas.drag_zoom = None


def share(inspector, effect):
    """Give the dragged values to the same effect on the other selected clips."""
    for _, other in inspector.effect_targets():
        if other is not effect:
            for key in ('center_x', 'center_y', 'zoom_target', 'zoom_target_y', 'zoom_linked', 'zoom_aim'):
                if key in effect:
                    other[key] = effect[key]
