import copy,unittest
from types import SimpleNamespace
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from kinetic_cut.assistant_api import edited,EditorAPI
from kinetic_cut.caption_links import link
from kinetic_cut.model import Project,MediaItem,TimelineItem,Caption,uid
from kinetic_cut.transitions import Transition,default_transition_properties


def project():
    clip=lambda key,track,start,dur,source,g='':TimelineItem(key,'m',track,start,dur,in_point=source,link_id=g,group_id=g or key)
    p=Project(media=[MediaItem('m','missing.mp4','video','fixture',100,1920,1080,60,True)],
        timeline=[clip('v','video_1',0,10,20,'g'),clip('a','audio_1',0,10,20,'g'),clip('v2','video_1',12,5,50,'h'),clip('a2','audio_1',12,5,50,'h'),clip('logo','video_2',0,30,0)],
        captions=[Caption('c1',1,2,'One two',word_timings=[dict(text='One',start=0,end=.4),dict(text='two',start=.4,end=1.)]),Caption('c2',6,7,'Three'),Caption('c3',13,14,'Four')],
        video_tracks=['video_1','video_2'],audio_tracks=['audio_1'])
    p.ensure_track_model(); link(p,p.captions); return p
def starts(p):return {i.id:round(i.start,3) for i in p.timeline}
def times(p):return {c.id:(round(c.start,3),round(c.end,3)) for c in p.captions}


