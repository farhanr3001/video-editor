import os,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication,QMessageBox
APP=QApplication.instance() or QApplication([])
from kinetic_cut import vocal_component as V,vocal_ui as U
from kinetic_cut.model import MediaItem,Project,TimelineItem


class PlanTests(unittest.TestCase):
    def test_pieces_share_ranges_and_map_back_exactly(self):
        ranges,offsets=V.plan_ranges([('b',10.5,2),('a',3,1.25),('c',12.6,1),('d',40,5)],42)
        self.assertEqual([round(a,6) for a,_ in ranges],[2,9.5,39]); self.assertAlmostEqual(ranges[2][1],6,4)  # past the end only as far as the clip itself
        starts=[sum(r[1] for r in ranges[:n]) for n in range(3)]
        for key,n,source in (('a',0,3),('b',1,10.5),('c',1,12.6),('d',2,40)):self.assertAlmostEqual(offsets[key],starts[n]+source-ranges[n][0],9)
        self.assertEqual(V.plan_ranges([('a',.2,1)],None)[0][0][0],0)

    def test_only_the_graphics_card_is_ever_used(self):
        calls=[]
        def run(args,*_,**__):calls.append(args[0]); raise RuntimeError('CUDA out of memory. Tried to allocate')
        with tempfile.TemporaryDirectory() as folder,patch.object(V,'monitored',run):
            with patch.object(V,'graphics_runtime',return_value=Path('gpu')),self.assertRaisesRegex(RuntimeError,'Close other programs'):V._separate('root',['a.wav'],'v.wav',Path(folder),lambda _:None,threading.Event())
            self.assertEqual(calls,[str(Path('gpu')/'python.exe')])
            with patch.object(V,'graphics_runtime',return_value=None),self.assertRaisesRegex(RuntimeError,'NVIDIA'):V._separate('root',['a.wav'],'v.wav',Path(folder),lambda _:None,threading.Event())
            self.assertEqual(len(calls),1)


class ReplaceTests(unittest.TestCase):
    def setUp(self):
        from kinetic_cut.ui import MainWindow
        folder=tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup); self.root=Path(folder.name)
        self.w=w=MainWindow(); w.autosave_timer.stop(); self.addCleanup(lambda:(w.close(),w.deleteLater(),APP.processEvents()))
        for name in ('take.mp4','other.mp3'):(self.root/name).touch()
        clip=lambda key,media,track,start,source,**more:TimelineItem(key,media,track,start,2,in_point=source,**more)
        self.p=p=Project(media=[MediaItem('m',str(self.root/'take.mp4'),'video','take.mp4',60,1920,1080,60,True),MediaItem('o',str(self.root/'other.mp3'),'audio','other',60,has_audio=True)])
        p.timeline=[clip('a','m','audio_1',0,5,link_id='x'),clip('b','m','audio_1',2,20,speed=1.5,gain_db=-3),clip('c','m','audio_1',9,30),clip('o','o','audio_1',12,0),clip('z','m','audio_2',0,5),clip('v','m','video_1',0,5,link_id='x')]
        p.ensure_track_model(); self.jobs=[]
        for target in (patch.object(w,'start_worker',side_effect=lambda job,**_:self.jobs.append(job)),patch.object(w.transport,'sync'),patch.object(V,'ready',return_value=True),patch.object(V,'graphics_runtime',return_value=Path('gpu')),patch('kinetic_cut.media.probe')):target.start(); self.addCleanup(target.stop)
        w.set_project(p); w.model_changed(); w.select_item('b'); self.jobs.clear()

    def start(self,scope,name):
        self.saved=str(self.root/name)
        with patch.object(U,'ask_scope',return_value=scope) as asked,patch.object(U.QFileDialog,'getSaveFileName',return_value=(self.saved,'')) as chooser:U.begin(self.w)
        self.chooser=chooser; return asked

    def finish(self,duration=20.):
        Path(self.saved).touch(); self.jobs[-1].signals.result.emit(MediaItem('vocal',self.saved,'audio','vocals',duration,has_audio=True))

    def test_every_piece_of_the_same_audio_on_the_layer_is_replaced_in_place(self):
        before={i.id:(i.track,i.start,i.duration,i.speed,i.gain_db,i.link_id) for i in self.p.timeline}
        asked=self.start('all','take-vocals.flac'); self.assertEqual(asked.call_args.args[2],3); self.assertTrue(self.chooser.call_args.args[2].endswith('take-vocals.flac'))
        with patch.object(V,'process_ranges') as process:self.jobs[-1].function()
        ranges=process.call_args.args[2]; self.assertEqual([r[0] for r in ranges],[4,19,29])
        with patch.object(QMessageBox,'question',side_effect=AssertionError('already agreed')):self.finish()
        self.assertEqual({i.id:(i.track,i.start,i.duration,i.speed,i.gain_db,i.link_id) for i in self.w.project.timeline},before)
        points={i.id:(i.media_id,round(i.in_point,3)) for i in self.w.project.timeline}
        self.assertEqual(points,dict(a=('vocal',1),b=('vocal',5),c=('vocal',10),o=('o',0),z=('m',5),v=('m',5)))
        self.assertIn('vocal',self.w.timeline.waveform_pending,'the waveform is requested at once')
        self.w.undo(); self.assertEqual([self.w.project.item_by_id(k).media_id for k in 'abc'],['m']*3)

    def test_only_this_clip_and_cancel(self):
        self.start('','x.mp3'); self.assertFalse(self.jobs)
        self.start('one','x.mp3')
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes):self.finish()
        self.assertEqual([self.w.project.item_by_id(k).media_id for k in 'abc'],['m','vocal','m']); self.assertEqual(self.w.project.item_by_id('b').in_point,0)

    def test_a_clip_changed_meanwhile_is_left_alone(self):
        self.start('all','y.flac'); self.w.project.item_by_id('c').gain_db=2; self.finish()
        self.assertEqual([self.w.project.item_by_id(k).media_id for k in 'abc'],['vocal','vocal','m'])

    def test_single_use_is_not_asked_and_taken_names_are_avoided(self):
        self.w.select_item('z'); (self.root/'take-vocals.mp3').touch(); asked=self.start('all','q.mp3'); self.assertFalse(asked.called)
        self.assertTrue(self.chooser.call_args.args[2].endswith('take-vocals 2.mp3'))


if __name__=='__main__':unittest.main()
