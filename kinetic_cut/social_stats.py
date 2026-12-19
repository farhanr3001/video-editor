"""History of posts made with Kinetic Cut and their public numbers over time (views, likes, comments, shares).

Kept in a small database beside the linked accounts on this PC. It holds no keys or sign-in tokens.
YouTube, TikTok, Instagram and Facebook numbers are free to read. X charges its API account per post read, so X
is only read when the user asks for it or switches on the daily update.
"""
from __future__ import annotations

import datetime as dt
import re
import sqlite3
import threading
from contextlib import contextmanager

from . import social_store as store
from .social_oauth import GRAPH, ensure_valid_access_token, http

METRICS = ('views', 'likes', 'comments', 'shares')
X_READ_PRICE = .005  # USD per post read, X pay-per-use list price; repeat reads the same UTC day are normally free
FRESH = 900          # seconds before opening the page reads the free platforms again
_lock = threading.RLock()

SCHEMA = '''
CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY, platform TEXT, account_id TEXT, account_key TEXT, account_name TEXT,
 post_key TEXT, url TEXT, title TEXT, caption TEXT, video TEXT, posted_at REAL, checked_at REAL DEFAULT 0, state TEXT DEFAULT '',
 views INTEGER, likes INTEGER, comments INTEGER, shares INTEGER, UNIQUE(platform, post_key));
CREATE TABLE IF NOT EXISTS snaps(post_id INTEGER, at REAL, views INTEGER, likes INTEGER, comments INTEGER, shares INTEGER,
 PRIMARY KEY(post_id, at));
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
'''


@contextmanager
def database():
    with _lock:
        folder = store.folder(); folder.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(folder / 'analytics.db', timeout=10)
        try:
            db.row_factory = sqlite3.Row; db.executescript(SCHEMA)
            with db:
                yield db
        finally:
            db.close()


def now() -> float:
    return dt.datetime.now(dt.timezone.utc).timestamp()


def setting(key: str, default: str = '') -> str:
    with database() as db:
        row = db.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
    return row['value'] if row else default


def set_setting(key: str, value: str) -> None:
    with database() as db:
        db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (key, str(value)))


# ---------------------------------------------------------------- history

def headline(caption: str) -> str:
    return next((line.strip() for line in str(caption or '').split('\n') if line.strip()), 'Untitled post')


def record(acc: dict, post_key: str, url: str, caption: str, video: str = '', posted_at: float | None = None) -> None:
    """Remember one post made here. The same post is never stored twice."""
    if not post_key:
        return
    with database() as db:
        db.execute('INSERT OR IGNORE INTO posts(platform,account_id,account_key,account_name,post_key,url,title,caption,video,posted_at) '
                   'VALUES(?,?,?,?,?,?,?,?,?,?)',
                   (acc['platform'], acc['id'], acc.get('external_account_id', ''), acc.get('display_name') or acc.get('username') or '',
                    str(post_key), url, headline(caption), caption, str(video), posted_at or now()))


def import_scheduled() -> None:
    """Scheduled posts made before the history existed."""
    data = store.load()
    for post in data['scheduled']:
        for account_id, entry in (post.get('per_account') or {}).items():
            acc = store.account(data, account_id)
            if acc and entry.get('external_id') and entry.get('status') in ('published', 'scheduled_cloud'):
                when = dt.datetime.fromisoformat(post.get('scheduled_for') or post['created_at']).timestamp()
                text = (post.get('captions') or {}).get(acc['platform']) or post['caption']
                record(acc, entry['external_id'], entry.get('post_url', ''), text, post['video'], when)


def forget(post_id: int) -> None:
    """Stop tracking a post. The post itself stays online."""
    with database() as db:
        db.execute('DELETE FROM posts WHERE id=?', (post_id,)); db.execute('DELETE FROM snaps WHERE post_id=?', (post_id,))


def posts() -> list[dict]:
    """Every tracked post, newest first, each with its 'history': [(time, {metric: value})]."""
    with database() as db:
        rows = [dict(r, history=[]) for r in db.execute('SELECT * FROM posts ORDER BY posted_at DESC')]
        by_id = {r['id']: r for r in rows}
        for s in db.execute('SELECT * FROM snaps ORDER BY at'):
            if s['post_id'] in by_id:
                by_id[s['post_id']]['history'].append((s['at'], {m: s[m] for m in METRICS}))
    return rows


