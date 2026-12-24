"""Socials Linking: encrypted local vault, live-clipping import, OAuth linking, uploads, scheduling and windows.

No test reaches the internet: every platform request goes through a patched `http`.
"""
import datetime as dt
import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QPushButton, QStatusBar

from kinetic_cut import social_oauth, social_publish, social_store as store
from kinetic_cut.social_oauth import Response


class Vault(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        store._root_override = Path(self.folder.name) / 'social'
        social_oauth._pending.clear()

    def tearDown(self):
        store._root_override = None
        self.folder.cleanup()

    def link(self, platform, external, name, **extra):
        acc = store.new_account(platform, external, '@' + name.lower(), name, '', {'access_token': 'tok-' + external, **extra})
        store.update(lambda data: data['accounts'].append(acc))
        return acc


class StoreTests(Vault):
    def test_vault_is_encrypted_in_app_data_and_round_trips(self):
        store.set_keys({'youtube_client_id': 'id-123', 'youtube_client_secret': 'SECRET-VALUE', 'unknown': 'x'})
        self.link('youtube', 'chan1', 'Willy')
        raw = store.vault_path().read_bytes()
        self.assertTrue(raw.startswith(b'KCSOCIAL1'))
        self.assertNotIn(b'SECRET-VALUE', raw); self.assertNotIn(b'tok-chan1', raw)
        if os.name == 'nt':
            self.assertEqual(raw[9:10], b'D')  # Windows DPAPI, bound to this Windows user
        data = store.load()
        self.assertEqual(data['apis']['youtube_client_secret'], 'SECRET-VALUE')
        self.assertNotIn('unknown', data['apis'])
        self.assertEqual(store.linked(data, 'youtube')[0]['display_name'], 'Willy')

    def test_default_vault_lives_in_the_user_config_folder_not_the_project(self):
        store._root_override = None
        from kinetic_cut.config import CONFIG_DIR
        self.assertEqual(store.vault_path().parent, Path(CONFIG_DIR) / 'social')
        repo = Path(__file__).resolve().parents[1]
        self.assertFalse(str(store.vault_path().resolve()).lower().startswith(str(repo).lower() + os.sep + 'kinetic_cut'))

    def test_public_account_never_carries_tokens(self):
        acc = self.link('x', 'u1', 'Tri', refresh_token='r')
        self.assertEqual(set(store.public_account(acc)), {'id', 'platform', 'external_account_id', 'username', 'display_name', 'avatar_url'})

    def test_remove_account_also_forgets_its_selection(self):
        a = self.link('youtube', 'c1', 'One'); b = self.link('youtube', 'c2', 'Two')
        store.save_selection([a['id'], b['id']], {'youtube': [a['id'], b['id']]})
        store.remove_account(a['id'])
        data = store.load()
        self.assertEqual([x['id'] for x in data['accounts']], [b['id']])
        self.assertEqual(data['selection']['account_ids'], [b['id']])
        self.assertEqual(data['selection']['last_by_platform']['youtube'], [b['id']])

    def test_first_selection_is_the_first_account_per_platform_then_remembered(self):
        a = self.link('youtube', 'c1', 'One'); b = self.link('youtube', 'c2', 'Two'); x = self.link('x', 'u1', 'Tri')
        ids, last = store.load_selection(store.load())
        self.assertEqual(ids, [a['id'], x['id']]); self.assertEqual(last['youtube'], [a['id']])
        store.save_selection([b['id']], {'youtube': [b['id']]})
        self.assertEqual(store.load_selection(store.load())[0], [b['id']])
        chosen = store.apply_platform_selection([a['id'], x['id']], 'youtube', [b['id'], 'stranger'], store.load())
        self.assertEqual(chosen, [x['id'], b['id']])

    def test_import_from_live_clipping_copies_keys_and_oauth_accounts_once(self):
        db = Path(self.folder.name) / 'clippulse.db'
        con = sqlite3.connect(db)
        con.execute('create table app_settings (key text, value text)')
        con.execute('create table social_accounts (id text, platform text, external_account_id text, username text, display_name text, '
                    'avatar_url text, auth_mode text, connected int, metadata_json text, created_at text)')
        con.execute("insert into app_settings values ('social_apis', ?)", (json.dumps({'youtube_client_id': 'gid', 'youtube_client_secret': 'gsec', 'x_client_id': 'xid'}),))
        rows = [('1', 'youtube', '', '@willy', 'willy poo', 'https://a/1.jpg', 'oauth', 1, json.dumps({'access_token': 'A', 'refresh_token': 'R', 'channel_id': 'UC1'}), '2026'),
                ('2', 'x', 'X9', '@tri', 'tri', '', 'oauth', 1, json.dumps({'access_token': 'B', 'x_user_id': 'X9'}), '2026'),
                ('3', 'tiktok', '', '', 'manual', '', 'manual', 1, '{}', '2026'),
                ('4', 'youtube', '', '@gone', 'gone', '', 'oauth', 0, json.dumps({'access_token': 'C'}), '2026')]
        con.executemany('insert into social_accounts values (?,?,?,?,?,?,?,?,?,?)', rows); con.commit(); con.close()
        before = db.read_bytes()
        counts = store.migrate_from_live_clipping(db)
        self.assertEqual((counts['keys'], counts['accounts'], counts['skipped']), (3, 2, 2))
        self.assertEqual(db.read_bytes(), before)  # read-only
        data = store.load()
        yt = store.linked(data, 'youtube')[0]
        self.assertEqual((yt['external_account_id'], yt['channel_id'], yt['refresh_token']), ('UC1', 'UC1', 'R'))
        self.assertEqual(store.migrate_from_live_clipping(db)['accounts'], 0)
        self.assertEqual(len(store.load()['accounts']), 2)

    def test_import_without_live_clipping_changes_nothing(self):
        self.assertEqual(store.migrate_from_live_clipping(Path(self.folder.name) / 'none.db')['accounts'], 0)
        self.assertFalse(store.vault_path().exists())


class OAuthTests(Vault):
    def test_authorize_urls_need_keys_and_use_live_clipping_redirects(self):
        with self.assertRaises(ValueError):
            social_oauth.build_authorize_url('youtube')
        store.set_keys({'youtube_client_id': 'gid', 'youtube_client_secret': 's', 'tiktok_client_key': 'tk', 'tiktok_client_secret': 's',
                        'meta_app_id': 'm', 'meta_app_secret': 's', 'x_client_id': 'xid'})
        self.assertTrue(social_oauth.configured('x'))
        yt = social_oauth.build_authorize_url('youtube')
        self.assertIn('redirect_uri=http%3A%2F%2F127.0.0.1%3A8765%2Fapi%2Fsocial%2Foauth%2Fyoutube%2Fcallback', yt['auth_url'])
        self.assertIn('access_type=offline', yt['auth_url'])
        self.assertEqual(social_oauth.redirect_uri('instagram'), 'http://localhost:8765/api/social/oauth/instagram/callback')
        tt = social_oauth.build_authorize_url('tiktok', 'add')
        challenge = tt['auth_url'].split('code_challenge=')[1].split('&')[0]
        self.assertEqual(len(challenge), 64)  # TikTok desktop: hex SHA-256
        self.assertEqual(social_oauth._pending[tt['state']]['mode'], 'add')

    def fake_google(self, channel):
        def http(method, url, **kwargs):
            if 'oauth2.googleapis.com/token' in url:
                return Response(200, {}, json.dumps({'access_token': 'AT-' + channel, 'refresh_token': 'RT', 'expires_in': 3600}).encode())
            return Response(200, {}, json.dumps({'items': [{'id': channel, 'snippet': {'title': 'Chan ' + channel, 'customUrl': '@' + channel,
                                                                                     'thumbnails': {'default': {'url': 'https://img/' + channel}}}}]}).encode())
        return http

    def test_youtube_callback_links_account_and_add_mode_refuses_a_duplicate(self):
        store.set_keys({'youtube_client_id': 'gid', 'youtube_client_secret': 's'})
        state = social_oauth.build_authorize_url('youtube')['state']
        with patch.object(social_oauth, 'http', self.fake_google('UC7')):
            acc = social_oauth.exchange_code('youtube', 'code', state)
            self.assertEqual((acc['display_name'], acc['username'], acc['channel_id']), ('Chan UC7', '@UC7', 'UC7'))
            again = social_oauth.build_authorize_url('youtube', 'add')['state']
            with self.assertRaises(social_oauth.DuplicateSocialAccountError):
                social_oauth.exchange_code('youtube', 'code', again)
        self.assertEqual(len(store.linked(store.load(), 'youtube')), 1)
        with self.assertRaises(ValueError):
            social_oauth.exchange_code('youtube', 'code', state)  # a state is used once

    def test_expiring_token_is_refreshed_and_saved(self):
        store.set_keys({'x_client_id': 'xid', 'x_client_secret': 'xs'})
        soon = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=30)).isoformat()
        acc = self.link('x', 'u1', 'Tri', refresh_token='old', expires_at=soon)
        calls = []

        def http(method, url, **kwargs):
            calls.append((url, kwargs)); return Response(200, {}, b'{"access_token":"fresh","refresh_token":"rotated","expires_in":7200}')
        with patch.object(social_oauth, 'http', http):
            got = social_oauth.ensure_valid_access_token(acc['id'])
        self.assertEqual(got['access_token'], 'fresh')
        self.assertTrue(calls[0][1]['headers']['Authorization'].startswith('Basic '))
        stored = store.account(store.load(), acc['id'])
        self.assertEqual((stored['access_token'], stored['refresh_token']), ('fresh', 'rotated'))

    def test_callback_server_serves_pages_and_reports_the_outcome(self):
        outcomes = []
        server = social_oauth.CallbackServer(outcomes.append, finish=lambda p, c, s: {'display_name': 'Willy', 'platform': p, 'id': '1'}, port=0)
        server.ensure_running()
        port = server.server.server_address[1]
        try:
            base = f'http://127.0.0.1:{port}/api/social/oauth'
            with urllib.request.urlopen(f'{base}/youtube/callback?code=c&state=s', timeout=5) as reply:
                self.assertIn('YouTube Connected!', reply.read().decode())
            with self.assertRaises(urllib.error.HTTPError) as cancelled:
                urllib.request.urlopen(f'{base}/x/callback?error=access_denied', timeout=5)
            self.assertEqual(cancelled.exception.code, 400)
            with self.assertRaises(urllib.error.HTTPError) as missing:
                urllib.request.urlopen(f'http://127.0.0.1:{port}/other', timeout=5)
            self.assertEqual(missing.exception.code, 404)
        finally:
            server.stop()
        self.assertEqual([o['ok'] for o in outcomes], [True, False])
        self.assertEqual(outcomes[0]['account']['display_name'], 'Willy')

    def test_busy_port_gives_a_clear_message(self):
        import socket
        holder = socket.socket(); holder.bind(('127.0.0.1', 0)); holder.listen(1)
        try:
            server = social_oauth.CallbackServer(lambda _: None, port=holder.getsockname()[1])
            with self.assertRaisesRegex(OSError, 'live-clipping'):
                server.ensure_running()
        finally:
            holder.close()


