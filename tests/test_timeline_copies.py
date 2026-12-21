import concurrent.futures,json,threading,time,unittest
from unittest.mock import patch
from PySide6.QtCore import QEvent,QEventLoop,QTimer
from PySide6.QtWidgets import QApplication
from kinetic_cut.assistant_api import edited,revision
from kinetic_cut.model import Caption,MediaItem,Project,TimelineItem
from kinetic_cut.ui import MainWindow


def fixture(clips=3):
    p=Project(media=[MediaItem('m','missing.mp4','video','fixture',900,1920,1080,60,False)],timeline=[TimelineItem(f'i{k}','m','video_1',k*2,2) for k in range(clips)],captions=[Caption('c',0,1,'Hello')])
    p.ensure_track_model(); return p


class FastBatchTests(unittest.TestCase):
    def test_hundreds_of_field_edits_decode_once_and_match_one_by_one(self):
        p=fixture(40); p.create_timeline('Other'); p.switch_timeline(next(r['id'] for r in p.other_timelines))
        ops=[dict(op='update',collection='timeline',id=f'i{k%40}',values=dict(gain_db=float(k%9))) for k in range(400)]
        one=p
        for op in ops[-40:]:one,_=edited(one,[op])
        with patch('kinetic_cut.assistant_api.Project.from_dict',wraps=Project.from_dict) as decode:many,_=edited(p,ops)
        self.assertEqual(decode.call_count,1); self.assertEqual(many.to_dict()['timeline'],one.to_dict()['timeline'])
        self.assertTrue(many.other_timelines[0]['data'] is p.other_timelines[0]['data'])
    def test_every_order_of_mixed_operations_sees_the_edits_before_it(self):
        p=fixture()
        stage,made=edited(p,[dict(op='update',collection='timeline',id='i0',values=dict(duration=1.)),dict(op='set_caption_style',template='smart_highlight'),
            dict(op='add',collection='timeline',id='t',values=dict(title_text='Late',start=6,duration=1)),dict(op='insert_clip',media_id='m',track='video_1',duration=1),
            dict(op='ripple_delete_range',start=.6,end=1),dict(op='update',collection='timeline',id='t',values=dict(title_text='Later')),dict(op='subtitle_style',values=dict(size=70))])
        self.assertEqual([round(i.start,3) for i in stage.timeline if i.id in ('i0','i1','i2','t')],[0,1.6,3.6,5.6]); self.assertEqual(stage.item_by_id(made[1]).start,6.6)
        self.assertEqual((stage.item_by_id('t').title_text,stage.subtitle_style.size,stage.captions[0].style.animation),('Later',70,'smart highlight'))
    def test_bad_operation_late_in_a_batch_changes_nothing(self):
        p=fixture(); before=p.to_dict()
        with self.assertRaises((ValueError,TypeError)):edited(p,[dict(op='update',collection='timeline',id='i0',values=dict(gain_db=2.)),dict(op='update',collection='timeline',id='nope',values={})])
        self.assertEqual(p.to_dict(),before)


class TimelineCopyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([]); cls.app.setQuitOnLastWindowClosed(False); cls.app.setProperty('kineticTestDiscardUnsaved',True)
    def wait(self,ms=20):
        loop=QEventLoop(); QTimer.singleShot(ms,loop.quit); loop.exec()
    def setUp(self):
        self.w=MainWindow(); self.w.autosave_timer.stop(); self.w.request_waveform=lambda _:None; self.w.queue_proxy=lambda _:None; self.w.preview_quality.request=lambda:None
        self.w.set_project(fixture()); self.c=self.w.assistant_connection; self.api=self.c.api; self.first=self.w.project.active_timeline_id
    def tearDown(self):
        self.w.close(); end=time.monotonic()+10
        while self.w._workers and time.monotonic()<end:self.wait()
        self.w.deleteLater(); self.app.sendPostedEvents(None,QEvent.DeferredDelete)
    def copy(self,**kw):return self.api.dispatch('timelines',dict(operation='duplicate',**kw))['created_id']
    def edit(self,identifier,*ops):return self.api.dispatch('apply_edits',dict(revision=self.api.call_get_state('summary',timeline_id=identifier)['revision'],operations=list(ops),timeline_id=identifier))
    def test_copy_is_edited_without_touching_what_the_user_sees(self):
        w=self.w; shown=w.project; steps=len(w._history); clips=shown.to_dict()['timeline']; stamp=shown.__dict__.get('_edit_revision',0)
        other=self.copy(name='Claude version'); self.assertIs(w.project,shown); self.assertEqual(w.timeline_selector.findText('Claude version')>=0,True)
        self.edit(other,dict(op='ripple_delete_range',start=0,end=2))
        self.assertIs(w.project,shown); self.assertEqual((shown.active_timeline_id,shown.to_dict()['timeline'],len(w._history),shown.__dict__.get('_edit_revision',0)),(self.first,clips,steps,stamp))
        self.assertEqual(len(self.api.call_get_state('all',timeline_id=other)['project']['timeline']),2); self.assertEqual(self.api.call_get_timeline_summary(other)['duration'],4)
    def test_user_can_edit_between_and_undo_never_rolls_back_the_copy(self):
        other=self.copy(); state=self.api.call_get_state('summary',timeline_id=other)['revision']
        self.w.project.item_by_id('i2').start=20; self.w.model_changed()
        self.api.dispatch('apply_edits',dict(revision=state,timeline_id=other,operations=[dict(op='remove',collection='timeline',id='i0')]))
        self.w.undo(); self.assertEqual(self.w.project.item_by_id('i2').start,4); self.assertEqual(len(self.api.document(other).timeline),2); self.assertEqual(self.w._history_index,0)
    def test_opening_the_copy_offers_undo_for_the_background_edits(self):
        other=self.copy(); self.edit(other,dict(op='remove',collection='timeline',id='i0')); self.edit(other,dict(op='remove',collection='timeline',id='i1'))
        self.w.timeline_sessions.switch(other); self.assertEqual([i.id for i in self.w.project.timeline],['i2'])
        self.w.undo(); self.assertEqual([i.id for i in self.w.project.timeline],['i1','i2']); self.w.undo(); self.assertEqual(len(self.w.project.timeline),3); self.w.redo(); self.assertEqual(len(self.w.project.timeline),2)
        self.w.timeline_sessions.switch(self.first); self.assertEqual(len(self.w.project.timeline),3)
    def test_names_stale_revisions_and_shared_things_are_guarded(self):
        other=self.copy(); self.assertNotEqual(self.copy(),other); names=[r['name'] for r in self.api.call_timelines()['timelines']]; self.assertEqual(len(names),len(set(n.casefold() for n in names)))
        with self.assertRaisesRegex(ValueError,'changed'):self.api.dispatch('apply_edits',dict(revision='old',timeline_id=other,operations=[dict(op='settings',values={})]))
        with self.assertRaisesRegex(ValueError,'shared'):self.edit(other,dict(op='rename_project',name='x'))
        with self.assertRaisesRegex(ValueError,'Unknown'):self.api.call_get_state(timeline_id='nope')
        with self.assertRaisesRegex(ValueError,'needs'):self.api.call_timelines('delete')
        with self.assertRaises(ValueError):self.api.call_timelines('delete',self.first)
        self.api.call_timelines('rename',other,'Mine'); self.api.call_timelines('delete',other); self.assertNotIn(other,[r['id'] for r in self.api.call_timelines()['timelines']])
    def served(self,name,args):
        """As the connection does: the request thread asks, the interface thread keeps running."""
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            future=pool.submit(self.c.dispatch,name,args)
            while not future.done():self.wait(5)
            return future.result()
    def test_batch_is_prepared_off_the_interface_thread(self):
        from kinetic_cut import assistant_api; threads=[]; real=assistant_api.edited
        def watched(*args):
            # The window answers another request while this batch is still being worked out.
            self.c.ask('_activity',{}); threads.append(threading.current_thread()); return real(*args)
        with patch('kinetic_cut.assistant_api.edited',watched):result=self.served('apply_edits',dict(revision=revision(self.w.project),operations=[dict(op='remove',collection='timeline',id='i0')]))
        self.assertIsNot(threads[0],threading.main_thread()); self.assertEqual(len(self.w.project.timeline),2); self.assertEqual(result['revision'],revision(self.w.project)); json.dumps(result)
        self.w.undo(); self.assertEqual(len(self.w.project.timeline),3)
    def test_user_edit_while_a_batch_is_prepared_wins(self):
        task=self.api.prepare_edits(self.api.begin_edits(revision(self.w.project),[dict(op='remove',collection='timeline',id='i0')]))
        self.w.project.item_by_id('i1').gain_db=3; self.w.model_changed()
        with self.assertRaisesRegex(ValueError,'nothing was changed'):self.api.finish_edits(task)
        self.assertEqual((len(self.w.project.timeline),self.w.project.item_by_id('i1').gain_db),(3,3))
    def test_internal_steps_are_not_exposed_and_wrong_arguments_are_refused(self):
        from kinetic_cut.assistant_api import TOOLS; self.assertFalse(any(t['name'].startswith('_') for t in TOOLS))
        with self.assertRaises(ValueError):self.served('apply_edits',dict(operations=[]))


if __name__=='__main__':unittest.main()