def save_numbers(post_id: int, numbers: dict, at: float | None = None) -> None:
    at = at or now(); values = [numbers.get(m) for m in METRICS]
    with database() as db:
        last = db.execute('SELECT * FROM snaps WHERE post_id=? ORDER BY at DESC LIMIT 1', (post_id,)).fetchone()
        # An unchanged number only needs its first and latest time, so quiet posts do not grow the file.
        before = db.execute('SELECT * FROM snaps WHERE post_id=? ORDER BY at DESC LIMIT 1 OFFSET 1', (post_id,)).fetchone()
        if last and before and all(last[m] == before[m] == v for m, v in zip(METRICS, values)):
            db.execute('DELETE FROM snaps WHERE post_id=? AND at=?', (post_id, last['at']))
        db.execute('INSERT OR REPLACE INTO snaps VALUES(?,?,?,?,?,?)', (post_id, at, *values))
        db.execute("UPDATE posts SET views=?,likes=?,comments=?,shares=?,checked_at=?,state='' WHERE id=?", (*values, at, post_id))


def set_state(post_id: int, state: str) -> None:
    with database() as db:
        db.execute('UPDATE posts SET state=?, checked_at=? WHERE id=?', (state, now(), post_id))


# ---------------------------------------------------------------- reading the platforms

def _int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _ask(method: str, url: str, label: str, **kwargs) -> dict:
    reply = http(method, url, timeout=20, **kwargs)
    if reply.status_code >= 400:
        raise ValueError(f'{label} refused to share numbers ({reply.status_code}): {reply.text[:160]}')
    return reply.json()


def _youtube(token: str, rows: list[dict]) -> dict[int, dict | None]:
    found = {}
    for start in range(0, len(rows), 50):
        batch = rows[start:start + 50]
        data = _ask('GET', 'https://www.googleapis.com/youtube/v3/videos', 'YouTube', headers={'Authorization': f'Bearer {token}'},
                    params={'part': 'statistics', 'id': ','.join(r['post_key'] for r in batch)})
        stats = {v['id']: v.get('statistics') or {} for v in data.get('items') or []}
        for r in batch:
            s = stats.get(r['post_key'])
            found[r['id']] = None if s is None else dict(views=_int(s.get('viewCount')), likes=_int(s.get('likeCount')), comments=_int(s.get('commentCount')))
    return found


def _x(token: str, rows: list[dict]) -> dict[int, dict | None]:
    found = {}
    for start in range(0, len(rows), 100):
        batch = rows[start:start + 100]
        data = _ask('GET', 'https://api.x.com/2/tweets', 'X', headers={'Authorization': f'Bearer {token}'},
                    params={'ids': ','.join(r['post_key'] for r in batch), 'tweet.fields': 'public_metrics'})
        stats = {t['id']: t.get('public_metrics') or {} for t in data.get('data') or []}
        for r in batch:
            s = stats.get(r['post_key'])
            found[r['id']] = None if s is None else dict(views=_int(s.get('impression_count')), likes=_int(s.get('like_count')),
                                                         comments=_int(s.get('reply_count')),
                                                         shares=(_int(s.get('retweet_count')) or 0) + (_int(s.get('quote_count')) or 0))
    return found


def _tiktok(token: str, rows: list[dict]) -> dict[int, dict | None]:
    head = {'Authorization': f'Bearer {token}'}; found = {}; ready = {}
    for r in rows:
        key = r['post_key']
        if not key.isdigit():  # TikTok gives the public post number only once the post has passed its review
            reply = _ask('POST', 'https://open.tiktokapis.com/v2/post/publish/status/fetch/', 'TikTok', headers=head, json_body={'publish_id': key})
            ids = (reply.get('data') or {}).get('publicaly_available_post_id') or []  # spelled this way by TikTok
            if not ids:
                continue
            key = str(ids[0])
            with database() as db:
                db.execute('UPDATE OR IGNORE posts SET post_key=? WHERE id=?', (key, r['id']))
        ready[key] = r['id']
    keys = list(ready)
    for start in range(0, len(keys), 20):
        data = _ask('POST', 'https://open.tiktokapis.com/v2/video/query/', 'TikTok', headers=head,
                    params={'fields': 'id,view_count,like_count,comment_count,share_count'}, json_body={'filters': {'video_ids': keys[start:start + 20]}})
        stats = {str(v['id']): v for v in (data.get('data') or {}).get('videos') or []}
        for key in keys[start:start + 20]:
            s = stats.get(key)
            found[ready[key]] = None if s is None else {m: _int(s.get(f'{m[:-1]}_count')) for m in METRICS}
    return found


def _insights(data: dict) -> dict:
    """Meta's list of named metrics as {name: number}; a split total is added up."""
    result = {}
    for metric in data.get('data') or []:
        value = (metric.get('total_value') or (metric.get('values') or [{}])[0]).get('value')
        result[metric.get('name')] = sum(v for v in value.values() if isinstance(v, (int, float))) if isinstance(value, dict) else value
    return result


