"""User settings, saved as JSON in %APPDATA%\\VoiceTyper\\settings.json."""

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

SETTINGS_DIR = Path(os.environ.get("APPDATA", Path.home())) / "VoiceTyper"
SETTINGS_FILE = SETTINGS_DIR / "settings.json"
HISTORY_FILE = SETTINGS_DIR / "history.json"


@dataclass
class Config:
    # Model & recognition
    model: str = "small"            # catalog name, HF repo id ("repo#subfolder" allowed) or local folder
    language: str | None = None     # None = auto-detect, else an ISO code like "fr"
    favorite_languages: list[str] = field(default_factory=lambda: ["fr", "en"])
    device: str = "auto"            # "auto" (GPU if available) | "cuda" | "cpu"
    compute_type: str = "int8"      # used on CPU
    gpu_compute_type: str = "float16"  # used on an NVIDIA GPU
    # Dictionary
    vocabulary: list[str] = field(default_factory=list)       # terms to bias recognition towards
    replacements: list[dict] = field(default_factory=list)    # [{"from": "...", "to": "..."}]
    # AI writing (post-processing presets)
    writing_model: str = "jncraton/Qwen2.5-3B-Instruct-ct2-int8"
    presets: list[dict] | None = None   # [{"id","name","hotkey","instructions"}], None = defaults
    signature: str = ""
    signature_en: str = ""
    home_enabled: bool = False      # « PC à la maison »: dictations processed by Home Connections (home.py)
    home_url: str = ""              # its Tailscale Funnel address, e.g. https://home-pc.tail1234.ts.net
    home_key: str = ""              # the key of Home Connections (Connexion → Copier la clé; never exported)
    signature_blank_line: bool = False  # empty line between the closing ("Merci,") and the signature
    writer_preload: bool = True         # keep the writing AI loaded (instant presets)
    # Shortcuts
    hotkey: str = "ctrl+alt+space"
    mode: str = "hold"              # "hold" (push-to-talk) | "toggle" (press to start, press to stop) | "auto" (tap = toggle, hold = push-to-talk)
    language_hotkey: str = ""       # cycles through favorite languages ("" = off)
    paste_last_hotkey: str = ""     # types the last transcription again ("" = off)
    undo_hotkey: str = ""           # deletes the last dictation ("" = off; the voice command works anyway)
    # Audio
    input_device: str | None = None  # microphone name, None = Windows default (kept while unplugged:
    #                                  used again automatically as soon as it is reconnected)
    app_dictionaries: list = field(default_factory=list)  # [{"app": "outlook.exe", "vocabulary": [...],
    #                                                         "replacements": [{"from", "to"}]}]
    sounds: bool = True             # short beep on start / stop
    # Output
    output: str = "paste"           # "paste" | "type"
    trailing_space: bool = True
    keep_in_clipboard: bool = True  # leave the last transcription on the clipboard (Ctrl+V works again)
    voice_commands: bool = True     # "à la ligne", "virgule"… → formatting (see commands.py)
    speed_mode: str = "auto"        # transcription: "auto" (fast on CPU, accurate on GPU) | "fast" | "accurate" (speed.py)
    all_cores: bool = True          # use about one thread per physical core (CTranslate2 defaults to 4)
    dictation_audio: str = "off"    # the PC's other sounds while dictating: "off" | "mute" | "pause" (media.py)
    numbers_as_digits: bool = True  # "vingt-cinq" → "25", "trois virgule cinq pour cent" → "3,5 %" — numerals.py
    dash_spaced: bool = True        # « tiret » between two words: " - " (True) or joined "mot-mot" — symbols.py
    end_punctuation: bool = True    # close the last sentence ("." / "?") when Whisper forgot — punctuation.py
    remove_fillers: bool = True     # drop "euh", "hum", "um" and repeated words ("le le") — cleanup.py
    correct_hotkey: str = ""       # fix the mistakes of the selection or of the field ("" = off, engine_correct.py)
    correct_auto: bool = False     # without showing the corrections first
    rewrite_hotkey: str = ""        # rewrite the selected text with a preset ("" = off)
    rewrite_preset: str = "fix"     # preset id used by rewrite_hotkey
    # Reading the selected text aloud (reader.py, voices.py): local voices, on the processor
    read_hotkey: str = ""           # press = read the selection, press again = stop ("" = off)
    read_voice_fr: str = "st-sarah-fr"   # voice ids of voices.CATALOG, one per language of the text
    read_voice_en: str = "st-sarah-en"
    read_trace: bool = True        # highlight the word being read, in the application (tracing.py)
    read_continue: bool = False     # go on after the selection, to the end of the text (following.py)
    read_speed: float = 1.0         # 0.7 (slow) … 2.0 (fast)
    app_presets: list[dict] = field(default_factory=list)  # [{"app": "outlook.exe", "preset": "email"}]
    first_run_done: bool = False    # welcome assistant shown
    # Interface
    overlay: bool = True            # floating indicator while dictating
    close_action: str = "ask"       # window's ✕: "ask" (first time) | "tray" (keep running) | "quit"
    mic_button: bool = True         # floating mic button: click = dictate, right-click = menu (mic_button.py)
    mic_button_pos: list | None = None  # [x, y] on screen (this PC only, never exported)
    ui_language: str = "fr"         # "fr" | "en"
    theme: str = "system"           # "system" | "light" | "dark"
    history_enabled: bool = True
    custom_models: list[dict] = field(default_factory=list)  # [{"label": ..., "source": ...}]
    # Updates (updater.py)
    auto_update: bool = True        # check the releases repository for a newer version
    skipped_update: str = ""        # version the user chose to skip
    sample_rate: int = 16_000
    settings_version: int = 7

    @classmethod
    def load(cls) -> "Config":
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cfg = cls()
            cfg.ensure_presets()
            return cfg
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        if known.get("settings_version", 1) < 2:
            # v1 always saved device="cpu" (it was the only option): switch to auto-detect.
            if known.get("device") == "cpu":
                known["device"] = "auto"
            known["settings_version"] = 2
        if "first_run_done" not in data:  # settings from before the assistant existed: not a new user
            known["first_run_done"] = True
        cfg = cls(**known)
        if known.get("settings_version", 1) < 3 and cfg.presets:
            # v2 (first AI-writing build) saved early default instructions: refresh the built-in
            # presets to the improved ones, keeping the user's names and shortcuts.
            from voice_typer.writer import default_presets

            defaults = {p["id"]: p for p in default_presets(cfg.ui_language)}
            for p in cfg.presets:
                if p.get("id") in defaults:
                    d = defaults[p["id"]]
                    p["instructions"] = d["instructions"]
                    for k in ("add_signature", "subject"):
                        if k in d:
                            p[k] = d[k]
        if known.get("settings_version", 1) < 4 and cfg.presets and not any(p.get("uppercase") for p in cfg.presets):
            # 0.20.14: the « MAJUSCULES » preset joins the user's own list
            from voice_typer.writer import UPPER_PRESET

            upper = dict(UPPER_PRESET["fr" if cfg.ui_language == "fr" else "en"])
            if any(p.get("id") == "upper" for p in cfg.presets):
                upper["id"] = "upper2"
            cfg.presets.append(upper)
        if known.get("settings_version", 1) < 5 and cfg.presets:
            cfg.presets, cfg.app_presets = migrate_email_presets(cfg.presets, cfg.app_presets, cfg.ui_language)
        if known.get("settings_version", 1) < 6 and cfg.presets:
            # 0.20.23: the AI kept changing what was said — the e-mail presets keep the exact sentences
            for p in cfg.presets:
                if p.get("id") in ("email", "email_subject") and "faithful" not in p:
                    p["faithful"] = True
        if known.get("settings_version", 1) < 7:
            # 0.20.24: the user asked for « mot - mot »; the switch was off by default and went unnoticed
            cfg.dash_spaced = True
        cfg.settings_version = 7
        # French and English only (models are multilingual or French / English specialists).
        cfg.favorite_languages = ["fr", "en"]
        if cfg.language not in (None, "fr", "en"):
            cfg.language = None
        if cfg.speed_mode not in ("auto", "fast", "accurate"):
            cfg.speed_mode = "auto"
        if cfg.dictation_audio not in ("off", "mute", "pause"):
            cfg.dictation_audio = "off"
        cfg.ensure_presets()
        return cfg

    def ensure_presets(self) -> None:
        if self.presets is None:
            from voice_typer.writer import default_presets

            self.presets = default_presets(self.ui_language)
            # Don't steal a key the user already uses for dictation / language switching.
            taken = {self.hotkey, self.language_hotkey}
            for p in self.presets:
                if p["hotkey"] in taken:
                    p["hotkey"] = ""

    def save(self) -> None:
        SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = SETTINGS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(SETTINGS_FILE)


