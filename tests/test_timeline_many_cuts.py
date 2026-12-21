"""A timeline full of small cuts must stay light to hover, click, move, resize and undo.

Owner report, 20 December 2026: the timeline felt heavy once it held many cut clips.
Measured causes, each guarded here: the lane layout was recomputed for every clip on
every redraw; a resize copied and re-indexed every clip on screen at each mouse step;
undo, history and autosave deep-copied every clip through the general copier; and the
inspector restyled its tab bar on every click.
"""
import copy,dataclasses,os,tempfile,unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen');os.environ.setdefault('KINETIC_CUT_HOME',tempfile.mkdtemp());os.environ.setdefault('KINETIC_CUT_SILENT','1')
from PySide6.QtWidgets import QApplication
from kinetic_cut.model import Project,MediaItem,TimelineItem,Caption,Transform,Transition
from kinetic_cut import runtime_index
from kinetic_cut.gpu_timeline import resize_preview

app=QApplication.instance() or QApplication([])


def project(count=40):
    p=Project(media=[MediaItem('m','C:/fixtures/none.mp4','video','clip',4000,1920,1080,60.,True)]);p.ensure_track_model();p.add_track('video')
    items=[]
    for k in range(count):
        for track in p.video_tracks[:2]:items.append(TimelineItem(f'{track}-{k}','m',track,k*1.,1.,in_point=k*1.,link_id=f'l{k}',transform=Transform(.5,.5,1)))
        items.append(TimelineItem(f'a-{k}','m','audio_1',k*1.,1.,in_point=k*1.,link_id=f'l{k}'))
    p.timeline=items;p.captions=[Caption(f'c{k}',k*1.,k+.8,'word') for k in range(count)];return p


class QuickCopyTests(unittest.TestCase):
    def general(self,item):
        out=type(item).__new__(type(item));out.__dict__.update({k:copy.deepcopy(v) for k,v in item.__dict__.items() if k!='_index_owners'});return out
    def test_clip_copy_equals_the_general_copier_and_shares_nothing(self):
        item=TimelineItem('x','m','video_1',1.,2.,transform=Transform(.4,.6,1.5))
        item.effects=[{'type':'Blur','amount':3,'points':[(0,1),(2,3)],'nested':{'a':[1,2,{'b':None}]}}]
        item.keyframes={'opacity':[{'time':0.,'value':1.},{'time':1.,'value':.5}]}
        clone=copy.deepcopy(item)
        self.assertEqual(dataclasses.asdict(clone),dataclasses.asdict(self.general(item)));self.assertEqual(clone,item)
        self.assertIsNot(clone.transform,item.transform);self.assertIsNot(clone.effects,item.effects)
        self.assertIsNot(clone.effects[0],item.effects[0]);self.assertIsNot(clone.effects[0]['nested']['a'][2],item.effects[0]['nested']['a'][2])
        self.assertIsNot(clone.keyframes['opacity'][0],item.keyframes['opacity'][0])
        clone.effects[0]['nested']['a'][2]['b']=7;clone.transform.x=.9;clone.keyframes['opacity'].append({})
        self.assertIsNone(item.effects[0]['nested']['a'][2]['b']);self.assertEqual(item.transform.x,.4);self.assertEqual(len(item.keyframes['opacity']),2)
    def test_copy_does_not_carry_index_observers(self):
        p=project(3);p.runtime_index;clone=copy.deepcopy(p.timeline[0])
        self.assertNotIn('_index_owners',clone.__dict__);clone.start=50.;self.assertNotEqual(p.timeline[0].start,50.)
    def test_whole_project_copy_is_equal_and_independent(self):
        p=project(12);p.transitions=[Transition('t','Cross Dissolve',track=p.video_tracks[0],start=.75,duration=.5,left_item_id=p.timeline[0].id,right_item_id=p.timeline[3].id,properties={'softness':.2})]
        clone=copy.deepcopy(p);self.assertEqual(dataclasses.asdict(clone),dataclasses.asdict(p))
        clone.timeline[0].duration=9.;clone.captions[0].text='changed'
        self.assertEqual(p.timeline[0].duration,1.);self.assertEqual(p.captions[0].text,'word')
    def test_unusual_values_still_use_the_general_copier(self):
        class Odd:
            def __deepcopy__(self,memo):return 'copied by its own rule'
        self.assertEqual(runtime_index.quick_copy(Odd(),{}),'copied by its own rule')
        value={('a',1):[{1,2},bytearray(b'x')]};clone=runtime_index.quick_copy(value,{})
        self.assertEqual(clone,value);self.assertIsNot(clone[('a',1)][0],value[('a',1)][0]);self.assertIsNot(clone[('a',1)][1],value[('a',1)][1])
    def test_copy_cost_stays_small_for_a_long_timeline(self):
        import time
        p=project(500);started=time.perf_counter();copy.deepcopy(p.timeline[:]);taken=time.perf_counter()-started
        slow=time.perf_counter();[self.general(i) for i in p.timeline];general=time.perf_counter()-slow
        self.assertLess(taken,general,'the clip copier must beat the general one it replaced')


