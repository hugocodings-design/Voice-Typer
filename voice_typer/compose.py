"""What the writing AI is NOT trusted with: the signature and the e-mail subject.

A small local model (Qwen 2.5 1.5–7B) follows formatting rules well, but mixes up rules about itself with the
text to write: told "(no signature: don't write one)" it sometimes writes that sentence into the e-mail, and a
rule like "add my signature unless I dictated my own" is beyond it. So:

- sentences of the user's instructions about the signature or the subject are removed before the model sees
  them (`model_instructions`); the preset's two switches decide instead (`preset_flags`);
- the model is told to end with the closing formula and to keep a signature the user dictated;
- `finish_signature` then appends the configured signature, unless the e-mail already ends with one;
- the subject is written by a second, tiny request and put on the first line (`clean_subject`, `with_subject`).
"""

import re

_SIGNATURE_WORDS = re.compile(r"signature|\bsign(?:e|er|ez|é|ed|ing)?\b|\{signature\}", re.I)
_SUBJECT_WORDS = re.compile(r"\bobjets?\b|\btitres?\b|\bsubject\b|\bsubject line\b|\btitle\b", re.I)
_NEGATION = re.compile(r"\b(n['’]|ne\b|pas\b|sans\b|aucun|jamais|no\b|not\b|never\b|without\b|don['’]t\b)", re.I)


def _sentences(text: str) -> list[str]:
    """Lines, then sentences inside each line (keeps list bullets as one unit)."""
    out = []
    for line in text.splitlines():
        parts = re.split(r"(?<=[.!?;])\s+(?=\S)", line)
        out.append(parts)
    return out


def _positive_mention(regex: re.Pattern, text: str) -> bool:
    """True if some mention is not negated just before it: "toujours signer … ne pas mettre la signature"
    has a positive one ("toujours signer"); "sans signature" / "N'écris pas d'objet" have none."""
    for m in regex.finditer(text):
        before = text[max(0, m.start() - 25):m.start()]
        if not _NEGATION.search(before):
            return True
    return False


def wants_signature(instructions: str) -> bool:
    """Old presets (no switch yet): {signature}, or a positive mention of signing."""
    return "{signature}" in instructions or _positive_mention(_SIGNATURE_WORDS, instructions)


def wants_subject(instructions: str) -> bool:
    """Old presets: a positive mention of a subject / title ("génère un titre de courriel")."""
    return _positive_mention(_SUBJECT_WORDS, instructions)


def preset_flags(preset: dict) -> tuple[bool, bool]:
    """(add_signature, subject) of a preset: its switches, or guessed from its instructions."""
    text = preset.get("instructions", "") or ""
    sig = preset.get("add_signature")
    subj = preset.get("subject")
    return (wants_signature(text) if sig is None else bool(sig),
            wants_subject(text) if subj is None else bool(subj))


_SIGNATURE_CLAUSE = re.compile(
    r"\s*,?\s*(?:suivie?s?|followed by)\s+(?:exactement\s+)?(?:de\s+)?(?:this\s+exact\s+|cette\s+|ma\s+|la\s+|"
    r"votre\s+|your\s+|my\s+)?signature\s*:?", re.I)


def model_instructions(instructions: str) -> str:
    """The user's instructions without what concerns the signature or the subject (handled by code).

    "Termine par « Merci, » suivie de cette signature : {signature}" keeps "Termine par « Merci, »"."""
    instructions = _SIGNATURE_CLAUSE.sub("", instructions.replace("{signature}", ""))
    lines = []
    for parts in _sentences(instructions):
        kept = [s for s in parts if not _SIGNATURE_WORDS.search(s) and not _SUBJECT_WORDS.search(s)]
        line = " ".join(kept).strip()
        # a bullet left with nothing but its dash, or a dangling "suivie de :" is dropped too
        if line and not re.fullmatch(r"[-•*\s]*", line):
            lines.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


# ---- signature -------------------------------------------------------------------------------------
_CLOSING = re.compile(r"(merci|cordialement|salutations|bonne (journée|soirée|fin de journée)|au plaisir|"
                      r"à bientôt|bien à vous|amitiés|thanks?|thank you|regards|best|sincerely|cheers)\b", re.I)


def _lines(text: str) -> list[str]:
    return [ln.strip() for ln in text.strip().splitlines() if ln.strip()]


