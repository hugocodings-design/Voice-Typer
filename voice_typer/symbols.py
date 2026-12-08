"""Symbols said out loud → the symbol: « a commercial » / « arobase » → "@", e-mail addresses and web addresses
put back together ("jean point tremblay a commercial gmail point com" → "jean.tremblay@gmail.com").

Whisper writes what it hears, so a spoken address arrives as words. Applied with the voice commands (same
switch, Aide page), after numbers and dictionary, before `commands.apply` (whose « virgule » / « point final »
must not touch an address) and before any AI rewriting, so the writing AI gets the finished address.

Only phrases that cannot be ordinary speech are replaced everywhere (« arobase », « a commercial »,
« esperluette », « barre oblique »…). « point », « tiret », « souligné » (and dot, dash, underscore) only become
symbols INSIDE an address: next to an "@", or a name followed by « point com / ca / org… ».
"""

import re

# ---- symbols that are never ordinary words (replaced everywhere) -------------------------------------------
_AT = {
    "fr": ("a commercial", "à commercial", "a commerciale", "à commerciale", "a-commercial", "arobase", "arrobase", "arobas", "arrobas", "arobaz", "at commercial"),
    "en": ("at sign", "at symbol", "commercial at"),
}
SYMBOLS = {   # (spoken forms, symbol, attach): attach "both" = no space on either side, "space" = a word of its own
    "fr": [
        (("esperluette", "et commercial", "perluette"), "&", "space"),
        (("barre oblique inversée", "barre oblique inverse", "antislash", "anti-slash", "barre inversée"), "\\", "both"),
        (("barre oblique", "slash"), "/", "both"),
        (("dièse", "hashtag", "carré dièse"), "#", "next"),
        (("astérisque",), "*", "space"),
        (("signe de dollar", "signe dollar", "symbole de dollar", "symbole dollar"), "$", "space"),
        (("signe égal", "signe égale", "signe d'égalité"), "=", "space"),
        (("signe plus",), "+", "space"),
        (("tiret bas",), "_", "both"),
    ],
    "en": [
        (("ampersand",), "&", "space"),
        (("backslash", "back slash"), "\\", "both"),
        (("forward slash", "slash"), "/", "both"),
        (("hashtag", "pound sign", "hash sign"), "#", "next"),
        (("asterisk",), "*", "space"),
        (("dollar sign",), "$", "space"),
        (("equals sign", "equal sign"), "=", "space"),
        (("plus sign",), "+", "space"),
    ],
}

# ---- separators that are symbols only inside an address ----------------------------------------------------
_SEP = {
    "fr": {"point": ".", "tiret": "-", "trait d'union": "-", "souligné": "_", "soulignement": "_",
           "tiret bas": "_", "underscore": "_", "barre de soulignement": "_"},
    "en": {"dot": ".", "period": ".", "point": ".", "dash": "-", "hyphen": "-", "underscore": "_"},
}
TLDS = {"com", "ca", "net", "org", "fr", "io", "info", "gouv", "gov", "edu", "be", "ch", "us", "uk", "co", "biz",
        "quebec", "app", "dev", "ai", "me", "tv"}
# words that never start an address (« c'est le point… »), so a chain does not swallow the sentence before it
_STOP = {
    "le", "la", "les", "l", "un", "une", "des", "de", "du", "d", "au", "aux", "à", "a", "et", "ou", "est", "c'est",
    "mon", "ma", "mes", "ton", "ta", "son", "sa", "notre", "votre", "leur", "ce", "cet", "cette", "ces", "en",
    "sur", "par", "pour", "avec", "dans", "je", "tu", "il", "elle", "on", "nous", "vous", "ils", "elles", "qui",
    "que", "quoi", "the", "an", "is", "my", "your", "our", "his", "her", "their", "to", "of", "and", "or", "at",
    "on", "in", "for", "with", "it", "this", "that", "me", "us", "email", "courriel", "adresse", "address",
    "site", "website", "web", "écrire", "write", "ici", "here", "voici", "c", "s",
}
# « point final », « point virgule », « point d'interrogation »… are voice commands, not part of an address
_COMMAND_AFTER_POINT = {"final", "virgule", "d'interrogation", "d'exclamation", "à", "de", "par", "du"}
_EDGE = "«»\"“”()[]{},;:!?…"


