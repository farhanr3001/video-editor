"""Background work serves the open timeline, waits when another one opens, and copies only what is used."""
import subprocess,tempfile,threading,time,unittest,wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication,QMainWindow
from kinetic_cut import preview_parts as parts, waveforms
from kinetic_cut.job_pause import JobToken,wait_while_paused
from kinetic_cut.model import MediaItem,Project,TimelineItem
from kinetic_cut.preview_quality import PreviewQuality
from kinetic_cut.process import popen,run


class Ranges(unittest.TestCase):
    def test_a_short_edit_of_a_long_recording_copies_only_its_parts(self):
        media=MediaItem('m','x.mp4','video','long',3770,1920,1080,60)
        chosen=parts.plan(media,[(600,660),(2000,2100)])
        self.assertTrue(parts.covers(chosen,[(600,660),(2000,2100)]));self.assertLess(sum(b-a for a,b in chosen),190)
        self.assertEqual(chosen[0][0],0.)
        self.assertIsNone(parts.plan(media,[(0,3000)]));self.assertIsNone(parts.plan(MediaItem('s','x.mp4','video','short',60),[(1,2)]))
    def test_without_and_line_segments(self):
        self.assertEqual(parts.without([(0,10)],[(2,3),(5,12)]),[(0,2),(3,5)])
        p=Project(media=[MediaItem('m','x','video','m',500)],timeline=[TimelineItem('a','m','video_1',0,10,in_point=100),TimelineItem('b','m','video_1',10,10,in_point=300)])
        self.assertEqual(parts.segments(p,{'m':[(90,200)]}),[(0,10,True),(10,20,False)])
        self.assertEqual(parts.segments(p,{'m':None}),[(0,20,True)]);self.assertEqual(parts.segments(p,{}),[])
        p.ensure_track_model();p.video_tracks=list(dict.fromkeys([*p.video_tracks,'video_2']))
        p.timeline.append(TimelineItem('c','m','video_2',5,5,in_point=400))     # an unfinished layer above
        self.assertEqual(parts.segments(p,{'m':[(90,200)]}),[(0,5,True),(5,20,False)])