def is_closing_line(line: str) -> bool:
    """A short line that is only a closing formula: "Merci,", "Merci et à bientôt !", "Bonne journée,"."""
    line = line.strip()
    if not line or len(line.split()) > 7 or not _CLOSING.match(line) or line.endswith(("?", ":")):
        return False
    rest = _CLOSING.sub(" ", line.lower())
    rest = re.sub(r"\b(et|and|encore|beaucoup|bien|tous|toutes|à|vous|much|again|very|kind|warm|so|"
                  r"you|a|à tous)\b", " ", rest)
    return not re.sub(r"[\W_]+", "", rest)   # nothing left but formulas and punctuation


def _signature_lines(signature: str) -> list[str]:
    """The signature's own lines, without the closing formula some people put in it."""
    return [ln for ln in _lines(signature) if not is_closing_line(ln)]


def ends_with_signature(text: str, signature: str = "") -> bool:
    """True if the e-mail already ends with a signature: the configured one, or a name the user dictated
    after the closing formula ("Merci,\nHugo" / "Bonne journée,\nHugo, pour l'équipe Ventes")."""
    lines = _lines(text)
    if not lines:
        return False
    tail = "\n".join(lines[-4:]).lower()
    first_sig_line = (_signature_lines(signature) or [""])[0].lower()
    if first_sig_line and first_sig_line in tail:
        return True
    last = lines[-1]
    if is_closing_line(last):            # "… Merci et à bientôt !" is a closing, not a signature
        return False
    name = r"[A-ZÀ-Ý][\w'’\-]+(?:\s+[A-ZÀ-Ý][\w'’\-]+){0,3}"
    # "Merci,\nHugo" — a short capitalised line (not a sentence) right after the closing formula
    if len(lines) >= 2 and is_closing_line(lines[-2]) and lines[-2].endswith((",", ".", "!")):
        words = last.split()
        if 1 <= len(words) <= 8 and last[:1].isupper() and not last.endswith((".", "?", ":", "!")):
            return True
    # "Merci, Hugo" / "Bonne journée, Hugo Dasilva" on one line
    m = re.match(rf"^(.*?),\s*({name})\s*$", last)
    return bool(m and _CLOSING.match(m.group(1)) and len(m.group(1).split()) <= 4)


def _drop_trailing_closings(text: str) -> str:
    lines = text.rstrip().splitlines()
    while lines and (not lines[-1].strip() or is_closing_line(lines[-1])):
        lines.pop()
    return "\n".join(lines).rstrip()


def _dedupe_closings(text: str) -> str:
    """The same closing twice near the end ("Merci et à bientôt !" … signature … "Merci et à bientôt !"):
    only the last one stays."""
    lines = text.splitlines()
    start = max(0, len(lines) - 12)
    seen = set()
    for i in range(len(lines) - 1, start - 1, -1):
        if not is_closing_line(lines[i]):
            continue
        key = re.sub(r"[\W_]+", " ", lines[i].lower()).strip()
        if key in seen:
            lines[i] = None
        seen.add(key)
    out = [ln for ln in lines if ln is not None]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


_PHONE = re.compile(r"(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}")


def _phones(text: str) -> set[str]:
    """Phone numbers in a text, as their last 10 digits ("438-844-5989", "(438) 844 5989" → "4388445989")."""
    return {re.sub(r"\D", "", m.group(0))[-10:] for m in _PHONE.finditer(text)}


def trim_signature(signature: str, body: str) -> str:
    """The signature without the lines that repeat a phone number already given in the e-mail ("Pourriez-vous me
    rappeler au 438-844-5989 ?" → no « N'hésitez pas à m'appeler au 438-844-5989 »)."""
    said = _phones(body)
    if not said:
        return signature
    kept = [ln for ln in signature.split("\n") if not (_phones(ln) and _phones(ln) <= said and not is_closing_line(ln))]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()


def _paragraph_signature(signature: str) -> bool:
    """A signature that starts with a sentence ("N'hésitez pas à m'appeler…") is a paragraph of its own, always
    after an empty line — unlike a name under the closing ("Merci,\nHugo")."""
    first = (_lines(signature) or [""])[0]
    return len(first.split()) >= 4 and first.rstrip().endswith((".", "!", "?"))


