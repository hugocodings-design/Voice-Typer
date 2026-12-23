"""Engine part: AI writing presets and the local writing AI (load / unload / rewrite)."""

import threading
import time
import traceback

from voice_typer import compose, models
from voice_typer.speed import cpu_threads
from voice_typer.hotkey import Hotkey


class WriterMixin:
    def preset(self, preset_id: str | None) -> dict | None:
        return next((p for p in self.config.presets or [] if p.get("id") == preset_id), None)

    def _build_preset_hotkeys(self) -> None:
        for hk in self.preset_hotkeys.values():
            hk.stop()
        self.preset_hotkeys = {}
        for p in self.config.presets or []:
            if not p.get("hotkey"):
                continue
            pid = p["id"]
            try:
                hk = Hotkey(p["hotkey"], lambda pid=pid: self._on_down(pid), lambda pid=pid: self._on_up(pid))
            except Exception:  # noqa: BLE001 — invalid combo in settings.json: skip it
                continue
            self.preset_hotkeys[pid] = hk
            if self._hotkeys_running:
                hk.start()

    def apply_presets(self) -> None:
        """Call after editing config.presets: saves them and re-registers their shortcuts."""
        self.config.save()
        self._build_preset_hotkeys()
        if self.config.writer_preload and self.preset_hotkeys:
            from voice_typer import writer

            if writer.is_downloaded(self.config.writing_model):
                self.load_writer()

    def _make_writer(self):
        from voice_typer.writer import Writer

        return models.retry_while_locked(
            # Home Connections on this PC has the graphics card: this copy is only the fallback (a second GPU copy
            # filled the 8 GB card: 1.5B → +2.2 GB, 3B → +4.4 GB, and e-mails slowed to a crawl)
            lambda: Writer(self.config.writing_model, self.model_device() or self.config.device, "int8", "int8_float16",
                           cpu_threads=cpu_threads(self.config.all_cores)))

    def load_writer(self, force: bool = False) -> None:
        """Download (if needed) and load the writing AI in the background."""
        if self.writer_loading:
            return
        if self.writer is not None and not force and self.writer.source == self.config.writing_model:
            return
        self.writer_loading = True
        source = self.config.writing_model
        self._emit("writer_loading", source)

        def work():
            try:
                started = time.perf_counter()
                with self._writer_lock:
                    # A dictation may have loaded it while we waited for the lock.
                    if force or self.writer is None or self.writer.source != source:
                        self.writer = None      # free GPU memory before loading another one
                        self.writer = self._make_writer()
                self._emit("writer_loaded", (source, self.writer.device, time.perf_counter() - started))
            except Exception as exc:  # noqa: BLE001
                traceback.print_exc()
                self._emit("writer_error", f"{type(exc).__name__}: {exc}")
            finally:
                self.writer_loading = False

        threading.Thread(target=work, daemon=True).start()

    def unload_writer(self) -> None:
        with self._writer_lock:
            self.writer = None
        self._emit("writer_unloaded")

    def rewrite(self, text: str, preset: dict) -> str:
        """Blocking: rewrite text with a preset."""
        instructions = preset.get("instructions", "")
        if preset.get("uppercase"):     # « MAJUSCULES »: no AI unless the preset also has instructions
            from voice_typer.punctuation import uppercase

            if instructions.strip():
                return uppercase(self.rewrite(text, {**preset, "uppercase": False}))
            self.last_rewrite_timings = {"rewrite": 0.0}
            return uppercase(text)
        from voice_typer.compose import preset_flags

        add_signature, subject = preset_flags(preset)
        if preset.get("faithful"):     # « Garder mes phrases exactes »: laid out by code, the AI never rewrites
            return self._faithful_email(text, add_signature, subject)
        client = self.home_client()
        if client is not None:   # « PC à la maison »: same rules, run on the home PC's graphics card
            from voice_typer import home

            try:
                sent = time.perf_counter()
                out, timings = client.rewrite(text, instructions, self.config.signature, add_signature, subject,
                                              self.config.signature_blank_line, self.config.signature_en,
                                              self.config.language, self.config.writing_model)
                total = time.perf_counter() - sent
                net = max(0.0, total - sum(v for k, v in timings.items() if k in ("rewrite", "subject")))
                self.last_rewrite_timings = {**timings, "home_ai": 1.0, "home_ai_net": net}   # "IA … (maison)"
                device = str(client.last_answer.get("device") or "")
                self._home_result(True, writer_device=device or None)
                if device and device != "cuda" and not getattr(self, "_warned_home_cpu", False):
                    self._warned_home_cpu = True   # once per session: the home graphics card is full
                    self._emit("home_ai_cpu")
                return self._final_check(out, add_signature, subject, text)   # a home PC on older code still wrote "Objet :"
            except home.HomeError as exc:
                self._home_result(False, str(exc))
        return self._final_check(
            self.rewrite_local(text, instructions, self.config.signature, add_signature, subject),
            add_signature, subject, text)

    def _faithful_email(self, text: str, add_signature: bool, subject: bool) -> str:
        """The dictation word for word as an e-mail (compose.format_email): greeting, paragraphs, closing and
        signature by code. Only the subject, when wanted, comes from the AI (home PC first, else this PC)."""
        lang = compose.detect_language(text, self.config.language or "fr")
        out = compose.format_email(text, lang)
        sig = self.config.signature_en if lang == "en" and self.config.signature_en.strip() else self.config.signature
        out = compose.finish_signature(out, sig, add_signature, self.config.signature_blank_line)
        self.last_rewrite_timings = {"rewrite": 0.0}
        title = ""
        if subject:
            started = time.perf_counter()
            title = self._subject_only(out, text, lang == "en")
            self.last_rewrite_timings["subject"] = time.perf_counter() - started
            if title:
                out = compose.with_subject(out, title, lang)
        return self._final_check(out, add_signature, bool(title))

    def _subject_only(self, body: str, dictation: str, english: bool) -> str:
        client = self.home_client()
        if client is not None:
            from voice_typer import home

            try:
                title = client.subject(body, dictation, english, self.config.writing_model)
                self.last_rewrite_timings["home_ai"] = 1.0
                return compose.strip_cjk(title)
            except home.HomeError:
                pass        # older Home Connections (no /v1/subject) or unreachable: this PC writes it
        try:
            with self._writer_lock:
                if self.writer is None or self.writer.source != self.config.writing_model:
                    source = self.config.writing_model
                    self._emit("writer_loading", source)
                    started = time.perf_counter()
                    self.writer = self._make_writer()
                    self._emit("writer_loaded", (source, self.writer.device, time.perf_counter() - started))
                title = self.writer.subject_for(body, dictation, english)
                if not self.config.writer_preload and self.home_client() is None:
                    self.writer = None
                return title
        except Exception:  # noqa: BLE001 — no subject rather than no e-mail
            traceback.print_exc()
            return ""

    def _final_check(self, out: str, add_signature: bool, subject: bool, dictation: str = "") -> str:
        """Last check on THIS PC, whoever wrote the e-mail (a home PC may run older code): no "Objet :" label, the
        subject on one coherent line (no « Client : sujet »), the signature on its own line (empty line before it
        when the option is on), no Chinese characters, no stock sentences that were not dictated."""
        out = compose.drop_subject_label(out)
        if dictation:   # stock sentences the model added (a home PC may run older code); the signature is allowed
            dictation = "\n".join((dictation, self.config.signature, self.config.signature_en))
            if subject and "\n" in out:   # line 1 = subject, the body (greeting first) follows
                first, rest = out.split("\n", 1)
                gap = rest[:len(rest) - len(rest.lstrip("\n"))]
                out = first + "\n" + gap + compose.drop_stock_phrases(rest.lstrip("\n"), dictation)
            else:
                out = compose.drop_stock_phrases(out, dictation)
        if subject and out:
            first, sep, rest = out.partition("\n")
            out = compose.drop_names(compose.one_line_subject(first), compose.recipient_names(rest)) + sep + rest
        if add_signature:
            for sig in (self.config.signature, self.config.signature_en):
                if sig.strip():
                    out = compose.place_signature(out, sig.strip(), self.config.signature_blank_line)
        return compose.strip_cjk(out)

    def rewrite_local(self, text: str, instructions: str, signature: str, add_signature: bool = False,
                      subject: bool = False) -> str:
        """Blocking: rewrite on this PC, loading the writing AI first if needed."""
        with self._writer_lock:
            if self.writer is None or self.writer.source != self.config.writing_model:
                source = self.config.writing_model
                self._emit("writer_loading", source)
                started = time.perf_counter()
                self.writer = self._make_writer()
                self._emit("writer_loaded", (source, self.writer.device, time.perf_counter() - started))
            writer = self.writer
            out = writer.rewrite(text, instructions, signature, add_signature, subject,
                                 signature_blank_line=self.config.signature_blank_line,
                                 signature_en=self.config.signature_en, language=self.config.language)
            self.last_rewrite_timings = dict(getattr(writer, "last_timings", {}) or {})
            if not self.config.writer_preload:
                self.writer = None
            return out