class Switching(unittest.TestCase):
    def setUp(self):
        self.app=QApplication.instance() or QApplication([]);self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);root=Path(self.temp.name)
        self.media=[]
        for name in 'ab':
            path=root/(name+'.mp4');path.write_bytes(b'x');self.media.append(MediaItem(name,str(path),'video',name,3600,1920,1080,60,True,video_codec='h264'))
        self.w=QMainWindow();self.w.settings={'optimized_preview':True};self.w.proxies={};self.w.preview=SimpleNamespace(frames={});self.paused=[]
        self.w.transport=SimpleNamespace(closed=False,playing=False,decoders={},sync=lambda force:None)
        self.w.set_worker_paused=lambda worker,paused:self.paused.append((worker,paused))
        self.jobs=[];self.w.start_worker=self.jobs.append;self.open('one');self.q=PreviewQuality(self.w)
        for p in (patch('kinetic_cut.media.proxy_path',return_value=root/'absent.mp4'),):p.start();self.addCleanup(p.stop)
    def tearDown(self):self.q.close();self.w.deleteLater();self.app.sendPostedEvents(None,QEvent.DeferredDelete)
    def open(self,name):
        lines={'one':[TimelineItem('1','a','video_1',0,30,in_point=100)],'two':[TimelineItem('2','b','video_1',0,30,in_point=100)],'three':[TimelineItem('3','a','video_1',0,30,in_point=2000)]}
        rows=[dict(id=key,name=key,number=1,data=dict(timeline=[dict(media_id=i.media_id) for i in value])) for key,value in lines.items() if key!=name]
        p=Project(media=self.media,timeline=lines[name]);p.created_at='same';p.active_timeline_id=name;p.other_timelines=rows;self.w.project=p
    def token(self,index):return self.jobs[index].kwargs['cancel']
    def test_only_the_open_timeline_is_prepared_and_a_switch_pauses(self):
        self.q.request();self.assertEqual(len(self.jobs),1);self.assertEqual(self.jobs[0].args[0].id,'a')
        self.assertLess(sum(b-a for a,b in self.jobs[0].args[1]),60)
        self.open('two');self.q.request()
        self.assertEqual(len(self.jobs),2);self.assertEqual(self.jobs[1].args[0].id,'b')
        self.assertTrue(self.token(0).paused);self.assertFalse(self.token(0).is_set())
        self.open('one');self.q.request()       # back again: the same job carries on
        self.assertEqual(len(self.jobs),2);self.assertFalse(self.token(0).paused);self.assertTrue(self.token(1).paused)
    def test_same_recording_other_part_belongs_to_its_timeline(self):
        self.q.request();self.open('three');self.q.request()
        self.assertEqual(len(self.jobs),2);self.assertTrue(self.token(0).paused);self.assertTrue(parts.covers(self.jobs[1].args[1],[(2000,2030)]))
    def test_fast_switching_starts_no_pile_of_jobs(self):
        for name in ('one','two','three')*20:self.open(name);self.q.request()
        self.assertEqual(len(self.jobs),3);self.assertEqual([self.token(i).paused for i in range(3)],[True,True,False])
    def test_coming_back_after_many_timelines_keeps_the_first_job(self):
        self.q.PARKED=1
        for name in ('one','two','one'):self.open(name);self.q.request()
        self.assertEqual(len(self.jobs),2);self.assertFalse(self.token(0).is_set() or self.token(0).paused)
        self.jobs[0].signals.progress.emit((.5,'',[(95,115)]))
        self.open('three');self.q.request();self.assertTrue(self.token(1).is_set());self.assertTrue(self.token(0).paused)     # least progress goes
    def test_playing_pauses_a_copy_and_stopping_resumes(self):
        self.q.request();self.q.playback(True);self.assertTrue(self.token(0).paused);self.assertEqual(self.paused[-1],(self.jobs[0],True))
        self.q.playback(False);self.assertFalse(self.token(0).paused);self.assertEqual(self.paused[-1],(self.jobs[0],False))
    def test_new_project_and_close_stop_waiting_jobs(self):
        self.q.request();self.open('two');self.q.request();self.w.project.created_at='other';self.w.project.other_timelines=[];self.q.request()
        self.assertTrue(self.token(0).is_set());self.q.close();self.assertTrue(self.token(1).is_set())
    def test_progress_and_finish_reach_the_line(self):
        self.w.timeline=SimpleNamespace(viewport=lambda:SimpleNamespace(update=lambda *a:None))
        self.q.request();self.assertEqual(self.w.timeline.copy_segments,[(0,30,False)])
        self.jobs[0].signals.progress.emit((.5,'',[(95,115)]));self.assertEqual(self.w.timeline.copy_segments,[(0,15,True),(15,30,False)])


class Compounds(unittest.TestCase):
    def test_a_preview_waits_for_its_timeline_and_an_outdated_one_stops(self):
        from kinetic_cut.compound_ui import CompoundController
        c=CompoundController.__new__(CompoundController);states=[]
        project=SimpleNamespace(created_at=1,active_timeline_id='one',other_timelines=[dict(id='two')])
        c.w=SimpleNamespace(project=project,set_worker_paused=lambda worker,paused:states.append((worker,paused)))
        mine,other,old=JobToken(),JobToken(),JobToken()
        c.cancellations={'mine':mine,'other':other,'old':old};c.homes={'mine':(1,'one'),'other':(1,'two'),'old':(1,'one')};c.workers={'other':'job'}
        c._hold_other_timelines({'mine'})
        self.assertFalse(mine.paused or mine.is_set());self.assertTrue(other.paused);self.assertTrue(old.is_set());self.assertEqual(states,[('job',True)])
        project.active_timeline_id='two';project.other_timelines=[dict(id='one')];c._hold_other_timelines({'other'})
        self.assertTrue(mine.paused);self.assertFalse(other.paused);self.assertEqual(states[-1],('job',False))


