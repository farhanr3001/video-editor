"""Socials Linking: the Social Accounts window, API key popups and the Post or Schedule window.

Layout and wording follow live-clipping's Social Accounts page and Publish modal. Every colour comes from the
active theme (Default, Obsidian, Ableton Grey) through @tokens, so the windows follow theme changes live.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import math
import os
import subprocess
import threading
import urllib.request
from pathlib import Path

from PySide6.QtCore import QByteArray, QObject, QPoint, QRect, QRectF, QSize, Qt, QTime, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QGuiApplication, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QLabel, QLayout, QLineEdit, QProgressBar,
                               QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QTimeEdit, QVBoxLayout, QWidget)

from . import social_store as store
from .icons import _ThemeIcon
from .social_oauth import OAUTH_META, CallbackServer, build_authorize_url, check_due, configured, needs_relink, redirect_uri
from .theme_widgets import set_ui_style

# ---------------------------------------------------------------- icons (Lucide, ISC) and platform marks

_LUCIDE = {
    'unlink': '<path d="m18.84 12.25 1.72-1.71h-.02a5.004 5.004 0 0 0-.12-7.07 5.006 5.006 0 0 0-6.95 0l-1.72 1.71"/><path d="m5.17 11.75-1.71 1.71a5.004 5.004 0 0 0 .12 7.07 5.006 5.006 0 0 0 6.95 0l1.71-1.71"/><line x1="8" x2="8" y1="2" y2="5"/><line x1="2" x2="5" y1="8" y2="8"/><line x1="16" x2="16" y1="19" y2="22"/><line x1="19" x2="22" y1="16" y2="16"/>',
    'settings': '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>',
    'x': '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    'smile': '<circle cx="12" cy="12" r="10"/><path d="M8 14s1.5 2 4 2 4-2 4-2"/><line x1="9" x2="9.01" y1="9" y2="9"/><line x1="15" x2="15.01" y1="9" y2="9"/>',
    'refresh': '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
    'chart': '<path d="M3 3v16a2 2 0 0 0 2 2h16"/><path d="m19 9-5 5-4-4-3 3"/>',
    'plus': '<path d="M5 12h14"/><path d="M12 5v14"/>',
    'link': '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    'send': '<path d="M14.536 21.686a.5.5 0 0 0 .937-.024l6.5-19a.496.496 0 0 0-.635-.635l-19 6.5a.5.5 0 0 0-.024.937l7.93 3.18a2 2 0 0 1 1.112 1.11z"/><path d="m21.854 2.147-10.94 10.939"/>',
    'calendar': '<path d="M8 2v4"/><path d="M16 2v4"/><rect width="18" height="18" x="3" y="4" rx="2"/><path d="M3 10h18"/>',
    'copy': '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
    'check': '<path d="M20 6 9 17l-5-5"/>',
    'hash': '<line x1="4" x2="20" y1="9" y2="9"/><line x1="4" x2="20" y1="15" y2="15"/><line x1="10" x2="8" y1="3" y2="21"/><line x1="16" x2="14" y1="3" y2="21"/>',
    'alert': '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    'alert-circle': '<circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/>',
    'lock': '<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    'external': '<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
    'clock': '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    'sparkles': '<path d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"/>',
    'circle-check': '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
    'play': '<polygon points="6 3 20 12 6 21 6 3"/>',
    'pause': '<rect x="14" y="4" width="4" height="16" rx="1"/><rect x="6" y="4" width="4" height="16" rx="1"/>',
    'pencil': '<path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z"/><path d="m15 5 4 4"/>',
    'grid': '<rect width="7" height="7" x="3" y="3" rx="1"/><rect width="7" height="7" x="14" y="3" rx="1"/><rect width="7" height="7" x="14" y="14" rx="1"/><rect width="7" height="7" x="3" y="14" rx="1"/>',
    'list': '<path d="M3 12h.01"/><path d="M3 18h.01"/><path d="M3 6h.01"/><path d="M8 12h13"/><path d="M8 18h13"/><path d="M8 6h13"/>',
    'trash': '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/><line x1="10" x2="10" y1="11" y2="17"/><line x1="14" x2="14" y1="11" y2="17"/>',
    'film': '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M7 3v18"/><path d="M3 7.5h4"/><path d="M3 12h18"/><path d="M3 16.5h4"/><path d="M17 3v18"/><path d="M17 7.5h4"/><path d="M17 16.5h4"/>',
    'grip': '<circle cx="9" cy="12" r="1"/><circle cx="9" cy="5" r="1"/><circle cx="9" cy="19" r="1"/><circle cx="15" cy="12" r="1"/><circle cx="15" cy="5" r="1"/><circle cx="15" cy="19" r="1"/>',
    'folder': '<path d="m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2"/>',
    'list-checks': '<path d="m3 17 2 2 4-4"/><path d="m3 7 2 2 4-4"/><path d="M13 6h8"/><path d="M13 12h8"/><path d="M13 18h8"/>',
    'queue': '<path d="M21 15V6"/><path d="M18.5 18a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z"/><path d="M12 12H3"/><path d="M16 6H3"/><path d="M12 18H3"/>',
    'shield': '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
    'volume': '<path d="M11 4.702a.705.705 0 0 0-1.203-.498L6.413 7.587A1.4 1.4 0 0 1 5.416 8H3a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2.416a1.4 1.4 0 0 1 .997.413l3.383 3.384A.705.705 0 0 0 11 19.298z"/><path d="M16 9a5 5 0 0 1 0 6"/><path d="M19.364 18.364a9 9 0 0 0 0-12.728"/>',
    'message': '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    'zap': '<path d="M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z"/>',
    'unlink': '<path d="m18.84 12.25 1.72-1.71h-.02a5.004 5.004 0 0 0-.12-7.07 5.006 5.006 0 0 0-6.95 0l-1.72 1.71"/><path d="m5.17 11.75-1.71 1.71a5.004 5.004 0 0 0 .12 7.07 5.006 5.006 0 0 0 6.95 0l1.71-1.71"/><path d="M8 2v3"/><path d="M2 8h3"/><path d="M16 19v3"/><path d="M19 16h3"/>',
    'dots': '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
    'eye': '<path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/>',
}
_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{}</svg>')

_NOTE = 'M16.6 5.82A4.28 4.28 0 0 1 15.54 3h-2.9v11.66a2.52 2.52 0 1 1-2.52-2.52c.25 0 .49.04.72.1V9.32a5.42 5.42 0 1 0 4.7 5.37V8.77a7.14 7.14 0 0 0 4.18 1.35V7.26a4.28 4.28 0 0 1-3.12-1.44z'
GLYPHS = {
    'youtube': '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path fill="#FF0000" d="M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814z"/><path fill="#FFFFFF" d="M9.545 15.568V8.432L15.818 12l-6.273 3.568z"/></svg>',
    'tiktok': ('<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><circle cx="12" cy="12" r="11.5" fill="#010101" stroke="#3a3a3a" stroke-width="1"/>'
               f'<g transform="translate(-0.75,-0.55) scale(0.86) translate(1.9,1.9)"><path d="{_NOTE}" fill="#25F4EE"/></g>'
               f'<g transform="translate(0.75,0.55) scale(0.86) translate(1.9,1.9)"><path d="{_NOTE}" fill="#FE2C55"/></g>'
               f'<g transform="scale(0.86) translate(1.9,1.9)"><path d="{_NOTE}" fill="#FFFFFF"/></g></svg>'),
    'instagram': ('<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><defs><radialGradient id="ig" cx="30%" cy="107%" r="150%">'
                  '<stop offset="0%" stop-color="#FDF497"/><stop offset="5%" stop-color="#FDF497"/><stop offset="45%" stop-color="#FD5949"/>'
                  '<stop offset="60%" stop-color="#D6249F"/><stop offset="90%" stop-color="#285AEB"/></radialGradient></defs>'
                  '<rect x="0.5" y="0.5" width="23" height="23" rx="6" fill="url(#ig)"/>'
                  '<rect x="4.5" y="4.5" width="15" height="15" rx="4.2" fill="none" stroke="#FFFFFF" stroke-width="1.8"/>'
                  '<circle cx="12" cy="12" r="3.6" fill="none" stroke="#FFFFFF" stroke-width="1.8"/><circle cx="16.4" cy="7.6" r="1.15" fill="#FFFFFF"/></svg>'),
    'facebook': ('<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><circle cx="12" cy="12" r="11.5" fill="#1877F2"/>'
                 '<path fill="#FFFFFF" d="M16.671 15.469l.531-3.469h-3.328V9.75c0-.949.465-1.875 1.957-1.875h1.514V4.922s-1.374-.234-2.688-.234c-2.742 0-4.534 1.662-4.534 4.672v2.64H7.08v3.469h3.043v8.385a12.1 12.1 0 0 0 3.751 0v-8.385h2.797z"/></svg>'),
    'x': ('<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><circle cx="12" cy="12" r="11.5" fill="#000000" stroke="#3f3f46" stroke-width="1"/>'
          '<path fill="#FFFFFF" transform="translate(3.6,3.6) scale(0.7)" d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/></svg>'),
}


def icon(name: str, color: str = '@icon_color') -> QIcon:
    return QIcon(_ThemeIcon(_SVG.format(_LUCIDE[name]), color))


def glyph_pixmap(platform: str, size: int, ratio: float = 2.0) -> QPixmap:
    side = max(1, round(size * ratio))
    pix = QPixmap(side, side); pix.fill(Qt.transparent)
    painter = QPainter(pix)
    QSvgRenderer(QByteArray(GLYPHS[platform].encode())).render(painter, QRectF(0, 0, side, side))
    painter.end(); pix.setDevicePixelRatio(ratio)
    return pix


# ---------------------------------------------------------------- shared stylesheet

QSS = '''
QDialog#socialDialog { background:@bg_panel; }
QLabel { color:@text_main; background:transparent; }
QLabel[muted="true"] { color:@text_sub; }
QLabel[tone="success"] { color:@success; }
QLabel[tone="warning"] { color:@warning; }
QLabel[tone="danger"] { color:@danger; }
QLabel[tone="accent"] { color:@accent_ink; }
QLabel[tone="info"] { color:@info; }
QLabel#h1 { font-size:17px; font-weight:700; }
QLabel#h2 { font-size:13px; font-weight:700; }
QLabel#strong { font-weight:600; }
QLabel[figure="true"] { font-size:22px; font-weight:700; }
QCheckBox { background:transparent; color:@text_main; spacing:8px; }
QCheckBox::indicator { width:14px; height:14px; border:1px solid @text_sub; border-radius:4px; background:@bg_input; }
QCheckBox::indicator:hover { border-color:@accent; }
QCheckBox::indicator:checked { border-color:@accent; background:@accent; image:url(@arrow_check); }
QProgressBar { background:@bg_hover; border:none; border-radius:3px; min-height:6px; max-height:6px; }
QProgressBar::chunk { background:@accent; border-radius:3px; }
QFrame#header, QFrame#footer { background:transparent; border:none; }
QFrame#rule { background:@border_subtle; border:none; min-height:1px; max-height:1px; }
QFrame[card="true"] { background:@bg_surface; border:1px solid @border_subtle; border-radius:12px; }
QFrame[card="true"][linked="true"] { border:1px solid @success_line; }
QFrame[subtle="true"] { background:@bg_input; border:1px solid @border_subtle; border-radius:10px; }
QFrame[dashed="true"] { background:@bg_input; border:1px dashed @border_subtle; border-radius:10px; }
QFrame[notice="warning"] { background:@warning_soft; border:1px solid @warning_line; border-radius:10px; }
QFrame[notice="danger"] { background:@danger_soft; border:1px solid @danger_line; border-radius:8px; }
QFrame[notice="accent"] { background:@accent_soft; border:1px solid @accent_line; border-radius:10px; }
QFrame[notice="success"] { background:@success_soft; border:1px solid @success_line; border-radius:10px; }
QFrame[tab] { background:transparent; border:1px solid @border_subtle; border-radius:8px; }
QFrame[tab]:hover, QFrame[tab]:focus { background:@bg_hover; border:1px solid @text_sub; }
QFrame[tab="open"] { background:@accent_soft; border:1px solid @accent; }
QFrame[tab="over"] { background:@danger_soft; border:1px solid @danger_line; }
QFrame[tab="open_over"] { background:@danger_soft; border:1px solid @danger; }
QFrame[chip="true"] { background:@bg_input; border:1px solid @border_subtle; border-radius:10px; }
QLabel[pill] { border-radius:9px; padding:2px 8px; font-size:10px; font-weight:700; }
QLabel[pill="success"] { background:@success_soft; color:@success; }
QLabel[pill="accent"] { background:@accent_soft; color:@accent_ink; }
QLabel[pill="warning"] { background:@warning_soft; color:@warning; }
QLabel[pill="danger"] { background:@danger_soft; color:@danger; }
QLabel[pill="muted"] { background:@bg_hover; color:@text_sub; }
QLabel[badge] { border-radius:10px; padding:0; }
QLabel[badge="success"] { background:@success; }
QLabel[badge="accent"] { background:@accent; }
QLabel[badge="warning"] { background:@warning; }
QPushButton[kind] { border-radius:8px; padding:5px 12px; font-weight:600; min-height:18px; }
QPushButton[kind="accent"] { background:@accent; color:@accent_text; border:1px solid @accent; }
QPushButton[kind="accent"]:hover { background:@accent_hover; }
QPushButton[kind="accent"]:disabled { background:@bg_hover; color:@text_disabled; border:1px solid @border_subtle; }
QPushButton[kind="soft"] { background:@accent_soft; color:@text_main; border:1px solid @accent_line; }
QPushButton[kind="soft"]:hover { border:1px solid @accent; }
QPushButton[kind="soft"]:disabled { color:@text_disabled; border:1px solid @border_subtle; background:transparent; }
QPushButton[kind="danger"] { background:transparent; color:@danger; border:1px solid @danger_line; font-weight:500; }
QPushButton[kind="danger"]:hover { background:@danger_soft; }
QPushButton[kind="danger_solid"] { background:@danger_soft; color:@danger; border:1px solid @danger; }
QPushButton[kind="danger_solid"]:hover { border:1px solid @danger; background:@danger_line; }
QPushButton[kind="warning"] { background:@warning_soft; color:@warning; border:1px solid @warning_line; }
QPushButton[kind="warning"]:hover { border:1px solid @warning; }
QPushButton[kind="outline"] { background:transparent; color:@text_main; border:1px solid @border_subtle; font-weight:500; }
QPushButton[kind="outline"]:hover { background:@bg_hover; border:1px solid @text_sub; }
QPushButton[kind="outline"]:disabled { color:@text_disabled; }
QPushButton[kind="success"] { background:transparent; color:@success; border:1px solid @border_subtle; font-weight:500; }
QPushButton[kind="success"]:hover { background:@success_soft; border:1px solid @success_line; }
QPushButton[kind="link"] { background:transparent; color:@accent_ink; border:none; padding:0 2px; font-weight:500; }
QPushButton[kind="link"]:hover { text-decoration:underline; }
QPushButton[kind="icon"] { background:transparent; border:none; padding:4px; border-radius:8px; }
QPushButton[kind="icon"]:hover { background:@bg_hover; }
QPushButton[kind="mini"] { background:@bg_input; color:@text_main; border:1px solid @border_subtle; border-radius:6px; padding:2px 6px; font-size:10px; font-weight:500; }
QPushButton[kind="mini"]:hover { border:1px solid @accent; background:@accent_soft; }
QPushButton[kind="mini_accent"] { background:@accent_soft; color:@text_main; border:1px solid @accent_line; border-radius:6px; padding:2px 6px; font-size:10px; font-weight:500; }
QPushButton[kind="mini_accent"]:disabled { color:@text_disabled; }
QPushButton[kind="tag_x"] { background:transparent; border:none; padding:0; min-height:0; }
QPushButton[kind="slot"] { background:@bg_input; color:@text_main; border:1px solid @border_subtle; border-radius:8px; padding:6px 0; font-family:Consolas; font-weight:600; }
QPushButton[kind="slot"]:hover { border:1px solid @accent; }
QPushButton[kind="slot"][active="true"] { background:@accent; color:@accent_text; border:1px solid @accent; }
QFrame[tile] { background:@bg_input; border:1px solid @border_subtle; border-radius:12px; }
QFrame[tile="active"] { background:@accent_soft; border:2px solid @accent; }
QFrame[tile="locked"] { background:@bg_input; border:1px solid @border_subtle; }
QFrame[tile="idle"]:hover, QFrame[tile="pick"]:hover { border:1px solid @text_sub; }
QLineEdit[social="true"], QPlainTextEdit[social="true"], QTimeEdit[social="true"] { background:@bg_input; color:@text_main; border:1px solid @border_subtle; border-radius:8px; padding:5px 8px; selection-background-color:@accent; }
QLineEdit[social="true"]:focus, QPlainTextEdit[social="true"]:focus, QTimeEdit[social="true"]:focus { border:1px solid @accent; }
QLineEdit[tag="true"] { border-radius:10px; padding:2px 8px 2px 2px; font-size:11px; }
QScrollArea#socialScroll, QScrollArea#socialScroll > QWidget > QWidget { background:transparent; border:none; }
QWidget#flow { background:transparent; }
QFrame#emojiPicker { background:@bg_panel; border:1px solid @border_subtle; border-radius:10px; }
QLabel[emojiGroup="true"] { color:@text_sub; font-size:10px; padding:4px 2px 2px 2px; }
QPushButton[kind="emoji"] { background:transparent; border:none; border-radius:6px; padding:0; min-width:32px; max-width:32px; min-height:32px; max-height:32px; font-family:"Segoe UI Emoji"; font-size:19px; }
QPushButton[kind="emoji"]:hover { background:@bg_hover; }
QSlider#scrub::groove:horizontal { height:4px; background:@bg_hover; border-radius:2px; }
QSlider#scrub::sub-page:horizontal { background:@accent; border-radius:2px; }
QSlider#scrub::handle:horizontal { width:12px; height:12px; margin:-4px 0; border-radius:6px; background:@text_main; }
QFrame[tile="drop"] { background:@accent_soft; border:2px dashed @accent; border-radius:12px; }
QFrame[tile="open"] { background:@bg_input; border:1px solid @success_line; border-radius:12px; }
QFrame[tile="open"]:hover { border:1px solid @success; }
QPushButton[kind="seg"] { background:transparent; color:@text_sub; border:none; border-radius:6px; padding:4px 10px; font-weight:600; }
QPushButton[kind="seg"][active="true"] { background:@bg_hover; color:@text_main; }
QFrame[segbox="true"] { background:@bg_input; border:1px solid @border_subtle; border-radius:8px; }
QLineEdit[rename="true"] { background:@bg_input; color:@text_main; border:1px solid @accent; border-radius:6px; padding:2px 6px; selection-background-color:@accent; }
'''


def themed(dialog: QDialog) -> None:
    dialog.setObjectName('socialDialog')
    set_ui_style(dialog, QSS)


def restyle(widget: QWidget, **props) -> None:
    for key, value in props.items():
        widget.setProperty(key, value)
    widget.style().unpolish(widget); widget.style().polish(widget)
    for child in widget.findChildren(QWidget):
        child.style().unpolish(child); child.style().polish(child)


def label(text='', *, muted=False, tone='', name='', size=0, bold=False, wrap=False, selectable=False) -> QLabel:
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    if muted:
        widget.setProperty('muted', True)
    if tone:
        widget.setProperty('tone', tone)
    if size or bold:
        font = widget.font()
        if size:
            font.setPixelSize(size)
        if bold:
            font.setWeight(QFont.Bold)
        widget.setFont(font)
    if wrap:
        widget.setWordWrap(True)
    if selectable:
        widget.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return widget


def push(text='', kind='outline', icon_name='', icon_color='@icon_color', callback=None, tooltip='', icon_size=14) -> QPushButton:
    widget = QPushButton(text); widget.setAutoDefault(False)  # Enter in a text box must never press a button
    widget.setProperty('kind', kind)
    widget.setCursor(Qt.PointingHandCursor)
    if icon_name:
        widget.setIcon(icon(icon_name, icon_color)); widget.setIconSize(QSize(icon_size, icon_size))
    if callback:
        widget.clicked.connect(callback)
    if tooltip:
        widget.setToolTip(tooltip)
    return widget


def frame(**props) -> QFrame:
    widget = QFrame()
    for key, value in props.items():
        widget.setProperty(key, value)
    return widget


def rule() -> QFrame:
    line = QFrame(); line.setObjectName('rule'); return line


def clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide(); item.widget().deleteLater()
        elif item.layout():
            clear(item.layout())


def account_name(acc: dict) -> str:
    return acc.get('display_name') or acc.get('username') or store.LABELS.get(acc.get('platform', ''), 'Account')


def account_handle(acc: dict) -> str:
    name = account_name(acc)
    return acc.get('username') if acc.get('username') and acc.get('username') != name else ''


# ---------------------------------------------------------------- avatars

class AvatarCache(QObject):
    ready = Signal(str)
    _instance = None

    @classmethod
    def get(cls) -> 'AvatarCache':
        if cls._instance is None:
            cls._instance = AvatarCache()
        return cls._instance

    def __init__(self):
        super().__init__()
        self.pixmaps: dict[str, QPixmap] = {}
        self.loading: set[str] = set()
        self.loaded.connect(self._store, Qt.QueuedConnection)

    loaded = Signal(str, bytes)

    def pixmap(self, url: str) -> QPixmap | None:
        if not url:
            return None
        if url in self.pixmaps:
            return self.pixmaps[url]
        path = store.avatar_folder() / (hashlib.sha1(url.encode()).hexdigest() + '.img')
        if path.is_file():
            pix = QPixmap()
            if pix.loadFromData(path.read_bytes()):
                self.pixmaps[url] = pix
                return pix
        if url not in self.loading and url.startswith('https://') and os.environ.get('KINETIC_CUT_SILENT') != '1':
            self.loading.add(url)
            threading.Thread(target=self._fetch, args=(url, path), name='social-avatar', daemon=True).start()
        return None

    def _fetch(self, url: str, path: Path):
        try:
            request = urllib.request.Request(url, headers={'User-Agent': 'KineticCut'})
            with urllib.request.urlopen(request, timeout=15) as reply:
                data = reply.read(2_000_000)
            path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(data)
        except OSError:
            data = b''
        self.loaded.emit(url, data)

    def _store(self, url: str, data: bytes):
        self.loading.discard(url)
        pix = QPixmap()
        if data and pix.loadFromData(data):
            self.pixmaps[url] = pix
            self.ready.emit(url)


class Avatar(QWidget):
    """A round avatar, or the account's initials while it loads or when it has none."""

    def __init__(self, acc: dict, size: int, border: bool = False, letters: int = 2):
        super().__init__()
        self.acc, self.side, self.border, self.letters = acc, size, border, letters
        self.setFixedSize(size, size)
        AvatarCache.get().ready.connect(self._maybe_update)

    def _maybe_update(self, url):
        if url == self.acc.get('avatar_url'):
            self.update()

    def paintEvent(self, _):
        from .theme_widgets import palette
        p = palette()
        painter = QPainter(self); painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(0.5, 0.5, self.side - 1, self.side - 1)
        path = QPainterPath(); path.addEllipse(rect)
        pix = AvatarCache.get().pixmap(self.acc.get('avatar_url', ''))
        if pix is not None:
            painter.setClipPath(path)
            scaled = pix.scaled(self.side * 2, self.side * 2, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            painter.drawPixmap(rect, scaled, QRectF(0, 0, scaled.width(), scaled.height()))
            painter.setClipping(False)
        else:
            painter.setBrush(QColor(p['bg_hover'])); painter.setPen(Qt.NoPen); painter.drawEllipse(rect)
            font = painter.font(); font.setPixelSize(max(7, int(self.side * 0.36))); font.setWeight(QFont.Bold); painter.setFont(font)
            painter.setPen(QColor(p['text_main']))
            painter.drawText(rect, Qt.AlignCenter, account_name(self.acc)[:self.letters].upper())
        if self.border:
            painter.setClipping(False); painter.setBrush(Qt.NoBrush)
            painter.setPen(QColor(p['border_subtle'])); painter.drawEllipse(rect)
        painter.end()


class Glyph(QLabel):
    def __init__(self, platform: str, size: int):
        super().__init__()
        self.setPixmap(glyph_pixmap(platform, size)); self.setFixedSize(size, size)


class GlyphBadge(QWidget):
    """A platform mark with the account's avatar in its corner (live-clipping card/progress icon)."""

    def __init__(self, platform: str, size: int, acc: dict | None = None, avatar: int = 20):
        super().__init__()
        self.setObjectName('flow'); self.setFixedSize(size + 4, size + 4)
        mark = Glyph(platform, size - 2); mark.setParent(self); mark.move(2, 2)
        if acc and acc.get('avatar_url'):
            badge = Avatar(acc, avatar, border=True); badge.setParent(self); badge.move(size + 4 - avatar, size + 4 - avatar)


def avatar_chip(acc: dict) -> QFrame:
    chip = frame(chip=True); row = QHBoxLayout(chip); row.setContentsMargins(3, 2, 8, 2); row.setSpacing(5)
    row.addWidget(Avatar(acc, 16, letters=1))
    name = label(account_name(acc), size=11); name.setMaximumWidth(120); row.addWidget(name)
    return chip


# ---------------------------------------------------------------- base dialog

class SocialDialog(QDialog):
    def __init__(self, parent, title: str, subtitle: str = '', platform: str = '', header_icon: str = '', width: int = 460):
        super().__init__(parent)
        themed(self); self.setWindowTitle(title); self.resize(width, 200)
        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)
        head = QFrame(); head.setObjectName('header'); row = QHBoxLayout(head); row.setContentsMargins(20, 14, 14, 14); row.setSpacing(10)
        if platform:
            row.addWidget(Glyph(platform, 28))
        elif header_icon:
            badge = QLabel(); badge.setFixedSize(32, 32); badge.setAlignment(Qt.AlignCenter)
            badge.setPixmap(icon(header_icon, '@accent').pixmap(16, 16)); badge.setProperty('pill', 'accent'); row.addWidget(badge)
        text = QVBoxLayout(); text.setSpacing(1)
        self.title = label(title, name='h2'); text.addWidget(self.title)
        self.subtitle = label(subtitle, muted=True, size=11); self.subtitle.setVisible(bool(subtitle)); text.addWidget(self.subtitle)
        row.addLayout(text, 1)
        close = push('', 'icon', 'x', '@text_sub', self.reject, 'Close', 16); row.addWidget(close, 0, Qt.AlignTop)
        root.addWidget(head); root.addWidget(rule())
        self.body = QVBoxLayout(); self.body.setContentsMargins(18, 16, 18, 16); self.body.setSpacing(10)
        root.addLayout(self.body, 1)
        self.footer_rule = rule(); root.addWidget(self.footer_rule)
        foot = QFrame(); foot.setObjectName('footer'); self.footer = QHBoxLayout(foot); self.footer.setContentsMargins(18, 12, 18, 12); self.footer.setSpacing(8)
        self.footer.addStretch(1); root.addWidget(foot)
        from .title_bar import OwnBar
        self.own_bar = OwnBar(self, head)


