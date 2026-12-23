"""Numbers written as words before they are read aloud (the reverse of numerals.py).

The Supertonic voices guess how digits sound and get phone numbers and amounts wrong, mostly in French."""

import re

_FR = ("zéro un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize").split()
_FR_TENS = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}
_EN = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
       "seventeen eighteen nineteen").split()
_EN_TENS = {2: "twenty", 3: "thirty", 4: "forty", 5: "fifty", 6: "sixty", 7: "seventy", 8: "eighty", 9: "ninety"}


# These voices say the x of these words « ks », and « dix-huit » as « dix »: written as they sound, also when the text
# itself has the word.
_SOUNDS_FR = [(re.compile(pattern, re.I), sound) for pattern, sound in (
    (r"\bsoixant", "soissant"), (r"\bdix[- ]sept", "disset"), (r"\bdix[- ]huit", "dizuit"),
    (r"\bdix[- ]neu(?=[fv])", "dizneu"))]


def _fr(n: int) -> str:
    if n < 17:
        return _FR[n]
    if n < 20:
        return "dix-" + _FR[n - 10]
    if n < 70:
        tens, unit = divmod(n, 10)
        return _FR_TENS[tens] + ("" if not unit else " et un" if unit == 1 else "-" + _FR[unit])
    if n < 80:
        return "soixante et onze" if n == 71 else "soixante-" + _fr(n - 60)
    if n < 100:
        return "quatre-vingts" if n == 80 else "quatre-vingt-" + _fr(n - 80)
    for size, name in ((10**9, "milliard"), (10**6, "million"), (1000, "mille"), (100, "cent")):
        if n >= size:
            many, rest = divmod(n, size)
            if size > 1000:
                head = f"{_fr(many)} {name}" + ("s" if many > 1 else "")
            else:
                head = name if many == 1 else f"{_fr(many)} {name}"
            return head + (" " + _fr(rest) if rest else "")
    raise ValueError(n)


def _en(n: int) -> str:
    if n < 20:
        return _EN[n]
    if n < 100:
        tens, unit = divmod(n, 10)
        return _EN_TENS[tens] + (" " + _EN[unit] if unit else "")
    for size, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand"), (100, "hundred")):
        if n >= size:
            many, rest = divmod(n, size)
            link = " and " if size == 100 else " "
            return f"{_en(many)} {name}" + (link + _en(rest) if rest else "")
    raise ValueError(n)


def _digits(text: str, lang: str) -> str:
    return " ".join((_FR if lang == "fr" else _EN)[int(c)] for c in text if c.isdigit())


def _whole(text: str, lang: str) -> str:
    """A run of digits: a quantity, or digit by digit (codes: leading zero, 8 digits and more)."""
    if len(text) > 7 or (len(text) > 1 and text[0] == "0"):
        return _digits(text, lang)
    return _fr(int(text)) if lang == "fr" else _en(int(text))


def _decimals(text: str, lang: str) -> str:
    if lang == "en" or text[0] == "0" or len(text) > 2:
        return _digits(text, lang)
    return _fr(int(text))


_SPACE = "[ \u00a0\u202f]"
_NUMBER = rf"\d{{1,3}}(?:{_SPACE}\d{{3}})+(?:[.,]\d{{1,2}})?(?!\d)|\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?(?!\d)|\d+(?:[.,]\d+)?"
_PHONE = re.compile(r"(?<![\d.,])(?:\+?1[ .\-]?)?\(?(\d{3})\)?[ .\-\u00a0](\d{3})[ .\-\u00a0\u2011](\d{4})(?!\d)")
_MONEY = re.compile(rf"(?<![\w.,])(?:([$€£]){_SPACE}?({_NUMBER})|({_NUMBER}){_SPACE}?([$€£]))(?:{_SPACE}?(?:CAD|USD|CA|US)\b)?")
_HOUR_FR = re.compile(rf"(?<![\w.,])(\d{{1,2}}){_SPACE}?h(?:{_SPACE}?(\d{{2}}))?(?![\w])")
_CLOCK = re.compile(r"(?<![\w.,:])(\d{1,2}):(\d{2})(?![\w:])")
_PERCENT = re.compile(rf"({_NUMBER}){_SPACE}?%")
_YEAR_EN = re.compile(r"(?<![\w.,$-])(1[1-9]|20)(\d{2})(?![\w%-]|[.,]\d)")
_ANY = re.compile(rf"(?<![\w.,/:\-])({_NUMBER})(?![\w/:]|[.,\-]\d)")
_LEFT = re.compile(r"\d+")
_CURRENCY = {"fr": {"$": "dollar", "€": "euro", "£": "livre"}, "en": {"$": "dollar", "€": "euro", "£": "pound"}}


_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_IRREGULAR_EN = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth",
                 "nine": "ninth", "twelve": "twelfth"}