class ResizePreviewTests(unittest.TestCase):
    def full(self,p,items,resized):
        staged=copy.copy(p);staged.timeline=copy.deepcopy(items);staged.transitions=[];staged.overwrite(resized);return staged.timeline
    def shape(self,items):return sorted((i.track,round(i.start,6),round(i.duration,6),round(i.in_point,6)) for i in items)
    def test_same_clips_as_staging_every_clip(self):
        p=project(30);track=p.video_tracks[0];grown=p.item_by_id(f'{track}-10');grown.duration=3.4  # now covers 11, 12 and part of 13
        items=list(p.timeline);result=resize_preview(p,items,{grown.id})
        self.assertEqual(self.shape(result),self.shape(self.full(p,items,{grown.id})))
        self.assertEqual(len([i for i in result if i.track==track]),30-2)
    def test_only_the_covered_clips_are_copied(self):
        p=project(30);track=p.video_tracks[0];grown=p.item_by_id(f'{track}-10');grown.duration=1.5
        items=list(p.timeline);result=resize_preview(p,items,{grown.id});same=sum(any(r is i for i in items) for r in result)
        self.assertGreaterEqual(same,len(items)-3,'untouched clips are drawn from the project, not copied')
    def test_project_and_its_transitions_are_left_alone(self):
        p=project(30);track=p.video_tracks[0];a,b=p.item_by_id(f'{track}-11'),p.item_by_id(f'{track}-12')
        p.transitions=[Transition('t','Cross Dissolve',track=track,start=11.75,duration=.5,left_item_id=a.id,right_item_id=b.id)]
        grown=p.item_by_id(f'{track}-10');grown.duration=2.6;before=dataclasses.asdict(p);count=len(p.transitions)
        resize_preview(p,list(p.timeline),{grown.id})
        self.assertEqual(dataclasses.asdict(p),before);self.assertEqual(len(p.transitions),count)
    def test_nothing_under_the_clip_returns_the_same_clips(self):
        p=project(5);items=list(p.timeline);result=resize_preview(p,items,{'missing'})
        self.assertEqual(len(result),len(items));self.assertTrue(all(a is b for a,b in zip(result,items)))


class SnapSearchTests(unittest.TestCase):
    def test_same_answer_as_comparing_every_pair(self):
        import random
        from kinetic_cut.mixed_move import nearest
        random.seed(20261220)
        for round_ in range(400):
            grid=random.choice((1.,.5,.04,1/3))  # coarse grids give many exact ties
            points=[round(random.randrange(0,400)*grid,9) for _ in range(random.randrange(0,60))]
            edges=[round(random.randrange(0,400)*grid,9) for _ in range(random.randrange(1,40))]
            delta=random.choice((0.,grid/2,-grid/2,random.uniform(-5,5),grid*3))
            slow=min(((abs(edge+delta-point),edge,point) for edge in edges for point in points),default=None)
            self.assertEqual(nearest(edges,points,delta),slow,(round_,delta))
    def test_many_selected_clips_snap_without_comparing_every_pair(self):
        import time
        from kinetic_cut.mixed_move import nearest
        points=[k*.37 for k in range(6000)];edges=[k*.91+.2 for k in range(400)]
        started=time.perf_counter();found=nearest(edges,points,.013);taken=time.perf_counter()-started
        self.assertIsNotNone(found);self.assertLess(taken,.25,'2.4 million comparisons took over a second before')
    def test_moving_a_group_snaps_to_the_same_cut_as_before(self):
        from types import SimpleNamespace
        from kinetic_cut.mixed_move import snap_move
        p=project(30);track=p.video_tracks[0];moving={f'{track}-{k}' for k in range(10,14)}
        view=SimpleNamespace(project=p,pixels_per_second=50.,snap_guide=None,_move_snap=None,property=lambda name:True)
        edges=[e for i in p.timeline if i.id in moving for e in (i.start,i.start+i.duration)]
        self.assertAlmostEqual(snap_move(view,5.07,edges,moving,destination_tracks={track}),5.);self.assertIsNotNone(view.snap_guide)
        view.property=lambda name:False;self.assertEqual(snap_move(view,5.07,edges,moving,destination_tracks={track}),5.07);self.assertIsNone(view.snap_guide)


class LayoutAndPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from kinetic_cut.ui import MainWindow
        cls.w=MainWindow();cls.w.autosave_timer.stop();cls.w.resize(1300,800);cls.w.show();cls.w.set_project(project(40));app.processEvents()
    @classmethod
    def tearDownClass(cls):
        cls.w._closing=True;cls.w.project.path='';cls.w.close();app.processEvents()
    def test_layout_frame_gives_the_same_rectangles_and_always_ends(self):
        t=self.w.timeline;tracks=t.tracks()+['nowhere'];plain=[(t.track_rect(k),t.section_rect(k)) for k in tracks]
        with t.layout_frame():
            with t.layout_frame():inside=[(t.track_rect(k),t.section_rect(k)) for k in tracks]
            self.assertIsNotNone(t._frame_sec_rects,'the inner pass must not end the outer one')
            self.assertEqual([(t.track_rect(k),t.section_rect(k)) for k in tracks],inside)
        self.assertEqual(inside,plain);self.assertIsNone(t._frame_sec_rects);self.assertIsNone(t._frame_track_rects);self.assertIsNone(t._frame_names)
        with self.assertRaises(RuntimeError):
            with t.layout_frame():raise RuntimeError('stop')
        self.assertIsNone(t._frame_sec_rects);self.assertIsNone(t._frame_names)
    def test_layout_is_worked_out_once_inside_a_frame(self):
        t=self.w.timeline;calls=[];original=t.display_tracks
        t.display_tracks=lambda kind:(calls.append(kind),original(kind))[1]
        try:
            with t.layout_frame():
                calls.clear()
                for _ in range(20):
                    for item in self.w.project.timeline:t.item_rect(item);t.section_rect(item.track)
                inside=len(calls)
            calls.clear()
            for item in self.w.project.timeline[:20]:t.item_rect(item);t.section_rect(item.track)
            outside=len(calls)
        finally:del t.display_tracks
        self.assertLess(inside,40,'2,400 clip lookups must not each recompute the layout');self.assertGreater(outside,inside)
    def test_a_click_only_restyles_tabs_that_change(self):
        panel=self.w.inspector;calls=[];tabs=panel.tabs;original=tabs.setTabEnabled
        tabs.setTabEnabled=lambda index,on:(calls.append((index,on)),original(index,on))[1]
        try:
            video=[i for i in self.w.project.timeline if i.track in self.w.project.video_tracks]
            self.w.timeline.select_ids({video[0].id},video[0].id);app.processEvents();calls.clear()
            for item in video[1:9]:self.w.timeline.select_ids({item.id},item.id);app.processEvents()
            self.assertEqual(calls,[],'clips of the same kind enable the same tabs')
            self.assertEqual([tabs.isTabEnabled(k) for k in range(4)],[True,True,tabs.isTabEnabled(2),True])
            panel._tab_enabled(3,False);self.assertEqual(calls,[(3,False)]);self.assertFalse(tabs.isTabEnabled(3));panel._tab_enabled(3,True)
        finally:del tabs.setTabEnabled
    def test_clip_record_for_the_card_is_kept_until_a_value_changes(self):
        from kinetic_cut.qt_native import ClipProxy
        proxy=ClipProxy();proxy.setProperty('selected',False);proxy.record=('packed',b'a',b'b')
        proxy.setVisible(True);proxy.setZ(4);self.assertIsNotNone(proxy.record,'order and visibility are not part of the record')
        proxy.setProperty('selected',True);self.assertIsNone(proxy.record)
    def test_missing_state_still_follows_the_disk_scan(self):
        from kinetic_cut import missing_media
        media=MediaItem('q','C:/Fixtures/Many Cuts/clip.mp4','video','clip',10,1920,1080,30.,True)
        self.assertEqual(missing_media.path_key('C:/Fixtures/Many Cuts/clip.mp4'),missing_media.path_key('c:\\fixtures\\many cuts\\CLIP.MP4'));self.assertEqual(missing_media.path_key(''),'')
        try:
            missing_media.publish({missing_media.path_key(media.path):True});self.assertTrue(missing_media.is_missing(media))
            self.assertEqual(missing_media.label(media),'clip.mp4 is missing')
            missing_media.publish({missing_media.path_key(media.path):False});self.assertFalse(missing_media.is_missing(media))
        finally:missing_media._missing.pop(missing_media.path_key(media.path),None)


if __name__=='__main__':unittest.main()
