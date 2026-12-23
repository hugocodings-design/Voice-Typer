"""The window that lists the corrections found: tick, refuse, add a word to the dictionary, apply."""

import ctypes
import tkinter as tk
from ctypes import wintypes
from tkinter import ttk

from voice_typer import ui_theme
from voice_typer.gui.common import ScrollFrame

WIDTH, ROW_H, MAX_ROWS = 660, 62, 6
CONTEXT = 26


def around(text: str, start: int, end: int, size: int = CONTEXT) -> tuple[str, str]:
    """What stands before and after the words, on one line and cut at a space."""
    before = " ".join(text[max(0, start - size - 12):start].split("\n")[-1].split("\r")[-1].split())
    after = " ".join(text[end:end + size + 12].splitlines()[0].split()) if text[end:end + 1] not in ("", "\r", "\n") else ""
    if len(before) > size:
        before = "…" + before[-size:].partition(" ")[2]
    if len(after) > size:
        after = after[:size].rpartition(" ")[0] + "…"
    space = " " if start and text[start - 1].isspace() else ""
    gap = " " if text[end:end + 1].isspace() else ""
    return before + space, gap + after


def take_focus(win: tk.Toplevel) -> None:
    """Windows only gives the keyboard to the program the user is in: borrow its input for an instant, so that Enter and
    Escape work at once."""
    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user.SetForegroundWindow.argtypes = [wintypes.HWND]
    try:
        hwnd = user.GetParent(win.winfo_id())
        other, own = user.GetWindowThreadProcessId(user.GetForegroundWindow(), None), kernel.GetCurrentThreadId()
        joined = other and other != own and user.AttachThreadInput(own, other, True)
        user.SetForegroundWindow(hwnd)
        if joined:
            user.AttachThreadInput(own, other, False)
    except OSError:
        pass
    win.focus_force()


