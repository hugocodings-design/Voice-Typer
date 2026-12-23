"""Correcting a text that is already written: the mistakes only, never the wording.

The writing AI proposes a corrected copy of each sentence; `compare` turns the differences into small changes and
`plausible` keeps only those that look like a correction (spelling, agreement, a homophone, punctuation). Anything
else the AI did — another word, a sentence added, a number or a name changed — is dropped, so the text can only change
where a change is listed. The Windows spell checker (spelling.py) has a say on every word and adds those the AI missed."""

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher

MAX_CHARS = 6000           # about two pages: beyond, the user highlights the part to correct
MAX_PIECE = 400

SYSTEM = {
    "fr": ("Tu es un correcteur. Tu reçois une phrase et tu la recopies en corrigeant seulement les fautes : "
           "orthographe, accents, accords, conjugaison, homophones (a/à, ses/ces, et/est, er/é), ponctuation "
           "manquante. Tu ne changes jamais les mots choisis, l'ordre, le ton, les noms propres, les nombres ni les "
           "mots anglais. Tu n'ajoutes rien. Si la phrase est sans faute, tu la recopies telle quelle. Tu réponds "
           "seulement avec la phrase."),
    "en": ("You are a proofreader. You receive one sentence and copy it, fixing only the mistakes: spelling, "
           "agreement, verb tense, homophones (their/there, its/it's, your/you're), missing punctuation. You never "
           "change the chosen words, their order, the tone, names, numbers or French words. You add nothing. If the "
           "sentence has no mistake, you copy it as is. You answer with the sentence only."),
}
SHOTS = {
    "fr": [("Les client on recu leur facture hier, mais il manque ses deux page.",
            "Les clients ont reçu leur facture hier, mais il manque ces deux pages."),
           ("Je vais vous envoyé le document des que possible", "Je vais vous envoyer le document dès que possible."),
           ("On se rejoint au bureau de Mme Lavoie vers 14 h 30, ça te va ?",
            "On se rejoint au bureau de Mme Lavoie vers 14 h 30, ça te va ?"),
           ("Elle ma dit que la réunion à été annuler par Kevin",
            "Elle m'a dit que la réunion a été annulée par Kevin.")],
    "en": [("The customers has recieved there invoice yesterday, but two page are missing.",
            "The customers received their invoice yesterday, but two pages are missing."),
           ("I will send you the document as soon as posible", "I will send you the document as soon as possible."),
           ("Let's meet at Ms. Lavoie's office around 2:30, does that work?",
            "Let's meet at Ms. Lavoie's office around 2:30, does that work?"),
           ("She told me that the meeting was cancel by Kevin", "She told me that the meeting was cancelled by Kevin.")],
}

_TOKEN = re.compile(r"(?:https?://|www\.)\S+|\S+@\S+|[^\W_]+(?:[.,:]\d+)*|\s+|.", re.S)
_WORD = re.compile(r"[^\W\d_]")
_CLOSED = {   # short words that agreement or spelling may exchange, add or remove, whatever their letters
    "fr": ("a à as ai ait ont on sont son est et ait es ce se ceux ces ses c s d l m n t j qu y ou où la là l'a les leur "
           "leurs mes mais met de des du dès au aux un une le en ne pas que qui quel quelle qu'elle peu peut peux ni si "
           "s'y sa ça été était"),
    "en": ("a an the to too two of off is are was were be been has have had do does did its it's it their there they're "
           "your you're then than in on at for and or that this these those who whom not no will would can could"),
}
_CLOSED = {k: set(v.split()) for k, v in _CLOSED.items()}

_RULES = {   # mistakes a small model prefers to rephrase
    "fr": [(re.compile(r"\b([Ee]st) ce (?=qu)"), r"\1-ce "), (re.compile(r"\bsi[ -](?=joints?\b)"), "ci-"), (re.compile(r"\bSi[ -](?=joints?\b)"), "Ci-")],
    "en": [(re.compile(r"\b([Aa])lot(?= of\b)"), r"\1 lot")],
}


@dataclass
class Change:
    start: int                  # place in the original text
    end: int
    old: str
    new: str
    sure: bool = True           # False: only the spell checker thinks so → proposed, not ticked
    unknown: str = ""           # the word no dictionary knows (« Ajouter au dictionnaire »)
    options: list[str] = field(default_factory=list)


