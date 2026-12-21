import time,unittest
from PySide6.QtCore import QEvent,QEventLoop,QTimer
from PySide6.QtWidgets import QApplication,QFormLayout
from kinetic_cut.model import Caption,Project,TimelineItem
from kinetic_cut.ui import MainWindow


class CaptionPositionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([]); cls.app.setQuitOnLastWindowClosed(False); cls.app.setProperty('kineticTestDiscardUnsaved',True)
    def wait(self,ms=30):
        loop=QEventLoop(); QTimer.singleShot(ms,loop.quit); loop.exec()
    def setUp(self):
        self.w=MainWindow(); self.w.autosave_timer.stop(); self.w.preview_quality.request=lambda:None
        p=Project(captions=[Caption('one',0,1,'One'),Caption('two',1,2,'Two')]); p.settings.width,p.settings.height=1080,1920
        self.w.set_project(p); self.panel=self.w.inspector; self.choose('one'); self.rows=dict(self.panel.track_positions)
    def tearDown(self):
        self.w.close(); end=time.monotonic()+10
        while self.w._workers and time.monotonic()<end:self.wait()
        self.w.deleteLater(); self.app.sendPostedEvents(None,QEvent.DeferredDelete)
    def choose(self,key):self.w.timeline.select_captions({key},key); self.panel.select_caption(key)
    def shown(self,attr):return next(row for name,row in self.panel.style_bindings if name==attr)
    def test_track_position_sits_right_under_size(self):
        row=self.shown('size'); form=row.parentWidget().layout()
        while not isinstance(form,QFormLayout):form=form.layout() if form.layout() is not form else next(form.itemAt(i).layout() for i in range(form.count()) if isinstance(form.itemAt(i).layout(),QFormLayout))
        at=lambda attr:form.getWidgetPosition(self.shown(attr))[0]
        self.assertEqual([at('position_x'),at('position_y'),at('line_spacing')],[at('size')+1,at('size')+2,at('size')+3])
        self.assertEqual(sum(name=='position_x' for name,_ in self.panel.style_bindings),1)
    def test_caption_tab_position_is_the_track_position(self):
        self.assertLess(self.panel.caption_text.geometry().top(),self.rows['position_y'].geometry().top()+1)
        self.rows['position_y'].change(960); p=self.w.project; self.assertAlmostEqual(p.subtitle_style.position_y,.5)
        self.assertFalse(any(c.customize for c in p.captions)); self.assertAlmostEqual(p.caption_style(p.captions[1]).position_y,.5)
        self.panel.subtitle.setCurrentIndex(1); self.assertAlmostEqual(self.shown('position_y').spin.value(),960)
        self.shown('position_x').change(270); self.choose('one'); self.assertAlmostEqual(self.rows['position_x'].spin.value(),270)
        self.rows['position_y'].reset.click(); self.assertAlmostEqual(p.subtitle_style.position_y,.78)
    def test_customized_caption_greys_it_out_and_moves_alone(self):
        self.assertTrue(self.rows['position_x'].isEnabled()); self.panel.customize.setChecked(True)
        self.assertFalse(self.rows['position_x'].isEnabled() or self.rows['position_y'].isEnabled())
        self.shown('position_y').change(480); p=self.w.project; self.assertAlmostEqual(p.captions[0].style.position_y,.25); self.assertAlmostEqual(p.subtitle_style.position_y,.78)
        self.choose('two'); self.assertTrue(self.rows['position_x'].isEnabled())
        self.choose('one'); self.panel.customize.setChecked(False); self.assertTrue(self.rows['position_y'].isEnabled())
    def test_locked_captions_and_titles(self):
        self.w.project.track_states.setdefault('subtitle_1',{})['locked']=True; self.panel.refresh_caption(); self.assertFalse(self.rows['position_x'].isEnabled())
        self.panel.edit_track_position('position_x',.1); self.assertAlmostEqual(self.w.project.subtitle_style.position_x,.5)
        self.w.project.timeline.append(TimelineItem('t','','video_1',0,2,role='title',title_text='Hi')); self.w.model_changed(); self.w.timeline.select_ids({'t'},'t'); self.panel.select('t')
        self.shown('position_x').change(108); self.assertAlmostEqual(self.w.project.item_by_id('t').title_style.position_x,.1)


if __name__=='__main__':unittest.main()
