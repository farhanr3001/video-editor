"""Render progress on the app's Windows taskbar button (ITaskbarList3)."""
import ctypes
import os
import uuid

NONE, BUSY, NORMAL, ERROR = 0, 1, 2, 4
# Positions in the ITaskbarList3 method table.
_INIT, _VALUE, _STATE = 3, 9, 10


class TaskbarProgress:
    """GUI thread only. Any failure just leaves the button without a bar."""
    def __init__(self, window):
        self.window = window; self.shown = (NONE, 0); self._list = None; self._broken = os.name != 'nt'

    def _call(self, index, types, *values):
        table = ctypes.cast(self._list, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[index])(self._list, *values)

    def _ready(self):
        from PySide6.QtGui import QGuiApplication
        if self._broken or QGuiApplication.platformName() != 'windows':
            return False
        if self._list is None:
            guid = lambda text: (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)
            found = ctypes.c_void_p(); ole = ctypes.WinDLL('ole32'); ole.CoInitialize(None)
            result = ole.CoCreateInstance(guid('56FDF344-FD6D-11d0-958A-006097C9A090'), None, 1,
                                          guid('EA1AFB91-9E28-4B86-90E9-9E9F8A5EEFAF'), ctypes.byref(found))
            if result < 0 or not found.value:
                self._broken = True; return False
            self._list = found
            if self._call(_INIT, ()) < 0:
                self._broken = True
        return not self._broken

    def set(self, state, value=0.):
        wanted = (state, round(max(0., min(1., value)) * 100) if state in (NORMAL, ERROR) else 0)
        if wanted == self.shown:
            return
        before, self.shown = self.shown, wanted
        try:
            if not self._ready():
                return
            handle = ctypes.c_void_p(int(self.window.winId()))
            if before[0] != state:
                self._call(_STATE, (ctypes.c_void_p, ctypes.c_int), handle, state)
            if state in (NORMAL, ERROR):
                self._call(_VALUE, (ctypes.c_void_p, ctypes.c_ulonglong, ctypes.c_ulonglong), handle, max(1, wanted[1]), 100)
        except (OSError, RuntimeError, ValueError):
            self._broken = True

    def clear(self):
        self.set(NONE)
