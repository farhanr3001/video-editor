"""How long each social's post text may be, and how long a text really is there.

The post window counts with these and refuses a text that is too long; publishing only shortens as a last resort."""
import re
import unicodedata

from .social_publish import hashtags_in, strip_hashtags_for_x, youtube_text

YOUTUBE, CAPTION = 100, 2200                                # YouTube title; TikTok, Instagram and Facebook captions
X_FREE, X_PAID = 280, 25_000                                # every paid X plan has long posts, also through the API
PAID_PLANS = ('Basic', 'Premium', 'PremiumPlus')
WHAT = {'youtube': 'title', 'x': 'post'}
_URL = re.compile(r'https?://\S+', re.I)
_EMOJI = re.compile('[\U0001F1E6-\U0001F1FF]{2}|[0-9#*]\ufe0f?\u20e3|'
                    '[\u203c\u2049\u2122\u2139\u2194-\u21aa\u231a-\u23ff\u24c2\u25aa-\u27bf\u2934-\u2b55\u3030\u303d\u3297\u3299\U0001F000-\U0001FAFF][\ufe0f\U0001F3FB-\U0001F3FF]*'
                    '(?:\u200d[\u2190-\u2bff\U0001F000-\U0001FAFF][\ufe0f\U0001F3FB-\U0001F3FF]*)*')


def x_length(text: str) -> int:
    """X's own count: a link is 23, an emoji 2, Latin letters 1 and most other scripts 2."""
    text, links = _URL.subn('', unicodedata.normalize('NFC', str(text or '')))
    text, emoji = _EMOJI.subn('', text)
    light = lambda c: c <= 4351 or 8192 <= c <= 8205 or 8208 <= c <= 8223 or 8242 <= c <= 8247
    return links * 23 + emoji * 2 + sum(1 if light(ord(c)) else 2 for c in text)


def limit(platform: str, accounts=()) -> int:
    """The strictest limit among the chosen accounts. An X plan that is not known yet counts as free."""
    if platform == 'youtube':
        return YOUTUBE
    if platform == 'x':
        return X_PAID if accounts and all(a.get('x_plan') in PAID_PLANS for a in accounts) else X_FREE
    return CAPTION


def length(platform: str, text: str) -> int:
    """Characters used of that limit. YouTube counts the title: the first line plus every hashtag."""
    text = str(text or '').strip()
    if not text:
        return 0
    if platform == 'youtube':
        return len(youtube_text(text, cut=False)[0])
    return x_length(text) if platform == 'x' else len(text.encode('utf-16-le')) // 2


def fit_youtube(text: str) -> str:
    """The same text with only the hashtags that fit in the title; '' when the words alone are too long."""
    words, more = youtube_text(strip_hashtags_for_x(text), cut=False)
    if not strip_hashtags_for_x(text) or len(words) > YOUTUBE:
        return ''
    for tag in hashtags_in(text):
        if len(words) + 1 + len(tag) <= YOUTUBE:
            words += ' ' + tag
    return f'{words}\n{more}'.strip()
