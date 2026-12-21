"""Timeline tool that shows the empty stretches and deletes only the chosen ones.

The stretches are the same ones Edit > Delete gaps closes, so deleting a chosen gap
gives exactly that result for that gap alone.
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import QMenu

from .timeline_actions import narrative_gaps

LONGEST = 180.      # seconds; a stretch this long is space left on purpose, not a gap
NARROWEST = 4.      # pixels drawn for a gap that is thinner than this at the current zoom
REACH = 3.          # pixels around a thin gap that still count as clicking it
FREE = QColor(150, 156, 168, 95)
HOVERED = QColor(186, 192, 204, 135)
CHOSEN = QColor(255, 140, 26, 135)
FREE_EDGE = QColor(196, 201, 211, 170)
CHOSEN_EDGE = QColor(255, 160, 60)


class GapTool:
    def __init__(self, view):
        self.view = view
        self.selected: set[tuple[float, float]] = set()
        self.hovered = None
        self._known = (None, -1, [])

    @property
    def active(self) -> bool:
        return self.view.tool == 'gaps' and bool(self.view.project) and not self.view.read_only

    def clear(self):
        self.selected = set()
        self.hovered = None

    def gaps(self) -> list[tuple[float, float]]:
        project = self.view.project
        revision = project.__dict__.get('_edit_revision', 0)
        if self._known[0] is not project or self._known[1] != revision:
            frame = 1 / max(1., project.settings.fps)
            found = [(a, b) for a, b in narrative_gaps(project) if frame / 2 < b - a < LONGEST]
            self._known = (project, revision, found)
            self.selected &= set(found)     # An edit can move or close a gap: never delete a stale one.
            if self.hovered not in found:
                self.hovered = None
        return self._known[2]

    def chosen(self) -> list[tuple[float, float]]:
        return [gap for gap in self.gaps() if gap in self.selected]

    def span(self, gap) -> tuple[float, float]:
        left, right = self.view.x_for_time(gap[0]), self.view.x_for_time(gap[1])
        if right - left < NARROWEST:
            middle = (left + right) / 2
            left, right = middle - NARROWEST / 2, middle + NARROWEST / 2
        return left, right

    def at(self, pos):
        """The gap under the pointer, on the video and audio layers only."""
        view = self.view
        if not self.active or pos.x() < view.LABEL_WIDTH:
            return None
        sections = view._sections()
        if not any(sections[name].contains(pos) for name in ('video', 'audio')):
            return None
        best = None
        for gap in self.gaps():
            left, right = self.span(gap)
            away = max(left - pos.x(), pos.x() - right, 0.)
            if away <= REACH and (best is None or away < best[0]):
                best = (away, gap)
        return best and best[1]

    def state(self):
        """Everything the painted highlight depends on besides scrolling and zoom."""
        return (tuple(self.gaps()), frozenset(self.selected), self.hovered) if self.active else None

    def paint(self, painter):
        if not self.active:
            return
        view = self.view
        sections = view._sections()
        painter.save()
        painter.setClipRect(QRectF(view.LABEL_WIDTH + 1, view.RULER_HEIGHT, max(0, view.viewport().width() - view.LABEL_WIDTH - 1),
                                   view.viewport().height() - view.RULER_HEIGHT), Qt.IntersectClip)
        for gap in self.gaps():
            left, right = self.span(gap)
            if right < view.LABEL_WIDTH or left > view.viewport().width():
                continue
            chosen = gap in self.selected
            fill = CHOSEN if chosen else HOVERED if gap == self.hovered else FREE
            for name in ('video', 'audio'):
                box = QRectF(left, sections[name].top(), right - left, sections[name].height())
                if box.height() <= 0:
                    continue
                painter.fillRect(box, fill)
                painter.setPen(QPen(CHOSEN_EDGE if chosen else FREE_EDGE, 1))
                painter.setBrush(Qt.NoBrush)
                if box.width() > 2:
                    painter.drawRect(box.adjusted(.5, .5, -.5, -.5))
        painter.restore()

    def refresh(self):
        self.view.viewport().update()

    def describe(self):
        bar = getattr(self.view.window(), 'statusBar', None)
        if not bar:
            return
        chosen = self.chosen()
        if chosen:
            text = f"{len(chosen)} gap{'s' if len(chosen) != 1 else ''} selected · {sum(b - a for a, b in chosen):.2f} s · right-click or press Delete to close"
        else:
            count = len(self.gaps())
            text = f"{count} gap{'s' if count != 1 else ''} in this timeline · click the ones to delete" if count else 'This timeline has no gaps to delete'
        bar().showMessage(text, 6000)

    def toggle(self, gap):
        self.selected ^= {gap}
        self.refresh()
        self.describe()

    def hover(self, pos):
        gap = self.at(pos)
        if gap != self.hovered:
            self.hovered = gap
            self.refresh()
        self.view.viewport().setCursor(Qt.PointingHandCursor if gap else Qt.ArrowCursor)

    def menu(self, pos, place) -> bool:
        """Right-click menu; False when there is nothing here for this tool to act on."""
        gap = self.at(pos)
        if gap and gap not in self.selected:
            self.toggle(gap)
        chosen = self.chosen()
        if not chosen:
            return False
        menu = QMenu(self.view)
        many = len(chosen) > 1
        menu.addAction(f'Delete {len(chosen)} Gaps' if many else 'Delete Gap', lambda: self.view.commandRequested.emit('delete_selected_gaps', None))
        menu.addAction('Deselect All Gaps', self.deselect)
        menu.popup(place)
        self.view._menu = menu
        return True

    def deselect(self):
        self.selected = set()
        self.refresh()
        self.describe()
