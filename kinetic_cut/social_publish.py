"""Direct uploads to YouTube Shorts, TikTok, Instagram Reels, Facebook Reels and X (port of live-clipping).

Each publisher takes a finished MP4 and returns {'ok', 'external_id', 'post_url', 'scheduled_natively', 'detail'}.
YouTube and Facebook can schedule on the platform itself. TikTok, Instagram and X posts scheduled for later
are kept in the local vault and published by Kinetic Cut while it is open.
"""
from __future__ import annotations

import datetime as dt
import logging
import re
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from . import social_store as store
from .social_oauth import GRAPH, FilePart, ensure_valid_access_token, http

UPLOAD_TIMEOUT = 300.0
INSTAGRAM_PIECE = 20 * 1024 * 1024


# A hashtag may directly follow an emoji or punctuation ("😂#xqc") but not a letter, digit, & or / (links). "#1" is no hashtag.
HASHTAG = re.compile(r'(?<![\w&/#])#(?=\w*[^\W\d])\w+')


def hashtags_in(text: str) -> list[str]:
    """Every hashtag once, as first written."""
    return list({tag.lower(): tag for tag in reversed(HASHTAG.findall(str(text or '')))}.values())[::-1]


def remove_hashtag(text: str, tag: str) -> str:
    """The text without this hashtag. Line breaks are kept."""
    cleaned = HASHTAG.sub(lambda m: '' if m.group().lower() == tag.lower() else m.group(), str(text or ''))
    return '\n'.join(re.sub(r'[ \t]{2,}', ' ', line).strip() for line in cleaned.split('\n')).strip()


def strip_hashtags_for_x(text: str) -> str:
    """The text without its hashtags. Line breaks the user typed are kept."""
    cleaned = HASHTAG.sub('', str(text or ''))
    lines = [re.sub(r'[ \t]{2,}', ' ', line).strip() for line in cleaned.split('\n')]
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()


def youtube_text(caption: str, cut: bool = True) -> tuple[str, str]:
    """The box as a Short's (title, description). Nothing is added that is not in the box.

    The title is the headline line with the box's hashtags, each once. The description stays empty unless the
    user typed more lines of text, which cannot fit in a one-line title. cut=False keeps a title over 100 characters."""
    lines = [line.strip() for line in str(caption or '').split('\n')]
    first = next((i for i, line in enumerate(lines) if strip_hashtags_for_x(line)), None)
    tags = hashtags_in(caption)
    if first is None:
        return ' '.join(tags)[:100 if cut else None] or 'Highlight Clip', ''
    seen: set[str] = set()

    def once(match):
        new = match.group().lower() not in seen; seen.add(match.group().lower())
        return match.group() if new else ''
    title = ' '.join(HASHTAG.sub(once, lines[first]).split())
    title = ' '.join([title, *(t for t in tags if t.lower() not in seen)])
    if cut and len(title) > 100:  # YouTube's limit: shorten the words, then keep the hashtags that fit
        title = ' '.join(strip_hashtags_for_x(lines[first]).split())
        if len(title) > 74 and tags:
            title = title[:71].rstrip() + '...'
        for tag in tags:
            if len(title) + 1 + len(tag) <= 100:
                title += ' ' + tag
        title = title[:100]
    rest = '\n'.join(lines[first + 1:]).strip()
    return title, rest if strip_hashtags_for_x(rest) else ''


def clean_tag(raw: str) -> str:
    clean = re.sub(r'\W', '', str(raw or '')).lower()
    return f'#{clean}' if clean else ''


def default_hashtags(remembered: list[str]) -> list[str]:
    """The last post's tags (streamer first), topped up the way live-clipping does."""
    tags: list[str] = []
    for raw in remembered or []:
        tag = clean_tag(raw)
        if tag and tag not in tags:
            tags.append(tag)
    for raw in ('clips', 'twitchclips', 'shorts'):
        tag = clean_tag(raw)
        if len(tags) < 6 and tag not in tags:
            tags.append(tag)
    return tags[:7]


