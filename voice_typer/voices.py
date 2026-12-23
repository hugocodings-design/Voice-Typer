"""Voices that read the selected text aloud: catalog, download, files. 100 % local (sherpa-onnx, processor only).

Only natural voices (the user's request; the light Piper ones are gone). Two families, one download each: Supertonic 3
(5 women and 5 men, every one speaks French and English) and Kokoro (one French woman, English women and men).
Files live in %LOCALAPPDATA%/VoiceTyper/voices/<folder>, never in the repo nor in the installer."""

import os
from dataclasses import dataclass
from pathlib import Path

from voice_typer.spoken import numbers_as_words

VOICES_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "VoiceTyper" / "voices"
SUPERTONIC_STEPS = 8   # refinement passes: more = cleaner sound, slower
DONE = ".complete"   # written last: a download cut halfway is never taken for a voice

# Pronunciation data: only French and English are needed (the repos hold about 100 languages, 350 files)
_ESPEAK = [f"espeak-ng-data/{p}" for p in ("phon*", "intonations", "fr_dict", "en_dict", "lang/roa/fr*", "lang/gmw/en*")]


@dataclass(frozen=True)
class Pack:
    """What is downloaded: one model, sometimes several voices."""
    repo: str
    kind: str                  # "supertonic" | "kokoro"
    files: tuple[str, ...]
    size_mb: int
    revision: str | None = None

    @property
    def folder(self) -> Path:
        return VOICES_DIR / self.repo.split("/")[-1]


PACKS = {
    "supertonic": Pack("csukuangfj2/sherpa-onnx-supertonic-3-tts-int8-2026-05-11", "supertonic", (
        "duration_predictor.int8.onnx", "text_encoder.int8.onnx", "vector_estimator.int8.onnx", "vocoder.int8.onnx",
        "tts.json", "unicode_indexer.bin", "voice.bin"), 145, "cca5a0e6c96e1d2c720986bf7e75fcc81dee3ae4"),
    "kokoro": Pack("csukuangfj/kokoro-multi-lang-v1_0", "kokoro", (
        "model.onnx", "tokens.txt", "voices.bin", "lexicon-us-en.txt", "lexicon-gb-en.txt"), 370),
}


@dataclass(frozen=True)
class Voice:
    id: str
    name: str
    language: str              # "fr" | "en"
    gender: str                # "F" | "M"
    pack_id: str
    sid: int = 0               # speaker number inside the model
    british: bool = False

    @property
    def pack(self) -> Pack:
        return PACKS[self.pack_id]


# Supertonic: (name, gender) in the order of the speakers inside the model, F1-F5 then M1-M5
_SUPERTONIC = (("Sarah", "F"), ("Lily", "F"), ("Jessica", "F"), ("Olivia", "F"), ("Emily", "F"),
               ("Alex", "M"), ("James", "M"), ("Robert", "M"), ("Sam", "M"), ("Daniel", "M"))

CATALOG = [
    Voice(f"st-{name.lower()}-{lang}", name, lang, gender, "supertonic", sid)
    for lang in ("fr", "en") for sid, (name, gender) in enumerate(_SUPERTONIC)
] + [
    Voice("kokoro-siwis", "Siwis", "fr", "F", "kokoro", 30),
    Voice("kokoro-heart", "Heart", "en", "F", "kokoro", 3),
    Voice("kokoro-bella", "Bella", "en", "F", "kokoro", 2),
    Voice("kokoro-emma", "Emma", "en", "F", "kokoro", 21, british=True),
    Voice("kokoro-michael", "Michael", "en", "M", "kokoro", 16),
    Voice("kokoro-george", "George", "en", "M", "kokoro", 26, british=True),
]

# The light voices of 0.21.0 → a natural one, same language and gender (settings, exported files)
_REPLACED = {"upmc-jessica": "st-sarah-fr", "upmc-pierre": "st-alex-fr", "tom": "st-james-fr", "miro": "st-robert-fr",
             "ryan": "st-alex-en", "lessac": "st-sarah-en"}