def _instagram(token: str, rows: list[dict]) -> dict[int, dict | None]:
    found = {}
    for r in rows:
        media = _ask('GET', f"{GRAPH}/{r['post_key']}", 'Instagram', params={'fields': 'like_count,comments_count', 'access_token': token})
        numbers = dict(likes=_int(media.get('like_count')), comments=_int(media.get('comments_count')))
        extra = http('GET', f"{GRAPH}/{r['post_key']}/insights", params={'metric': 'views,shares', 'access_token': token}, timeout=20)
        if extra.status_code < 400:  # needs the instagram_manage_insights permission
            more = _insights(extra.json()); numbers.update(views=_int(more.get('views')), shares=_int(more.get('shares')))
        found[r['id']] = numbers
    return found


def _facebook(token: str, rows: list[dict]) -> dict[int, dict | None]:
    found = {}
    for r in rows:
        # Needs the read_insights permission. Facebook reports comments and shares of a Reel together, split by kind.
        data = _ask('GET', f"{GRAPH}/{r['post_key']}/video_insights", 'Facebook', params={
            'metric': 'blue_reels_play_count,post_video_likes_by_reaction_type,post_video_social_actions', 'access_token': token})
        by_name = {m.get('name'): (m.get('values') or [{}])[0].get('value') for m in data.get('data') or []}
        social = by_name.get('post_video_social_actions'); social = {k.lower(): v for k, v in social.items()} if isinstance(social, dict) else {}
        numbers = _insights(data)
        found[r['id']] = dict(views=_int(numbers.get('blue_reels_play_count')), likes=_int(numbers.get('post_video_likes_by_reaction_type')),
                              comments=_int(social.get('comment')), shares=_int(social.get('share')))
    return found


READERS = {'youtube': _youtube, 'tiktok': _tiktok, 'instagram': _instagram, 'facebook': _facebook, 'x': _x}


def x_cost(rows: list[dict] | None = None) -> float:
    """Likely price in USD of reading X now: posts not read yet this UTC day."""
    today = dt.datetime.now(dt.timezone.utc).date()
    unread = [r for r in (posts() if rows is None else rows) if r['platform'] == 'x' and r['posted_at'] <= now()
              and dt.datetime.fromtimestamp(r['checked_at'] or 0, dt.timezone.utc).date() != today]
    return len(unread) * X_READ_PRICE


def refresh(platforms=None, force: bool = False) -> dict:
    """Read new numbers. Returns {'updated': count, 'errors': {platform: text}}.

    Without `platforms`: every free platform, and X once a day if its daily update is on (posts of the last 30 days)."""
    import_scheduled()
    daily_x = platforms is None and setting('x_daily') == '1' and setting('x_day') != dt.datetime.now(dt.timezone.utc).date().isoformat()
    wanted = set(platforms) if platforms is not None else {p for p in store.PLATFORMS if p != 'x'} | ({'x'} if daily_x else set())
    moment = now(); groups: dict[tuple[str, str], list[dict]] = {}
    data = store.load(); errors: dict[str, str] = {}; updated = 0
    for r in posts():
        if r['platform'] not in wanted or r['posted_at'] > moment:
            continue
        if r['platform'] == 'x' and daily_x and r['posted_at'] < moment - 30 * 86400:
            continue
        if not force and r['platform'] != 'x' and moment - (r['checked_at'] or 0) < FRESH:
            continue
        acc = store.account(data, r['account_id']) or next((a for a in store.linked(data, r['platform']) if a.get('external_account_id') == r['account_key']), None)
        if acc is None:
            errors.setdefault(r['platform'], f"{store.LABELS[r['platform']]}: {r['account_name'] or 'an account'} is not linked any more.")
            continue
        groups.setdefault((r['platform'], acc['id']), []).append(r)
    for (platform, account_id), rows in groups.items():
        try:
            acc = ensure_valid_access_token(account_id)
            token = acc.get('page_access_token') or acc['access_token'] if platform in ('facebook', 'instagram') else acc['access_token']
            for post_id, numbers in READERS[platform](token, rows).items():
                if numbers is None:
                    set_state(post_id, 'missing')
                else:
                    save_numbers(post_id, numbers, moment); updated += 1
            if platform == 'x':
                set_setting('x_day', dt.datetime.now(dt.timezone.utc).date().isoformat())
        except Exception as exc:  # one platform or account never stops the others
            errors[platform] = str(exc) or f'Could not reach {store.LABELS[platform]}.'
    set_setting('refreshed', str(moment))
    return {'updated': updated, 'errors': errors}


