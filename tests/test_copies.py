"""Two copies of Voice Typer on one PC: the restart launched the old one ("it goes back to 0.20.6")."""

import os
import time

from voice_typer import copies


def _copy(folder, age_days=0):
    folder.mkdir(parents=True)
    exe = folder / copies.EXE
    exe.write_bytes(b"MZ")
    t = time.time() - age_days * 86400
    os.utime(exe, (t, t))
    return exe.resolve()


def test_finds_the_other_copies_oldest_first(tmp_path):
    installed = _copy(tmp_path / "Programs" / "Voice Typer")
    portable = _copy(tmp_path / "Dev" / "VoiceTyper", age_days=10)
    older = _copy(tmp_path / "Desktop" / "VoiceTyper-portable-0.19", age_days=30)
    folders = [installed.parent, portable.parent, older.parent, tmp_path / "missing"]
    found = copies.other_copies(installed, folders)
    assert [p for p, _ in found] == [older, portable]               # oldest first, never the running one
    assert copies.other_copies(installed, [installed.parent]) == []


def test_candidate_folders(tmp_path):
    (tmp_path / "Desktop" / "VoiceTyper").mkdir(parents=True)
    env = {"LOCALAPPDATA": str(tmp_path / "Local"), "USERPROFILE": str(tmp_path)}
    folders = copies.candidate_folders(env)
    assert tmp_path / "Local" / "Programs" / "Voice Typer" in folders
    assert tmp_path / "Desktop" / "VoiceTyper" in folders


def test_start_with_windows_is_pointed_at_this_copy(monkeypatch, tmp_path):
    import sys
    import types

    calls = []
    fake = types.SimpleNamespace(is_enabled=lambda: True, registered_command=lambda: '"C:\\Dev\\VoiceTyper\\Voice Typer.exe" --minimized',
                                 _command=lambda: '"C:\\Users\\h\\AppData\\Local\\Programs\\Voice Typer\\Voice Typer.exe" --minimized',
                                 set_enabled=lambda on: calls.append(on))
    monkeypatch.setitem(sys.modules, "voice_typer.autostart", fake)
    import voice_typer
    monkeypatch.setattr(voice_typer, "autostart", fake, raising=False)
    monkeypatch.setattr(copies, "current_exe", lambda: tmp_path / copies.EXE)
    assert copies.repair_autostart() is True and calls == [True]
    fake.registered_command = fake._command
    calls.clear()
    assert copies.repair_autostart() is False and calls == []       # already right: untouched
