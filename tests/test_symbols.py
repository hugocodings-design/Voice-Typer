"""« a commercial » → @ and spoken e-mail / web addresses (symbols.py)."""

import pytest

from voice_typer import commands, symbols


@pytest.mark.parametrize("said, typed, lang", [
    ("Mon courriel est jean point tremblay a commercial gmail point com.", "Mon courriel est jean.tremblay@gmail.com.", "fr"),
    ("Écrivez à Jean point Tremblay, a commercial, Gmail. com merci", "Écrivez à jean.tremblay@gmail.com merci", "fr"),
    ("mon adresse c'est hugo arobase exemple point ca", "mon adresse c'est hugo@exemple.ca", "fr"),
    ("Envoie-le à marie-eve tiret bas lavoie A commercial videotron point ca, merci.",
     "Envoie-le à marie-eve_lavoie@videotron.ca, merci.", "fr"),
    ("Mon courriel : sophie, à commercial, outlook point com. Merci.", "Mon courriel : sophie@outlook.com. Merci.", "fr"),
    ("Mon courriel est jean123 a commercial hotmail.com.", "Mon courriel est jean123@hotmail.com.", "fr"),
    ("Visitez notre site exemple point com pour plus d'info.", "Visitez notre site exemple.com pour plus d'info.", "fr"),
    ("Allez sur www point gouv point qc point ca", "Allez sur www.gouv.qc.ca", "fr"),
    ("Mentionne arobase Marie dans le message", "Mentionne @Marie dans le message", "fr"),
    ("Tom et Jerry esperluette Cie", "Tom et Jerry & Cie", "fr"),
    ("le dossier 2024 barre oblique 15", "le dossier 2024/15", "fr"),
    ("john dot smith at gmail dot com", "john.smith@gmail.com", "en"),
    ("email me at john at example dot com please", "email me at john@example.com please", "en"),
    ("Hugo point Martin à commercial Desjardins point com", "hugo.martin@desjardins.com", None),
])
def test_spoken_symbols(said, typed, lang):
    assert symbols.apply(said, lang) == typed


@pytest.mark.parametrize("text, lang", [
    ("C'est le point important de la réunion.", "fr"),
    ("Il est à la maison, on se voit à midi.", None),
    ("Meet me at the office at noon.", "en"),
    ("Écris à info@exemple.com demain", "fr"),
    ("J'ai trois points à voir avec toi, point final.", "fr"),
])
def test_ordinary_speech_untouched(text, lang):
    assert symbols.apply(text, lang) == text


def test_voice_commands_after_symbols_keep_the_address():
    text = symbols.apply("Bonjour virgule écris à luc point roy a commercial bell point ca point final", "fr")
    assert commands.apply(text, "fr") == "Bonjour, écris à luc.roy@bell.ca."


def test_help_rows():
    assert symbols.reference("fr")[0][1] == "@" and symbols.reference("en")


# 0.20.13: how Whisper really writes them (commas, periods, capitals, « www. clover. com », « A. Commercial »…)
@pytest.mark.parametrize("said", [
    "Allez sur www.clover.com, slash, dashboard.",
    "Allez sur www.clover.com barre oblique dashboard.",
    "Allez sur WWW.Clover.com. Slash dashboard.",
    "Allez sur www, point, clover, point, com, barre oblique, dashboard.",
])
def test_web_address_with_path(said):
    assert symbols.apply(said, "fr") == "Allez sur www.clover.com/dashboard."


@pytest.mark.parametrize("said", [
    "Allez sur w w w point clover point com barre oblique dashboard",
    "Allez sur www. clover. com slash dashboard",
    "Allez sur double v double v double v point clover point com slash dashboard",
])
def test_www_spoken(said):
    assert symbols.apply(said, "fr") == "Allez sur www.clover.com/dashboard"


@pytest.mark.parametrize("said", [
    "Écris à jean.tremblay @gmail.com",
    "Écris à jean point tremblay @gmail.com",
    "Écris à Jean, point, Tremblay, arobas, gmail, point, com",
    "Écris à jean point tremblay à robas gmail point com",
    "Écris à jean point tremblay arroba gmail point com",
    "Écris à jean point tremblay, A commercial. Gmail point com",
    "Écris à jean point tremblay A. Commercial, gmail point com",
])
def test_at_as_whisper_writes_it(said):
    assert symbols.apply(said, "fr") == "Écris à jean.tremblay@gmail.com"


@pytest.mark.parametrize("text", [
    "J'ai fini. Ca va bien.", "Le rapport 2024-2025 est prêt.", "Elle a parlé à Robert, puis à Marie.",
    "Le prix est de 5.50 $ par mois.", "M. Tremblay arrive à 9 h.", "Version 0.20.12 publiée.",
])
def test_more_ordinary_speech(text):
    assert symbols.apply(text, None) == text


