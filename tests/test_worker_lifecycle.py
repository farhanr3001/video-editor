"""Finished jobs release their inputs/callbacks while pending jobs stay alive."""
import gc
import threading
import unittest
import weakref
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QEvent, QObject, QThread, QThreadPool
from PySide6.QtWidgets import QApplication, QLabel, QProgressBar, QWidget
from types import SimpleNamespace

from kinetic_cut.ui import MainWindow, Worker


class _JobOwner(QObject):
    start_worker = MainWindow.start_worker
    worker_finished = MainWindow.worker_finished

    def __init__(self):
        super().__init__()
        self._workers = set()
        self.thread_pool = QThreadPool(self)
        self.status_threads = []

    def update_job_status(self):
        self.status_threads.append(QThread.currentThread())


class _Payload:
    pass


class WorkerLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.owner = _JobOwner()

    def drain(self):
        self.assertTrue(self.owner.thread_pool.waitForDone(5000))
        self.app.processEvents()
        self.app.sendPostedEvents(None, QEvent.DeferredDelete)
        self.app.processEvents()
        gc.collect()

    def tearDown(self):
        self.drain()
        self.owner.deleteLater()
        self.app.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_success_releases_inputs_and_result_callback_captures(self):
        payload, callback_payload = _Payload(), _Payload()
        input_ref, callback_ref = weakref.ref(payload), weakref.ref(callback_payload)
        received = []
        job = Worker(lambda value: 'done', payload)
        job_ref = weakref.ref(job)
        job.signals.result.connect(lambda value, captured=callback_payload: received.append(value))
        self.owner.start_worker(job)
        del job, payload, callback_payload
        self.drain()
        self.assertEqual(received, ['done'])
        self.assertFalse(self.owner._workers)
        self.assertIsNone(job_ref())
        self.assertIsNone(input_ref())
        self.assertIsNone(callback_ref())
        self.assertTrue(all(thread == self.app.thread() for thread in self.owner.status_threads))

    def test_error_delivered_before_inputs_are_released(self):
        def fail(value):
            raise ValueError('expected worker failure')

        payload = _Payload()
        input_ref = weakref.ref(payload)
        received = []
        job = Worker(fail, payload)
        job_ref = weakref.ref(job)
        job.signals.error.connect(received.append)
        with patch('kinetic_cut.ui.logging.exception'):
            self.owner.start_worker(job)
            del job, payload
            self.drain()
        self.assertEqual(len(received), 1)
        self.assertIn('expected worker failure', received[0])
        self.assertFalse(self.owner._workers)
        self.assertIsNone(job_ref())
        self.assertIsNone(input_ref())

    def test_active_job_keeps_inputs_until_completion_is_processed(self):
        started, release = threading.Event(), threading.Event()

        def work(value):
            started.set()
            if not release.wait(5):
                raise RuntimeError('test did not release worker')
            return 'done'

        payload = _Payload()
        input_ref = weakref.ref(payload)
        job = Worker(work, payload)
        job_ref = weakref.ref(job)
        self.owner.start_worker(job)
        del job, payload
        try:
            self.assertTrue(started.wait(5))
            self.app.processEvents()
            gc.collect()
            self.assertEqual(len(self.owner._workers), 1)
            self.assertIsNotNone(job_ref())
            self.assertIsNotNone(input_ref())
        finally:
            release.set()
        self.drain()
        self.assertFalse(self.owner._workers)
        self.assertIsNone(job_ref())
        self.assertIsNone(input_ref())

    def test_maintenance_is_retained_and_finishes_like_foreground_work(self):
        started, release = threading.Event(), threading.Event()
        job=Worker(lambda:(started.set(),release.wait(5)))
        job.maintenance=True; self.owner.start_worker(job)
        try:
            self.assertTrue(started.wait(5)); self.assertIn(job,self.owner._workers)
        finally:release.set()
        self.drain(); self.assertFalse(self.owner._workers)

    def test_only_user_work_shows_task_indicator(self):
        label=QLabel(); progress=QProgressBar()
        maintenance=Worker(lambda:None); maintenance.maintenance=True
        ordinary=Worker(lambda:None)
        owner=SimpleNamespace(_workers={maintenance},job_status=label,job_progress=progress)
        try:
            MainWindow.update_job_status(owner)
            self.assertEqual(label.text(),'Background tasks'); self.assertTrue(progress.isHidden())
            owner._workers.add(ordinary); MainWindow.update_job_status(owner)
            self.assertFalse(progress.isHidden())
            self.assertEqual(label.text(),'1 background task')
            owner._workers.remove(ordinary); MainWindow.update_job_status(owner)
            self.assertEqual(label.text(),'Background tasks'); self.assertTrue(progress.isHidden())
        finally:
            label.deleteLater(); progress.deleteLater()
            maintenance.signals.deleteLater(); ordinary.signals.deleteLater()

    def test_automatic_audio_jobs_do_not_show_count_history_or_success_logs(self):
        from kinetic_cut.model import MediaItem, TimelineItem
        from kinetic_cut.transport import TimelineTransport
        from kinetic_cut.workspace import BackgroundTasks
        host=QWidget();panel=BackgroundTasks(host)
        label=QLabel(host);progress=QProgressBar(host);status=Mock()
        self.owner.background_tasks=panel;self.owner.job_status=label;self.owner.job_progress=progress
        self.owner.settings={};self.owner.statusBar=lambda:status
        self.owner.update_job_status=lambda:MainWindow.update_job_status(self.owner)
        t=SimpleNamespace(window=self.owner,audio_pending=set(),audio_failed=set(),closed=False,sync=Mock())
        t.remember_audio_preview=lambda item,target:TimelineTransport.remember_audio_preview(t,item,target)
        t.audio_ready=lambda key:TimelineTransport.audio_ready(t,key)
        try:
            with tempfile.TemporaryDirectory() as temp, patch('kinetic_cut.config.CACHE_DIR',Path(temp)), patch('kinetic_cut.ui.record_action') as record:
                source=Path(temp)/'source.wav';source.write_bytes(b'fixture')
                media=MediaItem('m',str(source),'audio','Source',3,has_audio=True)
                for n in range(3):
                    entered,release=threading.Event(),threading.Event()
                    def prepare(args,**kwargs):
                        entered.set()
                        if not release.wait(3):raise RuntimeError('Test did not release audio worker')
                        Path(args[-1]).write_bytes(b'prepared audio')
                    with patch('kinetic_cut.transport.run_process',prepare):
                        TimelineTransport.processed_audio(t,TimelineItem('clip','m','audio_1',0,2,pitch_cents=n+1),media)
                        try:
                            self.assertTrue(entered.wait(3))
                            self.assertEqual(len(self.owner._workers),1)  # Still owned during processing/close.
                            self.assertEqual(label.text(),'Background tasks')
                            self.assertTrue(progress.isHidden())
                            self.assertFalse(panel.active)
                        finally:release.set()
                        self.drain()
                    self.assertFalse(self.owner._workers)
                    self.assertFalse(panel.history)
                    self.assertEqual(panel.rows.count(),0)
                record.assert_not_called()
                with patch('kinetic_cut.transport.run_process',side_effect=RuntimeError('expected audio failure')), patch('kinetic_cut.ui.logging.exception'):
                    TimelineTransport.processed_audio(t,TimelineItem('bad','m','audio_1',0,2,pitch_cents=99),media)
                    self.drain()
                self.assertTrue(t.audio_failed)
                status.showMessage.assert_called_once()
                self.assertEqual(record.call_args.args[0],'job.failed')
                self.assertFalse(panel.history)
                self.assertEqual(label.text(),'Background tasks')
                self.assertTrue(progress.isHidden())
        finally:
            panel.close();host.close();host.deleteLater()

    def test_background_task_history_keeps_active_jobs_and_bounds_finished_rows(self):
        from kinetic_cut.workspace import BackgroundTasks
        owner = QWidget()
        panel = BackgroundTasks(owner)
        panel.show()
        try:
            active = Worker(lambda: None)
            active.task_label = 'Render video'
            panel.add(active)
            self.assertIn('Queued', panel.rows.item(0).text())
            active.signals.started.emit(100.0)
            self.app.processEvents()
            self.assertIn('Running', panel.rows.item(0).text())
            for index in range(12):
                finished = Worker(lambda: None)
                finished.task_label = f'Waveform {index}'
                panel.add(finished)
                panel.finish(finished.signals)
            self.assertEqual(len(panel.history), 10)
            self.assertEqual(panel.rows.count(), 10)
            self.assertIn('Render video', panel.rows.item(0).text())
            self.assertIn('Waveform 11', panel.rows.item(1).text())
            self.assertFalse(panel.rows.item(1).icon().isNull())
            panel.clear_button.click()
            self.assertEqual(panel.rows.count(), 1)
            active.signals.error.emit('Operation cancelled.')
            self.app.processEvents()
            active.signals.task_finished_at = 172.5
            panel.finish(active.signals)
            self.assertIn('Cancelled  ·  1m 12s', panel.rows.item(0).text())
        finally:
            panel.close()
            owner.deleteLater()
