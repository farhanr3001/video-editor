import copy,unittest
from PySide6.QtCore import Qt,QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from kinetic_cut.caption_links import follow,link,unlink
from kinetic_cut.model import Project,MediaItem,TimelineItem,Caption


def project():
    clip=lambda key,track,start,dur,source,g:TimelineItem(key,'m',track,start,dur,in_point=source,link_id=g,group_id=g)
    p=Project(media=[MediaItem('m','missing.mp4','video','fixture',100,1920,1080,60,True),MediaItem('n','vocals.flac','audio','v',100,has_audio=True)],
        timeline=[clip('v','video_1',0,10,20,'g'),clip('a','audio_1',0,10,20,'g'),clip('a2','audio_1',10,5,50,'')],
        captions=[Caption('c1',1,2,'One two',word_timings=[dict(text='One',start=0,end=.4),dict(text='two',start=.4,end=1.)]),Caption('c2',6,7,'Three'),Caption('c3',11,12,'Four')])
    p.ensure_track_model(); link(p,p.captions); return p
def times(p):return {c.id:(round(c.start,3),round(c.end,3)) for c in sorted(p.captions,key=lambda c:c.start)}


class FollowTests(unittest.TestCase):
    def setUp(self):self.p=project(); self.known={i.id for i in self.p.timeline}
    def follow(self,**k):result=follow(self.p,self.known,**k); self.known={i.id for i in self.p.timeline}; return result
    def test_each_caption_takes_the_clip_under_it(self):
        self.assertEqual([c.audio_link['clip'] for c in self.p.captions],['a','a','a2']); before=times(self.p); self.assertFalse(self.follow()); self.assertEqual(times(self.p),before)
    def test_moving_the_audio_moves_only_its_captions(self):
        self.p.item_by_id('a2').start=30; self.follow(); self.assertEqual(times(self.p),dict(c1=(1,2),c2=(6,7),c3=(31,32)))
    def test_retime_faster_and_slower_scales_words(self):
        self.p.retime_items({'v','a'},2.); self.follow(); self.assertEqual(times(self.p),dict(c1=(.5,1),c2=(3,3.5),c3=(11,12)))
        self.assertEqual([(round(w['start'],3),round(w['end'],3)) for w in self.p.captions[0].word_timings],[(0,.2),(.2,.5)])
        self.p.retime_items({'v','a'},.5); self.follow(); self.assertEqual({k:times(self.p)[k] for k in ('c1','c2')},dict(c1=(2,4),c2=(12,14)))
        self.p.retime_items({'v','a'},1.); self.follow(); c1=next(c for c in self.p.captions if c.id=='c1'); self.assertEqual(times(self.p)['c1'],(1,2)); self.assertAlmostEqual(c1.word_timings[1]['start'],.4)
    def test_split_then_move_the_right_half(self):
        self.p.split_selection({'a'},5.); self.follow(); self.assertEqual(times(self.p)['c2'],(6,7))
        right=next(i for i in self.p.timeline if i.track=='audio_1' and i.start==5); self.assertEqual(next(c for c in self.p.captions if c.id=='c2').audio_link['clip'],right.id)
        right.start=40; self.follow(); self.assertEqual((times(self.p)['c1'],times(self.p)['c2']),((1,2),(41,42)))
    def test_trim_keeps_the_words_in_place_and_slip_moves_them(self):
        self.p.trim_items({'a'},.5,'left'); self.follow(); self.assertEqual(times(self.p)['c1'],(1,2))
        self.p.item_by_id('a').in_point+=.25; self.follow(); self.assertEqual(times(self.p)['c1'],(.75,1.75))
    def test_removed_silence_closes_the_captions_up_too(self):
        a=self.p.item_by_id('a'); piece=copy.deepcopy(a); piece.id='new'; a.duration=3; piece.in_point=25; piece.start=3; piece.duration=5; self.p.timeline.append(piece)
        self.follow(); self.assertEqual((times(self.p)['c1'],times(self.p)['c2']),((1,2),(4,5)))
    def test_a_hole_that_stays_open_moves_nothing(self):
        a=self.p.item_by_id('a'); piece=copy.deepcopy(a); piece.id='new'; a.duration=6.2; piece.in_point=26.5; piece.start=6.5; piece.duration=3.5; self.p.timeline.append(piece)
        before=times(self.p); self.follow(); self.assertEqual(times(self.p),before)
    def test_an_edit_that_moved_both_is_not_applied_twice(self):
        from kinetic_cut.range_edit import ripple_delete_range
        ripple_delete_range(self.p,3,5); self.follow(); self.assertEqual(times(self.p),dict(c1=(1,2),c2=(4,5),c3=(9,10)))
        self.p.delete({'a2'},ripple=True); self.follow(); self.assertEqual(next(c for c in self.p.captions if c.id=='c3').audio_link,{})
    def test_moving_or_resizing_a_caption_by_hand_releases_it(self):
        c1,c2=self.p.captions[:2]; c1.start+=.3; c1.end+=.3; c2.end+=.5; self.follow(); self.assertEqual([bool(c.audio_link) for c in self.p.captions],[False,False,True])
        self.p.item_by_id('a').start=20; self.follow(); self.assertEqual((times(self.p)['c1'],times(self.p)['c2']),((1.3,2.3),(6,7.5)))
    def test_a_caption_covered_by_another_keeps_its_link(self):
        self.p.captions.append(Caption('top',1.6,3,'Over')); self.p.overwrite_captions({'top'}); self.follow(); c=self.p.captions[0]; self.assertEqual((c.end,bool(c.audio_link)),(1.6,True))
    def test_moving_both_and_copying_both_stay_linked(self):
        a=self.p.item_by_id('a'); a.start+=20
        for c in self.p.captions[:2]:c.start+=20; c.end+=20
        self.follow(); self.assertEqual(times(self.p)['c1'],(21,22)); self.assertTrue(self.p.captions[0].audio_link)
        again=copy.deepcopy(a); again.id='copy'; again.start=60; c=copy.deepcopy(self.p.captions[0]); c.id='c9'; c.start+=40; c.end+=40; self.p.timeline.append(again); self.p.captions.append(c)
        self.follow(); self.assertEqual(c.audio_link['clip'],'copy')
    def test_split_captions_still_follow(self):
        from kinetic_cut.captions import split_caption
        c=self.p.captions.pop(0); self.p.captions.extend(split_caption(c)); self.follow(); self.assertTrue(all(x.audio_link for x in self.p.captions))
    def test_replaced_audio_file_leaves_captions_where_they_are(self):
        a=self.p.item_by_id('a'); a.media_id='n'; a.in_point=0; before=times(self.p); self.follow(); self.assertEqual(times(self.p),before); a.start=3; self.follow(); self.assertEqual(times(self.p)['c1'],(4,5))
    def test_the_same_recording_elsewhere_never_attracts_a_caption(self):
        again=copy.deepcopy(self.p.item_by_id('a')); again.id='again'; again.start=60; self.p.timeline.append(again); self.known.add('again')
        self.p.timeline.remove(self.p.item_by_id('a')); self.follow(); self.assertEqual(times(self.p)['c1'],(1,2))
    def test_unlinked_locked_and_hidden_captions_stay(self):
        unlink(self.p.captions[:1]); self.p.item_by_id('a').start=20; self.follow(); self.assertEqual((times(self.p)['c1'],times(self.p)['c2']),((1,2),(26,27)))
        self.p.hide_track('subtitle_1'); self.p.item_by_id('a').start=0; self.follow(); self.assertEqual(times(self.p)['c2'],(26,27))
    def test_saved_split_and_merged_captions_keep_the_link(self):
        from kinetic_cut.captions import split_caption,merge_captions
        again=Project.from_dict(self.p.to_dict()); self.assertEqual(again.captions[0].audio_link,self.p.captions[0].audio_link)
        pair=split_caption(self.p.captions[0]); self.assertTrue(all(c.audio_link for c in pair)); self.assertTrue(merge_captions(list(pair)).audio_link)