class PublishTests(Vault):
    def setUp(self):
        super().setUp()
        self.video = Path(self.folder.name) / 'clip.mp4'; self.video.write_bytes(b'\0' * 1000)

    def test_titles_and_x_text(self):
        # The owner's post: an emoji right before the first tag must not double it, and nothing is added to the box text.
        post = 'prompt master 😂#xqc #vibecoding #openai #prompt'
        self.assertEqual(social_publish.youtube_text(post), (post, ''))
        self.assertEqual(social_publish.strip_hashtags_for_x(post), 'prompt master 😂')
        self.assertEqual(social_publish.youtube_text('Win #xqc #XQC #a')[0], 'Win #xqc #a')
        self.assertEqual(social_publish.youtube_text('#xqc #a'), ('#xqc #a', ''))
        long = social_publish.youtube_text('A' * 90 + ' #xqc')[0]
        self.assertLessEqual(len(long), 100); self.assertIn('#xqc', long)
        self.assertEqual(social_publish.strip_hashtags_for_x("We're #1 https://a.b/c#d #café"), "We're #1 https://a.b/c#d")
        self.assertEqual(social_publish.strip_hashtags_for_x('Wow #xqc  this #clip'), 'Wow this')
        self.assertEqual(social_publish.default_hashtags(['#XQC', 'funny']), ['#xqc', '#funny', '#clips', '#twitchclips', '#shorts'])

    def test_x_upload_sends_chunks_then_the_post_without_hashtags(self):
        calls = []

        def http(method, url, **kwargs):
            calls.append((method, url, kwargs))
            if url.endswith('/initialize'):
                return Response(200, {}, b'{"data":{"id":"M1"}}')
            if url.endswith('/finalize'):
                return Response(200, {}, b'{"data":{"processing_info":{"state":"pending","check_after_secs":1}}}')
            if 'command' in (kwargs.get('params') or {}):
                return Response(200, {}, b'{"data":{"processing_info":{"state":"succeeded"}}}')
            if url.endswith('/tweets'):
                return Response(201, {}, b'{"data":{"id":"T1"}}')
            return Response(204, {}, b'')
        with patch.object(social_publish, 'http', http):
            result = social_publish.publish_x('tok', self.video, 'Big play #xqc', sleep=lambda _: None)
        self.assertEqual(result['post_url'], 'https://x.com/i/status/T1')
        self.assertIn('/M1/append', calls[1][1]); self.assertIn('media', calls[1][2]['files'])
        self.assertEqual(calls[-1][2]['json_body']['text'], 'Big play')

    def test_publish_to_accounts_isolates_failures_and_native_scheduling(self):
        yt = self.link('youtube', 'c1', 'Willy'); x = self.link('x', 'u1', 'Tri')
        with patch.object(social_publish, 'publish_youtube', return_value={'scheduled_natively': True, 'detail': 'sched', 'post_url': 'u'}) as youtube, \
                patch.object(social_publish, 'publish_x', side_effect=ValueError('X said no')):
            seen = []
            results = social_publish.publish_to_accounts(str(self.video), [yt['id'], x['id'], 'gone'], 'Cap #a',
                                                         progress=lambda a, e: seen.append((a, e['status'])))
            self.assertEqual(results[yt['id']]['status'], 'scheduled_cloud')
            self.assertEqual(results[x['id']], {'platform': 'x', 'status': 'failed', 'detail': 'X said no'})
            self.assertEqual(results['gone']['status'], 'failed')
            self.assertIn((yt['id'], 'uploading'), seen)
            when = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=2)
            youtube.reset_mock()
            post = social_publish.schedule_post(str(self.video), [yt['id'], x['id']], 'Cap', when)
        self.assertEqual(youtube.call_args.args[-1], when)
        self.assertEqual(post['per_account'][x['id']]['status'], 'scheduled')
        self.assertEqual(store.load()['scheduled'][0]['status'], 'scheduled')

    def test_due_post_publishes_waiting_accounts_and_marks_cloud_ones(self):
        yt = self.link('youtube', 'c1', 'Willy'); x = self.link('x', 'u1', 'Tri')
        past = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)
        post = {'id': 'p1', 'video': str(self.video), 'account_ids': [yt['id'], x['id']], 'caption': 'Cap', 'hashtags': [],
                'scheduled_for': past.isoformat(), 'status': 'scheduled',
                'per_account': {yt['id']: {'platform': 'youtube', 'status': 'scheduled_cloud'}, x['id']: {'platform': 'x', 'status': 'scheduled'}}}
        store.update(lambda data: data['scheduled'].append(post))
        self.assertEqual([p['id'] for p in social_publish.due_posts()], ['p1'])
        with patch.object(social_publish, 'publish_x', return_value={'detail': 'Published directly to X!', 'post_url': 'x'}) as publish:
            done = social_publish.run_due_post('p1')
            self.assertIsNone(social_publish.run_due_post('p1'))  # claimed once
        self.assertEqual(publish.call_count, 1)
        self.assertEqual(done['status'], 'published')
        self.assertEqual(done['per_account'][yt['id']]['status'], 'published')
        self.assertEqual(social_publish.due_posts(), [])


