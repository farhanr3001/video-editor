"""Find Anything (Ctrl+F): one box for spoken words, clips, media, Power Bins, timelines, effects, tools and times.

It only ever goes to what was found and shows it. It never adds an effect, runs a tool or changes the project.

The word index is made from the captions when the box opens, so nothing is kept up to date while editing.
"""
from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Callable

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QDialog, QFrame, QHBoxLayout, QLabel, QLayout, QLineEdit, QListWidget, QListWidgetItem, QStyle, QStyledItemDelegate, QTreeWidgetItemIterator, QVBoxLayout, QWidget

from .icons import lucide_icon
from .theme_widgets import palette, set_ui_style
from .timeline_manager import clock

SAID, TOOLS, TIMELINES, CLIPS, MEDIA, BINS, EFFECTS = 'Said in the video', 'Tools', 'Timelines', 'On the timeline', 'Media Pool', 'Power Bins', 'Effects'
LIMITS = {SAID: 7, TOOLS: 5, TIMELINES: 5, CLIPS: 5, MEDIA: 5, BINS: 7, EFFECTS: 5}
MOST = 200                                  # Said lines listed after "Show all".
# Other words people use for a tool. Names come from the menus and buttons themselves.
ALIASES = {'Remove Silence': 'dead space air pauses quiet jump cut', 'Generate captions': 'subtitles transcribe text words', 'Final Check': 'mistakes errors review export problems',
           'Delete': 'remove clip close gap ripple', 'Delete, Leave Gap': 'remove clip empty space lift', 'Delete gaps': 'close empty space black', 'Split Clip': 'cut blade razor',
           'Export': 'render save video mp4 deliver', 'Save project': 'keep', 'UI Themes': 'colours dark light obsidian ableton look', 'Download Media': 'youtube twitch kick video link url',
           'Generate TTS Dialogue': 'voice speech text to speech talk', 'Apply vertical layout': 'shorts tiktok 9:16 webcam', 'Settings': 'preferences shortcuts keyboard keys', 'Restore saved version': 'backup old history undo',
           'Cache Manager': 'space disk storage clean', 'Paste Attributes': 'copy effects look', 'Socials Linking': 'post upload tiktok youtube instagram account', 'Undo': 'back', 'Import Media': 'add file video open'}
START = ('Final Check', 'Generate captions', 'Remove Silence', 'Delete gaps', 'Export')
QSS = '''
QFrame#findBox { background:@bg_panel; border:1px solid @line_strong; border-radius:14px; }
QLineEdit#findInput { background:transparent; border:none; color:@text_main; font-size:17px; padding:0; selection-background-color:@accent; }
QFrame#findRule { background:@border_subtle; border:none; min-height:1px; max-height:1px; }
QListWidget { background:transparent; border:none; outline:none; }
QLabel { background:transparent; color:@text_sub; font-size:11px; }
'''


@dataclass
class Row:
    kind: str
    title: str
    note: str = ''
    icon: str = 'wand-sparkles'
    run: Callable | None = None
    key: str = ''                           # Shortcut, or the time.
    marks: tuple = ()                       # (start, end) parts of the title that matched.
    stays: bool = False                     # Running it keeps the box open.


@dataclass
class Speech:
    """Every caption word of one timeline as one line of text, so a phrase is found across captions."""
    timeline: str
    name: str
    text: str = ''
    starts: list = field(default_factory=list)
    words: list = field(default_factory=list)   # (time, caption id, the word as written)


def plain(text): return re.sub(r"[^\w\s'*]", '', str(text).replace('’', "'")).casefold()


def speech(identifier, name, captions):
    from .caption_words import timings
    result = Speech(identifier, name); parts = []; size = 0
    for caption in sorted(captions, key=lambda c: c.start):
        for word, (start, _) in zip(caption.text.split(), timings(caption)):
            clean = plain(word).strip()
            if not clean: continue
            result.starts.append(size); result.words.append((start, caption.id, word)); parts.append(clean); size += len(clean) + 1
    result.text = ' '.join(parts); return result