def load_history() -> list[dict]:
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def save_history(items: list[dict]) -> None:
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_FILE.write_text(json.dumps(items[-200:], indent=2, ensure_ascii=False), encoding="utf-8")


# Per-application presets offered on the AI writing page (same idea as Voice Typer Mobile's defaults)
SUGGESTED_APP_PRESETS = (
    ("outlook.exe", "email"), ("olk.exe", "email"),
    ("ms-teams.exe", "fix"), ("teams.exe", "fix"), ("slack.exe", "fix"),
    ("onenote.exe", "notes"),
)


def migrate_email_presets(presets: list[dict], app_presets: list[dict], ui: str) -> tuple[list[dict], list[dict]]:
    """0.20.18: « Message rapide » goes away and the e-mail preset gets its twin — same rules, the other subject
    setting — so there is one « Courriel » and one « Courriel avec objet ». The user's own instructions,
    signature switch and names are kept; the twin takes the quick-message shortcut when it is free."""
    from voice_typer.compose import preset_flags
    from voice_typer.writer import EMAIL_NAMES

    names = EMAIL_NAMES["fr" if ui == "fr" else "en"]
    message = next((p for p in presets if p.get("id") == "message"), None)
    presets = [p for p in presets if p.get("id") != "message"]
    # Teams / Slack rules that used « Message rapide »: « Correction seule » (no e-mail in a chat)
    has_fix = any(p.get("id") == "fix" for p in presets)
    app_presets = [{**r, "preset": "fix"} if r.get("preset") == "message" else r for r in app_presets
                   if r.get("preset") != "message" or has_fix]
    email = next((p for p in presets if p.get("id") == "email"), None)
    if email is None or any(p.get("id") == "email_subject" for p in presets):
        return presets, app_presets
    add_signature, subject = preset_flags(email)
    email["add_signature"], email["subject"] = add_signature, subject
    twin = {**email, "id": "email_subject", "subject": not subject, "hotkey": ""}
    default = email.get("name") in (names[0], "Courriel", "Email")
    if subject:      # the user's e-mail already wrote a subject: the twin is the one without
        if default:
            email["name"] = names[1]
        twin["name"] = names[2] if default else f"{email['name']} ({names[2].split(' ', 1)[1]})"
    else:
        twin["name"] = names[1] if default else f"{email['name']} ({names[1].split(' ', 1)[1]})"
    key = (message or {}).get("hotkey") or ""
    if key and not any(p.get("hotkey") == key for p in presets):
        twin["hotkey"] = key
    presets.insert(presets.index(email) + 1, twin)
    return presets, app_presets


def suggest_app_presets(app_presets: list[dict], preset_ids: set[str]) -> list[dict]:
    """The suggested rules not yet configured, for presets that exist (the user's own choices win)."""
    taken = {(r.get("app") or "").lower() for r in app_presets}
    return [{"app": app, "preset": pid} for app, pid in SUGGESTED_APP_PRESETS
            if app not in taken and pid in preset_ids]

