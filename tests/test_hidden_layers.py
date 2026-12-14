import copy,unittest
from PySide6.QtCore import Qt,QEvent,QPointF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from kinetic_cut.model import Project,MediaItem,TimelineItem,Caption
from kinetic_cut.timeline import TimelineWidget


def project():
    clip=lambda key,track,start,dur=2,link='':TimelineItem(key,'m',track,start,dur,in_point=start,link_id=link,group_id=link)
    p=Project(media=[MediaItem('m','missing.mp4','video','fixture',60,1920,1080,60,True)],
        timeline=[clip('v1','video_1',0,link='a'),clip('v1b','video_1',2,link='b'),clip('v2','video_2',0,link='a'),clip('v2b','video_2',2,link='b'),
                  clip('a1','audio_1',0,link='a'),clip('a1b','audio_1',2,link='b'),clip('late','video_1',8),clip('music','audio_2',0,10)],
        captions=[Caption('c1',.2,.8,'One'),Caption('c2',1,1.8,'Two'),Caption('c3',3,3.6,'Three'),Caption('c4',9,9.5,'Four')])
    p.ensure_track_model(); return p


class TimelineTests(unittest.TestCase):
    def setUp(self):
        self.app=QApplication.instance() or QApplication([]); self.t=t=TimelineWidget(); t.resize(1100,560); t.show(); t.setProperty('snapping',False)
        self.p=project(); t.set_project(self.p); t.set_zoom(80); t.horizontalScrollBar().setValue(0); t.itemChanged.connect(lambda *_:t.set_project(t.project)); self.app.processEvents()
    def tearDown(self):self.t.close(); self.t.deleteLater(); self.app.sendPostedEvents(None,QEvent.DeferredDelete); self.app.processEvents()
    def click(self,key,mod=Qt.NoModifier):
        caption=next((c for c in self.p.captions if c.id==key),None)
        rect=self.t.visible_caption_rect(caption) if caption else self.t.visible_item_rect(self.p.item_by_id(key))
        self.assertFalse(rect.isEmpty(),key); QTest.mouseClick(self.t.viewport(),Qt.LeftButton,mod,rect.center().toPoint()); self.app.processEvents()


class RangeSelectionTests(TimelineTests):
    def test_caption_to_clip_takes_everything_between_both_points(self):
        self.t.linked_selection=False
        for first,second in (('a1','c3'),('c3','a1')):
            self.click(first); self.click(second,Qt.ShiftModifier)
            self.assertEqual(self.t.selected_ids,{'v1','v1b','v2','v2b','a1','a1b','music'}); self.assertEqual(self.t.selected_caption_ids,{'c1','c2','c3'})
            self.click('late')
    def test_another_shift_click_adjusts_the_same_range(self):
        self.t.linked_selection=False; self.click('a1'); self.click('c3',Qt.ShiftModifier); self.click('c2',Qt.ShiftModifier)
        self.assertEqual(self.t.selected_caption_ids,{'c1','c2'}); self.assertEqual(self.t.selected_ids,{'v1','v2','a1','music'})
    def test_two_captions_still_select_only_captions(self):
        self.click('c1'); self.click('c3',Qt.ShiftModifier)
        self.assertEqual(self.t.selected_caption_ids,{'c1','c2','c3'}); self.assertEqual(self.t.selected_ids,set())
    def test_two_clips_still_select_only_clips(self):
        self.t.linked_selection=False; self.click('v1'); self.click('v1b',Qt.ShiftModifier)
        self.assertEqual(self.t.selected_ids,{'v1','v1b'}); self.assertEqual(self.t.selected_caption_ids,set())