def index(project):
    result = []
    for row in project.timeline_choices():
        if row['id'] == project.active_timeline_id: captions = project.captions
        else:
            data = next(r for r in project.other_timelines if r['id'] == row['id'])['data']
            captions = [SimpleNamespace(id=c['id'], text=c.get('text', ''), start=float(c['start']), end=float(c['end']), word_timings=c.get('word_timings') or []) for c in data.get('captions') or []]
        if captions: result.append(speech(row['id'], row['name'], captions))
    return result


def said(lines, query):
    """(speech, first word, last word) of every place the phrase is said. The last word may be half typed."""
    wanted = ' '.join(plain(query).split()); result = []
    if len(wanted) < 2: return result
    for line in lines:
        at = line.text.find(wanted)
        while at >= 0:
            if at == 0 or line.text[at - 1] == ' ': result.append((line, bisect_right(line.starts, at) - 1, bisect_right(line.starts, at + len(wanted) - 1) - 1))
            at = line.text.find(wanted, at + 1)
    return result


def quote(line, first, last, before=4, after=9):
    """The words around a match, and where the match is in them."""
    left, right = max(0, first - before), min(len(line.words), last + 1 + after); lead = ('… ' if left else '') + ''.join(w[2] + ' ' for w in line.words[left:first]); hit = ' '.join(w[2] for w in line.words[first:last + 1])
    return lead + hit + ''.join(' ' + w[2] for w in line.words[last + 1:right]) + (' …' if right < len(line.words) else ''), ((len(lead), len(lead) + len(hit)),)


def match(query, name, extra='', inside=False):
    """How well a name fits, 0 for not at all, and the matching parts. Every typed word must start a word;
    with inside it may also be in the middle of one, for file names like VineBoom2."""
    wanted = query.casefold().split(); lower = name.casefold(); marks = []; points = 0
    if not wanted: return 0, ()
    for word in wanted:
        found = re.search(r'(?<![^\W_])' + re.escape(word), lower)
        if found: marks.append(found.span()); points += 3 if found.start() == 0 else 2
        elif inside and word in lower: at = lower.find(word); marks.append((at, at + len(word))); points += 1
        elif re.search(r'(?<![^\W_])' + re.escape(word), extra.casefold()): points += .5
        else: return 0, ()
    return points / len(wanted) + (2 if lower == query.casefold().strip() else 0), tuple(marks)


def seconds(text):
    """1:24, 01:02:03 or 84s as seconds."""
    if found := re.fullmatch(r'\s*(?:(\d+):)?(\d{1,3}):(\d{2}(?:\.\d+)?)\s*', text): return int(found[1] or 0) * 3600 + int(found[2]) * 60 + float(found[3])
    if found := re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*s(?:ec(?:onds)?)?\s*', text): return float(found[1])
    return None


