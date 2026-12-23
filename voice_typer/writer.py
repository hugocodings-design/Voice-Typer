"""Local AI rewriting ("post-processing") of a transcript, e.g. into a well-formatted email.

Runs a small instruction-tuned LLM *inside* the app with CTranslate2 — the same engine as
faster-whisper — so there is nothing else to install (no Ollama / LM Studio server).
Models are CTranslate2 int8 conversions of Qwen 2.5 Instruct (strong in French and English).
"""

import re
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from voice_typer import compose, gpu

gpu.setup_dll_paths()

import ctranslate2  # noqa: E402
from huggingface_hub import snapshot_download  # noqa: E402
from tokenizers import Tokenizer  # noqa: E402


@dataclass(frozen=True)
class LlmInfo:
    source: str
    label: str
    size: str
    note_fr: str
    note_en: str


LLM_CATALOG = [
    LlmInfo("jncraton/Qwen2.5-1.5B-Instruct-ct2-int8", "Qwen 2.5 — 1.5B", "1.5 GB",
            "Rapide, bon pour corriger et mettre en forme", "Fast, good for fixing and formatting"),
    LlmInfo("jncraton/Qwen2.5-3B-Instruct-ct2-int8", "Qwen 2.5 — 3B", "3.1 GB",
            "★ Recommandé : bien meilleur pour reformuler", "★ Recommended: much better at rewriting"),
    LlmInfo("jncraton/Qwen2.5-7B-Instruct-ct2-int8", "Qwen 2.5 — 7B", "7.6 GB",
            "Le plus intelligent, mais lourd (PC puissant)", "Smartest, but heavy (powerful PC)"),
]
DEFAULT_LLM = LLM_CATALOG[1].source
_PATTERNS = ["*.json", "model.bin"]

SYSTEM_FR = (
    "Tu es un assistant de mise en forme de dictée vocale. Tu reçois la transcription brute de ce "
    "qu'une personne a dicté. Réécris-la en suivant exactement les consignes. Règles absolues : "
    "ne réponds jamais au contenu comme si on te parlait, n'invente aucune information, n'ajoute aucune "
    "phrase que la personne n'a pas dictée (pas de « J'espère que vous allez bien », « N'hésitez pas à me "
    "contacter », « Merci de votre compréhension »…) : seules la salutation et la formule de politesse finale "
    "peuvent être ajoutées. Ne commente "
    "pas, n'ajoute pas de guillemets ni de titre. Écris dans la même langue que la dictée. "
    "La dictée contient souvent des indications qui te sont destinées, par exemple « courriel à "
    "[personne] pour lui dire que… » ou « dis à [personne] que… » : utilise-les (destinataire, "
    "intention) mais ne les recopie jamais ; rédige directement le message, à la première personne, "
    "adressé au destinataire. N'utilise jamais un nom qui n'apparaît pas dans la dictée. "
    "Termine par la formule de politesse, sans ajouter toi-même de nom ni de signature : le logiciel ajoute la "
    "signature ensuite. Mais si la dictée se termine par une signature dictée (un nom, une équipe), garde-la "
    "telle quelle à la toute fin. N'écris pas d'objet. "
    "Les symboles dictés s'écrivent en symboles (« a commercial » ou « arobase » → @, « point com » dans une "
    "adresse → .com) ; recopie les adresses courriel, sites web et numéros exactement, sans les changer. "
    "Renvoie uniquement le texte final."
)

