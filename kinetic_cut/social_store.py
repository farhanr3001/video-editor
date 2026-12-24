"""Linked social accounts, their API keys and scheduled posts, kept only on this PC.

Everything lives in one file under the user's Kinetic Cut config folder (LOCALAPPDATA),
never in a project, the repository or a release. On Windows the file is encrypted with
DPAPI for the signed-in Windows user, so another account on the PC cannot read it.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import sqlite3
import threading
import uuid
from pathlib import Path
from typing import Any

PLATFORMS = ('youtube', 'tiktok', 'instagram', 'facebook', 'x')
LABELS = {'youtube': 'YouTube', 'tiktok': 'TikTok', 'instagram': 'Instagram', 'facebook': 'Facebook', 'x': 'X'}
KEY_FIELDS = ('youtube_client_id', 'youtube_client_secret', 'tiktok_client_key', 'tiktok_client_secret',
              'meta_app_id', 'meta_app_secret', 'x_client_id', 'x_client_secret')
DEFAULT_POSTING_TIMES = ['08:30', '15:30', '21:00']
LIVE_CLIPPING_DB = Path.home() / 'Documents' / 'AI Projects' / 'live-clipping' / 'data' / 'clippulse.db'
_MAGIC = b'KCSOCIAL1'
_ENTROPY = b'KineticCut.social.v1'
_lock = threading.RLock()
_root_override: Path | None = None


def folder() -> Path:
    if _root_override is not None:
        return _root_override
    from .config import CONFIG_DIR
    return Path(CONFIG_DIR) / 'social'


def vault_path() -> Path:
    return folder() / 'social_accounts.dat'


def avatar_folder() -> Path:
    return folder() / 'avatars'


# ---------------------------------------------------------------- DPAPI

def _blob(data: bytes):
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_char))]
    buffer = ctypes.create_string_buffer(data, len(data))
    return DATA_BLOB(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer, DATA_BLOB


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    source, keep, DATA_BLOB = _blob(data)
    entropy, keep2, _ = _blob(_ENTROPY)
    out = DATA_BLOB()
    crypt = ctypes.windll.crypt32
    function = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    # 0x1 = CRYPTPROTECT_UI_FORBIDDEN: never show a prompt. No description is stored or read.
    ok = function(ctypes.byref(source), None, ctypes.byref(entropy), None, None, 0x1, ctypes.byref(out))
    if not ok:
        raise OSError('Windows could not ' + ('protect' if protect else 'open') + ' the social accounts file.')
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)
        del keep, keep2


def encode(payload: dict) -> bytes:
    raw = json.dumps(payload, separators=(',', ':')).encode('utf-8')
    if os.name == 'nt':
        return _MAGIC + b'D' + _dpapi(raw, True)
    return _MAGIC + b'P' + base64.b64encode(raw)


def decode(data: bytes) -> dict:
    if not data.startswith(_MAGIC):
        raise ValueError('Not a Kinetic Cut social accounts file.')
    kind, body = data[len(_MAGIC):len(_MAGIC) + 1], data[len(_MAGIC) + 1:]
    raw = _dpapi(body, False) if kind == b'D' else base64.b64decode(body)
    return json.loads(raw.decode('utf-8'))


# ---------------------------------------------------------------- vault

def empty() -> dict:
    return {'version': 1, 'apis': {k: '' for k in KEY_FIELDS}, 'accounts': [], 'scheduled': [],
            'selection': {'saved': False, 'account_ids': [], 'last_by_platform': {}},
            'posting_times': list(DEFAULT_POSTING_TIMES), 'hashtags': [], 'migrated_from': ''}


def load() -> dict:
    with _lock:
        path = vault_path()
        data = empty()
        if path.is_file():
            stored = decode(path.read_bytes())
            for key, value in stored.items():
                if key == 'apis' and isinstance(value, dict):
                    data['apis'].update({k: str(v or '') for k, v in value.items() if k in KEY_FIELDS})
                else:
                    data[key] = value
        return data


def save(data: dict) -> None:
    with _lock:
        path = vault_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + '.tmp')
        temp.write_bytes(encode(data))
        os.replace(temp, path)


def update(change) -> dict:
    """Load, change in place under the lock, save. Returns the saved data."""
    with _lock:
        data = load()
        change(data)
        save(data)
        return data


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def linked(data: dict, platform: str | None = None) -> list[dict]:
    return [a for a in data['accounts'] if a.get('connected', True) and a.get('access_token')
            and (platform is None or a['platform'] == platform)]


def account(data: dict, account_id: str) -> dict | None:
    return next((a for a in data['accounts'] if a['id'] == account_id), None)


def remove_account(account_id: str) -> None:
    def change(data):
        data['accounts'] = [a for a in data['accounts'] if a['id'] != account_id]
        sel = data['selection']
        sel['account_ids'] = [i for i in sel.get('account_ids', []) if i != account_id]
        for plat, ids in list(sel.get('last_by_platform', {}).items()):
            sel['last_by_platform'][plat] = [i for i in ids if i != account_id]
    update(change)


def set_keys(values: dict) -> None:
    def change(data):
        for key, value in values.items():
            if key in KEY_FIELDS:
                data['apis'][key] = str(value or '').strip()
    update(change)


def public_account(acc: dict) -> dict:
    """What the interface may show: never tokens."""
    return {k: acc.get(k, '') for k in ('id', 'platform', 'external_account_id', 'username', 'display_name', 'avatar_url')}


# ---------------------------------------------------------------- selection memory (socialSelection.ts)

def load_selection(data: dict) -> tuple[list[str], dict[str, list[str]]]:
    valid = {a['id'] for a in linked(data)}
    sel = data.get('selection') or {}
    if sel.get('saved'):
        ids = list(dict.fromkeys(i for i in sel.get('account_ids', []) if i in valid))
        last = {p: [i for i in v if i in valid] for p, v in (sel.get('last_by_platform') or {}).items()}
        return ids, {p: v for p, v in last.items() if v}
    ids, last = [], {}
    for plat in PLATFORMS:
        accounts = linked(data, plat)
        if accounts:
            ids.append(accounts[0]['id']); last[plat] = [accounts[0]['id']]
    return ids, last


def save_selection(ids: list[str], last: dict[str, list[str]]) -> None:
    def change(data):
        data['selection'] = {'saved': True, 'account_ids': list(dict.fromkeys(ids)), 'last_by_platform': last}
    update(change)


def apply_platform_selection(current: list[str], platform: str, chosen: list[str], data: dict) -> list[str]:
    plat_ids = {a['id'] for a in linked(data, platform)}
    others = [i for i in current if i not in plat_ids]
    return others + list(dict.fromkeys(i for i in chosen if i in plat_ids))


# ---------------------------------------------------------------- migration from live-clipping

def migrate_from_live_clipping(db_path: Path | None = None) -> dict:
    """Copy keys and OAuth accounts from live-clipping's database (read-only). Returns counts."""
    db_path = Path(db_path or LIVE_CLIPPING_DB)
    if not db_path.is_file():
        return {'keys': 0, 'accounts': 0, 'skipped': 0, 'source': ''}
    uri = 'file:' + db_path.as_posix() + '?mode=ro'
    con = sqlite3.connect(uri, uri=True)
    try:
        row = con.execute("select value from app_settings where key='social_apis'").fetchone()
        keys = json.loads(row[0]) if row and row[0] else {}
        rows = con.execute('select id, platform, external_account_id, username, display_name, avatar_url, auth_mode, '
                           'connected, metadata_json, created_at from social_accounts').fetchall()
    finally:
        con.close()
    counts = {'keys': 0, 'accounts': 0, 'skipped': 0, 'source': str(db_path)}

    def change(data):
        for key in KEY_FIELDS:
            value = str(keys.get(key) or '').strip()
            if value and not data['apis'].get(key):
                data['apis'][key] = value; counts['keys'] += 1
        for (_id, platform, external, username, display, avatar, mode, connected, meta, created) in rows:
            meta = json.loads(meta) if isinstance(meta, str) and meta else (meta or {})
            if platform not in PLATFORMS or mode != 'oauth' or not connected or not meta.get('access_token'):
                counts['skipped'] += 1; continue
            external = (external or '').strip() or external_id(platform, meta, username or '', display or '')
            if any(a['platform'] == platform and a.get('external_account_id') == external for a in data['accounts']):
                counts['skipped'] += 1; continue
            data['accounts'].append(new_account(platform, external, username or '', display or '', avatar or '', meta,
                                                created=str(created or '')))
            counts['accounts'] += 1
        data['migrated_from'] = str(db_path)
    update(change)
    return counts


def external_id(platform: str, meta: dict, username: str = '', display_name: str = '') -> str:
    key = {'youtube': 'channel_id', 'tiktok': 'open_id', 'instagram': 'ig_user_id', 'facebook': 'page_id', 'x': 'x_user_id'}
    primary = str(meta.get(key.get(platform, ''), '') or '').strip()
    return primary or str(username or display_name or '').strip().lower()


def new_account(platform, external, username, display_name, avatar_url, meta, created='') -> dict:
    acc = {'id': uuid.uuid4().hex, 'platform': platform, 'external_account_id': external, 'username': username,
           'display_name': display_name or username or LABELS[platform], 'avatar_url': avatar_url, 'connected': True,
           'created_at': created or now_iso(), 'updated_at': now_iso()}
    for key in ('access_token', 'refresh_token', 'expires_at', 'channel_id', 'open_id', 'ig_user_id', 'page_id',
                'page_access_token', 'x_user_id', 'x_plan', 'x_plan_at'):
        if meta.get(key):
            acc[key] = str(meta[key])
    return acc
