"""When each word of a sentence is said: the voices do not tell, so it is estimated from the sound.

A word lasts about as long as its letters (numbers count as they are pronounced); the silences heard in the sound are
matched with the commas of the text, which stops the error from growing along a sentence."""

import re

import numpy as np

from voice_typer.spoken import numbers_as_words

FRAME_S = 0.01
GAP_S = 0.07               # a shorter silence is inside a word (p, t, k…)
_PAUSE = re.compile(r"[,;:.!?…)—–]['\"»”’)]*$")


def _weight(word: str, lang: str) -> float:
    if any(c.isdigit() for c in word):
        word = numbers_as_words(word, lang)
    letters = [c for c in word if c.isalnum()]
    if len(letters) > 1 and all(c.isupper() for c in letters) and len(letters) <= 4:
        return 3.0 * len(letters)                         # an acronym is spelled
    silent = 1 if lang == "fr" and len(letters) > 3 and re.search(r"(?:e|s|t|x|z|ent)\W*$", word, re.I) else 0
    return max(1.0, len(letters) - silent) + 1.2          # + the time to go from one word to the next


def _silences(samples: np.ndarray, rate: int) -> tuple[float, float, list[tuple[float, float]]]:
    """(first sound, last sound, silences between them), in seconds."""
    step = max(1, int(rate * FRAME_S))
    count = len(samples) // step
    if not count:
        return 0.0, 0.0, []
    level = np.sqrt(np.mean(samples[:count * step].reshape(count, step) ** 2, axis=1))
    loud = np.flatnonzero(level > max(0.003, 0.06 * float(np.percentile(level, 95))))
    if not len(loud):
        return 0.0, count * FRAME_S, []
    jumps = np.flatnonzero(np.diff(loud) * FRAME_S > GAP_S)
    return (loud[0] * FRAME_S, (loud[-1] + 1) * FRAME_S,
            [((loud[j] + 1) * FRAME_S, loud[j + 1] * FRAME_S) for j in jumps])


def word_times(text: str, samples: np.ndarray, rate: int, lang: str) -> list[tuple[str, float]]:
    """[(word, second at which it starts)] for the words of the text, split at spaces."""
    words = text.split()
    if not words:
        return []
    first, last, silences = _silences(samples, rate)
    weights = np.array([_weight(w, lang) for w in words])
    ends = np.cumsum(weights)
    spoken = (last - first) - sum(b - a for a, b in silences)
    # voice time (silences taken out) ↔ real time
    commas = [i for i, w in enumerate(words[:-1]) if _PAUSE.search(w)]
    anchors = [(0.0, 0.0, first)]                         # (weight said, voice time, real time at which speech resumes)
    quiet, free = 0.0, []
    for a, b in silences:
        free.append((a - first - quiet, b))
        quiet += b - a
    for i in commas:
        expected = ends[i] / ends[-1] * spoken
        near = [(abs(v - expected), v, b) for v, b in free if v > anchors[-1][1]]
        if near and min(near)[0] < max(0.35, 0.12 * spoken):
            _, v, b = min(near)
            anchors.append((float(ends[i]), v, b))
    anchors.append((float(ends[-1]), spoken, last))
    said = np.concatenate([[0.0], ends[:-1]])
    voice = np.interp(said, [a[0] for a in anchors], [a[1] for a in anchors])
    times = []
    for word, v in zip(words, voice):
        passed, at = 0.0, first + v
        for a, b in silences:                             # put the silences back
            if a - first - passed <= v + 1e-6:
                passed += b - a
                at = first + v + passed
        times.append((word, round(float(min(at, last)), 3)))
    return times
