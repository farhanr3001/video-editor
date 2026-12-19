"""Analytics window: how the posts made with Kinetic Cut are doing, for every linked social or one at a time.

One filter row drives everything below it: totals, the growth chart, views by social, best days and the post list.
Clicking a post shows that post alone. Charts use a single series in the theme's accent, with values in normal text
colours, so all three themes read the same way; the post list is the table behind every chart.
"""
from __future__ import annotations

import datetime as dt
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QCheckBox, QDialog, QGridLayout, QHBoxLayout, QLineEdit, QSizePolicy, QVBoxLayout, QWidget

from . import social_stats as stats
from . import social_store as store
from .controls import SafeComboBox
from .social_ui import (ClickFrame, Glyph, SocialDialog, clear, frame, icon, label, push, restyle, rule, scroller, themed)

PERIODS = (('Last 24 hours', 1), ('Last 7 days', 7), ('Last 30 days', 30), ('Last 90 days', 90), ('All time', 0))
SORTS = (('Newest first', 'posted_at'), ('Most views', 'views'), ('Most likes', 'likes'), ('Most comments', 'comments'),
         ('Best engagement', 'engagement'), ('Growing fastest', 'gained'))
NAMES = {'views': 'Views', 'likes': 'Likes', 'comments': 'Comments', 'shares': 'Shares'}
DAYS = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
PAGE = 30


def compact(value) -> str:
    """1234 -> 1.2K; a number nobody reported is a dash, never 0."""
    if value is None:
        return '–'
    value = float(value)
    for size, unit in ((1e9, 'B'), (1e6, 'M'), (1e3, 'K')):
        if abs(value) >= size * .9995:
            text = f'{value / size:.1f}' if abs(value) < size * 99.95 else f'{value / size:.0f}'
            return text.removesuffix('.0') + unit
    return f'{value:.0f}'


def percent(value) -> str:
    return '–' if value is None else f'{value:.1f}%'


