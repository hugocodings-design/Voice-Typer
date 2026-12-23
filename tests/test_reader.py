"""Reading aloud: text cleaning, splitting, playing/stopping (fake voice and speakers), voice choice."""

import threading
import time
from types import SimpleNamespace

import pytest

from voice_typer import reader, voices


def said(text):
    return [t for t, _ in reader.split(text)]


def test_clean_links_bullets_and_wrapped_lines():
    assert reader.clean("Voir https://www.exemple.com/page?id=3&x=1.") == "Voir exemple.com"
    assert reader.clean("Le client a confirmé\nque tout est reçu.\nMerci") == \
        "Le client a confirmé que tout est reçu.\nMerci"
    assert reader.clean("- premier\n- deuxième\n• troisième") == "premier\ndeuxième\ntroisième"
    assert reader.clean("**Important** 🎉 : `code`") == "Important : code"
    assert reader.clean("Titre\n\nsuite") == "Titre\nsuite"
    assert reader.clean("Jean-Pierre a payé 250 $ (3,5 %).") == "Jean-Pierre a payé 250 $ (3,5 %)."


def test_split_sentences_and_paragraphs():
    assert reader.split("Bonjour. Ça va ?\nMerci !") == [("Bonjour.", False), ("Ça va ?", True), ("Merci !", True)]
    assert said("M. Tremblay est là. Il attend.") == ["M. Tremblay est là.", "Il attend."]
    assert said("Le total est de 3.5 % à 14 h.") == ["Le total est de 3.5 % à 14 h."]
    assert said("…  \n ---\n !") == []


def test_long_text_is_cut_without_losing_a_word():
    text = "alpha bravo, charlie delta " * 60
    pieces = said(text)
    assert all(len(p) <= reader.MAX_CHARS for p in pieces) and len(pieces) > 5
    assert " ".join(pieces).split() == text.split()
    assert "".join(said("x" * 700)) == "x" * 700


class Speakers:
    def __init__(self, rate, delay=0.0):
        self.blocks, self.closed, self.delay = [], None, delay

    def write(self, block):
        time.sleep(self.delay)
        self.blocks.append(block)

    def close(self, now):
        self.closed = now


def make(delay=0.0, fail=False):
    events, opened, texts, loads = [], [], [], []

    class Engine:
        def generate(self, text, sid, speed):
            if fail:
                raise RuntimeError("cassé")
            texts.append((text, sid, speed))
            return SimpleNamespace(samples=[0.5] * 1000, sample_rate=1000)

    def create(voice):
        loads.append(voice.id)
        return Engine()

    def open_stream(rate):
        opened.append(Speakers(rate, delay))
        return opened[-1]

    r = reader.Reader(lambda k, p: events.append((k, p)), create, open_stream)
    return SimpleNamespace(r=r, events=events, opened=opened, texts=texts, loads=loads)


def wait_done(f, timeout=5.0):
    end = time.monotonic() + timeout
    while ("reading_done", None) not in f.events:
        assert time.monotonic() < end, "never finished"
        time.sleep(0.01)


def test_reads_everything_in_order():
    f = make()
    assert f.r.speak("Un. Deux. Trois. Quatre. Cinq. Six.", voices.get("st-lily-fr"), 1.3)
    wait_done(f)
    assert [t[0] for t in f.texts] == ["Un.", "Deux.", "Trois.", "Quatre.", "Cinq.", "Six."]
    assert {t[1:] for t in f.texts} == {(1, 1.3)}
    assert [e[0] for e in f.events] == ["reading_loading", "reading", "reading_done"]
    assert sum(len(b) for b in f.opened[0].blocks) == 6 * 1000 + 5 * 120 + 400
    assert f.opened[0].closed is False and not f.r.active and f.r.level == 0.0


def test_stop_is_immediate_and_a_new_reading_replaces_the_old():
    f = make(delay=0.05)
    f.r.speak("Un. Deux. Trois. " * 20, voices.get("st-james-fr"))
    while not f.opened:
        time.sleep(0.01)
    started = time.monotonic()
    assert f.r.stop() and time.monotonic() - started < 0.5
    assert f.opened[0].closed is True and not f.r.active and not f.r.stop()
    f.events.clear()
    f.r.speak("Encore.", voices.get("st-james-fr"))
    wait_done(f)
    assert f.texts[-1][0] == "Encore." and f.loads == ["st-james-fr"]      # the voice stayed in memory


def test_speakers_of_one_model_share_it_but_languages_do_not():
    f = make()
    for v in ("kokoro-heart", "kokoro-bella", "kokoro-siwis"):
        f.events.clear()
        f.r.speak("Oui.", voices.get(v))
        wait_done(f)
    assert f.loads == ["kokoro-heart", "kokoro-siwis"]


def test_failure_is_reported_and_empty_text_refused():
    f = make(fail=True)
    f.r.speak("Un.", voices.get("st-james-fr"))
    wait_done(f)
    assert any(k == "read_error" and "cassé" in p for k, p in f.events) and not f.r.active
    assert f.r.speak(" \n-- ", voices.get("st-james-fr")) is False


