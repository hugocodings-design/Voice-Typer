"""Correction shortcut: only real corrections are kept, only the user's own text is read, and it can be undone."""

import threading
import time
from types import SimpleNamespace

import pytest

from voice_typer import correction as C
from voice_typer import engine_correct, fields
from voice_typer.fields import Captured, Refused, own_part
from voice_typer.gui.review import around


def fix(text, ai, lang="fr", keep=(), only_sure=True):
    spans = C.pieces(text)
    assert len(spans) == 1
    found = C.check(text, spans, [ai], lang, frozenset(keep))
    return C.apply(text, [c for c in found if c.sure or not only_sure])


@pytest.mark.parametrize("text, ai, lang", [
    ("Je vous envoi le contrat signer.", "Je vous envoie le contrat signé.", "fr"),
    ("il ma dit que ses la", "il m'a dit que c'est là.", "fr"),
    ("Il faut que je fait le suivi aujourdhui.", "Il faut que je fasse le suivi aujourd'hui.", "fr"),
    ("Pouvez vous venir ?", "Pouvez-vous venir ?", "fr"),
    ("Je vais aller magasin.", "Je vais aller au magasin.", "fr"),
    ("The terminals was delivered to there office.", "The terminals were delivered to their office.", "en"),
])
def test_corrections_are_kept(text, ai, lang):
    assert fix(text, ai, lang) == ai


@pytest.mark.parametrize("text, ai", [
    ("Ça va prendre 3 jours.", "Ça va prendre trois jours."),
    ("Le total est de 1 250,50 $.", "Le total est de 1 250,05 $."),
    ("On va avoir du fun pis on rit.", "On va s'amuser et on rit."),
    ("Merci.", "Merci. N'hésitez pas à me contacter."),
    ("J'ai parlé à Tremblay.", "J'ai parlé à Tremblé."),
    ("Le total est 1250.", "Le total est $1250."),
    ("Écrivez à info@exemple.ca.", "Écrivez à infos@exemple.ca."),
    ("Ces documents sont prêts.", "ces documents sont prêts."),
    ("Quand venez-vous?", "Quand venez-vous ?"),
])
def test_other_wording_numbers_and_names_are_refused(text, ai):
    assert fix(text, ai, only_sure=False) == text


def test_dictionary_words_never_change():
    assert fix("Le terminale moneri est là.", "Le terminal money est là.", keep=("moneri",)) == "Le terminal moneri est là."


def test_half_of_a_rewording_is_not_ticked():
    text = "Mon collègue vas vous contacter vendredi."
    assert fix(text, "Mon collègue vous contactera vendredi.") == text


def test_rules_for_what_the_ai_rephrases():
    assert fix("Quand est ce que vous venez ?", "Quand venez-vous ?") == "Quand est-ce que vous venez ?"
    assert fix("Ça sa va.", "Ça cela va.") == "Ça ça va."


def test_layout_is_never_given_to_the_ai():
    text = "Bonjour,\r\n\r\n  - premier point. Deuxième phrase !\r1) suite\x0b> cité\n12 345\n"
    assert [text[a:b] for a, b in C.pieces(text)] == ["Bonjour,", "premier point.", "Deuxième phrase !", "suite", "cité"]
    long = "mot " * 300
    assert all(b - a <= C.MAX_PIECE for a, b in C.pieces(long))


class Speller:
    def __init__(self, *unknown):
        self.unknown = unknown

    def errors(self, text):
        return [(text.index(w), text.index(w) + len(w)) for w in self.unknown if w in text]

    def suggest(self, word):
        return [word.upper(), "autre"]


def test_spell_checker_adds_and_refuses():
    text = "Le paiment de Zentropay au follow-up."
    found = C.check(text, C.pieces(text), ["Le paiement de Zentropay au follow-up."], "fr", frozenset(),
                    Speller("paiment", "Zentropay", "follow-up"), Speller("Zentropay"))
    assert [(c.old, c.new, c.sure, c.unknown) for c in found] == [
        ("paiment", "paiement", True, "paiment"), ("Zentropay", "ZENTROPAY", False, "Zentropay")]
    # the AI may not write a word that does not exist
    assert C.check("Très satisfaite.", [(0, 16)], ["Très satisfisée."], "fr", frozenset(), Speller("satisfisée")) == []


def test_windows_spell_checker():
    from voice_typer import spelling

    s = spelling.speller("en")
    if s is None:
        pytest.skip("no English spell checker in this Windows")
    text = "😀 It was recieved."
    assert [text[a:b] for a, b in s.errors(text)] == ["recieved"] and "received" in s.suggest("recieved")
    assert s.errors("") == []
    s.close()