def scroller(widget: QWidget) -> QScrollArea:
    area = QScrollArea(); area.setObjectName('socialScroll'); area.setWidgetResizable(True); area.setFrameShape(QFrame.NoFrame)
    area.setWidget(widget); area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return area


# ---------------------------------------------------------------- API keys popup

KEY_GROUPS = [('youtube', ['youtube']), ('tiktok', ['tiktok']), ('meta', ['instagram', 'facebook']), ('x', ['x'])]


class ApiKeysDialog(SocialDialog):
    """Keys for one platform (Setup API Keys) or all of them (API Keys Setup). Saved encrypted on this PC only."""

    def __init__(self, parent, platform: str | None = None):
        groups = [g for g in KEY_GROUPS if platform is None or platform in g[1]]
        first = groups[0][1][0]
        title = 'Social Publishing APIs' if platform is None else f"{OAUTH_META[first]['title'].split(' (')[0]} API Keys"
        super().__init__(parent, title, 'OAuth 2.0 Direct Upload — paste your free Developer App keys', platform=first if platform else '',
                         header_icon='settings', width=620)
        data = store.load()
        intro = label('Paste your Client ID & Secret once and click Save Keys, then click Connect. Kinetic Cut opens your default '
                      'browser (Chrome) to authorize your account and receives a real OAuth token for direct in-app uploads.',
                      muted=True, size=11, wrap=True)
        self.body.addWidget(intro)
        content = QWidget(); column = QVBoxLayout(content); column.setContentsMargins(0, 0, 0, 0); column.setSpacing(10)
        self.fields: dict[str, QLineEdit] = {}
        for _key, platforms in groups:
            meta = OAUTH_META[platforms[0]]
            card = frame(card=True); box = QVBoxLayout(card); box.setContentsMargins(14, 12, 14, 12); box.setSpacing(8)
            top = QHBoxLayout(); top.setSpacing(8); top.addWidget(Glyph(platforms[0], 20))
            top.addWidget(label(meta['title'], name='strong', size=12))
            done = configured(platforms[0], data)
            pill = label('Configured' if done else 'Not set'); pill.setProperty('pill', 'success' if done else 'muted'); top.addWidget(pill)
            top.addStretch(1)
            top.addWidget(push('Developer Portal', 'link', 'external', '@accent_ink', lambda _=False, u=meta['portal_url']: QDesktopServices.openUrl(QUrl(u)), icon_size=12))
            box.addLayout(top)
            box.addWidget(label(meta['key_hint'], muted=True, size=11, wrap=True))
            grid = QGridLayout(); grid.setHorizontalSpacing(8)
            for column_index, (key, placeholder, secret) in enumerate(((meta['id_key'], meta['id_placeholder'], False),
                                                                       (meta['secret_key'], meta['secret_placeholder'], True))):
                edit = QLineEdit(data['apis'].get(key, '')); edit.setPlaceholderText(placeholder); edit.setProperty('social', True)
                edit.setAccessibleName(placeholder)
                if secret:
                    edit.setEchoMode(QLineEdit.Password)
                    show = edit.addAction(icon('eye', '@text_sub'), QLineEdit.TrailingPosition); show.setToolTip('Show or hide')
                    show.triggered.connect(lambda _=False, e=edit: e.setEchoMode(QLineEdit.Normal if e.echoMode() == QLineEdit.Password else QLineEdit.Password))
                self.fields[key] = edit; grid.addWidget(edit, 0, column_index)
            box.addLayout(grid)
            for plat in platforms:
                uri = redirect_uri(plat)
                line = frame(subtle=True); lr = QHBoxLayout(line); lr.setContentsMargins(10, 4, 8, 4)
                text = label(f'Redirect URI: {uri}', muted=True, size=11, selectable=True); text.setFont(QFont('Consolas', 8)); lr.addWidget(text, 1)
                copy = push('Copy', 'link', 'copy', '@accent_ink', icon_size=12)
                copy.clicked.connect(lambda _=False, u=uri, b=copy: self.copy(u, b)); lr.addWidget(copy)
                box.addWidget(line)
            column.addWidget(card)
        column.addStretch(1)
        self.body.addWidget(scroller(content) if len(groups) > 1 else content, 1)
        where = label('Keys and tokens are stored encrypted for your Windows user in this PC\'s app data folder only. They are never '
                      'written into projects, exports or the Kinetic Cut install.', muted=True, size=10, wrap=True)
        self.body.addWidget(where)
        self.footer.addWidget(push('Cancel', 'outline', callback=self.reject))
        self.footer.addWidget(push('Save Keys', 'accent', 'check', '@accent_text', self.save))
        if len(groups) == 1:
            self.layout().activate(); self.resize(620, max(320, self.layout().heightForWidth(620) if self.layout().hasHeightForWidth() else self.sizeHint().height()))
        else:
            self.resize(640, 680)

    def copy(self, uri: str, button: QPushButton):
        QGuiApplication.clipboard().setText(uri)
        button.setText('Copied'); button.setIcon(icon('check', '@accent_ink'))
        QTimer.singleShot(1500, lambda: (button.setText('Copy'), button.setIcon(icon('copy', '@accent_ink'))))

    def save(self):
        store.set_keys({key: edit.text() for key, edit in self.fields.items()})
        self.accept()


