"""Engine part: reading the selected text aloud (shortcut, floating button menu, « Lecture » page)."""

import threading
import traceback

from voice_typer import compose, voices
from voice_typer.following import text_after_selection
from voice_typer.hotkey import Hotkey
from voice_typer.output import copy_selection
from voice_typer.reader import Reader


class ReaderMixin:
    def _reader_init(self) -> None:
        self.reader = Reader(self._emit)
        self._read_busy = threading.Lock()          # one copy of the selection at a time
        self._voice_downloads: set[str] = set()     # pack ids being downloaded
        self.read_hotkey: Hotkey | None = None
        if self.config.read_hotkey:
            try:
                self.read_hotkey = Hotkey(self.config.read_hotkey, self.read_selection, lambda: None)
            except Exception:  # noqa: BLE001
                self.read_hotkey = None

    def set_read_hotkey(self, combo: str) -> None:
        if self.read_hotkey:
            self.read_hotkey.stop()
            self.read_hotkey = None
        self.config.read_hotkey = combo
        if combo:
            self.read_hotkey = Hotkey(combo, self.read_selection, lambda: None)
            self.config.read_hotkey = self.read_hotkey.combo
            if self._hotkeys_running:
                self.read_hotkey.start()
        self.config.save()

    def reading_voice(self, text: str) -> voices.Voice | None:
        """The chosen voice of the text's language; the other language's one if only that one is installed."""
        order = ("en", "fr") if compose.detect_language(text, "fr") == "en" else ("fr", "en")
        for lang in order:
            voice = voices.get(getattr(self.config, f"read_voice_{lang}"))
            if voice is not None and voices.is_installed(voice):
                return voice
        return None

    def read_selection(self) -> None:
        """Read the text selected in the focused application; pressed again while reading: stop."""
        if self.reader.stop():
            return
        if self.recorder.is_recording or not self._read_busy.acquire(blocking=False):
            return

        def work():
            try:
                self._wait_modifiers_released()
                self.read_text(self._text_to_read())
            except Exception as exc:  # noqa: BLE001
                traceback.print_exc()
                self._emit("read_error", f"{type(exc).__name__}: {exc}")
            finally:
                self._read_busy.release()

        threading.Thread(target=work, daemon=True).start()

    def _text_to_read(self) -> str:
        """The selection; with « lecture en continu », also what follows it (or follows the cursor)."""
        selected = copy_selection()
        if not self.config.read_continue:
            return selected
        rest = text_after_selection()
        if rest is None:
            if selected.strip():
                self._emit("read_no_rest")
            return selected
        return selected + rest

    def read_text(self, text: str, voice: voices.Voice | None = None) -> None:
        if not text.strip():
            self._emit("read_empty")
            return
        voice = voice or self.reading_voice(text[:2000])
        if voice is None:
            self._emit("read_no_voice")
        elif self.recorder.is_recording:             # a dictation started meanwhile
            return
        elif not self.reader.speak(text, voice, self.config.read_speed):
            self._emit("read_empty")

    def download_voice(self, voice: voices.Voice) -> None:
        """In the background; events "voice_download" (pack id) at the start, every second and at the end."""
        pack_id = voice.pack_id
        if pack_id in self._voice_downloads:
            return
        self._voice_downloads.add(pack_id)
        done = threading.Event()

        def progress():
            while not done.wait(1.0):
                self._emit("voice_download", pack_id)

        def work():
            try:
                voices.download(voice.pack)
            except Exception as exc:  # noqa: BLE001
                traceback.print_exc()
                self._emit("voice_error", f"{type(exc).__name__}: {exc}")
            finally:
                self._voice_downloads.discard(pack_id)
                done.set()
                self._emit("voice_download", pack_id)

        self._emit("voice_download", pack_id)
        threading.Thread(target=progress, daemon=True).start()
        threading.Thread(target=work, daemon=True).start()