@pytest.mark.parametrize("rest", [
    "\r\nHugo Test\r\n514-555-0199\r\n",
    "\nDe : Bob\nEnvoyé : lundi\nTexte.",
    "\rFrom: Bob <b@x.ca>\rSent: Monday\rText.",
    "\nLe mar. 1 déc. 2026 à 10:00, Bob <b@x.ca> a écrit :\ntexte",
    "\n-----Original Message-----\ntext",
])
def test_signature_and_quoted_mail_are_left_out(rest):
    text = "Bonjour,\nVoici. De : rien.\nMerci," + rest
    a, b = own_part(text, ("Hugo Test\n514-555-0199", ""))
    assert text[a:b].strip() == "Bonjour,\nVoici. De : rien.\nMerci,"


def test_context_of_a_correction():
    text = "Première ligne\nJe vous envoi le contrat\nfin"
    assert around(text, 23, 28) == ("Je vous ", " le contrat")
    assert around("mot", 0, 3) == ("", "")


class Engine(engine_correct.CorrectMixin):
    def __init__(self, sentences, auto=False):
        self.config = SimpleNamespace(correct_hotkey="", correct_auto=auto, signature="", signature_en="", language=None,
                                      vocabulary=[], app_dictionaries=[], writing_model="m", writer_preload=True)
        self.recorder, self.busy = SimpleNamespace(is_recording=False), False
        self.forgotten = []
        self.undo = SimpleNamespace(suspend=lambda: None, resume=lambda: None, forget=self.forgotten.append,
                                    record=lambda t, h: self.recorded.append(t))
        self.recorded, self.events = [], []
        self._writer_lock = threading.Lock()
        self.writer = SimpleNamespace(source="m", correct=lambda s, lang: sentences)
        self._correct_init()

    def _emit(self, *event):
        self.events.append(event)

    def _wait_modifiers_released(self):
        pass

    def home_client(self):
        return None

    def run(self):
        self.correct_text()
        end = time.monotonic() + 5
        while self._correct_busy.locked() and time.monotonic() < end:
            time.sleep(0.01)
        return [e[0] for e in self.events]


@pytest.fixture
def field(monkeypatch):
    from voice_typer import spelling

    monkeypatch.setattr(spelling, "speller", lambda _lang: None)
    text = "X\nJe vous envoi le contrat signer."
    monkeypatch.setattr(fields, "capture", lambda _sig: Captured(1, text, 2, len(text), True))
    typed = []

    def replace(captured, changes):
        typed.append(C.apply(captured.text, changes))
        return len(changes)

    monkeypatch.setattr(fields, "replace", replace)
    return typed


def test_mistakes_are_shown_then_corrected_and_undone(field):
    eng = Engine(["Je vous envoie le contrat signé."])
    assert eng.run() == ["correcting", "correct_review"] and field == []
    found = eng.events[-1][1]
    eng._apply_correction(found, found.changes)
    assert field == ["X\nJe vous envoie le contrat signé."] and eng.events[-1] == ("corrected", (2, 2))
    assert eng._undo_correction("autre texte") is None
    assert eng._undo_correction(eng.recorded[0]) is True and field[-1] == found.captured.text


def test_without_asking(field):
    eng = Engine(["Je vous envoie le contrat signé."], auto=True)
    assert eng.run() == ["correcting", "corrected"] and field == ["X\nJe vous envoie le contrat signé."]
    assert Engine(["Je vous envoi le contrat signer."], auto=True).run() == ["correcting", "correct_none"]


def test_refused_text_is_copied_not_lost(field, monkeypatch):
    copied = []
    monkeypatch.setattr(engine_correct.clipboard, "set_text", copied.append)

    def refuse(*_):
        raise Refused("read_only")

    monkeypatch.setattr(fields, "replace", refuse)
    assert Engine(["Je vous envoie le contrat signé."], auto=True).run() == ["correcting", "correct_copied"]
    assert copied == ["Je vous envoie le contrat signé."]
    monkeypatch.setattr(fields, "capture", refuse)
    assert Engine([]).run() == ["correct_refused"]


def test_a_pasted_correction_cannot_be_undone_as_a_dictation(field, monkeypatch):
    """Undoing the dictation made before would send Backspaces over the corrected text."""
    text, sent = "Je vous envoi le contrat signer.", []
    monkeypatch.setattr(fields, "capture", lambda _sig: Captured(7, text, 0, len(text), False))
    monkeypatch.setattr(engine_correct, "_user32", SimpleNamespace(GetForegroundWindow=lambda: 7))
    monkeypatch.setattr(engine_correct, "send_text", lambda *a: sent.append(a[0]))
    eng = Engine(["Je vous envoie le contrat signé."], auto=True)
    assert eng.run() == ["correcting", "corrected"] and sent == ["Je vous envoie le contrat signé."]
    assert eng.forgotten == ["typed_since"] and eng.recorded == []


def test_home_answer_must_match(monkeypatch):
    from voice_typer import home

    client = home.HomeClient("https://pc.example.ts.net", "k")
    monkeypatch.setattr(client, "_request", lambda *_a, **_k: {"sentences": ["a"]})
    assert client.correct(["b"], "fr") == ["a"]
    with pytest.raises(home.HomeError):
        client.correct(["b", "c"], "fr")