# ---------------------------------------------------------------- disconnect

class DisconnectDialog(SocialDialog):
    def __init__(self, parent, controller, platform: str):
        self.c, self.platform = controller, platform
        name = store.LABELS[platform]
        super().__init__(parent, f'Disconnect {name} Accounts', '', platform=platform, width=460)
        self.list = QVBoxLayout(); self.list.setSpacing(8)
        holder = QWidget(); holder.setLayout(self.list); self.list.setContentsMargins(0, 0, 0, 0)
        self.body.addWidget(scroller(holder), 1)
        self.footer.addWidget(push('Close', 'outline', callback=self.accept))
        self.refresh(); self.resize(460, 360)

    def refresh(self):
        name = store.LABELS[self.platform]
        accounts = store.linked(store.load(), self.platform)
        self.subtitle.setText(f"{len(accounts)} linked {name} account{'' if len(accounts) == 1 else 's'}"); self.subtitle.show()
        clear(self.list)
        if not accounts:
            empty = frame(dashed=True); er = QVBoxLayout(empty); er.setContentsMargins(16, 22, 16, 22)
            er.addWidget(label(f'All {name} accounts have been disconnected.', muted=True, size=12), 0, Qt.AlignCenter)
            self.list.addWidget(empty)
        for acc in accounts:
            row = frame(subtle=True); rr = QHBoxLayout(row); rr.setContentsMargins(12, 9, 10, 9); rr.setSpacing(10)
            rr.addWidget(Avatar(acc, 36, border=True))
            text = QVBoxLayout(); text.setSpacing(0); text.addWidget(label(account_name(acc), name='strong', size=12))
            if account_handle(acc):
                text.addWidget(label(account_handle(acc), muted=True, size=11))
            rr.addLayout(text, 1)
            rr.addWidget(push('Disconnect', 'danger', 'unlink', '@danger', lambda _=False, a=acc: self.confirm(a), icon_size=12))
            self.list.addWidget(row)
        self.list.addStretch(1)
        restyle(self)

    def confirm(self, acc):
        name = store.LABELS[self.platform]
        box = QDialog(self); themed(box); box.setWindowTitle(f'Disconnect {name} account?')
        lay = QVBoxLayout(box); lay.setContentsMargins(18, 16, 18, 14); lay.setSpacing(12)
        top = QHBoxLayout(); top.setSpacing(10)
        warn = QLabel(); warn.setFixedSize(32, 32); warn.setAlignment(Qt.AlignCenter); warn.setProperty('pill', 'danger')
        warn.setPixmap(icon('alert', '@danger').pixmap(16, 16)); top.addWidget(warn, 0, Qt.AlignTop)
        text = QVBoxLayout(); text.addWidget(label(f'Disconnect {name} account?', name='strong', size=12))
        text.addWidget(label(f'Remove <b>{account_name(acc)}</b> from Kinetic Cut? You can link it again later.', muted=True, size=11, wrap=True))
        top.addLayout(text, 1); lay.addLayout(top)
        buttons = QHBoxLayout(); buttons.addStretch(1)
        buttons.addWidget(push('Cancel', 'outline', callback=box.reject))
        buttons.addWidget(push('Confirm Disconnect', 'danger_solid', 'unlink', '@danger', box.accept, icon_size=12))
        lay.addLayout(buttons); box.resize(360, 140)
        if box.exec() == QDialog.Accepted:
            store.remove_account(acc['id'])
            self.c.changed.emit()
            self.refresh()


# ---------------------------------------------------------------- connect a new account