def test_catalog():
    assert len({v.id for v in voices.CATALOG}) == len(voices.CATALOG)
    from voice_typer.config import Config

    for lang in ("fr", "en"):
        assert voices.get(getattr(Config(), f"read_voice_{lang}")).language == lang
        genders = [v.gender for v in voices.for_language(lang)]
        assert genders.count("F") >= 5 and genders.count("M") >= 5 and genders == sorted(genders)
    assert {v.pack.kind for v in voices.CATALOG} == {"supertonic", "kokoro"}      # natural voices only


def test_removed_light_voices_become_natural_ones():
    """Settings of 0.21.0 may name a light voice: same language and gender, never silence."""
    old = {"upmc-jessica": ("fr", "F"), "upmc-pierre": ("fr", "M"), "tom": ("fr", "M"), "miro": ("fr", "M"),
           "ryan": ("en", "M"), "lessac": ("en", "F")}
    for voice_id, expected in old.items():
        voice = voices.get(voice_id)
        assert (voice.language, voice.gender) == expected
    assert voices.get("unknown") is None


def test_supertonic_gets_the_language_and_the_speaker(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "sherpa_onnx", SimpleNamespace(GenerationConfig=SimpleNamespace))
    calls = []
    engine = voices._Supertonic(SimpleNamespace(generate=lambda t, c: calls.append((t, c))), "fr")
    engine.generate("Bonjour.", sid=7, speed=1.2)
    text, config = calls[0]
    assert (text, config.sid, config.speed, config.extra) == ("Bonjour.", 7, 1.2, {"lang": "fr"})
    assert config.num_steps == voices.SUPERTONIC_STEPS


def test_interrupted_download_is_not_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(voices, "VOICES_DIR", tmp_path)
    voice = voices.get("st-james-fr")
    voice.pack.folder.mkdir()
    for name in voice.pack.files:
        (voice.pack.folder / name).write_bytes(b"x")
    assert not voices.is_installed(voice)
    (voice.pack.folder / voices.DONE).write_text("ok")
    assert voices.is_installed(voice)


@pytest.fixture
def engine(monkeypatch):
    pytest.importorskip("keyboard")
    from voice_typer import engine_reader
    from voice_typer.config import Config

    class Fake(engine_reader.ReaderMixin):
        def __init__(self):
            self.config, self.events, self.spoken = Config(), [], []
            self.recorder = SimpleNamespace(is_recording=False)
            self._reader_init()
            self.reader = SimpleNamespace(stop=lambda: False, active=False,
                                          speak=lambda t, v, s: self.spoken.append((t, v.id, s)) or True)

        def _emit(self, kind, payload=None):
            self.events.append(kind)

        def _wait_modifiers_released(self):
            pass

    return Fake(), monkeypatch, engine_reader


def test_voice_follows_the_language_of_the_text(engine):
    eng, mp, _ = engine
    mp.setattr(voices, "is_installed", lambda v: True)
    assert eng.reading_voice("The client is here and he is waiting").id == "st-sarah-en"
    assert eng.reading_voice("Le client est ici et il attend").id == "st-sarah-fr"
    mp.setattr(voices, "is_installed", lambda v: v.language == "fr")
    assert eng.reading_voice("The client is here and he is waiting").id == "st-sarah-fr"
    mp.setattr(voices, "is_installed", lambda v: False)
    eng.read_text("Bonjour")
    assert eng.events == ["read_no_voice"] and not eng.spoken


def test_shortcut_reads_the_selection_then_stops(engine):
    eng, mp, mod = engine
    mp.setattr(voices, "is_installed", lambda v: True)
    mp.setattr(mod, "copy_selection", lambda: "Bonjour à tous")
    done = threading.Event()
    eng.reader.speak = lambda t, v, s: (eng.spoken.append(t), done.set(), True)[2]
    eng.read_selection()
    assert done.wait(2) and eng.spoken == ["Bonjour à tous"]
    eng.reader.stop = lambda: True
    eng.read_selection()
    assert len(eng.spoken) == 1
    eng.reader.stop = lambda: False
    eng.recorder.is_recording = True            # never while dictating
    eng.read_selection()
    assert len(eng.spoken) == 1


@pytest.mark.parametrize("on, selected, rest, read, events", [
    (False, "Un.", "\nDeux.", "Un.", []),
    (True, "Un.", "\nDeux.", "Un.\nDeux.", []),
    (True, "", "Deux.", "Deux.", []),                       # nothing selected: from the cursor
    (True, "Un.", None, "Un.", ["read_no_rest"]),           # the application does not give its text
    (True, "", None, "", []),
])
def test_keep_reading_after_the_selection(engine, on, selected, rest, read, events):
    eng, mp, mod = engine
    eng.config.read_continue = on
    mp.setattr(mod, "copy_selection", lambda: selected)
    mp.setattr(mod, "text_after_selection", lambda: rest)
    assert eng._text_to_read() == read and eng.events == events


def test_an_application_that_hangs_never_blocks_the_reading(monkeypatch):
    from voice_typer import following

    monkeypatch.setattr(following, "_ask", lambda hwnd, deadline: time.sleep(5))
    started = time.monotonic()
    assert following.text_after_selection(wait=0.2) is None and time.monotonic() - started < 1
    monkeypatch.setattr(following, "_ask", lambda hwnd, deadline: "a\r\nb\rc\ufffc")
    assert following.text_after_selection() == "a\nb\nc "