def _separator(signature: str, blank_line: bool, had_blank: bool = False) -> str:
    return "\n\n" if blank_line or had_blank or _paragraph_signature(signature) else "\n"


def place_signature(text: str, signature: str, blank_line: bool) -> str:
    """The configured signature already in the e-mail (the AI wrote it, or an older home PC added it glued) is put
    on its own line — as its own paragraph for a sentence-like signature or with the empty-line option — and its
    phone line is dropped when the e-mail already gave that number."""
    first = (_signature_lines(signature) or [""])[0].strip()
    if not first or not text:
        return text
    idx = text.lower().rfind(first.lower())
    if idx <= 0 or len(text) - idx > len(signature) + 200:   # only at the end of the e-mail
        return text
    raw_before = text[:idx]
    before = raw_before.rstrip()
    if not before:
        return text
    tail = text[idx:]
    if _phones(first) and _phones(first) <= _phones(before):   # the number was already given in the e-mail
        rest = tail[len(first):].lstrip("\n").lstrip()
        if not rest:
            return before
        return f"{before}\n\n{rest}"
    had_blank = "\n\n" in raw_before[len(before):]
    return f"{before}{_separator(signature, blank_line, had_blank)}{tail}"


def finish_signature(text: str, signature: str, add: bool, blank_line: bool = False) -> str:
    """Appends the configured signature after the closing formula, unless one is already there.

    If the signature has its own closing ("N'hésitez pas à m'appeler…\nMerci et à bientôt !"), the closing the
    AI wrote is removed first: the e-mail ends with the signature's, once. Its lines repeating a phone number the
    e-mail already gives are left out. A signature starting with a sentence is its own paragraph (empty line
    before it); blank_line adds that empty line for any signature (e.g. before a name under "Merci,")."""
    signature = signature.strip()
    text = text.rstrip()
    if not add or not signature:
        return text
    if ends_with_signature(text, signature):
        return _dedupe_closings(place_signature(text, signature, blank_line))
    sep = _separator(signature, blank_line)
    signature = trim_signature(signature, text)
    if not signature:
        return text
    if any(is_closing_line(ln) for ln in _lines(signature)):
        text = _drop_trailing_closings(text)
    return _dedupe_closings(f"{text}{sep}{signature}")


# ---- subject ---------------------------------------------------------------------------------------
def one_line_subject(s: str) -> str:
    """No « Client : sujet » / « A – B » / « A | B »: one coherent line. "Relevé Moneris Dalin : analyse comparative
    demandée" → "Relevé Moneris Dalin, analyse comparative demandée" (last resort when the AI still splits it)."""
    parts = [p.strip() for p in re.split(r"\s*[:|]\s*|\s+[–—-]\s+", s) if p.strip()]
    if len(parts) < 2:
        return s.strip()
    out = parts[0]
    for p in parts[1:]:
        word = p.split()[0]
        keep = len(word) > 1 and (word.isupper() or word[1:2].isupper())   # « CSP », « McDonald »
        out += (" " if out.endswith(("?", "!", ",")) else ", ") + (p if keep else p[:1].lower() + p[1:])
    return out


def clean_subject(raw: str, one_line: bool = True) -> str:
    """The subject alone: no label, quotes, stars, final period — and (one_line) never split by « : »."""
    s = (raw.strip().splitlines() or [""])[0].strip()
    s = re.sub(r"^(objet|subject|titre|title)\s*:\s*", "", s, flags=re.I)
    prev = None
    while prev != s:  # « Titre ». / "Title." / **Title** — peel quotes, stars and the final period
        prev = s
        s = s.strip(" «»\"'“”*\u00a0").rstrip(".").strip()
    return (one_line_subject(s) if one_line else s)[:120]


def is_english(text: str) -> bool:
    first = (_lines(text) or [""])[0].lower()
    return bool(re.match(r"(hello|hi|dear|hey|good (morning|afternoon))\b", first))


_EN_WORDS = set("the and i you to is it of that for with my your would like please can we this have are be do "
                "will hi hello thanks thank what how when where there they he she his her our just want need "
                "could should about if not don't i'm it's let me know".split())
_FR_WORDS = set("le la les et je tu vous de des du un une est pour que qui avec mon ma mes votre vos nous pas ce "
                "cette bonjour merci au aux sur dans il elle sont ai fait faire veux voudrais peux pouvez "
                "j'ai c'est s'il n'est qu'il".split())