class WindowTests(unittest.TestCase):
    def test_drag_previews_moves_undoes_and_the_menu_unlinks_every_selected_caption(self):
        from kinetic_cut.ui import MainWindow
        QApplication.instance() or QApplication([]); self.w=w=MainWindow(); w.autosave_timer.stop(); w.resize(1400,850); w.show(); self.addCleanup(lambda:(w.close(),w.deleteLater(),QApplication.processEvents()))
        p=project(); p.timeline=[i for i in p.timeline if i.id!='a2']; p.captions=p.captions[:2]; w.set_project(p); t=w.timeline; t.set_zoom(40); t.horizontalScrollBar().setValue(0); t.setProperty('snapping',False); QApplication.processEvents()
        point=t.visible_item_rect(w.project.item_by_id('a')).center().toPoint(); view=t.viewport()
        QTest.mousePress(view,Qt.LeftButton,pos=point); QTest.mouseMove(view,point+QPoint(80,0)); self.assertEqual([round(c.start,2) for c in t.caption_preview],[3,8]); self.assertEqual(times(w.project)['c1'],(1,2))
        QTest.mouseRelease(view,Qt.LeftButton,pos=point+QPoint(80,0)); self.assertEqual(times(w.project),dict(c1=(3,4),c2=(8,9))); self.assertIsNone(t.caption_painted)
        w.undo(); self.assertEqual(times(w.project),dict(c1=(1,2),c2=(6,7))); w.redo(); self.assertEqual(times(w.project)['c1'],(3,4))
        point=t.visible_caption_rect(next(c for c in w.project.captions if c.id=='c1')).center().toPoint(); t.select_ids(set())
        QTest.mousePress(view,Qt.LeftButton,pos=point); QTest.mouseMove(view,point+QPoint(40,0)); QTest.mouseRelease(view,Qt.LeftButton,pos=point+QPoint(40,0))
        c1=next(c for c in w.project.captions if c.id=='c1'); self.assertEqual((times(w.project)['c1'],c1.audio_link),((4,5),{})); w.undo(); self.assertTrue(next(c for c in w.project.captions if c.id=='c1').audio_link)
        t.select_captions({'c1','c2'},'c1'); self.assertEqual(t.link_captions(True),2); self.assertFalse(any(c.audio_link for c in w.project.captions))
        w.project.item_by_id('a').start=0; w.model_changed(); self.assertEqual(times(w.project)['c1'],(3,4)); self.assertEqual(t.link_captions(False),2)