def ago(moment: float) -> str:
    seconds = max(0, time.time() - moment)
    for size, unit in ((86400, 'day'), (3600, 'hour'), (60, 'minute')):
        if seconds >= size:
            n = int(seconds // size); return f"{n} {unit}{'s' if n != 1 else ''} ago"
    return 'just now'


def day_text(moment: float) -> str:
    when = dt.datetime.fromtimestamp(moment)
    return f'{when.day} {when:%b}' + (f' {when.year}' if when.year != dt.datetime.now().year else '')


def ticks(top: float, count: int = 4) -> list[float]:
    """0 to at least `top` in round whole steps."""
    raw = max(top, count) / count; size = 10 ** len(str(int(raw))) / 10
    step = next(size * m for m in (1, 2, 2.5, 5, 10) if size * m >= raw and (size * m) % 1 == 0)
    return [step * i for i in range(count + 1)]


# ---------------------------------------------------------------- charts

class GrowthChart(QWidget):
    """One line: the filtered posts' combined number over time, with a crosshair read-out."""

    def __init__(self):
        super().__init__()
        self.points: list[tuple[float, float]] = []; self.measure = 'views'; self.hover: int | None = None; self.empty = ''
        self.setMinimumHeight(210); self.setMouseTracking(True); self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def show_series(self, points, metric, empty):
        self.points, self.measure, self.empty, self.hover = points, metric, empty, None
        self.setAccessibleName(f'{NAMES[metric]} over time' + (f', now {compact(points[-1][1])}' if points else ''))
        self.update()

    def plot(self) -> QRectF:
        return QRectF(44, 12, max(10, self.width() - 60), max(10, self.height() - 38))

    def spot(self, index: int) -> QPointF:
        area = self.plot(); start, end = self.points[0][0], self.points[-1][0]; top = ticks(max(v for _, v in self.points))[-1]
        t, v = self.points[index]
        return QPointF(area.left() + area.width() * (t - start) / (end - start), area.bottom() - area.height() * v / top)

    def mouseMoveEvent(self, event):
        if self.points:
            area = self.plot(); share = (event.position().x() - area.left()) / area.width()
            self.hover = max(0, min(len(self.points) - 1, round(share * (len(self.points) - 1)))); self.update()

    def leaveEvent(self, _):
        self.hover = None; self.update()

    def paintEvent(self, _):
        from .theme_widgets import palette
        p = palette(); painter = QPainter(self); painter.setRenderHint(QPainter.Antialiasing)
        font = painter.font(); font.setPixelSize(10); painter.setFont(font)
        area = self.plot(); sub, line, accent = QColor(p['text_sub']), QColor(p['border_subtle']), QColor(p['accent'])
        grid = QColor(line); grid.setAlpha(110 if p['is_light'] else 255)
        if not self.points:
            painter.setPen(sub); painter.drawText(QRectF(self.rect()).adjusted(20, 0, -20, 0), Qt.AlignCenter | Qt.TextWordWrap, self.empty); return
        marks = ticks(max(v for _, v in self.points))
        for value in marks:
            y = area.bottom() - area.height() * value / marks[-1]
            painter.setPen(QPen(grid, 1)); painter.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            painter.setPen(sub); painter.drawText(QRectF(0, y - 8, area.left() - 8, 16), Qt.AlignRight | Qt.AlignVCenter, compact(value))
        start, end = self.points[0][0], self.points[-1][0]; hours = end - start <= 2 * 86400; count = 5 if self.width() > 460 else 3
        for i in range(count):
            moment = start + (end - start) * i / (count - 1); x = area.left() + area.width() * i / (count - 1)
            text = f'{dt.datetime.fromtimestamp(moment):%H:%M}' if hours else day_text(moment)
            box = QRectF(min(max(0, x - 40), self.width() - 80), area.bottom() + 7, 80, 14)
            painter.drawText(box, Qt.AlignLeft if box.left() == 0 else Qt.AlignRight if box.right() >= self.width() else Qt.AlignHCenter, text)
        path = QPainterPath(self.spot(0))
        for i in range(1, len(self.points)):
            path.lineTo(self.spot(i))
        fill = QPainterPath(path); fill.lineTo(area.right(), area.bottom()); fill.lineTo(area.left(), area.bottom()); fill.closeSubpath()
        shade = QLinearGradient(0, area.top(), 0, area.bottom()); top = QColor(accent); top.setAlpha(60); low = QColor(accent); low.setAlpha(8)
        shade.setColorAt(0, top); shade.setColorAt(1, low); painter.fillPath(fill, shade)
        painter.setPen(QPen(accent, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); painter.setBrush(Qt.NoBrush); painter.drawPath(path)
        index = self.hover if self.hover is not None else len(self.points) - 1; spot = self.spot(index)
        if self.hover is not None:
            painter.setPen(QPen(sub, 1)); painter.drawLine(QPointF(spot.x(), area.top()), QPointF(spot.x(), area.bottom()))
        painter.setPen(QPen(QColor(p['bg_surface']), 2)); painter.setBrush(accent); painter.drawEllipse(spot, 5, 5)
        if self.hover is not None:
            moment, value = self.points[index]; when = dt.datetime.fromtimestamp(moment)
            head = f'{round(value):,} {NAMES[self.measure].lower()}'; foot = f'{day_text(moment)}, {when:%H:%M}'
            metrics = painter.fontMetrics(); width = max(metrics.horizontalAdvance(head) * 1.15, metrics.horizontalAdvance(foot)) + 20
            x = spot.x() + 12 if spot.x() + 12 + width < self.width() else spot.x() - 12 - width
            box = QRectF(x, max(area.top(), min(spot.y() - 20, area.bottom() - 40)), width, 38)
            painter.setPen(QPen(line, 1)); painter.setBrush(QColor(p['bg_panel'])); painter.drawRoundedRect(box, 6, 6)
            painter.setPen(QColor(p['text_main'])); font.setBold(True); painter.setFont(font); painter.drawText(box.adjusted(10, 4, -4, -18), Qt.AlignVCenter, head)
            painter.setPen(sub); font.setBold(False); painter.setFont(font); painter.drawText(box.adjusted(10, 18, -4, -4), Qt.AlignVCenter, foot)
        painter.end()


class ShareBar(QWidget):
    """A thin bar, rounded at its data end."""

    def __init__(self, share: float):
        super().__init__(); self.share = max(0., min(1., share)); self.setFixedHeight(8); self.setMinimumWidth(30)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, _):
        from .theme_widgets import palette
        p = palette(); painter = QPainter(self); painter.setRenderHint(QPainter.Antialiasing); painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(p['bg_hover'])); painter.drawRoundedRect(QRectF(self.rect()), 4, 4)
        if self.share > 0:
            painter.setBrush(QColor(p['accent'])); painter.drawRoundedRect(QRectF(0, 0, max(8., self.width() * self.share), 8), 4, 4)
        painter.end()