class BulkOperationTests(unittest.TestCase):
    def setUp(self):self.p=project(); self.before=self.p.to_dict()
    def run_ops(self,*ops):self.report=[]; stage,self.created=edited(self.p,list(ops),self.report); self.assertEqual(self.p.to_dict(),self.before); return stage
    def refuse(self,text,*ops):
        with self.assertRaisesRegex(ValueError,text):edited(self.p,list(ops))
        self.assertEqual(self.p.to_dict(),self.before)
    def test_move_takes_links_and_captions_once(self):
        s=self.run_ops(dict(op='move',ids=['v2'],delta=5)); self.assertEqual((starts(s)['v2'],starts(s)['a2'],starts(s)['v']),(17,17,0)); self.assertEqual(times(s),dict(c1=(1,2),c2=(6,7),c3=(18,19)))
        s=self.run_ops(dict(op='move',ids=['v2'],caption_ids=['c3'],delta=5),dict(op='move',ids=['a2'],delta=1)); self.assertEqual(times(s)['c3'],(19,20)); self.assertTrue(next(c for c in s.captions if c.id=='c3').audio_link)
        s=self.run_ops(dict(op='move',ids=['a2'],delta=5,linked=False)); self.assertEqual((starts(s)['v2'],starts(s)['a2']),(12,17))
        s=self.run_ops(dict(op='move',caption_ids=['c1'],delta=.5)); self.assertEqual((times(s)['c1'],next(c for c in s.captions if c.id=='c1').audio_link),((1.5,2.5),{}))
    def test_move_everything_from_a_time(self):
        s=self.run_ops({'op':'move','from':11,'delta':-2}); self.assertEqual((starts(s)['v2'],starts(s)['a2'],starts(s)['logo'],times(s)['c3']),(10,10,0,(11,12)))
        s=self.run_ops({'op':'move','from':11,'delta':3,'tracks':['audio_1']}); self.assertEqual((starts(s)['v2'],starts(s)['a2'],times(s)['c3']),(12,15,(16,17)))
    def test_move_refuses_to_cover_and_can_overwrite(self):
        self.refuse('would cover',dict(op='move',ids=['v2'],delta=-5)); self.refuse('before the beginning',dict(op='move',ids=['v2'],delta=-50)); self.refuse('Unknown clip',dict(op='move',ids=['nope'],delta=1)); self.refuse('must be a number',dict(op='move',ids=['v2']))
        s=self.run_ops(dict(op='move',ids=['v2'],delta=-5,overwrite=True)); self.assertAlmostEqual(s.item_by_id('v').duration,7); self.assertEqual(starts(s)['v2'],7)
    def test_locked_and_hidden_layers(self):
        self.p.hide_track('audio_1'); self.before=self.p.to_dict(); self.refuse('Unlock',dict(op='move',ids=['v2'],delta=5))
        s=self.run_ops({'op':'move','from':11,'delta':5}); self.assertEqual((starts(s)['v2'],starts(s)['a2']),(17,12)); self.assertEqual(self.report[0]['locked_tracks_not_moved'],['audio_1'])
        self.refuse('Unlock',dict(op='close_gaps',track='audio_1')); self.refuse('Unlock',dict(op='update_many',ids=['v','a'],values=dict(gain_db=1)))
    def test_locked_captions_stay_without_an_error(self):
        self.p.hide_track('subtitle_1'); self.before=self.p.to_dict(); s=self.run_ops(dict(op='move',ids=['v2'],delta=5)); self.assertEqual(times(s)['c3'],(13,14))
    def test_update_retime_and_trim_carry_captions_and_explicit_times_release(self):
        s=self.run_ops(dict(op='update',collection='timeline',id='a2',values=dict(start=20))); self.assertEqual(times(s)['c3'],(21,22))
        s=self.run_ops(dict(op='update',collection='timeline',id='a',values=dict(speed=2.,duration=5))); self.assertEqual(times(s)['c1'],(.5,1)); self.assertAlmostEqual(next(c for c in s.captions if c.id=='c1').word_timings[0]['end'],.2)
        s=self.run_ops(dict(op='update',collection='timeline',id='a2',values=dict(start=20)),dict(op='update',collection='captions',id='c3',values=dict(start=25,end=26))); self.assertEqual(times(s)['c3'],(25,26)); self.assertFalse(next(c for c in s.captions if c.id=='c3').audio_link)
        s=self.run_ops(dict(op='update',collection='captions',id='c3',values=dict(text='Five'))); self.assertTrue(next(c for c in s.captions if c.id=='c3').audio_link)
    def test_replacing_a_clip_with_pieces_in_one_batch(self):
        piece=lambda key,start,source,dur:dict(op='add',collection='timeline',id=key,values=dict(media_id='m',track='audio_1',role='source_audio',start=start,duration=dur,in_point=source,title_text=''))
        s=self.run_ops(dict(op='remove',collection='timeline',id='a'),piece('p1',0,20,3),piece('p2',3,25,5)); self.assertEqual(times(s)['c2'],(4,5))
    def test_insert_space(self):
        s=self.run_ops(dict(op='insert_space',at=6.5,duration=2)); self.assertEqual(starts(s)['v2'],14); self.assertEqual((times(s)['c1'],times(s)['c3']),((1,2),(15,16)))
        self.assertAlmostEqual(s.item_by_id('v').duration,6.5); self.assertTrue(all(i.track!='video_1' or i.start+i.duration<=6.5001 or i.start>=8.4999 for i in s.timeline))
        tail=next(i for i in s.timeline if i.track=='audio_1' and i.start==8.5); self.assertAlmostEqual(tail.in_point,26.5); self.assertEqual(self.report[0]['clips_split'],3)
        s=self.run_ops(dict(op='insert_space',at=11,duration=1,tracks=['video_1'])); self.assertEqual((starts(s)['v2'],starts(s)['a2'],s.item_by_id('logo').duration),(13,12,30))
    def test_close_gaps_keeps_cut_words_open(self):
        s=self.run_ops(dict(op='close_gaps',track='video_1')); self.assertEqual((starts(s)['v2'],starts(s)['a2'],times(s)['c3']),(10,10,(11,12))); self.assertEqual(self.report[0]['closed'],[[10,12]])
        s=self.run_ops(dict(op='close_gaps',track='video_1',max_gap=1)); self.assertEqual(starts(s)['v2'],12)
        hole=copy.deepcopy(self.p.item_by_id('a')); hole.id='b'; self.p.item_by_id('a').duration=4; hole.start=4.5; hole.in_point=24.5; hole.duration=5.5; self.p.timeline.append(hole); self.before=self.p.to_dict()
        s=self.run_ops(dict(op='close_gaps',track='audio_1')); self.assertEqual((starts(s)['b'],starts(s)['a2']),(4.5,10))
    def test_duplicate(self):
        s=self.run_ops(dict(op='duplicate',ids=['v'],start=40)); ids=self.report[0]['id_map']; a=s.item_by_id(ids['a']); v=s.item_by_id(ids['v'])
        self.assertEqual((a.start,v.start,a.link_id==v.link_id,a.link_id!='g'),(40,40,True,True)); fresh=[c for c in s.captions if c.id in self.created]
        self.assertEqual(sorted((c.start,c.audio_link['clip']) for c in fresh),[(41,a.id),(46,a.id)]); self.assertEqual(len(self.created),4)
        self.p=s; self.before=s.to_dict(); s=self.run_ops(dict(op='move',ids=[a.id],delta=10)); self.assertEqual(times(s)[fresh[0].id][0],51); self.assertEqual(times(s)['c1'],(1,2))
        self.p=project(); self.before=self.p.to_dict(); self.refuse('would cover',dict(op='duplicate',ids=['v']))
    def test_transitions_go_along_or_end(self):
        self.p.item_by_id('v2').start=10; self.p.item_by_id('a2').start=10; self.p.captions.pop()
        self.p.transitions=[Transition('t','Cross Dissolve','Dissolve','video_1',9.5,1.,'v','v2','center',default_transition_properties('Cross Dissolve'))]; self.before=self.p.to_dict()
        s=self.run_ops(dict(op='move',ids=['v','v2'],delta=3)); self.assertEqual(s.transitions[0].start,12.5)
        s=self.run_ops(dict(op='move',ids=['v2'],delta=3)); self.assertEqual((s.transitions,self.report[0]['transitions_removed']),([],1))
        s=self.run_ops(dict(op='duplicate',ids=['v','v2'],start=40)); self.assertEqual(sorted(t.start for t in s.transitions),[9.5,49.5])
    def test_update_many(self):
        s=self.run_ops(dict(op='update_many',ids=['v','v2'],values=dict(transform=dict(scale=1.2)))); self.assertEqual([s.item_by_id(i).transform.scale for i in ('v','v2','logo')],[1.2,1.2,1])
        s=self.run_ops(dict(op='update_many',collection='captions',rows=[dict(id='c1',values=dict(text='Won two')),dict(id='c2',values=dict(start=6.2))])); self.assertEqual([c.text for c in s.captions][:1],['Won two']); self.assertFalse(s.captions[1].audio_link); self.assertTrue(s.captions[0].audio_link)
        self.refuse('Unknown item',dict(op='update_many',ids=['v','zz'],values=dict(gain_db=1))); self.refuse('needs ids',dict(op='update_many',values=dict(gain_db=1)))
    def test_hide_show_and_link_captions(self):
        s=self.run_ops(dict(op='track',track='video_2',states=dict(hidden=True))); self.assertEqual(s.hidden_tracks(),['video_2']); self.assertTrue(s.track_states['video_2']['locked'])
        s,_=edited(s,[dict(op='track',track='video_2',states=dict(locked=True)),dict(op='track',track='video_2',states=dict(hidden=False))]); self.assertEqual((s.hidden_tracks(),s.track_states['video_2']['locked']),([],True))
        s=self.run_ops(dict(op='link_captions',caption_ids=['c1','c2'],unlink=True)); self.assertEqual((self.report[0]['changed'],[bool(c.audio_link) for c in s.captions]),(2,[False,False,True]))
        s,_=edited(s,[dict(op='link_captions',caption_ids=['c1'])]); self.assertTrue(s.captions[0].audio_link)
    def test_compound(self):
        s=self.run_ops(dict(op='create_compound',ids=['v'],name='Intro')); row=self.report[0]; media=s.media_by_id(row['media_id']); self.assertEqual((row['clips_inside'],row['captions_inside'],media.name),(2,2,'Intro'))
        self.assertEqual([c.id for c in s.captions],['c3']); self.assertEqual(len(media.compound['captions']),2); self.assertEqual(self.created,row['clip_ids'])
        s,_=edited(s,[dict(op='rename_compound',id=row['clip_ids'][0],name='Opening')]); media=s.media_by_id(row['media_id']); self.assertEqual((media.name,media.compound['name']),('Opening','Opening')); self.refuse('Not a compound',dict(op='rename_compound',id='v',name='x'))


