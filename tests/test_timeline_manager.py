"""Timelines window: reorder by swapping, rename, delete, queue every timeline for rendering, first-picture
thumbnails, and the Post Queue that Render & Post opens for several rendered clips."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QStatusBar

from kinetic_cut import project_timelines as pt
from kinetic_cut.model import Caption, MediaItem, Project, TimelineItem


def project():
    p = Project(); p.settings.width, p.settings.height = 1080, 1920; p.name = 'Clips'
    p.media = [MediaItem(id='v1', path='C:/media/one.mp4', kind='video', name='one', thumbnail='C:/thumbs/one.jpg'),
               MediaItem(id='v2', path='C:/media/two.mp4', kind='video', name='two'),
               MediaItem(id='a1', path='C:/media/song.wav', kind='audio', name='song')]
    p.timeline_name = 'Main'
    p.timeline = [TimelineItem(id='x', media_id='a1', track='A1', start=0, duration=30),
                  TimelineItem(id='y', media_id='v2', track='V1', start=4, duration=10, in_point=12.5),
                  TimelineItem(id='z', media_id='v1', track='V2', start=2, duration=5, in_point=3)]
    p.create_timeline('Second'); p.timeline = [TimelineItem(id='s', media_id='v2', track='V1', start=0, duration=8, in_point=1)]
    p.create_timeline('Third')
    p.switch_timeline(p.timeline_choices()[0]['id'])
    return p


class TimelineOperationTests(unittest.TestCase):
    def test_summary_names_lengths_and_open_state(self):
        p = project(); rows = [pt.summary(p, r['id']) for r in p.timeline_choices()]
        self.assertEqual([(r['clips'], r['duration'], r['active']) for r in rows], [(3, 30.0, True), (1, 8.0, False), (0, 0, False)])
        self.assertEqual((rows[1]['width'], rows[1]['height']), (1080, 1920))

    def test_first_frame_holds_only_the_layers_on_screen_when_the_picture_starts(self):
        p = project(); p.video_tracks = ['V1', 'V2']; p.audio_tracks = ['A1']
        p.captions = [Caption(id='now', start=2, end=2.5, text='Hi'), Caption(id='later', start=9, end=10, text='Bye')]
        data, at = pt.first_frame(p, p.active_timeline_id)
        self.assertEqual(at, 2.0)  # the song starts earlier but has no picture
        self.assertEqual(([i['id'] for i in data['timeline']], [m['id'] for m in data['media']], [c['id'] for c in data['captions']]),
                         (['z'], ['v1'], ['now']))
        p.track_states['V2'] = {'visible': False}
        self.assertEqual(pt.first_frame(p, p.active_timeline_id)[1], 4.0)  # hidden tracks do not count
        self.assertIsNone(pt.first_frame(p, p.timeline_choices()[2]['id']))

    def test_swap_and_reorder_renumber_without_editing_shared_rows(self):
        p = project(); ids = [r['id'] for r in p.timeline_choices()]
        parked = {row['id']: row for row in p.other_timelines}
        copy_of_project = __import__('copy').deepcopy(p)
        pt.swap(p, ids[0], ids[2])
        self.assertEqual([r['id'] for r in p.timeline_choices()], [ids[2], ids[1], ids[0]])
        self.assertEqual(p.timeline_number, 3)
        self.assertEqual(parked[ids[2]]['number'], 3)  # the shared parked row itself is unchanged
        self.assertEqual([r['id'] for r in copy_of_project.timeline_choices()], ids)
        pt.reorder(p, [ids[1], ids[0], ids[2]])
        self.assertEqual([r['name'] for r in p.timeline_choices()], ['Second', 'Main', 'Third'])
        with self.assertRaises(ValueError):
            pt.reorder(p, ids[:2])

    def test_rename_checks_names_and_works_for_closed_timelines(self):
        p = project(); ids = [r['id'] for r in p.timeline_choices()]
        self.assertEqual(pt.rename(p, ids[1], '  Clutch  '), 'Clutch')
        self.assertEqual(p.timeline_choices()[1]['name'], 'Clutch')
        pt.rename(p, ids[0], 'Opening'); self.assertEqual(p.timeline_name, 'Opening')
        with self.assertRaises(ValueError):
            pt.rename(p, ids[2], 'clutch')
        with self.assertRaises(ValueError):
            pt.rename(p, 'missing', 'Other')

    def test_remove_refuses_the_open_timeline(self):
        p = project(); ids = [r['id'] for r in p.timeline_choices()]
        with self.assertRaises(ValueError):
            pt.remove(p, [ids[0]])
        pt.remove(p, ids[1:])
        self.assertEqual([r['id'] for r in p.timeline_choices()], [ids[0]])


class Window(QMainWindow):
    def __init__(self, p):
        super().__init__(); self.setStatusBar(QStatusBar()); self.project = p; self.settings = {}; self.changes = 0
        from kinetic_cut.timeline_sessions import TimelineSessions
        self.timeline_sessions = TimelineSessions(self)
        self.compounds = SimpleNamespace(stack=[], root=lambda: self.project)
        self.queued = []
        self.delivery = SimpleNamespace(queue_timelines=lambda ids: (self.queued.extend(ids) or [i for i in ids], []),
                                        name=SimpleNamespace(isModified=lambda: True), timeline_changed=lambda: None)

    def model_changed(self):
        self.changes += 1


class ManagerWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from kinetic_cut import timeline_manager
        self.tm = timeline_manager
        self.p = project(); self.w = Window(self.p); self.ids = [r['id'] for r in self.p.timeline_choices()]
        self.dialog = timeline_manager.TimelineManagerDialog(self.w)

    def tearDown(self):
        self.dialog.close(); self.dialog.deleteLater(); self.w.deleteLater(); self.app.processEvents()

    def test_gallery_and_list_show_every_timeline_in_order(self):
        self.assertEqual([t.row['id'] for t in self.dialog.tiles], self.ids)
        self.assertIn('3 timelines in Clips', self.dialog.subtitle.text())
        self.assertTrue(self.dialog.tiles[0].row['active'])
        self.dialog.set_view('list')
        self.assertEqual([t.view for t in self.dialog.tiles], ['list'] * 3)

    def test_drop_swaps_places_and_marks_the_project_changed(self):
        self.dialog.swap(self.ids[0], self.ids[1])
        self.assertEqual([t.row['id'] for t in self.dialog.tiles], [self.ids[1], self.ids[0], self.ids[2]])
        self.assertEqual(self.w.changes, 1)

    def test_swap_and_rename_keep_the_same_tiles_and_scroll_position(self):
        from kinetic_cut.model import TimelineItem
        for index in range(14):
            self.p.create_timeline(f'Extra {index}')
        self.p.switch_timeline(self.ids[0])
        self.dialog.set_view('list'); self.dialog.resize(700, 420); self.dialog.show(); self.app.processEvents()
        bar = self.dialog.area.verticalScrollBar(); self.assertGreater(bar.maximum(), 0)
        bar.setValue(bar.maximum() // 2); position = bar.value(); tiles = set(map(id, self.dialog.tiles))
        order = [t.row['id'] for t in self.dialog.tiles]
        self.dialog.swap(order[5], order[9]); self.app.processEvents()
        self.assertEqual(bar.value(), position)
        self.assertEqual(set(map(id, self.dialog.tiles)), tiles)  # moved, not rebuilt
        self.assertEqual(self.dialog.tiles[5].row['id'], order[9]); self.assertEqual(self.dialog.tiles[5].number.text(), '6')
        tile = self.dialog.tiles[7]; tile.start_rename(); tile.editor.setText('Renamed'); tile.finish_rename(); self.app.processEvents()
        self.assertEqual(bar.value(), position); self.assertEqual(tile.name.text(), 'Renamed')
        self.assertEqual(set(map(id, self.dialog.tiles)), tiles)

    def test_gallery_fills_the_window_width_on_first_open(self):
        for index in range(8):
            self.p.create_timeline(f'More {index}')
        self.p.switch_timeline(self.ids[0])
        dialog = self.tm.open_manager(self.w); dialog.resize(1200, 640); self.app.processEvents(); self.app.processEvents()
        self.assertEqual(dialog.columns, dialog.fit_columns())
        self.assertGreaterEqual(dialog.columns, 6)
        dialog.resize(700, 640); self.app.processEvents(); self.app.processEvents()
        self.assertEqual(dialog.columns, dialog.fit_columns()); self.assertLess(dialog.columns, 6)
        dialog.close()

    def test_rename_in_place(self):
        tile = self.dialog.tiles[1]; tile.start_rename()
        tile.editor.setText('Clutch Moment'); tile.finish_rename()
        self.assertEqual(self.p.timeline_choices()[1]['name'], 'Clutch Moment')
        self.dialog.tiles[2].start_rename(); self.dialog.tiles[2].editor.setText('clutch moment'); self.dialog.tiles[2].finish_rename()
        self.assertTrue(self.dialog.notice_holder.isVisibleTo(self.dialog))
        self.assertIn('already exists', self.dialog.notice_text.text())

    def test_select_mode_deletes_closed_timelines_and_keeps_the_open_one(self):
        self.dialog.toggle_select(); self.dialog.select_all()
        self.assertEqual(self.dialog.delete_button.text(), 'Delete (3)')
        self.w.timeline_sessions.banks[self.ids[1]] = {'history': []}
        with patch.object(self.tm.QMessageBox, 'question', return_value=QMessageBox.Yes) as asked:
            self.dialog.delete(list(self.dialog.selected))
        self.assertIn('open timeline is kept', asked.call_args.args[2])
        self.assertEqual([r['id'] for r in self.p.timeline_choices()], [self.ids[0]])
        self.assertNotIn(self.ids[1], self.w.timeline_sessions.banks)
        self.dialog.delete([self.ids[0]])
        self.assertIn('can’t be deleted', self.dialog.notice_text.text())

    def test_add_selected_to_render_queue_in_list_order(self):
        self.dialog.toggle_select(); self.dialog.toggle(self.ids[2]); self.dialog.toggle(self.ids[0])
        self.assertEqual(self.dialog.queue_button.text(), 'Add 2 to Render Queue')
        self.dialog.queue(list(self.dialog.selected))
        self.assertEqual(self.w.queued, [self.ids[0], self.ids[2]])
        self.assertIn('Added 2 timelines to the render queue', self.dialog.notice_text.text())
        self.assertFalse(self.dialog.selecting)

    def test_pictures_show_the_edited_frame_and_change_with_it(self):
        with tempfile.TemporaryDirectory() as folder:
            still = Path(folder) / 'red.png'; image = QImage(64, 64, QImage.Format_RGB32); image.fill(QColor('#ff0000')); image.save(str(still))
            p = Project(); p.settings.width, p.settings.height = 1080, 1920
            p.media = [MediaItem(id='m', path=str(still), kind='image', name='red', width=64, height=64)]
            item = TimelineItem(id='i', media_id='m', track='video_1', start=1, duration=5); p.timeline = [item]
            item.transform.x = .5; item.transform.y = .25; item.transform.scale = .5
            scene = pt.first_frame(p, p.active_timeline_id); target = Path(folder) / 'out.jpg'
            self.assertTrue(self.tm.render_scene(scene, target))
            drawn = QImage(str(target)); self.assertEqual((drawn.width(), drawn.height()), (270, 480))  # the timeline's own shape
            self.assertGreater(drawn.pixelColor(135, 120).red(), 200)  # placed where the edit puts it
            self.assertLess(drawn.pixelColor(135, 440).red(), 30)
            before = self.tm.scene_target(scene); item.transform.y = .75
            self.assertNotEqual(self.tm.scene_target(pt.first_frame(p, p.active_timeline_id)), before)
            loader = self.tm.FrameLoader()
            with patch.dict(os.environ, {'KINETIC_CUT_SILENT': '1'}):
                self.assertEqual(loader.picture(scene), (str(before), ''))
            self.assertEqual(loader.pending, set()); self.assertEqual(loader.picture(None), ('', ''))


class DeliveryQueueTests(unittest.TestCase):
    def page(self, p, folder):
        from kinetic_cut.workspace import DeliveryPage
        page = SimpleNamespace(jobs=[], window=SimpleNamespace(project=p, flush_text_edit=lambda: None, compounds=SimpleNamespace(root=lambda: p)),
                               location=SimpleNamespace(text=lambda: folder), resolution=SimpleNamespace(currentData=lambda: None, currentIndex=lambda: 0),
                               fps=SimpleNamespace(currentText=lambda: '30'), preset=lambda: 'preset', hardware=SimpleNamespace(currentText=lambda: 'GPU'),
                               burn=SimpleNamespace(isChecked=lambda: False), audio=SimpleNamespace(isChecked=lambda: True), refresh=lambda: None)
        for name in ('timeline_project', 'output_project', 'bind_job', 'queue_timelines'):
            setattr(page, name, getattr(DeliveryPage, name).__get__(page))
        return page

    def test_each_timeline_becomes_its_own_job_without_switching(self):
        p = project(); ids = [r['id'] for r in p.timeline_choices()]
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'Second.mp4').write_bytes(b'existing render')
            page = self.page(p, folder)
            added, empty = page.queue_timelines(ids)
            self.assertEqual((added, empty), (['Main', 'Second'], ['Third']))
            self.assertEqual([Path(j['output']).name for j in page.jobs], ['Main.mp4', 'Second (2).mp4'])
            self.assertEqual([j['timeline_id'] for j in page.jobs], ids[:2])
            self.assertEqual([i.id for i in page.jobs[1]['project'].timeline], ['s'])
            self.assertEqual(p.active_timeline_id, ids[0])  # nothing was switched
            page.queue_timelines(ids[:1])
            self.assertEqual(Path(page.jobs[-1]['output']).name, 'Main (2).mp4')


class PostQueueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_render_and_post_with_several_jobs_opens_the_post_queue(self):
        from kinetic_cut.workspace import DeliveryPage
        opened = []
        page = SimpleNamespace(running=False, jobs=[dict(state='Queued', output='a.mp4'), dict(state='Queued', output='b.mp4')],
                               window=SimpleNamespace(socials=object()), render_all=lambda: opened.append('render'),
                               open_post_queue=lambda jobs: opened.append([j['output'] for j in jobs]))
        DeliveryPage.render_and_post(page)
        self.assertEqual(opened, [['a.mp4', 'b.mp4'], 'render'])
        self.assertTrue(all(j['post_after'] for j in page.jobs))

    def test_render_and_post_needs_a_queued_job_and_clear_list_keeps_the_rendering_one(self):
        from kinetic_cut.workspace import DeliveryPage
        calls = []
        page = SimpleNamespace(running=False, jobs=[dict(state='Complete', output='a.mp4')], window=SimpleNamespace(socials=object()),
                               render_all=lambda: calls.append('render'), add_job=lambda: calls.append('add'))
        DeliveryPage.render_and_post(page)
        self.assertEqual(calls, [])  # completed items only: nothing to render or post
        removed = []
        page = SimpleNamespace(window=None, refresh=lambda: calls.append('refresh'), remove_completed_record=removed.append,
                               jobs=[dict(state='Complete'), dict(state='Rendering'), dict(state='Queued'), dict(state='Failed')])
        with patch('kinetic_cut.workspace.QMessageBox.question', return_value=QMessageBox.Yes) as asked:
            DeliveryPage.clear_queue(page)
        self.assertIn('Remove 3 items', asked.call_args.args[2])
        self.assertEqual([j['state'] for j in page.jobs], ['Rendering']); self.assertEqual(len(removed), 3)

    def test_post_queue_posts_each_rendered_clip_on_its_own(self):
        from kinetic_cut import social_ui
        window = QMainWindow(); window.settings = {}
        published = []

        class Controller:
            w = window
            def open_publish(self, video, info):
                dialog = SimpleNamespace(outcome=SimpleNamespace(connect=lambda f: published.append((video, f))))
                return dialog
        delivery = SimpleNamespace(open_job_location=lambda job: None)
        queue = social_ui.PostQueueDialog(Controller(), delivery)
        jobs = [dict(state='Complete', output='C:/x/one.mp4'), dict(state='Rendering', output='C:/x/two.mp4'),
                dict(state='Complete', output='C:/x/three.mp4')]
        queue.add_jobs(jobs); queue.add_jobs(jobs[:1])
        self.assertEqual(len(queue.jobs), 3)
        self.assertEqual(queue.subtitle.text(), '2 of 3 rendered • 0 posted or scheduled')
        self.assertEqual(queue.next_button.text(), 'Post Next (2)')
        queue.post_next(); published[0][1]('posted', 'Posted to 2 of 2 accounts')
        self.assertEqual(published[0][0], 'C:/x/one.mp4')
        self.assertEqual(jobs[0]['social_post'], ('posted', 'Posted to 2 of 2 accounts'))
        queue.post_next(); self.assertEqual(published[1][0], 'C:/x/three.mp4')
        queue.post(jobs[1]); self.assertEqual(len(published), 2)  # not rendered yet
        self.assertEqual(social_ui.PostQueueDialog.status(jobs[1]), ('Rendering…', 'accent'))
        queue.deleteLater(); window.deleteLater()


if __name__ == '__main__':
    unittest.main()