SYSTEM_EN = (
    "You format voice dictations. You receive the raw transcript of what a person dictated. Rewrite it "
    "following the instructions exactly. Absolute rules: never answer the content as if you were spoken to, "
    "never invent information or add sentences that were not dictated (no \"I hope you are well\", \"Feel free "
    "to reach out\", \"Thank you for your understanding\"…): only the greeting and the closing may be added, do not comment, no quotes, no title. "
    "Write in English. The dictation often contains directions meant for you, e.g. \"email to [person] to "
    "tell them that…\": use them (recipient, intent) but never copy them; write the message directly, in the "
    "first person, to the recipient. Never use a name that is not in the dictation. "
    "End with the closing, without adding a name or signature yourself: the software adds the signature "
    "afterwards. But if the dictation ends with a dictated signature (a name, a team), keep it at the very end. "
    "Do not write a subject line. Spoken symbols are written as symbols (\"at sign\" → @, \"dot com\" in an "
    "address → .com); copy e-mail addresses, websites and numbers exactly, unchanged. Return only the final text."
)
# the user's instructions are often written in French: they still apply to an English e-mail
EN_RULES_NOTE = ("The instructions below may be written in French: follow them, but write the whole message in "
                 "English (Bonjour → Hello, Merci → Thank you, Bonne journée → Have a nice day).")

# Second, tiny request when the preset asks for a subject (compose.with_subject puts it on the first line).
SUBJECT_SYSTEM = (
    "Tu écris l'objet d'un courriel professionnel, comme le ferait son auteur. Réponds UNIQUEMENT par l'objet : "
    "une ligne de 4 à 10 mots, en français, sans guillemets, sans « Objet : », sans point final. "
    "L'objet résume l'action ou l'information principale du courriel en un groupe nominal : commence par "
    "l'action ou la nouvelle (Demande de…, Confirmation de…, Envoi de…, Retrait de…, Changement de…, Question "
    "sur…), puis ce qu'elle concerne précisément (produit, carte, numéro, date, montant). "
    "Ne mets JAMAIS le nom du destinataire (la personne saluée dans le courriel) ni « Bonjour » dans l'objet. "
    "Pas d'objet vague d'un seul mot comme « Suivi », « Demande » ou « Information ». "
    "UNE expression naturelle et cohérente : jamais de deux-points, de tiret ni de barre pour juxtaposer des "
    "morceaux. N'invente rien : seulement ce qui est dans le courriel ou dans la dictée."
)

SUBJECT_SYSTEM_EN = (
    "You write the subject line of a professional email, as its author would. Answer ONLY with the subject: one "
    "line of 4 to 10 words, in English, no quotes, no \"Subject:\", no final period. The subject sums up the "
    "email's main action or news as a noun phrase: start with the action or the news (Request to…, Confirmation "
    "of…, Removal of…, Change of…, Question about…), then exactly what it concerns (product, card, number, date, "
    "amount). NEVER put the recipient's name (the person greeted in the email) or \"Hello\" in the subject. "
    "Never a vague one-word subject like \"Follow-up\", \"Request\" or \"Information\". ONE natural, "
    "coherent phrase: never a colon, dash or bar to put pieces side by side. Invent nothing: only what is in the "
    "email or the dictation."
)

