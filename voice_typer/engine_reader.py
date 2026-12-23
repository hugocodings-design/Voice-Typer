"""Engine part: reading the selected text aloud (shortcut, floating button menu, « Lecture » page)."""

import threading
import traceback

from voice_typer import compose, voices
from voice_typer.following import text_after_selection
from voice_typer.hotkey import Hotkey
from voice_typer.output import copy_selection
from voice_typer.reader import Reader
from voice_typer.tracing import Tracer


class ReaderMixin:
    def _reader_init(self) -> None:
        self.reader = Reader(self._emit)
        self._read_cancel = threading.Event()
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
            self._read_cancel.set()
            return
        if self.recorder.is_recording:
            return
        if not self._read_busy.acquire(blocking=False):
            self._read_cancel.set()                 # pressed again while the text is being prepared
            return
        self._read_cancel.set()                     # nothing is collected any more for an older reading
        self._read_cancel = cancel = threading.Event()

        def work():
            try:
                self._wait_modifiers_released()
                text, more = self._text_to_read(cancel)
                if cancel.is_set():
                    self._emit("reading_done")
                    return
                self.read_text(text, more=more)
                if not self.reader.active:
                    cancel.set()                    # nothing to read: the highlight stops waiting
            except Exception as exc:  # noqa: BLE001
                cancel.set()
                traceback.print_exc()
                self._emit("read_error", f"{type(exc).__name__}: {exc}")
            finally:
                self._read_busy.release()

        threading.Thread(target=work, daemon=True).start()

    def _text_to_read(self, cancel: threading.Event):
        """(text, iterator of what comes later or None): the selection; with « lecture en continu », also what
        follows it (or follows the cursor)."""
        selected = copy_selection()
        if self.config.read_trace and (selected.strip() or self.config.read_continue):
            Tracer(self.reader, selected, self._reading_over(cancel))
        if not self.config.read_continue:
            return selected, None
        found = text_after_selection(selected, self._reading_over(cancel), lambda: self._emit("read_preparing"))
        if found is None:
            if selected.strip() and not cancel.is_set():
                self._emit("read_no_rest")
            return selected, None
        return selected + found[0], found[1]

    def _reading_over(self, cancel: threading.Event):
        """The text is still collected while it is being prepared or read, not after."""
        started = []

        def over() -> bool:
            if self.reader.active:
                started.append(True)
            return cancel.is_set() or bool(started and not self.reader.active)

        return over

    def read_text(self, text: str, voice: voices.Voice | None = None, more=None) -> None:
        if not text.strip():
            self._emit("read_empty")
            return
        if voice is not None:                        # a sample from the « Lecture » page
            self._read_cancel.set()
        voice = voice or self.reading_voice(text[:2000])
        if voice is None:
            self._emit("read_no_voice")
        elif self.recorder.is_recording:             # a dictation started meanwhile
            return
        elif not self.reader.speak(text, voice, self.config.read_speed, more):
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