class Rows(QStyledItemDelegate):
    def sizeHint(self, option, index_):
        return QSize(100, 28 if index_.data(Qt.UserRole) is None else 46)

    def paint(self, painter, option, index_):
        p = palette(); row = index_.data(Qt.UserRole); box = QRectF(option.rect); painter.save(); painter.setRenderHint(QPainter.Antialiasing); font = QFont(option.font)
        if row is None:
            font.setPixelSize(11); font.setWeight(QFont.DemiBold); painter.setFont(font); painter.setPen(QColor(p['text_sub'])); painter.drawText(box.adjusted(14, 4, -14, 0), Qt.AlignLeft | Qt.AlignVCenter, index_.data()); painter.restore(); return
        chosen = bool(option.state & QStyle.State_Selected)
        if chosen: painter.setPen(Qt.NoPen); painter.setBrush(QColor(p['bg_hover'])); painter.drawRoundedRect(box.adjusted(6, 1, -6, -1), 9, 9)
        tile = QRectF(box.left() + 14, box.center().y() - 14, 28, 28); painter.setPen(QPen(QColor(p['border_subtle']), 1)); painter.setBrush(QColor(p['bg_input'])); painter.drawRoundedRect(tile, 7, 7)
        lucide_icon(row.icon, '@accent_ink' if chosen else '@icon_color', 16).paint(painter, QRect(round(tile.left() + 6), round(tile.top() + 6), 16, 16))
        right = box.right() - 16; font.setPixelSize(11); painter.setFont(font)
        if row.key:
            width = QFontMetrics(font).horizontalAdvance(row.key) + 14; cap = QRectF(right - width, box.center().y() - 10, width, 20); painter.setPen(QPen(QColor(p['border_subtle']), 1)); painter.setBrush(QColor(p['bg_input'])); painter.drawRoundedRect(cap, 5, 5)
            painter.setPen(QColor(p['text_sub'])); painter.drawText(cap, Qt.AlignCenter, row.key); right = cap.left() - 10
        x = tile.right() + 11; width = right - x
        if row.note: painter.setPen(QColor(p['text_sub'])); painter.drawText(QRectF(x, box.center().y() + 1, width, 16), Qt.AlignLeft | Qt.AlignVCenter, QFontMetrics(font).elidedText(row.note, Qt.ElideRight, int(width)))
        font.setPixelSize(13); font.setWeight(QFont.Medium); bold = QFont(font); bold.setWeight(QFont.Bold); y = box.center().y() - (17 if row.note else 10); cursor = 0; pieces = []
        for start, end in sorted(row.marks): pieces += [(row.title[cursor:start], False), (row.title[start:end], True)]; cursor = max(cursor, end)
        pieces.append((row.title[cursor:], False)); stop = x + width
        for text, hit in pieces:
            if not text or x >= stop - 8: continue
            metrics = QFontMetrics(bold if hit else font); drawn = metrics.elidedText(text, Qt.ElideRight, int(stop - x)) if metrics.horizontalAdvance(text) > stop - x else text
            painter.setFont(bold if hit else font); painter.setPen(QColor(p['accent_ink' if hit else 'text_main'])); painter.drawText(QRectF(x, y, stop - x + 4, 20), Qt.AlignLeft | Qt.AlignVCenter, drawn)
            x += metrics.horizontalAdvance(text)
        painter.restore()


