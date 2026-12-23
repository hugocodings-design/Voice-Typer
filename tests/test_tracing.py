"""The highlight on the word being read: timing of the words, their place in the text, following the reader."""

import time

import numpy as np

from voice_typer import pacing, tracing
from voice_typer.reader import Reader
from voice_typer.voices import get


def places(words, shown, start=0):
    return [p and shown[p[0]:p[1]] for p in tracing.align(words.split(), shown, start)]


def test_words_are_found_in_the_text_shown():
    shown = "Avant. For the\r\nfuture, be care\x02ful and ex-\r\npress it (now)."
    assert places("For the future, be careful and express it (now).", shown) == [
        "For", "the", "future", "be", "care\x02ful", "and", "ex-\r\npress", "it", "now"]
    # the same words further on
    assert tracing.align(["the"], "the cat, the dog", 5) == [(9, 12)]
    assert tracing.align(["—", "$"], "a — b") == [None, None]


def test_words_left_out_of_the_reading_are_skipped():
    shown = "The\r\n4\r\npower game. See https://www.site.com/page?x=1 for a have."
    assert places("The power game.", shown) == ["The", "power", "game"]
    assert places("See site.com for a have.", shown) == ["See", "site.com", "for", "a", "have"]
    assert places("game. absent have.", shown) == ["game", None, "have"]     # one missing word does not lose the others


def tone(seconds, rate=1000):
    return np.sin(np.arange(int(seconds * rate)) * 1.3).astype(np.float32) * 0.5


def test_silences_are_matched_with_the_commas():
    sound = np.concatenate([np.zeros(100, np.float32), tone(1.0), np.zeros(400, np.float32), tone(2.0)])
    times = dict(pacing.word_times("Voici donc, mesdames enfin quatre mots", sound, 1000, "fr"))
    assert abs(times["Voici"] - 0.1) < 0.03 and 0.3 < times["donc,"] < 1.0
    assert abs(times["mesdames"] - 1.5) < 0.05            # right after the silence, whatever the letters say
    assert list(times.values()) == sorted(times.values()) and times["mots"] < 3.5
    assert pacing.word_times("", sound, 1000, "fr") == []
    assert pacing.word_times("a b", np.zeros(5, np.float32), 1000, "fr")[0] == ("a", 0.0)


class Audio:
    sample_rate = 1000

    def __init__(self):
        self.samples = tone(0.4)


class Voice:
    def generate(self, *_a, **_k):
        return Audio()


class Stream:
    delay = 0.0

    def write(self, block):
        time.sleep(len(block) / 1000)

    def close(self, _now):
        pass


def test_the_reader_says_which_word_is_heard():
    r = Reader(lambda *_: None, lambda _v: Voice(), lambda _rate: Stream())
    assert r.now() is None
    assert r.speak("Un deux trois. Quatre cinq six.", get("st-lily-fr"))
    seen, end = [], time.monotonic() + 5
    while r.active and time.monotonic() < end:
        now = r.now()
        if now and (not seen or seen[-1] != (now[0], now[1][now[2]])):
            seen.append((now[0], now[1][now[2]]))
        time.sleep(0.005)
    assert seen == [(1, "Un"), (1, "deux"), (1, "trois."), (2, "Quatre"), (2, "cinq"), (2, "six.")]
    assert r.now() is None


class FakeReader:
    def __init__(self, steps):
        self.steps, self.i = steps, -1

    def now(self):
        self.i += 1
        return self.steps[self.i] if self.i < len(self.steps) else None

    def over(self):
        return self.i >= len(self.steps)


def follow(monkeypatch, steps, boxes_of, tab=lambda: "a"):
    log = []

    class Page:
        def __init__(self, *_):
            self.word, self.scrolled = None, False

        def sentence(self, words):
            return [None if w == "?" else (i, i + 1) for i, w in enumerate(words)]

        def place(self, a, _b):
            self.word = a
            return True

        def rects(self):
            return boxes_of(self)

        def scroll(self):
            self.scrolled = True
            log.append("scroll")

        def close(self):
            log.append("closed")

    class Marker:
        def pump(self):
            pass

        def visible(self, boxes, _hwnd):
            return boxes

        def show(self, boxes):
            if not log or log[-1] != boxes:
                log.append(boxes)

        def close(self):
            log.append("hidden")

    monkeypatch.setattr(tracing, "REFRESH_S", 0.0)
    monkeypatch.setattr(tracing, "_tab", lambda _h: tab())
    reader = FakeReader(steps)
    tracing.Tracer(reader, "x", reader.over, hwnd=1, page=Page, marker=Marker).thread.join(5)
    return log


def test_highlight_follows_the_words_then_goes(monkeypatch):
    words = ["a", "?", "c"]
    log = follow(monkeypatch, [(1, words, 0), (1, words, 1), (1, words, 2)], lambda p: [(p.word, 0, 9, 9)])
    assert log == [[(0, 0, 9, 9)], [(2, 0, 9, 9)], "hidden", "closed"]      # an unknown word: it stays where it was


def test_page_scrolls_only_when_the_reading_leaves_it(monkeypatch):
    words = ["a", "b"]
    log = follow(monkeypatch, [(1, words, 0), (1, words, 1)], lambda p: [(1, 1, 9, 9)] if p.word == 0 or p.scrolled else [])
    assert "scroll" in log
    # the user looks at another part of the page: it is left alone
    assert "scroll" not in follow(monkeypatch, [(1, words, 0), (1, words, 1)], lambda p: [])


def test_nothing_is_highlighted_over_another_tab(monkeypatch):
    titles = iter(["book", "mail"])
    log = follow(monkeypatch, [(1, ["a"], 0)], lambda p: [(1, 1, 9, 9)], tab=lambda: next(titles, "mail"))
    assert log == [[], "hidden", "closed"]


def test_pixels_are_premultiplied():
    data = tracing._pixels(20, 10)                                          # noqa: SLF001
    middle = data[(5 * 20 + 10) * 4:][:4]
    assert len(data) == 800 and middle[3] == tracing.OPACITY and max(middle[:3]) <= middle[3]
    assert data[3] < middle[3]                                              # rounded corner
