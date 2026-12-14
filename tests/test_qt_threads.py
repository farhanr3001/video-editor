"""Qt's decoder threads must not need Python's interpreter lock.

Regression for the permanent white-window freeze of 6 December 2026: the GUI
thread held the interpreter lock inside QMediaPlayer.play() waiting for a Qt
signal/slot mutex, while a Qt FFmpeg thread held that mutex in ~QObject and
waited for the interpreter lock inside a Python-created object's
disconnectNotify.
"""
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Runs in its own process: a native thread calls the object's C++ virtual
# connectNotify/disconnectNotify while this thread keeps the interpreter lock
# (ctypes.PyDLL does not release it). EXITED means Python was not needed.
PROBE = r'''
import ctypes, os, sys
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import shiboken6
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QVideoSink, QMediaPlayer, QAudioBufferOutput, QAudioOutput as Plain
from kinetic_cut.audio_output import QAudioOutput
from kinetic_cut.qt_threads import settle_notify
app = QGuiApplication([])
held = ctypes.PyDLL('kernel32')
held.CreateThread.restype = ctypes.c_void_p
held.CreateThread.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p]
held.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
def probe(label, item):
    this = shiboken6.getCppPointer(item)[0]
    table = ctypes.c_void_p.from_address(this).value
    results = []
    for index in (9, 10):  # QObject::connectNotify, QObject::disconnectNotify (MSVC x64)
        function = ctypes.c_void_p.from_address(table + 8 * index).value
        sys.setswitchinterval(1000)
        handle = held.CreateThread(None, 0, function, this, 0, None)
        waited = held.WaitForSingleObject(handle, 1500)
        sys.setswitchinterval(.005)
        if waited: ctypes.WinDLL('kernel32').WaitForSingleObject(ctypes.c_void_p(handle), 5000)
        results.append('EXITED' if waited == 0 else 'BLOCKED')
    print(label, *results, flush=True)
probe('unsettled', Plain())
probe('player', settle_notify(QMediaPlayer()))
probe('sink', settle_notify(QVideoSink()))
probe('buffer', settle_notify(QAudioBufferOutput()))
probe('output', QAudioOutput())
sys.stdout.flush()
ctypes.WinDLL('kernel32').TerminateProcess(ctypes.c_void_p(-1), 0)
'''


class QtThreadLockTest(unittest.TestCase):
    @unittest.skipUnless(sys.platform == 'win32' and sys.maxsize > 2**32, 'probe uses the Windows x64 C++ object layout')
    def test_settled_media_objects_answer_qt_threads_without_python(self):
        done = subprocess.run([sys.executable, '-c', PROBE], cwd=ROOT, capture_output=True, text=True, timeout=120)
        rows = {line.split()[0]: line.split()[1:] for line in done.stdout.splitlines() if line.strip()}
        self.assertEqual(set(rows), {'unsettled', 'player', 'sink', 'buffer', 'output'}, done.stdout + done.stderr)
        for name in ('player', 'sink', 'buffer', 'output'):
            self.assertEqual(rows[name], ['EXITED', 'EXITED'], f'{name} still needs the interpreter lock: {done.stdout}')
        # The hazard itself: if this stops blocking, the binding changed and
        # settle_notify may no longer be needed (not a failure).
        if rows['unsettled'] != ['BLOCKED', 'BLOCKED']:
            print('note: an unsettled QAudioOutput no longer needs the interpreter lock:', rows['unsettled'])

    def test_every_media_object_created_in_python_is_settled(self):
        pattern = re.compile(r'(?<![\w.])(QMediaPlayer|QVideoSink|QAudioBufferOutput|QMediaDevices)\(')
        missing = []
        for path in sorted((ROOT / 'kinetic_cut').glob('*.py')):
            for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                code = line.split('#', 1)[0]
                for match in pattern.finditer(code):
                    if not code[:match.start()].endswith('settle_notify('):
                        missing.append(f'{path.name}:{number}: {match.group(1)}')
        self.assertEqual(missing, [], 'wrap these constructions in qt_threads.settle_notify(...)')
        source = (ROOT / 'kinetic_cut' / 'audio_output.py').read_text(encoding='utf-8')
        self.assertIn('settle_notify(self)', source)
        # Every QAudioOutput in the app must be that settled subclass.
        direct = [path.name for path in (ROOT / 'kinetic_cut').glob('*.py') if path.name != 'audio_output.py'
                  and re.search(r'from PySide6\.QtMultimedia import[^\n]*\bQAudioOutput\b', path.read_text(encoding='utf-8'))]
        self.assertEqual(direct, [])


if __name__ == '__main__':
    unittest.main()