def _words(phrase: str) -> str:
    parts = re.split(r"[\s\-]+", phrase)
    return r"[\s\-]+".join(re.escape(p).replace("'", "['’]") for p in parts)


def _alt(phrases) -> str:
    return "|".join(_words(p) for p in sorted(phrases, key=len, reverse=True))


def _langs(language):
    return [language] if language in _AT else ["fr", "en"]


def _replace_symbols(text: str, lang: str) -> str:
    # "@" : Whisper often adds a comma / period around it (« jean, a commercial, gmail »)
    text = re.sub(rf"[ \t]*[,.]?[ \t]*\b(?:{_alt(_AT[lang])})\b[ \t]*[,.]?[ \t]*", " @ ", text, flags=re.I)
    if lang == "en":   # "john at gmail dot com": "at" only before a domain said with "dot"
        text = re.sub(r"(?<=\w)[ \t]+at[ \t]+(?=[\w-]+[ \t,]+(?:dot|point)[ \t]+\w)", " @ ", text, flags=re.I)
    for phrases, symbol, attach in SYMBOLS[lang]:
        pat = rf"[ \t]*\b(?:{_alt(phrases)})\b[ \t]*"
        rep = {"both": symbol, "next": " " + symbol, "space": " " + symbol + " "}[attach]
        text = re.sub(pat, lambda _m, r=rep: r, text, flags=re.I)
    return text


# ---- putting an address back together ----------------------------------------------------------------------
def _split(text: str):
    """Tokens: (leading spaces, word, trailing punctuation). Words keep inner dots / hyphens ("gmail.com")."""
    return [(m.group(1), m.group(2)) for m in re.finditer(r"(\s*)(\S+)", text)]


def _core(token: str) -> tuple[str, str, str]:
    start = 0
    while start < len(token) and token[start] in _EDGE:
        start += 1
    end = len(token)
    while end > start and token[end - 1] in _EDGE + ".":
        end -= 1
    return token[:start], token[start:end], token[end:]


_NAME = re.compile(r"[\w][\w.\-]*", re.UNICODE)


def _is_name(word: str) -> bool:
    return bool(word) and bool(_NAME.fullmatch(word))


def _sep_at(tokens, i, seps) -> tuple[str, int] | None:
    """Separator spoken at tokens[i] (one or several words) → (symbol, number of tokens)."""
    for phrase, sym in sorted(seps.items(), key=lambda kv: -len(kv[0])):
        words = re.split(r"[\s\-]+", phrase)
        got = [_core(t[1])[1].lower().replace("’", "'") for t in tokens[i:i + len(words)]]
        if len(got) == len(words) and got == words:
            return sym, len(words)
    return None


def _assemble(text: str, lang: str) -> str:
    seps = _SEP[lang]
    tokens = _split(text)
    out: list[tuple[str, str]] = []
    i = 0
    while i < len(tokens):
        space, tok = tokens[i]
        pre, word, post = _core(tok)
        at = word == "@" or ("@" in word and not word.startswith("@"))
        starts_domain = (_is_name(word) and word.lower() not in _STOP and not pre
                         and _domain_follows(tokens, i, seps))
        if not (at or starts_domain):
            out.append((space, tok))
            i += 1
            continue
        start, space0, post0 = i, space, post
        before = list(out)
        if word == "@":       # left part: words joined by spoken separators, taken back from what was written
            left, out = _take_left(out, seps)
            if left:
                space = out.pop()[0]
            body, i, post, pre = left + "@", i + 1, "", ""
        else:
            body, i = word, i + 1
            if not at and post and post != ".":
                out.append((space, tok))
                continue
        # right part: name (sep name)* — "gmail point com", or Whisper's own "gmail. com"
        expect_name = body.endswith("@")
        while i < len(tokens):
            _, t = tokens[i]
            p, w, q = _core(t)
            if expect_name:
                if p or not _is_name(w):
                    break
                body += w
                post = q
                i += 1
                expect_name = False
                if q and q != "." and q.strip("."):
                    break
                if q == "." and i < len(tokens) and _core(tokens[i][1])[1].lower() in TLDS:
                    body += "."
                    post = ""
                    expect_name = True
                continue
            if post and post != ".":
                break
            sep = _sep_at(tokens, i, seps)
            if sep is None or i + sep[1] >= len(tokens):
                break
            nxt = _core(tokens[i + sep[1]][1])
            if nxt[0] or not _is_name(nxt[1]) or nxt[1].lower().replace("’", "'") in _COMMAND_AFTER_POINT:
                break
            body += sep[0]
            post = ""
            i += sep[1]
            expect_name = True
        if expect_name:           # dangling separator: give the words back
            body = body.rstrip(".-_")
        if word == "@" and ("." not in body.partition("@")[2] or body.startswith("@")):
            # no domain after it: not an address but a mention (« arobase Marie » → "@Marie"), or "@" alone
            out = before
            nxt = tokens[start + 1] if start + 1 < len(tokens) else None
            p2, w2, q2 = _core(nxt[1]) if nxt else ("", "", "")
            if nxt and _is_name(w2) and not p2:
                out.append((space0, "@" + w2 + q2))
                i = start + 2
            else:
                out.append((space0, "@" + post0))
                i = start + 1
            continue
        address = body.lower() if "@" in body or "." in body else body
        out.append((space, pre + address + post))
    text = "".join(s + t for s, t in out)
    return re.sub(r"(\S)[ \t]+@[ \t]+(\S)", r"\1@\2", text)


