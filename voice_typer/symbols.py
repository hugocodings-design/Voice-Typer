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
_COMMAND_AFTER_POINT = {"final", "virgule", "d", "d'interrogation", "d'exclamation", "à", "a", "de", "par", "du",
                        "important", "de vue"}
_EDGE = "«»\"“”()[]{},;:!?…"


def _words(phrase: str) -> str:
    parts = re.split(r"[\s\-]+", phrase)
    return r"[\s\-]+".join(re.escape(p).replace("'", "['’]") for p in parts)


def _alt(phrases) -> str:
    return "|".join(_words(p) for p in sorted(phrases, key=len, reverse=True))


def _langs(language):
    return [language] if language in _SEP else ["fr", "en"]


# how Whisper writes "@" when it hears it (« A. Commercial », « à robas », « arroba »…)
_AT_FR = (r"[aà]\.?[ \t-]*commerciale?|at[ \t]+commercial|[aà][ \t-]?r{1,2}obas?e?z?|"
          r"arr?oba(?:s|se|z)?|arr?obase|@")
_AT_EN = r"at[ \t]+(?:sign|symbol)|commercial[ \t]+at|@"
_WWW = (r"\b(?:w[ \t.]{0,2}w[ \t.]{0,2}w|double[ \t-]?v[ \t-]+double[ \t-]?v[ \t-]+double[ \t-]?v|"
        r"triple[ \t-]?w|trois[ \t]+w|3[ \t]*w)\b")


def _replace_symbols(text: str, lang: str) -> str:
    at = _AT_FR if lang == "fr" else _AT_EN
    # Whisper puts commas / periods around what it hears as a separate word: « jean, A. Commercial, gmail »
    text = re.sub(rf"[ \t]*[,.]?[ \t]*(?<![\w@])(?:{at})(?![\w])[ \t]*(?:[,.](?=[ \t]*\w))?[ \t]*", " @ ", text,
                  flags=re.I)
    if lang == "en":   # "john at gmail dot com" / "john at gmail.com": "at" only before a domain
        text = re.sub(r"(?<=\w)[ \t]+at[ \t]+(?=[\w-]+(?:\.[a-z]|[ \t,]+(?:dot|point)[ \t,]+\w))", " @ ", text,
                      flags=re.I)
    text = re.sub(_WWW, "www", text, flags=re.I)
    for phrases, symbol, attach in SYMBOLS[lang]:
        if attach == "both":    # « com, slash, dashboard » / « com. Slash dashboard »: Whisper's punctuation goes
            pat = rf"[ \t]*[,.]?[ \t]*\b(?:{_alt(phrases)})\b[ \t]*[,.]?[ \t]*"
        else:
            pat = rf"[ \t]*\b(?:{_alt(phrases)})\b[ \t]*"
        rep = {"both": " " + symbol + " ", "next": " " + symbol, "space": " " + symbol + " "}[attach]
        text = re.sub(pat, lambda _m, r=rep: r, text, flags=re.I)
    return text


# ---- putting an address back together ----------------------------------------------------------------------
_TOKEN = re.compile(r"(\s*)(\w+(?:[.\-_]\w+)*|.)", re.UNICODE)


def _tokens(text: str) -> list[tuple[str, str]]:
    """(spaces before, token): words keep inner dots / hyphens ("gmail.com", "marie-eve"); every other character
    is its own token. "".join(space + token) gives the text back unchanged."""
    out = [(m.group(1), m.group(2)) for m in _TOKEN.finditer(text)]
    tail = text[len("".join(a + b for a, b in out)):]
    if tail:
        out.append((tail, ""))
    return out


def _is_word(tok: str) -> bool:
    return bool(tok) and (tok[0].isalnum() or tok[0] == "_")


def _skip_commas(toks, j) -> int:
    while j < len(toks) and toks[j][1] == ",":
        j += 1
    return j


def _sep(toks, j, seps) -> tuple[str, int] | None:
    """Separator at toks[j] → (symbol, index after it). Spoken (« point », « tiret bas »), or typed by Whisper."""
    tok = toks[j][1] if j < len(toks) else ""
    if tok in ("@", "/", ".", "-", "_"):
        return tok, j + 1
    for phrase, sym in sorted(seps.items(), key=lambda kv: -len(kv[0])):
        words = [w for w in re.split(r"[\s\-']+", phrase) if w]
        k, ok = j, True
        for w in words:
            while k < len(toks) and toks[k][1] in ("'", "’", "-"):
                k += 1
            if k >= len(toks) or toks[k][1].lower() != w:
                ok = False
                break
            k += 1
        if ok:
            return sym, k
    return None