def detect_language(text: str, default: str = "fr") -> str:
    """"en" or "fr" from the words of a dictation (Whisper may be forced to one language, the user speaks the
    other; the writing AI must answer in the language actually spoken)."""
    words = re.findall(r"[a-zà-ÿ']+", text.lower().replace("’", "'"))
    en = sum(w in _EN_WORDS for w in words)
    fr = sum(w in _FR_WORDS for w in words)
    if en > fr:
        return "en"
    if fr > en:
        return "fr"
    return default if default in ("fr", "en") else "fr"


_GREETING_LINE = re.compile(r"^(bonjour|bonsoir|salut|allô|hello|hi|hey|dear|good (morning|afternoon))\b", re.I)
_GENERIC = {
    "suivi", "information", "informations", "demande", "question", "questions", "mise à jour", "message",
    "courriel", "bonjour", "merci", "objet", "test", "rappel", "urgent", "important", "re", "info", "nouvelles",
    "follow up", "follow-up", "request", "update", "email", "hello", "thanks", "thank you", "reminder", "subject",
}


def subject_source(body: str) -> str:
    """What the subject is about: the e-mail without its greeting, closing and signature."""
    lines = [ln.rstrip() for ln in body.strip().splitlines()]
    while lines and (not lines[0].strip() or _GREETING_LINE.match(lines[0].strip())):
        lines.pop(0)
    for i in range(len(lines) - 1, max(-1, len(lines) - 10), -1):   # cut at the last closing ("Merci,")
        if is_closing_line(lines[i]):
            lines = lines[:i]
            break
    return "\n".join(lines).strip()


def _stems(text: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-zà-ÿ0-9]+", text.lower()) if len(w) > 3}


_TITLES = {"monsieur", "madame", "mademoiselle", "m", "mme", "mlle", "me", "maître", "docteur", "dr", "mr", "mrs",
           "ms", "miss", "sir", "cher", "chère", "chers", "chères", "dear", "à", "tous", "toutes", "all", "team",
           "équipe", "everyone"}


def recipient_names(body: str) -> set[str]:
    """The names in the greeting (« Bonjour Karine, » / « Bonjour Madame Gagnon, » / "Hello Ms. Smith,"): the
    subject must never repeat who the e-mail is sent to (0.20.18)."""
    for line in body.strip().splitlines()[:3]:
        line = line.strip()
        m = _GREETING_LINE.match(line)
        if not m:
            continue
        head = re.split(r"[,!:\n]", line[m.end():], maxsplit=1)[0]
        return {w for w in re.findall(r"[A-ZÀ-Ý][\w'’-]+", head) if w.lower().strip(".") not in _TITLES}
    return set()


def drop_names(subject: str, names: set[str]) -> str:
    """« Demande de retrait pour Karine » → « Demande de retrait »: the recipient's name (and the little word
    that introduced it) taken out of a subject."""
    if not names:
        return subject
    alt = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    title = r"(?:(?:Monsieur|Madame|M\.|Mme|Mr\.?|Mrs\.?|Ms\.?)\s+)?"
    s = re.sub(rf"\s*,?\s*\b(?:pour|à|a|avec|de|chez|for|to|with)\s+{title}(?:{alt})(?:\s+(?:{alt}))*\b", "",
               subject, flags=re.I)
    s = re.sub(rf"\b{title}(?:{alt})\b(?:'s|’s)?", "", s, flags=re.I)
    s = re.sub(r"\s{2,}", " ", s).strip(" ,-–—")
    s = re.sub(r"\s+(?:pour|à|de|du|des|avec|chez|for|to|with|et|and)$", "", s, flags=re.I)
    return (s[:1].upper() + s[1:]) if s else subject


def has_name(subject: str, names: set[str]) -> bool:
    words = {w.lower() for w in re.findall(r"[\w'’-]+", subject)}
    return any(n.lower() in words for n in names)


