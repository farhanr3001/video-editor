"""Find the spoken parts of a clip, with no settings to choose.

Two measurements are combined. The bundled voice detector (the one captions use)
decides WHAT is a voice, so breaths, clicks, keyboard and room hum are not kept and
softly spoken sentences are. The sound level decides WHERE each part starts and
ends, relative to how loud this speaker is and how noisy this room is.

Times are source seconds relative to the requested start.
"""
from __future__ import annotations

from .process import popen

RATE = 16000
HOP = 160                # level step: 10 ms
WINDOW = 512             # voice detector step: 32 ms
UNIT = 2560              # smallest block both divide into
BLOCK = UNIT * 188       # about 30 s at a time, so long recordings need little memory
VOICE = .5               # detector probability that counts as a voice
BELOW_SPEECH = 21.       # sound this far under the speaking level counts as dead air (dB)
ABOVE_ROOM = 7.          # ...but never closer than this to the room noise (dB)
DIP = 8                  # level steps: shorter dips are stops inside words ("t", "k")
MIN_VOICE = 5            # level steps of voice a part needs to count as speech
SOFT_VOICE = 30          # ...and a phrase mostly too quiet to stand out by level
LEAD = .2                # longest quiet consonant kept before the voice (s)
TAIL = .3                # longest quiet word ending kept after the voice (s)
BEFORE, AFTER = .03, .05  # air left around each part (s)
MIN_PAUSE = .2           # shorter pauses are natural rhythm and stay (s)


def _runs(flags, join=0):
    """[start, end) index pairs where flags are true, bridging gaps up to `join`."""
    import numpy as np
    edges = np.flatnonzero(np.diff(np.concatenate(([0], np.asarray(flags, 'i1'), [0]))))
    result = []
    for start, end in zip(edges[::2].tolist(), edges[1::2].tolist()):
        if result and start - result[-1][1] <= join:
            result[-1][1] = end
        else:
            result.append([start, end])
    return result


def choose(level, voice, duration):
    """Parts worth keeping from per-10 ms level (dB) and voice probability; [] = no speech."""
    import numpy as np
    level = np.asarray(level); spoken = np.asarray(voice) > VOICE
    if not spoken.any():
        return []
    step = HOP / RATE
    speech = float(np.percentile(level[spoken], 90))
    room = float(np.percentile(level, 5))
    threshold = min(max(speech - BELOW_SPEECH, room + ABOVE_ROOM), speech - 6)
    audible = level > threshold
    kept = []
    for start, end in _runs(audible, DIP):
        # A breath can join two sentences without a drop in level: split there too.
        for first, last in _runs(spoken[start:end], round((LEAD + TAIL) / step)):
            if last - first >= MIN_VOICE:
                kept.append((max(start, start + first - round(LEAD / step)) * step - BEFORE,
                             min(end, start + last + round(TAIL / step)) * step + AFTER))
    for start, end in _runs(spoken, DIP):
        # Losing softly spoken words is worse than leaving a longer pause.
        if end - start >= SOFT_VOICE and audible[start:end].mean() < .5:
            kept.append((start * step - BEFORE, end * step + AFTER))
    result = []
    for start, end in sorted(kept):
        start, end = max(0., start), min(duration, end)
        if result and start - result[-1][1] < MIN_PAUSE:
            result[-1] = (result[-1][0], max(end, result[-1][1]))
        elif end > start:
            result.append((start, end))
    # Never shave a sliver off a clip edge the user already placed.
    if result and result[0][0] < MIN_PAUSE / 2:
        result[0] = (0., result[0][1])
    if result and duration - result[-1][1] < MIN_PAUSE / 2:
        result[-1] = (result[-1][0], duration)
    return result


def measure(samples, detector):
    """Level and voice probability for each 10 ms step; len(samples) is a multiple of UNIT."""
    import numpy as np
    level = 20 * np.log10(np.sqrt((samples.reshape(-1, HOP) ** 2).mean(axis=1)) + 1e-6)
    # The detector writes into its input.
    voice = np.asarray(detector(samples.copy())).reshape(-1)
    return level, voice[(np.arange(len(level)) * HOP + HOP // 2) // WINDOW]


def speech_ranges(path, start, duration, ffmpeg='ffmpeg', cancelled=None, progress=None):
    """Decode a source range and return its spoken parts. `progress` receives 0.0-1.0."""
    import subprocess
    import tempfile
    import numpy as np
    from faster_whisper.vad import get_vad_model
    from .export_process import ChildJob, stop
    detector = get_vad_model()
    args = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-ss', f'{start:.6f}',
            '-t', f'{duration:.6f}', '-i', str(path), '-vn', '-ac', '1', '-ar', str(RATE),
            '-f', 'f32le', 'pipe:1']
    levels, voices, done = [], [], 0
    # An error file cannot fill up and block the decoder the way an unread pipe can.
    with tempfile.TemporaryFile() as errors, popen(args, stdout=subprocess.PIPE, stderr=errors) as child:
        job = ChildJob(child)
        try:
            while True:
                if cancelled and cancelled():
                    raise InterruptedError('Operation cancelled')
                data = child.stdout.read(BLOCK * 4)
                samples = np.frombuffer(data[:len(data) // 4 * 4], '<f4')
                if len(samples):
                    samples = np.pad(samples, (0, -len(samples) % UNIT))
                    level, voice = measure(samples, detector)
                    levels.append(level); voices.append(voice); done += len(samples)
                    if progress:
                        progress(min(1., done / RATE / max(duration, .01)))
                if len(data) < BLOCK * 4:
                    break
            if child.wait():
                errors.seek(0)
                raise RuntimeError('The audio could not be read.\n'
                                   + errors.read().decode('utf-8', 'replace')[-1500:])
        except BaseException:
            stop(child, job)
            raise
        finally:
            job.close()
    if not done:
        return []
    return choose(np.concatenate(levels), np.concatenate(voices), duration)
