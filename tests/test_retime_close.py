"""Neighbouring clips stay together when they are re-timed as one selection."""
import copy,time,unittest
from PySide6.QtCore import QEvent,QEventLoop,QPoint,Qt,QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from kinetic_cut.caption_links import follow,link
from kinetic_cut.model import Caption,MediaItem,Project,TimelineItem
from kinetic_cut.timeline_actions import close_retimed,finish_retime
from kinetic_cut.transitions import Transition
from kinetic_cut.ui import MainWindow


def fixture(starts=((0,6),(6,3),(9,3)),later=20.):
    p=Project(media=[MediaItem('m','missing.mp4','video','fixture',500,1920,1080,60,True),MediaItem('s','boom.mp3','audio','boom',2,0,0,0,True)],video_tracks=['video_1','video_2'],audio_tracks=['audio_1','audio_2'])
    for n,(start,length) in enumerate([*starts,(later,4)]):
        for name,track in (('v','video_1'),('a','audio_1')):p.timeline.append(TimelineItem(f'{name}{n}','m',track,start,length,in_point=50*n,link_id=f'g{n}',group_id=f'g{n}',role='normal' if name=='v' else 'source_audio'))
    p.ensure_track_model(); return p
def places(p,track='video_1'):return [(round(i.start,4),round(i.start+i.duration,4)) for i in sorted(p.timeline,key=lambda i:i.start) if i.track==track]
def retime(p,ids,speed,anchor='left'):
    before=[copy.copy(i) for i in p.timeline if i.id in ids]; p.retime_items(ids,speed,anchor); close_retimed(p,before,anchor); p.overwrite(ids)
def group(*numbers):return {x+str(n) for n in numbers for x in 'va'}


class CloseRetimedTests(unittest.TestCase):
    def test_faster_neighbours_close_up_with_their_sound_and_later_clips_stay(self):
        p=fixture(); retime(p,group(0,1,2),1.5)
        for track in ('video_1','audio_1'):self.assertEqual(places(p,track),[(0,4),(4,6),(6,8),(20,24)])
        self.assertEqual([p.item_by_id(f'v{n}').in_point for n in range(3)],[0,50,100]); self.assertAlmostEqual(p.item_by_id('v1').source_duration,3)
    def test_dragging_the_left_edge_keeps_the_last_clip_in_place(self):
        p=fixture(); retime(p,group(0,1,2),1.5,'right'); self.assertEqual(places(p),[(4,8),(8,10),(10,12),(20,24)])
    def test_slower_neighbours_do_not_cover_each_other(self):
        p=fixture(later=40); retime(p,group(0,1,2),.5); self.assertEqual(places(p),[(0,12),(12,18),(18,24),(40,44)]); self.assertEqual(len(p.timeline),8)
        p=fixture(later=40); retime(p,group(0,1,2),.5,'right'); self.assertGreaterEqual(min(i.start for i in p.timeline),0); rows=places(p); self.assertEqual([a[1] for a in rows[:2]],[b[0] for b in rows[1:3]])
    def test_spaces_left_on_purpose_and_single_clips_are_unchanged(self):
        p=fixture(((0,6),(7,3),(10,3))); retime(p,group(0,1,2),2); self.assertEqual(places(p),[(0,3),(7,8.5),(8.5,10),(20,24)])
        p=fixture(); retime(p,group(1),1.5); self.assertEqual(places(p),[(0,6),(6,8),(9,12),(20,24)])
    def test_unselected_clip_between_two_selected_ones_is_not_jumped(self):
        p=fixture(); retime(p,group(0,2),1.5); self.assertEqual(places(p),[(0,4),(6,9),(9,11),(20,24)])
    def test_selected_sound_effect_keeps_its_place_over_its_clip(self):
        p=fixture(); p.timeline.append(TimelineItem('boom','s','audio_2',10.5,1,role='sfx',group_id='boom')); retime(p,group(0,1,2)|{'boom'},1.5); self.assertAlmostEqual(p.item_by_id('boom').start,7)
    def test_different_speeds_before_and_a_locked_layer(self):
        p=fixture(); p.retime_items(group(1),2); p.item_by_id('v2').start=p.item_by_id('a2').start=7.5; retime(p,group(0,1,2),1.5); self.assertEqual(places(p)[:3],[(0,4),(4,6),(6,8)])
        p=fixture(); p.track_states['audio_1']['locked']=True; p.track_states['video_1']['locked']=True; before=p.to_dict()['timeline']; retime(p,group(0,1),2); self.assertEqual(p.to_dict()['timeline'],before)
    def test_linked_captions_follow_into_the_closed_position(self):
        p=fixture(); p.captions=[Caption('c',9,10.5,'Third')]; link(p,p.captions); retime(p,group(0,1,2),1.5); follow(p); self.assertEqual((round(p.captions[0].start,4),round(p.captions[0].end,4)),(6,7))