class QuickFind(QDialog):
    def __init__(self, window):
        super().__init__(window, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint); self.w = window; self.wide = set()
        self.setAttribute(Qt.WA_TranslucentBackground); self.setAccessibleName('Find Anything'); set_ui_style(self, QSS)
        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0); outer.setSizeConstraint(QLayout.SetFixedSize); box = QFrame(); box.setObjectName('findBox'); box.setFixedWidth(max(360, min(640, window.width() - 40))); outer.addWidget(box); inside = QVBoxLayout(box); inside.setContentsMargins(0, 0, 0, 0); inside.setSpacing(0)
        top = QHBoxLayout(); top.setContentsMargins(18, 14, 18, 13); top.setSpacing(12); inside.addLayout(top); glass = QLabel(); glass.setPixmap(lucide_icon('search', '@text_sub', 18).pixmap(18, 18)); top.addWidget(glass)
        self.input = QLineEdit(); self.input.setObjectName('findInput'); self.input.setPlaceholderText('Find words, clips, media, Power Bin items, effects or tools'); self.input.setAccessibleName('Find'); self.input.installEventFilter(self); self.input.textChanged.connect(self.typed); top.addWidget(self.input, 1)
        self.rule = QFrame(); self.rule.setObjectName('findRule'); inside.addWidget(self.rule)
        self.list = QListWidget(); self.list.setItemDelegate(Rows(self.list)); self.list.setMouseTracking(True); self.list.setFocusPolicy(Qt.NoFocus); self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.itemEntered.connect(lambda item: self.list.setCurrentItem(item) if item.data(Qt.UserRole) else None); self.list.itemClicked.connect(self.choose); inside.addWidget(self.list, 1)
        self.empty = QLabel('Nothing found. Spoken words are found once a timeline has captions.'); self.empty.setAlignment(Qt.AlignCenter); self.empty.setMinimumHeight(80); inside.addWidget(self.empty)
        foot = QFrame(); foot.setObjectName('findRule'); inside.addWidget(foot); hints = QHBoxLayout(); hints.setContentsMargins(18, 8, 18, 9); inside.addLayout(hints); hints.addWidget(QLabel('↑ ↓  choose     Enter  show me     Esc  close')); hints.addStretch(1); self.count = QLabel(); hints.addWidget(self.count)
        self.lines = index(window.project); self.tools = self.gather_tools(); self.clips = self.gather_clips(); self.stored = self.gather_media(); self.typed('')

    # ---- what can be found
    def gather_tools(self):
        """Names, shortcuts and places straight from the menus, so a new menu entry is found without any work here."""
        from .effects_library import GROUPS
        w = self.w; rows = {}; icons = {'Final Check': 'check', 'Export': 'download', 'Undo': 'rotate-ccw', 'Redo': 'rotate-cw', 'Save project': 'save', 'Generate captions': 'captions', 'Remove Silence': 'audio-waveform', 'Delete gaps': 'fold-horizontal', 'Split Clip': 'razor',
                                        'Import Media': 'folder-open', 'Download Media': 'download', 'UI Themes': 'palette', 'Generate TTS Dialogue': 'mic', 'Settings': 'sliders-horizontal', 'Delete': 'trash-2', 'Delete, Leave Gap': 'trash-2'}
        def add(name, run, key='', where=''):
            name = re.sub(r'\s*\(.*\)$', '', name.replace('&', '').rstrip('…').strip())
            if not name or name in rows: return
            if name in GROUPS: where, run = GROUPS[name], lambda: self.effect(name)
            rows[name] = Row(TOOLS, name, where, icons.get(name, 'wand-sparkles'), run or (lambda: self.point_out(name, key)), key)
        def walk(menu, where):
            for action in menu.actions():
                if action.menu():
                    if action.menu() is not getattr(w, 'recent_menu', None): walk(action.menu(), where or action.text().replace('&', '') + ' menu')
                elif action.text() and not action.isSeparator() and action.text() != 'Find Anything…': add(action.text(), lambda m=menu, a=action: self.in_menu(m, a), action.shortcut().toString(), where)
        walk(w.menuBar(), '')
        for action in w.actions():
            if action.text(): add(action.text(), self.deliver if action.text() == 'Export' else None, action.shortcut().toString())
        for control in (w.timeline_manager_button, w.auto_layout_tool, w.crop_tool, w.fullscreen_timeline, w.socials.button, w.assistant_button):
            name = control.accessibleName() or control.text() or control.toolTip(); add(re.split(r' · |: ', name)[0], lambda c=control: self.ring(c))
        return list(rows.values())

    def gather_clips(self):
        project = self.w.project; names = {m.id: m.name for m in project.media}; rows = {}
        for row in project.timeline_choices():
            here = row['id'] == project.active_timeline_id; items = project.timeline if here else next(r for r in project.other_timelines if r['id'] == row['id'])['data'].get('timeline', [])
            for item in items:
                read = (lambda key, i=item: getattr(i, key, None)) if here else item.get
                title = (read('title_text') or '').replace('\n', ' ').strip() if read('role') == 'title' else names.get(read('media_id'), '')
                if not title: continue
                found = rows.setdefault((title, row['id']), [read('start'), read('id'), 0, row['name'], read('role') == 'title', read('track') in project.audio_tracks]); found[2] += 1
                if read('start') < found[0]: found[0], found[1] = read('start'), read('id')
        return [(title, timeline, *found) for (title, timeline), found in rows.items()]

    def gather_media(self):
        """(kind, name, place, folder, id, icon, length) of everything in the Power Bins and the Media Pool."""
        panel = self.w.media_panel; power = panel.power.data; result = []
        def icon(kind): return {'audio': 'music-2', 'image': 'image-plus', 'video': 'play', 'title': 'captions', 'caption': 'captions'}.get(kind, 'layers')
        def place(folder): return folder.removeprefix('Master/').replace('/', ' › ')
        for folder in power['folders']:
            if folder != 'Master': result.append((BINS, folder.rsplit('/', 1)[-1], 'Folder · ' + place(folder), folder, '', 'folder', 0))
        for entry in power['media']:
            media = entry['media']; result.append((BINS, media.get('name') or '', place(entry['folder']), entry['folder'], media['id'], icon(media.get('kind')), media.get('duration') or 0))
        for media in self.w.project.media:
            if not media.timeline_preset and not media.pool_hidden: result.append((MEDIA, media.name, 'In this project', 'project', media.id, icon(media.kind), media.duration or 0))
        for key, folder in panel.watch_folders.folders.items():
            result += [(MEDIA, m.name, 'Watched folder · ' + re.split(r'[\\/]', folder.path.rstrip('\\/'))[-1], key, m.id, icon(m.kind), m.duration or 0) for m in folder.media()]
        return result

    def results(self, query):
        w = self.w; found = {}
        if not query.strip():
            tools = {r.title: r for r in self.tools}; found[TOOLS] = [tools[n] for n in START if n in tools]
            found[TIMELINES] = [self.timeline_row(r) for r in w.project.timeline_choices() if r['id'] != w.project.active_timeline_id][:LIMITS[TIMELINES]]; return found
        if (at := seconds(query)) is not None: found['Go to'] = [Row('Go to', 'Go to ' + clock(at), 'On this timeline', 'timer', lambda: self.go('', at))]
        def best(rows): return [r for _, r in sorted(rows, key=lambda pair: -pair[0])]
        ranked = []
        for tool in self.tools:
            score, marks = match(query, tool.title, ALIASES.get(tool.title, ''))
            if score: ranked.append((score, Row(TOOLS, tool.title, tool.note, tool.icon, tool.run, tool.key, marks)))
        found[TOOLS] = best(ranked); ranked = []
        for row in w.project.timeline_choices():
            score, marks = match(query, row['name'])
            if score: ranked.append((score, self.timeline_row(row, marks)))
        found[TIMELINES] = best(ranked)
        found[SAID] = [Row(SAID, text, line.name if line.timeline != w.project.active_timeline_id else 'This timeline', 'message-square', lambda l=line, a=first: self.go(l.timeline, l.words[a][0], caption=l.words[a][1]), clock(line.words[first][0]), marks)
                       for line, first, last in said(self.lines, query)[:MOST] for text, marks in [quote(line, first, last)]]; ranked = []
        for title, timeline, start, identifier, times, name, words, sound in self.clips:
            score, marks = match(query, title)
            if score: ranked.append((score, Row(CLIPS, title, ('This timeline' if timeline == w.project.active_timeline_id else name) + (f' · used {times} times' if times > 1 else ''), 'captions' if words else 'music-2' if sound else 'play', lambda t=timeline, s=start, i=identifier: self.go(t, s, item=i), clock(start), marks)))
        clips = best(ranked); ranked = {MEDIA: [], BINS: []}
        for kind, name, note, folder, identifier, picture, length in self.stored:
            score, marks = match(query, name, note if identifier else '', inside=True)
            if score: ranked[kind].append((score, Row(kind, name, note, picture, lambda f=folder, i=identifier: self.reveal(f, i), clock(length) if length >= 1 else '', marks)))
        found[MEDIA], found[CLIPS], found[BINS] = best(ranked[MEDIA]), clips, best(ranked[BINS]); ranked = []
        from .effects_library import ALL_NAMES, GROUPS
        known = {r.title for r in found[TOOLS]}
        for name in ALL_NAMES:
            score, marks = match(query, name)
            if score and name not in known: ranked.append((score, Row(EFFECTS, name, GROUPS[name], 'sparkles', lambda n=name: self.effect(n), '', marks)))
        found[EFFECTS] = best(ranked); return found

    def timeline_row(self, row, marks=()):
        from .project_timelines import summary
        info = summary(self.w.project, row['id']); return Row(TIMELINES, row['name'], ('Open now' if info['active'] else f"{info['clips']} clip{'' if info['clips'] == 1 else 's'}"), 'layers', lambda: self.go(row['id'], None), clock(info['duration']), marks)

    # ---- the list
    def typed(self, query):
        self.wide = self.wide if query == getattr(self, 'query', None) else set(); self.query = query; self.list.clear(); total = 0
        for kind, rows in self.results(query).items():
            limit = len(rows) if kind in self.wide else LIMITS.get(kind, 5)
            if not rows: continue
            total += len(rows); head = QListWidgetItem('Try one of these' if not query.strip() and kind == TOOLS else kind); head.setFlags(Qt.NoItemFlags); self.list.addItem(head)
            shown = rows[:limit]
            if len(rows) > limit and query.strip(): shown = [*shown, Row(kind, f'Show all {len(rows)}', '', 'chevron-down', lambda k=kind: self.widen(k), stays=True)]
            for row in shown: item = QListWidgetItem(row.title); item.setData(Qt.UserRole, row); item.setData(Qt.AccessibleTextRole, f'{row.title}, {row.note}'); self.list.addItem(item)
        self.empty.setVisible(not total); self.list.setVisible(bool(total)); self.count.setText(f"{total} result{'' if total == 1 else 's'}" if query.strip() and total else ''); self.list.setCurrentRow(1 if total else -1); self.fit()

    def fit(self):
        height = sum(self.list.sizeHintForRow(r) for r in range(self.list.count())); room = min(520, max(240, self.w.height() - 260)); self.list.setFixedHeight(min(height + 10, room)); self.layout().activate(); self.adjustSize()

    def widen(self, kind): place = self.list.currentRow(); self.wide = {*self.wide, kind}; self.typed(self.query); self.list.setCurrentRow(min(place, self.list.count() - 1))

    def step(self, by):
        row = self.list.currentRow(); size = self.list.count()
        for _ in range(size):
            row = (row + by) % size
            if self.list.item(row).data(Qt.UserRole): self.list.setCurrentRow(row); self.list.scrollToItem(self.list.item(row)); return

    def eventFilter(self, watched, event):
        if event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Down, Qt.Key_Up, Qt.Key_Return, Qt.Key_Enter):
            if event.key() in (Qt.Key_Down, Qt.Key_Up): self.step(1 if event.key() == Qt.Key_Down else -1)
            elif self.list.currentItem(): self.choose(self.list.currentItem())
            return True
        return super().eventFilter(watched, event)

    def choose(self, item):
        row = item.data(Qt.UserRole)
        if row is None: return
        if row.stays: row.run(); return
        self.close(); row.run()

    # ---- going there
    def edit_page(self):
        if self.w.current_page:
            from .workspace import set_page
            set_page(self.w, 0)
        return self.w.current_page == 0

    def go(self, timeline, at, item='', caption=''):
        w = self.w
        if not self.edit_page(): return
        if timeline and timeline != w.project.active_timeline_id:
            try: w.timeline_sessions.switch(timeline)
            except ValueError as error: w.statusBar().showMessage(str(error), 6000); return
        if at is None: return
        w.transport.pause(); w.seek(min(at, w.project.duration))
        if caption: w.timeline.select_captions({caption}, caption)
        elif item: w.timeline.select_ids({item}, item)

    def reveal(self, folder, identifier):
        """Open the bin with the item selected, ready to play, double-click or drag to the timeline."""
        w = self.w
        if not self.library('Media'): return
        panel = w.media_panel; panel.search.blockSignals(True); panel.search.clear(); panel.search.blockSignals(False); panel.search.hide()
        panel.folder = folder; panel.refresh()
        for tree in (panel.tree, panel.project_tree):
            tree.clearSelection(); nodes = QTreeWidgetItemIterator(tree)
            while node := nodes.value():
                if node.data(0, Qt.UserRole) == folder: tree.setCurrentItem(node); tree.scrollToItem(node)
                nodes += 1
        grid = panel.grid; grid.setFocus()
        for row in range(grid.count()):
            if identifier and grid.item(row).data(Qt.UserRole) == identifier: grid.setCurrentRow(row); grid.scrollToItem(grid.item(row), grid.ScrollHint.PositionAtCenter); return

    def library(self, tab):
        """The left panel showing Media or Effects, False when the page can't be left now."""
        w = self.w
        if not self.edit_page(): return False
        if w.timeline_workspace.active: w.timeline_workspace.toggle(False)
        w.left_panels.select(tab); return True

    def effect(self, name):
        if not self.library('Effects'): return
        self.w.effects_panel.show_effect(name)

    def deliver(self):
        from .workspace import set_page
        set_page(self.w, 1)

    def in_menu(self, menu, action):
        """Open the menu with the entry highlighted. Choosing it is left to the user."""
        if not self.edit_page(): return
        w = self.w
        def show():
            bar = w.menuBar(); menu.popup(bar.mapToGlobal(bar.actionGeometry(menu.menuAction()).bottomLeft())); menu.setActiveAction(action)
        QTimer.singleShot(60, w, show)              # Once this box is gone: closing it takes any open menu with it.

    def point_out(self, name, key):
        """A ring around the tool's button, or its shortcut when it has none."""
        w = self.w
        if not self.edit_page(): return
        if w.timeline_workspace.active: w.timeline_workspace.toggle(False)
        def called(button): return {re.split(r' · |: ', part)[0].rstrip('…').strip().casefold() for part in (button.accessibleName(), button.text(), button.toolTip()) if part}
        for button in w.findChildren(QAbstractButton):
            if name.casefold() in called(button) and button.window() is w:
                if w.media_panel.isAncestorOf(button): w.left_panels.select('Media')
                if button.isVisible(): self.ring(button); return
        w.statusBar().showMessage(f'{name} has no button. Its shortcut is {key}, which you can change in Settings.' if key else f'{name} has no button. Give it a shortcut in Settings.', 8000)

    def ring(self, control):
        if self.edit_page(): Ring(control)


