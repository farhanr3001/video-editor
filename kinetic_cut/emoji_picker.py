"""A small emoji picker that types into a text box. Recently used ones are remembered on this PC."""
from __future__ import annotations

import unicodedata

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import social_store as store

GROUPS = (
    ('Reactions', '😂 🤣 😭 💀 😳 😮 🤯 😱 🤨 🧐 😏 😎 🤓 🥶 🥵 😡 🤬 😤 🙄 😬 🫠 🫡 🤔 🤫 🤐 😴 🥱 🤢 🤮 🤡 👻 👽 🤖'),
    ('Faces', '😀 😄 😁 😆 😅 🙂 🙃 😉 😊 😇 🥰 😍 🤩 😘 😋 😜 🤪 😝 🤑 🤗 🥳 😢 🥺 😔 😩 😫 😈 👿'),
    ('Hands', '👍 👎 👏 🙌 👀 🙏 🤝 💪 👊 ✌ 🤞 🤘 👌 🤌 👇 👆 👉 👈 👋 🫵 🧠'),
    ('Hype', '🔥 💯 ⚡ 💥 ✨ 🚀 🏆 🥇 🎉 🎊 👑 💎 💰 💸 🎯 🚨 ⚠ ❗ ❓ ✅ ❌ 📈 📉 ⏰ 💤 🗿'),
    ('Gaming and video', '🎮 🕹 🎲 🎰 🎬 🎥 📹 📺 💻 📱 🎧 🎤 🎵 🎶 ⚔ 🔫 💣 🛡 🏎 ⚽ 🏀'),
    ('Hearts', '❤ 🧡 💛 💚 💙 💜 🖤 🤍 💔 💕 💖'),
    ('Animals and food', '🐐 🐍 🐀 🐒 🐶 🐱 🦁 🐸 🐢 🦈 🍿 🍕 🍔 🌮 ☕ 🍺 🧃 🍪 🌍 🌙 ☀ 🌧'),
)
# These are plain symbols in Unicode; the selector makes every app draw them as emoji.
PLAIN = set('✌⚠❤⚔☀🕹🛡🏎🌧')
WORDS = {'😂': 'laugh lol funny', '🤣': 'laugh lol rofl', '💀': 'dead lol', '😭': 'cry sob', '🐐': 'goat best', '🗿': 'stone moai',
         '🔥': 'lit hot', '👀': 'look', '💯': '100', '🤯': 'mind blown', '🚨': 'alert siren', '🤡': 'clown', '❤': 'love'}
COLUMNS = 9


def typed(symbol: str) -> str:
    return symbol + '\ufe0f' if symbol in PLAIN else symbol


def search(text: str) -> list[str]:
    words = text.lower().split()
    found = []
    for _, symbols in GROUPS:
        for symbol in symbols.split():
            name = f"{unicodedata.name(symbol, '').lower()} {WORDS.get(symbol, '')}"
            if all(word in name for word in words):
                found.append(symbol)
    return found


class EmojiPicker(QFrame):
    """Stays open while picking, closes on a click outside or Escape."""

    def __init__(self, editor, style):
        super().__init__(editor.window(), Qt.Popup)
        self.editor = editor; self.setObjectName('emojiPicker'); self.setFixedSize(348, 300)
        self.setAttribute(Qt.WA_DeleteOnClose)
        lay = QVBoxLayout(self); lay.setContentsMargins(10, 10, 10, 10); lay.setSpacing(8)
        self.find_box = QLineEdit(); self.find_box.setProperty('social', True); self.find_box.setPlaceholderText('Search emoji…')
        self.find_box.setAccessibleName('Search emoji'); self.find_box.textChanged.connect(self.fill)
        self.find_box.returnPressed.connect(self.pick_first); lay.addWidget(self.find_box)
        self.area = QScrollArea(); self.area.setObjectName('socialScroll'); self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); self.area.setFrameShape(QFrame.NoFrame); lay.addWidget(self.area, 1)
        style(self); self.fill('')

    def fill(self, text: str):
        if text.strip():
            groups = [('Results', search(text))]
        else:
            recent = [s for s in store.load().get('recent_emoji') or []]
            groups = ([('Recent', recent)] if recent else []) + [(name, symbols.split()) for name, symbols in GROUPS]
        self.shown = [symbol for _, symbols in groups for symbol in symbols]
        page = QWidget(); grid = QGridLayout(page); grid.setContentsMargins(0, 0, 4, 0); grid.setSpacing(2)
        font = QFont('Segoe UI Emoji'); font.setPixelSize(18)
        row = 0
        for name, symbols in groups:
            title = QLabel(name if symbols else 'No emoji found'); title.setProperty('emojiGroup', True)
            grid.addWidget(title, row, 0, 1, COLUMNS); row += 1
            for index, symbol in enumerate(symbols):
                cell = QPushButton(typed(symbol)); cell.setProperty('kind', 'emoji'); cell.setFont(font); cell.setFixedSize(32, 32)
                cell.setAutoDefault(False); cell.setFocusPolicy(Qt.NoFocus); cell.setCursor(Qt.PointingHandCursor)
                label = unicodedata.name(symbol, symbol).capitalize(); cell.setToolTip(label); cell.setAccessibleName(label)
                cell.clicked.connect(lambda _=False, s=symbol: self.pick(s))
                grid.addWidget(cell, row + index // COLUMNS, index % COLUMNS)
            row += (len(symbols) + COLUMNS - 1) // COLUMNS
        grid.setRowStretch(row, 1); grid.setColumnStretch(COLUMNS, 1)
        self.area.setWidget(page)

    def pick_first(self):
        if self.shown:
            self.pick(self.shown[0])

    def pick(self, symbol: str):
        self.editor.insertPlainText(typed(symbol))  # at the caret, replacing any selection; one undo step

        def remember(data):
            data['recent_emoji'] = [symbol, *(s for s in data.get('recent_emoji') or [] if s != symbol)][:COLUMNS * 2]
        store.update(remember)

    def open_at(self, button):
        """Under the button, kept inside the screen."""
        corner = button.mapToGlobal(QPoint(button.width() - self.width(), button.height() + 4))
        screen = button.screen().availableGeometry()
        if corner.y() + self.height() > screen.bottom():
            corner.setY(button.mapToGlobal(QPoint(0, 0)).y() - self.height() - 4)
        corner.setX(max(screen.left(), min(corner.x(), screen.right() - self.width())))
        self.move(corner); self.show(); self.find_box.setFocus()
