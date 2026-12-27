"""The AI Assistant window: which AI apps can use Kinetic Cut, and one click to set each of them up.

Whether an app is set up is read from that app's own settings file. "Connected" is only shown after the app
has really spoken to the editor. The connection itself is in assistant.py.
"""
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QByteArray, QPoint, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QCheckBox, QFrame, QHBoxLayout, QLabel, QMenu, QPlainTextEdit, QVBoxLayout, QWidget

from . import assistant
from .ai_logos import LOGOS
from .social_ui import SocialDialog, frame, icon, label, push, restyle, scroller
from .theme_widgets import palette

READY, OTHER, NONE, BROKEN = 'ready', 'other', 'none', 'broken'


@dataclass
class App:
    key: str
    name: str
    about: str
    after: str                              # What to do once it has been set up.
    files: Callable                         # Its settings files.
    wanted: Callable                        # What our entry in them must be.
    here: Callable                          # Folders that show it is installed.
    connect: str                            # The dialog's method.
    copies: tuple = ()                      # (menu text, dialog method)


def home(*parts): return Path.home().joinpath(*parts)
def codex_file(): return Path(os.environ.get('CODEX_HOME', str(home('.codex')))) / 'config.toml'
def code_file(): return Path(os.environ['CLAUDE_CONFIG_DIR']) / '.claude.json' if os.environ.get('CLAUDE_CONFIG_DIR') else home('.claude.json')


APPS = (
    App('claude', 'Claude', 'The Claude app, with its chats and Code tab', 'Quit Claude fully, also from the tray by the clock, and open it again.',
        lambda: [assistant.claude_path(), code_file()], assistant.claude_config, lambda: [assistant.claude_path().parent, code_file()], 'install_claude',
        (('Copy settings (JSON)', 'copy_claude'), ('Copy command for Claude Code in a terminal', 'copy_claude_code'))),
    App('codex', 'ChatGPT / Codex', 'OpenAI’s coding app', 'Restart Codex, or reload its MCP servers.',
        lambda: [codex_file()], lambda: None, lambda: [codex_file().parent], 'install', (('Copy settings (TOML)', 'copy_config'),)),
    App('antigravity', 'Antigravity', 'Google’s coding app', 'Restart Antigravity, or reload its MCP servers.',
        lambda: [home('.gemini', 'config', 'mcp_config.json'), home('.gemini', 'antigravity-ide', 'mcp_config.json')], assistant.antigravity_config,
        lambda: [home('.gemini', 'antigravity'), home('.gemini', 'antigravity-ide')], 'install_antigravity', (('Copy settings (JSON)', 'copy_antigravity'),)),
)
OTHERS = (('cursor', 'Cursor'), ('windsurf', 'Windsurf'), ('copilot', 'GitHub Copilot in VS Code'), ('gemini', 'Gemini CLI'))
_read = {}


def which(name):
    """The app a client name belongs to, '' when it is none of these. The Claude app, its Code tab and Claude Code are one Claude."""
    name = name.casefold()
    if 'codex' in name: return 'codex'
    if 'antigravity' in name: return 'antigravity'
    if 'claude' in name: return 'claude'
    return ''


def text_of(path):
    """A settings file, read again only after it changed."""
    try: stamp = path.stat().st_mtime_ns, path.stat().st_size
    except OSError: return ''
    if _read.get(path, (None,))[0] != stamp:
        try: _read[path] = stamp, path.read_text(encoding='utf-8-sig')
        except (OSError, UnicodeError): return ''
    return _read[path][1]


def state(app, connection):
    """How the app's own settings look: ready, other (another copy or an old address), none or broken."""
    found = NONE
    for path in app.files():
        text = text_of(path)
        if not text.strip(): continue
        if app.key == 'codex':
            table = re.search(r'(?ms)^\[mcp_servers\.kinetic[_-]cut\]\s*\n(.*?)(?=^\[|\Z)', text)
            if not table: continue
            entry, config = assistant.claude_config(), connection.config; url = f"http://127.0.0.1:{config['port']}/mcp"
            if url in table[1] and config['token'] in table[1] or json.dumps(entry['command']) in table[1] and '--mcp-bridge' in table[1]: return READY
            found = OTHER; continue
        try: entry = json.loads(text).get('mcpServers', {}).get('kinetic-cut')
        except (ValueError, AttributeError): found = BROKEN if found == NONE else found; continue
        if not entry: continue
        wanted = app.wanted()
        if all(entry.get(k) == v for k, v in wanted.items()): return READY
        found = OTHER
    return found