def _error(r, fallback: str) -> str:
    data = r.json()
    if isinstance(data, dict):
        err = data.get('error')
        if isinstance(err, dict) and err.get('message'):
            return str(err['message'])
    return fallback


def _quiet(done: int, total: int) -> None:
    """Default progress listener: nobody is watching."""


def _send(method: str, url: str, video: Path, headers: dict, sent, start: int = 0, length: int | None = None):
    """One request carrying the file, or part of it, straight from disk. sent(done, total) counts the whole file."""
    size = video.stat().st_size
    with FilePart(video, start, length, lambda done: sent(start + done, size)) as body:
        return http(method, url, headers=headers, content=body, timeout=UPLOAD_TIMEOUT)


def _send_piece(method: str, url: str, video: Path, headers: dict, sent, start: int, length: int, sleep, received=lambda reply: 0):
    """_send, tried again after a dropped connection or a server error. received(reply) says how far the platform
    already got, for a piece that arrived although its answer was lost."""
    for attempt in range(4):
        if attempt:
            sleep(2.0 * attempt)
        try:
            reply = _send(method, url, video, headers, sent, start, length)
        except OSError as exc:
            reply, problem = None, exc
        if reply is not None and (reply.status_code < 500 and reply.status_code != 416 or received(reply) >= start + length):
            return reply
    if reply is None:
        raise ValueError(f'The connection dropped during the upload: {problem}')
    return reply


def publish_youtube(token, video: Path, caption, publish_at: dt.datetime | None = None, sent=_quiet) -> dict:
    size = video.stat().st_size
    yt_title, yt_desc = youtube_text(caption)
    status: dict[str, Any] = {'selfDeclaredMadeForKids': False}
    native = False
    if publish_at and publish_at > dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=2):
        status['privacyStatus'] = 'private'
        status['publishAt'] = publish_at.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'); native = True
    else:
        status['privacyStatus'] = 'public'
    init = http('POST', 'https://www.googleapis.com/upload/youtube/v3/videos', params={'uploadType': 'resumable', 'part': 'snippet,status'},
                headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json; charset=UTF-8',
                         'X-Upload-Content-Length': str(size), 'X-Upload-Content-Type': 'video/mp4'},
                json_body={'snippet': {'title': yt_title, 'description': yt_desc, 'categoryId': '20'}, 'status': status}, timeout=60)
    if init.status_code >= 400:
        raise ValueError(f'YouTube upload init failed ({init.status_code}): {init.text[:220]}')
    location = next((v for k, v in init.headers.items() if k.lower() == 'location'), '')
    if not location:
        raise ValueError('YouTube did not return a resumable upload Location header.')
    up = _send('PUT', location, video, {'Authorization': f'Bearer {token}', 'Content-Type': 'video/mp4'}, sent)
    if up.status_code >= 400:
        raise ValueError(f'YouTube video upload failed ({up.status_code}): {up.text[:220]}')
    vid = up.json().get('id', '')
    return {'ok': True, 'external_id': vid, 'post_url': f'https://youtube.com/shorts/{vid}' if vid else 'https://studio.youtube.com/',
            'scheduled_natively': native,
            'detail': f"Scheduled natively on YouTube for {status['publishAt']}" if native else 'Published directly to YouTube Shorts!'}


