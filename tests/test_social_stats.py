"""Analytics: history of posts made with Kinetic Cut, reading their numbers, and the page that shows them."""
import datetime as dt
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QStatusBar

from kinetic_cut import social_publish, social_stats as stats, social_store as store
from kinetic_cut.social_oauth import Response

HOUR = 3600.


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(); self.addCleanup(self.folder.cleanup)
        store._root_override = Path(self.folder.name) / 'social'; self.addCleanup(setattr, store, '_root_override', None)
        self.video = Path(self.folder.name) / 'clip.mp4'; self.video.write_bytes(b'x')

    def link(self, platform, external, name):
        later = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=5)).isoformat()
        acc = store.new_account(platform, external, '@' + name, name, '', {'access_token': 'tok', 'expires_at': later})
        store.update(lambda d: d['accounts'].append(acc)); return acc


class HistoryTests(Base):
    def test_every_successful_post_is_remembered_once_and_failures_are_not(self):
        yt = self.link('youtube', 'c1', 'Willy'); x = self.link('x', 'u1', 'Tri')
        with patch.object(social_publish, 'publish_youtube', return_value={'external_id': 'V1', 'post_url': 'u'}), \
                patch.object(social_publish, 'publish_x', side_effect=ValueError('no')):
            for _ in range(2):
                social_publish.publish_to_accounts(str(self.video), [yt['id'], x['id']], 'Win #a\nmore')
        rows = stats.posts()
        self.assertEqual([(r['platform'], r['post_key'], r['title'], r['account_name']) for r in rows], [('youtube', 'V1', 'Win #a', 'Willy')])

    def test_a_history_problem_never_reports_a_live_post_as_failed(self):
        yt = self.link('youtube', 'c1', 'Willy')
        with patch.object(social_publish, 'publish_youtube', return_value={'external_id': 'V1'}), patch.object(stats, 'record', side_effect=OSError('full')), \
                self.assertLogs('kinetic_cut.social_publish', 'WARNING'):
            self.assertEqual(social_publish.publish_to_accounts(str(self.video), [yt['id']], 'Win')[yt['id']]['status'], 'published')