class WindowTests(unittest.TestCase):
    def setUp(self):
        from kinetic_cut.ui import MainWindow
        QApplication.instance() or QApplication([]); self.w=w=MainWindow(); w.autosave_timer.stop(); w.set_project(project()); self.addCleanup(lambda:(w.close(),w.deleteLater(),QApplication.processEvents()))
    def test_menu_actions_and_one_undo(self):
        w=self.w; before=starts(w.project); w.project.playhead=11.; w.select_after_playhead(); self.assertEqual((w.timeline.selected_ids,w.timeline.selected_caption_ids),({'v2','a2'},{'c3'}))
        w.insert_space(2.); self.assertEqual((starts(w.project)['v2'],times(w.project)['c3']),(14,(15,16))); w.undo(); self.assertEqual(starts(w.project),before)
        w.timeline_command('close_track_gaps','video_1'); self.assertEqual((starts(w.project)['v2'],times(w.project)['c3']),(10,(11,12))); w.undo(); self.assertEqual((starts(w.project),times(w.project)['c3']),(before,(13,14)))
        with patch('kinetic_cut.ui.QInputDialog.getDouble',return_value=(1.,False)):w.insert_space(False); self.assertEqual(starts(w.project),before)
        labels=[a.text() for a in w.editing_actions]; self.assertIn('Select Everything After Playhead',labels); self.assertIn('Insert Space at Playhead…',labels)
    def test_mcp_batch_is_checked_and_undone_once(self):
        w=self.w; api=EditorAPI(w); state=api.call_get_state(); self.assertEqual(state['hidden_tracks'],[]); self.assertEqual({c['id']:c['linked_clip'] for c in state['project']['captions']},dict(c1='a',c2='a',c3='a2'))
        api.call_apply_edits(state['revision'],[dict(op='move',ids=['v2'],delta=5),dict(op='track',track='video_2',states=dict(hidden=True))]); self.assertEqual((starts(w.project)['a2'],times(w.project)['c3']),(17,(18,19)))
        self.assertEqual(api.call_get_state('summary')['hidden_tracks'],['video_2']); summary=api.call_get_timeline_summary(); self.assertEqual([t['hidden'] for t in summary['video_tracks']],[False,True]); self.assertEqual(summary['captions'][0]['linked_clip'],'a')
        with self.assertRaises(ValueError):api.call_apply_edits(state['revision'],[dict(op='move',ids=['v2'],delta=5)])
        w.undo(); self.assertEqual((starts(w.project)['a2'],times(w.project)['c3'],w.project.hidden_tracks()),(12,(13,14),[]))


if __name__=='__main__':unittest.main()
