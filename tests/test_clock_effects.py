"""Timer / Countdown and Stopwatch: two effects, one rule for time.

Owner report, 21 December 2026: speeding a 10 second timer up turned it into a 4 second timer, Target Duration
reset itself, there were no real text settings, and Scale X / Y could not be linked.
The rule: the seconds counted are the item's length times its speed. Speed changes how fast they pass; trimming
changes how many there are."""
import copy, tempfile, unittest
from pathlib import Path
from PySide6.QtCore import QEvent, QRectF, QThreadPool, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from kinetic_cut.effects import CATALOG, EFFECT_ICONS
from kinetic_cut.graphics import GRAPHICS_CATALOG, clock_text, clock_total, default_graphic_data, draw_graphic, graphic_to_ass_events
from kinetic_cut.model import CaptionStyle, Project, ProjectSettings, TimelineItem, Transform


def clock(name='Timer / Countdown', duration=10., **data):
    return TimelineItem(name[:1], '', 'video_1', 0, duration, role='graphic', graphic_type=name, graphic_data={**default_graphic_data(name), **data})


class CountingRule(unittest.TestCase):
    def test_two_separate_effects_are_offered(self):
        for name in ('Timer / Countdown', 'Stopwatch'):
            self.assertIn(name, CATALOG['Graphics']); self.assertIn(name, GRAPHICS_CATALOG); self.assertIn(name, EFFECT_ICONS)
            self.assertNotIn('mode', default_graphic_data(name))

    def test_timer_counts_down_and_stopwatch_counts_up(self):
        timer, watch = clock(), clock('Stopwatch')
        self.assertEqual([clock_text(timer, t) for t in (0, .5, 1, 9.5)], ['00:10', '00:10', '00:09', '00:01'])
        self.assertEqual([clock_text(watch, t) for t in (0, .5, 1, 9.99)], ['00:00', '00:00', '00:01', '00:09'])
        self.assertEqual(clock_text(clock(format='SS'), 0), '10'); self.assertEqual(clock_text(clock('Stopwatch', format='MM:SS.ms'), 1.25), '00:01.2')

    def test_speeding_the_item_up_keeps_the_seconds_and_runs_them_faster(self):
        timer, watch = clock(), clock('Stopwatch'); project = Project(timeline=[timer, watch])
        project.retime_items({timer.id, watch.id}, 2.5)
        self.assertAlmostEqual(timer.duration, 4.); self.assertAlmostEqual(clock_total(timer), 10.); self.assertAlmostEqual(clock_total(watch), 10.)
        self.assertEqual([clock_text(timer, t) for t in (0, 2, 3.99)], ['00:10', '00:05', '00:01'])     # still a ten second timer
        self.assertEqual([clock_text(watch, t) for t in (0, 2, 3.99)], ['00:00', '00:05', '00:09'])
        project.retime_items({timer.id}, .5)
        self.assertAlmostEqual(timer.duration, 20.); self.assertEqual(clock_text(timer, 10), '00:05')

    def test_trimming_the_item_changes_only_how_many_seconds_are_counted(self):
        timer = clock(); timer.duration = 6.; self.assertEqual(clock_text(timer, 0), '00:06')
        timer.start = 3.; timer.in_point = 3.; timer.duration = 4.                                 # trimmed from the left as well
        self.assertEqual(clock_text(timer, 0), '00:04'); self.assertEqual(timer.speed, 1.)
        fast = clock(); Project(timeline=[fast]).retime_items({fast.id}, 2.); fast.duration = 3.
        self.assertAlmostEqual(clock_total(fast), 6.); self.assertEqual(fast.speed, 2.)

    def test_fallback_subtitles_follow_the_same_clock(self):
        timer = clock(duration=4.); project = Project(timeline=[timer]); project.retime_items({timer.id}, 2.)
        shown = [e.rsplit('}', 1)[-1] for e in graphic_to_ass_events(project, timer)]
        self.assertEqual(shown, ['00:04', '00:03', '00:02', '00:01'])