class RealPrograms(unittest.TestCase):
    def test_a_paused_program_stands_still_and_carries_on(self):
        import sys
        with tempfile.TemporaryDirectory() as folder:
            log=Path(folder)/'n.txt';child=popen([getattr(sys,'_base_executable',sys.executable),'-c',f"import time\nfor n in range(400):\n open({str(log)!r},'a').write('x');time.sleep(.01)"])
            try:
                while not log.exists():time.sleep(.01)
                token=JobToken();token.hold('away');sizes=[]
                def watch():
                    time.sleep(.2);sizes.append(log.stat().st_size);time.sleep(.4);sizes.append(log.stat().st_size);token.release('away')
                threading.Thread(target=watch).start();held=wait_while_paused(child,token)
                self.assertEqual(sizes[0],sizes[1]);self.assertGreater(held,.5);time.sleep(.3);self.assertGreater(log.stat().st_size,sizes[1])
            finally:child.kill();child.wait()
    def test_waveform_waits_and_continues_with_the_same_result(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'a.wav';data=(np.random.default_rng(1).integers(-9000,9000,(waveforms.RATE*20,2))).astype('<i2')
            with wave.open(str(path),'wb') as out:out.setnchannels(2);out.setsampwidth(2);out.setframerate(waveforms.RATE);out.writeframes(data.tobytes())
            with patch('kinetic_cut.config.CACHE_DIR',Path(folder)/'one'):whole=waveforms.waveform(str(path))
            with patch('kinetic_cut.config.CACHE_DIR',Path(folder)/'two'),patch('kinetic_cut.waveforms.popen',side_effect=popen) as started:
                asked=iter([True]*5+[False]);self.assertIsNone(waveforms.waveform(str(path),wanted=lambda:next(asked)))
                self.assertEqual(len(waveforms._parked),1);again=waveforms.waveform(str(path));self.assertEqual(started.call_count,1)
            self.assertFalse(waveforms._parked);self.assertTrue(np.array_equal(whole.peaks,again.peaks))
    def test_part_copy_keeps_source_times_and_reuses_what_it_has(self):
        import av
        with tempfile.TemporaryDirectory() as folder,patch('kinetic_cut.media.CACHE_DIR',Path(folder)),patch('kinetic_cut.exporter.automatic_encoder',return_value='CPU'):
            (Path(folder)/'proxies').mkdir();source=Path(folder)/'s.mp4'
            run(['ffmpeg','-loglevel','error','-y','-f','lavfi','-i','testsrc2=size=1280x96:rate=30000/1001:duration=150','-c:v','libx264','-preset','ultrafast','-g','250','-threads','2',str(source)],check=True)
            media=MediaItem('m',str(source),'video','s',150.,1280,96,30000/1001)
            def frames(path,a,b):
                with av.open(str(path)) as c:
                    v=c.streams.video[0];c.seek(int(a/v.time_base),stream=v,backward=True);out=[]
                    for f in c.decode(v):
                        if f.time>b:break
                        if f.time>=a:out.append((f.time,f.reformat(240,72,'gray').to_ndarray().astype(int)))
                    return out
            def same(path,a,b):
                got=frames(path,a,b);want=frames(source,a-.1,b+.1);self.assertGreaterEqual(len(got),int((b-a)*29))
                for at,image in got:self.assertLess(abs(min(want,key=lambda row:abs(row[1]-image).mean())[0]-at),.002)
            first=parts.plan(media,[(40,42)]);one=parts.generate_parts(media,first);same(one,40,42)
            self.assertEqual([tuple(round(x,3) for x in r) for r in parts.existing(media,False)[0][1]],[tuple(round(x,3) for x in r) for r in first])
            second=parts.plan(media,[(40,42),(48,50),(100,101)],first);seen=[]
            two=parts.generate_parts(media,second,sources=parts.existing(media,False),progress=lambda f,m,done:seen.append(done))
            self.assertTrue(parts.covers(seen[0],first));same(two,45.5,49);same(two,100,101)
            token=JobToken();token.set()
            with self.assertRaises(InterruptedError):parts.generate_parts(media,parts.plan(media,[(70,71)]),cancel=token)
            self.assertEqual(sorted(p.name for p in (Path(folder)/'proxies').iterdir()),sorted(Path(p).name for p in (one,two)))


if __name__=='__main__':unittest.main()