class ReadingTests(Base):
    def post(self, acc, key, hours=48, title='Clip'):
        stats.record(acc, key, 'https://post/' + key, title, '', time.time() - hours * HOUR)

    def test_each_platform_is_read_and_one_failure_does_not_stop_the_others(self):
        yt = self.link('youtube', 'c1', 'Willy'); x = self.link('x', 'u1', 'Tri'); tt = self.link('tiktok', 't1', 'Tok')
        ig = self.link('instagram', 'i1', 'Gram'); fb = self.link('facebook', 'p1', 'Page')
        for acc, key in ((yt, 'V1'), (yt, 'GONE'), (x, '55'), (tt, 'v_pub~1'), (ig, '77'), (fb, '88')):
            self.post(acc, key)
        self.post(yt, 'LATER', hours=-5)  # scheduled: nothing to read yet
        calls = []

        def http(method, url, **kw):
            calls.append((url, kw))
            body = {'youtube/v3': {'items': [{'id': 'V1', 'statistics': {'viewCount': '1200', 'likeCount': '90', 'commentCount': '10'}}]},
                    '2/tweets': {'data': [{'id': '55', 'public_metrics': {'impression_count': 300, 'like_count': 5, 'reply_count': 1, 'retweet_count': 2, 'quote_count': 1}}]},
                    'status/fetch': {'data': {'status': 'PUBLISH_COMPLETE', 'publicaly_available_post_id': [991]}},
                    'video/query': {'data': {'videos': [{'id': '991', 'view_count': 40, 'like_count': 4, 'comment_count': 0, 'share_count': 1}]}},
                    '/77/insights': {'data': [{'name': 'views', 'values': [{'value': 70}]}, {'name': 'shares', 'values': [{'value': 2}]}]},
                    '/77': {'like_count': 7, 'comments_count': 3}}
            for part, answer in body.items():
                if part in url:
                    return Response(200, {}, json.dumps(answer).encode())
            return Response(403, {}, b'{"error":{"message":"read_insights needed"}}')
        with patch.object(stats, 'http', http):
            first = stats.refresh(); x_calls = [u for u, _ in calls if 'tweets' in u]
            everything = stats.refresh(stats.READERS, force=True)
        self.assertEqual(x_calls, [])  # X costs credits: never read by itself
        self.assertEqual(set(first['errors']), {'facebook'}); self.assertIn('403', everything['errors']['facebook'])
        rows = {r['post_key']: r for r in stats.posts()}
        self.assertEqual([rows['V1'][m] for m in stats.METRICS], [1200, 90, 10, None])
        self.assertEqual([rows['55'][m] for m in stats.METRICS], [300, 5, 1, 3])
        self.assertEqual([rows['991'][m] for m in stats.METRICS], [40, 4, 0, 1])  # publish id became the public post
        self.assertEqual([rows['77'][m] for m in stats.METRICS], [70, 7, 3, 2])
        self.assertEqual((rows['GONE']['state'], rows['LATER']['checked_at']), ('missing', 0))
        self.assertFalse(any('LATER' in kw['params']['id'] for url, kw in calls if 'youtube/v3' in url))

    def test_x_price_and_daily_update(self):
        x = self.link('x', 'u1', 'Tri'); self.post(x, '1'); self.post(x, '2', hours=24 * 40)
        self.assertAlmostEqual(stats.x_cost(), .01)
        asked = []

        def http(method, url, **kw):
            asked.append(kw['params']['ids']); return Response(200, {}, b'{"data":[{"id":"1","public_metrics":{"impression_count":9}}]}')
        with patch.object(stats, 'http', http):
            stats.refresh(); self.assertEqual(asked, [])
            stats.set_setting('x_daily', '1'); stats.refresh(); stats.refresh()
        self.assertEqual(asked, ['1'])  # once a day, recent posts only
        self.assertAlmostEqual(stats.x_cost(), .005)

    def test_links_of_linked_accounts_can_be_added(self):
        self.assertEqual(stats.parse_link('https://www.youtube.com/shorts/abcdefghijk?feature=share'), ('youtube', 'abcdefghijk'))
        self.assertEqual(stats.parse_link('https://youtube.com/watch?t=3&v=abcdefghijk'), ('youtube', 'abcdefghijk'))
        self.assertEqual(stats.parse_link('https://x.com/tri/status/123?s=20'), ('x', '123'))
        with self.assertRaises(ValueError):
            stats.parse_link('https://example.com/status/1')
        self.link('youtube', 'c1', 'Willy')
        answer = lambda owner: Response(200, {}, json.dumps({'items': [{'snippet': {'channelId': owner, 'title': 'Old one', 'publishedAt': '2026-12-01T10:00:00Z'}}]}).encode())
        with patch.object(stats, 'http', return_value=answer('someone')), self.assertRaisesRegex(ValueError, 'not from one of your'):
            stats.add_link('https://youtu.be/abcdefghijk')
        with patch.object(stats, 'http', return_value=answer('c1')):
            self.assertEqual(stats.add_link('https://youtu.be/abcdefghijk'), 'Old one')
        self.assertEqual([r['post_key'] for r in stats.posts()], ['abcdefghijk'])

    def test_growth_totals_and_quiet_posts(self):
        yt = self.link('youtube', 'c1', 'Willy'); self.post(yt, 'A', hours=48); self.post(yt, 'B', hours=12); now = time.time()
        a, b = (next(r['id'] for r in stats.posts() if r['post_key'] == k) for k in 'AB')
        for hours, views in ((36, 100), (24, 200), (0, 500)):
            stats.save_numbers(a, dict(views=views, likes=10, comments=0), now - hours * HOUR)
        stats.save_numbers(b, dict(views=50, likes=5, comments=0), now)
        rows = stats.posts()
        self.assertEqual((stats.total(rows, 'views'), stats.total(rows, 'shares')), (550, None))
        self.assertEqual(stats.gained(rows, 'views', moment=now), 350)
        self.assertAlmostEqual(stats.engagement(rows), 100 * 15 / 550)
        line = stats.series(rows, 'views', now - 48 * HOUR, now)
        self.assertAlmostEqual(line[0][1], 0, delta=1); self.assertAlmostEqual(line[-1][1], 550, delta=1); self.assertEqual(sorted(v for _, v in line), [v for _, v in line])
        for i in range(5):
            stats.save_numbers(b, dict(views=50, likes=5, comments=0), now + (i + 1) * HOUR)
        self.assertEqual(len(next(r for r in stats.posts() if r['id'] == b)['history']), 2)

    def test_history_holds_no_sign_in_data(self):
        self.post(self.link('youtube', 'c1', 'Willy'), 'A')
        self.assertNotIn(b'tok', (store.folder() / 'analytics.db').read_bytes())