class TextStyle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def picture(self, item, at=.5):
        project = Project(settings=ProjectSettings(640, 360, 30), timeline=[item])
        image = QImage(640, 360, QImage.Format_RGBA8888); image.fill(Qt.transparent); painter = QPainter(image)
        bounds = draw_graphic(painter, project, item, QRectF(0, 0, 640, 360), at); painter.end(); return image, bounds

    def test_a_clock_has_the_same_style_a_title_has_and_it_survives_saving(self):
        timer = clock(); self.assertIsInstance(timer.title_style, CaptionStyle); self.assertEqual(timer.title_style.animation, 'none')
        timer.title_style.outline_width = 9; timer.title_style.outline = '#ff00ff'; timer.title_style.font = 'Impact'
        project = Project(timeline=[timer]); loaded = Project.from_dict(copy.deepcopy(project.to_dict())).timeline[0]
        self.assertIsInstance(loaded.title_style, CaptionStyle)
        self.assertEqual((loaded.title_style.outline_width, loaded.title_style.outline, loaded.title_style.font), (9, '#ff00ff', 'Impact'))

    def test_an_older_timer_keeps_its_look_and_its_stopwatch_switch(self):
        old = TimelineItem('o', '', 'video_1', 0, 10, role='graphic', graphic_type='Timer / Countdown',
                           graphic_data=dict(mode='Stopwatch', font='Impact', font_size=90, color='#ff0000', bg_enabled=False, glow_enabled=True, glow_color='#00ff00'))
        self.assertEqual(old.graphic_type, 'Stopwatch'); style = old.title_style
        self.assertEqual((style.font, style.size, style.color, style.background_enabled, style.glow_enabled, style.glow_color), ('Impact', 90, '#ff0000', False, True, '#00ff00'))
        self.assertEqual(clock_text(old, 3), '00:03')

    def test_stroke_is_drawn_and_the_card_does_not_twitch_while_counting(self):
        timer = clock(bg_enabled=True); plain, first = self.picture(timer, .5)
        self.assertGreater(first.width(), 60); self.assertAlmostEqual(first.center().x(), 320, delta=1.5); self.assertAlmostEqual(first.center().y(), 360 * Transform().y, delta=1.5)
        self.assertEqual(self.picture(timer, 8.5)[1], first)                                         # 00:10 and 00:02 share one card size
        timer.title_style.outline_width = 10; timer.title_style.outline = '#ff00ff'; stroked, _ = self.picture(timer, .5)
        magenta = sum(1 for y in range(160, 290, 3) for x in range(190, 450, 3) if (lambda c: c.red() > 200 and c.green() < 60 and c.blue() > 200)(stroked.pixelColor(x, y)))
        self.assertGreater(magenta, 40); self.assertNotEqual(plain, stroked)

    def test_scale_moves_with_the_item_transform(self):
        timer = clock(); small = self.picture(timer)[1]; timer.transform = Transform(.5, .5, 2., scale_y=2.)
        big = self.picture(timer)[1]; self.assertAlmostEqual(big.width() / small.width(), 2., delta=.05)