def _domain_ok(text: str) -> bool:
    host = text.split("/")[0].split("@")[-1]
    labels = [x for x in host.split(".") if x]
    return len(labels) >= 2 and (labels[-1].lower() in TLDS or labels[0].lower() == "www")


def _chain(toks, i, seps):
    """An address starting at toks[i] → (text, index after it), or None."""
    parts = [toks[i][1]]
    has_at = "@" in parts[0]
    www = parts[0].lower().startswith("www")
    j = i + 1
    n_tokens = 1
    while True:
        k = _skip_commas(toks, j)
        sep = _sep(toks, k, seps)
        if sep is None:
            break
        sym, k2 = sep
        k2 = _skip_commas(toks, k2)
        if k2 >= len(toks) or not _is_word(toks[k2][1]):
            break
        name = toks[k2][1]
        joined = "".join(parts)
        if sym == "@" and has_at:
            break
        if sym == "/" and not _domain_ok(joined):
            break
        if sym in ".-_" and name.lower().replace("’", "'") in _COMMAND_AFTER_POINT:
            break      # « point final », « point virgule », « point à la ligne »…
        if sym == "." and toks[k][1] == "." and not (name in TLDS or www or
                                                   (has_at and "." not in joined.split("@")[-1])):
            break      # a sentence end (« fini. Merci »), not « gmail. com »
        if toks[k][1] in ("-", "_") and toks[k][0]:
            break      # a dash between words, typed with spaces: not inside an address
        parts += [sym, name]
        has_at = has_at or sym == "@"
        j = k2 + 1
        n_tokens += 1
    text = "".join(parts)
    if n_tokens < 2 or not _domain_ok(text) or (has_at and "." not in text.split("@")[-1].split("/")[0]):
        return None
    host, slash, path = text.partition("/")
    return host.lower() + slash + path, j


def _assemble(text: str, lang: str) -> str:
    seps = _SEP[lang]
    toks = _tokens(text)
    out: list[tuple[str, str]] = []
    i = 0
    while i < len(toks):
        space, tok = toks[i]
        if _is_word(tok) and (tok.lower() not in _STOP or tok.lower() == "www"):
            found = _chain(toks, i, seps)
            if found:
                out.append((space, found[0]))
                i = found[1]
                continue
        out.append((space, tok))
        i += 1
    text = "".join(a + b for a, b in out)
    text = re.sub(r"(?<![\w@])@[ \t]+(?=[A-ZÀ-Ý])", "@", text)     # a mention: « arobase Marie » → "@Marie"
    text = re.sub(r"(?<=\w)[ \t]*([/\\])[ \t]*(?=\w)", r"\1", text)   # « 2024 barre oblique 15 » → "2024/15"
    text = re.sub(r"(?<=\w)[ \t]+_[ \t]+(?=\w)", "_", text)
    return text


# ---- « tiret » / « trait d'union » outside an address (0.20.17) ---------------------------------------------
_HYPHEN_WORDS = {"fr": ("trait d'union", "tiret"), "en": ("hyphen",)}
# a voice command (applied after us) ends right before: « à la ligne tiret » = list item, « virgule tiret » = " - "
_LINE_COMMANDS = {"ligne", "paragraphe", "line", "paragraph"}
_OTHER_COMMANDS = {"virgule", "point", "points", "exclamation", "interrogation", "comma", "period", "colon"}
_ARTICLES = {"fr": {"le", "un", "du", "au", "ce", "des", "les", "ces", "mon", "ton", "son"},
             "en": {"the", "a", "an", "this", "that"}}