class ReviewWindow:
    _review: tk.Toplevel | None = None

    def _open_review(self, found) -> None:
        self._close_review()
        pal, t = self.pal, self.t
        win = self._review = tk.Toplevel(self.root)
        win.withdraw()
        win.title(t("cr_title"))
        win.configure(bg=pal["bg"])
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.protocol("WM_DELETE_WINDOW", self._close_review)
        self._review_found = found
        self._review_rows: list[dict] = []

        head = ttk.Frame(win, padding=(22, 18, 22, 8))
        head.pack(fill="x")
        ttk.Label(head, text=t("cr_head_one") if len(found.changes) == 1 else t("cr_head", n=len(found.changes)),
                  font=self.fonts.h2).pack(anchor="w")
        ttk.Label(head, text=t("cr_sub"), style="Muted.TLabel", wraplength=WIDTH - 50, justify="left").pack(
            anchor="w", pady=(2, 0))

        area = ttk.Frame(win, padding=(22, 0, 8, 0))
        area.pack(fill="both", expand=True)
        rows = len(found.changes)
        if rows > MAX_ROWS:
            scroll = ScrollFrame(area, pal["bg"])
            scroll.canvas.configure(height=MAX_ROWS * ROW_H + ROW_H // 2, width=WIDTH - 60)
            scroll.pack(fill="both", expand=True)
            body = scroll.inner
        else:
            body = area
        for change in found.changes:
            self._review_row(body, found, change)

        foot = tk.Frame(win, bg=pal["sidebar"], padx=20, pady=12)
        foot.pack(fill="x", pady=(10, 0))
        self._review_apply = ttk.Button(foot, style="Accent.TButton", command=self._apply_review)
        self._review_apply.pack(side="right")
        ttk.Button(foot, text=t("cancel"), command=self._close_review).pack(side="right", padx=(0, 8))
        ttk.Button(foot, text=t("cr_all"), command=self._tick_all).pack(side="left")
        self._count_review()
        win.bind("<Return>", lambda _e: self._apply_review())
        win.bind("<Escape>", lambda _e: self._close_review())
        self._place_review(win, found.captured.hwnd)
        ui_theme._dark_title_bar(win, self.mode == "dark")  # noqa: SLF001
        win.deiconify()
        win.lift()
        win.after(30, lambda: win.winfo_exists() and take_focus(win))

    def _review_row(self, parent, found, change) -> None:
        pal, text = self.pal, found.captured.text
        row = tk.Frame(parent, bg=pal["bg"], height=ROW_H, width=WIDTH - 60)
        row.pack(fill="x")
        row.pack_propagate(False)
        fixable = change.new != change.old
        ticked = tk.BooleanVar(master=self.root, value=change.sure and fixable)
        ttk.Checkbutton(row, variable=ticked, command=self._count_review,
                        state="normal" if fixable else "disabled").pack(side="left", padx=(0, 6))
        entry = {"change": change, "ticked": ticked, "row": row}
        if change.unknown:
            entry["add"] = ttk.Button(row, text=self.t("cr_add"), command=lambda: self._review_learn(entry))
            entry["add"].pack(side="right", padx=(8, 6))
        box = tk.Frame(row, bg=pal["bg"])
        box.pack(side="left", fill="x", expand=True)
        line = tk.Frame(box, bg=pal["bg"])
        line.pack(anchor="w")
        base = self.fonts.bold

        def label(where, value, color, font):
            w = tk.Label(where, text=value, bg=pal["bg"], fg=color, font=font, bd=0, padx=0)
            w.pack(side="left")
            return w

        label(line, change.old.strip() or "␣", pal["rec"], (base[0], base[1], "overstrike") if fixable else base)
        if fixable:
            label(line, "  →  ", pal["muted"], self.fonts.body)
        if len(change.options) > 1:                    # the spell checker hesitates: the user picks
            pick = ttk.Combobox(line, values=change.options, state="readonly", width=max(map(len, change.options)) + 2)
            pick.set(change.new)
            pick.bind("<<ComboboxSelected>>", lambda _e: self._review_pick(entry, pick.get()))
            pick.pack(side="left")
        elif fixable:
            label(line, change.new.strip() or "␣", pal["ok"], base)
        if not fixable:
            label(line, "   " + self.t("cr_unknown"), pal["muted"], self.fonts.small)
        before, after = around(text, change.start, change.end)
        label(box, f"{before}{change.old}{after}", pal["muted"], self.fonts.small).pack(anchor="w", side="top")
        self._review_rows.append(entry)

    def _place_review(self, win: tk.Toplevel, hwnd: int) -> None:
        """In the middle of the window being written in."""
        win.update_idletasks()
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        box = wintypes.RECT()
        x, y = (win.winfo_screenwidth() - w) // 2, (win.winfo_screenheight() - h) // 3
        if ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(box)) and box.right - box.left > 200:
            x, y = (box.left + box.right - w) // 2, max(box.top, 0) + max(40, (box.bottom - box.top - h) // 3)
        left, top = win.winfo_vrootx(), win.winfo_vrooty()
        x = min(max(x, left), left + win.winfo_vrootwidth() - w)
        y = min(max(y, top), top + win.winfo_vrootheight() - h - 60)
        win.geometry(f"+{x}+{y}")

    # ---- actions
    def _count_review(self) -> None:
        n = sum(e["ticked"].get() for e in self._review_rows)
        self._review_apply.configure(text=self.t("cr_apply_one") if n == 1 else self.t("cr_apply", n=n),
                                     state="normal" if n else "disabled")

    def _tick_all(self) -> None:
        able = [e for e in self._review_rows if e["change"].new != e["change"].old]
        value = not all(e["ticked"].get() for e in able)
        for e in able:
            e["ticked"].set(value)
        self._count_review()

    def _review_pick(self, entry: dict, word: str) -> None:
        entry["change"].new = word
        entry["ticked"].set(True)
        self._count_review()

    def _review_learn(self, entry: dict) -> None:
        """The word is right: into the personal dictionary (also a hint for dictation), and no longer corrected here."""
        word = entry["change"].unknown
        if word.lower() not in {v.lower() for v in self.config.vocabulary}:
            self.config.vocabulary.append(word)
            self.config.save()
            self._refresh_dictionary()
        for e in self._review_rows:
            if e["change"].unknown.lower() == word.lower():
                e["ticked"].set(False)
                e["add"].configure(text=self.t("cr_added"), state="disabled")
        self._count_review()

    def _apply_review(self) -> None:
        if self._review is None:
            return
        chosen = [e["change"] for e in self._review_rows if e["ticked"].get()]
        if not chosen:
            return
        found = self._review_found
        self.engine.apply_correction(found, chosen)
        self._close_review(back=False)

    def _close_review(self, back: bool = True) -> None:
        win, self._review = self._review, None
        if win is None:
            return
        self._review_rows = []
        if back:                                       # the keyboard returns to the text
            ctypes.windll.user32.SetForegroundWindow(wintypes.HWND(self._review_found.captured.hwnd))
        win.destroy()

    # ---- engine events
    def _handle_correct(self, kind: str, payload) -> bool:
        show = self.config.overlay
        if kind == "correcting":
            if show:
                self.overlay.show("transcribing", self.t("overlay_correcting"))
            return True
        if kind not in ("correct_review", "correct_none", "correct_refused", "correct_error", "correct_copied", "corrected"):
            return False
        if self.overlay.state == "transcribing" and not self._dictating():
            self.overlay.hide()
        self._set_ready()
        if kind == "correct_review":
            self._open_review(payload)
            return True
        if kind == "corrected":
            done, total = payload
            key = "corrected_one" if done == 1 else "corrected" if done == total else "corrected_part"
            values = {"n": done, "total": total}
        else:
            key = {"correct_refused": f"correct_no_{payload}"}.get(kind, kind)
            values = {"err": str(payload or "")[:300]}
        self._set_last((key, values))
        if show:
            self.overlay.flash(self.t(f"{key}_short", **values), ms=1800 if kind == "corrected" else 3200)
        return True