class HiddenLayerTests(TimelineTests):
    def test_hiding_frees_the_row_and_showing_restores_it(self):
        t=self.t; counts=[]; t.hiddenLayersChanged.connect(counts.append); height=t.track_rect('video_1').top()
        self.p.track_states['audio_2']['locked']=True
        for lane in ('video_2','audio_2','subtitle_1'):t.hide_layer(lane)
        self.assertEqual(t.tracks(),['video_1','audio_1']); self.assertTrue(t.item_rect(self.p.item_by_id('v2')).isNull())
        self.assertTrue(t._sections()['subtitle'].isNull()); self.assertEqual(t._track_number('video_1',False),1); self.assertEqual(counts,[1,2,3])
        self.assertTrue(self.p.track_states['video_2']['visible'],'still plays and exports')
        t.show_layers(); self.assertEqual(counts[-1],0); self.assertEqual(t.tracks(),['subtitle_1','video_2','video_1','audio_1','audio_2'])
        self.assertEqual([self.p.track_states[x]['locked'] for x in ('video_2','audio_2','subtitle_1')],[False,True,False]); self.assertEqual(t.track_rect('video_1').top(),height)
        self.assertFalse(any('hidden' in s or 'locked_before_hiding' in s for s in self.p.track_states.values()))
    def test_header_button_hides_only_its_layer(self):
        self.click('v2'); QTest.mouseClick(self.t.viewport(),Qt.LeftButton,pos=self.t.hide_control('video_2').center().toPoint())
        self.assertEqual(self.p.hidden_tracks(),['video_2']); self.assertNotIn('v2',self.t.selected_ids); self.assertIn('v1',self.t.selected_ids)
    def test_selection_cuts_moves_and_deletes_leave_hidden_layers_alone(self):
        t=self.t; t.hide_layer('video_2'); t.hide_layer('subtitle_1'); before=copy.deepcopy([i for i in self.p.timeline if i.track=='video_2']),copy.deepcopy(self.p.captions)
        self.click('v1'); self.assertEqual(t.selected_ids,{'v1','a1'})
        self.p.split_selection({'v1'},1.,True); self.assertEqual(len([i for i in self.p.timeline if i.track=='video_1']),4)
        self.p.delete(t.expanded({'v1'}),ripple=True)
        from kinetic_cut.range_edit import ripple_delete_range
        ripple_delete_range(self.p,.2,.6)
        self.assertEqual(([i for i in self.p.timeline if i.track=='video_2'],self.p.captions),before)
    def test_linked_tools_skip_a_hidden_layer_instead_of_refusing(self):
        from kinetic_cut.timeline_actions import silence_targets
        self.t.hide_layer('video_2'); self.assertEqual({i.id for i in silence_targets(self.p,self.p.item_by_id('a1'))},{'a1','v1'})
        self.p.track_states['video_1']['locked']=True
        with self.assertRaises(ValueError):silence_targets(self.p,self.p.item_by_id('a1'))
    def test_every_layer_can_be_hidden_and_saved(self):
        for lane in list(self.t.tracks()):self.t.hide_layer(lane); self.app.processEvents()
        self.assertEqual(self.t.tracks(),[]); self.t.grab()
        again=Project.from_dict(self.p.to_dict()); self.assertEqual(len(again.hidden_tracks()),5); self.assertEqual(again.duration,self.p.duration)


class WindowTests(unittest.TestCase):
    def test_button_select_all_undo_and_viewer_click(self):
        from kinetic_cut.ui import MainWindow
        QApplication.instance() or QApplication([]); w=MainWindow(); w.autosave_timer.stop(); self.addCleanup(lambda:(w.close(),w.deleteLater(),QApplication.processEvents()))
        w.set_project(project()); w.model_changed(); self.assertTrue(w.show_layers_button.isHidden())
        w.timeline.hide_layer('video_2'); self.assertFalse(w.show_layers_button.isHidden()); self.assertIn('(1)',w.show_layers_button.text())
        w.select_all(); self.assertNotIn('v2',w.timeline.selected_ids); self.assertIn('v1',w.timeline.selected_ids)
        w.timeline.select_ids(set()); w.select_item('v2'); self.assertNotIn('v2',w.timeline.selected_ids)
        w.undo(); self.assertEqual(w.project.hidden_tracks(),[]); self.assertTrue(w.show_layers_button.isHidden())
        w.redo(); w.show_layers_button.click(); self.assertEqual(w.project.hidden_tracks(),[])


if __name__=='__main__':unittest.main()