def subject_ok(subject: str, source: str, examples: tuple[str, ...] = (), names: set[str] = frozenset()) -> bool:
    """A subject worth keeping: 3 to 14 words, not generic ("Suivi", "Demande"), about THIS e-mail (most of its
    words come from it — not invented, not copied from the worked examples)."""
    words = subject.split()
    if not 3 <= len(words) <= 14:
        return False
    if re.search(r"[:|]|\s[–—-]\s", subject):   # « Client : sujet »: one coherent line wanted
        return False
    if re.sub(r"[^\w\s-]", "", subject.lower()).strip() in _GENERIC:
        return False
    if has_name(subject, names):   # « … pour Karine »: never the recipient in the subject
        return False
    stems = _stems(subject)
    if not stems:
        return False
    known = _stems(source)
    if len(stems & known) * 2 < len(stems):
        return False
    return not any(subject.strip().lower() == e.lower() for e in examples)


_SUBJECT_LINE = re.compile(r"^\s*\**\s*(objet|subject|sujet|titre|title)\s*:[^\n]*\n*", re.I)


def strip_subject_line(text: str) -> str:
    """The AI sometimes starts with its own "Objet : …" line: removed (the subject, when wanted, is added
    by code, without any label)."""
    return _SUBJECT_LINE.sub("", text.lstrip(), count=1).lstrip("\n")


_SUBJECT_LABEL = re.compile(r"^\s*\**\s*(objet|subject|sujet)\s*\**\s*:\s*\**\s*(?=\S)", re.I)


def drop_subject_label(text: str) -> str:
    """Last check before the text is typed, whoever wrote it (this PC, or a home PC still running older code):
    "Objet : Visite jeudi" on the first line → "Visite jeudi". Never "Objet :" in front of a subject."""
    if not text:
        return text
    first, sep, rest = text.lstrip().partition("\n")
    label = _SUBJECT_LABEL.match(first)
    if not label:
        return text
    subject = first[label.end():].strip().strip("*").strip()
    return f"{subject}{sep}{rest}" if subject else rest.lstrip("\n")


_CJK_CHARS = re.compile(r"[\u2e80-\u2fdf\u3000-\u303f\u3040-\u30ff\u3100-\u31ff\u3400-\u4dbf\u4e00-\u9fff"
                        r"\ua960-\ua97f\uac00-\ud7af\uf900-\ufaff\ufe30-\ufe4f\uff00-\uffef]+")


def strip_cjk(text: str) -> str:
    """Last safety net: no Chinese / Japanese / Korean characters in a French or English e-mail."""
    return _CJK_CHARS.sub("", text) if text else text


def with_subject(body: str, subject: str, language: str | None = None) -> str:
    """The subject alone on the first line, then an empty line, then the e-mail — never "Objet :" in front
    (pasted into the subject field or kept as the first line, the label only got in the way)."""
    subject = clean_subject(subject)
    if not subject:
        return body
    return f"{subject}\n\n{body}"


# Stock e-mail sentences small models add on their own (0.20.22): (sentence pattern, dictated words that allow it).
# A sentence matching a pattern goes unless the dictation holds one of its words; the closing line ("Merci,") and
# the greeting are never touched.
_STOCK = [(re.compile(p, re.I), re.compile(w, re.I)) for p, w in (
    (r"\bj'esp[eè]re que (vous allez|tu vas|tout va|ce (courriel|message|mot)|vous vous portez)",
     r"esp[eè]r|all(ez|er) bien|vas bien|va bien"),
    (r"\bn'h[eé]sitez pas\b|\bn'h[eé]site pas\b", r"h[eé]sit|question|contact|appel|joindre|[eé]cri"),
    (r"^\s*(si vous avez|pour toute) (des|d'autres|la moindre|une|toute)?\s*questions?\b",
     r"question"),
    (r"\b(je reste|je demeure|restant) (à|a) (votre|ta) (enti[eè]re )?disposition", r"disposition|disponible"),
    (r"^\s*(je vous remercie|merci)( (à l'avance|d'avance|beaucoup))? (de|pour) (votre|ta) "
     r"(attention|compr[eé]hension|collaboration|patience|temps|aide|confiance|courriel|message|r[eé]ponse|"
     r"retour|envoi)",
     r"merci|remerci|compr[eé]hension|collaboration|patience"),
    (r"^\s*(au plaisir de (vous|te) (lire|parler|revoir)|dans l'attente de (votre|ta) r[eé]ponse|"
     r"j'ai h[aâ]te de (vous|te) lire|en esp[eé]rant (avoir de vos nouvelles|une r[eé]ponse))",
     r"plaisir|attente|attend|r[eé]pon|h[aâ]te|nouvelles|lire"),
    (r"\bje vous prie d'agr[eé]er\b", r"agr[eé]|salutation"),
    (r"\bi hope (this|you|you're|all is|everything)\b", r"\bhope\b|doing well|you('re| are) well"),
    (r"\b(please )?(do not|don't) hesitate\b|\bfeel free to\b",
     r"hesitat|question|contact|call|reach|feel free"),
    (r"^\s*(if you have|should you have) any (further |other )?questions\b", r"question"),
    (r"^\s*thank(s| you) (so much |in advance )?for your "
     r"(time|attention|understanding|patience|help|cooperation|consideration|e-?mail|message|reply|response)",
     r"thank|understanding|patience|cooperation"),
    (r"^\s*(i look forward to|looking forward to|i await your)", r"forward|await|wait|reply|answer|hear"),
)]