class TrimTests(unittest.TestCase):
    def setUp(self):self.p=project(); self.known={i.id for i in self.p.timeline}; self.whole=self.state()
    def follow(self,**k):follow(self.p,self.known,**k); self.known={i.id for i in self.p.timeline}
    def state(self):return sorted((c.id,round(c.start,4),round(c.end,4),c.text,[(w['text'],round(w['start'],4),round(w['end'],4)) for w in c.word_timings]) for c in self.p.captions)
    def shown(self):return {c.id:c.text for c in self.p.captions}
    def trim(self,delta,edge,ids=('v','a')):self.p.trim_items(set(ids),delta,edge); self.follow()
    def test_trimmed_captions_hide_and_return_exactly(self):
        self.trim(-5,'right'); self.assertEqual(self.shown(),dict(c1='One two',c3='Four')); self.trim(-1,'right'); self.assertEqual(len(self.p.item_by_id('a').hidden_captions),1)
        self.p=Project.from_dict(self.p.to_dict()); self.trim(6,'right'); self.assertEqual(self.state(),self.whole); self.assertEqual(self.p.item_by_id('a').hidden_captions,[])
        self.trim(3,'left'); self.assertNotIn('c1',self.shown()); self.trim(-3,'left'); self.assertEqual(self.state(),self.whole)
    def test_a_caption_cut_through_keeps_only_the_words_that_are_heard(self):
        self.trim(-8.55,'right'); c=self.p.captions[0]; self.assertEqual((c.text,c.start,round(c.end,3),len(c.word_timings)),('One',1,1.45,1)); self.assertNotIn('c2',self.shown())
        self.trim(-.95,'right'); self.assertNotIn('c1',self.shown()); self.trim(9.5,'right'); self.assertEqual(self.state(),self.whole); self.assertFalse(any(c.audio_link.get('full') for c in self.p.captions))
    def test_moved_retimed_and_split_clips_still_bring_them_back(self):
        self.trim(-5,'right'); a=self.p.item_by_id('a'); a.start=40; self.follow(); self.p.retime_items({'a'},2.); self.follow(); self.p.trim_items({'a'},2.5,'right'); self.follow(); self.assertEqual(times(self.p)['c2'],(43,43.5))
        self.setUp(); self.trim(-5,'right'); self.p.split_selection({'a'},3.); self.follow(); right=next(i for i in self.p.timeline if i.track=='audio_1' and i.start==3); self.p.trim_items({right.id},5,'right'); self.follow(); self.assertEqual(self.state(),self.whole)
    def test_moving_a_cut_hands_captions_over_instead_of_hiding_them(self):
        self.p.split_selection({'a'},5.); self.follow(); right=next(i for i in self.p.timeline if i.track=='audio_1' and i.start==5)
        self.p.trim_items({'a'},3,'right'); self.p.overwrite({'a'}); self.follow(); self.assertEqual(self.state(),self.whole); self.assertEqual(next(c for c in self.p.captions if c.id=='c2').audio_link['clip'],'a')
    def test_unlinked_locked_switched_off_and_newer_captions_are_left_alone(self):
        self.trim(-5,'right'); self.p.captions.append(Caption('new',6,7,'Rewritten')); self.trim(5,'right'); self.assertEqual(self.shown(),dict(c1='One two',new='Rewritten',c3='Four'))
        for setup in (lambda:unlink(self.p.captions),lambda:self.p.track_states.setdefault('subtitle_1',{}).update(locked=True)):
            self.setUp(); setup(); self.trim(-5,'right'); self.assertEqual(self.state(),self.whole)
        self.setUp(); self.p.trim_items({'a'},-5,'right'); self.follow(enabled=False); self.assertEqual(self.state(),self.whole)


