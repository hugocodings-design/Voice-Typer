"""Voices that read the selected text aloud: catalog, download, files. 100 % local (sherpa-onnx, processor only).

Two families: Kokoro (the most natural; ONE download holds all its voices, French and English) and Piper (light and
very fast). Each lives in %LOCALAPPDATA%/VoiceTyper/voices/<folder>, never in the repo nor in the installer."""

import os
from dataclasses import dataclass
from pathlib import Path

VOICES_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "VoiceTyper" / "voices"
DONE = ".complete"   # written last: a download cut halfway is never taken for a voice

# Pronunciation data: only French and English are needed (the repos hold about 100 languages, 350 files)
_ESPEAK = [f"espeak-ng-data/{p}" for p in ("phon*", "intonations", "fr_dict", "en_dict", "lang/roa/fr*", "lang/gmw/en*")]


@dataclass(frozen=True)
class Pack:
    """What is downloaded: one model, sometimes several voices."""
    repo: str
    kind: str                  # "kokoro" | "piper"
    model: str                 # model file
    size_mb: int

    @property
    def folder(self) -> Path:
        return VOICES_DIR / self.repo.split("/")[-1]

    @property
    def files(self) -> list[str]:
        extra = ["voices.bin", "lexicon-us-en.txt", "lexicon-gb-en.txt"] if self.kind == "kokoro" else []
        return [self.model, "tokens.txt", *extra]


PACKS = {
    "kokoro": Pack("csukuangfj/kokoro-multi-lang-v1_0", "kokoro", "model.onnx", 370),
    "upmc": Pack("csukuangfj/vits-piper-fr_FR-upmc-medium", "piper", "fr_FR-upmc-medium.onnx", 80),
    "tom": Pack("csukuangfj/vits-piper-fr_FR-tom-medium", "piper", "fr_FR-tom-medium.onnx", 65),
    "miro": Pack("csukuangfj/vits-piper-fr_FR-miro-high", "piper", "fr_FR-miro-high.onnx", 65),
    "ryan": Pack("csukuangfj/vits-piper-en_US-ryan-high", "piper", "en_US-ryan-high.onnx", 125),
    "lessac": Pack("csukuangfj/vits-piper-en_US-lessac-medium", "piper", "en_US-lessac-medium.onnx", 65),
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


CATALOG = [
    Voice("kokoro-siwis", "Siwis", "fr", "F", "kokoro", 30),
    Voice("upmc-jessica", "Jessica", "fr", "F", "upmc", 0),
    Voice("upmc-pierre", "Pierre", "fr", "M", "upmc", 1),
    Voice("tom", "Tom", "fr", "M", "tom"),
    Voice("miro", "Miro", "fr", "M", "miro"),
    Voice("kokoro-heart", "Heart", "en", "F", "kokoro", 3),
    Voice("kokoro-bella", "Bella", "en", "F", "kokoro", 2),
    Voice("kokoro-michael", "Michael", "en", "M", "kokoro", 16),
    Voice("kokoro-emma", "Emma", "en", "F", "kokoro", 21, british=True),
    Voice("kokoro-george", "George", "en", "M", "kokoro", 26, british=True),
    Voice("ryan", "Ryan", "en", "M", "ryan"),
    Voice("lessac", "Lessac", "en", "F", "lessac"),
]


def get(voice_id: str) -> Voice | None:
    return next((v for v in CATALOG if v.id == voice_id), None)


def for_language(language: str) -> list[Voice]:
    return [v for v in CATALOG if v.language == language]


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
    snapshot_download(pack.repo, local_dir=str(pack.folder), allow_patterns=[*pack.files, *_ESPEAK])
    missing = [f for f in pack.files if not (pack.folder / f).exists()]
    if missing:
        raise FileNotFoundError(f"{pack.repo}: {', '.join(missing)}")
    (pack.folder / DONE).write_text("ok", encoding="ascii")


def create_engine(voice: Voice):
    """Loads the voice (1-2 s). Processor only: Whisper and the e-mail AI keep the graphics card."""
    import sherpa_onnx as so

    pack = voice.pack
    d = pack.folder.as_posix()
    common = {"num_threads": max(1, min(6, (os.cpu_count() or 4) // 2)), "provider": "cpu"}
    if pack.kind == "kokoro":
        lexicon = "lexicon-gb-en.txt" if voice.british else "lexicon-us-en.txt"
        model = so.OfflineTtsModelConfig(kokoro=so.OfflineTtsKokoroModelConfig(
            model=f"{d}/{pack.model}", voices=f"{d}/voices.bin", tokens=f"{d}/tokens.txt",
            data_dir=f"{d}/espeak-ng-data", lexicon=f"{d}/{lexicon}",
            lang="fr" if voice.language == "fr" else ""), **common)   # "" = English, through the lexicon
    else:
        model = so.OfflineTtsModelConfig(vits=so.OfflineTtsVitsModelConfig(
            model=f"{d}/{pack.model}", tokens=f"{d}/tokens.txt", data_dir=f"{d}/espeak-ng-data"), **common)
    return so.OfflineTts(so.OfflineTtsConfig(model=model))
