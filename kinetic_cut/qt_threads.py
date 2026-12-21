"""Keep Qt's own worker threads from needing Python's interpreter lock.

A Qt object created from Python is a binding subclass. Its connectNotify and
disconnectNotify first ask Python whether a script overrides them, which takes
the interpreter lock, and remember "no" per object afterwards. Qt Multimedia
builds and destroys its decoder objects on its own threads; each one connects
to and disconnects from the player, audio output and sinks created here, and
~QObject makes that call while holding a signal/slot mutex. If the GUI thread
is meanwhile inside a Qt call that needs the same mutex (play(), connect) and
still holds the interpreter lock, both wait for ever: a white, frozen window.

Asking once on the creating thread stores the answer, so later calls from Qt's
threads return without touching Python. Call settle_notify on every Python-
created object handed to Qt Multimedia, straight after constructing it.
"""


def _nothing(*_):
    pass


def settle_notify(*objects):
    for item in objects:
        if item is None:continue
        signal=getattr(item,'destroyed',None)
        if signal is None:continue
        # One connect and one disconnect run both notifications here.
        signal.connect(_nothing); signal.disconnect(_nothing)
    return objects[0] if len(objects)==1 else objects


def app_widgets(top_level=False):
    """Every widget (or window) of the application, listed safely.

    Building this list creates a Python object per widget, which can start Python's
    garbage collector half way. It may then delete a closed dialog that is still
    further down Qt's list, and the next step writes into freed memory: the whole
    app disappears. Never call allWidgets() or topLevelWidgets() directly.
    """
    import gc
    from PySide6.QtWidgets import QApplication
    collecting=gc.isenabled(); gc.disable()
    try:return QApplication.topLevelWidgets() if top_level else QApplication.allWidgets()
    finally:
        if collecting:gc.enable()
