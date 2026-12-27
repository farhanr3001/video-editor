"""Theme-coloured title bars for pop-up windows (owner request, 21 December 2026).

Only the colours change. The frame stays the native Windows one, so moving, resizing, snapping, maximising,
minimising, closing, the window menu and keyboard shortcuts work exactly as before. Windows 11 lets an app
colour its own caption (DWM attributes 34-36); older Windows ignores the call and keeps its usual bar.

The main editor window keeps the system bar; every other normal top-level window (dialogs, tool windows,
pop-up editors) gets the active theme's colours when it is shown and again whenever the theme changes.

A window that draws its own header (SocialDialog) uses OwnBar instead: no Windows bar above it, the header moves it.
"""
import sys
from PySide6.QtCore import QEvent, QObject, QRect, Qt
from PySide6.QtWidgets import QApplication, QWidget

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36
# Windows that have no system title bar of their own, or that must keep it.
_SKIP_TYPES = (Qt.Popup, Qt.ToolTip, Qt.SplashScreen, Qt.Drawer, Qt.Sheet)


def colours(palette):
    """(caption, text, border, dark) for a palette: the caption matches the window body it sits on."""
    light = _luma(palette['bg_panel']) > 0.5
    return palette['bg_panel'], palette['text_main'], palette['border_subtle'], not light


def _luma(hex_colour):
    h = hex_colour.lstrip('#')[:6]
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.299 * r + 0.587 * g + 0.114 * b


def _colorref(hex_colour):
    h = hex_colour.lstrip('#')[:6]
    return int(h[4:6], 16) << 16 | int(h[2:4], 16) << 8 | int(h[0:2], 16)


def wants_theme_bar(widget):
    """A normal framed top-level window other than the editor itself."""
    if not isinstance(widget, QWidget) or not widget.isWindow() or widget.property('kineticMainWindow'):
        return False
    flags = widget.windowFlags()
    if flags & Qt.FramelessWindowHint: return False
    kind = flags & Qt.WindowType_Mask
    if any(kind == skip for skip in _SKIP_TYPES): return False
    return widget.inherits('QDialog') or kind in (Qt.Window, Qt.Dialog, Qt.Tool)


def style_title_bar(widget, palette):
    """Colour one window's native title bar. Returns the values set (for tests) or None when not applied."""
    if not wants_theme_bar(widget): return None
    caption, text, border, dark = colours(palette)
    values = {DWMWA_USE_IMMERSIVE_DARK_MODE: int(dark), DWMWA_CAPTION_COLOR: _colorref(caption),
              DWMWA_TEXT_COLOR: _colorref(text), DWMWA_BORDER_COLOR: _colorref(border)}
    if sys.platform == 'win32' and QApplication.platformName() == 'windows':
        import ctypes
        hwnd = int(widget.winId())
        for attribute, value in values.items():
            data = ctypes.c_int(value)
            try: ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(data), ctypes.sizeof(data))
            except (OSError, AttributeError): return None
    widget.setProperty('kineticTitleBar', palette['id'])
    return values


def window_shown(widget):
    """Colour a window that has just been created or shown, unless it already has this theme's colours."""
    if widget is None or not wants_theme_bar(widget): return
    theme = QApplication.instance().property('kineticTheme') or 'default'
    if widget.property('kineticTitleBar') != theme:
        from .theme import get_active_theme_palette
        style_title_bar(widget, get_active_theme_palette(theme))


def outline(widget, palette):
    """Rounded corners, shadow and a thin theme-coloured edge for a window without a Windows bar (Windows 11)."""
    if sys.platform != 'win32' or QApplication.platformName() != 'windows': return
    import ctypes
    for attribute, value in ((33, 2), (DWMWA_BORDER_COLOR, _colorref(palette['border_subtle']))):
        data = ctypes.c_int(value)
        try: ctypes.windll.dwmapi.DwmSetWindowAttribute(int(widget.winId()), attribute, ctypes.byref(data), ctypes.sizeof(data))
        except (OSError, AttributeError): return


