"""Sentence ends Whisper forgets, and the « MAJUSCULES » preset.

Why the final period goes missing about once in two dictations:
- the key is released right after the last word: the audio stops mid-breath and Whisper often leaves the
  sentence open (fix: `PAD_S` of silence is added after the recording, app.py);
- the speech filter (VAD) cuts a dictation with a pause into separate pieces, each transcribed alone and then
  joined: "Bonjour je vais bien" + "Merci" lost the period between them (`join_segments`);
- what is left is closed by `finish` ("." or "?"), when `config.end_punctuation` is on (Réglages).
"""

import re

PAD_S = 0.5          # seconds of silence added after the recording before Whisper

_END = re.compile(r"[.!?…:;]$")
_CLOSERS = "»”\")]’'"
# a dictated question only when it cannot be a statement (« Quand tu arrives, appelle-moi » stays a statement)
_QUESTION_FR = re.compile(
    r"^(?:est-ce|qu['’]est-ce|pourquoi|combien|quel(?:le)?s?|lequel|laquelle|lesquel(?:le)?s|"
    r"y a-t-il|comment ça)\b", re.I)
_INVERSION_FR = re.compile(r"\w-(?:t-)?(?:tu|vous|il|elle|on|ils|elles|je|nous)\b", re.I)
_QUESTION_EN = re.compile(
    r"^(?:what|why|which|whose|how|(?:is|are|am|was|were|do|does|did|can|could|would|will|should|shall|have|has|"
    r"had|isn['’]t|aren['’]t|don['’]t|doesn['’]t|didn['’]t|can['’]t|won['’]t|wouldn['’]t|couldn['’]t)\s+"
    r"(?:i|you|he|she|it|we|they|there|this|that|my|your|our|the)\b)", re.I)
_ADDRESS = re.compile(r"(?:@|https?://|www\.|\.(?:com|ca|net|org|fr|io)(?:/\S*)?$|/\S+$)", re.I)


# a piece ending on one of these is an unfinished sentence (« je pense que » + « Marie viendra »)
_OPEN_ENDINGS = {
    "que", "qu", "de", "du", "des", "le", "la", "les", "un", "une", "et", "ou", "mais", "donc", "car", "à", "au",
    "aux", "en", "pour", "par", "avec", "sans", "sur", "dans", "chez", "si", "comme", "mon", "ma", "mes", "ton",
    "ta", "son", "sa", "ses", "notre", "votre", "leur", "ce", "cette", "ces", "qui", "dont", "où", "je", "tu", "il",
    "elle", "on", "nous", "vous", "ils", "elles", "est", "suis", "the", "a", "an", "and", "or", "but", "to", "of",
    "for", "with", "in", "on", "at", "that", "which", "who", "my", "your", "our", "their", "his", "her", "is",
    "are", "was", "i", "you", "we", "they", "if", "because", "so",
}


def join_segments(parts) -> str:
    """Join Whisper's pieces: a piece that ends without punctuation and is followed by one starting with a
    capital (a new sentence after a pause) gets its period back."""
    out = ""
    for part in (p.strip() for p in parts):
        if not part:
            continue
        if (out and part[0].isupper() and out[-1].isalnum() and len(out.split()) >= 2
                and out.split()[-1].lower() not in _OPEN_ENDINGS):
            out += "."
        out = f"{out} {part}" if out else part
    return out


def _last_sentence(text: str) -> str:
    return re.split(r"(?<=[.!?…])\s+|\n", text)[-1].strip()


def finish(text: str, language: str | None = None, min_words: int = 3) -> str:
    """Close the last sentence: "." or "?" when it ends on a word. Left alone: short fragments (a name, a search,
    < min_words words), text already ending with punctuation, an address or web link at the very end."""
    stripped = text.rstrip()
    if not stripped:
        return text
    core = stripped.rstrip(_CLOSERS)
    if not core or _END.search(core) or not core[-1].isalnum():
        return text
    last_token = core.split()[-1]
    if _ADDRESS.search(last_token):
        return text
    sentence = _last_sentence(core)
    if len(stripped.split()) < min_words:
        return text
    q = _is_question(sentence, language)
    mark = "." if not q else (" ?" if q == "fr" else "?")     # French typography: a space before « ? »
    cut = len(core)
    return stripped[:cut] + mark + stripped[cut:] + text[len(stripped):]


def _is_question(sentence: str, language: str | None) -> str:
    """"fr" / "en" when the sentence is a question in that language, else ""."""
    s = sentence.strip().lstrip("«“\"( ")
    if language in (None, "fr") and (_QUESTION_FR.search(s) or _INVERSION_FR.search(" ".join(s.split()[:3]))):
        return "fr"
    if language in (None, "en") and _QUESTION_EN.search(s):
        return "en"
    return ""


# ---- « MAJUSCULES » preset ---------------------------------------------------------------------------------
_KEEP = re.compile(r"\S*@\S+|https?://\S+|www\.\S+|\b[\w-]+(?:\.[\w-]+)+/\S*")


def uppercase(text: str) -> str:
    """Everything in capitals, except e-mail and web addresses (they would stop working once copied)."""
    out, last = [], 0
    for m in _KEEP.finditer(text):
        out.append(text[last:m.start()].upper())
        out.append(m.group(0))
        last = m.end()
    out.append(text[last:].upper())
    return "".join(out)
