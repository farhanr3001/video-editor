"""Find Anything: phrases across captions and timelines, clips, tools, effects and times."""
import unittest
from dataclasses import asdict
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from kinetic_cut import quick_find as qf
from kinetic_cut.model import Caption, MediaItem, Project, TimelineItem


def say(id, start, text): return Caption(id, start, start + .4 * len(text.split()), text)


def project():
    p = Project(); p.media = [MediaItem('v', 'C:/qf/talk.mp4', 'video', 'Rooftop talk.mp4', 100., 1920, 1080, 60., True)]; p.timeline_name = 'Main'
    p.timeline = [TimelineItem('x', 'v', 'video_1', 0., 20.), TimelineItem('y', 'v', 'video_1', 20., 20., in_point=20.)]
    p.captions = [say('c1', 1., 'What do'), say('c2', 2., 'you MEAN, robot?'), say('c3', 9., "It's a robot")]
    p.create_timeline('Second cut'); p.timeline = [TimelineItem('z', 'v', 'video_1', 0., 30.)]; p.captions = [say('d1', 12., 'the robot won')]
    p.switch_timeline(p.timeline_choices()[0]['id']); return p


class SearchTests(unittest.TestCase):
    def test_a_phrase_is_found_across_captions_and_timelines(self):
        lines = qf.index(project()); self.assertEqual([l.name for l in lines], ['Main', 'Second cut'])
        (line, first, last), = qf.said(lines, 'do you mean'); self.assertEqual((line.words[first][:2], last - first), ((1.4, 'c1'), 2))
        self.assertEqual([(l.name, l.words[a][1]) for l, a, _ in qf.said(lines, 'ROBOT')], [('Main', 'c2'), ('Main', 'c3'), ('Second cut', 'd1')])
        self.assertEqual(len(qf.said(lines, 'rob')), 3); self.assertEqual(qf.said(lines, 'obot'), []); self.assertEqual(qf.said(lines, 'r'), []); self.assertEqual(len(qf.said(lines, 'it’s a')), 1)
        text, ((a, b),) = qf.quote(line, first, last, 0, 1); self.assertEqual((text, text[a:b]), ('… do you MEAN, robot? …', 'do you MEAN,'))

    def test_names_match_by_the_start_of_words(self):
        self.assertGreater(qf.match('remove', 'Remove Silence')[0], qf.match('silence', 'Remove Silence')[0]); self.assertEqual(qf.match('sil rem', 'Remove Silence')[1], ((7, 10), (0, 3)))
        self.assertEqual(qf.match('ilence', 'Remove Silence')[0], 0); self.assertTrue(qf.match('dead', 'Remove Silence', 'dead space')[0]); self.assertEqual(qf.match('dead zoom', 'Remove Silence', 'dead space')[0], 0)

    def test_times(self): self.assertEqual([qf.seconds(t) for t in ('1:24', '01:02:03', '90s', '12', 'a 1:24')], [84., 3723., 90., None, None])


class BoxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from kinetic_cut.ui import MainWindow
        self.w = MainWindow(); self.w.autosave_timer.stop(); self.w.set_project(project()); self.w.show(); self.addCleanup(self.w.close)

    def rows(self, box): return [box.list.item(i).data(Qt.UserRole) for i in range(box.list.count()) if box.list.item(i).data(Qt.UserRole)]
    def open(self, text): box = self.w.open_find(); QTest.keyClicks(box.input, text); return box

    def test_enter_goes_to_the_word(self):
        box = self.open('a robot'); QTest.keyClick(box.input, Qt.Key_Return); self.assertAlmostEqual(self.w.project.playhead, 9.4, places=2); self.assertEqual(self.w.timeline.selected_caption, 'c3')

    def test_a_word_in_another_timeline_opens_it(self):
        box = self.open('robot won'); QTest.keyClick(box.input, Qt.Key_Return); self.assertEqual(self.w.project.timeline_name, 'Second cut'); self.assertAlmostEqual(self.w.project.playhead, 12.4, places=2); self.assertEqual(self.w.timeline.selected_caption, 'd1')

    def test_arrows_skip_headings_and_clips_are_grouped(self):
        box = self.open('rooftop'); rows = self.rows(box); self.assertEqual([(r.kind, r.note) for r in rows], [(qf.MEDIA, 'In this project'), (qf.CLIPS, 'This timeline · used 2 times'), (qf.CLIPS, 'Second cut')])
        at = []
        for _ in rows: QTest.keyClick(box.input, Qt.Key_Down); at.append(box.list.currentRow())
        self.assertEqual(at, [3, 4, 1]); box.close()

    def bins(self):
        panel = self.w.media_panel; sound = lambda i, name: dict(folder='Master/Memes', media=asdict(MediaItem(i, f'C:/qf/{name}', 'audio', name, 2., has_audio=True)))
        quiet = patch.object(panel.power, 'save'); quiet.start(); self.addCleanup(quiet.stop)
        panel.power.data = {'folders': ['Master', 'Master/Memes', 'Master/Music'], 'media': [sound('s1', 'VineBoom_2.mp3'), sound('s2', 'bruh.mp3'), dict(folder='Master', media=asdict(MediaItem('s3', 'C:/qf/boom box.png', 'image', 'boom box.png')))]}; panel.rebuild_tree(); return panel

    def test_power_bin_items_are_found_and_shown_in_their_folder(self):
        panel = self.bins(); before = self.w.project.to_dict(); panel.search.setText('old search'); self.w.left_panels.select('Effects')
        box = self.open('boom'); self.assertEqual([(r.kind, r.title, r.note) for r in self.rows(box) if r.kind == qf.BINS], [(qf.BINS, 'boom box.png', 'Master'), (qf.BINS, 'VineBoom_2.mp3', 'Memes')]); box.close()
        box = self.open('vineboom'); QTest.keyClick(box.input, Qt.Key_Return)
        self.assertEqual((self.w.left_panels.active, panel.folder, panel.source_tabs.currentIndex(), panel.search.text()), ('Media', 'Master/Memes', 1, '')); self.assertEqual([i.data(Qt.UserRole) for i in panel.grid.selectedItems()], ['s1']); self.assertEqual(panel.tree.currentItem().text(0), 'Memes'); self.assertEqual(self.w.project.to_dict(), before)

    def test_a_folder_name_finds_the_folder_and_what_is_in_it(self):
        panel = self.bins(); box = self.open('memes'); self.assertEqual([r.title for r in self.rows(box) if r.kind == qf.BINS], ['Memes', 'VineBoom_2.mp3', 'bruh.mp3']); QTest.keyClick(box.input, Qt.Key_Return); self.assertEqual(panel.folder, 'Master/Memes')

    def test_media_pool_items_are_shown_in_the_pool_used_or_not(self):
        box = self.open('rooftop'); QTest.keyClick(box.input, Qt.Key_Return); self.assertEqual([i.data(Qt.UserRole) for i in self.w.media_panel.grid.selectedItems()], ['v'])
       
        self.bins(); self.w.project.media.append(MediaItem('n', 'C:/qf/spare.mp4', 'video', 'spare angle.mp4', 9.)); box = self.open('spare'); self.assertEqual([r.kind for r in self.rows(box)], [qf.MEDIA]); QTest.keyClick(box.input, Qt.Key_Return)
        panel = self.w.media_panel; self.assertEqual((panel.folder, [i.data(Qt.UserRole) for i in panel.grid.selectedItems()]), ('project', ['n']))

    def test_tools_come_from_the_menus_and_run(self):
        box = self.w.open_find(); names = {r.title for r in box.tools}; self.assertTrue({'Undo', 'Save project', 'Generate captions', 'Remove Silence', 'Export', 'Final Check', 'Settings', 'Socials Linking', 'Timelines window'} <= names, names); self.assertNotIn('Find Anything', names)
        for alias in qf.ALIASES: self.assertIn(alias, names)
        for name in qf.START: self.assertIn(name, names)
        box.close()

    def test_nothing_found_is_ever_run(self):
        """Choose every single tool and effect: the project stays as it was and no window opens."""
        from kinetic_cut.effects_library import ALL_NAMES
        w = self.w; QTest.qWait(100); w.timeline.select_ids({'x'}, 'x'); before, undo = w.project.to_dict(), w._history_index; windows = {x for x in QApplication.topLevelWidgets() if x.isVisible()}
        with patch.object(w, 'apply_effect') as effect, patch.object(w, 'apply_transition') as transition:
            for tool in w.open_find().tools: tool.run(); self.app.processEvents(); [m.close() for m in QApplication.topLevelWidgets() if isinstance(m, QMenu)]
            box = w.quick_find; [box.effect(name) or self.assertEqual(w.effects_panel.list.currentItem().text(), name) for name in ALL_NAMES]; box.close()
        effect.assert_not_called(); transition.assert_not_called(); after = w.project.to_dict(); self.assertEqual({k for k in before if before[k] != after[k]}, set()); self.assertEqual(w._history_index, undo)
        self.assertEqual([x.windowTitle() for x in QApplication.topLevelWidgets() if x.isVisible() and x not in windows and not isinstance(x, QMenu)], [])

    def test_an_effect_is_shown_in_the_effects_panel(self):
        panel = self.w.effects_panel; self.w.left_panels.select('Media'); panel.search.setText('zoom'); box = self.open('gaus'); QTest.keyClick(box.input, Qt.Key_Return); QTest.qWait(150); item = panel.list.currentItem()
        self.assertEqual((self.w.left_panels.active, panel.category(), panel.search.text(), item.text()), ('Effects', 'Open FX / Blur', '', 'Gaussian Blur')); self.assertTrue(panel.list.viewport().rect().intersects(panel.list.visualItemRect(item)))

    def test_a_tool_is_shown_in_its_menu_or_by_a_ring_round_its_button(self):
        box = self.open('final check'); QTest.keyClick(box.input, Qt.Key_Return); QTest.qWait(200); menu = QApplication.activePopupWidget(); self.assertEqual(menu.activeAction().text(), 'Final Check…'); menu.close(); self.assertFalse(getattr(self.w.final_check, 'dialog', None) and self.w.final_check.dialog.isVisible())
        box = self.open('download media'); QTest.keyClick(box.input, Qt.Key_Return); ring = self.w.findChild(QWidget, 'findRing'); button = next(b for b in self.w.edit_actions if b.accessibleName() == 'Download Media'); self.assertTrue(ring.geometry().contains(button.mapTo(self.w, button.rect().center())))

    def test_from_deliver_it_returns_to_edit(self):
        from kinetic_cut.workspace import set_page
        set_page(self.w, 1); self.assertTrue(self.w.shortcut_actions['find'].isEnabled()); box = self.open('0:15'); QTest.keyClick(box.input, Qt.Key_Return); self.assertEqual((self.w.current_page, self.w.project.playhead), (0, 15.))

    def test_many_hits_can_all_be_shown(self):
        self.w.project.captions = [say(f'k{n}', n, 'robot') for n in range(30)]; box = self.open('robot'); shown = [r.title for r in self.rows(box) if r.kind == qf.SAID]; self.assertEqual((len(shown), shown[-1]), (8, 'Show all 31')); box.choose(next(box.list.item(i) for i in range(box.list.count()) if box.list.item(i).text() == 'Show all 31')); self.assertEqual(sum(r.kind == qf.SAID for r in self.rows(box)), 31); self.assertTrue(box.isVisible()); box.close()

    def test_nothing_found_and_every_theme(self):
        for theme in ('final_cut_obsidian', 'ableton_gray', 'default'):
            self.w.apply_theme(theme, save=False); box = self.open('robot'); self.assertFalse(box.grab().isNull()); QTest.keyClicks(box.input, 'qqq'); self.assertTrue(box.empty.isVisible()); QTest.keyClick(box.input, Qt.Key_Return); QTest.keyClick(box, Qt.Key_Escape); self.assertFalse(box.isVisible())


if __name__ == '__main__': unittest.main()