class Ring(QWidget):
    """Two slow blinks around a control, to show where it is. Clicks go through it."""
    def __init__(self, control):
        top = control.window(); super().__init__(top); self.setAttribute(Qt.WA_TransparentForMouseEvents); self.setAttribute(Qt.WA_DeleteOnClose); self.setObjectName('findRing')
        self.setGeometry(QRect(control.mapTo(top, QPoint(0, 0)), control.size()).adjusted(-4, -4, 4, 4)); self.left = 6; self.timer = QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(450); self.show(); self.raise_()

    def tick(self):
        self.left -= 1; self.setVisible(self.left % 2 == 0)
        if self.left <= 0: self.close()

    def paintEvent(self, event):
        painter = QPainter(self); painter.setRenderHint(QPainter.Antialiasing); painter.setPen(QPen(QColor(palette()['accent']), 2.5)); painter.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 8, 8)


def open_find(window):
    box = QuickFind(window); box.setAttribute(Qt.WA_DeleteOnClose); window.quick_find = box
    box.destroyed.connect(lambda *_: setattr(window, 'quick_find', None) if getattr(window, 'quick_find', None) is box else None)
    corner = window.mapToGlobal(QPoint((window.width() - box.width()) // 2, max(60, window.height() // 9))); box.move(corner); box.show(); box.input.setFocus(); return box