# ---- 0.20.17: « tiret » / « trait d'union » outside an address -----------------------------------------------
@pytest.mark.parametrize("said, typed", [
    ("Jean tiret Pierre est arrivé.", "Jean-Pierre est arrivé."),
    ("Jean, tiret, Pierre.", "Jean-Pierre."),
    ("C'est un porte trait d'union monnaie.", "C'est un porte-monnaie."),
    ("Le numéro est A tiret 12.", "Le numéro est A-12."),
    ("Ajoute un tiret ici.", "Ajoute un tiret ici."),
    ("tiret acheter du lait", "- acheter du lait"),
    ("Liste:\nTiret pain\ntiret lait", "Liste:\n- pain\n- lait"),
    ("Liste à la ligne tiret pain", "Liste à la ligne - pain"),
    ("jean tiret bas tremblay a commercial gmail point com", "jean_tremblay@gmail.com"),
    ("marie tiret eve a commercial gmail point com", "marie-eve@gmail.com"),
    # Whisper glues the spoken word to its neighbours
    ("Jean-Tiret-Pierre est arrivé.", "Jean-Pierre est arrivé."),
    ("Marie-tiret-Ève Tremblay", "Marie-Ève Tremblay"),
    ("C'est un porte-trait-d'union-monnaie.", "C'est un porte-monnaie."),
    ("Jean-trait d'union-Pierre", "Jean-Pierre"),
    ("Saint-tiret Jérôme", "Saint-Jérôme"),
    ("Est-ce que ça marche?", "Est-ce que ça marche?"),
])
def test_hyphen_fr(said, typed):
    assert symbols.apply(said, "fr") == typed


def test_hyphen_en_and_auto():
    assert symbols.apply("a well hyphen known fact", "en") == "a well-known fact"
    assert symbols.apply("the hyphen is long", "en") == "the hyphen is long"
    assert symbols.apply("Jean tiret Pierre", None) == "Jean-Pierre"


# ---- 0.20.23: Réglages « tiret » with spaces ---------------------------------------------------------------------
def test_dash_spaced_setting():
    said = "Prospection tiret le client a suspendu récemment."
    assert symbols.apply(said, "fr") == "Prospection-le client a suspendu récemment."
    assert symbols.apply(said, "fr", dash_spaced=True) == "Prospection - le client a suspendu récemment."
    assert symbols.apply("Prospection-tiret-le client", "fr", True) == "Prospection - le client"
    assert symbols.apply("porte trait d'union monnaie", "fr", True) == "porte-monnaie"     # always joined
    assert symbols.apply("marie tiret eve a commercial gmail point com", "fr", True) == "marie-eve@gmail.com"
    assert symbols.apply("tiret pain", "fr", True) == "- pain"


# ---- 0.20.24: Whisper writes the dash itself, glued ------------------------------------------------------------
def test_dash_spaced_when_whisper_types_the_dash():
    assert symbols.apply("Prospection-le client a suspendu récemment.", "fr", True) == \
        "Prospection - le client a suspendu récemment."
    assert symbols.apply("Suivi-l'appel est prévu.", "fr", True) == "Suivi - l'appel est prévu."
    assert symbols.apply("Prospection-le client", None, True) == "Prospection - le client"
    # real French hyphens stay
    for kept in ("Dis-le moi.", "Prends-la avec toi.", "Jean-Pierre arrive.", "Est-ce que tu viens?",
                 "Fais-le maintenant.", "peut-être le client", "Donne-les à Marie."):
        assert symbols.apply(kept, "fr", True) == kept
    # switch off: nothing changes
    assert symbols.apply("Prospection-le client", "fr") == "Prospection-le client"


def test_settings_v7_turns_dash_spaced_on(tmp_path, monkeypatch):
    import json

    from voice_typer import config

    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"settings_version": 6, "dash_spaced": False}), encoding="utf-8")
    monkeypatch.setattr(config, "SETTINGS_FILE", f)
    cfg = config.Config.load()
    assert cfg.dash_spaced is True and cfg.settings_version == 7
    f.write_text(json.dumps({"settings_version": 7, "dash_spaced": False}), encoding="utf-8")
    assert config.Config.load().dash_spaced is False      # chosen after the move: kept


# ---- 0.20.25: Whisper glues the dash before any word ----------------------------------------------------------
def test_dash_spaced_glued_before_any_word():
    assert symbols.apply("Prospection-aller de l'avant.", "fr", True) == "Prospection - aller de l'avant."
    assert symbols.apply("PROSPECTION-ALLER DE L'AVANT", "fr", True) == "PROSPECTION - ALLER DE L'AVANT"
    for kept in ("Dis-moi tout.", "Celui-ci est bon.", "Peut-être demain.", "Le compte-rendu est prêt.",
                 "Jean-Pierre arrive.", "Rendez-vous demain.", "Trente-deux cartes.", "Le week-end prochain.",
                 "Une approche socio-économique.", "Après-midi libre.", "Pensez-vous venir?", "Allons-y.",
                 "Le porte-parole parle.", "Le bien-être.", "Le mot-clé.", "Un e-mail.",
                 "Écris à marie-eve@gmail.com demain.", "Va sur www.mon-site.com maintenant."):
        assert symbols.apply(kept, "fr", True) == kept
    assert symbols.apply("Prospection-aller de l'avant.", "fr") == "Prospection-aller de l'avant."