def logo(key, size, ratio=2.):
    pix = QPixmap(round(size * ratio), round(size * ratio)); pix.fill(Qt.transparent); painter = QPainter(pix)
    QSvgRenderer(QByteArray(LOGOS[key].replace('currentColor', palette()['text_main']).encode())).render(painter, QRectF(pix.rect())); painter.end(); pix.setDevicePixelRatio(ratio); return pix


def ago(seconds): seconds = max(0, int(seconds)); return 'just now' if seconds < 5 else f'{seconds} s ago' if seconds < 60 else f'{seconds // 60} min ago' if seconds < 3600 else f'{seconds // 3600} h ago'


class AppRow(QFrame):
    def __init__(self, dialog, app):
        super().__init__(); self.setProperty('card', True); self.dialog, self.app = dialog, app; self.shown = None
        row = QHBoxLayout(self); row.setContentsMargins(12, 10, 8, 10); row.setSpacing(12)
        self.logo = QLabel(); self.logo.setFixedSize(30, 30); row.addWidget(self.logo)
        text = QVBoxLayout(); text.setSpacing(2); text.addWidget(label(app.name, name='h2')); self.detail = label('', muted=True, size=11, wrap=True); text.addWidget(self.detail); row.addLayout(text, 1)
        self.ready_mark = QLabel(); self.ready_mark.setFixedWidth(18); self.ready_word = label('Set up', tone='success', size=11, bold=True); pair = QHBoxLayout(); pair.setSpacing(5); pair.addWidget(self.ready_mark); pair.addWidget(self.ready_word); row.addLayout(pair)
        self.mark = QLabel(); self.mark.setFixedWidth(18); self.word = label('', size=11, bold=True); pair = QHBoxLayout(); pair.setSpacing(5); pair.addWidget(self.mark); pair.addWidget(self.word); row.addLayout(pair)
        self.button = push('Connect', 'soft', callback=self.act); row.addWidget(self.button)
        self.more = push('', 'icon', 'dots', '@text_sub', lambda: self.menu(), 'More for ' + app.name, 14); self.more.setAccessibleName('More for ' + app.name); row.addWidget(self.more)

    def act(self): getattr(self.dialog, self.app.connect)()

    def refresh(self, connection):
        app = self.app; seen = max((t for n, t in connection.clients.items() if which(n) == app.key), default=0) if connection.server else 0; found = state(app, connection)
        if seen: detail = 'Last request ' + ago(time.time() - seen)
        elif found == READY: detail = 'Connects when you open it or ask it something' if connection.server else 'Turn the connection on above'
        elif found == OTHER: detail = 'Its settings point to another copy or an old address of Kinetic Cut.'
        elif found == BROKEN: detail = 'Its settings file has a mistake in it, so it can’t be read.'
        else: detail = app.about if any(p.exists() for p in app.here()) else 'Not found on this PC'
        tone, mark, word = ('success', 'link', 'Connected') if seen else ('danger', 'unlink', 'Not connected')      # Set up is shown beside it.
        now = tone, found, detail, palette()['id']
        if now == self.shown: return
        self.shown = now
        self.logo.setPixmap(logo(app.key, 30)); self.mark.setPixmap(icon(mark, '@' + tone).pixmap(16, 16)); self.word.setText(word); restyle(self.word, tone=tone); self.detail.setText(detail)
        self.button.setVisible(not seen and found != READY); self.button.setText('Update' if found == OTHER else 'Connect')
        self.button.setAccessibleName(f'{self.button.text()} {app.name}'); restyle(self, linked=bool(seen))
        self.button.setToolTip(f'Adds Kinetic Cut to {app.name}’s settings.\nEverything else in them stays, and a backup is made first.')
        tip = f'{app.name} is talking to Kinetic Cut.' if seen else f'{app.name} has not talked to Kinetic Cut since the editor opened.\n{detail}'
        for part in (self.mark, self.word): part.setToolTip(tip)
        self.ready_mark.setPixmap(icon('check', '@success').pixmap(16, 16))
        for part in (self.ready_mark, self.ready_word): part.setVisible(found == READY); part.setToolTip(f'Kinetic Cut is in {app.name}’s settings, and they are right.')

    def menu(self):
        menu = QMenu(self); app, d = self.app, self.dialog; menu.addAction('Copy instructions for ' + app.name, d.copy_instructions)
        for text, method in app.copies: menu.addAction(text, getattr(d, method))
        menu.addSeparator(); menu.addAction('Set up again', self.act)
        file = next((p for p in app.files() if p.exists()), None)
        if file: menu.addAction('Show settings folder', lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(file.parent))))
        menu.aboutToHide.connect(menu.deleteLater); menu.popup(self.more.mapToGlobal(QPoint(0, self.more.height()))); return menu