class FollowUpTests(Vault):
    """Owner follow-ups, 18 Dec 2026: relink detection, X credits, kept lines, separate captions, remembered tags."""

    def setUp(self):
        super().setUp()
        self.video = Path(self.folder.name) / 'clip.mp4'; self.video.write_bytes(b'\0' * 100)

    def test_lines_are_kept_and_only_hashtags_leave_for_x(self):
        text = 'Big play\nsecond line #xqc\n#funny third line'
        self.assertEqual(social_publish.strip_hashtags_for_x(text), 'Big play\nsecond line\nthird line')
        self.assertEqual(social_publish.youtube_text(text), ('Big play #xqc #funny', 'second line #xqc\n#funny third line'))
        self.assertEqual(social_publish.youtube_text('Big play\n\n#xqc #a'), ('Big play #xqc #a', ''))

    def test_separate_captions_go_to_their_platform_and_the_rest_use_the_main_box(self):
        yt = self.link('youtube', 'c1', 'Willy'); x = self.link('x', 'u1', 'Tri'); tt = self.link('tiktok', 't1', 'Tok')
        with patch.object(social_publish, 'publish_youtube', return_value={'detail': 'ok'}) as youtube, \
                patch.object(social_publish, 'publish_tiktok', return_value={'detail': 'ok'}) as tiktok, \
                patch.object(social_publish, 'publish_x', return_value={'detail': 'ok'}) as publish_x:
            social_publish.publish_to_accounts(str(self.video), [yt['id'], x['id'], tt['id']], 'Main line\nmore #a',
                                               captions={'x': 'Only for X #kept', 'tiktok': '   '})
        self.assertEqual(youtube.call_args.args[2], 'Main line\nmore #a')
        self.assertEqual(tiktok.call_args.args[2], 'Main line\nmore #a')  # an empty separate box falls back to the main one
        self.assertEqual(publish_x.call_args.args[2], 'Only for X #kept'); self.assertTrue(publish_x.call_args.kwargs['keep_tags'])

    def test_tiktok_goes_to_drafts_unless_direct_posting_is_chosen(self):
        calls = []

        def http(method, url, **kwargs):
            calls.append(url)
            if url.endswith('/status/fetch/'):
                return Response(200, {}, b'{"data":{"status":"SEND_TO_USER_INBOX"}}')
            return Response(200, {}, b'{"data":{"upload_url":"https://up","publish_id":"p"},"error":{"code":"ok"}}')
        tt = self.link('tiktok', 't1', 'Tok')
        with patch.object(social_publish, 'http', http):
            first = social_publish.publish_to_accounts(str(self.video), [tt['id']], 'Win')[tt['id']]
            self.assertIn('TikTok inbox', first['detail']); self.assertIn('/inbox/video/init/', calls[0]); self.assertEqual(len(calls), 3)
            calls.clear(); store.update(lambda d: d.update(tiktok_direct=True))
            second = social_publish.publish_to_accounts(str(self.video), [tt['id']], 'Win')[tt['id']]
        self.assertIn('Published directly', second['detail']); self.assertNotIn('inbox', ''.join(calls))

    def test_tiktok_pieces_follow_the_rules(self):
        self.assertEqual(social_publish.tiktok_pieces(4_194_304), (4_194_304, 1))
        for size in (20_000_000, 50_000_123, 64_000_001, 121_329_853, 999_999_999, 4_000_000_000):
            chunk, count = social_publish.tiktok_pieces(size)
            self.assertEqual(count, size // chunk); self.assertTrue(1 <= count <= 1000)
            self.assertTrue(5 * 1024 * 1024 <= chunk <= 64_000_000); self.assertLessEqual(size - chunk * (count - 1), 128_000_000)
        with self.assertRaisesRegex(ValueError, '4 GB'):
            social_publish.tiktok_pieces(4_000_000_001)

    def test_pieces_reach_a_real_server_whole_and_in_order(self):
        """Over a real socket: exact bytes and ranges, live progress, and a retry after a server error."""
        import http.server, random, threading
        got, ranges, hiccup = bytearray(), [], [True]

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_PUT(self):
                body = self.rfile.read(int(self.headers['Content-Length']))
                if len(ranges) == 1 and hiccup:
                    hiccup.clear(); self.send_response(503); self.send_header('Content-Length', '0'); self.end_headers(); return
                got.extend(body); ranges.append(self.headers['Content-Range'])
                self.send_response(206); self.send_header('Content-Length', '0'); self.end_headers()

            def log_message(self, *_):
                pass
        server = http.server.HTTPServer(('127.0.0.1', 0), Handler); threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        data = random.Random(1).randbytes(25_000_007); self.video.write_bytes(data); real = social_publish.http; init = {}

        def http_(method, url, **kwargs):
            if method == 'PUT':
                return real(method, url, **kwargs)
            if url.endswith('/status/fetch/'):
                return Response(200, {}, b'{"data":{"status":"SEND_TO_USER_INBOX"}}')
            init.update(kwargs['json_body']['source_info'])
            return Response(200, {}, json.dumps({'data': {'upload_url': f'http://127.0.0.1:{server.server_port}/', 'publish_id': 'p'}}).encode())
        seen = []
        with patch.object(social_publish, 'http', http_):
            social_publish.publish_tiktok('t', self.video, 'Win', sent=lambda done, total: seen.append((done, total)), sleep=lambda _: None)
        self.assertEqual((init['chunk_size'], init['total_chunk_count']), (10_000_000, 2))
        self.assertEqual(ranges, ['bytes 0-9999999/25000007', 'bytes 10000000-25000006/25000007'])
        self.assertEqual(bytes(got), data); self.assertEqual(seen[0], (0, len(data))); self.assertEqual(seen[-1], (len(data), len(data)))
        self.assertGreater(len(seen), 50)

    def test_tiktok_reports_a_refused_video(self):
        def http(method, url, **kwargs):
            if url.endswith('/status/fetch/'):
                return Response(200, {}, b'{"data":{"status":"FAILED","fail_reason":"frame_rate_check_failed"}}')
            return Response(200, {}, b'{"data":{"upload_url":"https://up","publish_id":"p"}}')
        with patch.object(social_publish, 'http', http), self.assertRaisesRegex(ValueError, 'frame rate check failed'):
            social_publish.publish_tiktok('t', self.video, 'Win', sleep=lambda _: None)

    def test_instagram_sends_pieces_and_publishes_once(self):
        offsets, published = [], []

        def http(method, url, **kwargs):
            if url == 'https://up':
                offsets.append((int(kwargs['headers']['offset']), len(kwargs['content']), kwargs['headers']['file_size']))
                last = sum(offsets[-1][:2]) == 25
                return Response(200 if last else 206, {}, b'{}')
            if url.endswith('/media_publish'):
                published.append(1); return Response(200, {}, b'{"id":"9"}')
            if url.endswith('/9'):
                return Response(200, {}, b'{"permalink":"https://www.instagram.com/reel/x/"}')
            return Response(200, {}, b'{"id":"C","uri":"https://up","status_code":"FINISHED"}')
        self.video.write_bytes(b'v' * 25)
        with patch.object(social_publish, 'http', http), patch.object(social_publish, 'INSTAGRAM_PIECE', 10):
            result = social_publish.publish_instagram('t', 'ig', self.video, 'Win', sleep=lambda _: None)
        self.assertEqual(offsets, [(0, 10, '25'), (10, 10, '25'), (20, 5, '25')])
        self.assertEqual((len(published), result['post_url']), (1, 'https://www.instagram.com/reel/x/'))

    def test_instagram_waits_past_the_processing_error_and_the_request_limit(self):
        states = [b'{"status_code":"IN_PROGRESS"}', b'{"error":{"code":4,"is_transient":true,"message":"limit"}}', b'{"status_code":"FINISHED"}']
        waits, published = [], []

        def http(method, url, **kwargs):
            if url == 'https://up':
                return Response(400, {}, b'{"debug_info":{"type":"ProcessingFailedError"}}')
            if url.endswith('/media_publish'):
                published.append(1); return Response(200, {}, b'{"id":"9"}')
            if url.endswith('/C'):
                return Response(200, {}, states.pop(0))
            return Response(200, {}, b'{"id":"C","uri":"https://up"}')
        with patch.object(social_publish, 'http', http):
            social_publish.publish_instagram('t', 'ig', self.video, 'Win', sleep=waits.append)
            self.assertEqual((published, waits[-1]), ([1], 60.0))
            states.append(b'{"status_code":"ERROR","status":"Error: bad codec"}')
            with self.assertRaisesRegex(ValueError, 'bad codec'):
                social_publish.publish_instagram('t', 'ig', self.video, 'Win', sleep=waits.append)
        self.assertEqual(published, [1])

    def test_x_billing_errors_are_explained(self):
        problem = json.dumps({'type': 'https://api.x.com/2/problems/credits-depleted', 'title': 'Credits depleted', 'status': 402}).encode()
        self.assertIn('out of API credits', str(social_publish._x_failure(Response(402, {}, problem), 'X post creation failed')))
        self.assertIn('spending limit', str(social_publish._x_failure(Response(429, {}, b'{"type":"https://api.x.com/2/problems/spend-cap-reached"}'), 'x')))
        self.assertIn('(500)', str(social_publish._x_failure(Response(500, {}, b'oops'), 'X post creation failed')))

    def test_account_check_marks_revoked_sign_ins_and_reads_x_credits(self):
        store.set_keys({'youtube_client_id': 'g', 'youtube_client_secret': 's', 'x_client_id': 'x'})
        old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)).isoformat()
        yt = self.link('youtube', 'c1', 'Stale', refresh_token='r', expires_at=old)
        fine = self.link('youtube', 'c2', 'Fine'); x = self.link('x', 'u1', 'Tri')

        def http(method, url, **kwargs):
            if 'oauth2.googleapis.com/token' in url:
                return Response(400, {}, b'{"error":"invalid_grant"}')
            if 'usage/credits' in url:
                return Response(200, {}, b'{"data":{"total_balance":4.214,"prepaid_balance":4.214,"free_balance":0,"free_grants":[]}}')
            return Response(200, {}, b'{"items":[{"id":"c2"}]}')
        with patch.object(social_oauth, 'http', http):
            results = social_oauth.check_accounts()
        self.assertEqual(results[yt['id']]['status'], 'relink')
        self.assertEqual((results[fine['id']]['status'], results[x['id']]['credits']), ('ok', 4.21))
        data = store.load()
        self.assertTrue(social_oauth.needs_relink(store.account(data, yt['id'])))
        self.assertFalse(social_oauth.check_due(store.account(data, fine['id'])))  # trusted for a while
        with patch.object(social_oauth, 'http', side_effect=OSError('offline')):
            self.assertEqual(social_oauth.check_account(fine['id'])['status'], 'unknown')
        # relinking the expired account (Add Account) is not refused as a duplicate
        meta = {'access_token': 'new', 'channel_id': 'c1'}
        again = social_oauth.store_account('youtube', meta, '@stale', 'Stale', '', add_mode=True)
        self.assertNotIn('health', again)

    def test_revoked_meta_token_needs_relink(self):
        acc = self.link('facebook', 'p1', 'Page')
        with patch.object(social_oauth, 'http', return_value=Response(400, {}, b'{"error":{"code":190,"message":"expired"}}')):
            self.assertEqual(social_oauth.check_account(acc['id'])['status'], 'relink')

