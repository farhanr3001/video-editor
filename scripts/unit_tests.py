"""Run the suite with deterministic Qt cleanup before Python finalization."""
import os,sys,unittest,gc,faulthandler,threading
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
os.environ["KINETIC_CUT_SILENT"]="1"  # Tests are never audible.
os.environ.setdefault("KINETIC_CUT_HOME",str(ROOT/"build/unit-test-home"))
from PySide6.QtWidgets import QApplication,QWidget
from PySide6.QtCore import QEvent,QThreadPool
import shiboken6

def watchdog(interval=20):
    # Never faulthandler.dump_traceback_later here: in CPython 3.10 its C thread
    # changes code-object reference counts without the GIL, which randomly crashes
    # a busy test (access violation / unknown opcode). A Python thread holds the GIL.
    def report():
        while True:
            threading.Event().wait(interval)
            print(f'Still running after another {interval}s:',file=sys.stderr,flush=True)
            faulthandler.dump_traceback(all_threads=True)
    threading.Thread(target=report,name='TestWatchdog',daemon=True).start()

def main():
    faulthandler.enable()
    if os.environ.get('KINETIC_TEST_WATCHDOG'):watchdog()
    app=QApplication([]); app.setQuitOnLastWindowClosed(False)
    app.setProperty('kineticTestDiscardUnsaved',True)  # Fixture teardown; close-guard tests explicitly clear it.
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover(str(ROOT/"tests"),pattern=sys.argv[1] if len(sys.argv)>1 else "test*.py"))
    workers_done=QThreadPool.globalInstance().waitForDone(10000)
    app.processEvents()
    for widget in app.topLevelWidgets():
        # Earlier closes/deferred deletions may have retired a native popup wrapper
        # while Qt's top-level snapshot was being enumerated.
        if shiboken6.isValid(widget) and isinstance(widget,QWidget):
            widget.close()
            if shiboken6.isValid(widget):widget.deleteLater()
    app.sendPostedEvents(None,QEvent.DeferredDelete); app.processEvents()
    from kinetic_cut.icons import lucide_icon
    lucide_icon.cache_clear(); gc.collect()
    shiboken6.delete(app)
    if not workers_done:print("ERROR: background workers did not finish",file=sys.stderr)
    sys.exit(0 if result.wasSuccessful() and workers_done else 1)

if __name__ == '__main__':main()
