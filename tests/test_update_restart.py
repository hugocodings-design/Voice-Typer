"""0.21.1: restart after an update, title-bar icon, and a window that survives a failing event."""

import sys
import tkinter as tk
from pathlib import Path

import pytest

from voice_typer import __version__, models, updater
from voice_typer.gui.window import Window


def test_install_command_waits_then_starts_the_app_itself():
    cmd = updater.install_command(Path(r"C:\tmp dir\VoiceTyperSetup-9.9.9.exe"), r"C:\App dir\Voice Typer.exe")
    assert "/UPDATE=1" not in cmd and "/VERYSILENT" not in cmd   # Setup must not start the app, and must be visible
    setup, app = cmd.index("Setup-9.9.9"), cmd.index("Voice Typer.exe")
    assert cmd.index("/wait") < setup < app
    assert cmd.endswith('"C:\\App dir\\Voice Typer.exe" --updated')


def test_installer_never_starts_the_app_directly():
    iss = (Path(__file__).parent.parent / "installer" / "VoiceTyper.iss").read_text(encoding="utf-8-sig")
    run = iss.split("[Run]")[1].split("[UninstallDelete]")[0]
    entries = [line for line in run.splitlines() if line.startswith("Filename:")]
    assert len(entries) == 2 and all("explorer.exe" in line for line in entries)


def test_just_updated(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "download_dir", lambda: tmp_path)
    monkeypatch.setattr(sys, "argv", ["app"])
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert not updater.just_updated()
    (tmp_path / "VoiceTyperSetup-0.0.1.exe").touch()
    assert not updater.just_updated()
    (tmp_path / f"VoiceTyperSetup-{__version__}.exe").touch()
    assert updater.just_updated()


def test_window_icons_are_native_images():
    from voice_typer.tray import window_icons

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    root.withdraw()
    icons = window_icons(root)
    root.iconphoto(True, *icons)
    assert [i.width() for i in icons] == [64, 32, 16]
    assert icons[0].get(12, 32) == (34, 197, 94)   # brand green
    del icons
    root.destroy()


def test_a_failing_event_is_logged_not_raised(capsys):
    def boom():
        raise OSError("WinError 448")

    Window._guarded(object(), boom)
    assert "WinError 448" in capsys.readouterr().err


def test_disk_size_skips_unreadable_links(tmp_path, monkeypatch):
    (tmp_path / "good").write_bytes(b"12345")
    (tmp_path / "bad").write_bytes(b"1")
    real = Path.is_file

    def is_file(self, *a, **k):
        if self.name == "bad":
            raise OSError(22, "untrusted mount point")
        return real(self, *a, **k)

    monkeypatch.setattr(Path, "is_file", is_file)
    monkeypatch.setattr(models, "is_local_folder", lambda source: True)
    assert models.disk_size(str(tmp_path)) == 5
