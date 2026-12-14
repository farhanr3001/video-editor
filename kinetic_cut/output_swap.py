"""Put a finished render in place of an older file, even while something has that file open.

Windows refuses to replace an open file. Whoever holds it is usually done within
moments (Explorer drawing a thumbnail, antivirus), so the swap is tried for a while.
Programs that allow it have the old file moved out of their way. When one keeps the
file locked (a paused player, a browser that is uploading it), the render is kept
beside it under a free name: finished work is never thrown away.
"""
import os
import stat
import time
from pathlib import Path

WAIT = 8.


def holders(path):
    """Names of the programs that have this file open, as far as Windows will say."""
    if os.name != 'nt':
        return []
    import ctypes
    from ctypes import wintypes
    class Process(ctypes.Structure):
        _fields_ = [('pid', wintypes.DWORD), ('started', wintypes.FILETIME), ('name', wintypes.WCHAR * 256),
                    ('service', wintypes.WCHAR * 64), ('type', ctypes.c_int), ('status', wintypes.ULONG),
                    ('session', wintypes.DWORD), ('restartable', wintypes.BOOL)]
    try:
        manager = ctypes.WinDLL('rstrtmgr'); session = wintypes.DWORD(); key = ctypes.create_unicode_buffer(33)
        if manager.RmStartSession(ctypes.byref(session), 0, key):
            return []
        try:
            files = (wintypes.LPCWSTR * 1)(str(path))
            if manager.RmRegisterResources(session, 1, files, 0, None, 0, None):
                return []
            needed = wintypes.UINT(); count = wintypes.UINT(16); found = (Process * 16)(); reason = wintypes.DWORD()
            if manager.RmGetList(session, ctypes.byref(needed), ctypes.byref(count), found, ctypes.byref(reason)):
                return []
            names = ['Kinetic Cut' if p.pid == os.getpid() else p.name for p in found[:count.value]]
            return list(dict.fromkeys(n for n in names if n))
        finally:
            manager.RmEndSession(session)
    except (OSError, AttributeError):
        return []


def free_name(path):
    path = Path(path); number = 2
    while (candidate := path.with_name(f'{path.stem} ({number}){path.suffix}')).exists():
        number += 1
    return candidate


def _swap(pending, output):
    try:
        os.replace(pending, output); return
    except PermissionError:
        if not os.path.isfile(output):
            raise
    if not os.stat(output).st_mode & stat.S_IWRITE:
        os.chmod(output, stat.S_IWRITE)  # Marked read-only; replacing it was confirmed.
    aside = str(pending) + '.previous'
    os.rename(output, aside)
    try:
        os.replace(pending, output)
    except OSError:
        os.rename(aside, output); raise
    try:
        os.remove(aside)
    except OSError:
        pass  # Removed with the render's temporary folder.


def place(pending, output, keep_both=False, cancelled=None, progress=None, wait=None):
    """Returns where the render is: `output`, or a free name beside it with keep_both."""
    deadline = time.monotonic() + (WAIT if wait is None else wait); told = False
    while True:
        try:
            _swap(pending, output); return str(output)
        except PermissionError:
            if cancelled and cancelled():
                raise RuntimeError('Export cancelled. Previous output is unchanged.')
            if time.monotonic() >= deadline:
                if not keep_both:
                    raise
                break
        if progress and not told:
            told = True; progress(1., 'Waiting for another program to let go of the old file…')
        time.sleep(.2)
    target = free_name(output); os.replace(pending, target)
    return str(target)


def explain(wanted, actual):
    names = holders(wanted); who = ' and '.join(names) if names else 'Another program'
    return (f'{who} {"have" if len(names) > 1 else "has"} "{Path(wanted).name}" open, so it could not be replaced. '
            f'Your new video was saved as "{Path(actual).name}" in the same folder.')