def _ordinal(n: int, lang: str) -> str:
    said = _fr(n) if lang == "fr" else _en(n)
    if lang == "fr":
        said = said[:-1] if said.endswith("vingts") else said
        said = {"cinq": said + "u", "neuf": said[:-1] + "v"}.get(re.split("[ -]", said)[-1], said.rstrip("e"))
        return said + "ième"
    *head, last = said.split()
    last = _IRREGULAR_EN.get(last) or (last[:-1] + "ieth" if last.endswith("y") else last + "th")
    return " ".join([*head, last])


def _parts(number: str) -> tuple[str, str]:
    """« 1 250,75 » / "1,250.75" → ("1250", "75")."""
    number = re.sub(_SPACE, "", number)
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", number):
        number = number.replace(",", "")
    whole, _, decimals = number.replace(",", ".").partition(".")
    return whole, decimals


def _number(number: str, lang: str) -> str:
    whole, decimals = _parts(number)
    said = _whole(whole, lang)
    if decimals:
        said += (" virgule " if lang == "fr" else " point ") + _decimals(decimals, lang)
    return said


def _money(m: re.Match, lang: str) -> str:
    whole, cents = _parts(m[2] or m[3])
    if len(cents) > 2:
        return _number(m[2] or m[3], lang) + " " + _CURRENCY[lang][m[1] or m[4]] + "s"
    amount, cents = int(whole), int(cents.ljust(2, "0") or 0)
    name = _CURRENCY[lang][m[1] or m[4]]
    if not amount and cents:
        return (_fr(cents) if lang == "fr" else _en(cents)) + (" cent" if cents == 1 else " cents")
    if lang == "fr":
        one = "une" if name == "livre" else "un"
        said = (one if amount == 1 else _fr(amount)) + (" de " if amount and amount % 10**6 == 0 else " ")
        said += name + ("s" if amount > 1 else "")
        return said + (f" et {_fr(cents)}" + (" cent" if cents == 1 else " cents") if cents else "")
    said = f"{_en(amount)} {name}" + ("" if amount == 1 else "s")
    return said + (f" and {_en(cents)}" + (" cent" if cents == 1 else " cents") if cents else "")


def _hour(m: re.Match) -> str:
    hour, minutes = int(m[1]), int(m[2] or 0)
    if hour > 24 or minutes > 59:
        return m[0]
    return ("une heure" if hour == 1 else f"{_fr(hour)} heure" + ("s" if hour > 1 else "")) + (
        f" {_fr(minutes)}" if minutes else "")


def _clock(m: re.Match) -> str:
    hour, minutes = int(m[1]), int(m[2])
    if hour > 24 or minutes > 59:
        return m[0]
    return _en(hour) + ("" if not minutes else f" oh {_en(minutes)}" if minutes < 10 else f" {_en(minutes)}")


def _year(m: re.Match) -> str:
    century, rest = int(m[1]), int(m[2])
    if century == 20 and rest < 10:
        return _en(int(m[0]))
    return _en(century) + (" hundred" if not rest else f" oh {_en(rest)}" if rest < 10 else " " + _en(rest))


def numbers_as_words(text: str, lang: str) -> str:
    text = _PHONE.sub(lambda m: ", ".join(_digits(g, lang) for g in m.groups()), text)
    text = _MONEY.sub(lambda m: _money(m, lang), text)
    text = _PERCENT.sub(lambda m: _number(m[1], lang) + (" pour cent" if lang == "fr" else " percent"), text)
    if lang == "fr":
        text = _HOUR_FR.sub(_hour, text)
        text = _CLOCK.sub(_hour, text)
        text = re.sub(r"(?<!\w)1er\b", "premier", text)
        text = re.sub(r"(?<!\w)1(?:re|ère)\b", "première", text)
        text = re.sub(r"(?<![\w.,])(\d{1,3})(?:e|ème|ième)\b", lambda m: _ordinal(int(m[1]), lang), text)
    else:
        text = _CLOCK.sub(_clock, text)
        text = re.sub(rf"\b({_MONTHS}) (\d{{1,2}})(?:st|nd|rd|th)?(?![\w:]|[.,]\d)",
                      lambda m: f"{m[1]} {_ordinal(int(m[2]), lang)}", text)
        text = re.sub(r"(?<![\w.,])(\d{1,3})(?:st|nd|rd|th)\b", lambda m: _ordinal(int(m[1]), lang), text)
        text = _YEAR_EN.sub(_year, text)
    text = _ANY.sub(lambda m: _number(m[1], lang), text)
    # what is left sits in a code, a date with slashes, a word (« B2B »): each run on its own
    text = _LEFT.sub(lambda m: f" {_whole(m[0], lang)} ", text)
    if lang == "fr":
        for pattern, sound in _SOUNDS_FR:
            text = pattern.sub(sound, text)
    return re.sub(" {2,}", " ", text).strip()
