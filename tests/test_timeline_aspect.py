import copy,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import QEvent,QEventLoop,QTimer
from PySide6.QtWidgets import QApplication
from kinetic_cut.model import Caption,MediaItem,Project,ProjectSettings,TimelineItem,Transform
from kinetic_cut.timeline_aspect import NewTimelineDialog,RatioDelegate,describe,ratio
from kinetic_cut.ui import MainWindow
from kinetic_cut.workspace import set_page

TALL,WIDE=(1080,1920),(1920,1080)


class Names(unittest.TestCase):
    def test_names(self):
        self.assertEqual([describe(*s) for s in (TALL,WIDE,(720,1280),(1080,1080),(1080,1350))],['Portrait 9:16','Landscape 16:9','Portrait 9:16','1:1','4:5'])
        self.assertEqual(ratio(1998,844),'2.37:1')


class TimelineAspectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([]);cls.app.setQuitOnLastWindowClosed(False);cls.app.setProperty('kineticTestDiscardUnsaved',True)
    def wait(self,ms=20):
        loop=QEventLoop();QTimer.singleShot(ms,loop.quit);loop.exec()
    def setUp(self):
        w=self.w=MainWindow();w.autosave_timer.stop();w.request_waveform=lambda _:None;w.queue_proxy=lambda _:None;w.preview_quality.request=lambda:None
        w.set_project(Project(settings=ProjectSettings(1080,1920,50),media=[MediaItem('m','still.png','image','Still',0,320,180)],
            timeline=[TimelineItem('a','m','video_1',0,5,transform=Transform(x=.3,y=.7,scale=1.4))],captions=[Caption('c',0,2,'Hello')]))
        self.api=w.assistant_connection.api;self.combo=w.timeline_aspect;self.first=w.project.active_timeline_id
    def tearDown(self):
        self.w.close();end=time.monotonic()+10
        while self.w._workers and time.monotonic()<end:self.wait()
        self.w.deleteLater();self.app.sendPostedEvents(None,QEvent.DeferredDelete)
    def size(self):return self.w.project.settings.width,self.w.project.settings.height
    def pick(self,index):self.combo.setCurrentIndex(index);self.combo.activated.emit(index)
    def shown(self):return self.combo.currentText()
    def edit(self,identifier,**values):
        self.api.dispatch('apply_edits',dict(revision=self.api.call_get_state('summary',timeline_id=identifier)['revision'],timeline_id=identifier,operations=[dict(op='settings',values=values)]))

    def test_choice_is_one_undo_step_and_changes_only_the_size(self):
        w=self.w;before=w.project.to_dict();steps=len(w._history)
        self.assertEqual([self.combo.itemText(i) for i in range(self.combo.count())],['Portrait 9:16','Landscape 16:9']);self.assertFalse(self.combo.itemIcon(0).isNull() or self.combo.itemIcon(1).isNull())
        self.pick(1);after=w.project.to_dict();self.assertEqual((self.size(),len(w._history)),(WIDE,steps+1))
        self.assertEqual(after['settings'],dict(before['settings'],width=1920,height=1080));self.assertEqual((after['timeline'],after['captions']),(before['timeline'],before['captions']))
        self.pick(1);self.assertEqual(len(w._history),steps+1)
        w.undo();self.assertEqual((self.size(),self.shown()),(TALL,'Portrait 9:16'));w.redo();self.assertEqual((self.size(),self.shown()),(WIDE,'Landscape 16:9'))

    def test_each_timeline_keeps_its_own_shape(self):
        w=self.w;second=w.timeline_sessions.create('Wide',WIDE);self.assertEqual((self.size(),self.shown(),w.project.settings.fps),(WIDE,'Landscape 16:9',50))
        combo=w.timeline_selector;self.assertEqual({combo.itemText(i):combo.itemData(i,RatioDelegate.ROLE) for i in range(combo.count()) if combo.itemData(i,RatioDelegate.ROLE)},{'Timeline 1':'9:16','Wide':'16:9'})
        w.timeline_sessions.switch(self.first);self.assertEqual((self.size(),self.shown()),(TALL,'Portrait 9:16'));self.assertIn('1080 × 1920',w.delivery.resolution.currentText())
        w.timeline_sessions.switch(second);self.assertEqual(self.shown(),'Landscape 16:9');self.assertEqual(w.delivery.resolution.currentText(),'Landscape 16:9 · 1920 × 1080')

    def test_new_timeline_window_starts_at_the_open_shape(self):
        self.pick(1)
        def accept(dialog):self.assertEqual(dialog.shape.size_chosen(),WIDE);dialog.name.setText('Tall');dialog.shape.setCurrentIndex(0);return dialog.DialogCode.Accepted
        with patch.object(NewTimelineDialog,'exec',accept):self.w.timeline_sessions.prompt_create()
        self.assertEqual((self.w.project.timeline_name,self.size()),('Tall',TALL))

    def test_save_reopen_and_other_sizes(self):
        w=self.w;w.timeline_sessions.create('Wide',WIDE)
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'two.kcut';w.project.save(path);loaded=Project.load(path)
        w.set_project(loaded);self.assertEqual(self.shown(),'Landscape 16:9');w.timeline_sessions.switch(self.first);self.assertEqual((self.size(),self.shown()),(TALL,'Portrait 9:16'))
        w.set_project(Project(settings=ProjectSettings(1080,1350,30)));self.assertEqual((self.size(),self.shown(),self.combo.count()),((1080,1350),'1080 × 1350',3))
        w.set_project(Project(settings=ProjectSettings(720,1280,30)));self.assertEqual((self.shown(),self.combo.count()),('Portrait 9:16',2));self.pick(0);self.assertEqual(self.size(),(720,1280))
        self.assertEqual((Project.from_dict({}).settings.width,Project.from_dict({}).settings.height),TALL)

    def test_connector_edits_open_and_closed_timelines(self):
        w=self.w;made=self.api.dispatch('timelines',dict(operation='create',name='Wide',width=1920,height=1080));other=made['created_id'];self.assertEqual((w.project.active_timeline_id,self.shown()),(self.first,'Portrait 9:16'))
        row=next(r for r in made['timelines'] if r['id']==other);self.assertEqual((row['width'],row['height'],row['clips']),(1920,1080,0))
        self.edit(other,width=1080,height=1920);self.assertEqual(w.timeline_selector.itemData(w.timeline_selector.findData(other),RatioDelegate.ROLE),'9:16');self.edit(other,width=1920,height=1080);self.assertEqual(self.size(),TALL)
        self.edit(self.first,width=1920,height=1080);self.assertEqual((self.size(),self.shown()),(WIDE,'Landscape 16:9'))
        for bad in (dict(operation='create',width=1920),dict(operation='create',width=1921,height=1080),dict(operation='rename',name='x',width=1920,height=1080)):
            with self.assertRaises(ValueError):self.api.call_timelines(**bad)

    def test_export_size_follows_the_exported_timeline(self):
        w=self.w;d=w.delivery;wide=w.timeline_sessions.create('Wide',WIDE);w.project.settings.fps=30;w.project.timeline.append(TimelineItem('b','m','video_1',0,3));w.model_changed()
        frame=lambda identifier:(lambda s:(s.width,s.height,s.fps))(d.timeline_project(identifier).settings)
        self.assertEqual(d.resolution.currentText(),'Landscape 16:9 · 1920 × 1080') if d.sync_project_settings() is None else None
        self.assertEqual((frame(wide),frame(self.first)),((1920,1080,30),(1080,1920,50)))
        d.queue_timelines([self.first,wide]);self.assertEqual([(j['project'].settings.width,j['project'].settings.height) for j in d.jobs[-2:]],[TALL,WIDE])
        d.resolution.setCurrentIndex(1);self.assertEqual((frame(wide)[:2],frame(self.first)[:2]),((1280,720),(720,1280)))
        set_page(w,1);d.timeline_selector.setCurrentIndex(d.timeline_selector.findData(self.first));self.assertEqual(d.resolution.currentText(),'Portrait 9:16 · 1080 × 1920');self.assertFalse(self.combo.isEnabled());set_page(w,0);self.assertTrue(self.combo.isEnabled())

    def test_fits_a_narrow_window_in_every_theme(self):
        w=self.w;w.resize(1100,700);w.show()
        for theme in ('default','final_cut_obsidian','ableton_gray'):
            w.apply_theme(theme,save=False);self.wait(40);panel=w.viewer_panel;right=self.combo.mapTo(panel,self.combo.rect().topRight()).x()
            self.assertLess(right,panel.width());self.assertGreaterEqual(self.combo.mapTo(panel,self.combo.rect().topLeft()).x(),w.loop_button.mapTo(panel,w.loop_button.rect().topRight()).x())


if __name__=='__main__':unittest.main()
