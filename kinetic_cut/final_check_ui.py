"""The Final Check window, its header button and its line on the Deliver page. The checks are in final_check."""
from __future__ import annotations

from PySide6.QtCore import QObject, QPoint, QRectF, Qt, QTimer, QSize
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QVBoxLayout, QWidget

from . import final_check as checks
from .config import save_settings
from .social_ui import ClickFrame, FlowLayout, SocialDialog, clear, frame, icon, label, push, restyle, scroller
from .theme_widgets import palette, set_ui_style
from .timeline_manager import clock

ICONS = {'missing': 'folder', 'black': 'film', 'tail': 'film', 'sync': 'volume', 'uncaptioned': 'message', 'curse_text': 'message', 'curse_heard': 'volume',
         'outside': 'message', 'buttons': 'grid', 'overlap': 'message', 'sliver': 'zap', 'hidden': 'eye', 'speed': 'clock'}
SUBJECT = {'sync': 'Sound sync', 'uncaptioned': 'Captions', 'curse_text': 'Curse words in text', 'curse_heard': 'Curse words you can hear', 'outside': 'Captions off the screen',
           'buttons': 'Captions under app buttons', 'overlap': 'Captions overlapping', 'speed': 'Speech speed'}      # Named without a verdict when not checked.
CHIPS = 8           # Moments shown before "more".
ROW_QSS = '''
QFrame#finalCheckRow { background:@bg_input; border:1px solid @border_subtle; border-radius:8px; }
QFrame#finalCheckRow:hover { background:@bg_hover; border:1px solid @line_strong; }
QFrame#finalCheckRow QLabel { background:transparent; color:@text_main; }
QFrame#finalCheckRow QLabel[quiet="true"] { color:@text_sub; }
'''


def things(count): return f"{count} thing{'' if count == 1 else 's'}"


