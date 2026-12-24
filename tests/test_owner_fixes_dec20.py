"""Fixes of 20 December 2026: drops overwrite, each text keeps its words when recased,
Master searches every Power Bin folder, Recently used can be emptied, the needed engine is kept."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('KINETIC_CUT_HOME', tempfile.mkdtemp(prefix='kc-dec20-'))

from PySide6.QtCore import QEvent, Qt, QThreadPool
from PySide6.QtWidgets import QApplication

from kinetic_cut.media_insert import commit, plan
from kinetic_cut.model import Caption, MediaItem, Project, TimelineItem
from kinetic_cut.transitions import Transition


def video(identifier='new', seconds=4.):
    return MediaItem(identifier, f'C:/fixtures/{identifier}.mp4', 'video', identifier + '.mp4', seconds, 1920, 1080, 60., False)


def picture():
    return MediaItem('pic', 'C:/fixtures/pic.png', 'image', 'pic.png', 0., 800, 600, 0., False)


def sound(seconds=4.):
    return MediaItem('snd', 'C:/fixtures/snd.mp3', 'audio', 'snd.mp3', seconds, 0, 0, 0., True)


def spans(project, track):
    return sorted((round(i.start, 3), round(i.start + i.duration, 3), i.media_id, round(i.in_point, 3)) for i in project.timeline if i.track == track)


class DropsOverwrite(unittest.TestCase):
    def project(self):
        project = Project(); project.media = [video('old', 10.)]
        self.lane = project.video_tracks[-1]
        project.timeline = [TimelineItem('a', 'old', self.lane, 0., 10.), TimelineItem('s', 'old', 'audio_1', 0., 10.)]
        return project

    def test_a_video_dropped_in_the_middle_cuts_and_clears_what_was_there(self):
        project = self.project()
        stage, ids, _ = plan(project, [video()], self.lane, 3.)
        self.assertEqual(spans(stage, self.lane), [(0., 3., 'old', 0.), (3., 7., 'new', 0.), (7., 10., 'old', 7.)])
        self.assertEqual(spans(project, self.lane), [(0., 10., 'old', 0.)])            # Nothing changes until it is committed.
        commit(project, stage)
        self.assertEqual(spans(project, self.lane), [(0., 3., 'old', 0.), (3., 7., 'new', 0.), (7., 10., 'old', 7.)])

    def test_a_picture_and_a_sound_overwrite_their_own_lanes_only(self):
        project = self.project()
        stage, _, _ = plan(project, [picture()], self.lane, 8.)
        self.assertEqual(spans(stage, self.lane), [(0., 8., 'old', 0.), (8., 13., 'pic', 0.)])
        self.assertEqual(spans(stage, 'audio_1'), [(0., 10., 'old', 0.)])
        stage, _, _ = plan(project, [sound()], 'audio_1', 2.)
        self.assertEqual(spans(stage, 'audio_1'), [(0., 2., 'old', 0.), (2., 6., 'snd', 0.), (6., 10., 'old', 6.)])
        self.assertEqual(spans(stage, self.lane), [(0., 10., 'old', 0.)])

    def test_nothing_overlaps_after_any_drop(self):
        for start in (0., .5, 3., 9.5, 10., 14.):
            for asset in (video(), picture(), video('long', 30.)):
                project = self.project(); project.timeline.append(TimelineItem('b', 'old', self.lane, 10., 5., in_point=2.))
                stage, _, _ = plan(project, [asset], self.lane, start)
                for track in set(i.track for i in stage.timeline):
                    rows = sorted((i.start, i.start + i.duration) for i in stage.timeline if i.track == track)
                    for (_, end), (begin, _) in zip(rows, rows[1:]):
                        self.assertLessEqual(end, begin + 1e-6, (start, asset.id, track, rows))

    def test_a_transition_under_the_drop_goes_and_the_project_keeps_its_own(self):
        project = self.project()
        project.timeline = [TimelineItem('a', 'old', self.lane, 0., 5.), TimelineItem('b', 'old', self.lane, 5., 5., in_point=5.)]
        joined = Transition('t', 'Cross Dissolve', track=self.lane, start=4.5, duration=1., left_item_id='a', right_item_id='b')
        project.transitions = [joined]
        stage, _, _ = plan(project, [video()], self.lane, 3.)
        self.assertEqual((joined.left_item_id, joined.right_item_id, joined.start), ('a', 'b', 4.5))
        self.assertEqual(len(project.transitions), 1)
        self.assertFalse([t for t in stage.transitions if t.start < 7. and t.end > 3.])


class Windowed(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.directory = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup); self.addCleanup(self.close_all)

    def close_all(self):
        QThreadPool.globalInstance().waitForDone(5000); self.app.processEvents()
        for widget in self.app.topLevelWidgets(): widget.close(); widget.deleteLater()
        self.app.sendPostedEvents(None, QEvent.DeferredDelete); self.app.processEvents()

    def window(self):
        from kinetic_cut.ui import MainWindow
        window = MainWindow(); window.autosave_timer.stop(); window.resize(1680, 1000); window.show(); self.app.processEvents()
        return window


class Capitalise(Windowed):
    def test_several_titles_keep_their_own_words(self):
        w = self.window(); lane = w.project.video_tracks[-1]
        w.project.timeline = [TimelineItem('one', '', lane, 0., 2., role='title', title_text='First line'),
                              TimelineItem('two', '', lane, 2., 2., role='title', title_text='second'),
                              TimelineItem('three', '', lane, 4., 2., role='title', title_text='Untouched')]
        w.model_changed(); w.timeline.selected_ids = {'one', 'two'}; w.inspector.select('one'); self.app.processEvents()
        w.inspector.title_text.toggle_case()
        self.assertEqual([i.title_text for i in w.project.timeline], ['FIRST LINE', 'SECOND', 'Untouched'])
        self.assertEqual(w.inspector.title_text.toPlainText(), 'FIRST LINE')
        w.inspector.title_text.toggle_case()                                           # All capitals already: back to small letters.
        self.assertEqual([i.title_text for i in w.project.timeline], ['first line', 'second', 'Untouched'])

    def test_several_captions_keep_their_own_words_and_word_timing(self):
        w = self.window()
        w.project.captions = [Caption('c1', 0., 1., 'hello there'), Caption('c2', 1., 2., 'general kenobi'), Caption('c3', 2., 3., 'Left alone')]
        w.model_changed(); w.timeline.selected_caption_ids = {'c1', 'c2'}; w.inspector.select_caption('c1'); self.app.processEvents()
        w.inspector.caption_text.toggle_case()
        self.assertEqual([c.text for c in w.project.captions], ['HELLO THERE', 'GENERAL KENOBI', 'Left alone'])

    def test_one_text_still_changes_through_the_box(self):
        w = self.window(); lane = w.project.video_tracks[-1]
        w.project.timeline = [TimelineItem('one', '', lane, 0., 2., role='title', title_text='Only me')]
        w.model_changed(); w.timeline.selected_ids = {'one'}; w.inspector.select('one'); self.app.processEvents()
        w.inspector.title_text.toggle_case()
        self.assertEqual(w.project.timeline[0].title_text, 'ONLY ME')


class PowerBinSearch(Windowed):
    def names(self, panel):
        return sorted((panel.grid.item(n).text(), panel.grid.item(n).data(Qt.UserRole + 1) or 'media') for n in range(panel.grid.count()))

    def test_master_looks_in_every_folder_and_a_folder_only_in_itself(self):
        from kinetic_cut.workspace import PowerBins
        w = self.window(); panel = w.media_panel; panel.power = PowerBins(self.directory / 'bins.json')
        panel.power.add_folder('Master/Logos'); panel.power.add_folder('Master/Logos/Kick'); panel.power.add_folder('Master/Sounds')
        def asset(identifier, name): return MediaItem(identifier, str(self.directory / (identifier + '.png')), 'image', name, 5, 400, 200)
        panel.power.add(asset('top', 'kick intro'), 'Master'); panel.power.add(asset('deep', 'Kick logo green'), 'Master/Logos/Kick')
        panel.power.add(asset('other', 'bonk'), 'Master/Sounds'); panel.power.add(asset('logo', 'kick banner'), 'Master/Logos')
        panel.folder = 'Master'; panel.search.setText(''); panel.refresh()
        self.assertEqual([n for n, kind in self.names(panel) if kind == 'media'], ['kick intro'])                  # No search: only Master's own.
        panel.search.setText('KICK'); panel.refresh()
        found = self.names(panel)
        self.assertEqual([n for n, kind in found if kind == 'media'], ['Kick logo green', 'kick banner', 'kick intro'])
        self.assertIn(('Kick', 'folder'), found)
        self.assertEqual(panel.entry_folder('deep'), 'Master/Logos/Kick'); self.assertEqual(panel.entry_folder('top'), 'Master')
        deep = next(panel.grid.item(n) for n in range(panel.grid.count()) if panel.grid.item(n).text() == 'Kick logo green')
        self.assertIn('Master/Logos/Kick', deep.toolTip())
        panel.folder = 'Master/Logos'; panel.refresh()
        self.assertEqual([n for n, kind in self.names(panel) if kind == 'media'], ['kick banner'])                 # Inside a folder: that folder only.
        panel.folder = 'Master/Sounds'; panel.refresh()
        self.assertEqual([n for n, kind in self.names(panel) if kind == 'media'], [])

    def test_renaming_a_found_item_changes_it_in_its_own_folder(self):
        from kinetic_cut.workspace import PowerBins
        w = self.window(); panel = w.media_panel; panel.power = PowerBins(self.directory / 'bins.json'); panel.power.add_folder('Master/Logos')
        panel.power.add(MediaItem('deep', str(self.directory / 'deep.png'), 'image', 'kick logo', 5, 400, 200), 'Master/Logos')
        panel.folder = 'Master'; panel.search.setText('kick'); panel.refresh()
        with patch('kinetic_cut.workspace.QInputDialog.getText', return_value=('kick logo v2', True)): panel.rename_media(panel.grid.item(0))
        saved = PowerBins(self.directory / 'bins.json').data['media']
        self.assertEqual([(e['folder'], e['media']['name']) for e in saved], [('Master/Logos', 'kick logo v2')])


class RecentlyUsed(Windowed):
    def browser(self):
        import copy
        from PySide6.QtWidgets import QWidget
        from kinetic_cut.config import DEFAULT_SETTINGS
        from kinetic_cut.effects_browser import EffectsBrowser
        from kinetic_cut.workspace import EffectList
        owner = QWidget(); owner.settings = copy.deepcopy(DEFAULT_SETTINGS); owner.project = Project()
        browser = EffectsBrowser(owner, EffectList); browser.resize(460, 610); browser.show(); self.app.processEvents()
        self.owner = owner
        return browser

    def shown(self, browser):
        from kinetic_cut.effects_browser import NAME
        return [browser.list.item(n).data(NAME) for n in range(browser.list.count()) if browser.list.item(n).data(NAME)]

    def test_clear_button_and_single_removal(self):
        from kinetic_cut import effects_library as L
        from kinetic_cut.config import load_settings
        browser = self.browser()
        for name in ('Punch Zoom', 'Gaussian Blur', 'Attach Image'): browser.remember_used(name)
        browser.categories.setCurrentItem(browser.categories.findItems(L.RECENT, Qt.MatchExactly)[0]); self.app.processEvents()
        self.assertEqual(self.shown(browser), ['Attach Image', 'Gaussian Blur', 'Punch Zoom'])
        self.assertTrue(browser.clear_recent_button.isVisible())
        browser.forget_used('Gaussian Blur')
        self.assertEqual(self.shown(browser), ['Attach Image', 'Punch Zoom'])
        self.assertEqual(load_settings()['effects_recent'], ['Attach Image', 'Punch Zoom'])
        browser.clear_recent_button.click(); self.app.processEvents()
        self.assertEqual(self.shown(browser), []); self.assertEqual(load_settings()['effects_recent'], [])
        self.assertFalse(browser.clear_recent_button.isVisible())
        browser.categories.setCurrentRow(0); self.app.processEvents()
        self.assertFalse(browser.clear_recent_button.isVisible())                          # Only shown inside Recently used.

    def right_click(self, browser, name):
        """A real right-click on the tile, delivered the way Windows delivers it; picks the menu's first entry."""
        from PySide6.QtGui import QContextMenuEvent
        from PySide6.QtWidgets import QMenu
        from kinetic_cut.effects_browser import NAME
        item = next(browser.list.item(n) for n in range(browser.list.count()) if browser.list.item(n).data(NAME) == name)
        point = browser.list.visualItemRect(item).center(); offered = []
        def choose(menu, where):
            offered.extend(a.text() for a in menu.actions()); menu.actions()[0].trigger()
        with patch.object(browser, 'show_menu', choose):
            QApplication.sendEvent(browser.list.viewport(), QContextMenuEvent(QContextMenuEvent.Mouse, point, browser.list.viewport().mapToGlobal(point)))
            self.app.processEvents()
        return offered

    def test_right_click_removes_one_effect_from_recently_used(self):
        # Owner, 20 December 2026: "there is no remove from recently use right click". The menu was wired to the
        # list's viewport, which never receives the request, and the earlier test called the handler directly.
        from kinetic_cut import effects_library as L
        from kinetic_cut.config import load_settings
        browser = self.browser()
        for name in ('Punch Zoom', 'Gaussian Blur', 'Attach Image'): browser.remember_used(name)
        browser.categories.setCurrentItem(browser.categories.findItems(L.RECENT, Qt.MatchExactly)[0]); self.app.processEvents()
        offered = self.right_click(browser, 'Gaussian Blur')
        self.assertEqual(offered, ['Remove from Recently used', 'Clear Recently used'])
        self.assertEqual(self.shown(browser), ['Attach Image', 'Punch Zoom'])
        self.assertEqual(load_settings()['effects_recent'], ['Attach Image', 'Punch Zoom'])
        browser.categories.setCurrentRow(0); self.app.processEvents()          # Another category: no such menu.
        from kinetic_cut.visual_fx import VISUAL_FX_SUBSECTIONS
        zooms = VISUAL_FX_SUBSECTIONS['Zooms']; other = next(name for name in self.shown(browser) if name not in zooms)
        self.assertEqual(self.right_click(browser, other), [])
        zoom = next(name for name in self.shown(browser) if name in zooms); added = []; browser.window.add_title_object = added.append
        self.assertEqual(self.right_click(browser, zoom), ['Add as its own layer']); self.assertEqual(added, [zoom])      # Only a zoom can be its own layer.

    def test_attach_image_counts_as_used(self):
        from PIL import Image
        from kinetic_cut import attached_image_ui
        w = self.window(); path = self.directory / 'logo.png'; Image.new('RGBA', (40, 20), (0, 255, 0, 255)).save(path)
        w.project.media = [video('old', 10.)]; lane = w.project.video_tracks[-1]
        w.project.timeline = [TimelineItem('a', 'old', lane, 0., 10.)]; w.model_changed(); w.timeline.selected_ids = {'a'}
        with patch('kinetic_cut.attached_image_ui.QFileDialog.getOpenFileName', return_value=(str(path), '')):
            attached_image_ui.apply(w, 'a')
        self.assertTrue(any(e.get('name') == attached_image_ui.NAME for e in w.project.timeline[0].effects))
        self.assertEqual(w.effects_panel.recent[0], attached_image_ui.NAME)


class NeededEngine(unittest.TestCase):
    def test_a_working_graphics_engine_is_kept_and_a_broken_one_can_go(self):
        from kinetic_cut.cache_manager import kept
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertFalse(kept('graphics', root))                                        # Half-downloaded: may be cleared.
            (root / 'python.exe').write_bytes(b''); (root / 'ready.json').write_text(json.dumps(dict(version=2, acceleration='CUDA')))
            self.assertTrue(kept('graphics', root))
            self.assertFalse(kept('vocals', root))


if __name__ == '__main__':
    unittest.main()
