import threading
import time
import unittest
from types import SimpleNamespace
from PySide6.QtCore import QRectF
from kinetic_cut.preview_process import RendererProcess


class RendererShutdownTests(unittest.TestCase):
    def test_close_releases_poll_before_closing_pipe_and_is_idempotent(self):
        polling=threading.Event(); released=threading.Event(); closed=threading.Event()
        in_poll=[False]; violations=[]; terminated=[]; errors=[]
        class Connection:
            def send(self,payload):pass
            def poll(self,timeout):
                in_poll[0]=True; polling.set(); released.wait(2); in_poll[0]=False
                raise EOFError()
            def close(self):
                if in_poll[0]:violations.append('closed during poll')
                closed.set()
        class Process:
            def is_alive(self):return not released.is_set()
            def terminate(self):terminated.append(True); released.set()
            def join(self,timeout):released.wait(timeout)
        service=RendererProcess(); service.shared=None; service.ready=True
        service.connection=Connection(); service.process=Process()
        context=SimpleNamespace(project=SimpleNamespace(to_dict=lambda:{}),frames={},active_frames={},fallback_frames={},interactive=True,raster_scale=1.,draw_captions=False)
        def render():
            try:service.render(context,QRectF(0,0,16,16),(16,16),1.)
            except (EOFError,InterruptedError):errors.append(True)
        bridge=threading.Thread(target=render); bridge.start(); self.assertTrue(polling.wait(2))
        before=time.monotonic(); service.close(); service.close()
        self.assertLess(time.monotonic()-before,.2)
        bridge.join(2); self.assertFalse(bridge.is_alive()); self.assertTrue(closed.wait(2))
        self.assertEqual(violations,[]); self.assertEqual(len(terminated),1); self.assertTrue(errors)

    def test_close_ends_a_request_whose_child_never_signals_the_pipe(self):
        # A child stopped during startup gives no EOF. Closing the editor used to
        # wait out the full eight-second limit in that case.
        polling=threading.Event(); errors=[]
        class Connection:
            def send(self,payload):pass
            def poll(self,timeout):polling.set(); time.sleep(min(timeout,9)); return False
            def close(self):pass
        process=SimpleNamespace(is_alive=lambda:False,terminate=lambda:None,join=lambda timeout:None)
        service=RendererProcess(); service.shared=None; service.ready=True; service.connection=Connection(); service.process=process
        context=SimpleNamespace(project=SimpleNamespace(to_dict=lambda:{}),frames={},active_frames={},fallback_frames={},interactive=True,raster_scale=1.,draw_captions=False)
        def render():
            try:service.render(context,QRectF(0,0,16,16),(16,16),1.)
            except InterruptedError:errors.append(True)
        bridge=threading.Thread(target=render,daemon=True); bridge.start(); self.assertTrue(polling.wait(2))
        service.close(); bridge.join(2)
        self.assertFalse(bridge.is_alive()); self.assertEqual(errors,[True])

    def test_closing_while_a_helper_starts_never_leaves_a_send_waiting(self):
        # A real pipe whose other end stays open and is never read, as after stopping a helper during its start.
        # Sending more than the pipe holds then waited forever, and the closed editor kept running.
        import multiprocessing
        from kinetic_cut.timeline_renderer import TimelineRenderer
        for kind in (TimelineRenderer, RendererProcess):
            with self.subTest(kind=kind.__name__):
                near,far=multiprocessing.Pipe(); alive=threading.Event(); alive.set(); errors=[]
                process=SimpleNamespace(is_alive=alive.is_set,terminate=alive.clear,join=lambda timeout:None)
                service=kind(); service.shared=None; service.connection=near; service.process=process; heavy=b'x'*5_000_000
                context=SimpleNamespace(project=SimpleNamespace(to_dict=lambda:{'heavy':heavy}),frames={},active_frames={},fallback_frames={},interactive=True,raster_scale=1.,draw_captions=False)
                def render():
                    try:service.render_timeline(dict(heavy=heavy),dict(version=1,scale=1.)) if kind is TimelineRenderer else service.render(context,QRectF(0,0,16,16),(16,16),1.)
                    except InterruptedError:errors.append(True)
                bridge=threading.Thread(target=render,daemon=True); bridge.start(); time.sleep(.3)
                service.close(); bridge.join(3); stuck=bridge.is_alive(); far.close()
                self.assertFalse(stuck,'still waiting to send'); self.assertEqual(errors,[True])

    def test_live_previews_never_take_the_shared_background_slots(self):
        from PySide6.QtCore import QThreadPool
        from PySide6.QtWidgets import QApplication
        from kinetic_cut.preview_compositor import composition_pool
        app=QApplication.instance() or QApplication([])
        self.assertIs(composition_pool(),composition_pool())
        self.assertIsNot(composition_pool(),QThreadPool.globalInstance())
        self.assertEqual(composition_pool().maxThreadCount(),1)