# ---------------------------------------------------------------- adding an earlier post by its link

def parse_link(url: str) -> tuple[str, str]:
    text = str(url or '').strip()
    if match := re.search(r'(?:youtube\.com/(?:shorts/|live/|watch\?(?:[^#\s]*&)?v=)|youtu\.be/)([\w-]{11})(?![\w-])', text):
        return 'youtube', match.group(1)
    if match := re.search(r'(?:^|//|\.)(?:x|twitter)\.com/(?:i|\w+)/(?:web/)?status/(\d+)', text):
        return 'x', match.group(1)
    raise ValueError('Paste a link to a YouTube video or Short, or to an X post.')


def add_link(url: str) -> str:
    """Track a post made before the history existed. Only posts of linked accounts. Returns its title."""
    platform, key = parse_link(url); label = store.LABELS[platform]
    accounts = store.linked(store.load(), platform)
    if not accounts:
        raise ValueError(f'Link the {label} account first.')
    token = ensure_valid_access_token(accounts[0]['id'])['access_token']; head = {'Authorization': f'Bearer {token}'}
    if platform == 'youtube':
        items = _ask('GET', 'https://www.googleapis.com/youtube/v3/videos', label, headers=head, params={'part': 'snippet', 'id': key}).get('items') or []
        info = items[0]['snippet'] if items else {}
        owner, title, made, link = info.get('channelId'), info.get('title', ''), info.get('publishedAt'), f'https://youtube.com/shorts/{key}'
    else:
        info = _ask('GET', 'https://api.x.com/2/tweets', label, headers=head, params={'ids': key, 'tweet.fields': 'created_at,author_id'}).get('data') or []
        info = info[0] if info else {}
        owner, title, made, link = info.get('author_id'), info.get('text', ''), info.get('created_at'), f'https://x.com/i/status/{key}'
    if not info:
        raise ValueError(f'{label} could not find that post.')
    acc = next((a for a in accounts if str(a.get('external_account_id')) == str(owner)), None)
    if acc is None:
        raise ValueError(f'That post is not from one of your linked {label} accounts.')
    record(acc, key, link, title, '', dt.datetime.fromisoformat(made.replace('Z', '+00:00')).timestamp())
    return headline(title)


# ---------------------------------------------------------------- numbers for the page

def value_at(post: dict, metric: str, at: float) -> float | None:
    """The metric at a moment: 0 when posted, straight lines between readings, the last reading afterwards."""
    points = [(post['posted_at'], 0)] + [(t, n[metric]) for t, n in post['history'] if n[metric] is not None and t > post['posted_at']]
    if len(points) == 1:
        return None
    if at < points[0][0]:
        return 0
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        if at <= t1:
            return v0 + (v1 - v0) * (at - t0) / (t1 - t0)
    return points[-1][1]


def total(rows: list[dict], metric: str) -> int | None:
    values = [r[metric] for r in rows if r[metric] is not None]
    return sum(values) if values else None


def gained(rows: list[dict], metric: str, seconds: float = 86400, moment: float | None = None) -> int | None:
    """What the metric grew by lately, from posts with a reading old enough to tell (or posted since)."""
    moment = moment or now(); since = moment - seconds; sums = []
    for r in rows:
        if r[metric] is None:
            continue
        first = next((t for t, n in r['history'] if n[metric] is not None), None)
        if r['posted_at'] >= since or (first is not None and first <= since):
            sums.append(r[metric] - (value_at(r, metric, since) or 0))
    return round(sum(sums)) if sums else None


def engagement(rows: list[dict]) -> float | None:
    """Likes, comments and shares per hundred views, over posts whose views are known."""
    known = [r for r in rows if r['views']]
    views = sum(r['views'] for r in known)
    return 100 * sum((r[m] or 0) for r in known for m in METRICS[1:]) / views if views else None


def series(rows: list[dict], metric: str, start: float, end: float, steps: int = 80) -> list[tuple[float, float]]:
    """The combined total over time, ready to draw."""
    rows = [r for r in rows if r[metric] is not None]
    if not rows or end <= start:
        return []
    return [(t, sum(value_at(r, metric, t) or 0 for r in rows)) for t in (start + (end - start) * i / (steps - 1) for i in range(steps))]


def weekdays(rows: list[dict]) -> list[tuple[int, float | None]]:
    """(posts, average views per post) for Monday to Sunday, by local posting day."""
    days: list[list[int]] = [[] for _ in range(7)]
    for r in rows:
        if r['views'] is not None:
            days[dt.datetime.fromtimestamp(r['posted_at']).weekday()].append(r['views'])
    return [(len(d), sum(d) / len(d) if d else None) for d in days]