def pull(p,ids,edge,speed):
    before=[copy.deepcopy(i) for i in p.timeline if i.id in ids]
    p.retime_items(ids,speed,'right' if edge=='left' else 'left',room=edge=='left')
    finish_retime(p,before,edge); p.overwrite(ids)
def footage(p):return {i.id:round(i.source_duration,4) for i in p.timeline}


class PushOutwardTests(unittest.TestCase):
    def test_slower_from_the_left_keeps_its_place_and_pushes_the_rest(self):
        p=fixture(later=13); whole=footage(p); pull(p,group(1,2),'left',speed=.5)
        for track in ('video_1','audio_1'):self.assertEqual(places(p,track),[(0,6),(6,12),(12,18),(18,22)])
        self.assertEqual(footage(p),whole)                                # Nothing was cut off.
    def test_empty_space_is_used_before_anything_moves(self):
        p=fixture(((0,2),(6,3),(9,3)),later=12); pull(p,group(1,2),'left',speed=.75); self.assertEqual(places(p),[(0,2),(4,8),(8,12),(12,16)])
        p=fixture(later=40); pull(p,group(1,2),'left',speed=.5); self.assertEqual(places(p)[3],(40,44))
    def test_grows_past_the_start_of_the_timeline(self):
        p=fixture(later=12); whole=footage(p); pull(p,group(0,1),'left',speed=.5); self.assertEqual(places(p),[(0,12),(12,18),(18,21),(21,25)]); self.assertEqual(footage(p),whole)
    def test_unselected_clip_between_selected_ones_is_pushed_not_cut(self):
        p=fixture(later=12); whole=footage(p); pull(p,group(0,2),'left',speed=.5); rows=places(p); self.assertEqual(footage(p),whole)
        self.assertEqual([round(b-a,4) for a,b in rows],[12,3,6,4]); self.assertTrue(all(a[1]<=b[0]+1e-4 for a,b in zip(rows,rows[1:])))
    def test_layers_and_unlinked_captions_over_a_pushed_clip_go_with_it(self):
        p=fixture(later=12); p.timeline+=[TimelineItem('cam','m','video_2',12,4,group_id='cam'),TimelineItem('boom','s','audio_2',13,1,role='sfx',group_id='boom'),TimelineItem('music','s','audio_2',0,12,role='music',group_id='music')]
        p.captions=[Caption('c',14,15,'Hi'),Caption('early',1,2,'Yo')]; pull(p,group(1,2),'left',speed=.5)
        self.assertEqual([round(p.item_by_id(k).start,4) for k in ('v3','cam','boom','music')],[18,18,19,0]); self.assertEqual([(round(c.start,4),round(c.end,4)) for c in p.captions],[(20,21),(1,2)])
    def test_selected_layers_stay_in_step_when_only_one_is_blocked(self):
        p=fixture(later=12); p.timeline+=[TimelineItem(f'cam{n}','m','video_2',s,3,in_point=50*n,group_id=f'cam{n}') for n,s in ((1,6),(2,9))]
        pull(p,group(1,2)|{'cam1','cam2'},'left',speed=.5); self.assertEqual(places(p,'video_2'),[(6,12),(12,18)]); self.assertEqual(places(p)[1:3],places(p,'video_2'))
    def test_right_edge_and_single_clips_still_cover_what_they_reach(self):
        p=fixture(later=12); pull(p,group(1,2),'right',speed=.5); self.assertEqual(places(p),[(0,6),(6,12),(12,18)])
        p=fixture(later=12); pull(p,group(1),'left',speed=.6); self.assertEqual(places(p),[(0,4),(4,9),(9,12),(12,16)])
    def test_locked_layer_is_left_alone(self):
        p=fixture(later=12); p.timeline.append(TimelineItem('cam','m','video_2',12,4,group_id='cam')); p.track_states['video_2']['locked']=True
        pull(p,group(1,2),'left',speed=.5); self.assertEqual(places(p,'video_2'),[(12,16)]); self.assertEqual(places(p)[3],(18,22))
    def test_linked_captions_follow_pushed_and_lengthened_clips(self):
        p=fixture(later=12); p.captions=[Caption('c',9,10.5,'Third'),Caption('d',13,14,'Last')]; link(p,p.captions); pull(p,group(1,2),'left',speed=.5); follow(p)
        self.assertEqual([(round(c.start,4),round(c.end,4)) for c in p.captions],[(12,15),(19,20)])
    def test_transitions_stay_on_their_cut(self):
        p=fixture(later=12); p.transitions=[Transition(id='t',name='Cross Dissolve',track='video_1',left_item_id='v2',right_item_id='v3',start=11.5,duration=1),Transition(id='s',name='Cross Dissolve',track='video_1',left_item_id='v1',right_item_id='v2',start=8.5,duration=1)]
        pull(p,group(1,2),'left',speed=.5); self.assertEqual({t.id:round(t.start,4) for t in p.transitions},{'t':17.5,'s':11.5})
    def test_large_timeline_is_quick(self):
        p=fixture(tuple((n*3,3) for n in range(1000)),later=3000); began=time.perf_counter(); pull(p,group(1,2),'left',speed=.5); self.assertLess(time.perf_counter()-began,5); self.assertEqual(places(p)[-1],(3006,3010))


class RetimeDragTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([]); cls.app.setQuitOnLastWindowClosed(False); cls.app.setProperty('kineticTestDiscardUnsaved',True)
    def wait(self,ms=30):
        loop=QEventLoop(); QTimer.singleShot(ms,loop.quit); loop.exec()
    def setUp(self):
        self.w=MainWindow(); self.w.autosave_timer.stop(); self.w.request_waveform=lambda _:None; self.w.queue_proxy=lambda _:None; self.w.preview_quality.request=lambda:None
        self.w.resize(1500,900); self.w.set_project(fixture()); self.w.show(); self.wait(); self.t=self.w.timeline; self.t.set_zoom(50); self.t.horizontalScrollBar().setValue(0); self.t.snapping=False
        self.t.select_ids(group(0,1,2),'v0'); self.t.toggle_retime(); self.wait()
    def tearDown(self):
        self.w.close(); end=time.monotonic()+10
        while self.w._workers and time.monotonic()<end:self.wait()
        self.w.deleteLater(); self.app.sendPostedEvents(None,QEvent.DeferredDelete)
    def drag(self,key,right,pixels):
        box=self.t.item_rect(self.w.project.item_by_id(key)); start=QPoint(round(box.right()-2 if right else box.left()+2),round(box.center().y())); end=start+QPoint(pixels,0)
        QTest.mousePress(self.t.viewport(),Qt.LeftButton,Qt.NoModifier,start); self.assertTrue(self.t.drag_mode.startswith('retime_'),self.t.drag_mode)
        QTest.mouseMove(self.t.viewport(),end); held=places(self.w.project); QTest.mouseRelease(self.t.viewport(),Qt.LeftButton,Qt.NoModifier,end); return held
    def test_gaps_close_on_release_as_one_undo_step(self):
        before=places(self.w.project); steps=len(self.w._history); held=self.drag('v2',True,-50); now=places(self.w.project)
        self.assertGreater(held[1][0]-held[0][1],1)                       # Still apart while the button is held.
        self.assertAlmostEqual(now[0][1],4,delta=.1); self.assertEqual(now[0][0],0)
        self.assertEqual([r[1] for r in now[:2]],[r[0] for r in now[1:3]]); self.assertEqual(now,places(self.w.project,'audio_1')); self.assertEqual(now[3],(20,24))
        self.assertEqual(len(self.w._history),steps+1); self.w.undo(); self.assertEqual(places(self.w.project),before)
    def test_left_edge_drag_and_speed_menu(self):
        self.drag('v0',False,100); now=places(self.w.project); self.assertEqual(now[2][1],12); self.assertEqual([r[1] for r in now[:2]],[r[0] for r in now[1:3]]); self.w.undo()
        self.t.select_ids(group(0,1,2),'v0'); self.t.set_speed(1.5); self.assertEqual(places(self.w.project)[:3],[(0,4),(4,6),(6,8)])
    def test_left_drag_at_the_start_pushes_later_clips_as_one_undo_step(self):
        self.w.set_project(fixture(later=12)); self.wait(); self.t.snapping=False; self.t.select_ids(group(0,1,2),'v0'); self.t.retime_ids=set(group(0,1,2)); self.wait()
        before=self.w.project.to_dict()['timeline']; steps=len(self.w._history); held=self.drag('v0',False,-100); now=places(self.w.project)
        self.assertGreaterEqual(min(a for a,_ in held),0)
        for (a,b),(c,d) in zip(now,[(0,8),(8,12),(12,16),(16,20)]):self.assertAlmostEqual(a,c,delta=.15); self.assertAlmostEqual(b,d,delta=.15)
        self.assertEqual(now,places(self.w.project,'audio_1')); self.assertEqual(len(self.w._history),steps+1); self.w.undo(); self.assertEqual(self.w.project.to_dict()['timeline'],before)
    def test_escape_after_growing_past_the_start_leaves_nothing_behind(self):
        self.w.set_project(fixture(later=12)); self.wait(); self.t.snapping=False; self.t.select_ids(group(0,1,2),'v0'); self.t.retime_ids=set(group(0,1,2)); self.wait(); before=self.w.project.to_dict()['timeline']
        box=self.t.item_rect(self.w.project.item_by_id('v0')); start=QPoint(round(box.left()+2),round(box.center().y()))
        QTest.mousePress(self.t.viewport(),Qt.LeftButton,Qt.NoModifier,start); QTest.mouseMove(self.t.viewport(),start-QPoint(80,0)); self.t.cancel_drag(); QTest.mouseRelease(self.t.viewport(),Qt.LeftButton,Qt.NoModifier,start)
        self.assertEqual(self.w.project.to_dict()['timeline'],before); self.drag('v0',False,0); self.assertEqual(self.w.project.to_dict()['timeline'],before)
    def test_extending_an_edge_never_moves_other_clips(self):
        """Only speed changes push or close up; a plain extend keeps every other edge where it was."""
        for ids,key,right,pixels,expected in ((group(1),'v1',False,-100,[(0,4),(4,9),(9,12),(20,24)]),
                                              (group(1,2),'v1',False,-100,None),(group(3),'v3',False,-100,[(0,6),(6,9),(9,12),(18,24)]),
                                              (group(0,1),'v1',True,50,None)):
            with self.subTest(ids=sorted(ids),right=right):
                self.w.set_project(fixture()); self.wait(); self.t.snapping=False; self.t.retime_ids=set(); self.t.select_ids(ids,key); self.wait()
                old={i.id:(i.start,i.start+i.duration,i.in_point) for i in self.w.project.timeline}
                box=self.t.item_rect(self.w.project.item_by_id(key)); start=QPoint(round(box.right()-5 if right else box.left()+5),round(box.center().y())); end=start+QPoint(pixels,0)
                QTest.mousePress(self.t.viewport(),Qt.LeftButton,Qt.NoModifier,start); self.assertEqual(self.t.drag_mode,'trim_right' if right else 'trim_left')
                QTest.mouseMove(self.t.viewport(),end); QTest.mouseRelease(self.t.viewport(),Qt.LeftButton,Qt.NoModifier,end)
                if expected:
                    for (a,b),(c,d) in zip(places(self.w.project),expected):self.assertAlmostEqual(a,c,delta=.1); self.assertAlmostEqual(b,d,delta=.1)
                now=self.w.project.item_by_id('v3'); self.assertAlmostEqual(now.start+now.duration,24)
                item=self.w.project.item_by_id(key); self.assertAlmostEqual((item.start if right else item.start+item.duration),old[key][0 if right else 1])
                if not right:self.assertAlmostEqual(old[key][0]-item.start,old[key][2]-item.in_point)
                if 'v2' not in ids and 'v2' in old:self.assertAlmostEqual(self.w.project.item_by_id('v2').start+self.w.project.item_by_id('v2').duration,12)
    def test_clicking_the_edge_without_dragging_changes_nothing(self):
        before=self.w.project.to_dict()['timeline']; self.drag('v2',True,0); self.assertEqual(self.w.project.to_dict()['timeline'],before)


if __name__=='__main__':unittest.main()
