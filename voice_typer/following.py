"""The text that follows the selection in the focused application (reading aloud « en continu »).

Asked through Windows UI Automation, the interface screen readers use: nothing is typed, selected or scrolled in the
application. Works where the application offers its text (browsers, Word, Outlook, most text boxes…); elsewhere
`text_after_selection` returns None and only the selection is read. ctypes COM like media.py: no extra package.

PDFs in Chrome need more work: the text sits in a document hidden inside the page, Chrome prepares it page by page from
page 1 only once somebody asks (about 9 pages a second), and it does not say what is selected meanwhile. So the
selected words are looked for on the page displayed, and `_Pdf` collects the next pages while the first are read."""

import ctypes
import re
import threading
import time
import traceback

from voice_typer.media import _GUID, _guid, _method, _release

MAX_CHARS = 200_000        # about four hours of reading
WAIT_S = 2.5               # an application that does not answer never blocks the reading
_CLSID, _IID = "FF48DBA4-60EF-4201-AA87-54103EEF594E", "30CBE57D-D9D0-452A-AB13-7AC5AC4825EE"
_IID_TEXT = "32EBA289-3583-42C9-9C59-3B6D9A1E9B6A"
_TEXT_PATTERN = 10014
_START, _END = 0, 1
_CONTROL_TYPE, _DOCUMENT = 30003, 50030
_CHILDREN, _DESCENDANTS = 2, 4
_PTR = ctypes.POINTER(ctypes.c_void_p)


class _Variant(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("_r", ctypes.c_ushort * 3), ("value", ctypes.c_longlong), ("_p", ctypes.c_longlong)]