# Worked examples for the subject (invented businesses): the action or news, then what it is about.
SUBJECT_SHOTS_FR = [
    ("Courriel :\nJe viens d'envoyer la demande pour fermer le compte de la boutique Fleurs Lina. Ça devrait "
     "prendre quelques jours.\n\nDestinataire (jamais dans l'objet) : Sophie",
     "Demande de fermeture du compte de Fleurs Lina"),
    ("Courriel :\nLe terminal du Café du Port ne se connecte plus depuis ce matin. J'ai redémarré l'appareil sans "
     "succès. Est-ce possible d'envoyer un technicien demain avant midi ?\n\nDestinataire (jamais dans "
     "l'objet) : Marc",
     "Demande de technicien pour le terminal du Café du Port"),
    ("Courriel :\nJe vous confirme que le remboursement de 125 $ a été traité ce matin. Il apparaîtra sur votre "
     "relevé d'ici 3 à 5 jours.\n\nDestinataire (jamais dans l'objet) : Julie",
     "Confirmation du remboursement de 125 $"),
]
SUBJECT_SHOTS_EN = [
    ("Email:\nI just sent the request to close the account for Lina's Flowers. It should take a few days."
     "\n\nRecipient (never in the subject): Sophie",
     "Request to close the Lina's Flowers account"),
    ("Email:\nI confirm that the $125 refund was processed this morning. It will show on your statement within "
     "3 to 5 days.\n\nRecipient (never in the subject): Julie",
     "Confirmation of the $125 refund"),
]
SUBJECT_RETRY = {
    "fr": "L'objet « {s} » ne convient pas (trop vague, nom du destinataire, deux-points ou hors sujet). Donne "
          "l'action ou l'information principale suivie de ce qu'elle concerne, comme « Demande de retrait des "
          "cartes Amex et Discover » : UNE expression de 4 à 10 mots, sans le nom du destinataire.",
    "en": "The subject \"{s}\" doesn't fit (too vague, recipient's name, colon or off-topic). Give the main action "
          "or news followed by what it concerns, like \"Request to remove the Amex and Discover cards\": ONE "
          "phrase of 4 to 10 words, without the recipient's name.",
}

# One worked example (few-shot): small models follow the format much better with it.
EXAMPLE_IN = ("euh courriel à madame Gagnon pour lui dire que j'ai bien reçu sa soumission et que je "
              "la regarde cette semaine et euh aussi lui demander si le prix inclut la livraison")
EXAMPLE_RULES = ("Salutation « Bonjour Madame X, », petits paragraphes de 1 à 2 phrases séparés par une "
                 "ligne vide, puis une formule de politesse.")
EXAMPLE_OUT = ("Bonjour Madame Gagnon,\n\nJ'ai bien reçu votre soumission. Je la regarde cette "
               "semaine.\n\nPourriez-vous me confirmer si le prix inclut la livraison ?\n\nMerci,")
EXAMPLE_IN_EN = ("uh email to Mrs. Gagnon to tell her I got her quote and I'm looking at it this week and uh "
                 "also ask her if the price includes delivery")
EXAMPLE_RULES_EN = ("Greeting \"Hello Ms. X,\", short paragraphs of 1 to 2 sentences separated by a blank line, "
                    "then a closing.")
EXAMPLE_OUT_EN = ("Hello Ms. Gagnon,\n\nI received your quote. I will look at it this week.\n\n"
                  "Could you confirm whether the price includes delivery?\n\nThank you,")
# notes the model sometimes writes about itself, e.g. "(aucune signature)" / "[Signature]" / "(Objet : …)"
_LEAKED_NOTE = re.compile(r"^\s*[(\[][^\n]*\b(signature|objet|subject)\b[^\n]*[)\]]\s*$\n?", re.I | re.M)


def is_downloaded(source: str) -> bool:
    try:
        path = Path(snapshot_download(source, allow_patterns=_PATTERNS, local_files_only=True))
        return (path / "model.bin").exists() and (path / "tokenizer.json").exists()
    except Exception:  # noqa: BLE001
        return False


def download(source: str) -> str:
    if sys.stderr is None:  # no console (pythonw): progress bars would crash writing to it
        from huggingface_hub.utils import disable_progress_bars

        disable_progress_bars()
    from voice_typer.models import unlink_symlinks

    if is_downloaded(source):  # already on the PC: no request to Hugging Face
        return unlink_symlinks(snapshot_download(source, allow_patterns=_PATTERNS, local_files_only=True))
    return unlink_symlinks(snapshot_download(source, allow_patterns=_PATTERNS))


def new_preset_id() -> str:
    return uuid.uuid4().hex[:8]


# « MAJUSCULES »: the dictation in capitals, no AI needed (instant, works without the writing model). Instructions
# may be added: the AI then rewrites first and the result is put in capitals.
UPPER_PRESET = {
    "fr": {"id": "upper", "name": "MAJUSCULES", "hotkey": "", "instructions": "", "uppercase": True,
           "add_signature": False, "subject": False},
    "en": {"id": "upper", "name": "CAPITALS", "hotkey": "", "instructions": "", "uppercase": True,
           "add_signature": False, "subject": False},
}


