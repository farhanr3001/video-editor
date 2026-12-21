"""Keeps the video downloader current.

YouTube changes its player every few weeks and an older yt-dlp then fails to
download ("JS challenge" errors) although the video's details still load. The
copy inside the app is frozen at build time and newer yt-dlp needs a newer Python
than the app carries, so updates use yt-dlp's own Windows program from its
official releases, kept in the user's data folder and checked against the
release's SHA-256 list before it is used.
"""
import hashlib
import json
import os
import re
import time
import urllib.request
from pathlib import Path

RELEASE_API = 'https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest'
LATEST_PAGE = 'https://github.com/yt-dlp/yt-dlp/releases/latest'
DOWNLOAD = 'https://github.com/yt-dlp/yt-dlp/releases/download/{version}/{name}'
PROGRAM = 'yt-dlp.exe'
SUMS = 'SHA2-256SUMS'
AGENT = {'User-Agent': 'video-editor-downloader'}
RECHECK = 3600.             # Seconds an answer is reused, so reopening the window does not ask again.
_checked = None             # (time, latest version)


def folder():
    from .config import DATA_DIR
    return DATA_DIR / 'downloader'


def program():
    """The updated downloader, or None while only the built-in one exists."""
    path = folder() / PROGRAM
    return path if path.is_file() and (folder() / 'version.txt').is_file() else None


def numbers(version):
    return tuple(int(n) for n in re.findall(r'\d+', str(version))[:4])


def newer(candidate, current):
    return bool(candidate) and numbers(candidate)[:3] > numbers(current)[:3]


def built_in_version():
    try:
        from yt_dlp.version import __version__
        return str(__version__)
    except Exception:
        return ''


def installed_version():
    """The version downloads run with now."""
    if program():
        try:
            return (folder() / 'version.txt').read_text(encoding='utf-8').strip()
        except OSError:
            pass
    return built_in_version()


def _open(url, timeout):
    return urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=timeout)


def latest_version(timeout=10, fresh=False):
    """The newest released version, or '' when it cannot be reached."""
    global _checked
    if _checked and not fresh and time.monotonic() - _checked[0] < RECHECK:
        return _checked[1]
    version = ''
    try:
        with _open(RELEASE_API, timeout) as reply:
            version = str(json.loads(reply.read().decode('utf-8')).get('tag_name', ''))
    except Exception:
        try:                                    # The API allows few questions per hour; the page redirects to the tag.
            with _open(LATEST_PAGE, timeout) as reply:
                version = reply.geturl().rstrip('/').rsplit('/', 1)[-1]
        except Exception:
            version = ''
    if not re.fullmatch(r'\d{4}\.\d{1,2}\.\d{1,2}(\.\d+)?', version):
        return ''
    _checked = (time.monotonic(), version)
    return version


def available(timeout=10, fresh=False):
    """The version to offer, or '' when the downloader is current or the check failed."""
    latest = latest_version(timeout, fresh)
    return latest if newer(latest, installed_version()) else ''


def install(version, progress=None, cancel=None, timeout=30):
    """Download and check the released program, then switch to it. Returns its path."""
    if os.name != 'nt':
        raise RuntimeError('Downloader updates are for Windows.')
    if not re.fullmatch(r'[\d.]+', version or ''):
        raise RuntimeError('That downloader version is not valid.')
    target = folder()
    target.mkdir(parents=True, exist_ok=True)
    with _open(DOWNLOAD.format(version=version, name=SUMS), timeout) as reply:
        listing = reply.read(200000).decode('utf-8', 'replace')
    wanted = next((line.split()[0].lower() for line in listing.splitlines()
                   if line.split()[1:] and line.split()[-1].lstrip('*') == PROGRAM), '')
    if not re.fullmatch(r'[0-9a-f]{64}', wanted):
        raise RuntimeError('The release did not list a checksum for the downloader.')
    pending = target / (PROGRAM + '.part')
    digest = hashlib.sha256()
    try:
        with _open(DOWNLOAD.format(version=version, name=PROGRAM), timeout) as reply, open(pending, 'wb') as out:
            total = int(reply.headers.get('Content-Length') or 0)
            done = 0
            while True:
                if cancel and cancel():
                    raise InterruptedError('Update cancelled')
                block = reply.read(262144)
                if not block:
                    break
                out.write(block)
                digest.update(block)
                done += len(block)
                if done > 300 * 1024 * 1024:
                    raise RuntimeError('The downloader file is larger than expected.')
                if progress and total:
                    progress(min(99, int(done * 100 / total)))
        if digest.hexdigest() != wanted:
            raise RuntimeError('The downloaded file did not match its checksum. Nothing was changed.')
        os.replace(pending, target / PROGRAM)
        (target / 'version.txt').write_text(version, encoding='utf-8')
    finally:
        try:
            pending.unlink()
        except OSError:
            pass
    if progress:
        progress(100)
    return target / PROGRAM
