"""Final Check: every check finds its mistake and stays quiet on good edits, and every fix can be undone."""
import copy
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel

from kinetic_cut import final_check as fc
from kinetic_cut.model import Caption, MediaItem, Project, TimelineItem


def clip(id, track, start, duration, **more):
    more.setdefault('in_point', start); more.setdefault('group_id', 'g' + str(start)); return TimelineItem(id, more.pop('media', 'v'), track, start, duration, **more)


def project():
    """Two linked clips side by side, with captions: nothing wrong with it."""
    p = Project(); p.settings.fps = 60; p.video_tracks = ['video_1', 'video_2']; p.audio_tracks = ['audio_1', 'audio_2']; p.ensure_track_model()
    p.media = [MediaItem('v', 'C:/fc/talk.mp4', 'video', 'talk.mp4', 100., 1920, 1080, 60., True), MediaItem('m', 'C:/fc/song.mp3', 'audio', 'song.mp3', 100., has_audio=True)]
    p.timeline = [clip('v1', 'video_1', 0., 5.), clip('a1', 'audio_1', 0., 5., role='source_audio'), clip('v2', 'video_1', 5., 5.), clip('a2', 'audio_1', 5., 5., role='source_audio')]
    p.captions = [say('c1', 1., 'hello there'), say('c2', 6., 'good night')]
    return p


def say(id, start, text):
    words = text.split(); return Caption(id, start, start + .4 * len(words), text, word_timings=[dict(text=w, start=.4 * n, end=.4 * n + .35) for n, w in enumerate(words)])


class CheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def found(self, p, *off): return {f.key: f for f in fc.run(p, off)}
    def one(self, p, key):
        found = self.found(p); self.assertEqual(list(found), [key]); return found[key]
    def repaired(self, p, key):
        self.assertTrue(fc.fix(p, self.found(p)[key])); self.assertEqual(self.found(p), {})

    def test_a_good_edit_and_an_empty_one_have_nothing_to_say(self):
        self.assertEqual(fc.run(project()), []); self.assertEqual(fc.run(Project()), [])

    def test_checking_changes_nothing(self):
        p = project(); p.item_by_id('v2').start += 1; p.captions.append(say('c3', 3., 'oh shit')); before = copy.deepcopy(p.to_dict()); revision = p.__dict__.get('_edit_revision'); fc.run(p)
        self.assertEqual(p.to_dict(), before); self.assertEqual(p.__dict__.get('_edit_revision'), revision)

    def test_black_gap_is_closed_only_where_there_is_no_sound(self):
        p = project()
        for i in ('v2', 'a2'): p.item_by_id(i).start = 6.
        f = self.one(p, 'black'); self.assertEqual((f.moments[0].at, f.moments[0].note, f.action), (5., '1.0 s', 'Close gaps')); self.repaired(p, 'black'); self.assertEqual(p.item_by_id('v2').start, 5.)
        p = project(); p.item_by_id('v1').duration = 4.5                                   # The sound plays on.
        f = self.one(p, 'black'); self.assertEqual((f.moments[0].note, f.action), ('30 frames', '')); self.assertEqual(fc.fix(p, f), 0)

    def test_pictures_on_any_layer_cover_a_gap(self):
        p = project(); p.item_by_id('v1').duration = 4.; p.timeline.append(clip('top', 'video_2', 3.5, 2., group_id='x')); self.assertEqual(self.found(p), {})
        p.track_states['video_2'] = {'visible': False}; self.assertEqual(set(self.found(p)), {'black', 'hidden'})

    def test_sound_past_the_last_picture_is_trimmed(self):
        p = project(); p.timeline += [clip('song', 'audio_2', 0., 14., media='m', role='music', group_id='s', fade_out=1.), clip('late', 'audio_2', 14., 2., media='m', role='sfx', group_id='l')]
        f = self.one(p, 'tail'); self.assertEqual((f.moments[0].at, f.moments[0].note), (10., '6.0 s of black')); self.repaired(p, 'tail'); self.assertEqual(p.duration, 10.); self.assertIsNone(p.item_by_id('late'))

    def test_slipped_sound_is_lined_up_but_split_edits_are_left_alone(self):
        p = project(); p.item_by_id('a2').in_point += .1; f = self.one(p, 'sync'); self.assertEqual(f.moments[0].note, '6 frames early'); self.repaired(p, 'sync'); self.assertAlmostEqual(p.item_by_id('a2').in_point, 5.)
        p = project(); a = p.item_by_id('a2'); a.start -= .5; a.in_point -= .5; a.duration += .5; p.item_by_id('a1').duration = 4.5; self.assertEqual(self.found(p), {})
        p = project(); p.item_by_id('a2').in_point = 40.; self.assertEqual(self.found(p), {})      # Other words were put there on purpose.

    def test_slipped_sound_in_a_sped_up_clip(self):
        p = project()
        for i in ('v2', 'a2'): x = p.item_by_id(i); x.speed = 1.25; x.in_point = 20.
        p.item_by_id('a2').in_point -= .125; self.assertEqual(self.one(p, 'sync').moments[0].note, '6 frames late'); self.repaired(p, 'sync'); self.assertAlmostEqual(p.item_by_id('a2').in_point, 20.)

    def test_curse_words_in_text_and_in_the_sound(self):
        p = project(); p.captions[0] = say('c1', 1., 'what the fuck man'); found = self.found(p); self.assertEqual(list(found), ['curse_text', 'curse_heard']); self.assertNotIn('fuck', str(found))
        self.assertTrue(fc.fix(p, found['curse_text'])); self.assertEqual(p.captions[0].text, 'what the f*** man'); self.assertEqual(p.captions[0].word_timings[2]['text'], 'f***')
        self.assertAlmostEqual(self.one(p, 'curse_heard').moments[0].at, 1.8)
        a = p.item_by_id('a1'); a.duration = 1.85; p.timeline.append(clip('a1b', 'audio_1', 2.2, 2.8, role='source_audio', group_id='g0.0')); self.assertEqual(self.found(p), {})     # The word was cut out.
        self.assertTrue(fc.cursed('dips***') and fc.cursed('F***!')); self.assertFalse(fc.cursed('2 * 3') or fc.cursed('**bold**') or fc.cursed('class'))

    def test_titles_are_censored_too(self):
        p = project(); p.timeline.append(TimelineItem('t', '', 'video_2', 0., 2., role='title', title_text='Oh shit')); self.repaired(p, 'curse_text'); self.assertEqual(p.item_by_id('t').title_text, 'Oh sh**')

    def test_captions_off_the_edge_and_under_app_buttons(self):
        p = project(); c = p.captions[0]; c.customize = True; c.style = copy.deepcopy(p.subtitle_style); c.style.position_x = 1.; self.assertEqual(self.one(p, 'outside').moments[0].caption, 'c1')
        c.style.position_x = .5; c.style.position_y = .87; f = self.one(p, 'buttons'); self.assertIn('TikTok', f.text); self.assertEqual(f.action, 'Show buttons')
        p.settings.width, p.settings.height = 1920, 1080; self.assertNotIn('buttons', self.found(p))

    def test_overlapping_captions_take_turns(self):
        p = project(); p.captions[0].end = 6.5; self.repaired(p, 'overlap'); self.assertEqual(p.captions[0].end, 6.)
        p.captions[0].end = 6.5; c = p.captions[0]; c.customize = True; c.style = copy.deepcopy(p.subtitle_style); c.style.position_y = .2; self.assertEqual(self.found(p), {})

    def test_leftover_flash_is_removed_with_its_sound(self):
        p = project()
        for i in ('v2', 'a2'): p.item_by_id(i).start = 5.05
        p.timeline += [clip('vs', 'video_1', 5., .05, in_point=50., group_id='s'), clip('as', 'audio_1', 5., .05, in_point=50., group_id='s', role='source_audio')]
        self.assertEqual(self.one(p, 'sliver').moments[0].note, '3 frames'); self.repaired(p, 'sliver'); self.assertEqual(len(p.timeline), 4); self.assertAlmostEqual(p.item_by_id('v2').start, 5.)

    def test_layers_that_are_off_and_fast_speech(self):
        p = project(); p.track_states['audio_1'] = {'muted': True}; f = self.one(p, 'hidden'); self.assertEqual(f.moments[0].note, 'Audio 1'); self.repaired(p, 'hidden'); self.assertFalse(p.track_states['audio_1']['muted'])
        for i in p.timeline: i.speed = 1.5; i.in_point *= 1.5
        f = self.one(p, 'speed'); self.assertEqual([m.note for m in f.moments], ['1.5×']); self.assertEqual(f.action, '')

    def test_missing_files_are_named_once(self):
        with patch('kinetic_cut.missing_media.is_missing', lambda media: bool(media) and media.id == 'v'): f = self.one(project(), 'missing')
        self.assertEqual([m.note for m in f.moments], ['talk.mp4']); self.assertEqual(f.level, fc.FIX)

    def test_no_captions_is_said_and_nothing_about_them_is_passed(self):
        p = project(); p.captions = []; f = self.one(p, 'uncaptioned'); self.assertEqual((f.title, f.action, len(f.moments)), ('There are no captions', 'Generate captions', 1))
        self.assertEqual(set(fc.unchecked(p)), {'curse_text', 'curse_heard', 'outside', 'buttons', 'overlap'}); self.assertEqual(fc.unchecked(project()), {}); self.assertEqual(fc.automatic([f]), 0)
        p.track_states['audio_1'] = {'muted': True}; self.assertNotIn('uncaptioned', self.found(p)); self.assertIn('sync', fc.unchecked(p))

    def test_a_long_part_without_captions_is_said(self):
        p = project(); p.media[0].duration = 200.
        for i in ('v2', 'a2'): p.item_by_id(i).duration = 40.
        f = self.one(p, 'uncaptioned'); self.assertEqual((f.title, [(round(m.at, 1), m.note) for m in f.moments]), ('Part of it has no captions', [(6.8, '38.2 s')])); self.assertIn('curse_heard', fc.unchecked(p))

    def test_locked_layers_are_never_changed(self):
        p = project(); p.item_by_id('a2').in_point += .1; p.captions[0].text = 'oh shit'; p.track_states.update(audio_1={'locked': True}, subtitle_1={'locked': True}); before = p.to_dict()
        for f in fc.run(p): self.assertEqual((f.action, fc.fix(p, f)), ('', 0))
        self.assertEqual(fc.fix_all(p), 0); self.assertEqual({k: v for k, v in p.to_dict().items() if k != 'modified_at'}, {k: v for k, v in before.items() if k != 'modified_at'})

    def test_nothing_is_closed_up_next_to_a_locked_layer(self):
        p = project()
        for i in ('v2', 'a2'): p.item_by_id(i).start = 6.
        p.timeline += [clip('song', 'audio_2', 0., 14., media='m', role='music', group_id='s'), clip('flash', 'video_1', 11., .05, in_point=50., group_id='f')]; p.track_states['audio_2'] = {'locked': True}
        found = self.found(p); self.assertEqual({k: f.action for k, f in found.items()}, {'black': '', 'tail': '', 'sliver': ''}); self.assertEqual(fc.fix_all(p), 0); self.assertEqual(p.item_by_id('v2').start, 6.)

    def test_checks_can_be_turned_off_and_fix_all_leaves_them(self):
        p = project(); p.item_by_id('a2').in_point += .1; p.captions[0].end = 6.5; self.assertEqual(set(self.found(p)), {'sync', 'overlap'}); self.assertEqual(set(self.found(p, 'sync')), {'overlap'})
        self.assertEqual(fc.fix_all(p, ('sync',)), 1); self.assertEqual(set(self.found(p)), {'sync'}); self.assertEqual(fc.fix_all(p), 1); self.assertEqual(self.found(p), {})


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from kinetic_cut.ui import MainWindow
        self.w = MainWindow(); self.w.autosave_timer.stop(); p = project(); p.item_by_id('a2').in_point += .1; p.captions[0] = say('c1', 1., 'oh shit')
        p.touch(); self.w.set_project(p); self.w.settings['final_check_off'] = []; quiet = patch('kinetic_cut.final_check_ui.save_settings'); quiet.start(); self.addCleanup(quiet.stop); self.addCleanup(self.w.close)

    def keys(self): return [f.key for f in self.w.final_check.findings]

    def test_fix_all_is_one_undo_step(self):
        w = self.w; d = w.final_check.open(); self.assertEqual(self.keys(), ['sync', 'curse_text', 'curse_heard']); steps = w._history_index; self.assertEqual(d.fix_button.text(), 'Fix All (2)'); d.fix_all()
        self.assertEqual(w._history_index, steps + 1); self.assertEqual(self.keys(), ['curse_heard']); self.assertTrue(d.notice_box.isVisibleTo(d)); d.undo()
        self.assertEqual(self.keys(), ['sync', 'curse_text', 'curse_heard']); self.assertEqual(w.project.captions[0].text, 'oh shit'); d.close()

    def test_undo_in_the_window_never_takes_back_a_later_edit(self):
        w = self.w; d = w.final_check.open(); d.fix_all(); w.project.item_by_id('v1').opacity = 50.; w.model_changed(); d.undo(); self.assertEqual(w.project.item_by_id('v1').opacity, 50.); d.close()

    def test_a_time_goes_to_the_clip_or_caption_and_leaves_deliver(self):
        from kinetic_cut.workspace import set_page
        w = self.w; set_page(w, 1); self.assertIn('3 things to fix', w.final_check.row_text.text()); d = w.final_check.open(); d.go(d.cards[0].finding.moments[0])
        self.assertEqual((w.current_page, w.project.playhead, w.timeline.selected_id), (0, 5., 'a2')); d.go(d.cards[1].finding.moments[0]); self.assertEqual(w.timeline.selected_caption, 'c1'); d.close()

    def test_it_follows_edits_only_while_it_is_in_use(self):
        w = self.w; c = w.final_check; d = c.open(); self.assertTrue(c.timer.isActive()); w.project.item_by_id('a2').in_point = 5.; w.model_changed(); c.follow(); self.assertIn('sync', self.keys()); c.follow(); self.assertNotIn('sync', self.keys())
        d.close(); c.follow(); self.assertFalse(c.timer.isActive())

    def test_curse_sound_uses_the_existing_tool_and_buttons_show_the_guide(self):
        w = self.w; d = w.final_check.open()
        with patch.object(w, 'apply_effect') as tool: d.fix(d.cards[2].finding)
        tool.assert_called_once_with('Cut curse words'); self.assertEqual(w.timeline.selected_id, 'a1')
        c = w.project.captions[1]; c.customize = True; c.style = copy.deepcopy(w.project.subtitle_style); c.style.position_y = .87; w.model_changed(); w.final_check.refresh()
        with patch('kinetic_cut.safe_zone.save_settings'): d.fix(next(f for f in w.final_check.findings if f.key == 'buttons'))
        self.assertTrue(w.safe_zone.currentData()); w.safe_zone.blockSignals(True); d.close()

    def test_turning_a_check_off_and_on_again(self):
        c = self.w.final_check; c.open(); c.set_off({'sync'}); self.assertNotIn('sync', self.keys()); self.assertEqual(self.w.settings['final_check_off'], ['sync']); c.set_off(()); self.assertIn('sync', self.keys()); c.dialog.close()

    def test_a_video_without_captions_is_not_called_ready(self):
        w = self.w; w.project.captions = []; w.project.item_by_id('a2').in_point = 5.; w.model_changed(); d = w.final_check.open(); self.assertEqual(d.verdict.text(), '1 thing worth a look'); self.assertFalse(d.deliver_button.isVisibleTo(d))
        texts = [l.text() for l in d.area.widget().findChildren(QLabel)]; self.assertLess(texts.index('Not checked'), texts.index('Curse words you can hear')); self.assertGreater(texts.index('Not checked'), texts.index('Looks good'))
        with patch.object(w, 'generate_captions') as tool: d.fix(d.cards[0].finding)
        tool.assert_called_once_with(); self.assertNotIn('ready', w.final_check.row_text.text()); d.close()

    def test_every_theme_and_an_empty_project(self):
        w = self.w; w.final_check.open()
        for theme in ('final_cut_obsidian', 'ableton_gray', 'default'): w.apply_theme(theme, save=False); self.assertTrue(w.final_check.dialog.isVisible()); self.assertFalse(w.final_check.dialog.grab().isNull())
        w.set_project(Project()); w.final_check.refresh(); self.assertEqual(w.final_check.dialog.verdict.text(), 'Nothing to check yet'); w.final_check.dialog.close()


if __name__ == '__main__': unittest.main()