EMAIL_INSTRUCTIONS = {
    "en": ("Format this dictation as a professional email.\n"
           "- Start with a greeting: if the recipient is named in the dictation, \"Hello Mr.\" or "
           "\"Hello Ms.\" followed by their last name and a comma; if no name is dictated, just write "
           "\"Hello,\".\n"
           "- Split each main idea into short paragraphs of 1 to 2 sentences, with a blank line between them.\n"
           "- Fix grammar and punctuation and remove hesitations (um, so, like…) without changing the meaning.\n"
           "- End with a short closing (\"Thank you,\" or \"Best regards,\")."),
    "fr": ("Mets cette dictée en forme de courriel professionnel.\n"
           "- Commence par une salutation : si le destinataire est nommé dans la dictée, « Bonjour "
           "Monsieur » ou « Bonjour Madame » suivi de son nom de famille et d'une virgule ; si aucun nom "
           "n'est dicté, écris seulement « Bonjour, ».\n"
           "- Sépare chaque idée principale en petits paragraphes de 1 à 2 phrases, avec une ligne vide "
           "entre les paragraphes.\n"
           "- Corrige la grammaire et la ponctuation et retire les hésitations (euh, donc, genre…) sans "
           "changer le sens.\n"
           "- Termine par une formule de politesse courte (« Merci, » ou « Bonne journée, »)."),
}
# 0.20.18: two e-mail presets with the same rules, one with a subject line (« Message rapide » removed)
EMAIL_NAMES = {"fr": ("Courriel", "Courriel avec objet", "Courriel sans objet"),
               "en": ("Email", "Email with subject", "Email without subject")}


def email_name(ui: str, subject: bool) -> str:
    names = EMAIL_NAMES["fr" if ui == "fr" else "en"]
    return names[1] if subject else names[0]


def default_presets(ui: str) -> list[dict]:
    lang = "fr" if ui == "fr" else "en"
    email = [
        {"id": "email", "name": email_name(lang, False), "hotkey": "f2", "instructions": EMAIL_INSTRUCTIONS[lang],
         "add_signature": True, "subject": False, "faithful": True},
        {"id": "email_subject", "name": email_name(lang, True), "hotkey": "f3",
         "instructions": EMAIL_INSTRUCTIONS[lang], "add_signature": True, "subject": True, "faithful": True},
    ]
    if lang == "en":
        return email + [
            {"id": "notes", "name": "Bullet notes", "hotkey": "f4", "instructions": (
                "Turn the dictation into clear notes as a bulleted list (\"- \"), one idea per line, short "
                "sentences, no introduction or conclusion.")},
            {"id": "fix", "name": "Fix only", "hotkey": "", "instructions": (
                "Only fix grammar, spelling and punctuation and remove hesitations. Do not rephrase.")},
            dict(UPPER_PRESET["en"]),
        ]
    return email + [
        {"id": "notes", "name": "Notes en points", "hotkey": "f4", "instructions": (
            "Transforme la dictée en notes claires sous forme de liste à puces (« - »), une idée par ligne, "
            "phrases courtes, sans introduction ni conclusion.")},
        {"id": "fix", "name": "Correction seule", "hotkey": "", "instructions": (
            "Corrige seulement la grammaire, l'orthographe et la ponctuation et retire les hésitations. "
            "Ne reformule pas.")},
        dict(UPPER_PRESET["fr"]),
    ]


_CJK = re.compile(r"[\u2e80-\u2fdf\u3000-\u303f\u3040-\u30ff\u3100-\u31ff\u3400-\u4dbf\u4e00-\u9fff"
                  r"\ua960-\ua97f\uac00-\ud7af\uf900-\ufaff\ufe30-\ufe4f\uff00-\uffef]")