class Inspector(unittest.TestCase):
    def setUp(self):
        from kinetic_cut.ui import MainWindow
        self.app = QApplication.instance() or QApplication([]); self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.w = MainWindow(); self.w.show(); self.w.autosave_timer.stop(); self.app.processEvents()

    def tearDown(self):
        self.w.close(); QThreadPool.globalInstance().waitForDone(10000); self.w.deleteLater()
        self.app.sendPostedEvents(None, QEvent.DeferredDelete); self.app.processEvents(); self.temp.cleanup()

    def add(self, name):
        self.w.add_graphic_object(name, 'video_1', 0.); item = self.w.project.timeline[-1]; self.w.select_item(item.id); self.app.processEvents(); return item

    def test_target_duration_stays_where_it_is_set_and_follows_speed(self):
        panel = self.w.inspector; timer = self.add('Timer / Countdown')
        self.assertEqual(panel.sec_timer.toggle.text(), 'Timer'); self.assertEqual(panel.gt_dur.spin.value(), 10.)
        panel.gt_dur.change(25.); self.app.processEvents()
        self.assertAlmostEqual(timer.duration, 25.); self.assertEqual(panel.gt_dur.spin.value(), 25.)   # used to snap back
        self.w.project.retime_items({timer.id}, 2.5); self.w.model_changed(); panel.refresh_graphic(); self.app.processEvents()
        self.assertAlmostEqual(timer.duration, 10.); self.assertEqual(panel.gt_dur.spin.value(), 25.)   # faster, still 25 seconds
        panel.gt_dur.change(5.); self.assertAlmostEqual(timer.duration, 2.); self.assertEqual(timer.speed, 2.5)
        panel.graphic_duration.change(4.); self.assertAlmostEqual(panel.gt_dur.spin.value(), 10.)       # the length row changes the seconds too
        self.assertNotIn('duration', timer.graphic_data)

    def test_font_is_the_second_section_holds_the_title_style_page_and_edits_the_clock(self):
        panel = self.w.inspector; watch = self.add('Stopwatch')
        self.assertEqual(panel.sec_timer.toggle.text(), 'Stopwatch'); self.assertTrue(panel.sec_clock_font.isVisible())
        layout = panel.graphic.layout(); shown = [layout.itemAt(i).widget() for i in range(layout.count()) if layout.itemAt(i).widget() and layout.itemAt(i).widget().isVisible()]
        sections = [w for w in shown if hasattr(w, 'toggle')]
        self.assertEqual(sections[:2], [panel.sec_timer, panel.sec_clock_font])
        self.assertFalse(panel.sec_clock_font.toggle.isChecked())                                      # collapsed until opened
        self.assertTrue(panel.sec_clock_font.content.isAncestorOf(panel.style_content))             # ONE Font section holds every group
        panel.edit_style('outline_width', 6); panel.edit_style('font', 'Impact')
        self.assertEqual((watch.title_style.outline_width, watch.title_style.font), (6, 'Impact'))
        self.assertEqual(self.w.project.subtitle_style.outline_width, CaptionStyle().outline_width)     # captions untouched
        self.w.add_title() if hasattr(self.w, 'add_title') else None

    def test_the_style_page_goes_back_to_titles_and_captions(self):
        panel = self.w.inspector; self.add('Timer / Countdown'); panel.item_id = ''; panel.relocate_style()
        self.assertIs(panel.style_scroll.widget(), panel.style_content); self.assertTrue(panel.style_content.isEnabled())

    def test_scale_x_and_y_are_linked_until_unlinked(self):
        panel = self.w.inspector; timer = self.add('Timer / Countdown'); timer.transform.scale = 2.; timer.transform.scale_y = 3.; panel.refresh_graphic()
        self.assertTrue(panel.gtr_link.isChecked())
        panel.gtr_scale.change(4.); self.assertAlmostEqual(timer.transform.scale, 4.); self.assertAlmostEqual(timer.transform.scale_y, 6.)
        self.assertAlmostEqual(panel.gtr_scale_y.spin.value(), 6.)
        panel.gtr_scale_y.change(3.); self.assertAlmostEqual(timer.transform.scale, 2.)
        panel.gtr_link.setChecked(False); self.assertFalse(timer.transform.scale_linked)
        panel.gtr_scale.change(1.); self.assertAlmostEqual(timer.transform.scale, 1.); self.assertAlmostEqual(timer.transform.scale_y, 3.)
        circle = self.add('Circle'); self.assertTrue(panel.gtr_link.isChecked())                        # every graphic has the link
        panel.gtr_scale.change(2.); self.assertAlmostEqual(circle.transform.effective_scale_y, 2.)


if __name__ == '__main__':
    unittest.main()