def _hyphens(text: str, lang: str, dash_spaced: bool = False) -> str:
    """« Jean tiret Pierre » → Jean-Pierre (« Prospection - le client » with `dash_spaced`, Réglages, 0.20.23:
    « trait d'union » always joins), « porte trait d'union monnaie » → porte-monnaie, « tiret » at the start of
    a line → "- " (list), « un tiret » / « le tiret » (the word itself) is left alone. « tiret bas » is "_" (done
    before)."""
    words = _alt(_HYPHEN_WORDS[lang])
    # Whisper often glues the word to its neighbours: « Jean-tiret-Pierre », « porte-trait-d'union-monnaie »
    text = re.sub(rf"(?<=\w)[-‐]((?:{words}))(?=[-‐]\w|(?![\w'’-]))", r" \1", text, flags=re.I)
    text = re.sub(rf"(?<![\w'’-])((?:{words}))[-‐](?=\w)(?!bas\b)", r"\1 ", text, flags=re.I)
    pat = re.compile(rf"(?<![\w'’-])(?:{words})(?![\w'’-])(?![ \t,.]+bas\b)", re.I)
    out, last = [], 0
    for m in pat.finditer(text):
        before, after = text[last:m.start()], text[m.end():]
        prev = re.search(r"([\w'’]+)[ \t]*[,.]?[ \t]*\Z", before)
        line_start = re.search(r"(?:\A|\n)[ \t]*\Z", before)
        nxt = re.match(r"[ \t]*[,.]?[ \t]*(?=[\w])", after)
        if line_start or (prev and prev.group(1).lower() in _LINE_COMMANDS):   # « à la ligne tiret pain »
            out.append(before if line_start else before[:prev.end(1)] + " ")
            out.append("- ")
            last = m.end() + (nxt.end() if nxt else len(re.match(r"[ \t]*", after).group(0)))
            continue
        if prev and prev.group(1).lower() in _ARTICLES[lang]:
            continue   # « ajoute un tiret » talks about the dash: keep the word
        if prev and prev.group(1).lower() in _OTHER_COMMANDS:   # « virgule tiret » : the command stays readable
            out.append(before[:prev.end(1)])
            out.append(" -" + (" " if nxt else ""))
            last = m.end() + (nxt.end() if nxt else 0)
            continue
        spaced = dash_spaced and not re.match(r"trait", m.group(0), re.I)
        if prev and nxt:
            out.append(before[:prev.end(1)])
            out.append(" - " if spaced else "-")
            last = m.end() + nxt.end()
        elif prev:     # at the end: « … tiret » → "…-"
            out.append(before[:prev.end(1)])
            out.append(" -" if spaced else "-")
            last = m.end()
    out.append(text[last:])
    return "".join(out)


# Whisper sometimes writes the dash itself, glued: « prospection tiret le client » → "Prospection-le client", so we
# never see « tiret ». A French hyphen never joins a word to a determiner followed by a noun (« dis-le », « prends-la »
# are followed by a pronoun, a preposition or nothing), so with `dash_spaced` that one becomes " - " (0.20.24).
_DETERMINERS = ("le", "la", "les", "l'", "l’", "un", "une", "des", "du", "mon", "ma", "mes", "ton", "ta", "tes",
                "son", "sa", "ses", "notre", "nos", "votre", "vos", "leur", "leurs", "ce", "cet", "cette", "ces")
_NOT_A_NOUN = {"moi", "toi", "lui", "leur", "nous", "vous", "y", "en", "à", "a", "au", "aux", "avec", "pour",
               "de", "dans", "sur", "sous", "par", "chez", "et", "ou", "mais", "donc", "ici", "là", "maintenant",
               "demain", "aujourd'hui", "vite", "bien", "encore", "aussi", "ensemble", "tout", "toujours", "plus",
               "pas", "ne", "svp", "s'il"}
_GLUED_DASH = re.compile(
    r"(?<=[A-Za-zÀ-ÿ]{3})[-‐](" + "|".join(re.escape(d) for d in sorted(_DETERMINERS, key=len, reverse=True))
    + r")(?:(?<=['’])|[ \t]+)([A-Za-zÀ-ÿ'’]+)", re.I)


def _space_glued_dash(text: str) -> str:
    def fix(m):
        if m.group(2).lower() in _NOT_A_NOUN or m.group(2).lower().startswith("qu"):   # « est-ce que »
            return m.group(0)
        sep = "" if m.group(1)[-1] in "'’" else " "
        return f" - {m.group(1)}{sep}{m.group(2)}"
    return _real_hyphen_or_space(_GLUED_DASH.sub(fix, text))


