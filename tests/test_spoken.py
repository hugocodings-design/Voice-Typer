"""Numbers written as words before the Supertonic voices read them."""

import pytest

from voice_typer.spoken import numbers_as_words


@pytest.mark.parametrize("text, said", [
    ("Il a payé 1 250,75 $ hier.",
     "Il a payé mille deux cent cinquante dollars et soissante-quinze cents hier."),
    ("Appelez le 514 555-0199 poste 42.",
     "Appelez le cinq un quatre, cinq cinq cinq, zéro un neuf neuf poste quarante-deux."),
    ("à 18h30, 15 h ou 1 h 05", "à dizuit heures trente, quinze heures ou une heure cinq"),
    ("0,50 $ et 1 $", "cinquante cents et un dollar"),
    ("3 000 000 $", "trois millions de dollars"),
    ("un taux de 2,65 %", "un taux de deux virgule soissante-cinq pour cent"),
    ("21, 71, 80, 91, 200", "vingt et un, soissante et onze, quatre-vingts, quatre-vingt-onze, deux cent"),
    ("le 1er mars, 1re fois, 2e étage, 9e, 5e", "le premier mars, première fois, deuxième étage, neuvième, cinquième"),
    ("facture 000123", "facture zéro zéro zéro un deux trois"),
    ("dix-huit clients, soixante-dix-sept", "dizuit clients, soissante-disset"),
    ("Aucun nombre ici.", "Aucun nombre ici."),
])
def test_french(text, said):
    assert numbers_as_words(text, "fr") == said


@pytest.mark.parametrize("text, said", [
    ("paid $1,250.75 on January 3, 2027",
     "paid one thousand two hundred and fifty dollars and seventy five cents on January third, twenty twenty seven"),
    ("call 514 555-0199 extension 42", "call five one four, five five five, zero one nine nine extension forty two"),
    ("at 3:05 p.m. or 6:30", "at three oh five p.m. or six thirty"),
    ("1999, 2005, 1900", "nineteen ninety nine, two thousand five, nineteen hundred"),
    ("12% more, $0.99", "twelve percent more, ninety nine cents"),
    ("the 21st and 30th", "the twenty first and thirtieth"),
])
def test_english(text, said):
    assert numbers_as_words(text, "en") == said


def test_no_digit_is_left_and_nothing_crashes():
    for text in ("24/12/2026", "B2B", "10:75", "99 h 99", "v0.21.1", "192.168.1.1", "5-6", "$1.2345", "1,2,3", "٣"):
        for lang in ("fr", "en"):
            assert not any(c in "0123456789" for c in numbers_as_words(text, lang)), text
