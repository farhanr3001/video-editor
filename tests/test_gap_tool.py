import copy,time,unittest
from unittest.mock import patch
from PySide6.QtCore import QEvent,QEventLoop,QPoint,QPointF,QTimer,Qt
from PySide6.QtGui import QImage,QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from kinetic_cut.model import Caption,MediaItem,Project,TimelineItem
from kinetic_cut.timeline_actions import delete_gaps
from kinetic_cut.ui import MainWindow


def story():
    """Gaps: 5-6, 8-10 and the 200 s stretch 12-212."""
    clip=lambda key,start,length:TimelineItem(key,'m','video_1',start,length)
    p=Project(media=[MediaItem('m','missing.mp4','video','fixture',500,1920,1080,60,False),MediaItem('logo','logo.png','image','logo',0,100,100)],
        timeline=[clip('a',0,5),clip('b',6,2),clip('c',10,2),clip('d',212,3),TimelineItem('logo','logo','video_2',0,12)],
        captions=[Caption('c1',6,7,'After the first gap')],video_tracks=['video_1','video_2'],audio_tracks=['audio_1'])
    p.ensure_track_model(); return p


class ChosenGapTests(unittest.TestCase):
    def test_only_the_chosen_gap_closes_and_all_gaps_still_close_together(self):
        p=story(); self.assertEqual(delete_gaps(p,[(8,10)]),(2,[(8,10)]))
        self.assertEqual([i.start for i in p.timeline if i.track=='video_1'],[0,6,8,210]); self.assertEqual(p.captions[0].start,6)
        p=story(); self.assertEqual(delete_gaps(p)[0],203)
        p=story(); before=p.to_dict(); self.assertEqual(delete_gaps(p,[(1,2)]),(0.,[])); self.assertEqual(p.to_dict(),before)


class GapToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([]); cls.app.setQuitOnLastWindowClosed(False); cls.app.setProperty('kineticTestDiscardUnsaved',True)
    def wait(self,ms=30):
        loop=QEventLoop(); QTimer.singleShot(ms,loop.quit); loop.exec()
    def setUp(self):
        self.w=MainWindow(); self.w.autosave_timer.stop(); self.w.request_waveform=lambda _:None; self.w.queue_proxy=lambda _:None; self.w.preview_quality.request=lambda:None
        self.w.resize(1500,900); self.w.set_project(story()); self.w.show(); self.wait()
        self.t=self.w.timeline; self.t.set_zoom(40); self.t.horizontalScrollBar().setValue(0); self.tool=self.t.gap_tool
    def tearDown(self):
        self.w.close(); end=time.monotonic()+10
        while self.w._workers and time.monotonic()<end:self.wait()
        self.w.deleteLater(); self.app.sendPostedEvents(None,QEvent.DeferredDelete)
    def spot(self,seconds,section='video'):
        return QPointF(self.t.x_for_time(seconds),self.t._sections()[section].center().y()).toPoint()
    def click(self,seconds,section='video'):QTest.mouseClick(self.t.viewport(),Qt.LeftButton,Qt.NoModifier,self.spot(seconds,section))

    def test_click_selects_several_and_click_again_deselects(self):
        self.w.set_timeline_tool('gaps'); self.assertTrue(self.w.gaps_tool.isChecked())
        self.assertEqual(self.tool.gaps(),[(5,6),(8,10)])          # The 200 s stretch is left alone.
        self.click(5.5); self.click(9,'audio'); self.assertEqual(self.tool.selected,{(5,6),(8,10)})
        self.click(5.5); self.assertEqual(self.tool.selected,{(8,10)})
        before=copy.deepcopy(self.w.project.to_dict()['timeline'])
        self.click(1); self.click(100); self.assertEqual(self.tool.selected,{(8,10)}); self.assertEqual(self.w.project.to_dict()['timeline'],before); self.assertFalse(self.t.drag_mode)
    def test_gap_under_the_playhead_is_still_clickable(self):
        self.w.set_timeline_tool('gaps'); self.w.seek(5.5); self.click(5.5); self.assertEqual(self.tool.selected,{(5,6)})
    def test_menu_deletes_only_chosen_gaps_as_one_undo_step(self):
        self.w.set_timeline_tool('gaps'); place=QPoint(5,5)
        self.assertFalse(self.tool.menu(QPointF(self.spot(1)),place))      # Nothing chosen: the normal menu opens.
        self.assertTrue(self.tool.menu(QPointF(self.spot(5.5)),place)); self.assertEqual([a.text() for a in self.t._menu.actions()],['Delete Gap','Deselect All Gaps'])
        self.click(9); self.assertTrue(self.tool.menu(QPointF(self.spot(1)),place)); actions=self.t._menu.actions(); self.assertEqual(actions[0].text(),'Delete 2 Gaps')
        actions[1].trigger(); self.assertFalse(self.tool.selected)
        self.click(9); steps=len(self.w._history); self.tool.menu(QPointF(self.spot(9)),place); self.t._menu.actions()[0].trigger()
        self.assertEqual([i.start for i in self.w.project.timeline if i.track=='video_1'],[0,6,8,210]); self.assertEqual(len(self.w._history),steps+1)
        self.assertEqual((self.t.tool,self.tool.selected,self.tool.gaps()),('gaps',set(),[(5,6)]))
        self.w.undo(); self.assertEqual(self.tool.gaps(),[(5,6),(8,10)]); self.assertFalse(self.tool.selected)
    def test_delete_key_closes_chosen_gaps_and_never_a_clip(self):
        self.t.select_ids({'a'},'a'); self.w.set_timeline_tool('gaps'); self.assertFalse(self.t.selected_ids)
        self.w.delete_selected(True); self.assertEqual(len(self.w.project.timeline),5)
        self.click(5.5); self.w.delete_selected(True); self.assertEqual(self.w.project.item_by_id('b').start,5); self.assertEqual(len(self.w.project.timeline),5)
    def test_changing_tool_or_editing_forgets_the_selection(self):
        self.w.set_timeline_tool('gaps'); self.click(5.5); self.w.set_timeline_tool('select'); self.assertFalse(self.tool.active)
        self.w.set_timeline_tool('gaps'); self.assertFalse(self.tool.selected)
        self.click(5.5); self.click(9); self.w.project.item_by_id('b').start=5.2; self.w.model_changed(); self.assertEqual(self.tool.chosen(),[])
    def test_locked_layer_refuses_and_keeps_everything(self):
        self.w.project.track_states.setdefault('video_1',{})['locked']=True; self.w.model_changed(); self.w.set_timeline_tool('gaps'); self.click(5.5); before=self.w.project.to_dict()['timeline']
        with patch('kinetic_cut.ui.QMessageBox.information') as told:self.w.delete_selected_gaps()
        told.assert_called_once(); self.assertEqual(self.w.project.to_dict()['timeline'],before)
    def test_highlight_is_grey_then_orange_on_video_and_audio_only(self):
        def pixel(section):
            image=QImage(self.t.viewport().size(),QImage.Format_ARGB32_Premultiplied); image.fill(0); p=QPainter(image); self.tool.paint(p); p.end(); return image.pixelColor(self.spot(5.5,section))
        self.assertEqual(pixel('video').alpha(),0); self.w.set_timeline_tool('gaps')
        for section in ('video','audio'):grey=pixel(section); self.assertGreater(grey.alpha(),0); self.assertLess(abs(grey.red()-grey.blue()),30)
        self.assertEqual(pixel('subtitle').alpha(),0); self.click(5.5)
        for section in ('video','audio'):orange=pixel(section); self.assertGreater(orange.red(),orange.blue()+120)
    def test_very_thin_gap_stays_visible_and_clickable(self):
        self.t.set_zoom(1); self.w.set_timeline_tool('gaps'); left,right=self.tool.span((5,6)); self.assertGreaterEqual(right-left,4); self.assertEqual(self.tool.at(QPointF(self.spot(5.5))),(5,6))


if __name__=='__main__':unittest.main()
