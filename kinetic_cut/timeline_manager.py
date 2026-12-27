"""Timelines window: every timeline of the project as a gallery or list, opened from the button beside
the timeline dropdown. Drag one timeline onto another to swap their places; rename in place; select several
to delete them or add them all to the render queue (one job each, rendered when Render All is pressed).

Colours come from the active theme through the shared Socials stylesheet tokens, so all three themes and
live theme changes are covered.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import queue
import threading
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QMimeData, QObject, QPoint, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QMessageBox, QSizePolicy, QVBoxLayout, QWidget)

from .close_guard import title
from . import project_timelines
from .config import CACHE_DIR
from .timeline_aspect import describe, ratio
from .social_ui import _check_dot, clear, frame, icon, label, push, restyle, rule, scroller, themed

MIME = 'application/x-kinetic-cut-timeline'


def clock(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    hours, rest = divmod(seconds, 3600); minutes, secs = divmod(rest, 60)
    return f'{hours}:{minutes:02d}:{secs:02d}' if hours else f'{minutes}:{secs:02d}'


# ---------------------------------------------------------------- first-frame pictures
PICTURE_LIMIT = 300  # cached pictures kept; an edited first frame makes a new one


def scene_target(scene: tuple[dict, float]) -> Path:
    """Where the picture of this exact first frame lives: any edit to it, or a changed source file, is another picture."""
    data, at = scene

    def stamp(path):
        try:
            return os.stat(path).st_mtime_ns
        except (OSError, ValueError):
            return 0
    media = [(m['id'], m['path'], stamp(m['path'])) for m in data['media']]
    body = json.dumps([1, at, media, {k: v for k, v in data.items() if k != 'media'}], sort_keys=True, default=str)
    return CACHE_DIR / 'timeline-frames' / f'{hashlib.sha1(body.encode()).hexdigest()[:20]}.jpg'


def nearly_black(image) -> bool:
    small = image.scaled(16, 16)
    return all(small.pixelColor(x, y).lightness() < 12 for x in range(16) for y in range(16))


def render_scene(scene: tuple[dict, float], target: Path, ffmpeg: str = 'ffmpeg') -> bool:
    """Draw the timeline's first frame as edited (crop, layers, text, effects) in its own shape."""
    from .model import Project
    from .review_frames import still
    data, at = scene
    project = Project.from_dict(data)
    width, height = project.settings.width, project.settings.height
    factor = min(1., 480 / max(width, height)); size = (max(2, round(width * factor)), max(2, round(height * factor)))
    image, complete = still(project, at, size, ffmpeg)
    if nearly_black(image):  # fades in: show it a second later
        later, later_complete = still(project, at + 1, size, ffmpeg)
        if not nearly_black(later):
            image, complete = later, later_complete
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix('.part.jpg')
    try:
        if not image.convertToFormat(QImage.Format_RGB32).save(str(temporary), 'JPG', 90):
            return False
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    old = sorted(target.parent.glob('*.jpg'), key=lambda f: f.stat().st_mtime, reverse=True)[PICTURE_LIMIT:]
    for path in old:
        path.unlink(missing_ok=True)
    return complete


def file_target(path: str) -> Path:
    try:
        stamp = os.stat(path).st_mtime_ns
    except OSError:
        stamp = 0
    return CACHE_DIR / 'timeline-frames' / f"{hashlib.sha1(f'{os.path.normcase(os.path.abspath(path))}|{stamp}'.encode()).hexdigest()[:20]}.jpg"


def grab_file(path: str, target: Path, ffmpeg: str = 'ffmpeg') -> bool:
    """The first picture of a finished render (Post Queue)."""
    from .review_frames import decode_on_card
    image = decode_on_card(SimpleNamespace(path=path), 0., ffmpeg)
    if image is None:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    return image.scaled(480, 480, Qt.KeepAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format_RGB32).save(str(target), 'JPG', 90)


