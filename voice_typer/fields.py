"""The text of the field being written in, and replacing a few words of it in place (correction shortcut).

`capture()` = the selection, or the whole field when nothing is selected: read through Windows UI Automation (see
following.py), never from a password field, without the e-mails quoted below nor the signature.
`replace()` selects each wrong word and types the right one over it, last one first, so that the rest of the text keeps
its bold, links and images. Before each word everything is read again and must be exactly what was corrected: if the
text changed meanwhile, nothing more is touched."""

import ctypes
import re
import time
from dataclasses import dataclass

import keyboard

from voice_typer import winapp
from voice_typer.following import _END, _START, _Variant
from voice_typer.media import _method, _release
from voice_typer.output import _user32, copy_selection
from voice_typer.tracing import _letters, _Page

_EDIT, _DOCUMENT, _IS_READ_ONLY = 50004, 50030, 40015
_QUOTED = re.compile(     # the start of the e-mail one answers to
    r"^[ \t]*(?:-{2,}\s*(?:Original Message|Message d'origine|Message original|Forwarded message|Message transféré)"
    r"|(?:De|From)\s?:\s.+\n+[ \t]*(?:Envoyé|Sent|Date|À|To|Objet|Subject)\s?:"
    r"|(?:Le|On)\s.{6,120}(?:a écrit|wrote)\s?:|_{20,})", re.M | re.I)


class Refused(Exception):
    """reason: "password" | "empty" | "no_field" | "changed" | "read_only" """


@dataclass
class Captured:
    hwnd: int
    text: str                  # all the text of the field, or only the selection when `in_place` is False
    start: int                 # part to correct
    end: int
    in_place: bool             # words can be replaced one by one (else the whole selection is pasted over)
    exe: str = ""

    @property
    def part(self) -> str:
        return self.text[self.start:self.end]


class _Field(_Page):
    """The whole text of the focused field; `spot()` finds any part of it, checked against what stands before."""

    def _anchor(self) -> None:
        auto = self.auto
        element = auto.from_window(self.hwnd) if self.from_window else auto.focused()
        if element is None:
            raise LookupError("nothing focused")
        flag, kind = ctypes.c_int(), ctypes.c_int()
        _method(element, 35, ctypes.POINTER(ctypes.c_int))(ctypes.byref(flag))           # CurrentIsPassword
        if flag.value:
            raise Refused("password")
        _method(element, 21, ctypes.POINTER(ctypes.c_int))(ctypes.byref(kind))
        self.kind = kind.value
        self.pattern = auto.text_pattern(element)
        if self.pattern is None:
            raise LookupError("no text")
        self.cursor = self._collapse(auto._get(self.pattern, 7), _START)                  # noqa: SLF001
        self.text, self.at = auto.text(auto._get(self.pattern, 7)), 0                     # noqa: SLF001

    def _release_but(self, *_kept) -> None:           # short-lived: everything is released by close()
        pass

    def selection(self) -> tuple[int, int] | None:
        """(start, end) of the selection in the text; equal when it is only the cursor."""
        auto = self.auto
        found = auto._get(self.pattern, 5)                                               # noqa: SLF001 — GetSelection
        count = ctypes.c_int()
        if found is not None:
            _method(found, 3, ctypes.POINTER(ctypes.c_int))(ctypes.byref(count))
        if not count.value:
            return None
        chosen = auto._get(found, 4, (ctypes.c_int, 0))                                  # noqa: SLF001
        before = auto._get(self.pattern, 7)                                              # noqa: SLF001
        auto._move(before, _END, chosen, _START)                                         # noqa: SLF001
        start, inside = len(auto.text(before)), auto.text(chosen)
        # some applications count a line end or an object differently at a range's edge
        for a in (start, start - 1, start + 1, start - 2, start + 2):
            if a >= 0 and self.text[a:a + len(inside)] == inside:
                return a, a + len(inside)
        return None

    def spot(self, a: int, b: int):
        """The range of the characters a … b, or None when it cannot be found for certain."""
        if not self.place(a, b):
            return None
        before = self.auto._get(self.pattern, 7)                                         # noqa: SLF001
        self.auto._move(before, _END, self.word, _START)                                 # noqa: SLF001
        if _letters(self.auto.text(before))[0] != _letters(self.text[:a])[0]:
            return None
        return self.word


def own_part(text: str, signatures=()) -> tuple[int, int]:
    """What the user wrote: without the quoted e-mails and the signature."""
    text, end = re.sub(r"[\r\x0b]", "\n", text), len(text)          # Word and Outlook end lines with \r
    quoted = _QUOTED.search(text)
    if quoted and text[:quoted.start()].strip():
        end = quoted.start()
    for signature in signatures:
        lines = [x.strip() for x in signature.splitlines() if x.strip()]
        if len(lines) < 2:                            # a first name alone may be anywhere in the text
            continue
        at = re.search(r"(?:^|\n)[ \t]*" + re.escape(lines[0]), text[:end])
        if at and text[:at.start()].strip() and lines[1][:20] in text[at.end():at.end() + 200]:
            end = at.start()
    return 0, end


