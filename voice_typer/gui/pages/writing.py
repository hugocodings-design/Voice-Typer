"""Page Écriture IA: writing model, presets, signature, test."""

import threading
import tkinter as tk
from tkinter import ttk

from voice_typer.gui import dialogs as messagebox

from voice_typer import compose, ui_theme, winapp, writer
from voice_typer.gui.common import ScrollFrame
from voice_typer.hotkey import normalize as normalize_hotkey


class WritingPage:
    # ================================================================== page: AI writing
    def _text_box(self, parent, height: int, text: str = "") -> tk.Text:
        pal = self.pal
        box = tk.Text(parent, height=height, wrap="word", font=self.fonts.body, bg=pal["key_bg"], fg=pal["text"],
                      insertbackground=pal["text"], relief="flat", padx=10, pady=8, highlightthickness=1,
                      highlightbackground=pal["key_border"], highlightcolor=pal["accent"], undo=True)
        box.insert("1.0", text)
        return box

    def _shortcuts_card(self, body, pad: dict) -> None:
        """Every keyboard shortcut in one place (0.20.14): dictation + its mode, language, paste last, undo,
        rewrite the selection, and one per preset."""
        c = self._card(body, self.t("sc_all_title"), self.t("sc_all_sub"), **pad)
        grid = ttk.Frame(c)
        grid.pack(fill="x")
        grid.columnconfigure(0, weight=0, minsize=290)

        def row(r: int, label: str, combo: str, target: str, remove=None) -> None:
            ttk.Label(grid, text=label, wraplength=280, justify="left").grid(row=r, column=0, sticky="w", pady=5)
            self._keycaps(grid, combo).grid(row=r, column=1, sticky="w", padx=(8, 12), pady=5)
            ttk.Button(grid, text=self.t("change"), command=lambda: self._record_hotkey(target)).grid(
                row=r, column=2, sticky="w", pady=5)
            if remove is not None and combo:
                ttk.Button(grid, text=self.t("wr_remove_key"), command=remove).grid(row=r, column=3, sticky="w",
                                                                                     padx=(6, 0), pady=5)

        r = 0
        row(r, self.t("shortcut_title"), self.config.hotkey, "main")
        r += 1
        self.mode_var = tk.StringVar(value=self.config.mode)
        modes = ttk.Frame(grid)
        modes.grid(row=r, column=0, columnspan=4, sticky="w", padx=(18, 0), pady=(0, 6))
        for value, key in (("hold", "mode_hold"), ("toggle", "mode_toggle"), ("auto", "mode_auto")):
            ttk.Radiobutton(modes, text=self.t(key), value=value, variable=self.mode_var,
                            command=self._on_mode).pack(anchor="w", pady=1)
        ttk.Label(modes, text=self.t("mode_auto_hint"), style="Muted.TLabel", wraplength=640,
                  justify="left").pack(anchor="w", padx=(22, 0))
        r += 1
        row(r, self.t("lang_hotkey_title"), self.config.language_hotkey, "lang", lambda: self._set_lang_hotkey(""))
        r += 1
        row(r, self.t("paste_last_title"), self.config.paste_last_hotkey, "paste", lambda: self._set_paste_hotkey(""))
        r += 1
        row(r, self.t("undo_title"), self.config.undo_hotkey, "undo", lambda: self._set_undo_hotkey(""))
        r += 1
        row(r, self.t("cr_card"), self.config.correct_hotkey, "correct",
            lambda: (self.engine.set_correct_hotkey(""), self._build()))
        r += 1
        row(r, self.t("rw_title"), self.config.rewrite_hotkey, "rewrite",
            lambda: (self.engine.set_rewrite_hotkey(""), self._build()))
        r += 1
        row(r, self.t("rd_key_title"), self.config.read_hotkey, "read", lambda: self._set_read_hotkey(""))
        for p in self.config.presets or []:
            r += 1
            row(r, self.t("sc_preset", name=p["name"]), p.get("hotkey", ""), f"preset:{p['id']}",
                lambda pid=p["id"]: self._set_preset_hotkey(pid, ""))
        ttk.Label(c, text=self.t("sc_all_note"), style="Muted.TLabel", wraplength=760,
                  justify="left").pack(anchor="w", pady=(10, 0))

    def _page_writing(self, page: ttk.Frame) -> None:
        self._page_header(page, "writing")
        scroll = ScrollFrame(page, self.pal["bg"])
        scroll.pack(fill="both", expand=True)
        body = scroll.inner
        pad = {"padx": (0, 14)}

        self._shortcuts_card(body, pad)

        # --- dictation language (moved from Home, 0.20.15)
        c = self._card(body, self.t("home_lang_title"), self.t("home_lang_sub"), **pad)
        self.lang_buttons = ttk.Frame(c)
        self.lang_buttons.pack(anchor="w", fill="x")

        # --- model
        c = self._card(body, self.t("wr_model_title"), self.t("wr_model_sub"), **pad)
        row = ttk.Frame(c)
        row.pack(fill="x")
        ui = self.config.ui_language
        self._llms = list(writer.LLM_CATALOG)
        if self.config.writing_model not in [m.source for m in self._llms]:
            self._llms.append(writer.LlmInfo(self.config.writing_model, self.config.writing_model, "?", "", ""))
        self.llm_combo = ttk.Combobox(row, state="readonly", width=50, values=[
            f"{m.label}  ·  {m.size}  ·  {m.note_fr if ui == 'fr' else m.note_en}" for m in self._llms])
        self.llm_combo.current([m.source for m in self._llms].index(self.config.writing_model))
        self.llm_combo.bind("<<ComboboxSelected>>", self._on_llm_selected)
        self.llm_combo.pack(side="left")
        self.llm_btn = ttk.Button(row, text=self.t("wr_load"), style="Accent.TButton", command=self._llm_load)
        self.llm_btn.pack(side="left", padx=(10, 0))
        ttk.Button(row, text=self.t("wr_unload"), command=self.engine.unload_writer).pack(side="left", padx=(6, 0))
        self.llm_status = tk.StringVar()
        ttk.Label(c, textvariable=self.llm_status, style="Muted.TLabel").pack(anchor="w", pady=(8, 0))
        self.preload_var = tk.BooleanVar(value=self.config.writer_preload)
        ttk.Checkbutton(c, text=self.t("wr_keep_loaded"), style="Switch.TCheckbutton", variable=self.preload_var,
                        command=self._on_preload).pack(anchor="w", pady=(8, 0))
        self._render_llm_status()

        # --- presets: list + editor
        c = self._card(body, self.t("wr_presets_title"), self.t("wr_presets_sub"), **pad)
        split = ttk.Frame(c)
        split.pack(fill="x")
        left = ttk.Frame(split)
        left.pack(side="left", fill="y")
        self.preset_tree = ttk.Treeview(left, columns=("name", "key"), show="headings", height=7,
                                        selectmode="browse")
        self.preset_tree.heading("name", text=self.t("wr_col_name"), anchor="w")
        self.preset_tree.heading("key", text=self.t("wr_col_key"), anchor="w")
        self.preset_tree.column("name", width=190, anchor="w")
        self.preset_tree.column("key", width=110, anchor="w")
        self.preset_tree.pack(fill="y", expand=True)
        self.preset_tree.bind("<<TreeviewSelect>>", self._on_preset_select)
        self.preset_tree.bind("<Button-3>", self._preset_menu)
        btns = ttk.Frame(left)
        btns.pack(fill="x", pady=(8, 0))
        ttk.Button(btns, text=self.t("wr_new"), command=self._preset_new).pack(side="left")
        ttk.Button(btns, text=self.t("wr_duplicate"), command=self._preset_duplicate).pack(side="left", padx=6)
        ttk.Button(btns, text=self.t("delete"), command=self._preset_delete).pack(side="left")

        ed = ttk.Frame(split)
        ed.pack(side="left", fill="both", expand=True, padx=(18, 0))
        ttk.Label(ed, text=self.t("wr_name")).pack(anchor="w")
        self.preset_name = ttk.Entry(ed)
        self.preset_name.pack(fill="x", pady=(2, 10))
        ttk.Label(ed, text=self.t("wr_hotkey")).pack(anchor="w")
        self.preset_key_row = ttk.Frame(ed)
        self.preset_key_row.pack(fill="x", pady=(4, 10))
        head = ttk.Frame(ed)
        head.pack(fill="x")
        ttk.Label(head, text=self.t("wr_instructions")).pack(side="left")
        ttk.Button(head, text=self.t("wr_expand"), command=self._preset_expand).pack(side="right")
        ttk.Label(ed, text=self.t("wr_instructions_hint"), style="Muted.TLabel", wraplength=420,
                  justify="left").pack(anchor="w", pady=(2, 0))
        # A tall, scrollable area: the wheel scrolls the instructions, not the page (common.ScrollFrame)
        area = ttk.Frame(ed)
        area.pack(fill="both", expand=True, pady=(4, 6))
        self.preset_text = self._text_box(area, 16)
        bar_y = ttk.Scrollbar(area, orient="vertical", command=self.preset_text.yview)
        self.preset_text.configure(yscrollcommand=bar_y.set)
        bar_y.pack(side="right", fill="y")
        self.preset_text.pack(side="left", fill="both", expand=True)
        self.preset_sig_var = tk.BooleanVar(value=False)
        self.preset_subj_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(ed, text=self.t("wr_add_signature"), style="Switch.TCheckbutton",
                        variable=self.preset_sig_var).pack(anchor="w", pady=(2, 0))
        ttk.Checkbutton(ed, text=self.t("wr_subject"), style="Switch.TCheckbutton",
                        variable=self.preset_subj_var).pack(anchor="w", pady=(6, 0))
        self.preset_faithful_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(ed, text=self.t("wr_faithful"), style="Switch.TCheckbutton",
                        variable=self.preset_faithful_var).pack(anchor="w", pady=(6, 0))
        self.preset_upper_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(ed, text=self.t("wr_uppercase"), style="Switch.TCheckbutton",
                        variable=self.preset_upper_var).pack(anchor="w", pady=(6, 8))
        bar = ttk.Frame(ed)
        bar.pack(fill="x")
        ttk.Button(bar, text=self.t("wr_save"), style="Accent.TButton", command=self._preset_save).pack(side="left")
        self.preset_saved = ttk.Label(bar, text="", style="Muted.TLabel")
        self.preset_saved.pack(side="left", padx=10)
        ttk.Button(bar, text=self.t("wr_reset"), command=self._presets_reset).pack(side="right")
        ttk.Label(c, text=self.t("wr_key_note"), style="Muted.TLabel", wraplength=760,
                  justify="left").pack(anchor="w", pady=(12, 0))
        self._editing_preset: str | None = None
        self._refresh_presets()

        # --- correct the text already written
        c = self._card(body, self.t("cr_card"), self.t("cr_card_sub"), **pad)
        row = ttk.Frame(c)
        row.pack(fill="x")
        self._keycaps(row, self.config.correct_hotkey).pack(side="left")
        ttk.Button(row, text=self.t("change"), command=lambda: self._record_hotkey("correct"),
                   style="TButton" if self.config.correct_hotkey else "Accent.TButton").pack(side="left", padx=(16, 0))
        self.correct_auto_var = tk.BooleanVar(value=self.config.correct_auto)
        ttk.Checkbutton(c, text=self.t("cr_auto"), style="Switch.TCheckbutton", variable=self.correct_auto_var,
                        command=self._on_correct_auto).pack(anchor="w", pady=(14, 0))
        ttk.Label(c, text=self.t("cr_auto_sub"), style="Muted.TLabel", wraplength=720, justify="left").pack(
            anchor="w", pady=(4, 0))

        # --- rewrite the selected text
        c = self._card(body, self.t("rw_title"), self.t("rw_sub"), **pad)
        row = ttk.Frame(c)
        row.pack(fill="x")
        self._keycaps(row, self.config.rewrite_hotkey).pack(side="left")
        ttk.Label(row, text=self.t("rw_with")).pack(side="left", padx=(24, 8))
        names = [p["name"] for p in self.config.presets or []]
        ids = [p["id"] for p in self.config.presets or []]
        self.rw_combo = ttk.Combobox(row, state="readonly", width=24, values=names)
        if self.config.rewrite_preset in ids:
            self.rw_combo.current(ids.index(self.config.rewrite_preset))
        elif ids:
            self.rw_combo.current(0)
        self.rw_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_rewrite_preset(ids))
        self.rw_combo.pack(side="left")

        # --- automatic preset per application
        c = self._card(body, self.t("ap_title"), self.t("ap_sub"), **pad)
        self.ap_tree = ttk.Treeview(c, columns=("app", "preset"), show="headings", height=4, selectmode="browse")
        self.ap_tree.heading("app", text=self.t("ap_col_app"), anchor="w")
        self.ap_tree.heading("preset", text=self.t("ap_col_preset"), anchor="w")
        self.ap_tree.column("app", width=300, anchor="w")
        self.ap_tree.column("preset", width=260, anchor="w")
        self.ap_tree.pack(fill="x")
        self.ap_tree.bind("<Button-3>", self._ap_menu)
        self.ap_tree.bind("<Delete>", lambda _e: self._ap_delete())
        row = ttk.Frame(c)
        row.pack(fill="x", pady=(8, 0))
        ttk.Button(row, text=self.t("ap_add"), style="Accent.TButton", command=self._ap_add).pack(side="left")
        ttk.Button(row, text=self.t("delete"), command=self._ap_delete).pack(side="left", padx=6)
        ttk.Button(row, text=self.t("ap_suggest"), command=self._ap_suggest).pack(side="left", padx=(18, 6))
        ttk.Label(row, text=self.t("ap_suggest_hint"), style="Muted.TLabel").pack(side="left")
        self._refresh_app_presets()

        # --- signature
        c = self._card(body, self.t("wr_signature_title"), self.t("wr_signature_sub"), **pad)
        self.signature_box = self._text_box(c, 4, self.config.signature)
        self.signature_box.pack(fill="x")
        self.signature_box.bind("<FocusOut>", lambda _e: self._save_signature())
        ttk.Label(c, text=self.t("wr_signature_en"), style="Muted.TLabel", wraplength=680,
                  justify="left").pack(anchor="w", pady=(12, 4))
        self.signature_en_box = self._text_box(c, 4, self.config.signature_en)
        self.signature_en_box.pack(fill="x")
        self.signature_en_box.bind("<FocusOut>", lambda _e: self._save_signature())
        self.sig_blank_var = tk.BooleanVar(value=self.config.signature_blank_line)
        ttk.Checkbutton(c, text=self.t("wr_sig_blank_line"), style="Switch.TCheckbutton", variable=self.sig_blank_var,
                        command=self._on_sig_blank_line).pack(anchor="w", pady=(10, 0))

        # --- test
        c = self._card(body, self.t("wr_test_title"), self.t("wr_test_sub"), **pad)
        self.test_in = self._text_box(c, 4, self.t("wr_test_sample"))
        self.test_in.pack(fill="x")
        row = ttk.Frame(c)
        row.pack(fill="x", pady=8)
        self.test_btn = ttk.Button(row, text=self.t("wr_test_btn"), style="Accent.TButton", command=self._preset_test)
        self.test_btn.pack(side="left")
        self.test_info = ttk.Label(row, text="", style="Muted.TLabel")
        self.test_info.pack(side="left", padx=10)
        self.test_out = self._text_box(c, 9)
        self.test_out.pack(fill="x")

    # ---- rewrite selection / per-app presets
    def _on_correct_auto(self) -> None:
        self.config.correct_auto = self.correct_auto_var.get()
        self.config.save()

    def _on_rewrite_preset(self, ids: list[str]) -> None:
        i = self.rw_combo.current()
        if 0 <= i < len(ids):
            self.config.rewrite_preset = ids[i]
            self.config.save()

    def _refresh_app_presets(self) -> None:
        tree = self.ap_tree
        tree.delete(*tree.get_children())
        for i, rule in enumerate(self.config.app_presets):
            p = self.engine.preset(rule.get("preset"))
            tree.insert("", "end", iid=str(i), values=(
                f"{winapp.friendly(rule['app'])}  ({rule['app']})", p["name"] if p else "—"))

    def _ap_suggest(self) -> None:
        from voice_typer.config import suggest_app_presets

        new = suggest_app_presets(self.config.app_presets, {p["id"] for p in self.config.presets or []})
        if not new:
            messagebox.showinfo("Voice Typer", self.t("ap_suggest_none"), parent=self.root)
            return
        self.config.app_presets.extend(new)
        self.config.save()
        self._refresh_app_presets()

    def _ap_delete(self) -> None:
        sel = self.ap_tree.selection()
        if sel:
            del self.config.app_presets[int(sel[0])]
            self.config.save()
            self._refresh_app_presets()

    def _ap_menu(self, event) -> None:
        if not self._tree_row_at(self.ap_tree, event):
            return
        m = self._menu()
        m.add_command(label=self.t("delete"), command=self._ap_delete)
        self._popup(m, event)

    def _ap_add(self) -> None:
        """Small dialog: pick an application (common work apps or any .exe) and a preset."""
        presets = self.config.presets or []
        if not presets:
            return
        dlg = tk.Toplevel(self.root)
        dlg.title(self.t("ap_add"))
        dlg.transient(self.root)
        dlg.resizable(False, False)
        dlg.configure(bg=self.pal["bg"])
        box = ttk.Frame(dlg, padding=22)
        box.pack()
        ttk.Label(box, text=self.t("ap_dlg_app")).grid(row=0, column=0, sticky="w", pady=6)
        app_box = ttk.Combobox(box, width=34, values=winapp.app_choices())
        app_box.grid(row=0, column=1, padx=(12, 0), pady=6)
        ttk.Label(box, text=self.t("ap_dlg_hint"), style="Muted.TLabel", wraplength=360,
                  justify="left").grid(row=1, column=0, columnspan=2, sticky="w")
        ttk.Label(box, text=self.t("ap_col_preset")).grid(row=2, column=0, sticky="w", pady=(12, 6))
        preset_box = ttk.Combobox(box, state="readonly", width=34, values=[p["name"] for p in presets])
        preset_box.current(0)
        preset_box.grid(row=2, column=1, padx=(12, 0), pady=(12, 6))

        def ok():
            exe = winapp.parse_app(app_box.get())
            if not exe:
                return
            self.config.app_presets = [r for r in self.config.app_presets if r.get("app") != exe]
            self.config.app_presets.append({"app": exe, "preset": presets[preset_box.current()]["id"]})
            self.config.save()
            dlg.destroy()
            self._refresh_app_presets()

        row = ttk.Frame(box)
        row.grid(row=3, column=0, columnspan=2, sticky="e", pady=(16, 0))
        ttk.Button(row, text=self.t("cancel"), command=dlg.destroy).pack(side="right")
        ttk.Button(row, text=self.t("add"), style="Accent.TButton", command=ok).pack(side="right", padx=6)
        dlg.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dlg.winfo_reqwidth()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dlg.winfo_reqheight()) // 3
        dlg.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        ui_theme._dark_title_bar(dlg, self.mode == "dark")  # noqa: SLF001
        dlg.grab_set()
        app_box.focus_set()

    # ---- writing model
    def _llm_info(self) -> writer.LlmInfo:
        return next((m for m in self._llms if m.source == self.config.writing_model), self._llms[0])

    def _render_llm_status(self) -> None:
        if not hasattr(self, "llm_status"):
            return
        eng = self.engine
        info = self._llm_info()
        if eng.writer_loading:
            downloaded = writer.is_downloaded(info.source)
            text = self.t("wr_st_loading") if downloaded else self.t("wr_st_downloading", name=info.label,
                                                                      size=info.size)
        elif eng.writer is not None and eng.writer.source == info.source:
            text = self.t("wr_st_gpu" if eng.writer.device == "cuda" else "wr_st_cpu")
        elif writer.is_downloaded(info.source):
            text = self.t("wr_st_disk")
        else:
            text = self.t("wr_st_missing", size=info.size)
        home = eng.home_info
        if home.get("state") == "ok":
            # « PC à la maison » (or Home Connections on this very PC) answers: emails are written there, on its
            # graphics card; this PC's copy (on the processor when it is local) is only the fallback
            where = self.t("where_gpu" if home.get("writer_device", home.get("device")) == "cuda" else "where_cpu")
            local = home.get("local")
            text = (self.t("wr_st_home_local" if local else "wr_st_home", where=where) + "\n"
                    + self.t("wr_st_local_fallback_here" if local else "wr_st_local_fallback", local=text))
        self.llm_status.set(text)
        self.llm_btn.configure(state="disabled" if eng.writer_loading else "normal")

    def _on_llm_selected(self, _e=None) -> None:
        self.config.writing_model = self._llms[self.llm_combo.current()].source
        self.config.save()
        if self.engine.writer is not None and writer.is_downloaded(self.config.writing_model):
            self.engine.load_writer()
        self._render_llm_status()

    def _llm_load(self) -> None:
        info = self._llm_info()
        if not writer.is_downloaded(info.source) and not messagebox.askyesno(
                self.t("wr_dl_title"), self.t("wr_dl_confirm", name=info.label, size=info.size), parent=self.root):
            return
        self.engine.load_writer(force=True)
        self._render_llm_status()

    def _on_preload(self) -> None:
        self.config.writer_preload = self.preload_var.get()
        self.config.save()
        if not self.config.writer_preload:
            self.engine.unload_writer()

    def _on_sig_blank_line(self) -> None:
        self.config.signature_blank_line = self.sig_blank_var.get()
        self.config.save()

    def _save_signature(self) -> None:
        if hasattr(self, "signature_box"):
            self.config.signature = self.signature_box.get("1.0", "end").strip()
            if hasattr(self, "signature_en_box"):
                self.config.signature_en = self.signature_en_box.get("1.0", "end").strip()
            self.config.save()

    # ---- presets
    def _refresh_presets(self, select: str | None = None) -> None:
        tree = self.preset_tree
        keep = select or self._editing_preset
        tree.delete(*tree.get_children())
        for p in self.config.presets or []:
            tree.insert("", "end", iid=p["id"], values=(p["name"], self._hotkey_label(p["hotkey"])
                                                        if p.get("hotkey") else "—"))
        ids = [p["id"] for p in self.config.presets or []]
        target = keep if keep in ids else (ids[0] if ids else None)
        if target:
            tree.selection_set(target)
            tree.focus(target)
        else:
            self._editing_preset = None
        self._load_preset_editor()

    def _on_preset_select(self, _e=None) -> None:
        sel = self.preset_tree.selection()
        if sel and sel[0] == self._editing_preset:
            return
        self._store_editor()  # keep unsaved edits of the preset we're leaving (saved with the next Save)
        self._load_preset_editor()

    def _load_preset_editor(self) -> None:
        sel = self.preset_tree.selection()
        p = self.engine.preset(sel[0]) if sel else None
        self._editing_preset = p["id"] if p else None
        self.preset_name.delete(0, "end")
        self.preset_text.delete("1.0", "end")
        for w in self.preset_key_row.winfo_children():
            w.destroy()
        self.preset_saved.configure(text="")
        if not p:
            return
        self.preset_name.insert(0, p["name"])
        self.preset_text.insert("1.0", p.get("instructions", ""))
        self.preset_text.edit_reset()
        add_signature, subject = compose.preset_flags(p)
        self.preset_sig_var.set(add_signature)
        self.preset_subj_var.set(subject)
        self.preset_upper_var.set(bool(p.get("uppercase")))
        self.preset_faithful_var.set(bool(p.get("faithful")))
        self._keycaps(self.preset_key_row, p.get("hotkey", "")).pack(side="left")
        ttk.Button(self.preset_key_row, text=self.t("change"),
                   command=lambda: self._record_hotkey(f"preset:{p['id']}")).pack(side="left", padx=(12, 0))
        if p.get("hotkey"):
            ttk.Button(self.preset_key_row, text=self.t("wr_remove_key"),
                       command=lambda: self._set_preset_hotkey(p["id"], "")).pack(side="left", padx=6)

    def _store_editor(self) -> None:
        """Copy the editor's name/instructions into the preset being edited (no save)."""
        p = self.engine.preset(self._editing_preset)
        if p:
            p["name"] = self.preset_name.get().strip() or p["name"]
            p["instructions"] = self.preset_text.get("1.0", "end").strip()
            p["add_signature"] = bool(self.preset_sig_var.get())
            p["subject"] = bool(self.preset_subj_var.get())
            p["uppercase"] = bool(self.preset_upper_var.get())
            p["faithful"] = bool(self.preset_faithful_var.get())

    def _preset_expand(self) -> None:
        """The instructions in a large, resizable window (synced back into the editor on « Valider »)."""
        p = self.engine.preset(self._editing_preset)
        if not p:
            return
        dlg = tk.Toplevel(self.root)
        dlg.title(self.t("wr_expand_title", name=self.preset_name.get().strip() or p["name"]))
        dlg.transient(self.root)
        dlg.configure(bg=self.pal["bg"])
        w, h = int(self.root.winfo_width() * 0.85), int(self.root.winfo_height() * 0.85)
        x = self.root.winfo_rootx() + (self.root.winfo_width() - w) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - h) // 2
        dlg.geometry(f"{max(w, 640)}x{max(h, 420)}+{max(0, x)}+{max(0, y)}")
        box = ttk.Frame(dlg, padding=18)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text=self.t("wr_instructions_hint"), style="Muted.TLabel", wraplength=max(w, 640) - 60,
                  justify="left").pack(anchor="w", pady=(0, 8))
        bottom = ttk.Frame(box)
        bottom.pack(side="bottom", fill="x", pady=(12, 0))
        area = ttk.Frame(box)
        area.pack(fill="both", expand=True)
        big = self._text_box(area, 20, self.preset_text.get("1.0", "end-1c"))
        sb = ttk.Scrollbar(area, orient="vertical", command=big.yview)
        big.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        big.pack(side="left", fill="both", expand=True)

        def done():
            self.preset_text.delete("1.0", "end")
            self.preset_text.insert("1.0", big.get("1.0", "end-1c"))
            dlg.destroy()

        ttk.Button(bottom, text=self.t("cancel"), command=dlg.destroy).pack(side="right")
        ttk.Button(bottom, text=self.t("wr_expand_ok"), style="Accent.TButton", command=done).pack(side="right", padx=6)
        big.focus_set()

    def _preset_save(self) -> None:
        self._store_editor()
        self._save_signature()
        self.engine.apply_presets()
        self._refresh_presets()
        self._render_home_presets()
        self.preset_saved.configure(text=self.t("wr_saved"))

    def _set_preset_hotkey(self, pid: str, combo: str) -> None:
        p = self.engine.preset(pid)
        if not p:
            return
        self._store_editor()
        p["hotkey"] = "+".join(normalize_hotkey(combo))
        self.engine.apply_presets()
        self._build()

    def _preset_new(self) -> None:
        self._store_editor()
        p = {"id": writer.new_preset_id(), "name": self.t("wr_new_name"), "hotkey": "", "instructions": ""}
        self.config.presets.append(p)
        self.engine.apply_presets()
        self._refresh_presets(select=p["id"])
        self.preset_name.focus_set()
        self.preset_name.select_range(0, "end")

    def _preset_duplicate(self) -> None:
        self._store_editor()
        src = self.engine.preset(self._editing_preset)
        if not src:
            return
        p = {**src, "id": writer.new_preset_id(), "name": f"{src['name']} {self.t('wr_copy_suffix')}", "hotkey": ""}
        self.config.presets.append(p)
        self.engine.apply_presets()
        self._refresh_presets(select=p["id"])

    def _preset_delete(self) -> None:
        p = self.engine.preset(self._editing_preset)
        if p and messagebox.askyesno(self.t("delete"), self.t("wr_delete_confirm", name=p["name"]), parent=self.root):
            self.config.presets.remove(p)
            self._editing_preset = None
            self.engine.apply_presets()
            self._refresh_presets()
            self._render_home_presets()

    def _presets_reset(self) -> None:
        if messagebox.askyesno(self.t("wr_reset"), self.t("wr_reset_confirm"), parent=self.root):
            self.config.presets = None
            self.config.ensure_presets()
            self._editing_preset = None
            self.engine.apply_presets()
            self._build()

    def _preset_menu(self, event) -> None:
        if not self._tree_row_at(self.preset_tree, event):
            return
        pid = self.preset_tree.selection()[0]
        m = self._menu()
        m.add_command(label=self.t("wr_hotkey") + "…", command=lambda: self._record_hotkey(f"preset:{pid}"))
        if (self.engine.preset(pid) or {}).get("hotkey"):
            m.add_command(label=self.t("wr_remove_key"), command=lambda: self._set_preset_hotkey(pid, ""))
        m.add_command(label=self.t("wr_duplicate"), command=self._preset_duplicate)
        m.add_separator()
        m.add_command(label=self.t("delete"), command=self._preset_delete)
        self._popup(m, event)

    def _preset_test(self) -> None:
        self._store_editor()
        self._save_signature()
        p = self.engine.preset(self._editing_preset)
        text = self.test_in.get("1.0", "end").strip()
        if not p or not text:
            return
        if not writer.is_downloaded(self.config.writing_model):
            info = self._llm_info()
            if not messagebox.askyesno(self.t("wr_dl_title"), self.t("wr_dl_confirm", name=info.label, size=info.size),
                                       parent=self.root):
                return
        self.test_btn.configure(state="disabled")
        self.test_info.configure(text=self.t("wr_test_running"))
        preset = dict(p)

        def work():
            import time

            started = time.perf_counter()
            try:
                out, info = self.engine.rewrite(text, preset), f"{time.perf_counter() - started:.1f} s"
            except Exception as exc:  # noqa: BLE001
                out, info = "", str(exc)[:200]
            self.call_soon(lambda: self._show_test_result(out, info))

        threading.Thread(target=work, daemon=True).start()

    def _show_test_result(self, out: str, info: str) -> None:
        if not hasattr(self, "test_out") or not self.test_out.winfo_exists():
            return
        self.test_btn.configure(state="normal")
        self.test_info.configure(text=info)
        self.test_out.delete("1.0", "end")
        self.test_out.insert("1.0", out)
        self._render_llm_status()

    def _render_home_presets(self) -> None:
        if not hasattr(self, "home_presets_var"):
            return
        parts = [f"{self._hotkey_label(p['hotkey'])} {p['name']}" for p in self.config.presets or [] if p.get("hotkey")]
        self.home_presets_var.set(f"{self.t('home_presets')}  " + "   ·   ".join(parts) if parts else "")