def get(voice_id: str) -> Voice | None:
    voice_id = _REPLACED.get(voice_id, voice_id)
    return next((v for v in CATALOG if v.id == voice_id), None)


def for_language(language: str) -> list[Voice]:
    """Women first, then men."""
    return sorted((v for v in CATALOG if v.language == language), key=lambda v: v.gender)


def is_installed(voice: Voice) -> bool:
    pack = voice.pack
    return (pack.folder / DONE).exists() and all((pack.folder / f).exists() for f in pack.files)


def downloaded_mb(pack: Pack) -> int:
    """Megabytes already on disk (progress of a download)."""
    total = 0
    for f in pack.folder.rglob("*") if pack.folder.exists() else ():
        try:
            total += f.stat().st_size if f.is_file() else 0
        except OSError:   # a temporary file renamed meanwhile
            pass
    return total // 1_000_000


def download(pack: Pack) -> None:
    """Blocking. Real files in our own folder (the pronunciation engine wants a plain folder, not links)."""
    import sys

    from huggingface_hub import snapshot_download

    if sys.stderr is None:   # no console (pythonw): progress bars would crash writing to it
        from huggingface_hub.utils import disable_progress_bars

        disable_progress_bars()
    snapshot_download(pack.repo, revision=pack.revision, local_dir=str(pack.folder),
                      allow_patterns=[*pack.files, *(_ESPEAK if pack.kind == "kokoro" else ())])
    missing = [f for f in pack.files if not (pack.folder / f).exists()]
    if missing:
        raise FileNotFoundError(f"{pack.repo}: {', '.join(missing)}")
    (pack.folder / DONE).write_text("ok", encoding="ascii")


class _Supertonic:
    """Same `generate` as the other voices: this family wants its language and quality in a separate object."""

    def __init__(self, engine, language: str):
        self._engine, self._language = engine, language

    def generate(self, text: str, sid: int, speed: float):
        import sherpa_onnx as so

        config = so.GenerationConfig()
        config.sid, config.speed, config.num_steps = sid, speed, SUPERTONIC_STEPS
        config.extra = {"lang": self._language}
        return self._engine.generate(numbers_as_words(text, self._language), config)


def create_engine(voice: Voice):
    """Loads the voice (1-2 s). Processor only: Whisper and the e-mail AI keep the graphics card."""
    import sherpa_onnx as so

    pack = voice.pack
    d = pack.folder.as_posix()
    common = {"num_threads": max(1, min(6, (os.cpu_count() or 4) // 2)), "provider": "cpu"}
    if pack.kind == "supertonic":
        model = so.OfflineTtsModelConfig(supertonic=so.OfflineTtsSupertonicModelConfig(
            duration_predictor=f"{d}/duration_predictor.int8.onnx", text_encoder=f"{d}/text_encoder.int8.onnx",
            vector_estimator=f"{d}/vector_estimator.int8.onnx", vocoder=f"{d}/vocoder.int8.onnx",
            tts_json=f"{d}/tts.json", unicode_indexer=f"{d}/unicode_indexer.bin", voice_style=f"{d}/voice.bin"),
            **common)
        return _Supertonic(so.OfflineTts(so.OfflineTtsConfig(model=model)), voice.language)
    lexicon = "lexicon-gb-en.txt" if voice.british else "lexicon-us-en.txt"
    model = so.OfflineTtsModelConfig(kokoro=so.OfflineTtsKokoroModelConfig(
        model=f"{d}/model.onnx", voices=f"{d}/voices.bin", tokens=f"{d}/tokens.txt",
        data_dir=f"{d}/espeak-ng-data", lexicon=f"{d}/{lexicon}",
        lang="fr" if voice.language == "fr" else ""), **common)   # "" = English, through the lexicon
    return so.OfflineTts(so.OfflineTtsConfig(model=model))