def _open(hwnd: int, wait: float = 0.0, from_window: bool = False) -> _Field:
    """A browser prepares its text once asked: try again for a moment."""
    deadline = time.monotonic() + wait
    while True:
        try:
            return _Field(hwnd, "", from_window)
        except (OSError, LookupError):
            if time.monotonic() >= deadline:
                raise
        time.sleep(0.15)


def capture(signatures=(), element_hwnd: int | None = None) -> Captured:
    """Raises Refused. `element_hwnd`: tests only (a field that has not the focus)."""
    hwnd = _user32.GetForegroundWindow() or 0
    exe = winapp.foreground_exe() or ""
    field = where = None
    try:
        field = _open(element_hwnd or hwnd, 1.2, element_hwnd is not None)
        where = field.selection()
        text, kind = field.text, field.kind
    except (OSError, LookupError):
        text, kind = "", 0
    finally:
        if field is not None:
            field.close()
    if where and where[0] < where[1] and text[where[0]:where[1]].strip():
        return Captured(hwnd, text, *where, True, exe)
    if element_hwnd is None and not (where and where[0] == where[1]):
        selected = copy_selection()                   # the application does not say what is selected
        if selected.strip():
            return Captured(hwnd, selected, 0, len(selected), False, exe)
    if kind not in (_EDIT, _DOCUMENT) or not text:
        raise Refused("no_field")
    start, end = own_part(text, signatures)
    if not text[start:end].strip():
        raise Refused("empty")
    return Captured(hwnd, text, start, end, True, exe)


_LOOSE = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "…": ".", "\ufffc": "", "\u200b": ""})


def _key(text: str) -> str:
    """The text without what applications change on their own: spaces, line ends, curly quotes."""
    return re.sub(r"[\s\x07]+", "", text.translate(_LOOSE)).replace("...", ".")


def _editable(field: _Field, spot) -> bool:
    """Typing in a page that cannot be written in would trigger its shortcuts (« e » archives a Gmail message)."""
    value = _Variant()
    try:
        _method(spot, 9, ctypes.c_int, ctypes.POINTER(_Variant))(_IS_READ_ONLY, ctypes.byref(value))
    except OSError:
        return field.kind == _EDIT
    if value.vt == 11:                                # VT_BOOL
        return not value.value & 0xFFFF
    if value.vt in (9, 13) and value.value:           # « mixed » or « not supported » object
        _release(ctypes.c_void_p(value.value))
    return field.kind == _EDIT


def replace(captured: Captured, changes, element_hwnd: int | None = None, write=keyboard.write) -> int:
    """Types each change over the old words, from the last to the first. Returns how many were done (all, or fewer
    when something else changed the text). Raises Refused when nothing could be replaced."""
    text, done = captured.text, 0
    for change in sorted(changes, key=lambda c: -c.start):
        why = _one(captured, text, change, element_hwnd, write)
        if why:
            if done:
                return done
            raise Refused(why)
        before, text = text, text[:change.start] + change.new + text[change.end:]
        done += 1
        now = _settled(captured, before, text, element_hwnd)
        if now is None:                               # nothing was typed there
            if done == 1:
                raise Refused("read_only")
            return done - 1
        if not now:                                   # the application changed something else on its own: stop there
            return done
    return done


def _one(captured: Captured, text: str, change, element_hwnd: int | None, write) -> str:
    """Selects the old words and types the new ones; "" or why not."""
    if element_hwnd is None and _user32.GetForegroundWindow() != captured.hwnd:
        return "changed"
    try:
        field = _open(element_hwnd or captured.hwnd, 0.6, element_hwnd is not None)
    except (OSError, LookupError):
        return "changed"
    try:
        a, b = change.start, change.end
        if _key(field.text) != _key(text) or field.text[a:b] != change.old:
            return "changed"
        spot = field.spot(a, b)
        if spot is None:
            return "changed"
        if not _editable(field, spot):
            return "read_only"
        _method(spot, 16)()                                                              # Select
        time.sleep(0.03)
        chosen = field.selection()
        if chosen is None or field.text[chosen[0]:chosen[1]] != change.old:
            return "changed"
    except OSError:
        return "changed"
    finally:
        field.close()
    write(change.new)
    return ""


def _settled(captured: Captured, before: str, after: str, element_hwnd: int | None) -> bool | None:
    """True once the field shows the new text; False: something else; None: still the old one."""
    deadline, same = time.monotonic() + 1.5, None
    while time.monotonic() < deadline:
        time.sleep(0.04)
        try:
            field = _open(element_hwnd or captured.hwnd, 0.0, element_hwnd is not None)
        except (OSError, LookupError):
            continue
        now = _key(field.text)
        field.close()
        if now == _key(after):
            return True
        same = None if now == _key(before) else False
    return same
