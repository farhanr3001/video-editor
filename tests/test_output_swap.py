"""Replacing a render whose old file is open in another program."""
import ctypes,os,stat,subprocess,sys,tempfile,threading,time,unittest
from ctypes import wintypes
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication
from kinetic_cut import output_swap
from kinetic_cut.model import Project,TimelineItem,MediaItem


def hold(path,share):
    k=ctypes.WinDLL('kernel32'); k.CreateFileW.restype=wintypes.HANDLE; k.CloseHandle.argtypes=[wintypes.HANDLE]
    handle=k.CreateFileW(str(path),0x80000000,share,None,3,0,None); assert handle not in (None,wintypes.HANDLE(-1).value)
    return lambda:k.CloseHandle(handle)


@unittest.skipUnless(os.name=='nt','Windows file locking')
class SwapTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.dir=Path(t.name); (self.dir/'temp').mkdir()
        self.new=self.dir/'temp'/'render.mp4'; self.new.write_bytes(b'new'); self.old=self.dir/'My video.mp4'; self.old.write_bytes(b'old')
    def test_plain_missing_and_read_only(self):
        self.assertEqual(output_swap.place(self.new,self.old,wait=0),str(self.old)); self.assertEqual(self.old.read_bytes(),b'new')
        self.new.write_bytes(b'again'); os.chmod(self.old,stat.S_IREAD); output_swap.place(self.new,self.old,wait=0); self.assertEqual(self.old.read_bytes(),b'again')
        self.old.unlink(); self.new.write_bytes(b'first'); output_swap.place(self.new,self.old,wait=0); self.assertEqual(self.old.read_bytes(),b'first')
    def test_a_program_that_shares_the_file_never_stops_the_swap(self):
        release=hold(self.old,7); self.addCleanup(release)
        self.assertEqual(output_swap.place(self.new,self.old,wait=0),str(self.old)); self.assertEqual(self.old.read_bytes(),b'new'); self.assertEqual(os.listdir(self.dir/'temp'),[])
    def test_a_short_lock_is_waited_out(self):
        release=hold(self.old,3); threading.Timer(.6,release).start(); said=[]
        self.assertEqual(output_swap.place(self.new,self.old,progress=lambda v,t:said.append(t)),str(self.old)); self.assertEqual((self.old.read_bytes(),len(said)),(b'new',1))
    def test_a_lasting_lock_keeps_both_files_and_names_the_program(self):
        release=hold(self.old,3); self.addCleanup(release); (self.dir/'My video (2).mp4').write_bytes(b'x')
        got=output_swap.place(self.new,self.old,True,wait=.3); self.assertEqual(Path(got).name,'My video (3).mp4'); self.assertEqual((Path(got).read_bytes(),self.old.read_bytes()),(b'new',b'old'))
        self.assertEqual(output_swap.explain(self.old,got),'Kinetic Cut has "My video.mp4" open, so it could not be replaced. Your new video was saved as "My video (3).mp4" in the same folder.')
    def test_internal_renders_still_report_a_lasting_lock_and_cancel_is_honoured(self):
        release=hold(self.old,3); self.addCleanup(release)
        with self.assertRaises(PermissionError):output_swap.place(self.new,self.old,wait=.2)
        with self.assertRaisesRegex(RuntimeError,'cancelled'):output_swap.place(self.new,self.old,True,cancelled=lambda:True)
        self.assertEqual((self.new.read_bytes(),self.old.read_bytes()),(b'new',b'old'))

def taskbar_active():
    from PySide6.QtCore import Qt
    return Qt.ApplicationActive


