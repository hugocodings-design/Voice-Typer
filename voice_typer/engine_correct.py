"""Engine part: the correction shortcut. Read the selection or the field → the AI and the Windows spell checker find
the mistakes → the window shows them (event "correct_review") or, with `correct_auto`, they are fixed at once."""

import threading
import time
import traceback
from dataclasses import dataclass, field

from voice_typer import clipboard, compose, correction, dictionary, fields, spelling
from voice_typer.hotkey import Hotkey
from voice_typer.output import _user32, send_text


@dataclass
class Correction:
    captured: fields.Captured
    changes: list = field(default_factory=list)        # of correction.Change
    lang: str = "fr"


class CorrectMixin:
    def _correct_init(self) -> None:
        self._correct_busy = threading.Lock()
        self._last_correction: tuple | None = None      # (token recorded in undo, Captured, changes that undo it)
        self.correct_hotkey: Hotkey | None = None
        if self.config.correct_hotkey:
            try:
                self.correct_hotkey = Hotkey(self.config.correct_hotkey, self.correct_text, lambda: None)
            except Exception:  # noqa: BLE001 — invalid combo in settings.json
                self.correct_hotkey = None

    def set_correct_hotkey(self, combo: str) -> None:
        if self.correct_hotkey:
            self.correct_hotkey.stop()
            self.correct_hotkey = None
        self.config.correct_hotkey = combo
        if combo:
            self.correct_hotkey = Hotkey(combo, self.correct_text, lambda: None)
            self.config.correct_hotkey = self.correct_hotkey.combo
            if self._hotkeys_running:
                self.correct_hotkey.start()
        self.config.save()

    def correct_text(self) -> None:
        """Correct the selected text, or the whole field when nothing is selected."""
        if self.recorder.is_recording or self.busy or not self._correct_busy.acquire(blocking=False):
            return

        def work():
            try:
                self._wait_modifiers_released()
                captured = fields.capture((self.config.signature, self.config.signature_en))
                if captured.end - captured.start > correction.MAX_CHARS:
                    raise fields.Refused("too_long")
                self._emit("correcting")
                found = self.find_mistakes(captured)
                if not found.changes:
                    self._emit("correct_none")
                elif self.config.correct_auto:
                    self._apply_correction(found, [c for c in found.changes if c.sure])
                else:
                    self._emit("correct_review", found)
            except fields.Refused as exc:
                self._emit("correct_refused", str(exc))
            except Exception as exc:  # noqa: BLE001 — the text is left untouched
                traceback.print_exc()
                self._emit("correct_error", f"{type(exc).__name__}: {exc}")
            finally:
                self._correct_busy.release()

        threading.Thread(target=work, daemon=True).start()

    def find_mistakes(self, captured: fields.Captured) -> Correction:
        part = captured.part
        lang = compose.detect_language(part, self.config.language or "fr")
        words, _ = dictionary.for_app(self.config.vocabulary, [], self.config.app_dictionaries, captured.exe)
        keep = frozenset(w.lower() for term in words for w in term.split())
        spans = correction.pieces(part)
        corrected = self._correct_sentences([part[a:b] for a, b in spans], lang) if spans else []
        own, other = spelling.speller(lang), spelling.speller("en" if lang == "fr" else "fr")
        try:
            changes = correction.check(part, spans, corrected, lang, keep, own, other)
        finally:
            for s in (own, other):
                if s is not None:
                    s.close()
        for ch in changes:
            ch.start += captured.start
            ch.end += captured.start
        return Correction(captured, changes, lang)

    def _correct_sentences(self, sentences: list[str], lang: str) -> list[str]:
        """The home PC first, else the writing AI of this PC."""
        client = self.home_client()
        if client is not None:
            from voice_typer import home

            try:
                return client.correct(sentences, lang, self.config.writing_model)
            except home.HomeError:
                pass            # an older Home Connections, or unreachable: this PC does it
        with self._writer_lock:
            if self.writer is None or self.writer.source != self.config.writing_model:
                source, started = self.config.writing_model, time.perf_counter()
                self._emit("writer_loading", source)
                self.writer = self._make_writer()
                self._emit("writer_loaded", (source, self.writer.device, time.perf_counter() - started))
            out = self.writer.correct(sentences, lang)
            if not self.config.writer_preload:
                self.writer = None
            return out

    def apply_correction(self, found: Correction, changes: list) -> None:
        """From the review window: go back to the application, then fix the chosen changes."""
        def work():
            with self._correct_busy:
                _user32.SetForegroundWindow(found.captured.hwnd)
                deadline = time.monotonic() + 1.5
                while _user32.GetForegroundWindow() != found.captured.hwnd and time.monotonic() < deadline:
                    time.sleep(0.03)
                time.sleep(0.12)                        # the application puts its cursor back
                self._wait_modifiers_released()
                try:
                    self._apply_correction(found, changes)
                except Exception as exc:  # noqa: BLE001
                    traceback.print_exc()
                    self._emit("correct_error", f"{type(exc).__name__}: {exc}")

        threading.Thread(target=work, daemon=True).start()

    def _apply_correction(self, found: Correction, changes: list) -> None:
        captured = found.captured
        changes = sorted((c for c in changes if c.new != c.old), key=lambda c: c.start)
        if not changes:
            self._emit("correct_none")
            return
        done = 0
        self.undo.forget("typed_since")                 # an earlier dictation may no longer be where it was typed
        self.undo.suspend()
        try:
            if not captured.in_place:                   # the selection is still there: paste over it
                if _user32.GetForegroundWindow() != captured.hwnd:
                    raise fields.Refused("changed")
                send_text(correction.apply(captured.text, changes), "paste", False, False)
                done = len(changes)
            else:
                done = fields.replace(captured, changes)
        except fields.Refused:                          # nothing was touched: the corrected text is one Ctrl+V away
            whole = correction.apply(captured.text, changes)
            longer = len(whole) - len(captured.text)
            clipboard.set_text(whole[captured.start:captured.end + longer])
            self._emit("correct_copied")
            return
        finally:
            self.undo.resume()
        if captured.in_place:
            self._remember_correction(captured, changes[len(changes) - done:])
        self._emit("corrected", (done, len(changes)))

    def _remember_correction(self, captured, done: list) -> None:
        """« Annuler la dernière dictée » puts the old words back (see `_undo_now`)."""
        back, shift = [], 0
        for c in done:
            back.append(correction.Change(c.start + shift, c.start + shift + len(c.new), c.new, c.old))
            shift += len(c.new) - len(c.old)
        after = correction.apply(captured.text, done)
        token = f"\u2063correction-{time.monotonic()}"
        self._last_correction = (token, fields.Captured(captured.hwnd, after, 0, len(after), True, captured.exe), back)
        self.undo.record(token, captured.hwnd)

    def _undo_correction(self, text: str) -> bool | None:
        """None when `text` is not a correction."""
        if self._last_correction is None or text != self._last_correction[0]:
            return None
        _token, captured, back = self._last_correction
        self._last_correction = None
        self.undo.suspend()
        try:
            fields.replace(captured, back)
        except fields.Refused:
            self._emit("undo_refused", "typed_since")
            return False
        finally:
            self.undo.resume()
        self._emit("undone", "")
        return True