class ConnectionDialog(SocialDialog):
    def __init__(self, connection):
        super().__init__(connection.w, 'Connect your AI', 'Tell your own AI what to edit, and it works in Kinetic Cut', header_icon='sparkles', width=600); self.c = connection
        self.setWindowTitle('AI Assistant — MCP Connection'); self.resize(600, 620); self.setMinimumSize(500, 420); self.body.setContentsMargins(0, 0, 0, 0)
        inside = QWidget(); page = QVBoxLayout(inside); page.setContentsMargins(20, 14, 20, 16); page.setSpacing(9); self.body.addWidget(scroller(inside), 1)
        # The connection itself
        card = frame(subtle=True); box = QVBoxLayout(card); box.setContentsMargins(14, 11, 12, 11); box.setSpacing(8); page.addWidget(card); row = QHBoxLayout(); row.setSpacing(9); box.addLayout(row)
        self.dot = QLabel(); self.dot.setFixedWidth(18); row.addWidget(self.dot); self.status_icon = QLabel(); self.status_icon.setFixedWidth(18); row.addWidget(self.status_icon)
        self.status = label('', name='strong', wrap=True); row.addWidget(self.status, 1); self.toggle = push('', 'outline', callback=self.toggle_connection); row.addWidget(self.toggle)
        low = QHBoxLayout(); box.addLayout(low); self.auto = QCheckBox('Turn on whenever Kinetic Cut opens'); self.auto.setChecked(connection.w.settings.get('assistant_enabled', False)); self.auto.toggled.connect(self.automatic); low.addWidget(self.auto); low.addStretch(1)
        self.address = label('', muted=True, size=11, selectable=True); self.address.setToolTip('The address on this PC. Only needed when an app asks for it.'); low.addWidget(self.address)
        copy = push('', 'icon', 'copy', '@text_sub', self.copy_address, 'Copy the address', 13); copy.setAccessibleName('Copy address'); low.addWidget(copy)
        self.notice = frame(notice='success'); line = QHBoxLayout(self.notice); line.setContentsMargins(12, 8, 8, 8); self.notice_text = label('', size=12, wrap=True); line.addWidget(self.notice_text, 1); line.addWidget(push('', 'icon', 'x', '@text_sub', self.notice.hide, 'Dismiss', 12), 0, Qt.AlignTop); self.notice.hide(); page.addWidget(self.notice)
        # The apps
        page.addSpacing(3); page.addWidget(label('Your AI apps', muted=True, size=11, bold=True)); self.rows = {app.key: AppRow(self, app) for app in APPS}
        for item in self.rows.values(): page.addWidget(item)
        # Everything else
        page.addSpacing(3); page.addWidget(label('Any other AI', muted=True, size=11, bold=True)); card = frame(card=True); row = QHBoxLayout(card); row.setContentsMargins(14, 11, 12, 12); row.setSpacing(12); page.addWidget(card)
        text = QVBoxLayout(); text.setSpacing(3); row.addLayout(text, 1); text.addWidget(label('Let your AI set itself up', name='h2')); text.addWidget(label('Copy the instructions and paste them into your AI’s chat. It adds Kinetic Cut to its own settings.', muted=True, size=11, wrap=True))
        marks = QHBoxLayout(); marks.setSpacing(10); marks.setContentsMargins(0, 5, 0, 0); text.addLayout(marks); self.marks = {}
        for key, name in OTHERS: mark = QLabel(); mark.setFixedSize(18, 18); mark.setToolTip(name); mark.setAccessibleName(name); self.marks[key] = mark; marks.addWidget(mark)
        marks.addWidget(label('and others that support MCP', muted=True, size=11)); marks.addStretch(1)
        self.copy_button = push('Copy instructions', 'accent', 'copy', '@accent_text', self.copy_instructions, 'Copies a message with everything an AI needs.\nIt holds no password or private key.', 13); row.addWidget(self.copy_button)
        # What happened
        self.log = QPlainTextEdit(); self.log.setReadOnly(True); self.log.setFixedHeight(110); self.log.setProperty('social', True); self.log.hide(); page.addWidget(self.log); page.addStretch(1)
        self.footer.insertWidget(0, label('Works on this PC only. Your AI sees the project details and preview pictures it asks for. Its timeline edits can be undone.', muted=True, size=11, wrap=True), 1); self.footer.takeAt(1)
        self.activity = push('Show activity', 'link', callback=self.show_activity, tooltip='What your AI has asked Kinetic Cut to do'); self.footer.addWidget(self.activity)
        connection.changed.connect(self.refresh); self.timer = QTimer(self); self.timer.timeout.connect(self.refresh); self.theme = None; self.refresh()

    def showEvent(self, event): super().showEvent(event); self.refresh(); self.timer.start(1000)
    def hideEvent(self, event): self.timer.stop(); super().hideEvent(event)

    def refresh(self):
        c = self.c; c.refresh_button()
        if c.error: text = c.error
        elif not c.server: text = 'The connection is off'
        elif not c.verified: text = 'On, waiting for your AI'
        else: name = c.client if c.client != 'MCP client' else 'your AI'; text = f'Connected to {name} · last request {ago(time.time() - c.last_seen)}'
        self.status.setText(text); tone = 'danger' if c.error else 'success' if c.verified else 'accent' if c.server else 'muted'
        self.status_icon.setPixmap(icon('circle-check', '@success').pixmap(18, 18)); self.status_icon.setVisible(c.verified); self.dot.setVisible(not c.verified)
        self.dot.setPixmap(icon('alert' if c.error else 'unlink', '@text_sub' if tone == 'muted' else '@accent_ink' if tone == 'accent' else '@' + tone).pixmap(17, 17))
        self.address.setText(c.server.url if c.server else f"http://127.0.0.1:{c.config['port']}/mcp")
        self.toggle.setText('Turn off' if c.server else 'Turn on'); restyle(self.toggle, kind='outline' if c.server else 'accent'); self.toggle.setToolTip('Stops every AI from using Kinetic Cut' if c.server else 'Lets the AI apps below use Kinetic Cut')
        for row in self.rows.values(): row.refresh(c)
        if self.theme != palette()['id']:
            self.theme = palette()['id']
            for key, mark in self.marks.items(): mark.setPixmap(logo(key, 18))
        content = '\n'.join(c.activity)
        if self.log.isVisibleTo(self) and self.log.toPlainText() != content: self.log.setPlainText(content); self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def say(self, text, tone='success'): restyle(self.notice, notice=tone); self.notice_text.setText(text); self.notice.show()
    def show_activity(self): shown = not self.log.isVisibleTo(self); self.log.setVisible(shown); self.activity.setText('Hide activity' if shown else 'Show activity'); self.refresh()

    # ---- the connection
    def toggle_connection(self): self.c.stop() if self.c.server else self.c.start(); self.refresh()

    def automatic(self, enabled):
        from .config import save_settings
        self.c.w.settings['assistant_enabled'] = enabled; save_settings(self.c.w.settings)

    # ---- one click
    def set_up(self, key, register):
        app = next(a for a in APPS if a.key == key); self.c.start()
        if not self.c.server: self.say(self.c.error, 'danger'); return
        try: register()
        except (OSError, ValueError) as error: self.say(f'{app.name} was not changed. {error}', 'danger'); return
        self.auto.setChecked(True); self.c.note(f'{app.name}: settings saved.'); _read.clear(); self.refresh(); self.say(f'Added to {app.name}. {app.after}')

    def install_claude(self): self.set_up('claude', assistant.register_claude)
    def install(self): self.set_up('codex', lambda: assistant.register_codex(self.c.server.url, self.c.config['token']))
    def install_antigravity(self): self.set_up('antigravity', assistant.register_antigravity)

    # ---- copying
    def copy(self, make, said):
        self.c.start()
        if not self.c.server: self.say(self.c.error, 'danger'); return
        QApplication.clipboard().setText(make()); self.c.note(said.split('.')[0] + '.'); self.say(said)

    def copy_instructions(self): self.copy(assistant.setup_instructions, 'Instructions copied. Paste them into your AI’s chat and it sets itself up.'); self.auto.setChecked(True)
    def copy_claude(self): self.copy(assistant.claude_snippet, 'Claude Desktop settings copied.')
    def copy_claude_code(self): self.copy(assistant.claude_code_command, 'Claude Code command copied. Paste it into PowerShell.'); self.auto.setChecked(True)
    def copy_antigravity(self): self.copy(assistant.antigravity_snippet, 'Antigravity settings copied.')
    def copy_config(self): self.copy(lambda: assistant.codex_snippet(self.c.server.url, self.c.config['token']), 'Codex settings copied. They hold your private access key, so don’t share them.')
    def copy_address(self): QApplication.clipboard().setText(self.address.text()); self.say('Address copied.')