class DayChart(QWidget):
    """Average views per post for each weekday. Days without posts say so instead of showing a zero."""

    def __init__(self):
        super().__init__(); self.days = [(0, None)] * 7; self.setFixedHeight(112); self.setMouseTracking(True)

    def show_days(self, days):
        self.days = days; self.update()
        self.setAccessibleName('Average views per post: ' + ', '.join(f'{d} {compact(v)}' for d, (_, v) in zip(DAYS, days)))

    def mouseMoveEvent(self, event):
        i = min(6, max(0, int(event.position().x() // (self.width() / 7)))); n, value = self.days[i]
        self.setToolTip(f"{DAYS[i]}: {round(value):,} views on average from {n} post{'s' if n != 1 else ''}" if n else f'{DAYS[i]}: no posts')

    def paintEvent(self, _):
        from .theme_widgets import palette
        p = palette(); painter = QPainter(self); painter.setRenderHint(QPainter.Antialiasing)
        font = painter.font(); font.setPixelSize(10); painter.setFont(font)
        best = max((v for _, v in self.days if v is not None), default=0) or 1; slot = self.width() / 7; base = self.height() - 18; room = base - 18
        painter.setPen(QPen(QColor(p['border_subtle']), 1)); painter.drawLine(QPointF(0, base), QPointF(self.width(), base))
        for i, (n, value) in enumerate(self.days):
            x = slot * i; painter.setPen(QColor(p['text_sub'])); painter.drawText(QRectF(x, base + 4, slot, 14), Qt.AlignCenter, DAYS[i])
            height = 0 if value is None else max(2, room * value / best)
            painter.drawText(QRectF(x, base - height - 16, slot, 14), Qt.AlignCenter, compact(value))
            if value is not None:
                width = min(24., slot - 8); left = x + (slot - width) / 2; bar = QPainterPath(); bar.setFillRule(Qt.WindingFill)
                bar.addRoundedRect(QRectF(left, base - height, width, height), 4, 4)
                if height > 8:
                    bar.addRect(QRectF(left, base - 5, width, 5))
                painter.fillPath(bar, QColor(p['accent']))
        painter.end()


class Spark(QWidget):
    """The shape of one post's views so far."""

    def __init__(self, points):
        super().__init__(); self.points = points; self.setFixedSize(72, 24); self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, _):
        top = max((v for _, v in self.points), default=0)
        if not top:
            return
        from .theme_widgets import palette
        painter = QPainter(self); painter.setRenderHint(QPainter.Antialiasing); path = QPainterPath(); last = len(self.points) - 1
        for i, (_, value) in enumerate(self.points):
            spot = QPointF(2 + 68 * i / last, 21 - 18 * value / top); path.lineTo(spot) if i else path.moveTo(spot)
        painter.setPen(QPen(QColor(palette()['accent']), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); painter.drawPath(path); painter.end()


# ---------------------------------------------------------------- small windows

class AddLinkDialog(SocialDialog):
    added = Signal(str)

    def __init__(self, parent, controller):
        super().__init__(parent, 'Add an Earlier Post', 'For posts made before Kinetic Cut kept a history', header_icon='plus', width=440)
        self.c = controller; self.busy = False
        self.body.addWidget(label('Paste the link of a YouTube video or Short, or of an X post, from one of your linked accounts.', size=11, muted=True, wrap=True))
        self.link = QLineEdit(); self.link.setProperty('social', True); self.link.setPlaceholderText('https://youtube.com/shorts/…')
        self.link.setAccessibleName('Post link'); self.link.returnPressed.connect(self.add); self.body.addWidget(self.link)
        self.note = label(f'Looking up an X post costs about ${stats.X_READ_PRICE:.3f} in X API credits.', size=10, muted=True, wrap=True); self.body.addWidget(self.note)
        self.footer.addWidget(push('Cancel', 'outline', callback=self.reject))
        self.ok = push('Add Post', 'accent', callback=self.add); self.footer.addWidget(self.ok)

    def add(self):
        if self.busy or not self.link.text().strip():
            return
        self.busy = True; self.ok.setEnabled(False); self.ok.setText('Adding…')
        self.c.run(stats.add_link, self.link.text(), done=self.done_adding, failed=self.failed)

    def done_adding(self, title):
        self.added.emit(title); self.accept()

    def failed(self, message):
        self.busy = False; self.ok.setEnabled(True); self.ok.setText('Add Post')
        self.note.setText(str(message)); restyle(self.note, muted=False, tone='danger')


# ---------------------------------------------------------------- the page

class AnalyticsDialog(QDialog):
    def __init__(self, controller):
        super().__init__(controller.w)
        self.c = controller; self.platform = ''; self.measure = 'views'; self.only: int | None = None; self.limit = PAGE; self.rows: list[dict] = []
        self.ffmpeg = getattr(controller.w, 'settings', {}).get('ffmpeg', 'ffmpeg') or 'ffmpeg'
        themed(self); self.setWindowTitle('Analytics'); self.resize(1060, 760); self.setMinimumSize(960, 520)
        root = QVBoxLayout(self); root.setContentsMargins(22, 18, 22, 18); root.setSpacing(12)
        head = QHBoxLayout(); head.setSpacing(8); text = QVBoxLayout(); text.setSpacing(3)
        text.addWidget(label('Analytics', name='h1')); self.updated = label('', muted=True, size=11); text.addWidget(self.updated); head.addLayout(text, 1)
        head.addWidget(push('Add Earlier Post', 'outline', 'plus', '@text_main', self.add_link, 'Track a post made before this page existed', 13), 0, Qt.AlignTop)
        self.x_daily = QCheckBox('Update X daily'); self.x_daily.setChecked(stats.setting('x_daily') == '1')
        self.x_daily.setToolTip('Read X once a day by itself, for posts of the last 30 days. Costs about $0.005 in X API credits per post each day.')
        self.x_daily.toggled.connect(lambda on: stats.set_setting('x_daily', '1' if on else '0')); self.x_daily.setFixedHeight(30); head.addWidget(self.x_daily, 0, Qt.AlignTop)
        self.x_button = push('', 'outline', 'refresh', '@text_main', self.refresh_x, icon_size=13); head.addWidget(self.x_button, 0, Qt.AlignTop)
        self.refresh_button = push('Refresh', 'accent', 'refresh', '@accent_text', lambda: self.c.refresh_stats(force=True), 'Read new numbers now (free platforms)', 13)
        head.addWidget(self.refresh_button, 0, Qt.AlignTop); root.addLayout(head)

        filters = QHBoxLayout(); filters.setSpacing(8)
        seg = frame(segbox=True); sr = QHBoxLayout(seg); sr.setContentsMargins(2, 2, 2, 2); sr.setSpacing(2); self.platform_buttons = {}
        for plat in ('', *store.PLATFORMS):
            b = push(store.LABELS[plat] if plat else 'All Socials', 'seg', callback=lambda _=False, p=plat: self.set_platform(p))
            self.platform_buttons[plat] = b; sr.addWidget(b)
        filters.addWidget(seg)
        self.account = self.combo('Account', [('All accounts', '')]); self.period = self.combo('Posted in', PERIODS, len(PERIODS) - 1)
        filters.addWidget(self.account); filters.addWidget(self.period)
        self.search = QLineEdit(); self.search.setProperty('social', True); self.search.setPlaceholderText('Search posts…'); self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName('Search posts'); self.search.setMinimumWidth(110); self.search.textChanged.connect(self.filters_changed); filters.addWidget(self.search, 1)
        root.addLayout(filters)

        self.notice = frame(notice='warning'); nr = QHBoxLayout(self.notice); nr.setContentsMargins(12, 7, 12, 7)
        self.notice_text = label('', size=11, wrap=True); nr.addWidget(self.notice_text, 1); self.notice.hide(); root.addWidget(self.notice)
        self.focus_bar = frame(notice='accent'); fr = QHBoxLayout(self.focus_bar); fr.setContentsMargins(12, 6, 8, 6); fr.setSpacing(8)
        self.focus_text = label('', size=11); fr.addWidget(self.focus_text, 1); fr.addWidget(push('Show All Posts', 'link', callback=lambda: self.show_only(None)))
        self.focus_bar.hide(); root.addWidget(self.focus_bar)

        page = QWidget(); page.setObjectName('flow'); col = QVBoxLayout(page); col.setContentsMargins(0, 0, 6, 0); col.setSpacing(12)
        self.tiles = QHBoxLayout(); self.tiles.setSpacing(10); col.addLayout(self.tiles)
        middle = QHBoxLayout(); middle.setSpacing(12); col.addLayout(middle)
        growth = frame(card=True); gl = QVBoxLayout(growth); gl.setContentsMargins(16, 12, 12, 10); gl.setSpacing(6)
        gh = QHBoxLayout(); self.growth_title = label('', name='strong', size=12); gh.addWidget(self.growth_title, 1)
        seg = frame(segbox=True); sr = QHBoxLayout(seg); sr.setContentsMargins(2, 2, 2, 2); sr.setSpacing(2); self.metric_buttons = {}
        for metric in stats.METRICS:
            b = push(NAMES[metric], 'seg', callback=lambda _=False, m=metric: self.set_metric(m)); self.metric_buttons[metric] = b; sr.addWidget(b)
        gh.addWidget(seg); gl.addLayout(gh); self.chart = GrowthChart(); gl.addWidget(self.chart, 1); middle.addWidget(growth, 3)
        side = QVBoxLayout(); side.setSpacing(12); middle.addLayout(side, 2)
        card = frame(card=True); cl = QVBoxLayout(card); cl.setContentsMargins(16, 12, 16, 12); cl.setSpacing(8)
        cl.addWidget(label('Views by Social', name='strong', size=12)); self.shares = QGridLayout(); self.shares.setHorizontalSpacing(8); self.shares.setVerticalSpacing(8)
        self.shares.setColumnStretch(2, 1); cl.addLayout(self.shares); side.addWidget(card)
        card = frame(card=True); cl = QVBoxLayout(card); cl.setContentsMargins(16, 12, 16, 10); cl.setSpacing(4)
        cl.addWidget(label('Best Days to Post', name='strong', size=12)); cl.addWidget(label('Average views per post, by the day it went up', muted=True, size=10))
        self.days = DayChart(); cl.addWidget(self.days); side.addWidget(card); side.addStretch(1)

        card = frame(card=True); cl = QVBoxLayout(card); cl.setContentsMargins(12, 10, 12, 10); cl.setSpacing(4)
        top = QHBoxLayout(); top.setContentsMargins(4, 0, 0, 0); self.list_title = label('', name='strong', size=12); top.addWidget(self.list_title, 1)
        top.addWidget(label('Sort by', muted=True, size=11)); self.sort = self.combo('Sort by', SORTS); top.addWidget(self.sort); cl.addLayout(top)
        self.list = QVBoxLayout(); self.list.setSpacing(4); cl.addLayout(self.list); col.addWidget(card); col.addStretch(1)
        self.area = scroller(page); root.addWidget(self.area, 1)
        controller.stats_changed.connect(self.changed_outside); controller.changed.connect(self.changed_outside)
        self.reload()

    def combo(self, name, options, index=0):
        box = SafeComboBox(); box.setAccessibleName(name); box.setToolTip(name)
        for text, value in options:
            box.addItem(text, value)
        box.setCurrentIndex(index)  # before connecting: the page is not built yet
        box.currentIndexChanged.connect(self.filters_changed); return box

    # ---- filters
    def set_platform(self, plat):
        self.platform = plat; self.only = None; self.limit = PAGE; self.fill_accounts(); self.render()

    def set_metric(self, metric):
        self.measure = metric; self.render()

    def filters_changed(self, *_):
        self.only = None; self.limit = PAGE; self.render()

    def show_only(self, post_id):
        self.only = None if post_id == self.only else post_id; self.render()
        if self.only is not None:
            self.area.verticalScrollBar().setValue(0)

    def fill_accounts(self):
        """Accounts that have posts here, also ones that are not linked any more."""
        current = self.account.currentData(); self.account.blockSignals(True); self.account.clear(); self.account.addItem('All accounts', '')
        seen = {}
        for r in self.rows:
            if not self.platform or r['platform'] == self.platform:
                seen.setdefault(f"{r['platform']}:{r['account_key'] or r['account_id']}", (r['account_name'] or 'Account') + ('' if self.platform else f" · {store.LABELS[r['platform']]}"))
        for key, name in sorted(seen.items(), key=lambda pair: pair[1].lower()):
            self.account.addItem(name, key)
        self.account.setCurrentIndex(max(0, self.account.findData(current))); self.account.blockSignals(False)

    def filtered(self) -> list[dict]:
        days = self.period.currentData(); since = time.time() - days * 86400 if days else 0; account = self.account.currentData(); words = self.search.text().lower().split()
        return [r for r in self.rows if (not self.platform or r['platform'] == self.platform) and r['posted_at'] >= since
                and (not account or account == f"{r['platform']}:{r['account_key'] or r['account_id']}")
                and all(w in f"{r['title']} {r['caption']}".lower() for w in words)]

    # ---- data
    def reload(self, *_):
        self.rows = stats.posts()
        if self.only is not None and not any(r['id'] == self.only for r in self.rows):
            self.only = None
        self.fill_accounts(); self.render()

    def changed_outside(self, *_):
        if self.isVisible():
            self.reload()

    def refresh_x(self):
        self.c.refresh_stats(['x'], force=True)

    def add_link(self):
        dialog = AddLinkDialog(self, self.c); dialog.added.connect(lambda _: self.c.refresh_stats(force=True)); dialog.exec()

    # ---- drawing
    def render(self):
        bar = self.area.verticalScrollBar(); scroll = bar.value()
        shown = self.filtered(); focus = next((r for r in shown if r['id'] == self.only), None); rows = [focus] if focus else shown
        self.render_head(); self.render_tiles(rows)
        self.focus_bar.setVisible(focus is not None); self.focus_text.setText(f"Showing one post: {focus['title']}" if focus else '')
        self.render_growth(rows); self.render_shares(shown); self.days.show_days(stats.weekdays(shown)); self.render_list(shown)
        bar.setValue(scroll); QTimer.singleShot(0, lambda: bar.setValue(scroll))

    def render_head(self):
        for plat, b in self.platform_buttons.items():
            restyle(b, active=plat == self.platform)
        for metric, b in self.metric_buttons.items():
            restyle(b, active=metric == self.measure)
        refreshed = float(stats.setting('refreshed', '0')); busy = self.c.reading_stats
        self.updated.setText('Posts made with Kinetic Cut · ' + ('reading new numbers…' if busy else f'updated {ago(refreshed)}' if refreshed else 'not updated yet'))
        self.refresh_button.setEnabled(not busy); self.refresh_button.setText('Refreshing…' if busy else 'Refresh')
        has_x = any(r['platform'] == 'x' for r in self.rows); cost = stats.x_cost(self.rows)
        self.x_button.setVisible(has_x); self.x_daily.setVisible(has_x); self.x_button.setEnabled(not busy); self.x_button.setText(f'Update X (about ${cost:.2f})' if cost >= .01 else 'Update X (under $0.01)' if cost else 'Update X')
        self.x_button.setToolTip('X charges your API credits about $0.005 for each post read. Reading the same post again on the same day is normally free.')
        self.notice.setVisible(bool(self.c.stats_errors)); self.notice_text.setText('\n'.join(self.c.stats_errors.values()))

    def render_tiles(self, rows):
        clear(self.tiles)
        for metric in stats.METRICS:
            self.tiles.addWidget(self.tile(NAMES[metric], compact(stats.total(rows, metric)), stats.gained(rows, metric)), 1)
        self.tiles.addWidget(self.tile('Engagement', percent(stats.engagement(rows)), None, 'Likes, comments and shares per 100 views'), 1)
        if self.only is None:
            fresh = sum(r['posted_at'] >= time.time() - 7 * 86400 for r in rows)
            self.tiles.addWidget(self.tile('Posts', str(len(rows)), None, 'Posts that match the filters', f'{fresh} in the last 7 days'), 1)

    def tile(self, name, value, gain, tip='', note=''):
        card = frame(card=True); col = QVBoxLayout(card); col.setContentsMargins(14, 10, 10, 10); col.setSpacing(1); card.setToolTip(tip)
        col.addWidget(label(name, muted=True, size=11)); number = label(value); number.setProperty('figure', True); col.addWidget(number)
        if gain is not None:
            note = f'{"+" if gain >= 0 else "−"}{compact(abs(gain))} in 24 hours'
        col.addWidget(label(note or ' ', tone='success' if gain and gain > 0 else '', muted=not (gain and gain > 0), size=10)); return card

    def render_growth(self, rows):
        self.growth_title.setText(f'{NAMES[self.measure]} Over Time'); moment = time.time()
        known = [r for r in rows if r[self.measure] is not None]; days = self.period.currentData()
        start = min((r['posted_at'] for r in known), default=moment)
        if days and self.only is None:
            start = max(start, moment - days * 86400)
        text = ('No posts here yet. Post a clip with Kinetic Cut and it shows up by itself.' if not rows else
                f'No {NAMES[self.measure].lower()} to show yet. ' + ('Press Update X to read them.' if all(r['platform'] == 'x' for r in rows) else 'Press Refresh to read them, or this social does not share them.'))
        self.chart.show_series(stats.series(known, self.measure, min(start, moment - 60), moment) if known else [], self.measure, text)

    def render_shares(self, rows):
        clear(self.shares); totals = {p: stats.total([r for r in rows if r['platform'] == p], 'views') for p in store.PLATFORMS}
        used = [p for p in store.PLATFORMS if any(r['platform'] == p for r in rows)]; best = max((totals[p] or 0 for p in used), default=0)
        for n, plat in enumerate(used):
            count = sum(r['platform'] == plat for r in rows)
            self.shares.addWidget(Glyph(plat, 16), n, 0); self.shares.addWidget(label(store.LABELS[plat], size=11), n, 1)
            bar = ShareBar((totals[plat] or 0) / best if best else 0); bar.setToolTip(f"{store.LABELS[plat]}: {compact(totals[plat])} views from {count} post{'s' if count != 1 else ''}")
            self.shares.addWidget(bar, n, 2); value = label(compact(totals[plat]), size=11, bold=True); value.setMinimumWidth(42)
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter); self.shares.addWidget(value, n, 3)
        if not used:
            self.shares.addWidget(label('Nothing posted yet', muted=True, size=11), 0, 0, 1, 4)

    def render_list(self, rows):
        clear(self.list); key = self.sort.currentData(); self.list_title.setText(f"Posts ({len(rows)})")
        rank = {'engagement': lambda r: stats.engagement([r]), 'gained': lambda r: stats.gained([r], 'views')}.get(key, lambda r: r[key])
        ranked = sorted(((rank(r), r) for r in rows), key=lambda pair: (pair[0] is not None, pair[0] or 0), reverse=True)
        if not rows:
            self.list.addWidget(label('No posts match these filters.' if self.rows else 'Your posts will be listed here.', muted=True, size=11)); return
        for _, r in ranked[:self.limit]:
            self.list.addWidget(self.row(r))
        if len(ranked) > self.limit:
            self.list.addWidget(push(f'Show {min(PAGE, len(ranked) - self.limit)} More', 'outline', callback=self.more), 0, Qt.AlignHCenter)

    def more(self):
        self.limit += PAGE; self.render()

    def row(self, r):
        from .timeline_manager import Thumb
        tile = ClickFrame(lambda i=r['id']: self.show_only(i)); tile.setProperty('tile', 'active' if r['id'] == self.only else 'idle')
        tile.setAccessibleName(f"{r['title']}, {store.LABELS[r['platform']]}, {compact(r['views'])} views"); tile.setToolTip('Click to see only this post')
        line = QHBoxLayout(tile); line.setContentsMargins(8, 6, 8, 6); line.setSpacing(10)
        thumb = Thumb(30, 53); thumb.load_still(r['video'], f"https://i.ytimg.com/vi/{r['post_key']}/hqdefault.jpg" if r['platform'] == 'youtube' else '',
                                              store.folder() / 'post-thumbs' / f"{r['id']}.jpg", self.ffmpeg); line.addWidget(thumb)
        text = QVBoxLayout(); text.setSpacing(2); name = label(r['title'], name='strong', size=12); name.setToolTip(r['caption'] or r['title'])
        name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred); text.addWidget(name)
        under = QHBoxLayout(); under.setSpacing(5); under.addWidget(Glyph(r['platform'], 13))
        state = 'Scheduled for ' + day_text(r['posted_at']) if r['posted_at'] > time.time() else day_text(r['posted_at'])
        under.addWidget(label(f"{r['account_name'] or store.LABELS[r['platform']]} · {state}", muted=True, size=10))
        if r['state'] == 'missing':
            note = label('Not found', tone='warning', size=10); note.setToolTip('The social no longer shows this post: deleted, private or still processing.'); under.addWidget(note)
        under.addStretch(1); text.addLayout(under); line.addLayout(text, 1)
        history = stats.series([r], 'views', r['posted_at'], time.time(), 24) if r['views'] is not None and r['posted_at'] < time.time() else []
        line.addWidget(Spark(history))
        for value, caption in (*((compact(r[m]), NAMES[m]) for m in stats.METRICS), (percent(stats.engagement([r])), 'Engaged')):
            cell = QVBoxLayout(); cell.setSpacing(0); number = label(value, size=12, bold=True); number.setAlignment(Qt.AlignRight); number.setFixedWidth(58)
            small = label(caption, muted=True, size=9); small.setAlignment(Qt.AlignRight); cell.addStretch(1); cell.addWidget(number); cell.addWidget(small); cell.addStretch(1); line.addLayout(cell)
        line.addWidget(push('', 'icon', 'external', '@text_sub', lambda _=False, u=r['url']: QDesktopServices.openUrl(QUrl(u)), 'Open the post in your browser', 13))
        line.addWidget(push('', 'icon', 'x', '@text_sub', lambda _=False, i=r['id'], t=r['title']: self.forget(i, t), 'Stop tracking this post', 12)); return tile

    def forget(self, post_id, title):
        from PySide6.QtWidgets import QMessageBox
        if QMessageBox.question(self, 'Stop tracking', f'Remove “{title[:80]}” and its saved numbers from Analytics? The post itself stays online.') == QMessageBox.Yes:
            stats.forget(post_id); self.reload()
