"""Page Lecture: read the selected text aloud — shortcut, voices (one per language), speed."""

import tkinter as tk
from tkinter import ttk

from voice_typer import voices
from voice_typer.gui.common import ScrollFrame

SPEED_MIN, SPEED_MAX = 0.7, 2.0


class ReadingPage:
    def _page_reading(self, page: ttk.Frame) -> None:
        self._page_header(page, "reading")
        scroll = ScrollFrame(page, self.pal["bg"])
        scroll.pack(fill="both", expand=True)
        body = scroll.inner
        pad = {"padx": (0, 14)}

        # --- shortcut
        c = self._card(body, self.t("rd_key_title"), self.t("rd_key_sub"), **pad)
        row = ttk.Frame(c)
        row.pack(fill="x")
        self._keycaps(row, self.config.read_hotkey).pack(side="left")
        ttk.Button(row, text=self.t("change"), command=lambda: self._record_hotkey("read"),
                   style="TButton" if self.config.read_hotkey else "Accent.TButton").pack(side="left", padx=(16, 0))
        if self.config.read_hotkey:
            ttk.Button(row, text=self.t("wr_remove_key"), command=lambda: self._set_read_hotkey("")).pack(
                side="left", padx=(6, 0))
        self.read_continue_var = tk.BooleanVar(value=self.config.read_continue)
        ttk.Checkbutton(c, text=self.t("rd_continue"), style="Switch.TCheckbutton", variable=self.read_continue_var,
                        command=self._on_read_continue).pack(anchor="w", pady=(14, 0))
        ttk.Label(c, text=self.t("rd_continue_sub"), style="Muted.TLabel", wraplength=680, justify="left").pack(
            anchor="w", pady=(4, 0))

        self.read_trace_var = tk.BooleanVar(value=self.config.read_trace)
        ttk.Checkbutton(c, text=self.t("rd_trace"), style="Switch.TCheckbutton", variable=self.read_trace_var,
                        command=self._on_read_trace).pack(anchor="w", pady=(14, 0))
        ttk.Label(c, text=self.t("rd_trace_sub"), style="Muted.TLabel", wraplength=680, justify="left").pack(
            anchor="w", pady=(4, 0))

        # --- voices
        c = self._card(body, self.t("rd_voice_title"), self.t("rd_voice_sub"), **pad)
        self.voice_rows: dict[str, dict] = {}
        for lang in ("fr", "en"):
            self._voice_row(c, lang)

        # --- speed
        c = self._card(body, self.t("rd_speed_title"), None, **pad)
        row = ttk.Frame(c)
        row.pack(fill="x")
        self.read_speed_var = tk.DoubleVar(value=self.config.read_speed)
        ttk.Label(row, text=self.t("rd_slow"), style="Muted.TLabel").pack(side="left")
        scale = ttk.Scale(row, from_=SPEED_MIN, to=SPEED_MAX, length=320, variable=self.read_speed_var,
                          command=lambda _v: self._render_read_speed())
        scale.pack(side="left", padx=10)
        scale.bind("<ButtonRelease-1>", lambda _e: self._on_read_speed())
        scale.bind("<KeyRelease>", lambda _e: self._on_read_speed())
        ttk.Label(row, text=self.t("rd_fast"), style="Muted.TLabel").pack(side="left")
        self.read_speed_label = ttk.Label(row, text="")
        self.read_speed_label.pack(side="left", padx=(18, 0))
        self._render_read_speed()
        self._render_voices()

    def _voice_row(self, parent, lang: str) -> None:
        box = ttk.Frame(parent)
        box.pack(fill="x", pady=(0, 10))
        ttk.Label(box, text=self.t(f"rd_voice_{lang}"), width=18).grid(row=0, column=0, sticky="w")
        catalog = voices.for_language(lang)
        combo = ttk.Combobox(box, state="readonly", width=52, height=15)
        combo.grid(row=0, column=1, sticky="w")
        combo.bind("<<ComboboxSelected>>", lambda _e: self._on_voice(lang))
        button = ttk.Button(box, command=lambda: self._voice_action(lang))
        button.grid(row=0, column=2, sticky="w", padx=(10, 0))
        status = ttk.Label(box, text="", style="Muted.TLabel")
        status.grid(row=1, column=1, columnspan=2, sticky="w", pady=(4, 0))
        self.voice_rows[lang] = {"catalog": catalog, "combo": combo, "button": button, "status": status}

    def _voice_label(self, v: voices.Voice) -> str:
        parts = [v.name, self.t("rd_woman" if v.gender == "F" else "rd_man")]
        if v.british:
            parts.append(self.t("rd_british"))
        parts.append(self.t("rd_ready") if voices.is_installed(v) else self.t("rd_size", mb=v.pack.size_mb))
        return "  ·  ".join(parts)

    def _chosen_voice(self, lang: str) -> voices.Voice:
        catalog = self.voice_rows[lang]["catalog"]
        chosen = voices.get(getattr(self.config, f"read_voice_{lang}"))
        return chosen if chosen in catalog else catalog[0]

    def _render_voices(self) -> None:
        for lang, w in self.voice_rows.items():
            voice = self._chosen_voice(lang)
            w["combo"].configure(values=[self._voice_label(v) for v in w["catalog"]])
            w["combo"].current(w["catalog"].index(voice))
            if voice.pack_id in self.engine._voice_downloads:  # noqa: SLF001
                done = min(voices.downloaded_mb(voice.pack), voice.pack.size_mb)
                w["button"].configure(text=self.t("rd_download"), state="disabled", style="TButton")
                w["status"].configure(text=self.t("rd_downloading", done=done, mb=voice.pack.size_mb))
            elif voices.is_installed(voice):
                w["button"].configure(text=self.t("rd_listen"), state="normal", style="TButton")
                w["status"].configure(text="")
            else:
                w["button"].configure(text=self.t("rd_download"), state="normal", style="Accent.TButton")
                w["status"].configure(text=self.t("rd_not_installed", mb=voice.pack.size_mb))

    def _on_voice(self, lang: str) -> None:
        w = self.voice_rows[lang]
        setattr(self.config, f"read_voice_{lang}", w["catalog"][w["combo"].current()].id)
        self.config.save()
        w["combo"].selection_clear()
        self._render_voices()

    def _voice_action(self, lang: str) -> None:
        voice = self._chosen_voice(lang)
        if not voices.is_installed(voice):
            self.engine.download_voice(voice)
        elif not self.engine.reader.stop():      # a second click stops the sample
            sample = {"fr": "Bonjour ! Voici la voix qui lira vos textes. Vous pouvez changer sa vitesse plus bas.",
                      "en": "Hello! This is the voice that will read your texts. You can change its speed below."}
            self.engine.read_text(sample[lang], voice)

    def _render_read_speed(self) -> None:
        value = f"{self.read_speed_var.get():.1f}"
        self.read_speed_label.configure(text="× " + (value.replace(".", ",") if self.config.ui_language == "fr" else value))

    def _on_read_speed(self) -> None:
        self.config.read_speed = round(min(SPEED_MAX, max(SPEED_MIN, self.read_speed_var.get())), 1)
        self.config.save()

    def _on_read_continue(self) -> None:
        self.config.read_continue = self.read_continue_var.get()
        self.config.save()

    def _on_read_trace(self) -> None:
        self.config.read_trace = self.read_trace_var.get()
        self.config.save()

    def _set_read_hotkey(self, combo: str) -> None:
        self.engine.set_read_hotkey(combo)
        self._build()

    # ---- engine events
    def _handle_reading(self, kind: str, payload) -> bool:
        """True when the event was about reading aloud."""
        if kind == "voice_download":
            self._render_voices()
        elif kind == "voice_error":
            self._render_voices()
            from voice_typer.gui import dialogs as messagebox

            messagebox.showerror(self.t("rd_error_title"), self.t("rd_download_error", err=str(payload)[:300]),
                                 parent=self.root)
        elif kind in ("reading_loading", "read_preparing"):
            if self.config.overlay and not self._dictating():
                key = "overlay_reading_soon" if kind == "reading_loading" else "overlay_reading_text"
                self.overlay.show("transcribing", self.t(key))
        elif kind == "reading":
            if self.config.overlay and not self._dictating():
                self.overlay.show("recording", f"{self.t('overlay_reading')}  {payload.upper()}")
        elif kind == "reading_done":
            if not self._dictating() and not self.engine.reader.active and self.overlay.state != "info":
                self.overlay.hide()
        elif kind == "read_no_rest":
            self._set_last((kind, {}))
        elif kind in ("read_empty", "read_no_voice", "read_error"):
            self._set_last((kind, {"err": str(payload or "")[:300]}))
            if self.config.overlay and not self._dictating():
                self.overlay.hide()
                self.overlay.flash(self.t(f"{kind}_short"), ms=3000)
        else:
            return False
        return True

    def _dictating(self) -> bool:
        return self.engine.recorder.is_recording or self.engine.busy