def tiktok_pieces(size: int) -> tuple[int, int]:
    """(chunk_size, total_chunk_count) by TikTok's rules: pieces of 5-64 MB, the count rounded down, and the
    last piece (up to 128 MB) also takes the remainder. A small video goes whole."""
    if size > 4_000_000_000:
        raise ValueError('TikTok accepts videos up to 4 GB.')
    if size < 20_000_000:
        return size, 1
    chunk = min(60_000_000, max(10_000_000, size // 100))
    return chunk, size // chunk


def _tiktok_received(reply) -> int:
    """Bytes TikTok says it has, from its Content-Range answer (bytes 0-LAST/TOTAL)."""
    value = next((v for k, v in reply.headers.items() if k.lower() == 'content-range'), '')
    found = re.search(r'-(\d+)/', value)
    return int(found[1]) + 1 if found else 0


def _tiktok_outcome(headers, publish_id, sleep) -> str:
    """TikTok checks the video after the upload: its final status, or '' when it is still busy or does not say."""
    for _ in range(40):
        r = http('POST', 'https://open.tiktokapis.com/v2/post/publish/status/fetch/', headers=headers, json_body={'publish_id': publish_id}, timeout=30)
        data = (r.json() if r.status_code < 400 else {}).get('data') or {}
        status = data.get('status', '')
        if status == 'FAILED':
            raise ValueError(f"TikTok refused the video: {str(data.get('fail_reason') or 'no reason given').replace('_', ' ')}")
        if status not in ('PROCESSING_UPLOAD', 'PROCESSING_DOWNLOAD'):
            return status
        sleep(3.0)
    return ''


def publish_tiktok(token, video: Path, caption, draft: bool = True, sent=_quiet, sleep=time.sleep) -> dict:
    """To the TikTok inbox, where the user finishes the post, or straight to the profile with draft=False.
    TikTok keeps direct posts private until it has audited the developer app."""
    size = video.stat().st_size
    chunk, count = tiktok_pieces(size)
    source = {'source': 'FILE_UPLOAD', 'video_size': size, 'chunk_size': chunk, 'total_chunk_count': count}
    headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json; charset=UTF-8'}
    inbox = draft
    if not draft:
        r = http('POST', 'https://open.tiktokapis.com/v2/post/publish/video/init/', headers=headers, json_body={
            'post_info': {'title': (caption or 'Highlight Clip')[:2200], 'privacy_level': 'PUBLIC_TO_EVERYONE',
                          'disable_duet': False, 'disable_comment': False, 'disable_stitch': False,
                          'brand_content_toggle': False, 'brand_organic_toggle': False}, 'source_info': source}, timeout=60)
        data = r.json() if r.content else {}
        code = (data.get('error') or {}).get('code', '')
        inbox = r.status_code >= 400 or (code and code != 'ok')  # refused, as for unaudited apps: use the inbox instead
    if inbox:
        r2 = http('POST', 'https://open.tiktokapis.com/v2/post/publish/inbox/video/init/', headers=headers, json_body={'source_info': source}, timeout=60)
        data = r2.json() if r2.content else {}
        code2 = (data.get('error') or {}).get('code', '')
        if r2.status_code >= 400 or (code2 and code2 != 'ok'):
            raise ValueError(f"TikTok upload init failed: {(data.get('error') or {}).get('message') or r2.text[:200]}")
    upload_url = (data.get('data') or {}).get('upload_url', '')
    publish_id = (data.get('data') or {}).get('publish_id', '')
    if not upload_url:
        raise ValueError('TikTok did not return an upload_url.')
    for index in range(count):
        start = index * chunk
        end = size if index == count - 1 else start + chunk
        up = _send_piece('PUT', upload_url, video, {'Content-Type': 'video/mp4', 'Content-Range': f'bytes {start}-{end - 1}/{size}'},
                         sent, start, end - start, sleep, _tiktok_received)
        if up.status_code == 403:
            raise ValueError('TikTok closed the upload: its link only lasts one hour. Post again.')
        if up.status_code >= 400 and _tiktok_received(up) < end:
            raise ValueError(f'TikTok upload failed at piece {index + 1} of {count} ({up.status_code}): {up.text[:200]}')
    sent(size, size)
    outcome = _tiktok_outcome(headers, publish_id, sleep)
    return {'ok': True, 'external_id': publish_id, 'post_url': 'https://www.tiktok.com/tiktokstudio/content', 'scheduled_natively': False,
            'detail': ('Published directly to TikTok!' if not inbox else
                       'Sent to your TikTok inbox. Open TikTok, paste the caption and publish it there.' if outcome == 'SEND_TO_USER_INBOX' else
                       'Uploaded. TikTok is still processing it; the draft will appear in your TikTok inbox.')}


def _instagram_ready(token, container, sleep) -> None:
    """Wait until Instagram has processed the video. Checks get rarer: Meta limits an app's requests per hour."""
    waited, pause = 0.0, 5.0
    while waited < 900:
        sleep(pause); waited += pause; pause = min(20.0, pause + 2.5)
        st = http('GET', f'{GRAPH}/{container}', params={'fields': 'status_code,status', 'access_token': token}, timeout=30)
        data = st.json() if st.content else {}
        state = data.get('status_code', '')
        if state == 'FINISHED':
            return
        if state in ('ERROR', 'EXPIRED'):
            raise ValueError(f"Instagram rejected the video: {data.get('status') or state}")
        problem = data.get('error') or {}
        if problem and not problem.get('is_transient') and st.status_code < 500:
            raise ValueError(f'Instagram stopped answering about the video: {_error(st, st.text[:200])}')
        if problem.get('code') == 4:
            pause = 60.0  # the hourly request limit; it frees up bit by bit
    raise ValueError('Instagram was still processing the video after 15 minutes, so it was not published. Try again later.')


def publish_instagram(token, ig_user_id, video: Path, caption, sleep=time.sleep, sent=_quiet) -> dict:
    if not ig_user_id:
        raise ValueError('Missing Instagram Business/Creator Account ID — reconnect Instagram in Socials Linking.')
    size = video.stat().st_size
    c = http('POST', f'{GRAPH}/{ig_user_id}/media', params={'media_type': 'REELS', 'upload_type': 'resumable',
                                                          'caption': (caption or '')[:2200], 'access_token': token}, timeout=60)
    c_data = c.json()
    if c.status_code >= 400 or 'id' not in c_data:
        raise ValueError(f"Instagram container init failed: {_error(c, c.text[:200])}")
    container = c_data['id']
    upload_uri = c_data.get('uri') or f'https://rupload.facebook.com/ig-api-upload/v27.0/{container}'
    for start in range(0, size, INSTAGRAM_PIECE):
        up = _send_piece('POST', upload_uri, video, {'Authorization': f'OAuth {token}', 'offset': str(start), 'file_size': str(size)},
                         sent, start, min(INSTAGRAM_PIECE, size - start), sleep)
        # The last piece is answered only after about 40 s of processing, and for longer videos often with
        # ProcessingFailedError while Instagram carries on. The container's own status decides then.
        if up.status_code >= 400 and not (start + INSTAGRAM_PIECE >= size and 'ProcessingFailedError' in up.text):
            raise ValueError(f'Instagram video upload failed ({up.status_code}): {up.text[:200]}')
    sent(size, size)
    _instagram_ready(token, container, sleep)
    pub = http('POST', f'{GRAPH}/{ig_user_id}/media_publish', params={'creation_id': container, 'access_token': token}, timeout=60)
    pub_data = pub.json()
    if pub.status_code >= 400 or 'id' not in pub_data:
        raise ValueError(f"Instagram publish failed: {_error(pub, pub.text[:200])}")
    try:
        link = http('GET', f"{GRAPH}/{pub_data['id']}", params={'fields': 'permalink', 'access_token': token}, timeout=30).json().get('permalink')
    except OSError:
        link = ''  # the post is live either way
    return {'ok': True, 'external_id': pub_data['id'], 'post_url': link or 'https://www.instagram.com/', 'scheduled_natively': False,
            'detail': 'Published directly to Instagram Reels!'}


def publish_facebook(page_token, page_id, video: Path, description, publish_at: dt.datetime | None = None, sent=_quiet) -> dict:
    if not page_id:
        raise ValueError('Missing Facebook Page ID — reconnect Facebook in Socials Linking.')
    size = video.stat().st_size
    start = http('POST', f'{GRAPH}/{page_id}/video_reels', params={'upload_phase': 'start', 'access_token': page_token}, timeout=60)
    s_data = start.json()
    if start.status_code >= 400 or 'video_id' not in s_data:
        raise ValueError(f"Facebook Reels init failed: {_error(start, start.text[:200])}")
    video_id = s_data['video_id']
    upload_url = s_data.get('upload_url') or f'https://rupload.facebook.com/video-upload/v27.0/{video_id}'
    up = _send('POST', upload_url, video, {'Authorization': f'OAuth {page_token}', 'offset': '0', 'file_size': str(size),
                                           'Content-Type': 'application/octet-stream'}, sent)
    if up.status_code >= 400:
        raise ValueError(f'Facebook Reels upload failed ({up.status_code}): {up.text[:200]}')
    native = bool(publish_at and publish_at > dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=11))
    params: dict[str, Any] = {'upload_phase': 'finish', 'video_id': video_id, 'description': (description or '')[:2200], 'access_token': page_token}
    if native:
        params.update(video_state='SCHEDULED', scheduled_publish_time=int(publish_at.timestamp()))
    else:
        params['video_state'] = 'PUBLISHED'
    fin = http('POST', f'{GRAPH}/{page_id}/video_reels', params=params, timeout=60)
    fin_data = fin.json()
    if fin.status_code >= 400 or not fin_data.get('success', True):
        raise ValueError(f"Facebook Reels finish failed: {_error(fin, fin.text[:200])}")
    return {'ok': True, 'external_id': video_id, 'post_url': f'https://www.facebook.com/reel/{video_id}', 'scheduled_natively': native,
            'detail': 'Scheduled natively on Facebook Page Reels!' if native else 'Published directly to Facebook Page Reels!'}


X_BILLING = {'credits-depleted': 'Your X developer account is out of API credits, so X refused the post. Add credits in the X Developer Console, then post again.',
             'spend-cap-reached': 'Your X developer account reached its spending limit, so X refused the post. Raise the limit in the X Developer Console, then post again.',
             'usage-capped': 'Your X developer account reached its usage cap, so X refused the post. Check the X Developer Console.'}


def _x_failure(r, what: str) -> ValueError:
    """X's pay-per-use billing errors in plain words; anything else with its status and text."""
    body = r.json() if r.content else {}
    kind = str((body or {}).get('type') or '') if isinstance(body, dict) else ''
    for key, message in X_BILLING.items():
        if kind.endswith(key) or key in r.text[:2000]:
            return ValueError(message)
    if r.status_code == 402:
        return ValueError(X_BILLING['credits-depleted'])
    return ValueError(f'{what} ({r.status_code}): {r.text[:220]}')


def publish_x(token, video: Path, text, sleep=time.sleep, keep_tags=False, sent=_quiet, max_length: int = 280) -> dict:
    blob = video.read_bytes(); size = len(blob)
    headers = {'Authorization': f'Bearer {token}'}
    init = http('POST', 'https://api.x.com/2/media/upload/initialize', headers=headers,
                json_body={'media_category': 'tweet_video', 'media_type': 'video/mp4', 'total_bytes': size}, timeout=60)
    if init.status_code >= 400:
        raise _x_failure(init, 'X media upload init failed')
    body = init.json()
    media_id = (body.get('data') or {}).get('id') or body.get('media_id_string', '')
    if not media_id:
        raise ValueError('X did not return a media_id.')
    chunk = 4 * 1024 * 1024
    for index, offset in enumerate(range(0, size, chunk)):
        part = http('POST', f'https://api.x.com/2/media/upload/{media_id}/append', headers=headers, data={'segment_index': str(index)},
                    files={'media': ('clip.mp4', blob[offset:offset + chunk], 'video/mp4')}, timeout=UPLOAD_TIMEOUT)
        if part.status_code >= 400:
            raise _x_failure(part, f'X media chunk {index} failed')
        sent(min(size, offset + chunk), size)
    fin = http('POST', f'https://api.x.com/2/media/upload/{media_id}/finalize', headers=headers, timeout=60)
    if fin.status_code >= 400:
        raise _x_failure(fin, 'X media finalize failed')
    info = (fin.json().get('data') or fin.json()).get('processing_info')
    for _ in range(30):
        if not info or info.get('state') == 'succeeded':
            break
        if info.get('state') == 'failed':
            raise ValueError(f'X video processing failed: {info}')
        sleep(max(2.0, min(10.0, float(info.get('check_after_secs', 3)))))
        st = http('GET', 'https://api.x.com/2/media/upload', headers=headers, params={'command': 'STATUS', 'media_id': media_id}, timeout=30)
        info = (st.json().get('data') or st.json()).get('processing_info') if st.status_code == 200 else None
    tweet = http('POST', 'https://api.x.com/2/tweets', headers=headers,
                 json_body={'text': ((str(text).strip() if keep_tags else strip_hashtags_for_x(text)) or 'Highlight Clip')[:max_length], 'media': {'media_ids': [str(media_id)]}}, timeout=60)
    if tweet.status_code >= 400:
        raise _x_failure(tweet, 'X post creation failed')
    tid = (tweet.json().get('data') or {}).get('id', '')
    return {'ok': True, 'external_id': tid, 'post_url': f'https://x.com/i/status/{tid}' if tid else 'https://x.com/home',
            'scheduled_natively': False, 'detail': 'Published directly to X!'}


# ---------------------------------------------------------------- one post to many accounts

def _remember(acc: dict, entry: dict, caption: str, video: Path, when: dt.datetime | None) -> None:
    """Post history for Analytics. The post is already online, so a history problem must never report it as failed."""
    try:
        from .social_stats import record
        record(acc, entry['external_id'], entry['post_url'], caption, str(video),
               when.timestamp() if when and entry['status'] == 'scheduled_cloud' else None)
    except Exception:
        logging.getLogger(__name__).warning('Could not add the post to the history', exc_info=True)


def _watch(account_id: str, plat: str, progress):
    """sent(done, total) for one upload, passed on as a progress entry whenever the whole percent changes."""
    last = [-1]

    def sent(done, total):
        percent = int(done * 100 / total) if total else 100
        if percent != last[0]:
            last[0] = percent
            detail = (f'Processing on {store.LABELS[plat]}...' if done >= total else
                      f'Uploading to {store.LABELS[plat]}: {done / 1e6:.0f} of {total / 1e6:.0f} MB')
            progress(account_id, {'platform': plat, 'status': 'uploading', 'percent': percent, 'detail': detail})
    return sent


def publish_to_accounts(video: str, account_ids: list[str], caption: str, *,
                        schedule_at: dt.datetime | None = None, native_only: bool = False,
                        progress: Callable[[str, dict], None] = lambda *_: None, captions: dict | None = None) -> dict[str, dict]:
    """Upload to each account. With native_only, only YouTube and Facebook upload now (cloud scheduling);
    the others are reported 'scheduled' for the local publisher. Returns {account_id: entry}.

    captions: optional {platform: text} from the post window's separate boxes. A platform with its own box
    gets that text exactly as written; the others get the main box (X without its hashtags)."""
    captions = {k: v for k, v in (captions or {}).items() if str(v or '').strip()}
    from .social_text import limit
    path = Path(video)
    results: dict[str, dict] = {}
    data = store.load()
    for account_id in account_ids:
        acc = store.account(data, account_id)
        plat = acc['platform'] if acc else ''
        name = (acc.get('display_name') or acc.get('username')) if acc else 'Account'
        if not acc or not acc.get('access_token'):
            results[account_id] = {'platform': plat, 'status': 'failed', 'detail': f'{name} is not OAuth-connected. Reconnect in Socials Linking.'}
            progress(account_id, results[account_id]); continue
        if native_only and plat not in ('youtube', 'facebook'):
            results[account_id] = {'platform': plat, 'status': 'scheduled', 'detail': 'Queued for the Kinetic Cut auto-publisher'}
            progress(account_id, results[account_id]); continue
        progress(account_id, {'platform': plat, 'status': 'uploading', 'detail': f'Uploading MP4 to {store.LABELS[plat]} ({name})...'})
        try:
            if not path.is_file():
                raise ValueError('The exported MP4 is no longer on disk. Render it again first.')
            acc = ensure_valid_access_token(account_id)
            token = acc['access_token']
            when = schedule_at if native_only else None
            sent = _watch(account_id, plat, progress)
            own = plat in captions
            caption_for = captions.get(plat, caption)
            if plat == 'youtube':
                res = publish_youtube(token, path, caption_for, when, sent=sent)
            elif plat == 'tiktok':
                res = publish_tiktok(token, path, caption_for, draft=not data.get('tiktok_direct'), sent=sent)
            elif plat == 'instagram':
                res = publish_instagram(token, acc.get('ig_user_id', ''), path, caption_for, sent=sent)
            elif plat == 'facebook':
                res = publish_facebook(acc.get('page_access_token') or token, acc.get('page_id', ''), path, caption_for, when, sent=sent)
            else:
                res = publish_x(token, path, caption_for, keep_tags=own, sent=sent, max_length=limit('x', [acc]))
            entry = {'platform': plat, 'status': 'scheduled_cloud' if res.get('scheduled_natively') else 'published',
                     'detail': res.get('detail', 'Published!'), 'post_url': res.get('post_url', ''), 'external_id': res.get('external_id', '')}
            _remember(acc, entry, caption_for, path, when)
        except Exception as exc:  # each account fails on its own
            entry = {'platform': plat, 'status': 'failed', 'detail': str(exc)}
        results[account_id] = entry
        progress(account_id, entry)
    return results


def schedule_post(video: str, account_ids: list[str], caption: str, when: dt.datetime,
                  progress: Callable[[str, dict], None] = lambda *_: None, captions: dict | None = None) -> dict:
    """Schedule now: YouTube/Facebook on their cloud, the rest kept locally until due."""
    results = publish_to_accounts(video, account_ids, caption, schedule_at=when, native_only=True, progress=progress, captions=captions)
    post = {'id': uuid.uuid4().hex, 'video': str(video), 'account_ids': list(account_ids), 'caption': caption,
            'captions': dict(captions or {}),
            'scheduled_for': when.astimezone(dt.timezone.utc).isoformat(), 'created_at': store.now_iso(),
            'status': 'scheduled' if any(r['status'] in ('scheduled', 'scheduled_cloud') for r in results.values()) else 'failed',
            'per_account': results}
    store.update(lambda data: data['scheduled'].append(post))
    return post


def due_posts(now: dt.datetime | None = None) -> list[dict]:
    now = now or dt.datetime.now(dt.timezone.utc)
    return [p for p in store.load()['scheduled'] if p.get('status') == 'scheduled'
            and dt.datetime.fromisoformat(p['scheduled_for']) <= now]


def run_due_post(post_id: str) -> dict | None:
    """Publish the locally queued accounts of one due post. Cloud-scheduled ones are marked published."""
    claimed: dict = {}

    def claim(data):
        post = next((p for p in data['scheduled'] if p['id'] == post_id and p.get('status') == 'scheduled'), None)
        if post:
            post['status'] = 'publishing'; claimed.update(post)
    store.update(claim)
    if not claimed:
        return None
    waiting = [a for a, r in claimed['per_account'].items() if r.get('status') == 'scheduled']
    results = publish_to_accounts(claimed['video'], waiting, claimed['caption'], captions=claimed.get('captions')) if waiting else {}

    def finish(data):
        post = next((p for p in data['scheduled'] if p['id'] == post_id), None)
        if not post:
            return
        for account_id, entry in post['per_account'].items():
            if entry.get('status') == 'scheduled_cloud':
                entry.update(status='published', detail='Published on schedule via platform cloud!')
        post['per_account'].update(results)
        ok = any(r.get('status') == 'published' for r in post['per_account'].values())
        post['status'] = 'published' if ok else 'failed'
        post['published_at'] = store.now_iso()
        claimed.update(post)
    store.update(finish)
    return claimed