@unittest.skipUnless(os.name=='nt','Windows file locking')
class QueueTests(unittest.TestCase):
    def setUp(self):
        from kinetic_cut.ui import MainWindow
        QApplication.instance() or QApplication([]); t=tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(t.cleanup); self.dir=Path(t.name)
        self.w=w=MainWindow(); w.autosave_timer.stop(); self.addCleanup(lambda:(w.close(),w.deleteLater(),QApplication.processEvents()))
        p=Project(timeline=[TimelineItem('t','','video_1',0,.3,role='title',title_text='Hi')]); p.settings.width,p.settings.height=180,320; w.set_project(p)
        d=self.d=w.delivery; d.location.setText(str(self.dir)); d.name.setText('clip'); self.old=self.dir/'clip.mp4'; self.old.write_bytes(b'old')
    def add(self):
        from PySide6.QtWidgets import QMessageBox; self.d.name.setText('clip')
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes),patch.object(QMessageBox,'warning') as warned:self.d.add_job(); return warned
    def render(self):
        with patch('kinetic_cut.config.save_settings'):
            self.d.render_all(); limit=time.monotonic()+90
            while self.d.running and time.monotonic()<limit:QApplication.processEvents(); time.sleep(.02)
        return self.d.jobs[-1]
    def test_real_render_over_a_file_that_is_playing_elsewhere(self):
        code=f"import sys;f=open({str(self.old)!r},'rb');print('open',flush=True);sys.stdin.read()"
        player=subprocess.Popen([sys.executable,'-c',code],stdin=subprocess.PIPE,stdout=subprocess.PIPE); self.addCleanup(lambda:(player.communicate(),None)); player.stdout.readline()
        with patch.object(output_swap,'WAIT',.5):self.add(); job=self.render()
        self.assertEqual((job['state'],Path(job['output']).name,job['error']),('Complete','clip (2).mp4',''),job['error']); self.assertGreater(Path(job['output']).stat().st_size,500); self.assertEqual(self.old.read_bytes(),b'old')
        self.assertIn('python',job['notice'].lower()); self.assertIn('clip (2).mp4',self.d._notice_box.text()); self.d._notice_box.close(); self.assertFalse([n for n in os.listdir(self.dir) if n.startswith('.kinetic')])
        player.stdin.close(); player.wait(10); player.stdin=None; self.add(); job=self.render(); self.assertEqual((job['output'],job['state']),(str(self.old),'Complete')); self.assertGreater(self.old.stat().st_size,500); self.assertNotIn('notice',job)
    def test_taskbar_shows_the_whole_queue_and_disappears(self):
        from kinetic_cut import taskbar
        seen=[]; original=taskbar.TaskbarProgress.set
        def record(bar,state,value=0.):original(bar,state,value); seen.append(bar.shown)
        with patch.object(taskbar.TaskbarProgress,'set',record):
            self.old.unlink(); self.add(); second=dict(self.d.jobs[0],output=str(self.dir/'b.mp4')); self.d.jobs.append(second); self.render()
            values=[v for s,v in seen if s==taskbar.NORMAL]; self.assertEqual(values,sorted(values)); self.assertGreaterEqual(values[-1],90); self.assertEqual(seen[-1],(taskbar.NONE,0)); self.assertTrue(all(v<=50 for v in values[:2]))
            d=self.d
            with patch('kinetic_cut.workspace.export',side_effect=ValueError('broken')):self.add(); self.assertEqual(self.render()['state'],'Failed')
            self.assertEqual(seen[-1],(taskbar.ERROR,100)); d.taskbar_seen(taskbar_active()); self.assertEqual(seen[-1],(taskbar.NONE,0))
            d.jobs.clear(); d.running=True; d.run_jobs=[]; self.add(); d.run_jobs.append(d.jobs[0]); d.jobs[0]['state']='Rendering'; d.taskbar_progress(.4); self.assertEqual(seen[-1],(taskbar.NORMAL,40)); d.render_cancel=threading.Event(); d.render_cancel.set(); d.complete(d.jobs[0],'Failed'); self.assertEqual(seen[-1],(taskbar.NONE,0))
    def test_a_failed_job_does_not_block_its_name_and_sources_are_protected(self):
        self.add(); self.add().assert_called_once(); self.assertEqual(len(self.d.jobs),1)
        self.d.jobs[0]['state']='Failed'; self.add().assert_not_called(); self.assertEqual(len(self.d.jobs),2); self.d.jobs.clear()
        self.w.project.media.append(MediaItem('m',str(self.old).upper(),'video','clip',1)); self.add().assert_called_once(); self.assertEqual(self.d.jobs,[])


if __name__=='__main__':unittest.main()
