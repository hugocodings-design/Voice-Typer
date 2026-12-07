"""Which copy of Voice Typer is running, and is another (older) one on this PC?

Why: an update replaces the folder it runs from, but a PC can hold two copies — the installed one
(%LOCALAPPDATA%\\Programs\\Voice Typer) and a portable one (e.g. C:\\Dev\\VoiceTyper). Restarting Windows (the "start
with Windows" entry) or an old shortcut then launches the copy that was NOT updated: "it goes back to 0.20.6".
So: Réglages → Mises à jour shows this copy's folder and warns about other copies, and the start-with-Windows entry
is pointed at this copy at every start (`repair_autostart`).
"""

import os
import sys
from datetime import datetime
from pathlib import Path

EXE = "Voice Typer.exe"


def current_exe() -> Path | None:
    return Path(sys.executable).resolve() if getattr(sys, "frozen", False) else None


def candidate_folders(env: dict | None = None) -> list[Path]:
    """Places a copy usually sits: the installed folder, C:\\Dev\\VoiceTyper, and one level under the Desktop,
    Downloads and Documents (an unzipped portable copy)."""
    env = env if env is not None else os.environ
    out = []
    local = env.get("LOCALAPPDATA")
    if local:
        out.append(Path(local) / "Programs" / "Voice Typer")
    out.append(Path("C:/Dev/VoiceTyper"))
    home = env.get("USERPROFILE")
    if home:
        for name in ("Desktop", "Downloads", "Documents", "Bureau", "Téléchargements"):
            base = Path(home) / name
            try:
                out += [p for p in base.iterdir() if p.is_dir()]
            except OSError:
                pass
    return out


def other_copies(current: Path | None, folders: list[Path] | None = None) -> list[tuple[Path, datetime]]:
    """[(exe, modified)] of every other Voice Typer.exe found, oldest first."""
    seen, out = set(), []
    for folder in folders if folders is not None else candidate_folders():
        exe = folder / EXE
        try:
            if not exe.is_file():
                continue
            real = exe.resolve()
            if real in seen or (current is not None and real == current):
                continue
            seen.add(real)
            out.append((real, datetime.fromtimestamp(real.stat().st_mtime)))
        except OSError:
            continue
    return sorted(out, key=lambda item: item[1])


def repair_autostart() -> bool:
    """Start with Windows is on but launches ANOTHER copy → point it at this one. True when it was changed."""
    if current_exe() is None:
        return False
    from voice_typer import autostart

    try:
        if autostart.is_enabled() and autostart.registered_command() != autostart._command():
            autostart.set_enabled(True)
            return True
    except OSError:
        pass
    return False