def cjk_tokens(tokenizer) -> list[str]:
    """Vocabulary pieces that write Chinese / Japanese / Korean characters. Qwen was trained largely on Chinese:
    given the chance (e.g. a digit it was discouraged from repeating), it can put "神通" in the middle of a phone
    number. These pieces are forbidden in generation (CTranslate2 `suppress_sequences`)."""
    vocab = list(tokenizer.get_vocab().items())
    try:   # ~150,000 pieces: decoded in one batch (fast, in Rust)
        texts = tokenizer.decode_batch([[idx] for _t, idx in vocab])
    except Exception:  # noqa: BLE001
        texts = []
        for _t, idx in vocab:
            try:
                texts.append(tokenizer.decode([idx]))
            except Exception:  # noqa: BLE001
                texts.append("")
    return [token for (token, _idx), text in zip(vocab, texts) if _CJK.search(text)]


class Writer:
    def __init__(self, source: str, device: str = "auto", cpu_compute: str = "int8",
                 gpu_compute: str = "int8_float16", cpu_threads: int = 0):
        self.source = source
        self.last_timings: dict = {}   # seconds of the last rewrite: {"rewrite", "subject"}
        path = download(source)
        self.tokenizer = Tokenizer.from_file(str(Path(path) / "tokenizer.json"))
        self._suppress = [[t] for t in cjk_tokens(self.tokenizer)]
        self.gpu_error: str | None = None
        want_gpu = device == "cuda" or (device == "auto" and gpu.cuda_available())
        if want_gpu:
            try:
                self.generator = ctranslate2.Generator(path, device="cuda", compute_type=gpu_compute)
                self.device = "cuda"
                self._generate("ok", "Réponds ok.", max_tokens=2)  # warm-up: fails here if CUDA is broken
                return
            except Exception as exc:  # noqa: BLE001
                if "Unable to open" in str(exc):  # file still locked: retried by the caller, not a GPU problem
                    raise
                self.gpu_error = str(exc)
        self.generator = ctranslate2.Generator(path, device="cpu", compute_type=cpu_compute,
                                               intra_threads=cpu_threads)
        self.device = "cpu"

    def _generate(self, user: str, system: str, max_tokens: int = 1024,
                  shots: list[tuple[str, str]] = ()) -> str:
        return self._generate_all([user], system, max_tokens, shots)[0]

    def _generate_all(self, users: list[str], system: str, max_tokens: int = 1024,
                      shots: list[tuple[str, str]] = (), forbid: bool = True) -> list[str]:
        # The system prompt and the worked example are the same for every dictation: given as a "static prompt",
        # CTranslate2 processes them once and keeps the result (≈1,000 tokens not re-read each time — seconds
        # saved on a processor). Only the user's dictation is new.
        static = f"<|im_start|>system\n{system}<|im_end|>\n"
        for q, a in shots:
            static += f"<|im_start|>user\n{q}<|im_end|>\n<|im_start|>assistant\n{a}<|im_end|>\n"
        turns = [f"<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n" for user in users]
        encode = self.tokenizer.encode
        # No repetition penalty: it punished repeated digits ("1-888-…", "5989") and pushed the model to other,
        # sometimes Chinese, pieces. Chinese/Japanese/Korean pieces are forbidden outright.
        options = dict(max_length=max_tokens, sampling_topk=1, repetition_penalty=1.0,
                       include_prompt_in_result=False, end_token=["<|im_end|>", "<|endoftext|>"])
        suppress = getattr(self, "_suppress", None)
        if suppress and forbid:
            options["suppress_sequences"] = suppress
        try:
            result = self.generator.generate_batch(
                [encode(turn, add_special_tokens=False).tokens for turn in turns],
                static_prompt=encode(static, add_special_tokens=False).tokens, cache_static_prompt=True, **options)
        except TypeError:  # older CTranslate2 without static prompts: the whole prompt each time
            result = self.generator.generate_batch([encode(static + turn, add_special_tokens=False).tokens
                                                    for turn in turns], **options)
        return [compose.strip_cjk(self.tokenizer.decode(r.sequences_ids[0], skip_special_tokens=True)).strip()
                for r in result]

    def rewrite(self, text: str, instructions: str, signature: str = "", add_signature: bool = False,
                subject: bool = False, signature_blank_line: bool = False, signature_en: str = "",
                language: str | None = None) -> str:
        """The signature and the subject are not left to the model (see compose.py): sentences about them are
        removed from the instructions, the signature is appended by code unless one was dictated, and the
        subject comes from a second, tiny request.

        The e-mail is written in the language actually spoken (`compose.detect_language`, `language` = the
        Whisper setting, only a tie-breaker), with the English signature when one is saved."""
        self.last_timings = {}
        if not text.strip():
            return text
        started = time.perf_counter()
        lang = compose.detect_language(text, language or "fr")
        english = lang == "en"
        rules = compose.model_instructions(instructions) or (
            "Fix and format the dictation." if english else "Corrige et mets en forme la dictée.")
        if english:
            rules = f"{EN_RULES_NOTE}\n\n{rules}"

        def ask(r: str, t: str) -> str:
            if english:
                return f"Instructions:\n{r}\n\nRaw transcript to rewrite:\n{t}"
            return f"Consignes :\n{r}\n\nTranscription brute à réécrire :\n{t}"

        system = SYSTEM_EN if english else SYSTEM_FR
        example = ((EXAMPLE_RULES_EN, EXAMPLE_IN_EN, EXAMPLE_OUT_EN) if english
                   else (EXAMPLE_RULES, EXAMPLE_IN, EXAMPLE_OUT))
        shots = [(ask(example[0], example[1]), example[2])]
        max_tokens = max(256, len(text) // 2 + 400)
        out = self._generate(ask(rules, text), system, max_tokens=max_tokens, shots=shots)
        if english and compose.detect_language(out, "en") != "en":   # translated to French anyway: once more
            out = self._generate(ask(rules, text), system + " Answer in English only.", max_tokens=max_tokens,
                                 shots=shots)
        out = _LEAKED_NOTE.sub("", out.strip().strip("«»\"").strip()).strip()
        out = drop_copied_example(out, text, example[2])
        out = compose.drop_stock_phrases(out, text)
        out = compose.strip_subject_line(out)
        out = _fix_invented_greeting(out, text) or text
        sig = signature_en if english and signature_en.strip() else signature
        out = compose.finish_signature(out, sig, add_signature, signature_blank_line)
        self.last_timings["rewrite"] = time.perf_counter() - started
        if subject:
            started = time.perf_counter()
            out = compose.with_subject(out, self.subject_for(out, text, english), lang)
            self.last_timings["subject"] = time.perf_counter() - started
        return out

    def correct(self, sentences: list[str], lang: str) -> list[str]:
        """Each sentence with its mistakes fixed (correction.py keeps only what really is a correction)."""
        from voice_typer import correction

        order = sorted(range(len(sentences)), key=lambda i: len(sentences[i]))      # similar lengths together
        out = list(sentences)
        for k in range(0, len(order), 16):
            some = order[k:k + 16]
            # the list of forbidden Chinese pieces costs seconds here, and `correction.check` refuses such text anyway
            answers = self._generate_all([sentences[i] for i in some], correction.SYSTEM[lang],
                                         max(48, len(sentences[some[-1]])), correction.SHOTS[lang], forbid=False)
            for i, new in zip(some, answers):
                out[i] = " ".join(new.split()) or sentences[i]
        return out

    def subject_for(self, body: str, dictation: str, english: bool) -> str:
        """A subject that sums up the e-mail's action or news: its content (no greeting/signature) + the dictation
        for context, worked examples, one more try when the first answer is too short, generic, off-topic or
        names the recipient — whose name is taken out as a last resort."""
        core = compose.subject_source(body) or body
        names = compose.recipient_names(body)
        system, shots = (SUBJECT_SYSTEM_EN, SUBJECT_SHOTS_EN) if english else (SUBJECT_SYSTEM, SUBJECT_SHOTS_FR)
        label, said = ("Email:", "What I dictated") if english else ("Courriel :", "Ce que j'ai dicté")
        ask = f"{label}\n{core}\n\n{said} : {dictation.strip()[:1500]}"
        if names:
            who = "Recipient (never in the subject): " if english else "Destinataire (jamais dans l'objet) : "
            ask += f"\n\n{who}{' '.join(sorted(names))}"
        examples = tuple(a for _q, a in shots)
        source = f"{core}\n{dictation}"
        first = compose.clean_subject(self._generate(ask, system, max_tokens=48, shots=shots), one_line=False)
        if compose.subject_ok(first, source, examples, names):
            return first
        retry = SUBJECT_RETRY["en" if english else "fr"].format(s=first)
        second = compose.clean_subject(self._generate(f"{ask}\n\n{retry}", system, max_tokens=48, shots=shots),
                                       one_line=False)
        if compose.subject_ok(second, source, examples, names):
            return second
        best = max((first, second), key=lambda s: (s not in examples, not compose.has_name(s, names),
                                                   min(len(s.split()), 10)))
        return compose.drop_names(best, names)


def _content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-zà-ÿ]+", text.lower()) if len(w) > 3}