def drop_stock_phrases(out: str, source: str) -> str:
    """Removes the stock sentences a small model adds although they were not dictated ("J'espère que vous allez
    bien.", "N'hésitez pas à me contacter.", "Merci de votre compréhension."). The first line (greeting) and the
    closing line ("Merci," / "Bonne journée,") stay; when nothing else would be left, the text is kept as is."""
    lines = out.split("\n")
    kept_lines = []
    for i, line in enumerate(lines):
        if i == 0 or line.rstrip().endswith(","):
            kept_lines.append(line)
            continue
        parts = re.split(r"(?<=[.!?])\s+", line)
        kept = [p for p in parts
                if not any(pat.search(p) and not allow.search(source) for pat, allow in _STOCK)]
        if parts and not kept and line.strip():
            continue   # the whole line was added: drop it (its blank line is collapsed below)
        kept_lines.append(" ".join(kept))
    result = re.sub(r"\n{3,}", "\n\n", "\n".join(kept_lines)).strip()
    body = [ln for ln in result.split("\n")[1:] if ln.strip() and not ln.rstrip().endswith(",")]
    return result if body else out


# ---- « Garder mes phrases exactes » (0.20.23): the e-mail laid out by code, the AI never touches the sentences ----
_GREET_WORD = r"(?:bonjour|bonsoir|salut|allô|hello|hi|hey|dear|good (?:morning|afternoon))\b"
_DICTATED_GREETING = re.compile(rf"^\s*({_GREET_WORD}[^,.!?\n]{{0,40}})\s*[,.!]\s*", re.I)
_GREETING_ALONE = re.compile(rf"^\s*({_GREET_WORD})\s*[,.!]?\s*", re.I)
_SENTENCE = re.compile(r"(?<=[.!?…])\s+(?=\S)")


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def format_email(text: str, language: str = "fr") -> str:
    """The dictation as an e-mail, word for word: greeting on its own line (the dictated one, else « Bonjour, »),
    paragraphs of 1 to 2 sentences (line breaks said with « à la ligne » are kept), the dictated closing on its own
    line, else « Merci, ». Nothing is rephrased, added in the body or removed."""
    english = language == "en"
    text = text.strip()
    if not text:
        return text
    greeting = "Hello," if english else "Bonjour,"
    m = _DICTATED_GREETING.match(text)
    if not m or len(m.group(1).split()) > 4:     # « Bonjour je voulais… »: only the word is the greeting
        m = _GREETING_ALONE.match(text)
    if m:
        greeting = _cap(m.group(1).strip()) + ","
        text = text[m.end():].strip()
    blocks = [b.strip() for b in re.split(r"\n\s*\n|\n", text) if b.strip()]
    sentences_by_block = [[s.strip() for s in _SENTENCE.split(b) if s.strip()] for b in blocks]
    closing = ""
    if sentences_by_block and sentences_by_block[-1] and is_closing_line(sentences_by_block[-1][-1]):
        closing = sentences_by_block[-1].pop()
        closing = re.sub(r"\s*\.$", ",", closing)
        if not sentences_by_block[-1]:
            sentences_by_block.pop()
    paragraphs = []
    for sentences in sentences_by_block:
        for i in range(0, len(sentences), 2):
            paragraphs.append(_cap(" ".join(sentences[i:i + 2])))
    closing = _cap(closing) or ("Thank you," if english else "Merci,")
    return "\n\n".join([greeting, *paragraphs, closing])