class SelectionTests(unittest.TestCase):
    """Selecting a clip selects the captions that belong to it."""
    def setUp(self):
        from kinetic_cut.ui import MainWindow
        QApplication.instance() or QApplication([]); self.w=w=MainWindow(); w.autosave_timer.stop(); w.resize(1400,850); w.show(); self.addCleanup(lambda:(w.close(),w.deleteLater(),QApplication.processEvents()))
        w.set_project(project()); w.commit_history(); t=self.t=w.timeline; t.set_zoom(40); t.horizontalScrollBar().setValue(0); t.setProperty('snapping',False); QApplication.processEvents()
    def press(self,key,modifier=Qt.NoModifier):
        QTest.mouseClick(self.t.viewport(),Qt.LeftButton,modifier,self.t.visible_item_rect(self.w.project.item_by_id(key)).center().toPoint()); QApplication.processEvents()
    def names(self):return sorted(c.id for c in self.w.project.captions)
    def test_picture_or_sound_lights_up_its_captions_and_nothing_else(self):
        for key in 'va':
            self.t.select_ids(set()); self.press(key); self.assertEqual(self.t.shown_captions(),{'c1','c2'}); self.assertEqual((self.t.selected_caption_ids,self.t.selected_caption,self.t.selected_id),(set(),'',key))
        self.press('a2',Qt.ControlModifier); self.assertEqual(self.t.shown_captions(),{'c1','c2','c3'})
        self.press('a',Qt.ControlModifier); self.assertEqual(self.t.shown_captions(),{'c3'})
        self.t.select_ids(set()); self.assertEqual(self.t.shown_captions(),set())
    def test_unlinked_locked_and_link_switch_off_stay_dark(self):
        self.press('a'); unlink(self.w.project.captions[:1]); self.assertEqual(self.t.shown_captions(),{'c2'})
        self.w.project.track_states.setdefault('subtitle_1',{})['locked']=True; self.assertEqual(self.t.shown_captions(),set())
        self.w.project.track_states['subtitle_1']['locked']=False; self.w.link_toggle.click(); self.assertEqual(self.t.shown_captions(),set())
    def test_it_is_really_drawn(self):
        def edge():
            r=self.t.visible_caption_rect(next(c for c in self.w.project.captions if c.id=='c2')).toAlignedRect(); image=self.t.viewport().grab().toImage(); scale=image.width()/self.t.viewport().width()
            return sum((lambda q:q.red()>180 and q.green()<130)(image.pixelColor(int(x*scale),int((r.top()+1)*scale))) for x in range(r.left()+5,r.right()-5))
        self.t.select_ids(set()); QApplication.processEvents(); plain=edge(); self.press('v'); self.assertEqual(plain,0); self.assertGreater(edge(),10)
    def test_delete_cut_and_paste_take_them_along(self):
        self.press('v'); self.w.delete_selected(); self.assertEqual(self.names(),['c3']); self.w.undo(); self.assertEqual(self.names(),['c1','c2','c3'])
        self.press('v'); self.w.delete_selected(True); self.assertEqual(times(self.w.project),dict(c3=(1,2))); self.w.undo()
        self.w.project.track_states.setdefault('subtitle_1',{})['locked']=True; self.press('v'); self.w.delete_selected(); self.assertEqual(self.names(),['c1','c2','c3'])
    def test_cutting_a_clip_cuts_its_caption_and_each_half_follows_its_own_side(self):
        p=self.w.project; self.w.split_at('v',1.5); half={c.text:c for c in p.captions}; left,right=half['One'],half['two']
        self.assertEqual(left.audio_link['clip'],'a'); piece=p.item_by_id(right.audio_link['clip']); self.assertEqual((piece.start,piece.track),(1.5,'audio_1'))
        self.press(piece.id); self.assertEqual({c.text for c in p.captions if c.id in self.t.shown_captions()},{'two','Three'}); self.w.delete_selected(); self.assertEqual(sorted(c.text for c in self.w.project.captions),['Four','One'])
        self.w.undo(); self.w.undo(); p=self.w.project; self.w.split_at('v',6.5); self.assertEqual(self.names(),['c1','c2','c3'])  # One word is never cut in half.
        self.w.undo(); p=self.w.project; self.t.linked_selection=False; self.w.split_at('a',1.5); self.assertEqual(len(p.captions),3)
    def test_dragging_an_edge_hides_them_live_and_dragging_back_returns_them(self):
        view=self.t.viewport()
        def drag(dx,release=True):
            r=self.t.visible_item_rect(self.w.project.item_by_id('a')); at=QPoint(int(r.right())-2,int(r.center().y())); QTest.mousePress(view,Qt.LeftButton,pos=at); self.assertEqual(self.t.drag_mode,'trim_right'); QTest.mouseMove(view,at+QPoint(dx,0))
            live=None if self.t.caption_painted is None else sorted(c.id for c in self.t.caption_painted); QTest.mouseRelease(view,Qt.LeftButton,pos=at+QPoint(dx,0)); return live
        self.w.project.item_by_id('a2').start=11; self.w.model_changed(); QApplication.processEvents()
        before=times(self.w.project); self.press('a'); self.assertEqual(drag(-200),['c1','c3']); self.assertEqual(self.names(),['c1','c3']); self.assertIsNone(self.t.caption_painted)
        self.w.undo(); self.assertEqual(times(self.w.project),before); self.w.redo(); self.assertEqual(self.names(),['c1','c3'])
        self.press('a'); self.assertEqual(drag(200),['c1','c2','c3']); self.assertEqual(times(self.w.project),before)
    def test_dragging_to_another_layer_and_splitting_still_act_on_the_clip(self):
        self.press('v'); self.w.project.playhead=1.5; self.w.split_selected(); self.assertEqual(len([i for i in self.w.project.timeline if i.track=='audio_1']),3); self.assertEqual(sorted((c.text,c.start,c.end) for c in self.w.project.captions)[1:],[('One',1,1.5),('Three',6,7),('two',1.5,2)]); self.w.undo(); self.assertEqual(self.names(),['c1','c2','c3'])
        self.w.project.add_track('audio'); self.w.model_changed(); QApplication.processEvents(); self.press('a2'); view=self.t.viewport()
        start=self.t.visible_item_rect(self.w.project.item_by_id('a2')).center().toPoint(); lane=self.t.track_rect('audio_2').center().toPoint(); end=QPoint(start.x()+40,lane.y())
        QTest.mousePress(view,Qt.LeftButton,pos=start); self.assertEqual(self.t.drag_mode,'move'); QTest.mouseMove(view,end); QTest.mouseRelease(view,Qt.LeftButton,pos=end)
        self.assertEqual(self.w.project.item_by_id('a2').track,'audio_2'); self.assertEqual(times(self.w.project)['c3'],(12,13)); self.assertEqual(self.t.shown_captions(),{'c3'})


if __name__=='__main__':unittest.main()
