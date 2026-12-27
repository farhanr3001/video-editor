"""Background jobs that can be paused and carried on from the same place."""
import os,threading,time


class JobToken(threading.Event):
    """A cancel flag that can also hold a job, for one or more reasons at once.

    'away': another timeline is open. 'playing': the viewer needs the computer."""
    def __init__(self):
        super().__init__();self._reasons=set()
    def hold(self,reason):self._reasons=self._reasons|{reason}
    def release(self,reason):self._reasons=self._reasons-{reason}
    @property
    def paused(self):return bool(self._reasons) and not self.is_set()


def _process_call(name,process):
    if os.name!='nt':
        import signal
        process.send_signal(signal.SIGSTOP if name=='NtSuspendProcess' else signal.SIGCONT);return True
    import ctypes
    from ctypes import wintypes
    call=getattr(ctypes.WinDLL('ntdll'),name);call.argtypes=[wintypes.HANDLE];call.restype=ctypes.c_long
    return call(int(process._handle))>=0


def wait_while_paused(process,cancel):
    """Freeze our own child while its job is paused; returns the seconds spent waiting.

    A frozen program uses no processor or graphics time and keeps everything it has
    made so far. It is always woken again, also to be cancelled."""
    if not getattr(cancel,'paused',False) or process.poll() is not None:return 0.
    began=time.monotonic()
    if not _process_call('NtSuspendProcess',process):return 0.
    try:
        while cancel.paused:time.sleep(.05)
    finally:_process_call('NtResumeProcess',process)
    return time.monotonic()-began