class Edge(QWidget):
    """One side or corner of the window; dragging it resizes."""
    SHAPES = {(1, 0): Qt.SizeHorCursor, (0, 1): Qt.SizeVerCursor, (1, 1): Qt.SizeFDiagCursor, (-1, 1): Qt.SizeBDiagCursor}

    def __init__(self, window, x, y):
        super().__init__(window); self.x_side, self.y_side = x, y; self.start = None
        self.setCursor(self.SHAPES.get((x, y)) or self.SHAPES[(-x, -y)]); self.setStyleSheet('background:transparent')

    def place(self, width, height, thick=5, corner=12):
        x, y = self.x_side, self.y_side; size = (corner, corner) if x and y else (thick, height) if x else (width, thick)
        self.setGeometry(width - size[0] if x > 0 else 0, height - size[1] if y > 0 else 0, *size); self.raise_()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton: self.start = event.globalPosition().toPoint(), QRect(self.window().geometry())

    def mouseMoveEvent(self, event):
        if self.start is None: return
        window = self.window(); by = event.globalPosition().toPoint() - self.start[0]; box = QRect(self.start[1]); least = window.minimumSize().expandedTo(window.minimumSizeHint())
        if self.x_side > 0: box.setRight(max(box.left() + least.width() - 1, box.right() + by.x()))
        if self.x_side < 0: box.setLeft(min(box.right() - least.width() + 1, box.left() + by.x()))
        if self.y_side > 0: box.setBottom(max(box.top() + least.height() - 1, box.bottom() + by.y()))
        if self.y_side < 0: box.setTop(min(box.bottom() - least.height() + 1, box.top() + by.y()))
        window.setGeometry(box)

    def mouseReleaseEvent(self, _): self.start = None


class OwnBar(QObject):
    """Makes a window's own header its title bar: no Windows bar, the header moves it and the edges resize it."""

    def __init__(self, window, header):
        super().__init__(window); self.w, self.header = window, header; window.setWindowFlag(Qt.FramelessWindowHint, True); window.setProperty('kineticOwnBar', True)
        self.edges = [Edge(window, x, y) for x, y in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1))]
        window.installEventFilter(self); header.installEventFilter(self)

    def eventFilter(self, watched, event):
        kind = event.type()
        if watched is self.w and kind in (QEvent.Resize, QEvent.Show):
            fixed = self.w.minimumSize() == self.w.maximumSize()
            for edge in self.edges: edge.place(self.w.width(), self.w.height()); edge.setVisible(not fixed)
            if kind == QEvent.Show:
                from .theme_widgets import palette
                outline(self.w, palette())
        elif watched is self.header and kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton and self.w.windowHandle():
            self.w.windowHandle().startSystemMove(); return True
        return False


EVENT_OBJECT_CREATE, EVENT_OBJECT_SHOW, WINEVENT_OUTOFCONTEXT = 0x8000, 0x8002, 0


def install(app=None):
    """Once per application, on a real Windows desktop: colour each pop-up's bar as its window appears.

    A Windows event hook for this process's window creation and show only. An app-wide Qt event filter would run
    Python for every event in the editor (measured: about 35 ms later worker results), so it is not used."""
    app = app or QApplication.instance()
    if app is None or app.property('kineticTitleBarHook') or sys.platform != 'win32' or QApplication.platformName() != 'windows': return
    import ctypes, ctypes.wintypes as wt, os
    from PySide6.QtWidgets import QWidget
    callback_type = ctypes.WINFUNCTYPE(None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG, wt.LONG, wt.DWORD, wt.DWORD)

    def on_event(_hook, _event, hwnd, id_object, id_child, _thread, _time):
        if id_object != 0 or id_child != 0 or not hwnd: return          # the window itself, not a part of it
        try: window_shown(QWidget.find(hwnd))
        except Exception: pass                                         # never let a colour stop a window opening

    app._kinetic_title_bar_callback = callback_type(on_event)        # kept alive as long as the app
    hook = ctypes.windll.user32.SetWinEventHook(EVENT_OBJECT_CREATE, EVENT_OBJECT_SHOW, None, app._kinetic_title_bar_callback,
                                                os.getpid(), 0, WINEVENT_OUTOFCONTEXT)
    if hook: app.setProperty('kineticTitleBarHook', True)


def restyle_open_windows(palette):
    """After a theme change: recolour every open pop-up now; hidden ones update when next shown."""
    from .qt_threads import app_widgets
    for widget in app_widgets(top_level=True):
        if widget.property('kineticOwnBar'):
            if widget.isVisible(): outline(widget, palette)
        elif widget.isVisible(): style_title_bar(widget, palette)
        elif widget.property('kineticTitleBar'): widget.setProperty('kineticTitleBar', None)