def pieces(text: str) -> list[tuple[int, int]]:
    """Sentences to correct one by one: a small model stays faithful on a short text, and line ends, indents and
    bullets are never given to it."""
    found = []
    for line in re.finditer(r"[^\r\n\x0b\x07]+", text):
        body = line.group()
        lead = re.match(r"[\s>\-–—*•▪◦·]*(?:\d{1,2}[.)]\s+)?", body).end()
        a = line.start() + lead
        for part in re.finditer(r".+?(?:[.!?…]+[»\"”’)]*(?=\s+[A-ZÀ-Ý«\"“0-9])|$)", body[lead:]):
            s, e = a + part.start(), a + part.end()
            while s < e and text[s].isspace():
                s += 1
            while e > s and text[e - 1].isspace():
                e -= 1
            while e - s > MAX_PIECE:
                cut = text.rfind(" ", s, s + MAX_PIECE)
                cut = cut if cut > s else s + MAX_PIECE
                found.append((s, cut))
                s = cut + 1
            if _WORD.search(text[s:e]):
                found.append((s, e))
    return found


def _plain(word: str) -> str:
    word = unicodedata.normalize("NFD", word.lower().replace("œ", "oe").replace("æ", "ae"))
    return "".join(c for c in word if c.isalnum())


def _digits(text: str) -> str:
    return "".join(c for c in text if c.isdigit())


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+(?:['’][^\W_]+)*", text)


def plausible(old: str, new: str, lang: str, first: bool = False, keep=frozenset(), misspelled: bool = False) -> bool:
    """Is « old → new » a correction, not another way to say it? `first`: at the beginning of a sentence.
    `keep`: words of the personal dictionary, lower case. `misspelled`: `old` is in no dictionary."""
    if old == new or _digits(old) != _digits(new) or "@" in old + new or "://" in old + new:
        return False
    before, after = _words(old), _words(new)
    if any(w.lower() in keep for w in before if w not in after):
        return False
    if not before and not after and old.strip() == new.strip():
        return False                                   # only spaces: the application's own business
    if not before and not after:                       # punctuation
        return len(new.strip()) <= 2 and not re.search(r"[$€£%#&*+=/@]", old + new) and not (old.strip() and not new.strip() and old.strip() in "()[]«»\"“”")
    closed = _CLOSED[lang]

    def small(words) -> bool:
        return all(w in closed or all(part in closed for part in w.split("'"))
                   for w in (word.lower().replace("’", "'") for word in words))

    if not before:
        return len(after) == 1 and small(after)
    if not after:
        return len(before) == 1 and small(before)
    if abs(len(before) - len(after)) > 2 or max(len(before), len(after)) > 6:
        return False
    a, b = "".join(map(_plain, before)), "".join(map(_plain, after))
    if first and before[0][0].isupper() and after[0][0].islower():
        return False
    if a == b:                                         # accents, capitals, hyphens, spaces
        names = [w for w in before if w[0].isupper()]
        if names and not first and any(w[0].islower() for w in after) and old.lower() == new.lower():
            return False                               # a capital somebody typed on purpose
        return not all(w.isupper() and len(w) > 1 for w in before) or old.lower() != new.lower()
    if small(before) and small(after):
        return True
    if before[0][0].isupper() and not first and before[0].lower() not in closed:   # a name
        return False
    ratio = SequenceMatcher(None, a, b, autojunk=False).ratio()
    if a[:2] == b[:2] and max(len(a), len(b)) <= 8 or misspelled and a[0] == b[0]:   # fait → fasse, buyed → bought
        return ratio >= 0.35
    return ratio >= (0.6 if min(len(a), len(b)) > 3 else 0.5) and a[0] == b[0] or ratio >= 0.8


def compare(text: str, start: int, corrected: str, end: int, lang: str, keep=frozenset(),
            misspelled=lambda _t: False) -> list[Change]:
    """The acceptable changes between text[start:end] and its corrected copy."""
    old, new = _TOKEN.findall(text[start:end]), _TOKEN.findall(corrected.strip())
    places, at = [], start
    for t in old:
        places.append(at)
        at += len(t)
    places.append(at)
    found = []
    blocks = [op for op in SequenceMatcher(None, old, new, autojunk=False).get_opcodes()]
    merged: list[list] = []
    for tag, a, b, c, d in blocks:                     # « l' » + « a » … : changes around a lone space or apostrophe go together
        if tag == "equal" and merged and b - a == 1 and old[a] in " '’" and (a, b) != (0, len(old)):
            merged.append(["glue", a, b, c, d])
        else:
            merged.append([tag, a, b, c, d])
    out: list[list] = []
    for i, m in enumerate(merged):
        if m[0] == "glue":
            joined = 0 < i < len(merged) - 1 and old[m[1]] in "'’"
            m[0] = "replace" if joined else "equal"
        if m[0] != "equal" and out and out[-1][0] != "equal":
            out[-1][2], out[-1][4] = m[2], m[4]
        else:
            out.append(m)
    reworded: list[int] = []                           # where the AI added or dropped words on its own
    for tag, a, b, c, d in out:
        if tag == "equal":
            continue
        spot = places[a]
        # an insertion takes a neighbour along: there is always something to select and replace
        if a == b:
            if a and not old[a - 1].isspace():
                a, c = a - 1, c - 1
            elif b < len(old):
                b, d = b + 1, d + 1
            elif a:
                a, c = a - 1, c - 1
        first = not _WORD.search("".join(old[:a]))
        before, after = "".join(old[a:b]), "".join(new[c:d])
        core = (before, after)
        if tag == "insert":                            # judged without the neighbour
            core = ("", after.replace(before, "", 1))
        if after.lower() in ("cela", "cella") and before.lower() in ("sa", "ca"):   # right mistake, stiffer word
            after = "Ça" if before[0].isupper() else "ça"
            core = (before, after)
        if plausible(*core, lang, first, keep, misspelled(before)):
            found.append(Change(places[a], places[b], before, after))
        elif len(_words(core[0])) != len(_words(core[1])):
            reworded.append(spot)
    for ch in found:                                   # half of another wording is often a new mistake: not ticked
        if any(len(_words(text[min(ch.end, r):max(ch.start, r)])) <= 2 for r in reworded):
            ch.sure = False
    return found


def check(text: str, spans: list[tuple[int, int]], corrected: list[str], lang: str, keep=frozenset(),
          speller=None, other=None) -> list[Change]:
    """All the changes to propose, in the order of the text. `other`: the speller of the other language (an English
    word in a French e-mail is not a mistake)."""
    misspelled = (lambda t: bool(speller.errors(t))) if speller is not None else (lambda _t: False)
    changes: list[Change] = []
    for (a, b), new in zip(spans, corrected):
        found = compare(text, a, new, b, lang, keep, misspelled)
        for wrong, right in _RULES[lang]:
            for m in wrong.finditer(text, a, b):
                if not any(c.start < m.end() and m.start() < c.end for c in found):
                    found.append(Change(m.start(), m.end(), m.group(), m.expand(right)))
        changes += sorted(found, key=lambda c: c.start)
    if speller is None:
        return changes
    kept = []
    for ch in changes:
        # judged as whole words: « doesn » alone does not exist, « doesn't » does
        before, after = re.search(r"[\w'’]*$", text[:ch.start]).group(), re.match(r"[\w'’]*", text[ch.end:]).group()
        old, new = before + ch.old + after, before + ch.new + after
        old_bad = speller.errors(old)
        if speller.errors(new) and not old_bad:
            continue                                   # the AI would write a word that does not exist
        if old_bad:
            ch.unknown = _unknown(old, old_bad)
        kept.append(ch)
    for a, b in spans:
        for s, e in speller.errors(text[a:b]):
            s, e = a + s, a + e
            word = text[s:e]
            if word.lower() in keep or not _WORD.search(word) or any(c.isdigit() for c in word) or \
                    any(c.start < e and s < c.end for c in kept) or "@" in text[max(a, s - 1):e + 1]:
                continue
            around = text[max(a, s - 1):s] + text[e:min(b, e + 2)]
            if re.search(r"[/@_\\]|\.\w", around):     # inside an address
                continue
            if other is not None and not other.errors(word):
                continue
            if "-" in word and all(len(p) > 1 and not speller.errors(p) for p in word.split("-")):
                continue                               # « appelez-moi »
            options = speller.suggest(word)
            kept.append(Change(s, e, word, options[0] if options else word, sure=False, unknown=word, options=options))
    return sorted(kept, key=lambda c: c.start)


def _unknown(old: str, spots) -> str:
    words = [old[a:b] for a, b in spots]
    return words[0] if len(words) == 1 and len(words[0]) > 2 else ""


def apply(text: str, changes: list[Change]) -> str:
    for ch in sorted(changes, key=lambda c: -c.start):
        text = text[:ch.start] + ch.new + text[ch.end:]
    return text