class Ring(QWidget):
    """How many things are left, or a tick."""

    def __init__(self, size=52):
        super().__init__(); self.setFixedSize(size, size); self.count = 0; self.tone = 'success'

    def show_state(self, count, tone):
        self.count, self.tone = count, tone; self.setAccessibleName(f'{count} left' if count else 'All good'); self.update()

    def paintEvent(self, _):
        p = palette(); colour = QColor(p[self.tone]); painter = QPainter(self); painter.setRenderHint(QPainter.Antialiasing)
        box = QRectF(3, 3, self.width() - 6, self.height() - 6); soft = QColor(colour); soft.setAlphaF(.15)
        painter.setBrush(soft); painter.setPen(QPen(colour, 2.5)); painter.drawEllipse(box)
        if self.count:
            font = painter.font(); font.setPixelSize(20); font.setWeight(QFont.Bold); painter.setFont(font); painter.setPen(QColor(p['text_main'])); painter.drawText(box, Qt.AlignCenter, str(self.count))
        else:
            c, u = box.center(), self.width() / 52; painter.setPen(QPen(colour, 3.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPolyline([c + d * u for d in (QPoint(-9, 1), QPoint(-3, 7), QPoint(9, -6))])
        painter.end()


class FindingCard(QFrame):
    def __init__(self, dialog, finding):
        super().__init__(); self.setProperty('card', True); self.finding = finding; tone = 'danger' if finding.level == checks.FIX else 'warning'
        box = QVBoxLayout(self); box.setContentsMargins(12, 11, 12, 12); box.setSpacing(9)
        head = QHBoxLayout(); head.setSpacing(10); box.addLayout(head)
        badge = QLabel(); badge.setFixedSize(30, 30); badge.setAlignment(Qt.AlignCenter); badge.setProperty('pill', tone); badge.setPixmap(icon(ICONS[finding.key], '@' + tone).pixmap(15, 15)); head.addWidget(badge, 0, Qt.AlignTop)
        text = QVBoxLayout(); text.setSpacing(2); text.addWidget(label(finding.title, name='h2', wrap=True)); text.addWidget(label(finding.text, muted=True, size=11, wrap=True)); head.addLayout(text, 1)
        self.button = None
        if finding.action:
            self.button = push(finding.action, 'soft', callback=lambda: dialog.fix(finding)); head.addWidget(self.button, 0, Qt.AlignTop)
        more = push('', 'icon', 'dots', '@text_sub', tooltip='More', icon_size=14); more.setAccessibleName('More for ' + finding.row[2]); head.addWidget(more, 0, Qt.AlignTop)
        more.clicked.connect(lambda: dialog.more(finding, more))
        self.chips = []
        if len(finding.moments) == 1 and finding.key == 'uncaptioned' and not finding.moments[0].note: return      # The whole timeline: no time to go to.
        holder = QWidget(); holder.setObjectName('flow'); flow = FlowLayout(6); holder.setLayout(flow); box.addWidget(holder); self.chips = []
        wide = finding.key in dialog.expanded; shown = finding.moments if wide or len(finding.moments) <= CHIPS + 1 else finding.moments[:CHIPS]
        for moment in shown:
            note = moment.note if len(moment.note) <= 26 else moment.note[:25].rstrip() + '…'
            chip = push(clock(moment.at) + (f'  {note}' if note else ''), 'mini', callback=lambda _=False, m=moment: dialog.go(m), tooltip=f'Go to {clock(moment.at)}' + (f'\n{moment.note}' if note != moment.note else ''))
            flow.addWidget(chip); self.chips.append(chip)
        if len(shown) < len(finding.moments): flow.addWidget(push(f'{len(finding.moments) - len(shown)} more', 'link', callback=lambda: dialog.expand(finding.key)))


class FinalCheckDialog(SocialDialog):
    def __init__(self, control):
        super().__init__(control.w, 'Final Check', ' ', header_icon='shield', width=470); self.control = control; self.w = control.w; self.expanded = set()
        self.resize(470, 640); self.setMinimumSize(400, 360); self.body.setContentsMargins(0, 0, 0, 0); self.body.setSpacing(0)
        top = QWidget(); row = QHBoxLayout(top); row.setContentsMargins(20, 16, 20, 14); row.setSpacing(14); self.ring = Ring(); row.addWidget(self.ring)
        text = QVBoxLayout(); text.setSpacing(2); text.addStretch(1); self.verdict = label('', name='h1'); self.hint = label('', muted=True, size=12, wrap=True); text.addWidget(self.verdict); text.addWidget(self.hint); text.addStretch(1); row.addLayout(text, 1); self.body.addWidget(top)
        self.notice = frame(notice='success'); line = QHBoxLayout(self.notice); line.setContentsMargins(12, 6, 8, 6); self.notice_text = label('', size=12, wrap=True); line.addWidget(self.notice_text, 1)
        self.undo_button = push('Undo', 'link', callback=self.undo); line.addWidget(self.undo_button); line.addWidget(push('', 'icon', 'x', '@text_sub', lambda: self.notice_box.hide(), 'Dismiss', 12))
        self.notice_box = QWidget(); hold = QVBoxLayout(self.notice_box); hold.setContentsMargins(20, 0, 20, 10); hold.addWidget(self.notice); self.notice_box.hide(); self.body.addWidget(self.notice_box)
        inside = QWidget(); self.list = QVBoxLayout(inside); self.list.setContentsMargins(20, 3, 20, 16); self.list.setSpacing(10); self.area = scroller(inside); self.body.addWidget(self.area, 1); self.cards = []
        live = label('Updates while you edit', muted=True, size=11); self.footer.insertWidget(0, live)
        self.fix_button = push('Fix All', 'accent', 'sparkles', '@accent_text', self.fix_all, icon_size=13); self.footer.addWidget(self.fix_button)
        self.deliver_button = push('Go to Deliver', 'accent', 'send', '@accent_text', self.deliver, icon_size=13); self.footer.addWidget(self.deliver_button)

    # ---- what it shows
    def show_findings(self, findings):
        project = self.w.project; skipped = checks.unchecked(project); urgent = sum(f.level == checks.FIX for f in findings); look = len(findings) - urgent; empty = not project.timeline and not project.captions
        self.subtitle.setText(f'{project.timeline_name} · {clock(project.duration)}'); self.subtitle.show()
        self.ring.show_state(urgent or look, 'danger' if urgent else 'warning' if look else 'success')
        self.verdict.setText('Nothing to check yet' if empty else f'{things(urgent)} to fix' if urgent else f'{things(look)} worth a look' if look else 'Ready to export')
        self.hint.setText('Put a clip on the timeline first.' if empty else (f'And {look} more worth a look. ' if urgent and look else '') + ('Click a time to go there.' if any(m.note for f in findings for m in f.moments) else 'Have a look before you export.' if findings else 'Everything that applies to this timeline was checked.'))
        repairs = checks.automatic(findings); self.fix_button.setVisible(bool(repairs)); self.fix_button.setText(f'Fix All ({repairs})')
        self.fix_button.setToolTip('Censors text, lines up sound, separates captions, removes flashes and closes empty gaps.\nOne undo brings everything back.')
        self.deliver_button.setVisible(not findings and not empty and self.w.current_page == 0)
        bar = self.area.verticalScrollBar(); place = bar.value(); clear(self.list); self.cards = []
        for finding in findings: card = FindingCard(self, finding); self.cards.append(card); self.list.addWidget(card)
        off = self.control.off(); named = {f.key for f in findings}; passed = [row for row in checks.CHECKS if row[0] not in named and row[0] not in off and row[0] not in skipped]; open_ = [(row, skipped[row[0]]) for row in checks.CHECKS if row[0] in skipped and row[0] not in named and row[0] not in off]
        if passed and not empty: self.list.addWidget(self.passed(passed))
        if open_ and not empty: self.list.addWidget(self.not_checked(open_))
        if off:
            line = QWidget(); row = QHBoxLayout(line); row.setContentsMargins(2, 0, 0, 0); row.addWidget(label(f"{len(off)} check{'' if len(off) == 1 else 's'} turned off", muted=True, size=11)); row.addWidget(push('Turn back on', 'link', callback=lambda: self.control.set_off(()))); row.addStretch(1); self.list.addWidget(line)
        self.list.addStretch(1); QTimer.singleShot(0, lambda: bar.setValue(place))

    def not_checked(self, rows):
        """What could not be looked at, and why. Never a tick for something nobody checked."""
        box = frame(subtle=True); inside = QVBoxLayout(box); inside.setContentsMargins(12, 10, 12, 10); inside.setSpacing(7); inside.addWidget(label('Not checked', muted=True, size=11, bold=True))
        for row, why in rows:
            line = QHBoxLayout(); line.setSpacing(8); inside.addLayout(line); dash = label('–', muted=True, size=12); dash.setFixedWidth(16); dash.setAlignment(Qt.AlignCenter)
            line.addWidget(dash); line.addWidget(label(SUBJECT.get(row[0], row[2]), muted=True, size=12), 1); line.addWidget(label(why, muted=True, size=11))
        return box

    def passed(self, rows):
        box = frame(subtle=True); inside = QVBoxLayout(box); inside.setContentsMargins(12, 10, 12, 10); inside.setSpacing(7)
        inside.addWidget(label('Looks good', muted=True, size=11, bold=True))
        for start in range(0, len(rows), 2):
            line = QHBoxLayout(); line.setSpacing(8); inside.addLayout(line)
            for row in rows[start:start + 2]:
                tick = QLabel(); tick.setPixmap(icon('circle-check', '@success').pixmap(15, 15)); tick.setFixedWidth(16); line.addWidget(tick); line.addWidget(label(row[2], size=12), 1)
            if len(rows[start:start + 2]) == 1: line.addSpacing(24); line.addStretch(1)
        return box

    def expand(self, key): self.expanded.add(key); self.show_findings(self.control.findings)

    def more(self, finding, button):
        menu = QMenu(self); menu.addAction('Don’t check for this', lambda: self.control.set_off({*self.control.off(), finding.key})); menu.aboutToHide.connect(menu.deleteLater); menu.popup(button.mapToGlobal(QPoint(0, button.height())))

    def say(self, text, undo=True):
        restyle(self.notice, notice='success' if undo else 'warning'); self.notice_text.setText(text); self.undo_button.setVisible(undo); self.notice_box.show()

    # ---- what it does
    def editing(self):
        """The Edit page, where the timeline can be changed. Not while a video is being rendered."""
        if self.w.current_page:
            from .workspace import set_page
            set_page(self.w, 0)
        if self.w.current_page: self.say('Wait for the render to finish first.', undo=False)
        return self.w.current_page == 0

    def go(self, moment):
        if not self.editing(): return
        w = self.w; w.transport.pause(); w.seek(moment.at)
        if moment.caption and any(c.id == moment.caption for c in w.project.captions): w.timeline.select_captions({moment.caption}, moment.caption)
        elif w.project.item_by_id(moment.item): w.timeline.select_ids({moment.item}, moment.item)
        else: w.timeline.select_ids(set())

    def fix(self, finding):
        if not self.editing(): return
        self.control.refresh(); finding = next((f for f in self.control.findings if f.key == finding.key), None)      # It may have changed since it was drawn.
        if finding is None: return
        if finding.key == 'uncaptioned': self.w.generate_captions(); return
        if finding.key == 'buttons':
            zone = self.w.safe_zone; zone.setCurrentIndex(max(0, zone.findText('Safe zone: ' + finding.moments[0].data[0]))); self.go(finding.moments[0]); return
        if finding.key == 'curse_heard':
            moment = next(m for m in finding.moments if m.fixable); self.w.timeline.select_ids({moment.item}, moment.item); self.w.apply_effect('Cut curse words'); return
        self.change(lambda project: checks.fix(project, finding))

    def fix_all(self):
        if self.editing(): self.change(lambda project: checks.fix_all(project, self.control.off()))

    def change(self, edit):
        w = self.w; w.transport.pause(); w.flush_text_edit()
        try: count = edit(w.project)
        except ValueError as error: self.say(str(error), undo=False); return
        if not count: return
        w.timeline.select_ids({i for i in w.timeline.selected_ids if w.project.item_by_id(i)}); w.model_changed(); w.seek(min(w.project.playhead, w.project.duration))
        self.mark = w._history_index; self.say(f'Fixed {things(count)}.'); self.control.refresh()

    def undo(self):
        self.notice_box.hide()
        if self.editing() and self.w._history_index == getattr(self, 'mark', None): self.w.undo(); self.control.refresh()

    def deliver(self):
        from .workspace import set_page
        set_page(self.w, 1); self.close()


class FinalCheck(QObject):
    """Owns the window, the header button and the line on the Deliver page, and keeps them up to date."""

    def __init__(self, window):
        super().__init__(window); self.w = window; self.dialog = None; self.findings = []; self.known = self.waiting = None
        from .ui import button
        self.button = button('Final Check', self.open, quiet=True, tooltip='Look for black gaps, curse words, sound out of sync and more before you export · Ctrl+Shift+F'); self.button.setObjectName('finalCheckButton')
        self.button.setIcon(icon('shield')); self.button.setIconSize(QSize(18, 18)); self.button.setProperty('quiet', False); self.button.setProperty('headerButton', True)
        self.row = ClickFrame(self.open); self.row.setObjectName('finalCheckRow'); set_ui_style(self.row, ROW_QSS); line = QHBoxLayout(self.row); line.setContentsMargins(10, 7, 10, 7); line.setSpacing(9)
        self.row_mark = QLabel(); self.row_text = QLabel('Final Check'); self.row_more = QLabel('Open'); self.row_more.setProperty('quiet', True)
        line.addWidget(self.row_mark); line.addWidget(self.row_text, 1); line.addWidget(self.row_more); self.row.setCursor(Qt.PointingHandCursor); self.row.setToolTip('What Final Check found on this timeline')
        self.timer = QTimer(self); self.timer.setInterval(350); self.timer.timeout.connect(self.follow)

    def off(self): return tuple(k for k in self.w.settings.get('final_check_off', ()) if k in checks.KEYS)

    def set_off(self, keys):
        self.w.settings['final_check_off'] = [k for k in checks.KEYS if k in set(keys)]; save_settings(self.w.settings); self.refresh()

    def stamp(self):
        project = self.w.project; return id(project), project.active_timeline_id, project.__dict__.get('_edit_revision', 0), len(project.timeline), len(project.captions), repr(project.track_states), project.settings.width, project.settings.height

    def watched(self): return self.w.current_page == 1 or bool(self.dialog and self.dialog.isVisible())

    def follow(self):
        """Look again once an edit has settled. Nothing runs while neither the window nor the Deliver page is open."""
        if not self.watched(): self.timer.stop(); return
        now = self.stamp()
        if now == self.known: return
        if now == self.waiting: self.refresh()
        self.waiting = now

    def refresh(self):
        self.known = self.stamp(); self.findings = checks.run(self.w.project, self.off()); self.show_row()
        if self.dialog: self.dialog.show_findings(self.findings)

    def show_row(self):
        urgent = sum(f.level == checks.FIX for f in self.findings); count = len(self.findings); tone = 'danger' if urgent else 'warning' if count else 'success'
        self.row_mark.setPixmap(icon('alert' if count else 'circle-check', '@' + tone).pixmap(16, 16))
        self.row_text.setText(f'Final Check: {things(urgent)} to fix' if urgent else f'Final Check: {things(count)} worth a look' if count else 'Final Check: ready to export')

    def page_changed(self):
        if self.w.current_page == 1: self.refresh(); self.timer.start()

    def theme_changed(self):
        self.show_row()
        if self.dialog:         # Its icons are pictures in the old colours, so it is made again.
            old, self.dialog = self.dialog, None; seen, place = old.isVisible(), old.geometry(); old.close(); old.deleteLater()
            if seen: self.open().setGeometry(place)

    def open(self):
        first = self.dialog is None
        if first: self.dialog = FinalCheckDialog(self)
        self.refresh(); self.timer.start()
        if first:       # Over the media pool, so the viewer and the timeline stay in sight.
            corner = self.w.left_stack.mapToGlobal(QPoint(12, 12)); room = self.w.screen().availableGeometry(); self.dialog.resize(470, max(440, min(680, self.w.left_stack.height() - 24)))   # Over the media only: viewer and timeline stay in sight.
            self.dialog.move(max(room.left(), min(corner.x(), room.right() - 480)), max(room.top(), min(corner.y(), room.bottom() - self.dialog.height() - 40)))
        self.dialog.show(); self.dialog.raise_(); self.dialog.activateWindow(); return self.dialog