# 0.20.25: Whisper glues it before any word too: « Prospection-aller de l'avant ». A dash typed by Whisper between two
# ordinary words is spaced unless it looks like a real French hyphen: a pronoun / particle after it (« dis-moi »,
# « celui-ci », « peut-être »), a compound's usual first part (« compte-rendu », « après-midi », « porte-parole »),
# a short first part (« est-ce », « mi-temps »), a learned prefix ending in -o (« socio-économique »), a proper noun
# (« Jean-Pierre ») or a number (« vingt-deux »).
_HYPHEN_AFTER = {"moi", "toi", "lui", "leur", "nous", "vous", "le", "la", "les", "y", "en", "on", "il", "elle",
                 "ils", "elles", "je", "tu", "ce", "ci", "là", "même", "mêmes", "être", "bas", "dessus", "dessous",
                 "delà", "dedans", "dehors", "devant", "derrière", "clé", "clés", "cadre", "cadres", "cadeau",
                 "cadeaux", "type", "types", "up", "in", "out", "on", "off", "back", "end", "mail", "mails"}
_HYPHEN_BEFORE = {
    "après", "avant", "arrière", "sous", "contre", "entre", "demi", "semi", "anti", "auto", "extra", "ultra",
    "super", "hyper", "multi", "inter", "intra", "infra", "vice", "post", "quasi", "porte", "garde", "lave", "tire",
    "pare", "coupe", "couvre", "sèche", "essuie", "ouvre", "presse", "casse", "chasse", "cache", "gratte", "passe",
    "abat", "brise", "perce", "serre", "taille", "chauffe", "compte", "code", "haut", "bien", "savoir", "grand",
    "grande", "petit", "petite", "belle", "beau", "arc", "chef", "week", "check", "follow", "plate", "chou",
    "nord", "ouest", "libre", "self", "lieu", "pause", "point", "rendez", "celui", "celle", "ceux", "celles",
    "peut", "quatre", "cinq", "sept", "huit", "neuf", "vingt", "trente", "quarante", "cinquante", "soixante",
    "cent", "mille", "trois", "deux", "franco", "laisser", "hors", "faire", "état", "états", "non"}
_WORD_DASH_WORD = re.compile(   # never inside an address: nothing glued with @ . / around it
    r"(?<![\w'’@./-])([A-Za-zÀ-ÿ]+)[-‐]([A-Za-zÀ-ÿ]+)(?![\w'’@/-])(?!\.\w)")


def _real_hyphen_or_space(text: str) -> str:
    def fix(m):
        a, b = m.group(1), m.group(2)
        al, bl = a.lower(), b.lower()
        all_caps = a.isupper() and b.isupper()
        if (len(a) < 4 or bl in _HYPHEN_AFTER or al in _HYPHEN_BEFORE or al.endswith("o")
                or (b[0].isupper() and not all_caps)):
            return m.group(0)
        return f"{a} - {b}"
    return _WORD_DASH_WORD.sub(fix, text)


def apply(text: str, language: str | None, dash_spaced: bool = False) -> str:
    """Spoken symbols → symbols, spoken addresses → addresses. language None (auto) tries French then English.
    `dash_spaced` (config.dash_spaced): « tiret » between two words gives " - " instead of joining them."""
    if not text:
        return text
    for lang in _langs(language):
        text = _replace_symbols(text, lang)
        text = _assemble(text, lang)
        text = _hyphens(text, lang, dash_spaced)
        if dash_spaced and lang == "fr":
            text = _space_glued_dash(text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"[ \t]+([,.])(?=\s|$)", r"\1", text)
    return text.strip(" \t")


def reference(ui: str) -> list[tuple[str, str]]:
    """Rows for the Aide page (what to say → what you get)."""
    if ui == "fr":
        return [("« a commercial » / « arobase »", "@"),
                ("« jean point tremblay a commercial gmail point com »", "jean.tremblay@gmail.com"),
                ("« exemple point com »  ·  « tiret » / « souligné » dans une adresse", "exemple.com  ·  -  _"),
                ("« Jean tiret Pierre »  ·  « porte trait d'union monnaie »", "Jean-Pierre  ·  porte-monnaie"),
                ("« esperluette » / « barre oblique » / « dièse » / « astérisque »", "&  /  #  *")]
    return [("“at sign” (or “at” inside an address)", "@"),
            ("“john dot smith at gmail dot com”", "john.smith@gmail.com"),
            ("“example dot com”  ·  “dash” / “underscore” in an address", "example.com  ·  -  _"),
            ("“well hyphen known”", "well-known"),
            ("“ampersand” / “slash” / “hashtag” / “asterisk”", "&  /  #  *")]