class ConnectAccountDialog(SocialDialog):
    def __init__(self, parent, controller):
        self.c = controller
        super().__init__(parent, 'Connect a new social media account',
                         'Choose which platform you want to sign into and start publishing clips to.', header_icon='plus', width=760)
        self.footer_rule.hide(); self.footer.parentWidget().hide()
        grid = QGridLayout(); grid.setSpacing(12); self.body.addLayout(grid)
        data = store.load()
        for index, plat in enumerate(store.PLATFORMS):
            accounts = store.linked(data, plat); ready = configured(plat, data)
            tile = frame(subtle=True); col = QVBoxLayout(tile); col.setContentsMargins(12, 14, 12, 12); col.setSpacing(8)
            mark = QWidget(); mark.setObjectName('flow'); mark.setFixedSize(52, 52); g = Glyph(plat, 44); g.setParent(mark); g.move(2, 2)
            badge = QLabel(mark); badge.setFixedSize(20, 20); badge.move(32, 32); badge.setAlignment(Qt.AlignCenter)
            badge.setProperty('badge', 'success' if accounts else 'accent' if ready else 'warning')
            badge.setPixmap(icon('check' if accounts else 'plus' if ready else 'settings', '@bg_panel').pixmap(12, 12))
            col.addWidget(mark, 0, Qt.AlignHCenter)
            col.addWidget(label(store.LABELS[plat], name='strong', size=12), 0, Qt.AlignHCenter)
            if accounts:
                col.addWidget(label(account_name(accounts[0]), tone='success', size=10), 0, Qt.AlignHCenter)
            elif not ready:
                col.addWidget(label('API keys needed', tone='warning', size=10), 0, Qt.AlignHCenter)
            else:
                col.addWidget(label(' ', size=10))
            if accounts:
                button = push('Add Account', 'soft', 'plus', callback=lambda _=False, p=plat: self.go(p, 'add'))
            elif ready:
                button = push('Connect', 'accent', 'plus', '@accent_text', lambda _=False, p=plat: self.go(p, 'connect'))
            else:
                button = push('Setup Keys', 'warning', 'settings', '@warning', lambda _=False, p=plat: self.keys(p))
            button.setLayoutDirection(Qt.RightToLeft if ready or accounts else Qt.LeftToRight)
            col.addWidget(button)
            grid.addWidget(tile, index // 5, index % 5)
        self.resize(760, 260)

    def go(self, platform, mode):
        self.accept(); self.c.connect(platform, mode, self.parent())

    def keys(self, platform):
        self.accept(); self.c.open_keys(platform, self.parent())


# ---------------------------------------------------------------- Social Accounts window

class SocialAccountsDialog(QDialog):
    def __init__(self, controller):
        super().__init__(controller.w)
        self.c = controller
        themed(self); self.setWindowTitle('Social Accounts'); self.setMinimumSize(420, 360); self.columns = 3
        root = QVBoxLayout(self); root.setContentsMargins(22, 18, 22, 18); root.setSpacing(14)
        head = QHBoxLayout(); head.setSpacing(16)
        text = QVBoxLayout(); text.setSpacing(4)
        text.addWidget(label('Social Accounts', name='h1'))
        text.addWidget(label('Connect <b>YouTube</b>, <b>TikTok</b>, <b>Instagram</b>, <b>Facebook</b>, and <b>X</b> via official '
                             '<b>OAuth 2.0</b> in your default browser (Chrome). Once authorized, Kinetic Cut stores a real publishing '
                             'token on this PC and uploads exports directly from inside the app — no manual browser dragging required.',
                             muted=True, size=12, wrap=True))
        head.addLayout(text, 1)
        buttons = QHBoxLayout(); buttons.setSpacing(8)
        buttons.addWidget(push('Analytics', 'soft', 'chart', '@text_main', self.c.open_analytics, 'Views, likes and growth of the posts made with Kinetic Cut'), 0, Qt.AlignTop)
        buttons.addWidget(push('API Keys Setup', 'outline', 'settings', '@accent', lambda: self.c.open_keys(None, self)), 0, Qt.AlignTop)
        buttons.addWidget(push('Connect Account', 'accent', 'plus', '@accent_text', lambda: ConnectAccountDialog(self, self.c).exec()), 0, Qt.AlignTop)
        head.addLayout(buttons)
        root.addLayout(head)
        self.notice = frame(notice='accent'); nr = QHBoxLayout(self.notice); nr.setContentsMargins(14, 8, 8, 8)
        self.notice_text = label('', size=12, wrap=True); nr.addWidget(self.notice_text, 1)
        nr.addWidget(push('', 'icon', 'x', '@text_sub', lambda: self.c.set_notice(''), icon_size=13))
        root.addWidget(self.notice)
        self.cards = QWidget(); self.grid = QGridLayout(self.cards); self.grid.setContentsMargins(0, 0, 0, 0); self.grid.setSpacing(12)
        root.addWidget(scroller(self.cards), 1)
        self.resize(980, 640)
        controller.changed.connect(self.refresh); controller.notice_changed.connect(self.show_notice)
        self.show_notice(controller.notice); self.refresh()

    def show_notice(self, text):
        self.notice_text.setText(text); self.notice.setVisible(bool(text))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        columns = 3 if self.width() >= 900 else 2 if self.width() >= 600 else 1
        if columns != self.columns:
            self.columns = columns; self.refresh()

    def refresh(self):
        clear(self.grid)
        data = store.load()
        for index, plat in enumerate(store.PLATFORMS):
            self.grid.addWidget(self.card(plat, data), index // self.columns, index % self.columns)
        for column in range(3):
            self.grid.setColumnStretch(column, 1 if column < self.columns else 0)
        self.grid.setRowStretch(math.ceil(len(store.PLATFORMS) / self.columns), 1)
        restyle(self)

    def card(self, plat: str, data: dict) -> QFrame:
        accounts = store.linked(data, plat); ready = configured(plat, data); busy = self.c.connecting == plat
        card = frame(card=True, linked=bool(accounts)); box = QVBoxLayout(card); box.setContentsMargins(16, 16, 16, 14); box.setSpacing(12)
        card.setMinimumHeight(150); card.setMinimumWidth(240); card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        top = QHBoxLayout(); top.setSpacing(12)
        top.addWidget(GlyphBadge(plat, 42, accounts[0] if accounts else None))
        text = QVBoxLayout(); text.setSpacing(2)
        text.addWidget(label(store.LABELS[plat], name='strong', size=14))
        if accounts:
            status = f'● {account_name(accounts[0])}' if len(accounts) == 1 else f'● {len(accounts)} accounts linked'
            stale = [a for a in accounts if needs_relink(a)]
            text.addWidget(label(status, tone='success', size=11, wrap=True))
            if stale:
                text.addWidget(label(f"⚠ {', '.join(account_name(a) for a in stale)} — sign-in expired, click Add Account to relink",
                                     tone='danger', size=11, wrap=True))
        elif ready:
            text.addWidget(label('OAuth Ready — click Connect', muted=True, size=11, wrap=True))
        else:
            text.addWidget(label('API keys needed — click Setup API Keys', tone='warning', size=11, wrap=True))
        top.addLayout(text, 1)
        pill = label(('Linked' if len(accounts) == 1 else f'{len(accounts)} Linked') if accounts else 'Ready' if ready else 'Setup')
        pill.setText(pill.text().upper()); pill.setProperty('pill', 'success' if accounts else 'accent' if ready else 'warning')
        top.addWidget(pill, 0, Qt.AlignTop)
        box.addLayout(top)
        if len(accounts) > 1:
            chips = FlowLayout(spacing=6)
            for acc in accounts:
                chips.addWidget(avatar_chip(acc))
            holder = QWidget(); holder.setObjectName('flow'); holder.setLayout(chips); box.addWidget(holder)
        if not accounts:
            box.addWidget(label(OAUTH_META[plat]['setup_hint'], muted=True, size=11, wrap=True))
        box.addStretch(1)
        actions = QHBoxLayout(); actions.setSpacing(8); actions.addStretch(1)
        if accounts:
            actions.addWidget(push('Disconnect', 'danger', 'unlink', '@danger', lambda _=False, p=plat: DisconnectDialog(self, self.c, p).exec(), icon_size=12))
            add = push('Adding…' if busy else 'Add Account', 'soft', 'plus', callback=lambda _=False, p=plat: self.c.connect(p, 'add', self), icon_size=12)
            add.setEnabled(not busy); actions.addWidget(add)
        elif ready:
            go = push('Opening…' if busy else 'Connect via Chrome', 'accent', 'link', '@accent_text', lambda _=False, p=plat: self.c.connect(p, 'connect', self), icon_size=12)
            go.setEnabled(not busy); actions.addWidget(go)
        else:
            actions.addWidget(push('Setup API Keys', 'warning', 'settings', '@warning', lambda _=False, p=plat: self.c.open_keys(p, self), icon_size=12))
        box.addLayout(actions)
        return card


# ---------------------------------------------------------------- Choose Account

class ChooseAccountDialog(SocialDialog):
    def __init__(self, parent, platform: str, accounts: list[dict], selected: list[str]):
        self.platform, self.accounts = platform, accounts
        self.draft = [i for i in selected if not any(a['id'] == i and needs_relink(a) for a in accounts)]
        name = store.LABELS[platform]
        super().__init__(parent, f'Choose {name} Account', '', platform=platform, width=440)
        self.grid = QGridLayout(); self.grid.setSpacing(10)
        holder = QWidget(); holder.setLayout(self.grid); self.grid.setContentsMargins(0, 0, 0, 0)
        self.body.addWidget(scroller(holder), 1)
        self.warning = frame(notice='warning'); wr = QHBoxLayout(self.warning); wr.setContentsMargins(10, 7, 10, 7); wr.setSpacing(8)
        mark = QLabel(); mark.setPixmap(icon('alert-circle', '@warning').pixmap(14, 14)); wr.addWidget(mark, 0, Qt.AlignTop)
        wr.addWidget(label(f'Posting identical clips to multiple {name} accounts at once can trigger duplicate-content suppression '
                           'on some platforms.', tone='warning', size=11, wrap=True), 1)
        self.body.addWidget(self.warning)
        self.footer.addWidget(push('Cancel', 'outline', callback=self.reject))
        self.footer.addWidget(push('Confirm', 'accent', 'check', '@accent_text', self.accept))
        self.render(); self.resize(440, 380)

    def toggle(self, account_id):
        if any(a['id'] == account_id and needs_relink(a) for a in self.accounts):
            return
        self.draft.remove(account_id) if account_id in self.draft else self.draft.append(account_id)
        self.render()

    def render(self):
        self.subtitle.setText(f'Click an account to toggle selection ({len(self.draft)} selected)'); self.subtitle.show()
        clear(self.grid)
        if not self.accounts:
            empty = frame(dashed=True); er = QVBoxLayout(empty); er.setContentsMargins(16, 22, 16, 22)
            er.addWidget(label(f'No {store.LABELS[self.platform]} accounts linked yet.', muted=True, size=12), 0, Qt.AlignCenter)
            self.grid.addWidget(empty, 0, 0, 1, 3)
        for index, acc in enumerate(self.accounts):
            active = acc['id'] in self.draft; stale = needs_relink(acc)
            tile = ClickFrame(lambda a=acc['id']: self.toggle(a)); tile.setProperty('tile', 'locked' if stale else 'active' if active else 'pick')
            tile.setAccessibleName(f"{account_name(acc)}{' (needs relink)' if stale else ' (selected)' if active else ''}")
            if stale:
                tile.setEnabled(False); tile.setToolTip((acc.get('health') or {}).get('detail') or 'Sign-in expired. Relink this account in Socials Linking.')
            col = QVBoxLayout(tile); col.setContentsMargins(10, 12, 10, 10); col.setSpacing(6)
            col.addWidget(Avatar(acc, 56, border=True), 0, Qt.AlignHCenter)
            name = label(account_name(acc), name='strong', size=12); name.setAlignment(Qt.AlignCenter); col.addWidget(name)
            if account_handle(acc):
                handle = label(account_handle(acc), muted=True, size=10); handle.setAlignment(Qt.AlignCenter); col.addWidget(handle)
            if stale:
                note = label('Needs relink', tone='danger', size=10); note.setAlignment(Qt.AlignCenter); col.addWidget(note)
            if active:
                check = QLabel(tile); check.setFixedSize(18, 18); check.setAlignment(Qt.AlignCenter)
                check.setStyleSheet('background:transparent;'); check.setPixmap(_check_dot(18)); check.move(10, 8)
                tile.check = check
            tile.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Maximum)
            self.grid.addWidget(tile, index // 3, index % 3, Qt.AlignTop)
        for column in range(3):
            self.grid.setColumnStretch(column, 1)
        self.grid.setRowStretch(max(1, math.ceil(len(self.accounts) / 3)), 1)
        self.warning.setVisible(len(self.draft) > 1)
        restyle(self)
        QTimer.singleShot(0, self._place_checks)

    def _place_checks(self):
        for tile in self.findChildren(ClickFrame):
            check = getattr(tile, 'check', None)
            if check is not None:
                check.move(tile.width() - 26, 8); check.raise_()


def _check_dot(size: int) -> QPixmap:
    """The accent circle with a tick that marks a chosen account."""
    from .theme_widgets import palette
    p = palette(); ratio = 2.0
    pix = QPixmap(round(size * ratio), round(size * ratio)); pix.fill(Qt.transparent); pix.setDevicePixelRatio(ratio)
    painter = QPainter(pix); painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor(p['accent'])); painter.setPen(Qt.NoPen); painter.drawEllipse(QRectF(0, 0, size, size))
    icon('check', p['accent_text']).paint(painter, 4, 4, size - 8, size - 8)
    painter.end()
    return pix


class ClickFrame(QFrame):
    def __init__(self, callback):
        super().__init__(); self.callback = callback; self.setCursor(Qt.PointingHandCursor); self.setFocusPolicy(Qt.StrongFocus)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()) and self.isEnabled():
            self.callback()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter) and self.isEnabled():
            self.callback(); return
        super().keyPressEvent(event)


# ---------------------------------------------------------------- Post or Schedule

def video_info(path: str, project=None) -> dict:
    info = {'name': Path(path).stem, 'duration': 0.0, 'width': 1080, 'height': 1920}
    if project is not None:
        try:
            duration = float(getattr(project, 'duration', 0) or 0)
        except (TypeError, ValueError):
            duration = 0.0
        info.update(duration=duration, width=project.settings.width, height=project.settings.height)
    return info


def aspect(width: int, height: int) -> str:
    divisor = math.gcd(int(width), int(height)) or 1
    return f'{int(width) // divisor}:{int(height) // divisor}'


def next_days(count: int = 8) -> list[dict]:
    today = dt.date.today()
    return [{'iso': (today + dt.timedelta(days=i)).isoformat(), 'short': 'Today' if i == 0 else (today + dt.timedelta(days=i)).strftime('%a'),
             'num': (today + dt.timedelta(days=i)).day, 'month': (today + dt.timedelta(days=i)).strftime('%b')} for i in range(count)]


def slot_in_past(iso_date: str, hhmm: str, now: dt.datetime | None = None) -> bool:
    try:
        when = dt.datetime.fromisoformat(f'{iso_date}T{hhmm}:00')
    except ValueError:
        return False
    return when <= (now or dt.datetime.now()) + dt.timedelta(minutes=1)


def _clock(ms: int) -> str:
    seconds = max(0, int(ms) // 1000)
    return f'{seconds // 60}:{seconds % 60:02d}'


class VideoPreview(QFrame):
    """The exported clip: play/pause, a scrub bar to any moment and the time. Nothing plays (no sound) until
    the user presses play or clicks the picture."""
    BAR = 34

    def __init__(self, path: str):
        super().__init__()
        self.path = path; self.player = None; self.scrubbing = False; self.resume = False
        self.setProperty('subtle', True); self.setFixedSize(235, 418 + self.BAR)
        lay = QVBoxLayout(self); lay.setContentsMargins(1, 1, 1, 1); lay.setSpacing(0)
        if os.environ.get('KINETIC_CUT_SILENT') == '1' or not Path(path).is_file():
            placeholder = label('MP4 Ready', muted=True, size=12); placeholder.setAlignment(Qt.AlignCenter); lay.addWidget(placeholder, 1)
            return
        from PySide6.QtMultimedia import QMediaPlayer
        from .audio_output import QAudioOutput
        from .qt_threads import settle_notify
        from PySide6.QtMultimediaWidgets import QVideoWidget
        from PySide6.QtWidgets import QSlider
        self.video = QVideoWidget(); self.video.setStyleSheet('background:#000;'); self.video.setCursor(Qt.PointingHandCursor)
        self.video.installEventFilter(self); lay.addWidget(self.video, 1)
        bar = QWidget(); bar.setObjectName('flow'); bar.setFixedHeight(self.BAR); row = QHBoxLayout(bar); row.setContentsMargins(6, 0, 8, 0); row.setSpacing(6)
        self.toggle = push('', 'icon', 'play', '@text_main', self.play_pause, 'Play / pause (Space)', 15); self.toggle.setFixedSize(26, 26)
        row.addWidget(self.toggle)
        self.scrub = QSlider(Qt.Horizontal); self.scrub.setObjectName('scrub'); self.scrub.setRange(0, 0); self.scrub.setAccessibleName('Playback position')
        self.scrub.setCursor(Qt.PointingHandCursor); row.addWidget(self.scrub, 1)
        self.time = label('0:00 / 0:00', muted=True, size=10); self.time.setFont(QFont('Consolas', 8)); row.addWidget(self.time)
        lay.addWidget(bar)
        self.player = settle_notify(QMediaPlayer(self)); self.audio = QAudioOutput(self); self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video); self.player.setSource(QUrl.fromLocalFile(path))
        self.player.mediaStatusChanged.connect(self._first_frame)
        self.player.durationChanged.connect(self._duration)
        self.player.positionChanged.connect(self._position)
        self.player.playbackStateChanged.connect(self._state)
        self.scrub.sliderPressed.connect(self._scrub_start); self.scrub.sliderReleased.connect(self._scrub_end)
        self.scrub.sliderMoved.connect(self._scrub_move); self.scrub.actionTriggered.connect(self._scrub_click)
        self.setFocusPolicy(Qt.StrongFocus)

    def set_width(self, width: int):
        self.setFixedSize(width, round(width * 16 / 9) + self.BAR)

    def eventFilter(self, watched, event):
        if self.player is not None and watched is self.video and event.type() == event.Type.MouseButtonRelease and event.button() == Qt.LeftButton:
            self.play_pause(); return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event):
        if self.player is not None and event.key() == Qt.Key_Space:
            self.play_pause(); return
        if self.player is not None and event.key() in (Qt.Key_Left, Qt.Key_Right):
            self.player.setPosition(max(0, self.player.position() + (5000 if event.key() == Qt.Key_Right else -5000))); return
        super().keyPressEvent(event)

    def _first_frame(self, status):
        from PySide6.QtMultimedia import QMediaPlayer
        if status == QMediaPlayer.LoadedMedia and self.player.playbackState() == QMediaPlayer.StoppedState:
            self.player.pause()
        elif status == QMediaPlayer.EndOfMedia:
            self.player.pause(); self.player.setPosition(0)

    def _duration(self, ms):
        self.scrub.setRange(0, max(0, int(ms))); self._position(self.player.position())

    def _position(self, ms):
        if not self.scrubbing:
            self.scrub.setValue(int(ms))
        self.time.setText(f'{_clock(ms)} / {_clock(self.player.duration())}')

    def _state(self, state):
        from PySide6.QtMultimedia import QMediaPlayer
        self.toggle.setIcon(icon('pause' if state == QMediaPlayer.PlayingState else 'play', '@text_main'))

    def _scrub_start(self):
        from PySide6.QtMultimedia import QMediaPlayer
        self.scrubbing = True; self.resume = self.player.playbackState() == QMediaPlayer.PlayingState
        self.player.pause()

    def _scrub_move(self, value):
        self.player.setPosition(int(value)); self.time.setText(f'{_clock(value)} / {_clock(self.player.duration())}')

    def _scrub_end(self):
        self.scrubbing = False; self.player.setPosition(self.scrub.value())
        if self.resume:
            self.player.play()

    def _scrub_click(self, action):
        from PySide6.QtWidgets import QAbstractSlider
        if not self.scrubbing and action in (QAbstractSlider.SliderPageStepAdd, QAbstractSlider.SliderPageStepSub):
            # Clicking the bar jumps straight to that moment instead of paging.
            from PySide6.QtWidgets import QStyle
            point = self.scrub.mapFromGlobal(self.cursor().pos())
            value = QStyle.sliderValueFromPosition(self.scrub.minimum(), self.scrub.maximum(), point.x(), self.scrub.width())
            QTimer.singleShot(0, lambda v=value: (self.scrub.setValue(v), self.player.setPosition(v)))

    def play_pause(self):
        from PySide6.QtMultimedia import QMediaPlayer
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def stop(self):
        if self.player is not None:
            self.player.stop()