def grab_still(source: tuple[str, str], target: Path, ffmpeg: str = 'ffmpeg') -> bool:
    """A small picture for a post: the rendered clip's first frame, or the platform's own picture when the clip is gone."""
    video, url = source
    if Path(video).is_file():
        return grab_file(video, target, ffmpeg)
    import urllib.request
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'KineticCut'}), timeout=15) as reply:
        image = QImage.fromData(reply.read(3_000_000))
    if image.isNull():
        return False
    width = min(image.width(), round(image.height() * 9 / 16))
    target.parent.mkdir(parents=True, exist_ok=True)
    return image.copy((image.width() - width) // 2, 0, width, image.height()).save(str(target), 'JPG', 90)


class FrameLoader(QObject):
    """One background thread makes the pictures one at a time, so opening the window stays light."""
    ready = Signal(str)
    done = Signal(str, bool)
    _instance = None

    @classmethod
    def get(cls) -> 'FrameLoader':
        if cls._instance is None:
            cls._instance = FrameLoader()
        return cls._instance

    def __init__(self):
        super().__init__()
        self.pending: set[str] = set(); self.jobs: queue.Queue = queue.Queue(); self.thread = None
        self.done.connect(self._finished, Qt.QueuedConnection)

    def picture(self, scene: tuple[dict, float] | None, ffmpeg: str = 'ffmpeg') -> tuple[str, str]:
        """A timeline's first frame as edited: (key, ready picture path or ''). `ready` fires with the key once drawn."""
        return self._request(scene_target(scene), render_scene, scene, ffmpeg) if scene else ('', '')

    def file_picture(self, path: str, ffmpeg: str = 'ffmpeg') -> tuple[str, str]:
        return self._request(file_target(path), grab_file, path, ffmpeg) if Path(path).is_file() else ('', '')

    def still(self, video: str, url: str, target: Path, ffmpeg: str = 'ffmpeg') -> tuple[str, str]:
        return self._request(target, grab_still, (video, url), ffmpeg) if target.is_file() or Path(video or '-').is_file() or url else ('', '')

    def _request(self, target: Path, make, source, ffmpeg: str) -> tuple[str, str]:
        target = str(target)
        if Path(target).is_file():
            return target, target
        if os.environ.get('KINETIC_CUT_SILENT') != '1' and target not in self.pending:
            from .caption_fonts import load_fonts
            load_fonts()
            self.pending.add(target); self.jobs.put((target, make, source, ffmpeg))
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._work, name='timeline-frames', daemon=True); self.thread.start()
        return target, ''

    def _work(self):
        while True:
            try:
                target, make, source, ffmpeg = self.jobs.get(timeout=2)
            except queue.Empty:
                return
            try:
                make(source, Path(target), ffmpeg)
            except Exception:  # one broken timeline must never stop the others
                logging.getLogger(__name__).warning('Could not draw a timeline picture', exc_info=True)
            self.done.emit(target, Path(target).is_file())

    def _finished(self, target: str, made: bool):
        self.pending.discard(target)
        if made:
            self.ready.emit(target)


