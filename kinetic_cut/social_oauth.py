"""OAuth 2.0 linking for YouTube, TikTok, Instagram, Facebook and X (port of live-clipping's social_oauth).

Linking opens the platform's sign-in page in the default browser. A small local web server listens on
127.0.0.1:8765 only while a sign-in is pending, on the same redirect addresses live-clipping registered,
so developer apps set up for live-clipping keep working unchanged.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import html
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

from . import social_store as store

PORT = 8765
BACKEND_BASE_URL = f'http://127.0.0.1:{PORT}'
# Meta refuses plain http redirects except to localhost by that name.
META_BASE_URL = f'http://localhost:{PORT}'
GRAPH = 'https://graph.facebook.com/v27.0'

OAUTH_META: dict[str, dict[str, str]] = {
    'youtube': {
        'label': 'YouTube Shorts', 'title': 'YouTube Shorts (Google Cloud — YouTube Data API v3)',
        'portal_url': 'https://console.cloud.google.com/apis/credentials',
        'setup_hint': 'Enable YouTube Data API v3 in Google Cloud, create an OAuth 2.0 Web Client ID, add the Redirect URI below, and add your Gmail under Test Users.',
        'key_hint': 'Enable YouTube Data API v3 → create an OAuth 2.0 Web Client ID → add the Redirect URI below → add your Gmail under Test Users. Supports direct Shorts upload & cloud scheduling (even with PC off).',
        'id_key': 'youtube_client_id', 'secret_key': 'youtube_client_secret',
        'id_placeholder': 'Google OAuth Client ID (xxxx.apps.googleusercontent.com)', 'secret_placeholder': 'Google OAuth Client Secret',
    },
    'tiktok': {
        'label': 'TikTok', 'title': 'TikTok (Content Posting API v2)',
        'portal_url': 'https://developers.tiktok.com/apps/',
        'setup_hint': 'Create a TikTok Developer App with Platform = Desktop (Web rejects localhost/127.0.0.1), enable Login Kit + Content Posting API (video.upload, video.publish), and register the Redirect URI below under Login Kit -> Desktop.',
        'key_hint': 'Enable Login Kit + Content Posting API (video.upload, video.publish) and add the Redirect URI below.',
        'id_key': 'tiktok_client_key', 'secret_key': 'tiktok_client_secret',
        'id_placeholder': 'TikTok Client Key', 'secret_placeholder': 'TikTok Client Secret',
    },
    'instagram': {
        'label': 'Instagram Reels', 'title': 'Instagram Reels & Facebook Reels (Meta App)',
        'portal_url': 'https://developers.facebook.com/apps/',
        'setup_hint': 'Uses your Meta App ID & Secret (shared with Facebook). Requires an Instagram Creator/Business account linked to a Facebook Page.',
        'key_hint': 'One Meta App powers both Instagram Creator/Business Reels and Facebook Page Reels via direct resumable upload. Add both Redirect URIs under Facebook Login.',
        'id_key': 'meta_app_id', 'secret_key': 'meta_app_secret',
        'id_placeholder': 'Meta App ID', 'secret_placeholder': 'Meta App Secret',
    },
    'facebook': {
        'label': 'Facebook Reels', 'title': 'Instagram Reels & Facebook Reels (Meta App)',
        'portal_url': 'https://developers.facebook.com/apps/',
        'setup_hint': 'Create a Meta Developer App with Facebook Login for Business & Pages API permissions (pages_manage_posts). Publishes Reels to your Facebook Page.',
        'key_hint': 'One Meta App powers both Instagram Creator/Business Reels and Facebook Page Reels via direct resumable upload. Add both Redirect URIs under Facebook Login.',
        'id_key': 'meta_app_id', 'secret_key': 'meta_app_secret',
        'id_placeholder': 'Meta App ID', 'secret_placeholder': 'Meta App Secret',
    },
    'x': {
        'label': 'X', 'title': 'X (Developer Portal — OAuth 2.0)',
        'portal_url': 'https://developer.x.com/en/portal/dashboard',
        'setup_hint': 'Create an X Developer App with OAuth 2.0 User Authentication enabled (Read & Write) and register the Redirect URI below.',
        'key_hint': 'Enable User Authentication (OAuth 2.0, Read and Write) and register the Redirect URI below.',
        'id_key': 'x_client_id', 'secret_key': 'x_client_secret',
        'id_placeholder': 'X OAuth 2.0 Client ID', 'secret_placeholder': 'X OAuth 2.0 Client Secret (optional for Public PKCE)',
    },
}


# ---------------------------------------------------------------- HTTP (standard library only)

@dataclass
class Response:
    status_code: int
    headers: dict[str, str] = field(default_factory=dict)
    content: bytes = b''

    @property
    def text(self) -> str:
        return self.content.decode('utf-8', 'replace')

    def json(self) -> Any:
        try:
            return json.loads(self.content or b'{}')
        except ValueError:
            return {}


class FilePart:
    """Part of a file as a request body: read from disk while it is sent, reporting the bytes already handed over."""

    def __init__(self, path, start: int = 0, length: int | None = None, sent=None):
        self.file = open(path, 'rb'); self.file.seek(0, 2)
        self.length = self.file.tell() - start if length is None else length
        self.file.seek(start); self.left = self.length; self.sent = sent

    def __len__(self):
        return self.length

    def read(self, amount: int = -1) -> bytes:
        if self.sent:
            self.sent(self.length - self.left)
        block = self.file.read(self.left if amount < 0 else min(self.left, max(amount, 65536)))
        self.left -= len(block)
        return block

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.file.close()


def http(method: str, url: str, *, params=None, data=None, json_body=None, headers=None, content: bytes | FilePart | None = None,
         files=None, timeout: float = 30.0) -> Response:
    if params:
        url += ('&' if '?' in url else '?') + urllib.parse.urlencode(params)
    headers = dict(headers or {})
    body = content
    if isinstance(content, FilePart):
        headers['Content-Length'] = str(len(content))
    if json_body is not None:
        body = json.dumps(json_body).encode('utf-8')
        headers.setdefault('Content-Type', 'application/json')
    elif files is not None:
        boundary = 'kc' + secrets.token_hex(12)
        parts = []
        for name, value in (data or {}).items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
        for name, (filename, blob, mime) in files.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                         f'Content-Type: {mime}\r\n\r\n'.encode() + blob + b'\r\n')
        body = b''.join(parts) + f'--{boundary}--\r\n'.encode()
        headers['Content-Type'] = f'multipart/form-data; boundary={boundary}'
    elif data is not None:
        body = urllib.parse.urlencode(data).encode('utf-8')
        headers.setdefault('Content-Type', 'application/x-www-form-urlencoded')
    if body is None and method in ('POST', 'PUT'):
        body = b''
    request = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return Response(reply.status, dict(reply.headers.items()), reply.read())
    except urllib.error.HTTPError as error:
        return Response(error.code, dict(error.headers.items()) if error.headers else {}, error.read() or b'')


# ---------------------------------------------------------------- configuration

def redirect_uri(platform: str) -> str:
    base = META_BASE_URL if platform in ('instagram', 'facebook') else BACKEND_BASE_URL
    return f'{base}/api/social/oauth/{platform}/callback'


def credentials(platform: str, data: dict | None = None) -> tuple[str, str]:
    apis = (data or store.load())['apis']
    meta = OAUTH_META.get(platform)
    if not meta:
        return '', ''
    return str(apis.get(meta['id_key']) or '').strip(), str(apis.get(meta['secret_key']) or '').strip()


def configured(platform: str, data: dict | None = None) -> bool:
    cid, secret = credentials(platform, data)
    # X public PKCE clients can work with client_id only, all others need both.
    return bool(cid and (secret or platform == 'x'))


def make_pkce(platform: str = '') -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    digest = hashlib.sha256(verifier.encode('ascii')).digest()
    if platform == 'tiktok':
        challenge = digest.hex()  # TikTok Login Kit for Desktop wants HEX SHA-256.
    else:
        challenge = base64.urlsafe_b64encode(digest).decode('ascii').rstrip('=')
    return verifier, challenge


class DuplicateSocialAccountError(ValueError):
    def __init__(self, platform: str, account_label: str):
        self.platform = platform; self.account_label = account_label
        super().__init__(f"{account_label} is already linked to Kinetic Cut. To add a different "
                         f"{store.LABELS.get(platform, platform)} account, click 'Switch account' on the login screen.")


_pending: dict[str, dict[str, Any]] = {}
_pending_lock = threading.Lock()


def build_authorize_url(platform: str, mode: str = 'connect') -> dict[str, str]:
    if platform not in OAUTH_META:
        raise ValueError(f'Unsupported platform: {platform}')
    cid, secret = credentials(platform)
    if not cid or (platform != 'x' and not secret):
        raise ValueError(f"{OAUTH_META[platform]['label']} OAuth credentials are not configured yet. "
                         'Click Setup API Keys and add your Client ID & Secret first.')
    with _pending_lock:
        cutoff = time.time() - 900.0
        for key in [k for k, v in _pending.items() if v['ts'] < cutoff]:
            _pending.pop(key, None)
        state = secrets.token_urlsafe(24)
        verifier, challenge = make_pkce(platform)
        uri = redirect_uri(platform)
        _pending[state] = {'platform': platform, 'code_verifier': verifier, 'redirect_uri': uri,
                           'mode': 'add' if mode == 'add' else 'connect', 'ts': time.time()}
    enc = urllib.parse.urlencode
    if platform == 'youtube':
        url = 'https://accounts.google.com/o/oauth2/v2/auth?' + enc({
            'client_id': cid, 'redirect_uri': uri, 'response_type': 'code',
            'scope': 'https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly',
            'access_type': 'offline', 'include_granted_scopes': 'true', 'prompt': 'consent select_account', 'state': state})
    elif platform == 'tiktok':
        url = 'https://www.tiktok.com/v2/auth/authorize/?' + enc({
            'client_key': cid, 'redirect_uri': uri, 'response_type': 'code', 'scope': 'user.info.basic,video.upload,video.publish',
            'state': state, 'code_challenge': challenge, 'code_challenge_method': 'S256'})
    elif platform == 'instagram':
        url = 'https://www.facebook.com/v27.0/dialog/oauth?' + enc({
            'client_id': cid, 'redirect_uri': uri, 'response_type': 'code',
            'scope': 'instagram_basic,instagram_content_publish,pages_show_list,pages_read_engagement', 'state': state})
    elif platform == 'facebook':
        url = 'https://www.facebook.com/v27.0/dialog/oauth?' + enc({
            'client_id': cid, 'redirect_uri': uri, 'response_type': 'code',
            'scope': 'pages_show_list,pages_read_engagement,pages_manage_posts', 'state': state})
    else:
        url = 'https://x.com/i/oauth2/authorize?' + enc({
            'client_id': cid, 'redirect_uri': uri, 'response_type': 'code',
            'scope': 'tweet.read tweet.write users.read media.write offline.access', 'state': state,
            'code_challenge': challenge, 'code_challenge_method': 'S256'})
    return {'auth_url': url, 'redirect_uri': uri, 'state': state}


# ---------------------------------------------------------------- Meta helpers (social_meta.py)

NEEDED = {'instagram': ('instagram_basic', 'instagram_content_publish', 'pages_show_list', 'pages_read_engagement'),
          'facebook': ('pages_show_list', 'pages_read_engagement', 'pages_manage_posts')}
_IG = '{id,username,name,profile_picture_url}'
PAGE_FIELDS = f'id,name,access_token,picture{{url}},instagram_business_account{_IG}'


@dataclass
class MetaAccess:
    pages: list = field(default_factory=list)
    missing: list = field(default_factory=list)
    ticked_instagram: bool = False
    errors: list = field(default_factory=list)


def _meta_get(path: str, access: MetaAccess, **params) -> dict:
    try:
        r = http('GET', f'{GRAPH}/{path}', params=params, timeout=25)
    except OSError as exc:
        access.errors.append(f'Meta could not be reached ({type(exc).__name__})'); return {}
    data = r.json()
    if r.status_code >= 400 or not isinstance(data, dict):
        err = data.get('error') if isinstance(data, dict) else None
        text = str(err.get('message') or f'HTTP {r.status_code}') if isinstance(err, dict) else f'HTTP {r.status_code}'
        if text not in access.errors:
            access.errors.append(text)
        return {}
    return data


def read_access(token: str, app_id: str, app_secret: str, platform: str) -> MetaAccess:
    access = MetaAccess()
    access.pages = list(_meta_get('me/accounts', access, fields=PAGE_FIELDS, limit='100', access_token=token).get('data') or [])
    info = _meta_get('debug_token', access, input_token=token, access_token=f'{app_id}|{app_secret}').get('data') or {}
    granted = set(info.get('scopes') or [])
    if granted:
        access.missing = [p for p in NEEDED[platform] if p not in granted]
    ids: dict[str, None] = {}
    for scope in info.get('granular_scopes') or []:
        name, targets = str(scope.get('scope') or ''), scope.get('target_ids') or []
        if name.startswith('pages_'):
            ids.update(dict.fromkeys(str(t) for t in targets))
        elif name.startswith('instagram_') and targets:
            access.ticked_instagram = True
    known = {str(p.get('id')) for p in access.pages}
    for page_id in ids:
        if page_id not in known:
            page = _meta_get(page_id, access, fields=PAGE_FIELDS, access_token=token)
            if page.get('id'):
                access.pages.append(page)
    for page in access.pages:
        if platform == 'instagram' and not page.get('instagram_business_account') and page.get('access_token'):
            own = _meta_get(str(page['id']), access, fields=f'instagram_business_account{_IG}', access_token=page['access_token'])
            if own.get('instagram_business_account'):
                page['instagram_business_account'] = own['instagram_business_account']
    return access


def explain(access: MetaAccess, platform: str) -> str:
    if access.missing:
        why = (f"These permissions were not given: {', '.join(access.missing)}. Add them in your Meta app under "
               'Use cases > Customize > Permissions, then connect again.')
    elif not access.pages:
        why = ('The login worked, but Meta gave access to no Facebook Page. A personal profile is not enough: create a '
               'Page with this account, or choose Edit access in the Facebook window and tick your Page.')
    elif platform == 'instagram':
        names = ', '.join(f"'{p.get('name') or p.get('id')}'" for p in access.pages[:5])
        ticked = '' if access.ticked_instagram else ' No Instagram account was ticked either: choose Edit access in the Facebook window and tick it.'
        why = (f'Found the Facebook Page {names}, but no Instagram account is connected to it. Being linked to your '
               f"profile in Accounts Centre is not enough: open the Page's settings > Linked accounts > Instagram.{ticked}")
    else:
        why = 'Meta gave no usable Facebook Page.'
    return why + (f" Meta said: {' / '.join(access.errors[:2])}" if access.errors else '')


# ---------------------------------------------------------------- callback: tokens and profile

def _basic(cid: str, secret: str) -> dict:
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    if secret:
        headers['Authorization'] = 'Basic ' + base64.b64encode(f'{cid}:{secret}'.encode()).decode('ascii')
    return headers


def exchange_code(platform: str, code: str, state: str) -> dict:
    """Finish a sign-in: tokens, profile, then store it. Returns the stored account."""
    with _pending_lock:
        pending = _pending.pop(state, None)
    if not pending or pending.get('platform') != platform:
        raise ValueError('OAuth session expired or invalid state token. Please click Connect again from Kinetic Cut.')
    cid, secret = credentials(platform)
    uri, verifier = pending['redirect_uri'], pending['code_verifier']
    access_token = refresh_token = username = display_name = avatar_url = ''
    expires_in = 3600
    extra: dict[str, Any] = {}
    if platform == 'youtube':
        r = http('POST', 'https://oauth2.googleapis.com/token', data={
            'client_id': cid, 'client_secret': secret, 'code': code, 'grant_type': 'authorization_code', 'redirect_uri': uri}, timeout=25)
        data = r.json()
        if r.status_code >= 400 or 'access_token' not in data:
            raise ValueError(data.get('error_description') or data.get('error') or 'Google token exchange failed')
        access_token, refresh_token = data['access_token'], data.get('refresh_token', '')
        expires_in = int(data.get('expires_in', 3600))
        prof = http('GET', 'https://www.googleapis.com/youtube/v3/channels', params={'part': 'snippet', 'mine': 'true'},
                    headers={'Authorization': f'Bearer {access_token}'}, timeout=25)
        if prof.status_code == 200:
            items = prof.json().get('items') or []
            if items:
                snip = items[0].get('snippet') or {}
                display_name = snip.get('title') or 'YouTube Channel'
                username = snip.get('customUrl') or display_name
                thumbs = snip.get('thumbnails') or {}
                avatar_url = (thumbs.get('default') or thumbs.get('medium') or {}).get('url', '')
                extra['channel_id'] = items[0].get('id', '')
        if not display_name:
            display_name, username = 'YouTube Channel', 'youtube'
    elif platform == 'tiktok':
        r = http('POST', 'https://open.tiktokapis.com/v2/oauth/token/', data={
            'client_key': cid, 'client_secret': secret, 'code': code, 'grant_type': 'authorization_code',
            'redirect_uri': uri, 'code_verifier': verifier}, timeout=25)
        data = r.json()
        if r.status_code >= 400 or 'access_token' not in data:
            raise ValueError(data.get('error_description') or data.get('message') or 'TikTok token exchange failed')
        access_token, refresh_token = data['access_token'], data.get('refresh_token', '')
        expires_in = int(data.get('expires_in', 86400)); extra['open_id'] = data.get('open_id', '')
        prof = http('GET', 'https://open.tiktokapis.com/v2/user/info/', params={'fields': 'open_id,display_name,avatar_url'},
                    headers={'Authorization': f'Bearer {access_token}'}, timeout=25)
        if prof.status_code == 200:
            u = (prof.json().get('data') or {}).get('user') or {}
            display_name = u.get('display_name') or 'TikTok Creator'; username = display_name
            avatar_url = u.get('avatar_url') or ''
        if not display_name:
            display_name, username = 'TikTok Creator', 'tiktok'
    elif platform in ('instagram', 'facebook'):
        r = http('GET', f'{GRAPH}/oauth/access_token', params={
            'client_id': cid, 'client_secret': secret, 'redirect_uri': uri, 'code': code}, timeout=25)
        data = r.json()
        if r.status_code >= 400 or 'access_token' not in data:
            err = (data.get('error') or {}).get('message') if isinstance(data.get('error'), dict) else ''
            raise ValueError(err or 'Meta token exchange failed')
        short = data['access_token']
        ll = http('GET', f'{GRAPH}/oauth/access_token', params={
            'grant_type': 'fb_exchange_token', 'client_id': cid, 'client_secret': secret, 'fb_exchange_token': short}, timeout=25)
        ll_data = ll.json() if ll.status_code == 200 else {}
        access_token = ll_data.get('access_token') or short
        expires_in = int(ll_data.get('expires_in', 5184000))
        access = read_access(access_token, cid, secret, platform)
        if platform == 'instagram':
            page = next((p for p in access.pages if p.get('instagram_business_account')), None)
            if not page:
                raise ValueError(explain(access, platform))
            ig = page['instagram_business_account']
            extra.update(ig_user_id=ig['id'], page_id=page['id'], page_access_token=page.get('access_token', access_token))
            display_name = ig.get('name') or ig.get('username') or 'Instagram Creator'
            username = f"@{ig['username']}" if ig.get('username') else display_name
            avatar_url = ig.get('profile_picture_url') or ''
        else:
            if not access.pages:
                raise ValueError(explain(access, platform))
            page = access.pages[0]
            extra.update(page_id=page['id'], page_access_token=page.get('access_token', access_token))
            display_name = page.get('name') or 'Facebook Page'; username = display_name
            avatar_url = ((page.get('picture') or {}).get('data') or {}).get('url', '')
    else:
        r = http('POST', 'https://api.x.com/2/oauth2/token', data={
            'code': code, 'grant_type': 'authorization_code', 'client_id': cid, 'redirect_uri': uri, 'code_verifier': verifier},
            headers=_basic(cid, secret), timeout=25)
        data = r.json()
        if r.status_code >= 400 or 'access_token' not in data:
            raise ValueError(data.get('error_description') or data.get('error') or 'X token exchange failed')
        access_token, refresh_token = data['access_token'], data.get('refresh_token', '')
        expires_in = int(data.get('expires_in', 7200))
        prof = http('GET', 'https://api.x.com/2/users/me', params={'user.fields': 'profile_image_url,username,name,subscription_type'},
                    headers={'Authorization': f'Bearer {access_token}'}, timeout=25)
        if prof.status_code == 200:
            u = prof.json().get('data') or {}
            display_name = u.get('name') or u.get('username') or 'X Account'
            username = f"@{u['username']}" if u.get('username') else display_name
            avatar_url = u.get('profile_image_url') or ''
            extra['x_user_id'] = u.get('id', '')
            if u.get('subscription_type'):
                extra.update(x_plan=u['subscription_type'], x_plan_at=dt.datetime.now(dt.timezone.utc).isoformat())
        if not display_name:
            display_name, username = 'X Account', 'x'
    expires_at = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=max(60, expires_in - 60))).isoformat()
    meta = {'access_token': access_token, 'refresh_token': refresh_token, 'expires_at': expires_at, **extra}
    return store_account(platform, meta, username, display_name, avatar_url, pending['mode'] == 'add')


CHECK_TTL = 600  # seconds a passed account check is trusted


def needs_relink(acc: dict) -> bool:
    return (acc.get('health') or {}).get('status') == 'relink'


def check_due(acc: dict, now: dt.datetime | None = None) -> bool:
    if acc.get('platform') == 'x' and not acc.get('x_plan'):
        return True
    health = acc.get('health') or {}
    try:
        checked = dt.datetime.fromisoformat(health['checked_at'])
    except (KeyError, TypeError, ValueError):
        return True
    age = ((now or dt.datetime.now(dt.timezone.utc)) - checked).total_seconds()
    return health.get('status') != 'ok' or age > CHECK_TTL


def _x_plan(acc: dict, bearer: dict) -> None:
    """Remember which X plan the account has: paid plans may post 25,000 characters. Read once a week, as X charges for it."""
    now = dt.datetime.now(dt.timezone.utc)
    try:
        if acc.get('x_plan') and now - dt.datetime.fromisoformat(acc['x_plan_at']) < dt.timedelta(days=7):
            return
    except (KeyError, TypeError, ValueError):
        pass
    try:
        r = http('GET', 'https://api.x.com/2/users/me', params={'user.fields': 'subscription_type'}, headers=bearer, timeout=15)
        plan = (r.json().get('data') or {}).get('subscription_type') if r.status_code == 200 else ''
    except Exception:
        return

    def change(data):
        target = store.account(data, acc['id'])
        if target is not None:
            target.update(x_plan=plan, x_plan_at=now.isoformat())
    if plan:
        store.update(change)


def _save_health(account_id: str, health: dict) -> dict:
    health = {**health, 'checked_at': dt.datetime.now(dt.timezone.utc).isoformat()}

    def change(data):
        target = store.account(data, account_id)
        if target is not None:
            target['health'] = health
    store.update(change)
    return health


def check_account(account_id: str) -> dict:
    """Is this account still usable? Refreshes an expired token, then asks the platform who it is.
    Returns {'status': 'ok' | 'relink' | 'unknown', 'detail', and for X 'credits' (USD) when X reports it}.
    'unknown' (offline, platform down) never blocks posting."""
    acc = store.account(store.load(), account_id)
    if not acc:
        return {'status': 'relink', 'detail': 'This account is no longer linked.'}
    label = store.LABELS[acc['platform']]
    relink = f'{label} sign-in expired or was revoked. Relink this account to post with it.'
    try:
        acc = ensure_valid_access_token(account_id)
    except ValueError:
        return _save_health(account_id, {'status': 'relink', 'detail': relink})
    except Exception:
        return {'status': 'unknown', 'detail': f'Could not reach {label} to check this account.'}
    plat, token = acc['platform'], acc['access_token']
    bearer = {'Authorization': f'Bearer {token}'}
    try:
        if plat == 'youtube':
            r = http('GET', 'https://www.googleapis.com/youtube/v3/channels', params={'part': 'id', 'mine': 'true'}, headers=bearer, timeout=15)
        elif plat == 'tiktok':
            r = http('GET', 'https://open.tiktokapis.com/v2/user/info/', params={'fields': 'open_id'}, headers=bearer, timeout=15)
        elif plat in ('instagram', 'facebook'):
            r = http('GET', f'{GRAPH}/me', params={'fields': 'id', 'access_token': acc.get('page_access_token') or token}, timeout=15)
        else:
            # Pay-per-use X: the credit balance doubles as the sign-in check (no paid read needed).
            r = http('GET', 'https://api.x.com/2/usage/credits', headers=bearer, timeout=15)
    except Exception:
        return {'status': 'unknown', 'detail': f'Could not reach {label} to check this account.'}
    revoked = r.status_code == 401 or (plat in ('instagram', 'facebook') and r.status_code in (400, 403)
                                         and (r.json().get('error') or {}).get('code') in (102, 190))
    if revoked:
        return _save_health(account_id, {'status': 'relink', 'detail': relink})
    health = {'status': 'ok', 'detail': ''}
    if plat == 'x' and r.status_code == 200:
        try:
            health['credits'] = round(float((r.json().get('data') or {})['total_balance']), 2)
        except (KeyError, TypeError, ValueError):
            pass
    if plat == 'x':
        _x_plan(acc, bearer)
    return _save_health(account_id, health)


def check_accounts(force: bool = False) -> dict[str, dict]:
    """Check every linked account that is due (or all with force). Returns {account_id: health}."""
    results = {}
    for acc in store.linked(store.load()):
        if force or check_due(acc):
            results[acc['id']] = check_account(acc['id'])
    return results


def store_account(platform, meta, username, display_name, avatar_url, add_mode=False) -> dict:
    ext = store.external_id(platform, meta, username, display_name)
    result: dict = {}
    duplicate = [False]

    def change(data):
        for acc in data['accounts']:
            if acc['platform'] == platform and (acc.get('external_account_id') or '') == ext and ext:
                duplicate[0] = bool(acc.get('connected', True) and acc.get('access_token')) and not needs_relink(acc)  # relinking an expired one is fine
                fresh = store.new_account(platform, ext, username, display_name, avatar_url, meta)
                fresh['id'], fresh['created_at'] = acc['id'], acc.get('created_at', fresh['created_at'])
                acc.clear(); acc.update(fresh); result.update(acc)
                return
        acc = store.new_account(platform, ext, username, display_name, avatar_url, meta)
        data['accounts'].append(acc); result.update(acc)
    store.update(change)
    if add_mode and duplicate[0]:
        raise DuplicateSocialAccountError(platform, display_name or username or store.LABELS[platform])
    return result


def ensure_valid_access_token(account_id: str) -> dict:
    """The account with a usable access token, refreshed 90 s before it expires. Returns the account."""
    data = store.load()
    acc = store.account(data, account_id)
    if not acc:
        raise ValueError('This account is no longer linked. Link it again in Socials Linking.')
    label = store.LABELS[acc['platform']]
    if not acc.get('access_token'):
        raise ValueError(f'{label} is missing an OAuth access token. Please reconnect it in Socials Linking.')
    try:
        expiry = dt.datetime.fromisoformat(str(acc.get('expires_at') or '').replace('Z', '+00:00'))
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=dt.timezone.utc)
        due = expiry <= dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=90)
    except ValueError:
        due = False
    if not due or not acc.get('refresh_token') or acc['platform'] not in ('youtube', 'tiktok', 'x'):
        return acc  # Meta long-lived tokens last 60 days without a refresh token.
    cid, secret = credentials(acc['platform'], data)
    plat, ref = acc['platform'], acc['refresh_token']
    if plat == 'youtube':
        r = http('POST', 'https://oauth2.googleapis.com/token', data={
            'client_id': cid, 'client_secret': secret, 'refresh_token': ref, 'grant_type': 'refresh_token'}, timeout=20)
        default = 3600
    elif plat == 'tiktok':
        r = http('POST', 'https://open.tiktokapis.com/v2/oauth/token/', data={
            'client_key': cid, 'client_secret': secret, 'refresh_token': ref, 'grant_type': 'refresh_token'}, timeout=20)
        default = 86400
    else:
        r = http('POST', 'https://api.x.com/2/oauth2/token', data={
            'refresh_token': ref, 'grant_type': 'refresh_token', 'client_id': cid}, headers=_basic(cid, secret), timeout=20)
        default = 7200
    body = r.json()
    if r.status_code >= 400 or 'access_token' not in body:
        raise ValueError(f'{label} token expired — please reconnect {label} in Socials Linking.')

    def change(stored):
        target = store.account(stored, account_id)
        if target is None:
            return
        target['access_token'] = body['access_token']
        if body.get('refresh_token'):
            target['refresh_token'] = body['refresh_token']
        target['expires_at'] = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=int(body.get('expires_in', default)) - 60)).isoformat()
        target['updated_at'] = store.now_iso()
        acc.update(target)
    store.update(change)
    return acc


# ---------------------------------------------------------------- the local callback server

PAGE_STYLE = ('body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#0f0f11;'
              'color:#f4f4f5;font-family:system-ui,sans-serif}.card{max-width:460px;padding:28px;border-radius:16px;'
              'background:#161619;border:1px solid %s;text-align:center}h1{font-size:18px;margin:0 0 8px;color:%s}'
              'p{font-size:13px;color:#a1a1aa;line-height:1.5;margin:0}.dot{width:44px;height:44px;border-radius:999px;'
              'background:#22c55e22;color:#4ade80;display:inline-flex;align-items:center;justify-content:center;font-size:22px;margin-bottom:12px}')


def page(title: str, heading: str, body: str, border: str, colour: str, close: bool = False, dot: bool = False) -> str:
    return (f'<!doctype html><html><head><meta charset="utf-8"><title>Kinetic Cut — {title}</title>'
            f'<style>{PAGE_STYLE % (border, colour)}</style></head><body><div class="card">'
            + ('<div class="dot">&#10003;</div>' if dot else '') + f'<h1>{heading}</h1>{body}</div>'
            + ('<script>setTimeout(()=>window.close(), 2200);</script>' if close else '') + '</body></html>')


def callback_page(platform: str, query: dict, finish: Callable[[str, str, str], dict]) -> tuple[int, str, dict]:
    """Status, HTML and the outcome for the UI: {'ok','platform','account'|'error','duplicate'}."""
    name = html.escape(store.LABELS.get(platform, platform.title()))
    code, state = (query.get('code') or [''])[0], (query.get('state') or [''])[0]
    error = (query.get('error_description') or query.get('error') or [''])[0]
    if error or not code or not state:
        msg = html.escape(error or 'Authorization was cancelled or missing code.')
        return 400, page('Connection Cancelled', f'Could not link {name}', f'<p>{msg}</p><p style="margin-top:14px">You can close this tab and return to Kinetic Cut.</p>',
                         '#2e2e36', '#f87171'), {'ok': False, 'platform': platform, 'error': error or 'Authorization was cancelled.'}
    try:
        acc = finish(platform, code, state)
        who = html.escape(acc.get('display_name') or acc.get('username') or platform)
        return 200, page(f'{name} Connected', f'{name} Connected!', f'<p>Linked <strong style="color:#fff">{who}</strong> to Kinetic Cut for direct publishing.</p>'
                         '<p style="margin-top:14px">You can close this tab and return to Kinetic Cut.</p>', '#22c55e55', '#f4f4f5', close=True, dot=True), \
            {'ok': True, 'platform': platform, 'account': store.public_account(acc)}
    except DuplicateSocialAccountError as exc:
        who = html.escape(exc.account_label)
        return 409, page('Account Already Linked', f'{name} Account Already Linked', f'<p><strong style="color:#fff">{who}</strong> is already connected to Kinetic Cut, so no duplicate was added.</p>'
                         f'<p style="margin-top:10px">{html.escape(str(exc))}</p><p style="margin-top:14px">You can close this tab and try Add Account again.</p>',
                         '#f59e0b55', '#fbbf24'), {'ok': False, 'platform': platform, 'duplicate': True, 'error': str(exc)}
    except Exception as exc:  # shown to the user in the browser and in the app
        return 400, page('OAuth Error', 'OAuth Connection Failed', f'<p>{html.escape(str(exc))}</p><p style="margin-top:14px">Check your API keys in Kinetic Cut and try again.</p>',
                         '#ef444455', '#f87171'), {'ok': False, 'platform': platform, 'error': str(exc)}


class CallbackServer:
    """Listens on 127.0.0.1:8765 while sign-ins are pending; stops itself 15 minutes after the last one."""

    def __init__(self, on_result: Callable[[dict], None], finish=exchange_code, port: int = PORT):
        self.on_result, self.finish, self.port = on_result, finish, port
        self.server: ThreadingHTTPServer | None = None
        self.deadline = 0.0
        self.lock = threading.Lock()

    def ensure_running(self) -> None:
        with self.lock:
            self.deadline = time.monotonic() + 900
            if self.server:
                return
            owner = self

            class Handler(BaseHTTPRequestHandler):
                def log_message(self, *args):  # never log addresses: they hold codes
                    pass

                def do_GET(self):
                    parsed = urllib.parse.urlparse(self.path)
                    parts = parsed.path.strip('/').split('/')
                    if len(parts) == 5 and parts[:3] == ['api', 'social', 'oauth'] and parts[4] == 'callback' and parts[3] in OAUTH_META:
                        status, body, outcome = callback_page(parts[3], urllib.parse.parse_qs(parsed.query), owner.finish)
                    else:
                        status, body, outcome = 404, page('Not found', 'Not found', '<p>Nothing here.</p>', '#2e2e36', '#f87171'), None
                    data = body.encode('utf-8')
                    self.send_response(status); self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Content-Length', str(len(data))); self.send_header('Cache-Control', 'no-store')
                    self.end_headers(); self.wfile.write(data)
                    if outcome:
                        owner.on_result(outcome)
            try:
                self.server = ThreadingHTTPServer(('127.0.0.1', self.port), Handler)
            except OSError as error:
                raise OSError(f'Port {self.port} is in use, so the sign-in cannot finish. Close live-clipping (Auto Clip) '
                              'or any other program using that port, then try again.') from error
            self.server.daemon_threads = True
            threading.Thread(target=self._serve, name='social-oauth-callback', daemon=True).start()

    def _serve(self):
        server = self.server
        server.timeout = 1.0
        while server is self.server and time.monotonic() < self.deadline:
            server.handle_request()
        with self.lock:
            if server is self.server:
                self.server = None
        server.server_close()

    def stop(self):
        with self.lock:
            self.deadline = 0.0