class PublishDialog(QDialog):
    """Exported Clip — Post or Schedule (live-clipping PublishClipModal)."""

    progress_signal = Signal(str, object)
    outcome = Signal(str, str)  # status ('posted' / 'scheduled' / 'failed'), short summary

    def __init__(self, controller, video: str, info: dict):
        super().__init__(controller.w)
        self.c, self.video, self.info = controller, video, info
        themed(self); self.setWindowTitle('Exported Clip — Post or Schedule'); self.resize(940, 640); self.setMinimumSize(560, 420)
        data = store.load()
        self.selected, self.last = store.load_selection(data)
        stale = {a['id'] for a in store.linked(data) if needs_relink(a)}
        self.selected = [i for i in self.selected if i not in stale]
        from .social_publish import default_hashtags
        # The chips from last time exactly as the user left them (also after removing some); defaults only the first time.
        self.hashtags = list(data.get('hashtags') or []) if data.get('hashtags_saved') else default_hashtags(data.get('hashtags') or [])
        self.overrides: dict[str, str] = {}  # socials with their own text; the rest follow the main one
        self.tab = 'main'
        self.caption_text = f"{info['name']} {' '.join(self.hashtags)}".strip()
        self.step = 'compose'; self.error = ''; self.progress: dict[str, dict] = {}; self.publish_accounts: list[dict] = []
        self.sched_date, self.sched_time = self.initial_schedule(data)
        self.progress_signal.connect(self.on_progress)

        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)
        head = QFrame(); head.setObjectName('header'); hr = QHBoxLayout(head); hr.setContentsMargins(20, 14, 14, 14); hr.setSpacing(10)
        self.head_icon = QLabel(); self.head_icon.setFixedSize(32, 32); self.head_icon.setAlignment(Qt.AlignCenter); self.head_icon.setProperty('pill', 'accent')
        hr.addWidget(self.head_icon)
        text = QVBoxLayout(); text.setSpacing(1)
        self.title = label('', name='h2'); text.addWidget(self.title)
        duration = f"{round(info['duration'])}s • " if info.get('duration') else ''
        text.addWidget(label(f"{info['name']} • {duration}{info['width']}×{info['height']} {aspect(info['width'], info['height'])} MP4 Ready", muted=True, size=11))
        hr.addLayout(text, 1); hr.addWidget(push('', 'icon', 'x', '@text_sub', self.reject, 'Close', 16), 0, Qt.AlignTop)
        root.addWidget(head); root.addWidget(rule())

        body = QWidget(); br = QHBoxLayout(body); br.setContentsMargins(20, 18, 20, 16); br.setSpacing(20)
        left = QVBoxLayout(); left.setSpacing(10)
        self.preview = VideoPreview(video); left.addWidget(self.preview, 0, Qt.AlignHCenter)
        show = push('Show Exported MP4', 'success', 'external', '@success', self.show_file, icon_size=13); show.setFixedWidth(235); self.show_button = show
        left.addWidget(show, 0, Qt.AlignHCenter); left.addStretch(1)
        br.addLayout(left)
        right = QVBoxLayout(); right.setSpacing(14)
        self.content = QWidget(); self.content_layout = QVBoxLayout(self.content); self.content_layout.setContentsMargins(0, 0, 4, 0); self.content_layout.setSpacing(14)
        area = scroller(self.content); area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded); right.addWidget(area, 1)
        right.addWidget(rule())
        self.foot = QHBoxLayout(); self.foot.setSpacing(8); right.addLayout(self.foot)
        br.addLayout(right, 1)
        root.addWidget(body, 1)
        controller.changed.connect(self.accounts_changed)
        self.render()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        width = 235 if self.width() >= 820 else 140
        if self.preview.width() != width:
            self.preview.set_width(width); self.show_button.setFixedWidth(width)

    # ---- state
    def data(self) -> dict:
        return store.load()

    def selected_accounts(self, data=None) -> list[dict]:
        data = data or self.data()
        by_id = {a['id']: a for a in store.linked(data) if not needs_relink(a)}
        return [by_id[i] for i in self.selected if i in by_id]

    def initial_schedule(self, data) -> tuple[str, str]:
        days = next_days(); slots = self.time_slots(data)
        today = [t for t in slots if not slot_in_past(days[0]['iso'], t)]
        return (days[0]['iso'], today[0]) if today else (days[1]['iso'], slots[0] if slots else '08:30')

    def time_slots(self, data=None) -> list[str]:
        data = data or self.data()
        return sorted(set([*(data.get('posting_times') or store.DEFAULT_POSTING_TIMES), '12:00', '18:00']))

    def update_selection(self, ids, last=None):
        self.selected = list(dict.fromkeys(ids))
        if last is not None:
            self.last = last
        store.save_selection(self.selected, self.last)

    def accounts_changed(self):
        valid = {a['id'] for a in store.linked(self.data()) if not needs_relink(a)}
        self.selected = [i for i in self.selected if i in valid]
        if self.step != 'publishing':
            if self.step == 'schedule' and not valid:
                self.step = 'compose'
            self.render()

    # ---- actions
    def toggle_platform(self, plat):
        data = self.data(); linked = [a for a in store.linked(data, plat) if not needs_relink(a)]
        if not linked:
            return
        self.error = ''
        ids = {a['id'] for a in linked}
        current = [i for i in self.selected if i in ids]
        if current:
            self.update_selection([i for i in self.selected if i not in ids], {**self.last, plat: current})
        else:
            remembered = [i for i in self.last.get(plat, []) if i in ids]
            add = remembered or [linked[0]['id']]
            self.update_selection([*self.selected, *add], {**self.last, plat: add})
        self.render()

    def choose(self, plat):
        data = self.data()
        accounts = store.linked(data, plat)
        dialog = ChooseAccountDialog(self, plat, accounts, [a['id'] for a in accounts if a['id'] in self.selected])
        if dialog.exec() == QDialog.Accepted:
            chosen = dialog.draft
            self.update_selection(store.apply_platform_selection(self.selected, plat, chosen, data),
                                  {**self.last, plat: chosen} if chosen else self.last)
            self.render()

    def connect_platform(self, plat):
        self.error = ''
        if not configured(plat):
            self.c.open_keys(plat, self)
        else:
            self.c.connect(plat, 'connect', self)
        self.render()

    # ---- the text: one main text, and own texts for the socials the user edited
    def chosen_platforms(self, accounts=None) -> list[str]:
        accounts = self.selected_accounts() if accounts is None else accounts
        return [p for p in store.PLATFORMS if any(a['platform'] == p for a in accounts)]

    def editing(self, accounts=None) -> str:
        """What the box shows: 'main' or a platform. With one social there are no tabs, so its own text is the text."""
        platforms = self.chosen_platforms(accounts)
        if len(platforms) == 1:
            return platforms[0] if platforms[0] in self.overrides else 'main'
        return self.tab if self.tab in platforms else 'main'

    def text_for(self, plat) -> str:
        """What this platform would post."""
        from .social_publish import strip_hashtags_for_x
        if self.overrides.get(plat, '').strip():
            return self.overrides[plat]
        return strip_hashtags_for_x(self.caption_text) if plat == 'x' else self.caption_text

    def usage(self, plat, accounts) -> tuple[int, int]:
        from .social_text import length, limit
        return length(plat, self.text_for(plat)), limit(plat, [a for a in accounts if a['platform'] == plat])

    def too_long(self, accounts=None) -> list[tuple[str, int, int]]:
        accounts = self.selected_accounts() if accounts is None else accounts
        rows = [(p, *self.usage(p, accounts)) for p in self.chosen_platforms(accounts)]
        return [row for row in rows if row[1] > row[2]]

    @staticmethod
    def over_text(plat, used, most) -> str:
        from .social_text import WHAT
        return f"{store.LABELS[plat]}: {used - most:,} over the {most:,}-character {WHAT.get(plat, 'caption')} limit."

    def open_tab(self, plat):
        self.tab = plat; self.render(); self.focus_text()

    def focus_text(self, position=None):
        cursor = self.caption.textCursor(); size = len(self.caption.toPlainText().encode('utf-16-le')) // 2
        cursor.setPosition(size if position is None else min(position, size)); self.caption.setTextCursor(cursor); self.caption.setFocus()

    def caption_changed(self):
        text = self.caption.toPlainText(); target = self.editing()
        if target == 'main':
            self.caption_text = text
        elif target in self.overrides or text != self.text_for(target):  # typing in a social's tab gives it its own text
            self.overrides[target] = text
        self.update_texts()

    def use_main_text(self, plat):
        self.overrides.pop(plat, None); self.render(); self.focus_text()

    def fit_youtube(self):
        from .social_text import fit_youtube
        fitted = fit_youtube(self.text_for('youtube'))
        if fitted:
            if len(self.chosen_platforms()) == 1 and 'youtube' not in self.overrides:
                self.caption_text = fitted
            else:
                self.overrides['youtube'] = fitted; self.tab = 'youtube'
            self.render(); self.focus_text()

    def add_tag(self):
        """Save what was typed (one tag, or several with spaces or commas) and put it in the headline box."""
        import re
        from .social_publish import clean_tag, hashtags_in
        tags = [tag for tag in map(clean_tag, re.split(r'[\s,#]+', self.tag_input.text())) if tag]
        if not tags:
            self.tag_input.setFocus(); return
        for tag in tags:
            if tag not in self.hashtags:
                self.hashtags.append(tag)
            if tag not in (t.lower() for t in hashtags_in(self.caption_text)):
                self.caption_text = f'{self.caption_text.strip()} {tag}'.strip()
            own = self.overrides.get(self.editing())
            if own is not None and tag not in (t.lower() for t in hashtags_in(own)):
                self.overrides[self.editing()] = f'{own.strip()} {tag}'.strip()
        self.tag_input.clear(); self.remember_tags(); self.render(focus_tag=True)

    def remove_tag(self, tag):
        from .social_publish import remove_hashtag
        self.hashtags = [t for t in self.hashtags if t != tag]
        self.caption_text = remove_hashtag(self.caption_text, tag)
        self.overrides = {plat: remove_hashtag(text, tag) for plat, text in self.overrides.items()}
        self.remember_tags(); self.render()

    def copy_caption(self):
        QGuiApplication.clipboard().setText(self.caption.toPlainText())
        self.copy_button.setText('Copied!'); self.copy_button.setIcon(icon('check', '@accent_ink'))
        QTimer.singleShot(1800, lambda: self.copy_button.isVisible() and (self.copy_button.setText('Copy'), self.copy_button.setIcon(icon('copy', '@accent_ink'))))

    def show_file(self):
        target = Path(self.video)
        if target.is_file():
            subprocess.Popen(['explorer', '/select,', str(target)])
        elif target.parent.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.parent)))

    def remember_tags(self):
        tags = list(self.hashtags)
        store.update(lambda data: data.update(hashtags=tags, hashtags_saved=True))

    def platform_captions(self, accounts=None) -> dict:
        platforms = {a['platform'] for a in (accounts if accounts is not None else self.selected_accounts())}
        return {plat: text for plat, text in self.overrides.items() if plat in platforms and text.strip()}

    def post_now(self):
        accounts = self.selected_accounts()
        if not accounts or self.too_long():
            return
        self.error = ''; self.remember_tags()
        self.publish_accounts = accounts; self.step = 'publishing'; self.busy = True
        self.progress = {a['id']: {'status': 'uploading', 'detail': f"Uploading MP4 to {store.LABELS[a['platform']]} ({account_name(a)})..."} for a in accounts}
        self.render()
        from .social_publish import publish_to_accounts
        self.c.run(publish_to_accounts, self.video, [a['id'] for a in accounts], self.caption_text,
                   progress=self.safe_progress, captions=self.platform_captions(accounts),
                   done=self.published, failed=self.publish_failed)

    def safe_progress(self, account_id, entry):
        """Called from the upload thread; the window may have been closed meanwhile."""
        try:
            self.progress_signal.emit(account_id, entry)
        except RuntimeError:
            pass

    def show_upload(self, account_id):
        """The moving parts of one uploading row, updated in place so the window is not rebuilt at every percent."""
        state = self.progress[account_id]; detail, bar, pill = self.upload_rows[account_id]; percent = state.get('percent', 0)
        detail.setText(state['detail']); bar.setValue(percent); pill.setText('Processing' if percent >= 100 else f'{percent}%')

    def on_progress(self, account_id, entry):
        status = {'published': 'done', 'scheduled_cloud': 'done', 'failed': 'failed', 'uploading': 'uploading'}.get(entry.get('status'), 'queued')
        before = self.progress.get(account_id, {}).get('status')
        self.progress[account_id] = {'status': status, 'detail': entry.get('detail', ''), 'post_url': entry.get('post_url', ''), 'percent': entry.get('percent', 0)}
        if self.step == 'publishing' and status == before == 'uploading' and account_id in getattr(self, 'upload_rows', {}):
            self.show_upload(account_id)
        elif self.step == 'publishing':
            self.render()

    def published(self, results):
        self.busy = False; self.c.stats_changed.emit()
        for account_id, entry in (results or {}).items():
            self.on_progress(account_id, entry)
        ok = sum(e.get('status') in ('published', 'scheduled_cloud') for e in (results or {}).values())
        self.c.message(f'Posted to {ok} of {len(results or {})} social account(s).')
        total = len(results or {})
        self.outcome.emit('posted' if ok else 'failed', f'Posted to {ok} of {total} account{"s" if total != 1 else ""}' if ok else 'Post failed')

    def publish_failed(self, message):
        self.busy = False
        for account_id in self.progress:
            if self.progress[account_id]['status'] != 'done':
                self.progress[account_id] = {'status': 'failed', 'detail': message or 'Direct API publish failed.'}
        self.render()

    def go_schedule(self):
        if self.selected_accounts() and not self.too_long():
            self.step = 'schedule'; self.render()

    def confirm_schedule(self):
        accounts = self.selected_accounts()
        if not accounts:
            self.error = 'Connect and select at least one social account before scheduling.'; self.render(); return
        if over := self.too_long():
            self.error = ' '.join(self.over_text(*row) for row in over); self.render(); return
        if slot_in_past(self.sched_date, self.sched_time):
            self.error = 'Selected time has already passed. Please choose an upcoming time slot.'; self.render(); return
        self.error = ''; self.saving = True; self.remember_tags(); self.render()
        when = dt.datetime.fromisoformat(f'{self.sched_date}T{self.sched_time}:00').astimezone()
        from .social_publish import schedule_post
        self.c.run(schedule_post, self.video, [a['id'] for a in accounts], self.caption_text, when,
                   captions=self.platform_captions(accounts), done=self.scheduled, failed=self.schedule_failed)

    def scheduled(self, post):
        self.saving = False
        self.c.scheduled_changed()
        failed = [r.get('detail', '') for r in (post or {}).get('per_account', {}).values() if r.get('status') == 'failed']
        if post and post.get('status') == 'failed':
            self.error = 'Could not schedule: ' + ' | '.join(failed)[:300]; self.render(); return
        self.c.message(f'Scheduled for {self.sched_date} at {self.sched_time}.' + (f' {len(failed)} account(s) failed.' if failed else ''))
        when = dt.datetime.fromisoformat(f'{self.sched_date}T{self.sched_time}:00')
        self.outcome.emit('scheduled', f"Scheduled {when.strftime('%a %d %b, %H:%M')}")
        self.accept()

    def schedule_failed(self, message):
        self.saving = False
        self.error = message or 'Could not schedule post. Ensure your social accounts are connected.'; self.render()

    def reject(self):
        self.preview.stop(); super().reject()

    def accept(self):
        self.preview.stop(); super().accept()

    # ---- rendering
    def render(self, focus_tag=False):
        data = self.data(); typing = self.step == 'compose' and hasattr(self, 'caption') and self.caption.hasFocus()
        caret = self.caption.textCursor().position() if typing else 0
        titles = {'compose': ('Exported Clip — Post or Schedule', 'send'), 'schedule': ('Schedule Clip Post (Next 7 Days)', 'calendar'),
                  'publishing': ('Publishing to Selected Socials', 'send')}
        self.title.setText(titles[self.step][0]); self.head_icon.setPixmap(icon(titles[self.step][1], '@accent_ink').pixmap(16, 16))
        clear(self.content_layout); clear(self.foot)
        getattr(self, 'render_' + self.step)(data)
        self.content_layout.addStretch(1)
        self.render_footer(data)
        restyle(self)
        if typing and self.step == 'compose':  # an account check finished while the user was typing
            self.focus_text(caret)
        if focus_tag and hasattr(self, 'tag_input'):
            self.tag_input.setFocus()

    def render_compose(self, data):
        linked_all = store.linked(data); selected = self.selected_accounts(data)
        section = QVBoxLayout(); section.setSpacing(8)
        top = QHBoxLayout(); top.addWidget(label('Select Linked Socials to Post To', name='strong', size=12)); top.addStretch(1)
        if self.c.checking:
            top.addWidget(label('Checking accounts…', tone='info', size=10))
        top.addWidget(label(f"{len(selected)} account{'' if len(selected) == 1 else 's'} selected • {len(linked_all)} linked", muted=True, size=11))
        section.addLayout(top)
        if not linked_all:
            warn = frame(notice='warning'); wr = QHBoxLayout(warn); wr.setContentsMargins(12, 8, 8, 8); wr.setSpacing(8)
            mark = QLabel(); mark.setPixmap(icon('lock', '@warning').pixmap(14, 14)); wr.addWidget(mark)
            wr.addWidget(label('No social accounts linked yet. Connect at least one account below to enable posting & scheduling.', tone='warning', size=11, wrap=True), 1)
            wr.addWidget(push('Social Accounts', 'warning', 'link', '@warning', lambda: (self.reject(), self.c.open_accounts()), icon_size=12))
            section.addWidget(warn)
        grid = QGridLayout(); grid.setSpacing(8)
        for index, plat in enumerate(store.PLATFORMS):
            every = store.linked(data, plat); linked = [a for a in every if not needs_relink(a)]; stale = [a for a in every if needs_relink(a)]
            chosen = [a for a in selected if a['platform'] == plat]
            tile = ClickFrame(lambda p=plat: self.toggle_platform(p))
            tile.setProperty('tile', 'locked' if not linked else 'active' if chosen else 'idle'); tile.setEnabled(bool(linked))
            tile.setMinimumHeight(104)
            tile.setAccessibleName(f"{store.LABELS[plat]}{'' if linked else ' (relink required)' if stale else ' (link required)'}")
            tile.setToolTip(f"Toggle {store.LABELS[plat]} ({', '.join(account_name(a) for a in chosen) or 'Click to select'})" if linked
                            else f"{', '.join(account_name(a) for a in stale)}: sign-in expired or was revoked. Relink to post." if stale
                            else f'Connect {store.LABELS[plat]} first to select it')
            col = QVBoxLayout(tile); col.setContentsMargins(6, 10, 6, 8); col.setSpacing(3)
            mark = Glyph(plat, 32)
            if not linked:
                effect = QGraphicsOpacityEffect(mark); effect.setOpacity(0.45); mark.setGraphicsEffect(effect)
            col.addWidget(mark, 0, Qt.AlignHCenter)
            col.addWidget(label(store.LABELS[plat], name='strong', size=11), 0, Qt.AlignHCenter)
            if not linked:
                col.addWidget(label('Relink required' if stale else 'Link required', tone='danger' if stale else '', muted=not stale, size=9), 0, Qt.AlignHCenter)
            elif not chosen:
                col.addWidget(label('Connected', tone='success', size=9), 0, Qt.AlignHCenter)
            else:
                for acc in chosen[:2]:
                    line = QHBoxLayout(); line.setSpacing(3); line.addStretch(1)
                    name = label(account_name(acc), tone='success', size=10); name.setMaximumWidth(110); line.addWidget(name)
                    line.addWidget(Avatar(acc, 14, letters=1)); line.addStretch(1); col.addLayout(line)
                if len(chosen) > 2:
                    col.addWidget(label(f'+{len(chosen) - 2} more', muted=True, size=9), 0, Qt.AlignHCenter)
            if linked and stale:
                col.addWidget(label(f'{len(stale)} needs relink', tone='warning', size=9), 0, Qt.AlignHCenter)
            if plat == 'x' and linked:
                credits = next(((a.get('health') or {}).get('credits') for a in linked if 'credits' in (a.get('health') or {})), None)
                if credits is not None:
                    note = label(f'API credits ${credits:.2f}' if credits > 0 else 'No API credits', tone='' if credits > 0 else 'danger',
                                 muted=credits > 0, size=9)
                    note.setToolTip('Your X developer account balance. X charges per post (about $0.015 each at the time of writing); '
                                    'posts fail when the balance runs out.')
                    col.addWidget(note, 0, Qt.AlignHCenter)
            col.addStretch(1)
            corner = QLabel(tile); corner.setFixedSize(16, 16)
            if chosen:
                corner.setPixmap(_check_dot(16))
            elif stale and not linked:
                corner.setPixmap(icon('alert-circle', '@danger').pixmap(12, 12)); corner.setAlignment(Qt.AlignCenter)
            elif not linked:
                corner.setPixmap(icon('lock', '@text_sub').pixmap(11, 11)); corner.setAlignment(Qt.AlignCenter)
            tile.corner = corner
            cell = QVBoxLayout(); cell.setSpacing(4); cell.addWidget(tile, 1)
            if linked:
                cell.addWidget(push('Choose Account', 'mini', callback=lambda _=False, p=plat: self.choose(p)))
            else:
                busy = self.c.connecting == plat
                text = 'Connecting…' if busy else 'Relink' if stale else 'Connect'
                button = push(text, 'mini_accent', 'link' if stale else 'plus', callback=lambda _=False, p=plat: self.connect_platform(p), icon_size=10)
                button.setEnabled(not busy); cell.addWidget(button)
            grid.addLayout(cell, 0, index); grid.setColumnStretch(index, 1)
        section.addLayout(grid)
        if self.error:
            section.addWidget(self.error_box())
        self.content_layout.addLayout(section)
        QTimer.singleShot(0, self._place_corners)

        box = QVBoxLayout(); box.setSpacing(6)
        target = self.editing(selected); platforms = self.chosen_platforms(selected)
        top = QHBoxLayout(); top.addWidget(label('Post Headline & Hashtags', name='strong', size=12), 1)
        self.chars = label('', muted=True, size=11); top.addWidget(self.chars)
        self.emoji_button = self.emoji_for(lambda: self.caption); top.addWidget(self.emoji_button)
        self.copy_button = push('Copy', 'link', 'copy', '@accent_ink', self.copy_caption, icon_size=12); top.addWidget(self.copy_button)
        box.addLayout(top)
        self.tabs = {}
        if len(platforms) > 1:
            row = FlowLayout(spacing=6)
            for plat in ('main', *platforms):
                row.addWidget(self.text_tab(plat))
            holder = QWidget(); holder.setObjectName('flow'); holder.setLayout(row); holder.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred); box.addWidget(holder)
        self.caption = QPlainTextEdit(self.caption_text if target == 'main' else self.overrides.get(target, self.text_for(target))); self.caption.setProperty('social', True)
        self.caption.setPlaceholderText('Headline #gaming #funny...'); self.caption.setFixedHeight(92)
        self.caption.setAccessibleName('Post headline and hashtags' if target == 'main' else f'{store.LABELS[target]} text'); self.caption.textChanged.connect(self.caption_changed)
        box.addWidget(self.caption)
        notes = QHBoxLayout(); self.text_note = label('', muted=True, size=10, wrap=True); notes.addWidget(self.text_note, 1)
        self.main_button = push('Use Main Text', 'link', 'refresh', '@accent_ink', lambda _=False: self.use_main_text(self.editing()), 'Drop this separate text and follow the main text again', 11)
        notes.addWidget(self.main_button, 0, Qt.AlignTop); box.addLayout(notes)
        self.over_box = frame(notice='danger'); over = QHBoxLayout(self.over_box); over.setContentsMargins(10, 6, 8, 6); over.setSpacing(8)
        self.over_label = label('', tone='danger', size=11, wrap=True); over.addWidget(self.over_label, 1)
        self.fit_button = push('Keep Hashtags That Fit', 'outline', callback=self.fit_youtube, tooltip='Leave out the hashtags that do not fit in the YouTube title'); over.addWidget(self.fit_button)
        self.edit_button = push('', 'outline'); self.edit_button.clicked.connect(lambda: self.open_tab(self.over_first)); over.addWidget(self.edit_button)
        box.addWidget(self.over_box)
        box.addWidget(label('Saved hashtags — put in this box automatically on every new post', muted=True, size=10))
        tags = FlowLayout(spacing=6)
        for tag in self.hashtags:
            chip = frame(chip=True); cr = QHBoxLayout(chip); cr.setContentsMargins(8, 2, 5, 2); cr.setSpacing(4)
            cr.addWidget(label(tag, size=11))
            remove = push('', 'tag_x', 'x', '@text_sub', lambda _=False, t=tag: self.remove_tag(t), f'Remove {tag} from the saved hashtags and this post', 10); remove.setFixedSize(14, 14)
            cr.addWidget(remove); tags.addWidget(chip)
        self.tag_input = QLineEdit(); self.tag_input.setProperty('social', True); self.tag_input.setProperty('tag', True)
        self.tag_input.setPlaceholderText('new hashtag'); self.tag_input.setFixedWidth(110); self.tag_input.setAccessibleName('Add hashtag')
        self.tag_input.addAction(icon('hash', '@text_sub'), QLineEdit.LeadingPosition); self.tag_input.returnPressed.connect(self.add_tag)
        tags.addWidget(self.tag_input)
        self.tag_add = push('Add', 'mini_accent', 'plus', '@text_main', lambda _=False: self.add_tag(), 'Save this hashtag (Enter)', 10)
        self.tag_add.setFixedHeight(self.tag_input.sizeHint().height()); self.tag_add.setEnabled(False)
        self.tag_input.textChanged.connect(lambda text: self.tag_add.setEnabled(any(c.isalnum() for c in text)))
        tags.addWidget(self.tag_add)
        holder = QWidget(); holder.setObjectName('flow'); holder.setLayout(tags); holder.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred); box.addWidget(holder)
        self.content_layout.addLayout(box)
        if any(a['platform'] == 'tiktok' for a in selected):
            self.tiktok_draft = QCheckBox('Send to TikTok drafts'); self.tiktok_draft.setChecked(not data.get('tiktok_direct'))
            self.tiktok_draft.toggled.connect(lambda on: store.update(lambda d: d.__setitem__('tiktok_direct', not on)))
            self.content_layout.addWidget(self.tiktok_draft)
            self.content_layout.addWidget(label('You finish the post in the TikTok app: paste the caption with Copy, add a sound, then publish. '
                                                'Posting straight to TikTok stays private until TikTok has audited your developer app.', muted=True, size=10, wrap=True))
        self.update_texts(selected)

    def text_tab(self, plat) -> QFrame:
        name = 'Main Text' if plat == 'main' else store.LABELS[plat]
        tab = ClickFrame(lambda: self.open_tab(plat)); tab.setAccessibleName(f'{name} text')
        row = QHBoxLayout(tab); row.setContentsMargins(9, 5, 9, 5); row.setSpacing(6)
        if plat != 'main':
            row.addWidget(Glyph(plat, 14))
        row.addWidget(label(name, name='strong', size=11))
        tab.count = label('', muted=True, size=10); tab.count.setVisible(plat != 'main'); row.addWidget(tab.count)
        self.tabs[plat] = tab; return tab

    def emoji_for(self, editor) -> QPushButton:
        button = push('', 'icon', 'smile', '@text_sub', tooltip='Insert emoji', icon_size=15); button.setAccessibleName('Insert emoji')

        def show():
            from .emoji_picker import EmojiPicker
            self.emoji_picker = EmojiPicker(editor(), lambda w: set_ui_style(w, QSS)); self.emoji_picker.open_at(button)
        button.clicked.connect(show)
        return button

    def _place_corners(self):
        for tile in self.content.findChildren(ClickFrame):
            corner = getattr(tile, 'corner', None)
            if corner is not None:
                corner.move(tile.width() - 22, 6); corner.raise_()

    def update_texts(self, selected=None):
        """Counters, notes and the post buttons after every keystroke, without rebuilding the window."""
        selected = self.selected_accounts() if selected is None else selected
        platforms = self.chosen_platforms(selected); target = self.editing(selected); over = self.too_long(selected); long = {row[0] for row in over}
        for plat, tab in self.tabs.items():
            state = ('open_over' if plat in long else 'open') if plat == target else 'over' if plat in long else 'idle'
            if tab.property('tab') != state:
                restyle(tab, tab=state)
            if plat != 'main':
                used, most = self.usage(plat, selected); tab.count.setText(f'{used:,}/{most:,}'); restyle(tab.count, tone='danger' if plat in long else '')
                tab.setToolTip(f"{store.LABELS[plat]}: {used:,} of {most:,} characters. {'Has its own text.' if self.overrides.get(plat, '').strip() else 'Uses the main text.'}")
        shown = platforms[0] if len(platforms) == 1 else ''  # with tabs, each tab shows its own count
        self.chars.setVisible(bool(shown))
        if shown:
            used, most = self.usage(shown, selected); self.chars.setText(f'{used:,} / {most:,}'); restyle(self.chars, tone='danger' if shown in long else '')
        self.text_note.setText(self.text_hint(target, platforms)); self.main_button.setVisible(target in self.overrides)
        self.over_box.setVisible(bool(over))
        if over:
            from .social_text import fit_youtube
            self.over_label.setText('\n'.join(self.over_text(*row) for row in over)); self.over_first = over[0][0]
            self.fit_button.setVisible('youtube' in long and bool(fit_youtube(self.text_for('youtube'))))
            self.edit_button.setText(f'Edit {store.LABELS[self.over_first]} Text'); self.edit_button.setVisible(len(platforms) > 1 and target != self.over_first)
        problem = ' '.join(self.over_text(*row) for row in over)
        for button, tip in getattr(self, 'post_buttons', []):
            button.setEnabled(bool(selected) and not over); button.setToolTip(problem or tip)

    def text_hint(self, target, platforms) -> str:
        youtube = 'The first line and the hashtags are the YouTube title. Extra lines go in its description.'
        x = 'X posts this without the hashtags.'
        if target == 'main':
            if len(platforms) == 1:
                return youtube if platforms == ['youtube'] else x if platforms == ['x'] else ''
            return ('Every social uses this text until you edit it in its own tab. ' if platforms else '') + (youtube if 'youtube' in platforms or not platforms else '')
        name = store.LABELS[target]
        if target in self.overrides:
            return f'Only {name} gets this text, exactly as written.' if self.overrides[target].strip() else f'Empty, so {name} gets the main text.'
        return f"Follows the main text{' without its hashtags' if target == 'x' else ''}. Type here to change it for {name} only."

    def error_box(self) -> QFrame:
        box = frame(notice='danger'); br = QHBoxLayout(box); br.setContentsMargins(10, 6, 10, 6)
        br.addWidget(label(self.error, tone='danger', size=11, wrap=True)); return box

    def render_schedule(self, data):
        selected = self.selected_accounts(data)
        top = QHBoxLayout(); text = QVBoxLayout(); text.setSpacing(1)
        text.addWidget(label('Choose Day (Today + Next 7 Days)', name='strong', size=12))
        posting = ', '.join(f"{store.LABELS[a['platform']]} ({account_name(a)})" for a in selected) or 'None'
        text.addWidget(label(f'Posting to: {posting}', muted=True, size=11, wrap=True)); top.addLayout(text, 1)
        top.addWidget(push('← Edit Caption && Socials', 'outline', callback=lambda: (setattr(self, 'step', 'compose'), self.render())), 0, Qt.AlignTop)
        self.content_layout.addLayout(top)
        days = QGridLayout(); days.setSpacing(8)
        for index, day in enumerate(next_days()):
            active = day['iso'] == self.sched_date
            tile = ClickFrame(lambda d=day['iso']: (setattr(self, 'sched_date', d), self.render())); tile.setProperty('tile', 'active' if active else 'idle')
            col = QVBoxLayout(tile); col.setContentsMargins(4, 10, 4, 10); col.setSpacing(0)
            for text_value, kwargs in ((day['short'].upper(), dict(muted=True, size=10, bold=True)), (str(day['num']), dict(size=18, bold=True)),
                                       (day['month'], dict(muted=True, size=10))):
                item = label(text_value, **kwargs); item.setAlignment(Qt.AlignCenter); col.addWidget(item)
            tile.setAccessibleName(f"{day['short']} {day['num']} {day['month']}")
            days.addWidget(tile, index // 4, index % 4)
        self.content_layout.addLayout(days)
        times = QVBoxLayout(); times.setSpacing(8)
        row = QHBoxLayout(); clock = QLabel(); clock.setPixmap(icon('clock', '@accent').pixmap(14, 14)); row.addWidget(clock)
        row.addWidget(label('Select Posting Time', name='strong', size=12)); row.addStretch(1)
        edit = QTimeEdit(QTime.fromString(self.sched_time, 'HH:mm')); edit.setDisplayFormat('HH:mm'); edit.setProperty('social', True)
        edit.setAccessibleName('Posting time'); edit.timeChanged.connect(self.custom_time); row.addWidget(edit)
        times.addLayout(row)
        slots = [t for t in self.time_slots(data) if not slot_in_past(self.sched_date, t)]
        grid = QGridLayout(); grid.setSpacing(6)
        if not slots:
            empty = frame(dashed=True); er = QVBoxLayout(empty); er.setContentsMargins(8, 9, 8, 9)
            er.addWidget(label('All preset slots for today have passed — pick a custom future time above or choose tomorrow.', muted=True, size=11, wrap=True), 0, Qt.AlignCenter)
            grid.addWidget(empty, 0, 0, 1, 5)
        for index, slot in enumerate(slots):
            button = push(slot, 'slot', callback=lambda _=False, t=slot: self.set_time(t)); button.setProperty('active', slot == self.sched_time)
            grid.addWidget(button, index // 5, index % 5)
        times.addLayout(grid)
        if slot_in_past(self.sched_date, self.sched_time):
            warn = frame(notice='warning'); wr = QHBoxLayout(warn); wr.setContentsMargins(10, 6, 10, 6)
            wr.addWidget(label('This time has already passed today. Choose an upcoming time or another day.', tone='warning', size=11, wrap=True)); times.addWidget(warn)
        self.content_layout.addLayout(times)
        if self.error:
            self.content_layout.addWidget(self.error_box())
        info = frame(subtle=True); ir = QVBoxLayout(info); ir.setContentsMargins(12, 10, 12, 10)
        ir.addWidget(label(f'Scheduled for <b>{self.sched_date}</b> at <b>{self.sched_time}</b>. YouTube Shorts & Facebook Reels schedule directly on the '
                           'platform cloud (they post even if your PC is off); TikTok, Instagram Reels & X upload automatically while Kinetic Cut is open.',
                           muted=True, size=11, wrap=True))
        self.content_layout.addWidget(info)

    def set_time(self, value):
        self.error = ''; self.sched_time = value; self.render()

    def custom_time(self, value: QTime):
        self.error = ''; self.sched_time = value.toString('HH:mm')
        for button in self.content.findChildren(QPushButton):
            if button.property('kind') == 'slot':
                restyle(button, active=button.text() == self.sched_time)
        self.render_footer_only()

    def render_footer_only(self):
        clear(self.foot); self.render_footer(self.data()); restyle(self)

    def render_publishing(self, data):
        accounts = self.publish_accounts; self.upload_rows = {}
        head = QHBoxLayout(); spark = QLabel(); spark.setPixmap(icon('sparkles', '@accent').pixmap(16, 16)); head.addWidget(spark)
        head.addWidget(label(f"Processing Social Publishing ({len(accounts)} account{'' if len(accounts) == 1 else 's'})", name='strong', size=12)); head.addStretch(1)
        self.content_layout.addLayout(head)
        for acc in accounts:
            state = self.progress.get(acc['id'], {'status': 'queued', 'detail': 'Queued...'})
            row = frame(subtle=True); rr = QHBoxLayout(row); rr.setContentsMargins(12, 10, 12, 10); rr.setSpacing(10)
            rr.addWidget(GlyphBadge(acc['platform'], 32, acc, 16))
            text = QVBoxLayout(); text.setSpacing(1)
            text.addWidget(label(f"{store.LABELS[acc['platform']]} <span style='font-weight:400'>• {account_name(acc)}</span>", name='strong', size=12))
            detail = label(state.get('detail', ''), muted=True, size=11, wrap=True); text.addWidget(detail); rr.addLayout(text, 1)
            bar = None
            if state['status'] == 'done':
                if state.get('post_url'):
                    rr.addWidget(push('View', 'outline', 'external', callback=lambda _=False, u=state['post_url']: QDesktopServices.openUrl(QUrl(u)), icon_size=11))
                pill = label('✓ Published'); pill.setProperty('pill', 'success')
            elif state['status'] == 'failed':
                pill = label('Failed'); pill.setProperty('pill', 'danger')
            elif state['status'] == 'uploading':
                pill = label(''); pill.setProperty('pill', 'accent'); bar = QProgressBar(); bar.setTextVisible(False)
                text.addSpacing(5); text.addWidget(bar)
            else:
                pill = label('Queued', muted=True, size=11)
            rr.addWidget(pill)
            if bar:
                self.upload_rows[acc['id']] = (detail, bar, pill); self.show_upload(acc['id'])
            self.content_layout.addWidget(row)
        info = frame(subtle=True); ir = QVBoxLayout(info); ir.setContentsMargins(12, 10, 12, 10)
        ir.addWidget(label(f"Kinetic Cut uploads your {self.info['width']}×{self.info['height']} MP4 directly via each connected platform's official API.",
                           muted=True, size=11, wrap=True))
        self.content_layout.addWidget(info)

    def render_footer(self, data):
        selected = self.selected_accounts(data); linked_any = bool(store.linked(data))
        self.foot.addWidget(push('Done' if self.step == 'publishing' else 'Cancel', 'outline', callback=self.reject))
        self.foot.addStretch(1)
        over = ' '.join(self.over_text(*row) for row in self.too_long(selected))
        reason = ('Connect at least one social account first' if not linked_any else
                  'Select at least one connected social account' if not selected else over)
        self.post_buttons = []
        if self.step == 'compose':
            schedule = push('Schedule Post', 'soft', 'calendar', '@text_main', self.go_schedule, reason or 'Pick a date & time to schedule this clip')
            schedule.setEnabled(bool(selected) and not over); self.foot.addWidget(schedule)
            post = push(f'Post Now ({len(selected)})', 'accent', 'send', '@accent_text', self.post_now, reason or 'Publish clip to selected accounts now')
            post.setEnabled(bool(selected) and not over); self.foot.addWidget(post)
            self.post_buttons = [(schedule, schedule.toolTip() if not over else 'Pick a date & time to schedule this clip'), (post, post.toolTip() if not over else 'Publish clip to selected accounts now')]
        elif self.step == 'schedule':
            busy = getattr(self, 'saving', False)
            confirm = push(f'Schedule for {self.sched_date} at {self.sched_time}', 'accent', 'calendar', '@accent_text', self.confirm_schedule)
            confirm.setEnabled(bool(selected) and not over and not busy and not slot_in_past(self.sched_date, self.sched_time))
            if over:
                confirm.setToolTip(over)
            if busy:
                confirm.setText('Scheduling…')
            self.foot.addWidget(confirm)


class PostQueueDialog(QDialog):
    """Rendered Clips — Post Queue: Render & Post with several queued jobs. Every clip is listed as it renders;
    each rendered one is posted on its own through the usual Post or Schedule window."""

    def __init__(self, controller, delivery):
        super().__init__(controller.w)
        self.c, self.d = controller, delivery
        self.jobs: list[dict] = []
        try:
            self.ffmpeg = controller.w.settings.get('ffmpeg', 'ffmpeg') or 'ffmpeg'
        except AttributeError:
            self.ffmpeg = 'ffmpeg'
        themed(self); self.setWindowTitle('Rendered Clips — Post Queue'); self.resize(720, 560); self.setMinimumSize(520, 360)
        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)
        head = QFrame(); head.setObjectName('header'); hr = QHBoxLayout(head); hr.setContentsMargins(20, 14, 14, 14); hr.setSpacing(10)
        mark = QLabel(); mark.setFixedSize(32, 32); mark.setAlignment(Qt.AlignCenter); mark.setProperty('pill', 'accent')
        mark.setPixmap(icon('send', '@accent_ink').pixmap(16, 16)); hr.addWidget(mark)
        text = QVBoxLayout(); text.setSpacing(1)
        text.addWidget(label('Rendered Clips — Post Queue', name='h2'))
        self.subtitle = label('', muted=True, size=11); text.addWidget(self.subtitle)
        hr.addLayout(text, 1); hr.addWidget(push('', 'icon', 'x', '@text_sub', self.close, 'Close', 16), 0, Qt.AlignTop)
        root.addWidget(head); root.addWidget(rule())
        info = frame(notice='accent'); ir = QHBoxLayout(info); ir.setContentsMargins(12, 8, 12, 8); ir.setSpacing(8)
        tip = QLabel(); tip.setPixmap(icon('sparkles', '@accent_ink').pixmap(14, 14)); ir.addWidget(tip, 0, Qt.AlignTop)
        ir.addWidget(label('Each clip is saved to your export folder first. Press Post on a rendered clip to choose its socials, '
                           'headline and time — every clip gets its own post.', size=11, wrap=True), 1)
        holder = QWidget(); hl = QVBoxLayout(holder); hl.setContentsMargins(20, 12, 20, 0); hl.addWidget(info); root.addWidget(holder)
        self.content = QWidget(); self.rows = QVBoxLayout(self.content); self.rows.setContentsMargins(20, 12, 20, 12); self.rows.setSpacing(8)
        root.addWidget(scroller(self.content), 1)
        root.addWidget(rule())
        foot = QHBoxLayout(); foot.setContentsMargins(20, 10, 20, 12); foot.setSpacing(8)
        self.summary = label('', muted=True, size=11); foot.addWidget(self.summary); foot.addStretch(1)
        foot.addWidget(push('Close', 'outline', callback=self.close))
        self.next_button = push('Post Next', 'accent', 'send', '@accent_text', self.post_next, 'Open the next rendered clip that is not posted yet', 13)
        foot.addWidget(self.next_button)
        root.addLayout(foot)

    def add_jobs(self, jobs):
        for job in jobs:
            if not any(job is known for known in self.jobs):
                self.jobs.append(job)
        self.refresh()

    @staticmethod
    def status(job) -> tuple[str, str]:
        posted = job.get('social_post')
        if posted:
            return posted[1], {'posted': 'success', 'scheduled': 'accent', 'failed': 'danger'}.get(posted[0], 'muted')
        return {'Queued': ('Waiting to render', 'muted'), 'Rendering': ('Rendering…', 'accent'), 'Complete': ('Ready to post', 'success'),
                'Failed': ('Render failed', 'danger')}.get(job['state'], (job['state'], 'muted'))

    def refresh(self):
        clear(self.rows)
        rendered = [j for j in self.jobs if j['state'] == 'Complete']
        posted = [j for j in self.jobs if (j.get('social_post') or ('',))[0] in ('posted', 'scheduled')]
        self.subtitle.setText(f'{len(rendered)} of {len(self.jobs)} rendered • {len(posted)} posted or scheduled')
        for index, job in enumerate(self.jobs, 1):
            self.rows.addWidget(self.row(index, job))
        self.rows.addStretch(1)
        waiting = [j for j in rendered if not j.get('social_post')]
        self.next_button.setEnabled(bool(waiting))
        self.next_button.setText(f'Post Next ({len(waiting)})' if waiting else 'Post Next')
        busy = sum(j['state'] in ('Queued', 'Rendering') for j in self.jobs)
        self.summary.setText(f'{busy} still rendering — they become ready here as they finish.' if busy else 'All clips are rendered.')
        restyle(self)

    def row(self, index, job) -> QFrame:
        from .timeline_manager import Thumb
        card = frame(tile='pick'); line = QHBoxLayout(card); line.setContentsMargins(10, 8, 12, 8); line.setSpacing(12)
        number = label(str(index), muted=True, size=11); number.setFixedWidth(16); number.setAlignment(Qt.AlignCenter); line.addWidget(number)
        project = job.get('project'); info = video_info(job['output'], project)
        portrait = info['height'] > info['width']
        thumb = Thumb(40, 71, '') if portrait else Thumb(104, 58, '')
        if job['state'] == 'Complete':
            thumb.load_file(job['output'], self.ffmpeg)
        line.addWidget(thumb)
        text = QVBoxLayout(); text.setSpacing(3)
        text.addWidget(label(Path(job['output']).name, name='strong', size=12))
        duration = f"{round(info['duration'])}s • " if info.get('duration') else ''
        timeline = job.get('timeline_name') or ''
        text.addWidget(label(f"{duration}{info['width']}×{info['height']}" + (f' • {timeline}' if timeline else ''), muted=True, size=10))
        state, tone = self.status(job)
        pill = label(state); pill.setProperty('pill', tone); pills = QHBoxLayout(); pills.setSpacing(6); pills.addWidget(pill); pills.addStretch(1)
        text.addLayout(pills); line.addLayout(text, 1)
        ready = job['state'] == 'Complete'
        show = push('', 'icon', 'folder', '@text_sub', lambda _=False, j=job: self.d.open_job_location(j), 'Show in folder', 15)
        show.setEnabled(ready); line.addWidget(show)
        posted = bool(job.get('social_post')) and job['social_post'][0] != 'failed'
        post = push('Post Again' if posted else 'Post', 'outline' if posted else 'accent', 'send', '@text_main' if posted else '@accent_text',
                    lambda _=False, j=job: self.post(j), icon_size=12)
        post.setEnabled(ready); post.setToolTip('Opens Post or Schedule for this clip' if ready else 'Ready once this clip has rendered')
        line.addWidget(post)
        return card

    def post(self, job):
        if job['state'] != 'Complete':
            return
        dialog = self.c.open_publish(job['output'], video_info(job['output'], job.get('project')))
        dialog.outcome.connect(lambda status, text, j=job: self.posted(j, status, text))
        return dialog

    def posted(self, job, status, text):
        job['social_post'] = (status, text)
        if self.isVisible():
            self.refresh()

    def post_next(self):
        waiting = [j for j in self.jobs if j['state'] == 'Complete' and not j.get('social_post')]
        if waiting:
            self.post(waiting[0])


class FlowLayout(QLayout):
    """Hashtag chips that wrap onto the next line when the window is narrow."""

    def __init__(self, spacing=6):
        super().__init__(); self.items = []; self.gap = spacing; self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self.items.append(item)

    def count(self):
        return len(self.items)

    def itemAt(self, index):
        return self.items[index] if 0 <= index < len(self.items) else None

    def takeAt(self, index):
        return self.items.pop(index) if 0 <= index < len(self.items) else None

    def expandingDirections(self):
        return Qt.Orientations(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(QRect(0, 0, width, 0), False)

    def setGeometry(self, rect):
        super().setGeometry(rect); self._arrange(rect, True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self.items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _arrange(self, rect, apply):
        x, y, line = rect.x(), rect.y(), 0
        for item in self.items:
            hint = item.sizeHint()
            if x + hint.width() > rect.right() + 1 and line:
                x, y, line = rect.x(), y + line + self.gap, 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self.gap; line = max(line, hint.height())
        return y + line - rect.y()


# ---------------------------------------------------------------- controller

class SocialController(QObject):
    """Owns the header button, OAuth callback server and the local scheduled-post publisher."""
    changed = Signal()
    notice_changed = Signal(str)
    stats_changed = Signal()
    oauth_result = Signal(object)

    def __init__(self, window):
        super().__init__(window)
        self.w = window; self.connecting = ''; self.notice = ''; self.dialog = None; self.publish_dialogs = []; self.checking = False
        self.analytics = None; self.reading_stats = False; self.stats_errors: dict[str, str] = {}
        self.server = CallbackServer(self.oauth_result.emit)
        self.oauth_result.connect(self.finished_oauth, Qt.QueuedConnection)
        from .ui import button
        self.button = button('Socials Linking', self.open_accounts, quiet=True, tooltip='Link YouTube, TikTok, Instagram, Facebook and X accounts for posting', icon='link')
        self.button.setObjectName('socialsLinkingButton')
        self.timer = QTimer(self); self.timer.setInterval(30000); self.timer.timeout.connect(self.check_due)
        self.next_due: dt.datetime | None = None; self.publishing_due = False
        QTimer.singleShot(8000, self.scheduled_changed)
        # Numbers are read on every start and every six hours, so growth is known even if the page stays closed.
        self.stats_timer = QTimer(self); self.stats_timer.setInterval(6 * 3600 * 1000); self.stats_timer.timeout.connect(self.refresh_stats); self.stats_timer.start()
        QTimer.singleShot(20000, self.refresh_stats)

    # ---- windows
    def open_accounts(self):
        if self.dialog is None:
            self.dialog = SocialAccountsDialog(self)
        self.dialog.refresh(); self.dialog.show(); self.dialog.raise_(); self.dialog.activateWindow()
        self.check_accounts()

    def open_analytics(self):
        if self.analytics is None:
            from .social_analytics import AnalyticsDialog
            self.analytics = AnalyticsDialog(self)
        self.analytics.reload(); self.analytics.show(); self.analytics.raise_(); self.analytics.activateWindow()
        self.refresh_stats()

    def refresh_stats(self, platforms=None, force=False):
        """Read new post numbers in the background (see social_stats.refresh for what is read when)."""
        if self.reading_stats or (os.environ.get('KINETIC_CUT_SILENT') == '1' and not force):
            return
        from .social_stats import refresh
        self.reading_stats = True; self.stats_changed.emit()
        self.run(refresh, platforms, force, done=lambda result: self.stats_read(result['errors']), failed=lambda text: self.stats_read({'': str(text)}))

    def stats_read(self, errors):
        self.reading_stats = False; self.stats_errors = errors; self.stats_changed.emit()

    def open_keys(self, platform, parent=None):
        if ApiKeysDialog(parent or self.w, platform).exec() == QDialog.Accepted:
            self.changed.emit()

    def open_publish(self, video: str, info: dict):
        dialog = PublishDialog(self, video, info)
        self.publish_dialogs.append(dialog)
        dialog.finished.connect(lambda _=0, d=dialog: self.release(d))
        dialog.show(); dialog.raise_(); dialog.activateWindow()
        self.check_accounts()
        return dialog

    def check_accounts(self, force=False):
        """In the background: find expired/revoked sign-ins (and the X credit balance) before the user picks accounts."""
        if self.checking or (os.environ.get('KINETIC_CUT_SILENT') == '1' and not force):
            return
        linked = store.linked(store.load())
        if not linked or not (force or any(check_due(a) for a in linked)):
            return
        from .social_oauth import check_accounts
        self.checking = True; self.changed.emit()
        self.run(check_accounts, force, done=self.accounts_checked, failed=self.accounts_checked)

    def accounts_checked(self, *_):
        self.checking = False; self.changed.emit()

    def release(self, dialog):
        """Free a closed post window, but only once its uploads have finished."""
        if getattr(dialog, 'busy', False):
            QTimer.singleShot(5000, lambda: self.release(dialog) if not dialog.isVisible() else None); return
        if dialog in self.publish_dialogs:
            self.publish_dialogs.remove(dialog)
        dialog.deleteLater()

    # ---- OAuth
    def set_notice(self, text: str):
        self.notice = text; self.notice_changed.emit(text)

    def connect(self, platform: str, mode: str = 'connect', parent=None):
        label_text = store.LABELS[platform]
        if not configured(platform):
            self.open_keys(platform, parent); return
        try:
            self.server.ensure_running()
            url = build_authorize_url(platform, mode)['auth_url']
        except (OSError, ValueError) as error:
            self.set_notice(str(error)); self.changed.emit(); return
        self.connecting = platform; self.changed.emit()
        QDesktopServices.openUrl(QUrl(url))
        self.set_notice(f'Opened {label_text} authorization in your browser — click "Switch account" to add another account.' if mode == 'add'
                        else f'Opened {label_text} authorization in your default browser — click Allow to finish linking.')
        QTimer.singleShot(4000, self.clear_connecting)

    def clear_connecting(self):
        if self.connecting:
            self.connecting = ''; self.changed.emit()

    def finished_oauth(self, outcome: dict):
        self.connecting = ''
        name = store.LABELS.get(outcome.get('platform', ''), 'Account')
        if outcome.get('ok'):
            who = outcome['account'].get('display_name') or outcome['account'].get('username')
            self.set_notice(f'Linked {who} to Kinetic Cut ({name}).'); self.message(f'{name} account linked: {who}')
        else:
            self.set_notice(outcome.get('error') or f'Could not link {name}.')
        self.changed.emit()

    # ---- background work
    def run(self, function, *args, done=None, failed=None, **kwargs):
        from .ui import Worker
        worker = Worker(function, *args, **kwargs)
        if done:
            worker.signals.result.connect(done)
        if failed:
            worker.signals.error.connect(failed)
        self.w.start_worker(worker)
        return worker

    def message(self, text: str):
        try:
            self.w.statusBar().showMessage(text, 8000)
        except RuntimeError:
            pass

    def scheduled_changed(self):
        """Recompute when the next locally queued post is due; poll only while one is waiting."""
        try:
            posts = [p for p in store.load()['scheduled'] if p.get('status') == 'scheduled']
        except (OSError, ValueError):
            posts = []
        self.next_due = min((dt.datetime.fromisoformat(p['scheduled_for']) for p in posts), default=None)
        if self.next_due:
            self.timer.start(); self.check_due()
        else:
            self.timer.stop()

    def check_due(self):
        if self.publishing_due or not self.next_due or self.next_due > dt.datetime.now(dt.timezone.utc):
            return
        from .social_publish import due_posts, run_due_post
        self.publishing_due = True

        def publish_all():
            return [run_due_post(p['id']) for p in due_posts()]

        def done(posts):
            self.publishing_due = False; self.stats_changed.emit()
            published = [p for p in posts or [] if p and p.get('status') == 'published']
            if published:
                self.message(f'Published {len(published)} scheduled social post(s).')
            self.scheduled_changed()

        def failed(message):
            self.publishing_due = False; self.message('A scheduled social post could not be published: ' + str(message)[:200])
            self.scheduled_changed()
        self.run(publish_all, done=done, failed=failed)

    def refresh_theme(self):
        if self.dialog is not None:
            self.dialog.refresh()
        if self.analytics is not None:
            self.analytics.render()
        for dialog in self.publish_dialogs:
            dialog.render()