def drop_copied_example(out: str, source: str, example_out: str) -> str:
    """Removes sentences the model copied from the worked example instead of the dictation (on a short
    dictation a small model may pad the e-mail with "Pourriez-vous me confirmer si le prix inclut la
    livraison ?"). A sentence goes if it is mostly the example's words and those words were not dictated."""
    said = _content_words(source)
    examples = [_content_words(s) for s in re.split(r"(?<=[.!?])\s+|\n+", example_out) if s.strip()]
    examples = [e for e in examples if len(e) >= 3]
    kept_lines = []
    for line in out.split("\n"):
        parts = re.split(r"(?<=[.!?])\s+", line)
        kept = []
        for sentence in parts:
            words = _content_words(sentence)
            copied = any(len(words & e) >= 0.6 * len(e) and len((words & e) - said) > 0.5 * len(words & e)
                         for e in examples)
            if not copied:
                kept.append(sentence)
        if parts and not kept and line.strip():
            continue   # the whole line was copied: drop it (its blank line is collapsed below)
        kept_lines.append(" ".join(kept))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept_lines)).strip()


_GREETING = re.compile(r"^(Bonjour|Bonsoir|Salut|Hello|Hi|Dear)\s+(?:Monsieur|Madame|M\.|Mme|Mr\.?|Mrs\.?|Ms\.?)?"
                       r"\s*([^\s,]+(?:\s+[^\s,]+)?)\s*,", re.IGNORECASE)


def _fix_invented_greeting(out: str, source: str) -> str:
    """Small models sometimes greet a made-up person ("Bonjour Monsieur Y,"): keep a plain greeting."""
    out = re.sub(r"^(Bonjour|Bonsoir|Salut|Hello|Hi), ([A-ZÀ-Ý][^,\n]{0,40}),", r"\1 \2,", out)  # "Bonjour, Julie,"
    first, _, rest = out.partition("\n")
    m = _GREETING.match(first)
    if not m:
        return out
    words = [w for w in re.split(r"\s+", m.group(2)) if w]
    if any(w.lower().strip(".") in source.lower() for w in words if len(w.strip(".")) > 1):
        return out
    return f"{m.group(1)},{first[m.end():]}" + (f"\n{rest}" if rest else "")