class _Automation:
    """One question to the application; every COM pointer obtained is released at the end."""

    def __init__(self):
        self._held = []
        try:
            ctypes.oledll.ole32.CoInitializeEx(None, 0)
        except OSError:
            pass
        self._uia = ctypes.c_void_p()
        ctypes.oledll.ole32.CoCreateInstance(ctypes.byref(_guid(_CLSID)), None, 1, ctypes.byref(_guid(_IID)),
                                             ctypes.byref(self._uia))
        self._held.append(self._uia)

    def close(self) -> None:
        while self._held:
            _release(self._held.pop())

    def _get(self, ptr, index: int, *args):
        """Calls a method whose last parameter is the interface it returns (None when there is none)."""
        out = ctypes.c_void_p()
        types = [t for t, _ in args]
        _method(ptr, index, *types, _PTR)(*[v for _, v in args], ctypes.byref(out))
        if not out:
            return None
        self._held.append(out)
        return out

    def focused(self):
        return self._get(self._uia, 8)                                       # GetFocusedElement

    def from_window(self, hwnd: int):
        return self._get(self._uia, 6, (ctypes.c_void_p, hwnd))              # ElementFromHandle

    def text_pattern(self, element):
        """The text of the element, or of the closest one around it that has some (a page around a link)."""
        walker = self._get(self._uia, 14)                                    # get_ControlViewWalker
        for _ in range(12):
            if element is None:
                return None
            unknown = self._get(element, 16, (ctypes.c_int, _TEXT_PATTERN))  # GetCurrentPattern
            if unknown is not None:
                iid = _guid(_IID_TEXT)
                return self._get(unknown, 0, (ctypes.POINTER(_GUID), ctypes.byref(iid)))
            element = self._get(walker, 3, (ctypes.c_void_p, element))       # GetParentElement
        return None

    def after_selection(self, pattern) -> str | None:
        found = self._get(pattern, 5)                                        # GetSelection
        if found is None:
            return None
        count = ctypes.c_int()
        _method(found, 3, ctypes.POINTER(ctypes.c_int))(ctypes.byref(count))
        if not count.value:
            return None
        selection = self._get(found, 4, (ctypes.c_int, count.value - 1))
        rest = self._get(pattern, 7)                                         # get_DocumentRange
        if selection is None or rest is None:
            return None
        self._move(rest, _START, selection, _END)
        return self.text(rest)

    @staticmethod
    def _move(text_range, end: int, target, target_end: int) -> None:
        _method(text_range, 15, ctypes.c_int, ctypes.c_void_p, ctypes.c_int)(end, target, target_end)

    @staticmethod
    def text(text_range, limit: int = MAX_CHARS) -> str:
        out = ctypes.c_void_p()
        _method(text_range, 12, ctypes.c_int, _PTR)(limit, ctypes.byref(out))      # GetText
        if not out:
            return ""
        try:
            return ctypes.wstring_at(out)
        finally:
            ctypes.windll.oleaut32.SysFreeString(out)

    def name(self, element) -> str:
        out = ctypes.c_void_p()
        _method(element, 23, _PTR)(ctypes.byref(out))
        if not out:
            return ""
        try:
            return ctypes.wstring_at(out)
        finally:
            ctypes.windll.oleaut32.SysFreeString(out)

    def nested(self, element) -> bool:
        """Is the element in a document that is itself inside another one (a PDF, a frame)?"""
        walker, documents = self._get(self._uia, 14), 0
        for _ in range(40):
            if element is None:
                return False
            kind = ctypes.c_int()
            _method(element, 21, ctypes.POINTER(ctypes.c_int))(ctypes.byref(kind))
            documents += kind.value == _DOCUMENT
            if documents > 1:
                return True
            element = self._get(walker, 3, (ctypes.c_void_p, element))
        return False

    def _all(self, element, scope: int, condition):
        """(how many elements, function giving the i-th)."""
        found = self._get(element, 6, (ctypes.c_int, scope), (ctypes.c_void_p, condition))      # FindAll
        count = ctypes.c_int()
        if found is not None:
            _method(found, 3, ctypes.POINTER(ctypes.c_int))(ctypes.byref(count))
        return count.value, lambda i: self._get(found, 4, (ctypes.c_int, i))

    def pdf(self, hwnd: int):
        """(title, page displayed, number of pages, pages ready, text(a, b) of the pages a … b-1,
        part(a, b) their range, text pattern) of the PDF shown in this browser window; None when it shows something else."""
        is_document = self._get(self._uia, 23, (ctypes.c_int, _CONTROL_TYPE),
                                (_Variant, _Variant(3, (0, 0, 0), _DOCUMENT, 0)))            # CreatePropertyCondition
        count, document = self._all(self.from_window(hwnd), _DESCENDANTS, is_document)
        if count < 3:
            return None
        toolbar = self._get(self.text_pattern(document(0)), 7)
        shown = _PAGE_SHOWN.search(_plain(self.text(toolbar, 2000)))
        if not shown:
            return None
        title, page, total = shown[1], int(shown[2]), int(shown[3])
        root = document(count - 1)
        pattern = self.text_pattern(root)
        kids, kid = self._all(root, _CHILDREN, self._get(self._uia, 21))                     # CreateTrueCondition

        def number(i: int) -> int:
            m = re.search(r"(\d+)\s*$", self.name(kid(i))) if 0 <= i < kids else None
            return int(m[1]) if m else 0

        ready = number(kids - 1)
        shift = next((k - 1 for k in range(min(kids, 4)) if number(k) == 1), None)   # what stands before page 1
        if pattern is None or not ready or shift is None or number(ready + shift) != ready:
            return title, page, total, 0, None, None, None

        def part_of(a: int, b: int):
            part = self._get(pattern, 7)
            self._move(part, _START, self._get(pattern, 4, (ctypes.c_void_p, kid(a + shift))), _START)
            if b <= ready:
                self._move(part, _END, self._get(pattern, 4, (ctypes.c_void_p, kid(b + shift))), _START)
            return part

        return title, page, total, ready, lambda a, b: self.text(part_of(a, b)), part_of, pattern


_PAGE_SHOWN = re.compile(r"^(.*?)\n(\d{1,5})\n/\n(\d{1,5})\n", re.S)