class Window(QMainWindow):
    def __init__(self):
        super().__init__(); self.setStatusBar(QStatusBar()); self.started = []

    def start_worker(self, worker):
        self.started.append(worker)


class WindowTests(Vault):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        from kinetic_cut import social_ui
        self.ui = social_ui
        self.window = Window()
        self.controller = social_ui.SocialController(self.window)
        self.controller.timer.stop()

    def tearDown(self):
        self.controller.server.stop(); self.window.deleteLater(); self.app.processEvents()
        super().tearDown()

    def texts(self, widget):
        return [w.text() for w in widget.findChildren(QLabel) if w.isVisibleTo(widget)] + \
               [w.text() for w in widget.findChildren(QPushButton) if w.isVisibleTo(widget)]

    def test_accounts_window_shows_linked_ready_and_setup_states(self):
        store.set_keys({'youtube_client_id': 'a', 'youtube_client_secret': 'b', 'x_client_id': 'c'})
        self.link('youtube', 'c1', 'Willy'); self.link('youtube', 'c2', 'Clippsta')
        dialog = self.ui.SocialAccountsDialog(self.controller)
        texts = self.texts(dialog)
        for expected in ('Social Accounts', 'API Keys Setup', 'Connect Account', '2 LINKED', 'READY', 'SETUP', '● 2 accounts linked',
                         'Disconnect', 'Add Account', 'Connect via Chrome', 'Setup API Keys', 'OAuth Ready — click Connect'):
            self.assertIn(expected, texts)
        self.assertEqual(texts.count('SETUP'), 3)  # TikTok, Instagram, Facebook have no keys
        dialog.deleteLater()

    def test_disconnect_lists_only_that_platform_and_confirms(self):
        a = self.link('youtube', 'c1', 'Willy'); self.link('youtube', 'c2', 'Clippsta'); self.link('x', 'u1', 'Tri')
        dialog = self.ui.DisconnectDialog(self.window, self.controller, 'youtube')
        texts = self.texts(dialog)
        self.assertIn('Disconnect YouTube Accounts', texts); self.assertIn('2 linked YouTube accounts', texts)
        self.assertNotIn('Tri', texts)
        with patch.object(self.ui.QDialog, 'exec', return_value=self.ui.QDialog.Accepted):
            dialog.confirm(a)
        self.assertEqual([x['display_name'] for x in store.linked(store.load(), 'youtube')], ['Clippsta'])
        self.assertIn('1 linked YouTube account', self.texts(dialog))

    def test_choose_account_toggles_and_warns_about_duplicates(self):
        a = self.link('youtube', 'c1', 'Willy'); b = self.link('youtube', 'c2', 'Clippsta')
        dialog = self.ui.ChooseAccountDialog(self.window, 'youtube', store.linked(store.load(), 'youtube'), [a['id']])
        self.assertFalse(dialog.warning.isVisibleTo(dialog))
        dialog.toggle(b['id'])
        self.assertTrue(dialog.warning.isVisibleTo(dialog))
        self.assertIn('Click an account to toggle selection (2 selected)', self.texts(dialog))

    def test_api_keys_popup_for_one_platform_saves_only_there(self):
        dialog = self.ui.ApiKeysDialog(self.window, 'instagram')
        self.assertEqual(set(dialog.fields), {'meta_app_id', 'meta_app_secret'})
        self.assertIn('Redirect URI: http://localhost:8765/api/social/oauth/facebook/callback', self.texts(dialog))
        dialog.fields['meta_app_id'].setText(' 123 '); dialog.fields['meta_app_secret'].setText('sec')
        dialog.save()
        self.assertTrue(social_oauth.configured('facebook'))
        self.assertEqual(store.load()['apis']['meta_app_id'], '123')

    def test_publish_window_selection_caption_and_post_now(self):
        a = self.link('youtube', 'c1', 'Willy'); b = self.link('youtube', 'c2', 'Clippsta'); x = self.link('x', 'u1', 'Tri')
        store.update(lambda data: data.__setitem__('hashtags', ['#xqc']))
        dialog = self.ui.PublishDialog(self.controller, 'C:/missing/Big Play.mp4', {'name': 'Big Play', 'duration': 26.4, 'width': 1080, 'height': 1920})
        texts = self.texts(dialog)
        self.assertIn('Exported Clip — Post or Schedule', texts)
        self.assertIn('Big Play • 26s • 1080×1920 9:16 MP4 Ready', texts)
        self.assertIn('2 accounts selected • 3 linked', texts)
        self.assertIn('Post Now (2)', texts); self.assertIn('Link required', texts)
        self.assertEqual(dialog.caption_text, 'Big Play #xqc #clips #twitchclips #shorts')
        dialog.toggle_platform('x')
        self.assertIn('Post Now (1)', self.texts(dialog))
        dialog.remove_tag('#clips'); self.assertNotIn('#clips', dialog.caption_text)
        dialog.tag_input.setText('Funny!'); dialog.add_tag(); self.assertTrue(dialog.caption_text.endswith('#funny'))
        dialog.post_now()
        self.assertEqual(dialog.step, 'publishing')
        worker = self.window.started[-1]
        self.assertEqual(worker.args[1], [a['id']]); self.assertIn('#funny', worker.args[2])
        dialog.published({a['id']: {'status': 'published', 'detail': 'Published directly to YouTube Shorts!', 'post_url': 'u'}})
        self.assertIn('✓ Published', self.texts(dialog))
        self.assertEqual(store.load()['hashtags'][0], '#xqc')
        self.assertNotIn(b['id'], dialog.selected)

    def test_expired_accounts_cannot_be_chosen_and_tags_are_remembered(self):
        a = self.link('youtube', 'c1', 'Willy'); b = self.link('youtube', 'c2', 'Clippsta'); x = self.link('x', 'u1', 'Tri')
        now = dt.datetime.now(dt.timezone.utc).isoformat()

        def mark(data):
            store.account(data, b['id'])['health'] = {'status': 'relink', 'checked_at': now}
            store.account(data, x['id'])['health'] = {'status': 'relink', 'checked_at': now}
        store.update(mark); store.save_selection([a['id'], b['id'], x['id']], {})
        dialog = self.ui.PublishDialog(self.controller, 'C:/missing/a.mp4', {'name': 'a', 'duration': 0, 'width': 1080, 'height': 1920})
        self.assertEqual(dialog.selected, [a['id']])
        texts = self.texts(dialog)
        self.assertIn('Relink required', texts); self.assertIn('Relink', texts); self.assertIn('1 needs relink', texts)
        dialog.toggle_platform('x'); self.assertEqual(dialog.selected, [a['id']])
        choose = self.ui.ChooseAccountDialog(self.window, 'youtube', store.linked(store.load(), 'youtube'), [a['id'], b['id']])
        self.assertEqual(choose.draft, [a['id']]); choose.toggle(b['id']); self.assertEqual(choose.draft, [a['id']])
        dialog.remove_tag('#clips'); dialog.tag_input.setText('xqc'); dialog.add_tag()
        again = self.ui.PublishDialog(self.controller, 'C:/missing/b.mp4', {'name': 'Next', 'duration': 0, 'width': 1080, 'height': 1920})
        self.assertEqual(again.hashtags, ['#twitchclips', '#shorts', '#xqc'])
        self.assertEqual(again.caption_text, 'Next #twitchclips #shorts #xqc')

    def test_saved_hashtags_add_with_the_button_or_enter_and_fill_the_next_headline(self):
        self.link('youtube', 'c1', 'Willy')
        store.update(lambda d: d.update(hashtags=['#xqc'], hashtags_saved=True))
        info = {'name': 'Clip', 'duration': 0, 'width': 1080, 'height': 1920}
        dialog = self.ui.PublishDialog(self.controller, 'C:/missing/a.mp4', info)
        dialog.setAttribute(Qt.WA_DontShowOnScreen, True); dialog.show()
        self.assertFalse(dialog.tag_add.isEnabled())
        dialog.tag_input.setText('#funny, prompt'); dialog.tag_add.click()
        self.assertEqual(dialog.hashtags, ['#xqc', '#funny', '#prompt'])
        dialog.tag_input.setText('openai'); dialog.tag_input.setFocus()
        QTest.keyClick(dialog.tag_input, Qt.Key_Return)  # Enter adds the tag and presses nothing else
        self.assertTrue(dialog.isVisible()); self.assertEqual(dialog.step, 'compose')
        self.assertEqual(dialog.caption.toPlainText(), 'Clip #xqc #funny #prompt #openai')
        dialog.remove_tag('#funny'); dialog.close()
        again = self.ui.PublishDialog(self.controller, 'C:/missing/b.mp4', {**info, 'name': 'Next'})
        self.assertEqual(again.caption.toPlainText(), 'Next #xqc #prompt #openai')

    def test_emoji_button_types_at_the_caret_and_remembers_recent_ones(self):
        from kinetic_cut.emoji_picker import EmojiPicker, search
        self.link('youtube', 'c1', 'Willy')
        dialog = self.ui.PublishDialog(self.controller, 'C:/missing/a.mp4', {'name': 'ab', 'duration': 0, 'width': 1080, 'height': 1920})
        dialog.caption.setPlainText('ab'); cursor = dialog.caption.textCursor(); cursor.setPosition(1); dialog.caption.setTextCursor(cursor)
        picker = EmojiPicker(dialog.caption, lambda w: None)
        picker.pick('😂'); picker.pick('🔥')
        self.assertEqual(dialog.caption_text, 'a😂🔥b')
        self.assertEqual(store.load()['recent_emoji'], ['🔥', '😂'])
        self.assertIn('🐐', search('goat')); self.assertEqual(search('zzzz'), [])

    def post_window(self, name='Clip'):
        return self.ui.PublishDialog(self.controller, 'C:/missing/a.mp4', {'name': name, 'duration': 0, 'width': 1080, 'height': 1920})

    def buttons(self, dialog): return [b.isEnabled() for b, _ in dialog.post_buttons]

    def test_a_social_edited_in_its_tab_stops_following_the_main_text(self):
        store.update(lambda d: d.update(hashtags=['#xqc'], hashtags_saved=True))
        self.link('youtube', 'c1', 'Willy'); self.link('x', 'u1', 'Tri'); dialog = self.post_window()
        self.assertEqual(list(dialog.tabs), ['main', 'youtube', 'x'])
        dialog.open_tab('x'); self.assertEqual(dialog.caption.toPlainText(), 'Clip'); self.assertEqual(dialog.overrides, {})  # follows, without hashtags
        self.assertTrue(dialog.main_button.isHidden()); dialog.caption.setPlainText('Just for X'); self.assertFalse(dialog.main_button.isHidden())
        dialog.open_tab('main'); dialog.caption.setPlainText('New headline'); self.assertEqual((dialog.text_for('youtube'), dialog.text_for('x')), ('New headline', 'Just for X'))
        dialog.post_now(); worker = self.window.started[-1]
        self.assertEqual((worker.args[2], worker.kwargs['captions']), ('New headline', {'x': 'Just for X'}))

    def test_own_text_can_follow_the_main_text_again_and_one_social_has_no_tabs(self):
        yt = self.link('youtube', 'c1', 'Willy'); self.link('x', 'u1', 'Tri'); dialog = self.post_window()
        dialog.open_tab('youtube'); dialog.caption.setPlainText('Own'); dialog.toggle_platform('x')
        self.assertEqual((dialog.tabs, dialog.caption.toPlainText(), dialog.chars.text()), ({}, 'Own', '3 / 100'))
        dialog.main_button.click(); self.assertEqual((dialog.overrides, dialog.caption.toPlainText()), ({}, dialog.caption_text))

    def test_youtube_title_over_100_blocks_posting_and_scheduling(self):
        store.update(lambda d: d.update(hashtags=[], hashtags_saved=True)); self.link('youtube', 'c1', 'Willy'); dialog = self.post_window()
        dialog.caption.setPlainText('a' * 100); self.assertEqual((self.buttons(dialog), dialog.over_box.isHidden()), ([True, True], True))
        dialog.caption.setPlainText('a' * 101); self.assertEqual((self.buttons(dialog), dialog.chars.text()), ([False, False], '101 / 100'))
        self.assertIn('YouTube: 1 over the 100-character title limit', dialog.over_label.text()); self.assertTrue(dialog.fit_button.isHidden())
        dialog.post_now(); dialog.go_schedule(); self.assertEqual((dialog.step, self.window.started), ('compose', []))
        dialog.step = 'schedule'; dialog.sched_date = (dt.date.today() + dt.timedelta(days=2)).isoformat(); dialog.confirm_schedule(); self.assertEqual(self.window.started, [])
        dialog.step = 'compose'; dialog.render(); dialog.caption.setPlainText('Short\n' + 'more ' * 60); self.assertEqual(self.buttons(dialog), [True, True])  # extra lines are the description
        dialog.caption.setPlainText('b' * 90 + ' #one #twotwotwo'); self.assertFalse(dialog.fit_button.isHidden()); dialog.fit_button.click()
        self.assertEqual((dialog.caption.toPlainText(), self.buttons(dialog)), ('b' * 90 + ' #one', [True, True]))

    def test_only_the_social_that_is_over_needs_its_own_text(self):
        store.update(lambda d: d.update(hashtags=[], hashtags_saved=True)); self.link('youtube', 'c1', 'Willy'); self.link('tiktok', 't1', 'Tok'); dialog = self.post_window()
        dialog.caption.setPlainText('a' * 150); self.assertEqual([dialog.tabs[p].property('tab') for p in ('main', 'youtube', 'tiktok')], ['open', 'over', 'idle'])
        self.assertEqual(dialog.tabs['youtube'].count.text(), '150/100'); dialog.edit_button.click(); dialog.caption.setPlainText('Short title')
        self.assertEqual(self.buttons(dialog), [True, True]); self.assertEqual(dialog.text_for('tiktok'), 'a' * 150)
        dialog.toggle_platform('youtube'); self.assertEqual(self.buttons(dialog), [True, True])

    def test_x_limit_follows_the_plan_and_ignores_main_hashtags(self):
        store.update(lambda d: d.update(hashtags=[], hashtags_saved=True)); x = self.link('x', 'u1', 'Tri'); dialog = self.post_window()
        dialog.caption.setPlainText('a' * 280 + ' #xqc #funny'); self.assertEqual((self.buttons(dialog), dialog.chars.text()), ([True, True], '280 / 280'))
        dialog.caption.setPlainText('a' * 281); self.assertEqual(self.buttons(dialog), [False, False])
        with patch.object(social_oauth, 'http', lambda method, url, **k: Response(200, {}, b'{"data":{"subscription_type":"PremiumPlus","total_balance":1}}')):
            self.assertTrue(social_oauth.check_due(store.account(store.load(), x['id']))); social_oauth.check_account(x['id'])
        dialog.accounts_changed(); self.assertEqual((self.buttons(dialog), dialog.chars.text()), ([True, True], '281 / 25,000'))
        with patch.object(social_oauth, 'http', side_effect=AssertionError('read again')): social_oauth._x_plan(store.account(store.load(), x['id']), {})  # once a week

    def test_the_plan_is_kept_when_an_account_is_linked(self):
        self.assertEqual(self.link('x', 'u2', 'Paid', x_plan='PremiumPlus', x_plan_at='2026-12-22T00:00:00+00:00')['x_plan'], 'PremiumPlus')

    def test_text_is_counted_the_way_each_social_counts(self):
        from kinetic_cut.social_text import length, limit
        self.assertEqual([length('x', t) for t in ('hey', '😂😂', 'see https://example.com/a/very/long/address', '日本', '👨‍👩‍👧', '❤️')], [3, 4, 27, 4, 2, 2])
        self.assertEqual((length('youtube', 'Headline\nmore words #tag'), length('youtube', ' '), length('tiktok', '😂')), (13, 0, 2))
        self.assertEqual([limit(p) for p in ('youtube', 'x', 'tiktok', 'instagram', 'facebook')], [100, 280, 2200, 2200, 2200])
        self.assertEqual([limit('x', [dict(x_plan=p) for p in plans]) for plans in (['Premium'], ['PremiumPlus', 'None'])], [25000, 280])

    def test_a_long_x_post_is_sent_whole_for_a_paid_account(self):
        sent = []

        def http(method, url, **kwargs):
            sent.append((url, kwargs.get('json_body'))); return Response(200, {}, b'{"data":{"id":"1"}}')
        with tempfile.TemporaryDirectory() as folder, patch.object(social_publish, 'http', http):
            video = Path(folder) / 'a.mp4'; video.write_bytes(b'x'); social_publish.publish_x('tok', video, 'a' * 900, sleep=lambda _: None, max_length=25000)
        self.assertEqual(len(sent[-1][1]['text']), 900)

    def test_upload_progress_moves_without_rebuilding_the_window(self):
        tt = self.link('tiktok', 't1', 'Tok')
        dialog = self.ui.PublishDialog(self.controller, 'C:/missing/a.mp4', {'name': 'a', 'duration': 0, 'width': 1080, 'height': 1920})
        dialog.publish_accounts = [tt]; dialog.step = 'publishing'; dialog.progress = {tt['id']: {'status': 'uploading', 'detail': 'Starting'}}; dialog.render()
        detail, bar, pill = dialog.upload_rows[tt['id']]
        dialog.on_progress(tt['id'], {'status': 'uploading', 'percent': 45, 'detail': 'Uploading to TikTok: 55 of 121 MB'})
        self.assertIs(dialog.upload_rows[tt['id']][1], bar)
        self.assertEqual((bar.value(), pill.text(), detail.text()), (45, '45%', 'Uploading to TikTok: 55 of 121 MB'))
        dialog.on_progress(tt['id'], {'status': 'uploading', 'percent': 100, 'detail': 'Processing on TikTok...'})
        self.assertEqual(pill.text(), 'Processing')
        dialog.on_progress(tt['id'], {'status': 'failed', 'detail': 'No'}); self.assertEqual(dialog.upload_rows, {})

    def test_tiktok_draft_choice_is_on_first_and_remembered(self):
        self.link('tiktok', 't1', 'Tok'); info = {'name': 'a', 'duration': 0, 'width': 1080, 'height': 1920}
        dialog = self.ui.PublishDialog(self.controller, 'C:/missing/a.mp4', info)
        self.assertTrue(dialog.tiktok_draft.isChecked()); dialog.tiktok_draft.setChecked(False)
        self.assertTrue(store.load()['tiktok_direct'])
        self.assertFalse(self.ui.PublishDialog(self.controller, 'C:/missing/a.mp4', info).tiktok_draft.isChecked())

    def test_schedule_step_refuses_past_times(self):
        self.link('youtube', 'c1', 'Willy')
        dialog = self.ui.PublishDialog(self.controller, 'C:/missing/a.mp4', {'name': 'a', 'duration': 0, 'width': 1080, 'height': 1920})
        dialog.go_schedule(); self.assertEqual(dialog.step, 'schedule')
        dialog.sched_date = dt.date.today().isoformat(); dialog.sched_time = '00:00'
        dialog.confirm_schedule()
        self.assertIn('already passed', dialog.error)
        self.assertEqual(self.window.started, [])

    def test_render_and_post_opens_the_post_window_for_finished_jobs(self):
        from kinetic_cut.workspace import DeliveryPage
        opened = []
        page = SimpleNamespace(jobs=[dict(state='Complete', output='a.mp4', post_after=True, project=None),
                                     dict(state='Failed', output='b.mp4', post_after=True),
                                     dict(state='Complete', output='c.mp4')],
                               window=SimpleNamespace(socials=SimpleNamespace(open_publish=lambda path, info: opened.append((path, info)))))
        page.post_job = lambda job: DeliveryPage.post_job(page, job)
        DeliveryPage.post_rendered(page)
        self.assertEqual([path for path, _ in opened], ['a.mp4'])
        self.assertFalse(any('post_after' in job for job in page.jobs))

    def test_theme_tints_exist_for_every_theme(self):
        from kinetic_cut.theme import PALETTES
        for palette in PALETTES.values():
            for name in ('accent', 'success', 'warning', 'danger'):
                self.assertTrue(palette[name + '_soft'].startswith('rgba('))
                self.assertTrue(palette[name + '_line'].startswith('rgba('))


if __name__ == '__main__':
    unittest.main()