class Thumb(QWidget):
    """The timeline's first picture, fitted inside a rounded box, with its length in the corner."""

    def __init__(self, width: int, height: int, duration: str = '', badge: str = ''):
        super().__init__()
        self.setFixedSize(width, height); self.key = ''; self.image = ''; self.pixmap: QPixmap | None = None
        self.duration, self.badge = duration, badge
        FrameLoader.get().ready.connect(self._ready)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def load(self, scene, ffmpeg: str):
        """While an edited frame is being drawn, the previous picture stays."""
        self._show(*FrameLoader.get().picture(scene, ffmpeg))

    def load_file(self, path: str, ffmpeg: str):
        self._show(*FrameLoader.get().file_picture(path, ffmpeg))

    def load_still(self, video: str, url: str, target: Path, ffmpeg: str):
        self._show(*FrameLoader.get().still(video, url, target, ffmpeg))

    def _show(self, key: str, image: str):
        self.key = key
        if image or not self.key:
            self.set_image(image)

    def set_image(self, image: str):
        self.image = image; self.pixmap = QPixmap(image) if image else None
        if self.pixmap is not None and self.pixmap.isNull():
            self.pixmap = None
        self.update()

    def _ready(self, key):
        if key and key == self.key:
            self.set_image(key)

    def paintEvent(self, _):
        from .theme_widgets import palette
        p = palette()
        painter = QPainter(self); painter.setRenderHint(QPainter.Antialiasing); painter.setRenderHint(QPainter.SmoothPixmapTransform)
        rect = QRectF(0, 0, self.width(), self.height())
        path = QPainterPath(); path.addRoundedRect(rect, 8, 8); painter.setClipPath(path)
        painter.fillRect(rect, QColor('#0b0b0d'))
        if self.pixmap is not None:
            scaled = self.pixmap.scaled(self.size() * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            w, h = scaled.width() / 2, scaled.height() / 2
            painter.drawPixmap(QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h), scaled, QRectF(scaled.rect()))
        else:
            side = min(28, self.height() // 2, self.width() // 2); caption = self.height() > 70 and self.width() >= 90
            icon('film', '#6b6b74').paint(painter, (self.width() - side) // 2, (self.height() - side) // 2 - (6 if caption else 0), side, side)
            if caption:
                font = painter.font(); font.setPixelSize(10); painter.setFont(font); painter.setPen(QColor('#8a8a93'))
                painter.drawText(QRectF(0, self.height() / 2 + side / 2 - 2, self.width(), 16), Qt.AlignCenter, 'Loading…' if self.key else 'No video yet')
        font = painter.font(); font.setPixelSize(10); font.setWeight(QFont.Bold); painter.setFont(font)
        metrics = painter.fontMetrics()
        if self.duration:
            w = metrics.horizontalAdvance(self.duration) + 10
            box = QRectF(self.width() - w - 6, self.height() - 22, w, 16)
            painter.setPen(Qt.NoPen); painter.setBrush(QColor(0, 0, 0, 170)); painter.drawRoundedRect(box, 4, 4)
            painter.setPen(QColor('#ffffff')); painter.drawText(box, Qt.AlignCenter, self.duration)
        if self.badge:
            w = metrics.horizontalAdvance(self.badge) + 12
            box = QRectF(6, 6, w, 17)
            painter.setPen(Qt.NoPen); painter.setBrush(QColor(p['success'])); painter.drawRoundedRect(box, 8, 8)
            painter.setPen(QColor('#0b0b0d')); painter.drawText(box, Qt.AlignCenter, self.badge)
        painter.setClipping(False); painter.setBrush(Qt.NoBrush); painter.setPen(QColor(p['border_subtle'])); painter.drawPath(path)
        painter.end()


# ---------------------------------------------------------------- one timeline (card or row)

class TimelineTile(QFrame):
    """Card (gallery) or row (list). Drag onto another tile to swap places."""

    def __init__(self, manager: 'TimelineManagerDialog', row: dict, view: str, thumb_size: QSize):
        super().__init__()
        self.m, self.row, self.view = manager, row, view
        self.press: QPoint | None = None; self.editor: QLineEdit | None = None
        self.setAcceptDrops(True); self.setCursor(Qt.PointingHandCursor); self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(f"Timeline {row['number']}: {row['name']}" + (' (open)' if row['active'] else ''))
        self.setToolTip('Double-click to open · drag onto another timeline to swap places' if not manager.selecting else 'Click to select')
        badges = view == 'gallery'
        self.thumb = Thumb(thumb_size.width(), thumb_size.height(), clock(row['duration']) if row['clips'] and badges else '',
                           'OPEN' if row['active'] and badges else '')
        self.thumb.load(row['scene'], manager.ffmpeg)
        self.name = label(row['name'], name='strong', size=12)
        self.name.setTextInteractionFlags(Qt.NoTextInteraction)
        self.edit_button = push('', 'icon', 'pencil', '@text_sub', self.start_rename, 'Rename timeline', 13)
        self.edit_button.setFixedSize(24, 24)
        self.name_row = QHBoxLayout(); self.name_row.setSpacing(2); self.name_row.setContentsMargins(0, 0, 0, 0)
        self.name_row.addWidget(self.name, 1 if view == 'gallery' else 0); self.name_row.addWidget(self.edit_button)
        if view != 'gallery':
            self.name_row.addStretch(1)
        size = self.size_text(row)
        clips = f"{row['clips']} clip{'s' if row['clips'] != 1 else ''}"
        self.meta = label(f'{clips} · {size}', muted=True, size=10)
        if view == 'gallery':
            col = QVBoxLayout(self); col.setContentsMargins(8, 8, 8, 8); col.setSpacing(6)
            col.addWidget(self.thumb, 0, Qt.AlignHCenter); col.addLayout(self.name_row); col.addWidget(self.meta)
            self.setFixedWidth(thumb_size.width() + 18)
        else:
            line = QHBoxLayout(self); line.setContentsMargins(8, 6, 10, 6); line.setSpacing(10)
            grip = QLabel(); grip.setPixmap(icon('grip', '@text_sub').pixmap(14, 14)); grip.setToolTip('Drag to swap places')
            line.addWidget(grip)
            number = self.number = label(str(row['number']), muted=True, size=11); number.setFixedWidth(18); number.setAlignment(Qt.AlignCenter)
            line.addWidget(number); line.addWidget(self.thumb)
            text = QVBoxLayout(); text.setSpacing(2); text.addStretch(1); text.addLayout(self.name_row)
            self.meta.setText(f"{clips} · {size}"); text.addWidget(self.meta); text.addStretch(1); line.addLayout(text, 1)
            line.addWidget(label(clock(row['duration']) if row['clips'] else '—', muted=True, size=11))
            if row['active']:
                pill = label('OPEN'); pill.setProperty('pill', 'success'); pill.setAlignment(Qt.AlignCenter)
                pill.setFixedHeight(20); line.addWidget(pill, 0, Qt.AlignVCenter)
            elif not manager.selecting:
                line.addWidget(push('Open', 'mini', callback=lambda: manager.open_timeline(row['id'])), 0, Qt.AlignVCenter)
            if manager.selecting:
                line.addSpacing(26)
        self.check = QLabel(self); self.check.setFixedSize(20, 20); self.check.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.check.setVisible(manager.selecting); self.update_state()

    def size_text(self, row):
        shape = describe(row['width'], row['height']) if self.view == 'list' else ratio(row['width'], row['height'])
        return f"{shape} · {row['width']}×{row['height']}" if self.view == 'list' else shape

    def set_row(self, row):
        """Same timeline, new name or place: change the text only, never rebuild (keeps the scroll position)."""
        previous, self.row = self.row, row
        if self.view == 'gallery':
            self.thumb.duration = clock(row['duration']) if row['clips'] else ''
        if row['scene'] != previous['scene']:
            self.thumb.load(row['scene'], self.m.ffmpeg)
        self.thumb.update()
        if self.editor is None:
            self.name.setText(row['name'])
        clips = f"{row['clips']} clip{'s' if row['clips'] != 1 else ''}"; size = self.size_text(row)
        self.meta.setText(f'{clips} · {size}')
        if self.view != 'gallery':
            self.number.setText(str(row['number']))
        self.setAccessibleName(f"Timeline {row['number']}: {row['name']}" + (' (open)' if row['active'] else ''))
        self.update_state()

    # ---- look
    def update_state(self, drop=False):
        selected = self.row['id'] in self.m.selected
        tile = 'drop' if drop else 'active' if self.m.selecting and selected else 'open' if self.row['active'] else 'pick'
        self.setProperty('tile', tile); self.style().unpolish(self); self.style().polish(self)
        if self.m.selecting:
            self.check.setPixmap(_check_dot(20) if selected else _ring(20))
        self.place_check()

    def place_check(self):
        if self.view == 'gallery':
            self.check.move(self.width() - 32, 14)
        else:
            self.check.move(self.width() - 32, (self.height() - 20) // 2)
        self.check.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event); self.place_check()

    # ---- rename in place
    def start_rename(self):
        if self.editor is not None:
            return
        self.editor = QLineEdit(self.row['name']); self.editor.setProperty('rename', True); self.editor.setMaxLength(120)
        self.editor.setAccessibleName('Timeline name')
        self.editor.returnPressed.connect(self.finish_rename); self.editor.installEventFilter(self)
        self.name.hide(); self.edit_button.hide(); self.name_row.insertWidget(0, self.editor, 1)
        self.editor.setFocus(); self.editor.selectAll()

    def finish_rename(self, cancel=False):
        editor, self.editor = self.editor, None
        if editor is None:
            return
        text = editor.text()
        editor.hide(); editor.deleteLater(); self.name.show(); self.edit_button.show()
        if not cancel and text.strip() != self.row['name']:
            self.m.rename(self.row['id'], text)

    def eventFilter(self, watched, event):
        if watched is self.editor:
            if event.type() == event.Type.KeyPress and event.key() == Qt.Key_Escape:
                QTimer.singleShot(0, lambda: self.finish_rename(cancel=True)); return True
            if event.type() == event.Type.FocusOut:
                QTimer.singleShot(0, self.finish_rename)
        return super().eventFilter(watched, event)

    # ---- mouse
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.press = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.press is not None and event.buttons() & Qt.LeftButton and not self.m.selecting and \
                (event.position().toPoint() - self.press).manhattanLength() >= QApplication.startDragDistance():
            self.press = None
            drag = QDrag(self); data = QMimeData(); data.setData(MIME, self.row['id'].encode()); drag.setMimeData(data)
            picture = self.grab().scaled(self.width() // 2 if self.view == 'gallery' else self.width() // 3,
                                         self.height(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            drag.setPixmap(picture); drag.setHotSpot(QPoint(picture.width() // 2, picture.height() // 2))
            self.setProperty('dragging', True)
            drag.exec(Qt.MoveAction)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.press is not None and self.rect().contains(event.position().toPoint()):
            if self.m.selecting:
                self.m.toggle(self.row['id'])
        self.press = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton and not self.m.selecting:
            self.m.open_timeline(self.row['id']); return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.m.toggle(self.row['id']) if self.m.selecting else self.m.open_timeline(self.row['id']); return
        if event.key() == Qt.Key_F2:
            self.start_rename(); return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        action = menu.addAction('Open timeline', lambda: self.m.open_timeline(self.row['id'])); action.setEnabled(not self.row['active'])
        menu.addAction('Rename…', self.start_rename)
        menu.addAction('Add to render queue', lambda: self.m.queue([self.row['id']]))
        action = menu.addAction('Delete timeline…', lambda: self.m.delete([self.row['id']])); action.setEnabled(not self.row['active'])
        menu.exec(event.globalPos())

    # ---- drop (swap)
    def _source(self, event) -> str:
        if not event.mimeData().hasFormat(MIME):
            return ''
        source = bytes(event.mimeData().data(MIME)).decode()
        return source if source != self.row['id'] else ''

    def dragEnterEvent(self, event):
        if self._source(event):
            event.acceptProposedAction(); self.update_state(drop=True)
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        event.acceptProposedAction() if self._source(event) else event.ignore()

    def dragLeaveEvent(self, event):
        self.update_state(); super().dragLeaveEvent(event)

    def dropEvent(self, event):
        source = self._source(event)
        self.update_state()
        if source:
            event.acceptProposedAction(); QTimer.singleShot(0, lambda: self.m.swap(source, self.row['id']))


def _ring(size: int) -> QPixmap:
    from .theme_widgets import palette
    p = palette(); ratio = 2.0
    pix = QPixmap(round(size * ratio), round(size * ratio)); pix.fill(Qt.transparent); pix.setDevicePixelRatio(ratio)
    painter = QPainter(pix); painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor(0, 0, 0, 90)); painter.setPen(QColor(p['text_sub'])); painter.drawEllipse(QRectF(1, 1, size - 2, size - 2))
    painter.end()
    return pix


# ---------------------------------------------------------------- the window

class TimelineManagerDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.w = window; self.view = 'gallery'; self.selecting = False; self.selected: list[str] = []; self.tiles: list[TimelineTile] = []
        try:
            self.ffmpeg = window.settings.get('ffmpeg', 'ffmpeg') or 'ffmpeg'
        except AttributeError:
            self.ffmpeg = 'ffmpeg'
        themed(self); self.setWindowTitle('Timelines'); self.resize(900, 600); self.setMinimumSize(520, 380)
        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)

        head = QFrame(); head.setObjectName('header'); hr = QHBoxLayout(head); hr.setContentsMargins(20, 14, 14, 12); hr.setSpacing(10)
        mark = QLabel(); mark.setFixedSize(32, 32); mark.setAlignment(Qt.AlignCenter); mark.setProperty('pill', 'accent')
        mark.setPixmap(icon('film', '@accent_ink').pixmap(16, 16)); hr.addWidget(mark)
        text = QVBoxLayout(); text.setSpacing(1)
        text.addWidget(label('Timelines', name='h2')); self.subtitle = label('', muted=True, size=11); text.addWidget(self.subtitle)
        hr.addLayout(text, 1)
        seg = frame(segbox=True); sr = QHBoxLayout(seg); sr.setContentsMargins(2, 2, 2, 2); sr.setSpacing(2)
        self.gallery_button = push('Gallery', 'seg', 'grid', '@text_sub', lambda: self.set_view('gallery'), 'Gallery view', 13)
        self.list_button = push('List', 'seg', 'list', '@text_sub', lambda: self.set_view('list'), 'List view', 13)
        sr.addWidget(self.gallery_button); sr.addWidget(self.list_button); hr.addWidget(seg)
        self.select_button = push('Select', 'outline', 'list-checks', '@text_main', self.toggle_select, 'Select timelines to delete or queue', 13)
        hr.addWidget(self.select_button)
        hr.addWidget(push('New Timeline', 'accent', 'plus', '@accent_text', self.create, icon_size=13))
        hr.addWidget(push('', 'icon', 'x', '@text_sub', self.close, 'Close', 16), 0, Qt.AlignTop)
        root.addWidget(head); root.addWidget(rule())

        self.notice = frame(notice='accent'); nr = QHBoxLayout(self.notice); nr.setContentsMargins(12, 7, 8, 7); nr.setSpacing(8)
        self.notice_text = label('', size=11, wrap=True); nr.addWidget(self.notice_text, 1)
        self.notice_action = push('Open Deliver', 'link', callback=self.open_deliver); nr.addWidget(self.notice_action)
        nr.addWidget(push('', 'icon', 'x', '@text_sub', self.notice_hide, 'Dismiss', 12))
        holder = QWidget(); hl = QVBoxLayout(holder); hl.setContentsMargins(20, 12, 20, 0); hl.addWidget(self.notice)
        root.addWidget(holder); self.notice_holder = holder; holder.hide()

        self.content = QWidget(); self.grid = QGridLayout(self.content); self.grid.setContentsMargins(20, 14, 20, 16)
        self.grid.setHorizontalSpacing(12); self.grid.setVerticalSpacing(12)
        self.area = scroller(self.content); root.addWidget(self.area, 1); self.area.viewport().installEventFilter(self)

        self.bar = QFrame(); self.bar.setObjectName('footer'); br = QHBoxLayout(self.bar); br.setContentsMargins(20, 10, 20, 12); br.setSpacing(8)
        self.count = label('', name='strong', size=12); br.addWidget(self.count)
        self.all_button = push('Select All', 'link', callback=self.select_all); br.addWidget(self.all_button)
        br.addStretch(1)
        self.delete_button = push('Delete', 'danger', 'trash', '@danger', lambda: self.delete(list(self.selected)), icon_size=13)
        self.queue_button = push('Add to Render Queue', 'accent', 'queue', '@accent_text', lambda: self.queue(list(self.selected)), icon_size=13)
        br.addWidget(self.delete_button); br.addWidget(self.queue_button)
        root.addWidget(rule()); root.addWidget(self.bar); self.bar.hide()
        self.refresh()

    # ---- data
    def rows(self) -> list[dict]:
        project = self.w.project
        return [{**project_timelines.summary(project, row['id']), 'scene': project_timelines.first_frame(project, row['id'])}
                for row in project.timeline_choices()]

    def portrait(self) -> bool:
        settings = self.w.project.settings
        return settings.height > settings.width

    # ---- view
    def tiles_rebuild(self):
        self._built_selecting = None; self.refresh()

    def set_view(self, view):
        self.view = view; self.refresh()

    def toggle_select(self):
        self.selecting = not self.selecting
        if not self.selecting:
            self.selected = []
        self.refresh()

    def toggle(self, identifier):
        self.selected.remove(identifier) if identifier in self.selected else self.selected.append(identifier)
        for tile in self.tiles:
            tile.update_state()
        self.update_bar()

    def select_all(self):
        everything = [row['id'] for row in self.w.project.timeline_choices()]
        self.selected = [] if len(self.selected) == len(everything) else everything
        for tile in self.tiles:
            tile.update_state()
        self.update_bar()

    def update_bar(self):
        total = len(self.w.project.timeline_choices()); n = len(self.selected)
        self.bar.setVisible(self.selecting)
        self.count.setText(f'{n} selected' if n else 'Click timelines to select them')
        self.all_button.setText('Clear Selection' if n == total and n else 'Select All')
        self.delete_button.setEnabled(bool(n)); self.queue_button.setEnabled(bool(n))
        self.delete_button.setText(f'Delete ({n})' if n else 'Delete')
        self.queue_button.setText(f'Add {n} to Render Queue' if n else 'Add to Render Queue')

    def refresh(self):
        rows = self.rows(); known = {row['id'] for row in rows}
        self.selected = [i for i in self.selected if i in known]
        if self.update_in_place(rows):
            return
        bar = self.area.verticalScrollBar()
        # A restore still waiting from a previous rebuild wins over the (already reset) live value.
        scroll = self._scroll if getattr(self, '_scroll', None) is not None else bar.value(); self._scroll = scroll
        name = title(self.w.compounds.root()) or 'this project'
        self.subtitle.setText(f"{len(rows)} timeline{'s' if len(rows) != 1 else ''} in {name} · drag one onto another to swap their places")
        restyle(self.gallery_button, active=self.view == 'gallery'); restyle(self.list_button, active=self.view == 'list')
        self.gallery_button.setIcon(icon('grid', '@text_main' if self.view == 'gallery' else '@text_sub'))
        self.list_button.setIcon(icon('list', '@text_main' if self.view == 'list' else '@text_sub'))
        self.select_button.setText('Done' if self.selecting else 'Select')
        self.select_button.setProperty('kind', 'soft' if self.selecting else 'outline'); restyle(self.select_button)
        clear(self.grid); self.tiles = []
        for column in range(self.grid.columnCount()):
            self.grid.setColumnStretch(column, 0)
        for r in range(self.grid.rowCount()):
            self.grid.setRowStretch(r, 0)
        portrait = self._built_portrait = self.portrait()
        if self.view == 'gallery':
            size = QSize(126, 224) if portrait else QSize(232, 130)
            columns = self.fit_columns()
            for index, row in enumerate(rows):
                tile = TimelineTile(self, row, 'gallery', size); self.tiles.append(tile)
                self.grid.addWidget(tile, index // columns, index % columns, Qt.AlignTop | Qt.AlignLeft)
            self.grid.setColumnStretch(columns, 1); self.grid.setRowStretch(len(rows) // columns + 1, 1)
        else:
            size = QSize(36, 64) if portrait else QSize(96, 54)
            for index, row in enumerate(rows):
                tile = TimelineTile(self, row, 'list', size); self.tiles.append(tile)
                self.grid.addWidget(tile, index, 0)
            self.grid.setColumnStretch(0, 1); self.grid.setRowStretch(len(rows), 1)
        self.columns = columns if self.view == 'gallery' else 1; self._built_selecting = self.selecting
        self.update_bar()
        self.content.adjustSize(); bar.setValue(scroll)
        QTimer.singleShot(0, self._restore_scroll)

    def _restore_scroll(self):
        if self._scroll is not None:
            self.area.verticalScrollBar().setValue(self._scroll)
        self._scroll = None

    def update_in_place(self, rows) -> bool:
        """Reorder/rename/refresh: move and relabel the existing tiles. Only a changed set of timelines,
        another open timeline or another view/mode rebuilds the window."""
        by_id = {tile.row['id']: tile for tile in self.tiles}
        same = (set(by_id) == {row['id'] for row in rows} and len(self.tiles) == len(rows)
                and all(by_id[row['id']].row['active'] == row['active'] for row in rows)
                and all(tile.view == self.view for tile in self.tiles) and getattr(self, '_built_selecting', None) == self.selecting
                and self._built_portrait == self.portrait())
        if not same:
            return False
        order = [by_id[row['id']] for row in rows]
        if order != self.tiles:
            for tile in order:
                self.grid.removeWidget(tile)
            for index, tile in enumerate(order):
                if self.view == 'gallery':
                    self.grid.addWidget(tile, index // self.columns, index % self.columns, Qt.AlignTop | Qt.AlignLeft)
                else:
                    self.grid.addWidget(tile, index, 0)
            self.tiles = order
        for tile, row in zip(order, rows):
            tile.set_row(row)
        name = title(self.w.compounds.root()) or 'this project'
        self.subtitle.setText(f"{len(rows)} timeline{'s' if len(rows) != 1 else ''} in {name} · drag one onto another to swap their places")
        self.update_bar()
        return True

    def fit_columns(self) -> int:
        """Gallery columns that fit the scroll area's real width (known only once it is laid out)."""
        width = (126 if self.portrait() else 232) + 18
        return max(1, (self.area.viewport().width() - 40 + 12) // (width + 12))

    def eventFilter(self, watched, event):
        # The viewport, not the dialog: it gets its final size after the dialog's own resize/show.
        if watched is self.area.viewport() and event.type() == event.Type.Resize and self.view == 'gallery' and self.tiles:
            if self.fit_columns() != getattr(self, 'columns', 0):
                QTimer.singleShot(0, self.tiles_rebuild)
        return super().eventFilter(watched, event)

    # ---- messages
    def notify(self, text: str, deliver=False, tone='accent'):
        self.notice.setProperty('notice', tone); restyle(self.notice)
        self.notice_text.setText(text); self.notice_action.setVisible(deliver); self.notice_holder.show()

    def notice_hide(self):
        self.notice_holder.hide()

    def busy_reason(self) -> str:
        if getattr(getattr(self.w, 'compounds', None), 'stack', []):
            return 'Return from the compound clip first.'
        return ''

    # ---- actions
    def after_change(self):
        self.w.model_changed(); self.w.timeline_sessions.sync(); self.refresh()

    def open_timeline(self, identifier):
        if identifier == self.w.project.active_timeline_id:
            return
        if reason := self.busy_reason():
            self.notify(reason, tone='warning'); return
        try:
            self.w.timeline_sessions.switch(identifier)
        except ValueError as error:
            self.notify(str(error), tone='warning'); return
        self.refresh()

    def rename(self, identifier, name):
        try:
            project_timelines.rename(self.w.project, identifier, name)
        except ValueError as error:
            self.notify(str(error), tone='warning'); self.refresh(); return
        if identifier == self.w.project.active_timeline_id and not self.w.delivery.name.isModified():
            self.w.delivery.timeline_changed()
        self.after_change()

    def swap(self, first, second):
        try:
            project_timelines.swap(self.w.project, first, second)
        except ValueError as error:
            self.notify(str(error), tone='warning'); self.refresh(); return
        self.after_change()

    def create(self):
        if reason := self.busy_reason():
            self.notify(reason, tone='warning'); return
        self.w.timeline_sessions.prompt_create(); self.refresh()

    def delete(self, identifiers):
        identifiers = [i for i in identifiers if any(r['id'] == i for r in self.w.project.timeline_choices())]
        if not identifiers:
            return
        active = self.w.project.active_timeline_id
        if active in identifiers:
            if len(identifiers) == 1:
                self.notify('The open timeline can’t be deleted. Open another timeline first, then delete this one.', tone='warning'); return
            identifiers.remove(active)
            skipped = ' The open timeline is kept.'
        else:
            skipped = ''
        names = {r['id']: r['name'] for r in self.w.project.timeline_choices()}
        listed = ', '.join(names[i] for i in identifiers[:4]) + (f' and {len(identifiers) - 4} more' if len(identifiers) > 4 else '')
        answer = QMessageBox.question(self, 'Delete timelines', f"Delete {len(identifiers)} timeline{'s' if len(identifiers) != 1 else ''}: {listed}?"
                                      f"{skipped}\n\nTheir clips and edits are removed from this project. Media files are not touched.")
        if answer != QMessageBox.Yes:
            return
        project_timelines.remove(self.w.project, identifiers)
        for identifier in identifiers:
            self.w.timeline_sessions.banks.pop(identifier, None)
        self.selected = [i for i in self.selected if i not in identifiers]
        self.notify(f"Deleted {len(identifiers)} timeline{'s' if len(identifiers) != 1 else ''}.{skipped}")
        self.after_change()

    def queue(self, identifiers):
        order = [r['id'] for r in self.w.project.timeline_choices()]
        identifiers = sorted(set(identifiers) & set(order), key=order.index)
        if not identifiers:
            return
        added, empty = self.w.delivery.queue_timelines(identifiers)
        parts = []
        if added:
            parts.append(f"Added {len(added)} timeline{'s' if len(added) != 1 else ''} to the render queue. "
                         'They render one by one when you press Render All (or Render & Post) on the Deliver page.')
        if empty:
            parts.append('Skipped (no clips): ' + ', '.join(empty) + '.')
        self.notify(' '.join(parts), deliver=bool(added), tone='accent' if added else 'warning')
        if added and self.selecting:
            self.selecting = False; self.selected = []; self.refresh()

    def open_deliver(self):
        from .workspace import set_page
        set_page(self.w, 1)


def open_manager(window) -> TimelineManagerDialog:
    dialog = getattr(window, 'timeline_manager', None)
    if dialog is None:
        dialog = window.timeline_manager = TimelineManagerDialog(window)
    else:
        dialog.refresh()
    dialog.show(); dialog.raise_(); dialog.activateWindow()
    return dialog