def _plain(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\x0b", "\n").replace("\ufffc", " ")


def _find_end(selected: str, text: str) -> int | None:
    """Where the selected words end in the text; spaces, line ends and hyphens may differ."""
    letters = [c for c in _plain(selected) if not re.match(_FILL, c)][-160:]
    if not letters:
        return None
    found = re.search(f"{_FILL}*".join(map(re.escape, letters)), text)
    return found.end() if found else None


_FILL = "[\\s\\-\u00ad\ufffe\x02]"


class _Pdf:
    """Collects the text of the pages as the browser prepares them, from the one before the page displayed."""

    POLL_S, LOST_S = 0.4, 60.0

    def __init__(self, hwnd: int, first, cancelled):
        self.hwnd, self.cancelled = hwnd, cancelled
        self.title, self.page, self.total = first[:3]
        self.start = max(1, self.page - 1)
        self.pages: list[str] = []           # text of the pages start, start + 1…
        self.finished = False                # nothing more will come
        self._changed = threading.Condition()
        threading.Thread(target=self._collect, daemon=True).start()

    def _collect(self) -> None:
        seen, size = time.monotonic(), 0
        while not self.cancelled() and size < MAX_CHARS and time.monotonic() - seen < self.LOST_S:
            automation = _Automation()
            try:
                now = automation.pdf(self.hwnd)
                if now and (now[0], now[2]) == (self.title, self.total):     # not another tab
                    ready = now[3]
                    seen = time.monotonic()
                    a = self.start + len(self.pages)
                    # the last page ready may be incomplete
                    b = ready + 1 if ready == self.total else ready
                    for page in range(a, min(b, a + 40)):
                        text = _page_text(_plain(now[4](page, page + 1)))
                        size += len(text)
                        with self._changed:
                            self.pages.append(text)
                            self._changed.notify_all()
                    if self.start + len(self.pages) > self.total:
                        break
            except OSError:                  # the browser is rebuilding its tree
                pass
            finally:
                automation.close()
            time.sleep(self.POLL_S)
        with self._changed:
            self.finished = True
            self._changed.notify_all()

    def _wait_page(self, page: int) -> bool:
        with self._changed:
            while len(self.pages) <= page - self.start and not self.finished and not self.cancelled():
                self._changed.wait(0.2)
        return len(self.pages) > page - self.start

    def locate(self, selected: str) -> tuple[int, int] | None:
        """(page, position) just after the selected words; the page displayed first, then its neighbours."""
        last = min(self.total, self.page + 1)
        self._wait_page(last)
        if not selected.strip():
            return (self.page, 0) if self._wait_page(self.page) else None
        for page in (self.page, last, self.start):
            if self._wait_page(page):
                end = _find_end(selected, self.pages[page - self.start])
                if end is not None:
                    return page, end
        return None

    def read_from(self, page: int, position: int):
        """The rest of the text, a few sentences at a time; a sentence that goes over the page is kept whole."""
        kept = ""
        while self._wait_page(page) and not self.cancelled():
            kept += self.pages[page - self.start][position:]
            position, page = 0, page + 1
            ends = [m.end() for m in re.finditer(r"[.!?…][»\"”’)]*\s", kept)]
            if ends:
                yield kept[:ends[-1]]
                kept = kept[ends[-1]:]
            if kept and not kept.endswith(("\n", "\x02", "\ufffe")):
                kept += "\n"
        if kept.strip() and not self.cancelled():
            yield kept


def _page_text(text: str) -> str:
    """Without the page number standing alone at the top or at the bottom."""
    text = re.sub(r"\A\s*(?:\d{1,4}|[ivxlc]{1,7})[ \t]*\n", "", text)
    return re.sub(r"\n[ \t]*(?:\d{1,4}|[ivxlc]{1,7})\s*\Z", "\n", text)


def _ask(hwnd: int | None, deadline: float):
    """The text, or what `_Automation.pdf` says of a PDF. A browser only prepares its text when first asked: try
    again for a moment."""
    window = hwnd or ctypes.windll.user32.GetForegroundWindow()
    while True:
        automation = _Automation()
        try:
            text = None
            element = automation.from_window(hwnd) if hwnd else automation.focused()
            pattern = automation.text_pattern(element)
            if pattern is not None:
                text = automation.after_selection(pattern)
            if text is None or automation.nested(element):
                pdf = automation.pdf(window)
                if pdf:
                    return window, pdf[:3]
        except OSError:                      # the application is rebuilding its content
            text = None
        finally:
            automation.close()
        if text is not None or time.monotonic() > deadline:
            return text
        time.sleep(0.25)


def text_after_selection(selected: str = "", cancelled=lambda: False, waiting=lambda: None, hwnd: int | None = None,
                         wait: float = WAIT_S):
    """(what follows the selection or the cursor, iterator of what comes later or None); None when the application
    does not give its text. `waiting()` is called when a PDF takes a moment."""
    answer: list = [None]

    def work():
        try:
            answer[0] = _ask(hwnd, time.monotonic() + wait * 0.6)
        except Exception:  # noqa: BLE001 — the selection alone is still read
            traceback.print_exc()

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(wait)
    if answer[0] is None:
        return None
    if isinstance(answer[0], str):
        return _plain(answer[0]), None
    waiting()
    pdf = _Pdf(*answer[0], cancelled)
    place = pdf.locate(selected)
    if place is None:
        return None
    more = pdf.read_from(*place)
    return next(more, ""), more
