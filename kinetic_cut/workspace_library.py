"""Shared upper-left asset browser; navigation only, no editing commands."""
import logging

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIcon, QPalette
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QStackedWidget, QToolButton, QButtonGroup, QStyle, QStylePainter, QStyleOptionToolButton, QSizePolicy

from .icons import lucide_icon

HEADER_HEIGHT = 66

class LibraryCommand(QToolButton):
    """Keep complete command names readable when the library gets narrower."""
    def paintEvent(self,event):
        option=QStyleOptionToolButton(); self.initStyleOption(option)
        icon=QIcon(self.icon()); option.icon=QIcon(); option.text=''
        painter=QStylePainter(self); painter.drawComplexControl(QStyle.CC_ToolButton,option)
        painter.setFont(self.font()); area=QRect(4,0,self.width()-8,self.height())
        text=painter.boundingRect(area,Qt.AlignHCenter|Qt.TextWordWrap,self.text()).height(); top=max(3,(self.height()-18-4-text)//2)
        icon.paint(painter,QRect((self.width()-18)//2,top,18,18),mode=QIcon.Normal if self.isEnabled() else QIcon.Disabled)
        painter.setPen(self.palette().color(QPalette.Active if self.isEnabled() else QPalette.Disabled,QPalette.ButtonText))
        painter.drawText(QRect(4,top+22,self.width()-8,self.height()-top-22),Qt.AlignHCenter|Qt.AlignTop|Qt.TextWordWrap,self.text())

class LibraryPanel(QWidget):
    tabs = (('Media', 'image-plus'), ('Effects', 'wand-sparkles'))

    def __init__(self, window, media, effects, actions=()):
        super().__init__()
        self.window, self.media, self.effects = window, media, effects
        self.active = 'Media'
        layout = QVBoxLayout(self); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(0)
        bar = QWidget(); self.header = bar; bar.setFixedHeight(HEADER_HEIGHT)
        row = QHBoxLayout(bar); row.setContentsMargins(6, 6, 6, 6); row.setSpacing(5)
        self.group = QButtonGroup(self); self.buttons = {}
        for name, icon in self.tabs:
            button = QToolButton(); button.setText(name); button.setIcon(lucide_icon(icon))
            button.setIconSize(QSize(18, 18)); button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            button.setCheckable(True); button.setProperty('panelToggle', True)
            button.setFixedHeight(HEADER_HEIGHT - 12)
            button.setProperty('iconName', icon)
            button.setMinimumWidth(max(62, button.fontMetrics().horizontalAdvance(name)+28))
            button.setToolTip('Browse '+name.lower()); row.addWidget(button)
            self.group.addButton(button); self.buttons[name] = button
            button.toggled.connect(lambda checked, n=name: self.select(n) if checked and not getattr(getattr(window,'timeline_workspace',None),'active',False) else None)
            button.clicked.connect(lambda checked=False,n=name:self.activate(n))
        row.addSpacing(6)
        for action in actions: row.addWidget(action)
        row.addStretch(1); layout.addWidget(bar)
        self.stack = QStackedWidget(); self.stack.addWidget(media); self.stack.addWidget(effects)
        layout.addWidget(self.stack, 1)
        saved = window.settings.get('library_tab', 'Media')
        self.select(saved if saved in self.buttons else 'Media', restore=True)

    def save(self, key, value):
        if self.window.settings.get(key) == value: return
        self.window.settings[key] = value
        from .config import save_settings
        try: save_settings(self.window.settings)
        except OSError: logging.warning('Could not save library navigation', exc_info=True)

    def activate(self,name):
        workspace=getattr(self.window,'timeline_workspace',None)
        if workspace and workspace.active:workspace.toggle_library(name)

    def select(self, name, restore=False):
        self.active = name
        for key, button in self.buttons.items():
            button.blockSignals(True); button.setChecked(key == name); button.blockSignals(False)
        self.stack.setCurrentIndex(0 if name == 'Media' else 1)
        if not restore: self.save('library_tab', name)
