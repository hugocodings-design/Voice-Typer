"""0.20.23 « Garder mes phrases exactes »: the e-mail is laid out by code, the dictated sentences never change."""
import pytest

from voice_typer import compose

KARINE = ("Bonjour Karine, je viens d'envoyer la demande à l'instant de retirer les cartes Amex et Discover. Ça "
          "devrait prendre quelques jours avant qu'elle ne soit effective. N'hésitez pas à m'appeler au 438-844-5989 "
          "pour toute question. Merci et à bientôt!")


def test_layout_keeps_every_word():
    out = compose.format_email(KARINE)
    assert out == ("Bonjour Karine,\n\nJe viens d'envoyer la demande à l'instant de retirer les cartes Amex et "
                   "Discover. Ça devrait prendre quelques jours avant qu'elle ne soit effective.\n\nN'hésitez pas à "
                   "m'appeler au 438-844-5989 pour toute question.\n\nMerci et à bientôt!")


@pytest.mark.parametrize("said, expected", [
    ("bonjour je voulais te dire que la livraison est reportée à jeudi.",
     "Bonjour,\n\nJe voulais te dire que la livraison est reportée à jeudi.\n\nMerci,"),
    ("la livraison est reportée à jeudi.", "Bonjour,\n\nLa livraison est reportée à jeudi.\n\nMerci,"),
    ("Bonjour Madame Gagnon. Le terminal est réparé.\nAutre chose : la facture suit. Bonne journée.",
     "Bonjour Madame Gagnon,\n\nLe terminal est réparé.\n\nAutre chose : la facture suit.\n\nBonne journée,"),
])
def test_layout_fr(said, expected):
    assert compose.format_email(said) == expected


def test_layout_en():
    assert compose.format_email("Hello John, the invoice is attached. Thanks!", "en") == \
        "Hello John,\n\nThe invoice is attached.\n\nThanks!"


def test_engine_faithful_uses_no_ai_without_subject():
    pytest.importorskip("keyboard")      # engine modules need it (Windows; runs in CI)
    from voice_typer.config import Config
    from voice_typer.engine_writer import WriterMixin

    class Fake(WriterMixin):
        config = Config(signature="Hugo", signature_blank_line=False)

        def home_client(self):
            raise AssertionError("no AI for an e-mail without subject")

    out = Fake().rewrite(KARINE, {"id": "email", "instructions": "x", "add_signature": True, "subject": False,
                                  "faithful": True})
    assert out.startswith("Bonjour Karine,\n\nJe viens d'envoyer la demande à l'instant de retirer")
    assert out.rstrip().endswith("Hugo")


def test_engine_faithful_subject_from_home():
    pytest.importorskip("keyboard")
    from voice_typer.config import Config
    from voice_typer.engine_writer import WriterMixin

    class Client:
        def subject(self, body, dictation, english, model=None):
            assert "Je viens d'envoyer" in body and not english
            return "Demande de retrait pour les cartes Amex et Discover pour Karine"

    class Fake(WriterMixin):
        config = Config(signature="")

        def home_client(self):
            return Client()

    out = Fake().rewrite(KARINE, {"id": "email_subject", "instructions": "x", "add_signature": False,
                                  "subject": True, "faithful": True})
    assert out.split("\n", 1)[0] == "Demande de retrait pour les cartes Amex et Discover"
    assert "\n\nBonjour Karine,\n\nJe viens d'envoyer" in out


def test_settings_v6_turns_faithful_on_for_email_presets(tmp_path, monkeypatch):
    import json

    from voice_typer import config

    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"settings_version": 5, "presets": [
        {"id": "email", "name": "Courriel", "hotkey": "f2", "instructions": "x"},
        {"id": "notes", "name": "Notes", "hotkey": "f4", "instructions": "y"},
        {"id": "email_subject", "name": "Courriel avec objet", "hotkey": "f3", "instructions": "x",
         "faithful": False}]}), encoding="utf-8")
    monkeypatch.setattr(config, "SETTINGS_FILE", f)
    by_id = {p["id"]: p for p in config.Config.load().presets}
    assert by_id["email"]["faithful"] is True
    assert "faithful" not in by_id["notes"]
    assert by_id["email_subject"]["faithful"] is False     # the user's own choice stays