class Window(QMainWindow):
    def __init__(self):
        super().__init__(); self.setStatusBar(QStatusBar()); self.started = []; self.settings = {}

    def start_worker(self, worker):
        self.started.append(worker)


class PageTests(Base):
    def setUp(self):
        super().setUp(); self.app = QApplication.instance() or QApplication([])
        from kinetic_cut import social_analytics as page, social_ui
        self.page = page; self.window = Window(); self.controller = social_ui.SocialController(self.window)
        self.controller.timer.stop(); self.controller.stats_timer.stop()

    def tearDown(self):
        self.controller.server.stop(); self.window.deleteLater(); self.app.processEvents()

    def texts(self, widget):
        return [w.text() for w in widget.findChildren(QLabel) if not w.isHidden()]

    def test_filters_sorting_and_single_post_view(self):
        yt = self.link('youtube', 'c1', 'Willy'); x = self.link('x', 'u1', 'Tri'); now = time.time()
        for acc, key, title, hours, views in ((yt, 'A', 'Big win', 240, 5000), (yt, 'B', 'Small clip', 5, 1200), (x, 'C', 'Big news', 30, 80)):
            stats.record(acc, key, 'https://p', title, '', now - hours * HOUR)
            stats.save_numbers(next(r['id'] for r in stats.posts() if r['post_key'] == key), dict(views=views, likes=views // 10, comments=0), now)
        d = self.page.AnalyticsDialog(self.controller)
        def names():
            self.app.sendPostedEvents(None, QEvent.DeferredDelete)
            return [t for t in self.texts(d.area) if t in ('Big win', 'Small clip', 'Big news')]
        self.assertEqual(names(), ['Small clip', 'Big news', 'Big win']); self.assertIn('6.3K', self.texts(d.area))
        d.sort.setCurrentIndex(1); self.assertEqual(names(), ['Big win', 'Small clip', 'Big news'])
        d.set_platform('youtube'); self.assertEqual(names(), ['Big win', 'Small clip']); self.assertEqual(d.account.count(), 2)
        d.set_platform(''); d.period.setCurrentIndex(1); self.assertEqual(names(), ['Small clip', 'Big news'])
        d.search.setText('news'); self.assertEqual(names(), ['Big news'])
        d.search.clear(); d.period.setCurrentIndex(4); d.show_only(stats.posts()[0]['id'])
        self.assertIn('Small clip', d.focus_text.text()); self.assertAlmostEqual(d.chart.points[-1][1], 1200, delta=1)
        d.show_only(None); self.assertTrue(d.focus_bar.isHidden()); self.assertFalse(d.x_button.isHidden())

    def test_empty_page_and_refresh_button(self):
        d = self.page.AnalyticsDialog(self.controller); self.assertIn('No posts here yet', d.chart.empty); self.assertTrue(d.x_button.isHidden())
        self.controller.refresh_stats(); self.assertEqual(self.window.started, [])  # silent runs never go online by themselves
        d.refresh_button.click(); self.assertEqual(len(self.window.started), 1); self.assertTrue(self.controller.reading_stats)
        self.controller.stats_read({'youtube': 'Could not reach YouTube.'}); d.reload()
        self.assertFalse(d.notice.isHidden()); self.assertTrue(d.refresh_button.isEnabled())

    def test_numbers_are_written_short_and_unknown_is_never_zero(self):
        self.assertEqual([self.page.compact(v) for v in (None, 0, 999, 1234, 99999, 2_500_000)], ['–', '0', '999', '1.2K', '100K', '2.5M'])
        for top in (0, 3, 17, 420, 99_999):
            marks = self.page.ticks(top); self.assertGreaterEqual(marks[-1], top); self.assertTrue(all(m == int(m) for m in marks))


if __name__ == '__main__':
    unittest.main()
