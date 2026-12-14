"""Find curse words in timeline audio and the exact part of each word to silence.

The first consonant stays ("f—") and the cut starts at the vowel, so the word is
unmistakably censored while the gap stays tiny. Recognizer word times can be off by a
tenth of a second, so the vowel is located in the sound itself.
"""
from __future__ import annotations

from .process import run_cancellable
from .profanity import contains_curse, kept_letters

RATE = 16000
GAP = .5            # silence between clips that do not play on from each other (s)
SEARCH = .12        # the vowel may start this much before the recognized time (s)
TAIL = .04          # keep the closing "k" / "t" inside the cut (s)
HOTWORDS = 'fuck fucking fucked motherfucker shit bullshit bitch asshole dumbass'


def vowel_start(samples, start, end, kept=0.):
    """Seconds where the voiced part of a word begins. `kept` is the share of letters to keep."""
    import numpy as np
    from numpy.lib.stride_tricks import sliding_window_view
    length = end - start
    earliest = start + length * kept
    fallback = earliest if kept else min(start + .06, end - length * .6)
    left = max(0., earliest - (length * .15 if kept else SEARCH))
    right = earliest + (end - earliest) * .6
    piece = samples[int(left * RATE):int(right * RATE) + 512]
    if len(piece) < 800:
        return fallback
    frames = sliding_window_view(piece, 512)[::80].astype('f8')          # 32 ms every 5 ms
    frames = (frames - frames.mean(axis=1, keepdims=True)) * np.hanning(512)
    level = 20 * np.log10(np.sqrt((frames ** 2).mean(axis=1)) + 1e-7)
    spectrum = np.abs(np.fft.rfft(frames, 1024, axis=1)) ** 2
    correlation = np.fft.irfft(spectrum, axis=1)
    pitch = correlation[:, RATE // 500:RATE // 70].max(axis=1) / (correlation[:, 0] + 1e-12)
    voiced = (pitch > .5) & (level > level.max() - 12)
    # The consonant is the unvoiced stretch; the vowel is the voice that follows it.
    for index in range(1, len(voiced) - 3):
        if voiced[index:index + 4].all() and not voiced[index - 1]:
            # Frames look ahead 32 ms: their centre marks the change.
            return min(max(left + index * .005 + .012, start - SEARCH), end - .03)
    return fallback


def word_cuts(words, samples):
    """(start, end) seconds to remove for each curse in recognized words."""
    result = []
    total = len(samples) / RATE
    for word in words:
        if not contains_curse(word.text):
            continue
        start, end = max(0., word.start), min(total, word.end)
        if end - start < .04:
            end = min(total, start + .2)
        result.append((vowel_start(samples, start, end, kept_letters(word.text)), min(total, end + TAIL)))
    return result


def to_timeline(cuts, spans):
    """Map cuts in the listening track back to timeline seconds.

    Each span is (offset, length, timeline start, speed). A cut may cross two clips.
    """
    result = []
    for start, end in cuts:
        for offset, length, timeline, speed in spans:
            a, b = max(start, offset), min(end, offset + length)
            if b - a > .005:
                result.append((timeline + (a - offset) / speed, timeline + (b - offset) / speed))
    return result


def find(clips, settings, cancelled=None, progress=None):
    """Timeline ranges to silence. `clips` are (path, source start, source length, timeline start, speed)."""
    import tempfile
    import wave
    from pathlib import Path
    import numpy as np
    from .captions import transcribe
    report = progress or (lambda value, text: None)
    ffmpeg = settings.get('ffmpeg', 'ffmpeg')
    pieces, spans, cursor, previous = [], [], 0, None
    for number, (path, start, length, timeline, speed) in enumerate(clips):
        report(.15 * number / len(clips), 'Preparing the audio…')
        # Clips that follow each other are heard as one sentence, as in the edit.
        if previous is not None and timeline - previous > .03:
            pieces.append(np.zeros(int(GAP * RATE), 'i2')); cursor += int(GAP * RATE)
        result = run_cancellable([ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-ss', f'{start:.6f}',
            '-t', f'{length:.6f}', '-i', str(path), '-vn', '-ac', '1', '-ar', str(RATE), '-f', 's16le', 'pipe:1'],
            cancel_check=cancelled, check=True, capture_output=True)
        audio = np.frombuffer(result.stdout[:len(result.stdout) // 2 * 2], '<i2')
        spans.append((cursor / RATE, len(audio) / RATE, timeline, speed))
        pieces.append(audio); cursor += len(audio); previous = timeline + length / speed
    if not cursor:
        return []
    samples = np.concatenate(pieces)
    with tempfile.TemporaryDirectory(prefix='kinetic-word-cuts-') as directory:
        wav = str(Path(directory) / 'speech.wav')
        with wave.open(wav, 'wb') as output:
            output.setnchannels(1); output.setsampwidth(2); output.setframerate(RATE)
            output.writeframes(samples.tobytes())
        own = str(settings.get('caption_vocabulary') or '').strip()
        options = dict(settings, caption_vocabulary=(HOTWORDS + ' ' + own).strip())

        def listening(message):
            # The recognizer reports either a text or (percent, text) with 45-90 as its range.
            if isinstance(message, tuple):
                report(.2 + .75 * max(0., min(1., (message[0] - 45) / 45)), 'Listening for curse words…')
            else:
                report(.17, 'Loading speech recognition…')
        # One badly timed word must not stop the whole job, so use the caption timing
        # path, which repairs it; the vowel search below does the exact placement.
        words, engine = transcribe(wav, options, words_per_caption=1, hold_seconds=0,
                                   progress=listening, cancel_check=cancelled)
    if not engine.startswith('faster-whisper'):
        raise RuntimeError('Cut curse words needs the local caption engine and its speech model. '
                           'Generate captions once to set it up, then try again. Nothing was changed.')
    return to_timeline(word_cuts(words, samples.astype('f4') / 32768), spans)
