"""End-of-sentence punctuation Whisper forgets, and the « MAJUSCULES » preset (punctuation.py)."""

import pytest

from voice_typer import punctuation


@pytest.mark.parametrize("text, done", [
    ("Bonjour je vais bien", "Bonjour je vais bien."),
    ("Est-ce que tu viens demain", "Est-ce que tu viens demain ?"),
    ("Peux-tu m'appeler ce soir", "Peux-tu m'appeler ce soir ?"),
    ("Pourquoi pas demain", "Pourquoi pas demain ?"),
    ("Quand tu arrives appelle-moi", "Quand tu arrives appelle-moi."),
    ("Can you send it today", "Can you send it today?"),
    ("Do not forget the meeting", "Do not forget the meeting."),
    ("Bonjour.\nJe suis là demain", "Bonjour.\nJe suis là demain."),
])
def test_sentence_closed(text, done):
    assert punctuation.finish(text, None) == done


@pytest.mark.parametrize("text", [
    "Merci", "Jean Tremblay", "Je suis prêt.", "Tu viens ?", "Voici la liste :", "Écris à jean@gmail.com",
    "Va sur www.clover.com/dashboard", "",
])
def test_left_alone(text):
    assert punctuation.finish(text, "fr") == text


def test_pieces_joined_with_their_period():
    assert punctuation.join_segments([" Bonjour je vais bien", " Merci beaucoup"]) == "Bonjour je vais bien. Merci beaucoup"
    assert punctuation.join_segments(["Je pense que", "Marie viendra"]) == "Je pense que Marie viendra"
    assert punctuation.join_segments(["C'est fait.", "Merci"]) == "C'est fait. Merci"
    assert punctuation.join_segments([]) == ""


def test_uppercase_keeps_addresses():
    assert punctuation.uppercase("envoie à jean@gmail.com, voir www.clover.com/Dash, merci é ç") == \
        "ENVOIE À jean@gmail.com, VOIR www.clover.com/Dash, MERCI É Ç"


def test_upper_preset_in_defaults():
    from voice_typer import writer

    for ui in ("fr", "en"):
        ups = [p for p in writer.default_presets(ui) if p.get("uppercase")]
        assert len(ups) == 1 and ups[0]["instructions"] == ""


def test_upper_preset_needs_no_ai():
    pytest.importorskip("keyboard")      # engine modules need it (Windows; runs in CI)
    from voice_typer.engine_writer import WriterMixin

    class Fake(WriterMixin):
        def home_client(self):
            raise AssertionError("no AI for « MAJUSCULES »")

    out = Fake().rewrite("bonjour à tous.", {"id": "upper", "name": "MAJUSCULES", "instructions": "",
                                            "uppercase": True})
    assert out == "BONJOUR À TOUS."


def test_settings_migration_adds_upper(tmp_path, monkeypatch):
    import json

    from voice_typer import config

    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"settings_version": 3, "ui_language": "fr",
                             "presets": [{"id": "email", "name": "Mon courriel", "hotkey": "f2",
                                          "instructions": "x"}]}), encoding="utf-8")
    monkeypatch.setattr(config, "SETTINGS_FILE", f)
    cfg = config.Config.load()
    assert [p["name"] for p in cfg.presets] == ["Mon courriel", "Mon courriel (avec objet)", "MAJUSCULES"]
    assert cfg.settings_version == 5 and cfg.end_punctuation is True
