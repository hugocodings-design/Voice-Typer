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