def _domain_follows(tokens, i, seps) -> bool:
    """tokens[i] starts "name (point name)* point <tld>" (a web address said out loud)."""
    j = i + 1
    while j < len(tokens):
        sep = _sep_at(tokens, j, seps)
        if sep is None or sep[0] != "." or j + sep[1] >= len(tokens):
            return False
        nxt = _core(tokens[j + sep[1]][1])
        if nxt[0] or not _is_name(nxt[1]) or nxt[1].lower().replace("’", "'") in _COMMAND_AFTER_POINT:
            return False
        if nxt[1].lower() in TLDS:
            return True
        j += sep[1] + 1
    return False


def _take_left(out, seps) -> tuple[str, list]:
    """Rebuild the part before "@" from the tokens already written: "jean point tremblay" → "jean.tremblay"."""
    parts: list[str] = []
    k = len(out)
    while k > 0:
        _, tok = out[k - 1]
        pre, word, post = _core(tok)
        if not _is_name(word) or (post and post not in (".", ",")) or (parts and post == ","):
            break
        if parts and word.lower() in _STOP:
            break
        parts.insert(0, word)
        k -= 1
        if pre:
            break
        # a spoken separator before it?
        found = None
        for phrase, sym in sorted(seps.items(), key=lambda kv: -len(kv[0])):
            n = len(re.split(r"[\s\-]+", phrase))
            if k - n - 1 < 0:
                continue
            got = [_core(t)[1].lower().replace("’", "'") for _, t in out[k - n:k]]
            if got == re.split(r"[\s\-]+", phrase):
                before = _core(out[k - n - 1][1])
                if _is_name(before[1]) and before[1].lower() not in _STOP and not before[2].strip("."):
                    found = (sym, n)
                break
        if found is None:
            break
        parts.insert(0, found[0])
        k -= found[1]
    if not parts:
        return "", out
    space = out[k][0] if k < len(out) else ""
    return "".join(parts), out[:k] + [(space, "")]


def apply(text: str, language: str | None) -> str:
    """Spoken symbols → symbols, spoken addresses → addresses. language None (auto) tries French then English."""
    if not text:
        return text
    for lang in _langs(language):
        text = _replace_symbols(text, lang)
        text = _assemble(text, lang)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip(" \t")


def reference(ui: str) -> list[tuple[str, str]]:
    """Rows for the Aide page (what to say → what you get)."""
    if ui == "fr":
        return [("« a commercial » / « arobase »", "@"),
                ("« jean point tremblay a commercial gmail point com »", "jean.tremblay@gmail.com"),
                ("« exemple point com »  ·  « tiret » / « souligné » dans une adresse", "exemple.com  ·  -  _"),
                ("« esperluette » / « barre oblique » / « dièse » / « astérisque »", "&  /  #  *")]
    return [("“at sign” (or “at” inside an address)", "@"),
            ("“john dot smith at gmail dot com”", "john.smith@gmail.com"),
            ("“example dot com”  ·  “dash” / “underscore” in an address", "example.com  ·  -  _"),
            ("“ampersand” / “slash” / “hashtag” / “asterisk”", "&  /  #  *")]
