"""A saved project never forgets which file it is: not after undo, rendering, Deliver or switching timelines."""
import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QApplication,QMessageBox
from kinetic_cut import close_guard
from kinetic_cut.model import Project,TimelineItem
from kinetic_cut.ui import MainWindow
from kinetic_cut.workspace import set_page


class ProjectIdentity(unittest.TestCase):
    def setUp(self):
        self.app=QApplication.instance() or QApplication([]);self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.w=MainWindow();self.w.autosave_timer.stop();self.path=Path(self.temp.name)/'My video.kcut'
        self.w.set_project(Project(timeline=[TimelineItem('t','','video_1',0,3,role='title',title_text='One')]))
        self.edit('Two')
    def tearDown(self):self.w.close();self.w.deleteLater();self.app.processEvents()
    def edit(self,text):self.w.project.timeline[0].title_text=text;self.w.model_changed()
    def save(self,answer=None):
        with patch('kinetic_cut.ui.QFileDialog.getSaveFileName',return_value=(str(answer or ''),'')) as dialog:done=self.w.save_project()
        return done,dialog
    def test_undo_past_the_first_save_keeps_the_file(self):
        self.assertTrue(self.save(self.path)[0]);self.edit('Three')
        for _ in range(3):self.w.undo()
        self.assertEqual(self.w.project.timeline[0].title_text,'One');self.assertEqual(Path(self.w.project.path),self.path)
        self.assertEqual(self.w.project_label.text(),'My video');self.assertEqual(self.w.project.name,'My video')
        done,dialog=self.save();self.assertTrue(done);dialog.assert_not_called()
        self.assertEqual(Project.load(self.path).timeline[0].title_text,'One')
        self.w.redo();self.assertEqual(Path(self.w.project.path),self.path)
    def test_deliver_render_and_timelines_keep_the_file_and_closing_names_it(self):
        self.save(self.path);first=self.w.project.active_timeline_id
        self.w.timeline_sessions.create('Second');self.w.timeline_sessions.switch(first)
        set_page(self.w,1);self.w.project.render_history.append(dict(id='r',state='Complete',output='x.mp4'));self.edit('Four') if self.w.current_page==0 else None
        self.assertEqual(Path(self.w.compounds.root().path),self.path)
        shown=[]
        with patch.object(QMessageBox,'exec',lambda box:shown.append(box.text()) or QMessageBox.Cancel),patch.object(self.app,'property',return_value=False):
            self.assertFalse(close_guard.confirm_close(self.w))
        self.assertIn('My video',shown[0]);self.assertNotIn('Untitled',shown[0])
        done,dialog=self.save();self.assertTrue(done);dialog.assert_not_called();set_page(self.w,0)
    def test_a_restored_copy_offers_the_file_it_came_from(self):
        self.save(self.path);restored=Project.load(self.path);restored.path='';self.w.set_project(restored);self.w._restored_from=str(self.path)
        done,dialog=self.save();self.assertFalse(done);self.assertEqual(Path(dialog.call_args.args[2]),self.path)
        self.w.set_project(Project());_,dialog=self.save();self.assertNotEqual(Path(dialog.call_args.args[2]),self.path)
    def test_project_settings_do_not_rename_a_saved_project_on_screen(self):
        self.save(self.path);self.w.apply_project_settings('Something',self.w.project.settings);self.assertEqual(self.w.project_label.text(),'My video')


if __name__=='__main__':unittest.main()
