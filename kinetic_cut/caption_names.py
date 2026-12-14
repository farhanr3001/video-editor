"""Names that speech recognition spells as it hears them, corrected after recognition.

Telling the recognizer about a name up front makes it hear that name, and other odd
words, where nobody said them. Matching the known misspellings afterwards changes
only the words that are wrong, and keeps the measured time of every word.
"""
import re

# First word / second word, or both run together ("Kaisenet").
_KAI = r"k(?:ai|ay|y|ye|ie|hai|aye|ei)"
_CENAT = r"(?:c|s|z|ts|sc)[eiauo]+n{1,2}[aeiou]+t{1,2}e?"
_FIRST = re.compile(_KAI + r"$", re.I)
_SECOND = re.compile(_CENAT + r"(?P<end>'?s)?$", re.I)
_JOINED = re.compile(_KAI + r"[-' ]?(?:" + _CENAT + r")(?P<end>'?s)?$", re.I)
# Only a fragment was heard. "Kaisen" is also half of an anime title.
_SHORT = re.compile(r"k(?:ai|y)[sc]en(?P<end>'s)?$", re.I)
_EDGES = re.compile(r"^(\W*)(.*?)(\W*)$", re.S)


def _parts(text):
    return _EDGES.match(text.strip()).groups()


def _case(sample, name):
    letters = [c for c in sample if c.isalpha()]
    return name.upper() if len(letters) > 1 and all(c.isupper() for c in letters) else name


def _suffix(match):
    return "'s" if match.groupdict().get('end') else ''


def fix_words(words):
    """Correct timed word dicts in place: same times, same number unless one was two."""
    index = 0
    while index < len(words):
        word = words[index]
        before, core, after = _parts(word['text'])
        following = words[index + 1] if index + 1 < len(words) else None
        if following is not None and not after and _FIRST.match(core):
            lead, second, tail = _parts(following['text'])
            match = None if lead else _SECOND.match(second)
            if match:
                word['text'] = before + _case(core, 'Kai')
                following['text'] = _case(second, 'Cenat') + _suffix(match) + tail
                index += 2; continue
        match = _JOINED.match(core)
        if not match:
            match = _SHORT.match(core)
            previous = _parts(words[index - 1]['text'])[1].lower() if index else ''
            if match and previous in {'jujutsu', 'jujitsu', 'jiu-jitsu'}:
                match = None
        if match:
            middle = word['start'] + (word['end'] - word['start']) * .4
            second = dict(word, text=_case(core, 'Cenat') + _suffix(match) + after, start=middle)
            word.update(text=before + _case(core, 'Kai'), end=middle)
            words.insert(index + 1, second); index += 1
        index += 1
    return words


def fix_text(text):
    """The same correction for text without timing."""
    tokens = re.split(r'(\s+)', text)
    words = [dict(text=t, start=0., end=1., at=n) for n, t in enumerate(tokens) if t.strip()]
    for word in words:
        tokens[word['at']] = ''
    for word in fix_words(words):
        tokens[word['at']] += (' ' if tokens[word['at']] else '') + word['text']
    return ''.join(tokens)


def settle_tiny_words(words, shortest=.12):
    """Give a word measured as a few milliseconds the free time that follows it."""
    for word, following in zip(words, [*words[1:], None]):
        if word['end'] - word['start'] < shortest:
            limit = word['start'] + shortest
            if following is not None:limit = min(limit, following['start'])
            word['end'] = max(word['end'], limit)
    return words


def trim_silent_stretch(words, audio, rate=16000, long_word=1.2, silence=.35):
    """Take clear silence off the start or end of a word that was stretched over it.

    Only a very long word is examined, and only a near silent run (25 dB under the
    word itself) counts. A pause with sound on both sides is left alone, because the
    level cannot tell which side is the word.
    """
    import numpy as np
    if audio is None:
        return words
    step = rate // 100; run = round(silence * 100)
    for word in words:
        if word['end'] - word['start'] <= long_word:
            continue
        clip = np.asarray(audio[max(0, int(word['start'] * rate)):int(word['end'] * rate)], dtype=float)
        frames = len(clip) // step
        if frames < run + 10:
            continue
        level = np.sqrt((clip[:frames * step].reshape(frames, step) ** 2).mean(axis=1))
        loud = np.flatnonzero(level > max(1e-3, float(np.quantile(level, .95)) * 10 ** (-25 / 20)))
        if not len(loud):
            continue
        begin = word['start']
        if loud[0] >= run:
            word['start'] = begin + loud[0] / 100 - .04
        if frames - loud[-1] > run:
            word['end'] = begin + loud[-1] / 100 + .08
    return words
