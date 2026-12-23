"""The word being read, highlighted on the screen in the application that shows the text.

Windows UI Automation (see following.py) gives the place of any piece of text on the screen. A thread follows the
reader word by word and moves a small translucent window over the word; it lets clicks through, never takes the focus
and changes nothing in the application, except scrolling when the reading goes past the visible part.
Where the application does not say where its text stands, nothing is shown and the reading goes on as usual."""

import ctypes
import threading
import time
import traceback
from ctypes import wintypes

from voice_typer.following import _END, _START, _Automation
from voice_typer.media import _method, _release

CHUNK = 8000               # characters asked at a time
NEAR = 300                 # a word that is not where it should be is looked for this far
TICK_S, REFRESH_S = 0.03, 0.09
COLOR, OPACITY = (74, 222, 128), 105          # bright green, 0-255
_PTR = ctypes.POINTER(ctypes.c_void_p)


# ------------------------------------------------------------------------------------- text ↔ words
def _letters(text: str) -> tuple[str, list[int]]:
    """Letters and digits only, and where each one stands: spaces, hyphens and line ends differ between the text on
    the screen and the text read."""
    where = [i for i, c in enumerate(text) if c.isalnum()]
    return "".join(text[i] for i in where), where


def align(words: list[str], shown: str, start: int = 0) -> list[tuple[int, int] | None]:
    """Place of each word in the text shown, from `start` on; None for a word that is not there."""
    letters, where = _letters(shown)
    first = next((k for k, i in enumerate(where) if i >= start), len(where))
    sizes = [_letters(w)[0] for w in words]
    whole = "".join(sizes)
    if not whole:
        return [None] * len(words)
    at = letters.find(whole, first)
    if at >= 0 and (len(whole) >= 12 or at - first <= NEAR):
        places = []
        for size in sizes:
            places.append((where[at], where[at + len(size) - 1] + 1) if size else None)
            at += len(size)
        return places
    places = []                                   # something was left out (a page number, a link): one word at a time
    for size in sizes:
        k = first
        found = None
        while size and (k := letters.find(size, k, first + NEAR)) >= 0:
            a, b = where[k], where[k + len(size) - 1] + 1
            if (a == 0 or not shown[a - 1].isalnum()) and (b == len(shown) or not shown[b].isalnum()):
                found = (a, b)
                first = k + len(size)
                break
            k += 1
        places.append(found)
    return places


class _Page:
    """The text of the application, from the selection on; `place()` finds a word, `rects()` where it is."""

    def __init__(self, hwnd: int, selected: str, from_window: bool = False):
        self.hwnd, self.selected, self.from_window = hwnd, selected, from_window
        self.auto = _Automation()
        self.pattern = self.cursor = self.word = None
        self.text, self.at, self.search = "", 0, 0       # text from `_base` on; offset of the cursor; where to look
        try:
            self._anchor()
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        self.auto.close()

    # ---- UI Automation
    def _clone(self, rng):
        return self.auto._get(rng, 3)                                            # noqa: SLF001

    def _collapse(self, rng, end: int):
        """An empty range at one end of `rng`."""
        rng = self._clone(rng)
        self.auto._move(rng, _END if end == _START else _START, rng, end)        # noqa: SLF001
        return rng

    @staticmethod
    def _by(rng, end: int, count: int) -> None:
        moved = ctypes.c_int()
        _method(rng, 14, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_int))(
            end, 0, count, ctypes.byref(moved))                                  # MoveEndpointByUnit(character)

    def _release_but(self, *kept) -> None:
        """A long reading must not pile up COM objects."""
        keep = {id(p) for p in kept if p is not None} | {id(self.auto._uia)}     # noqa: SLF001
        held = self.auto._held                                                   # noqa: SLF001
        for p in [p for p in held if id(p) not in keep]:
            _release(p)
        held[:] = [p for p in held if id(p) in keep]

    def _anchor(self) -> None:
        auto = self.auto
        element = auto.from_window(self.hwnd) if self.from_window else auto.focused()
        wanted = _letters(self.selected)[0]
        pattern = auto.text_pattern(element)
        if pattern is not None:
            found = auto._get(pattern, 5)                                        # noqa: SLF001 — GetSelection
            count = ctypes.c_int()
            if found is not None:
                _method(found, 3, ctypes.POINTER(ctypes.c_int))(ctypes.byref(count))
            if count.value:
                chosen = auto._get(found, 4, (ctypes.c_int, 0))                  # noqa: SLF001
                given = _letters(auto.text(chosen, 400))[0]
                if (given and wanted.startswith(given[:40])) or (not wanted and not auto.nested(element)):
                    self._start(pattern, self._collapse(chosen, _START), 0)
                    return
        pdf = auto.pdf(self.hwnd)
        if pdf and pdf[3]:
            page, total, ready, part, pattern = pdf[1], pdf[2], pdf[3], pdf[5], pdf[6]
            for n in (page, page + 1, page - 1):
                if not 1 <= n <= min(total, ready):
                    continue
                rng = part(n, n + 1)
                letters, where = _letters(auto.text(rng, CHUNK))
                k = letters.find(wanted[:160])
                if k >= 0 and where:
                    self._start(pattern, self._collapse(rng, _START), where[k])
                    return
        raise LookupError("no place")

    def _start(self, pattern, cursor, search: int) -> None:
        self.pattern, self.cursor = pattern, cursor
        self._load()
        self.search = search
        self._release_but(pattern, cursor)

    def _load(self) -> None:
        rest = self.auto._get(self.pattern, 7)                                   # noqa: SLF001 — DocumentRange
        self.auto._move(rest, _START, self.cursor, _START)                       # noqa: SLF001
        self.text, self.at, self.search = self.auto.text(rest, CHUNK), 0, 0

    # ---- words
    def sentence(self, words: list[str]) -> list[tuple[int, int] | None]:
        places = align(words, self.text, self.search)
        if None in places and any(_letters(w)[0] and p is None for w, p in zip(words, places)) or \
                len(self.text) - self.search < 600:
            if self.search > self.at:                    # nothing located yet: keep what the anchor said
                return places
            self._load()
            places = align(words, self.text, 0)
        return places

    def place(self, a: int, b: int) -> bool:
        """Moves to the characters a … b of the text."""
        wanted = _letters(self.text[a:b])[0]
        between, inside = self.text[self.at:a], self.text[a:b]
        self.word = None
        if a >= self.at:
            for one in (len, lambda s: len(s.replace("\r\n", "\n")), lambda s: len(s.replace("\r\n", ""))):
                rng = self._clone(self.cursor)
                self._by(rng, _START, one(between))
                self.auto._move(rng, _END, rng, _START)                          # noqa: SLF001
                self._by(rng, _END, one(inside))
                if _letters(self.auto.text(rng, 200))[0] == wanted:
                    self.word = rng
                    break
            else:
                self.word = self._find(inside, len(between) + len(inside) + 50)
        if self.word is None:
            return False
        self.cursor, self.at, self.search = self._collapse(self.word, _END), b, b
        self._release_but(self.pattern, self.cursor, self.word)
        return True

    def _find(self, literal: str, reach: int):
        zone = self._clone(self.cursor)
        self._by(zone, _END, reach)
        oleaut = ctypes.windll.oleaut32
        oleaut.SysAllocString.restype = ctypes.c_void_p
        bstr = ctypes.c_void_p(oleaut.SysAllocString(ctypes.c_wchar_p(literal)))
        try:
            return self.auto._get(zone, 8, (ctypes.c_void_p, bstr), (ctypes.c_int, 0), (ctypes.c_int, 0))  # noqa: SLF001
        finally:
            oleaut.SysFreeString(bstr)

    def rects(self) -> list[tuple[int, int, int, int]]:
        """(x, y, width, height) of the word on the screen, one per line; nothing when it is not visible."""
        if self.word is None:
            return []
        array = ctypes.c_void_p()
        _method(self.word, 10, _PTR)(ctypes.byref(array))                        # GetBoundingRectangles
        if not array:
            return []
        oleaut = ctypes.windll.oleaut32
        low, high, data = ctypes.c_long(), ctypes.c_long(), ctypes.c_void_p()
        try:
            oleaut.SafeArrayGetLBound(array, 1, ctypes.byref(low))
            oleaut.SafeArrayGetUBound(array, 1, ctypes.byref(high))
            count = high.value - low.value + 1
            if count < 4 or oleaut.SafeArrayAccessData(array, ctypes.byref(data)):
                return []
            values = list((ctypes.c_double * count).from_address(data.value))
            oleaut.SafeArrayUnaccessData(array)
        finally:
            oleaut.SafeArrayDestroy(array)
        boxes = [tuple(round(v) for v in values[i:i + 4]) for i in range(0, count - 3, 4)]
        return [b for b in boxes if b[2] > 1 and b[3] > 1]

    def scroll(self) -> None:
        _method(self.word, 19, ctypes.c_int)(1)                                  # ScrollIntoView(top)


# ------------------------------------------------------------------------------------- the highlight
class _Marker:
    """Translucent rounded rectangles. Plain Win32 windows owned by the tracing thread: exact pixels on a zoomed
    screen (125 %…), and no wait for the main window."""

    STYLE = 0x00080000 | 0x20 | 0x80 | 0x08000000 | 0x8   # layered, click-through, tool window, no activate, topmost

    def __init__(self):
        self.user, self.gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        u, g = self.user, self.gdi
        self._dpi = None
        try:
            u.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
            self._dpi = u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))      # per monitor, v2
        except AttributeError:                                                   # old Windows
            pass
        u.CreateWindowExW.restype = wintypes.HWND
        u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[ctypes.c_int] * 4,
                                      *[ctypes.c_void_p] * 4]
        u.WindowFromPoint.restype = u.GetAncestor.restype = wintypes.HWND
        u.WindowFromPoint.argtypes = [wintypes.POINT]
        u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        u.GetDC.restype = g.CreateCompatibleDC.restype = g.CreateDIBSection.restype = g.SelectObject.restype = ctypes.c_void_p
        for f, n in ((u.GetDC, 1), (u.ReleaseDC, 2), (g.CreateCompatibleDC, 1), (g.SelectObject, 2), (g.DeleteObject, 1),
                     (g.DeleteDC, 1)):
            f.argtypes = [ctypes.c_void_p] * n
        g.CreateDIBSection.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT, _PTR, ctypes.c_void_p, wintypes.DWORD]
        u.UpdateLayeredWindow.argtypes = [ctypes.c_void_p] * 7 + [ctypes.c_void_p, wintypes.DWORD]
        u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.DestroyWindow.argtypes = [wintypes.HWND]
        self.windows: list[int] = []
        self.shown: list[tuple] = []

    def visible(self, boxes, hwnd: int) -> list[tuple]:
        """The boxes that nothing covers: another window in front of the text must not be highlighted."""
        seen = []
        for x, y, w, h in boxes:
            under = self.user.WindowFromPoint(wintypes.POINT(x + w // 2, y + h // 2))
            if under and self.user.GetAncestor(under, 2) == hwnd:
                seen.append((x, y, w, h))
        return seen

    def show(self, boxes) -> None:
        boxes = [(x - 2, y - 1, w + 4, h + 2) for x, y, w, h in boxes[:3]]
        if boxes == self.shown:
            return
        while len(self.windows) < len(boxes):
            self.windows.append(self.user.CreateWindowExW(self.STYLE, "STATIC", "Voice Typer", 0x80000000, 0, 0, 1, 1,
                                                          None, None, None, None))
        for i, hwnd in enumerate(self.windows):
            if i < len(boxes):
                self._draw(hwnd, *boxes[i])
            elif i < len(self.shown):
                self.user.ShowWindow(hwnd, 0)
        self.shown = boxes

    def _draw(self, hwnd: int, x: int, y: int, w: int, h: int) -> None:
        u, g = self.user, self.gdi
        header = (ctypes.c_uint32 * 11)(40, w, ctypes.c_uint32(-h).value, 1 | 32 << 16)
        screen = u.GetDC(None)
        memory = g.CreateCompatibleDC(screen)
        bits = ctypes.c_void_p()
        bitmap = g.CreateDIBSection(memory, header, 0, ctypes.byref(bits), None, 0)
        try:
            if not bitmap:
                return
            old = g.SelectObject(memory, bitmap)
            data = _pixels(w, h)
            ctypes.memmove(bits, data, len(data))
            u.UpdateLayeredWindow(hwnd, screen, ctypes.byref(wintypes.POINT(x, y)), ctypes.byref(wintypes.SIZE(w, h)),
                                  memory, ctypes.byref(wintypes.POINT(0, 0)), None,
                                  ctypes.byref(ctypes.c_uint32(0xFF << 16 | 1 << 24)), 2)
            g.SelectObject(memory, old)
            u.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x1 | 0x2 | 0x10 | 0x40)        # on top, shown, not activated
        finally:
            g.DeleteObject(bitmap)
            g.DeleteDC(memory)
            u.ReleaseDC(None, screen)

    def pump(self) -> None:
        msg = wintypes.MSG()
        while self.user.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            self.user.DispatchMessageW(ctypes.byref(msg))

    def close(self) -> None:
        for hwnd in self.windows:
            self.user.DestroyWindow(hwnd)
        self.windows, self.shown = [], []


def _pixels(w: int, h: int) -> bytes:
    """Rounded rectangle, BGRA with the colour already multiplied by the opacity."""
    from PIL import Image, ImageDraw

    mask = Image.new("L", (w * 4, h * 4), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * 4 - 1, h * 4 - 1), radius=min(4, h // 3) * 4, fill=OPACITY)
    mask = mask.resize((w, h), Image.LANCZOS)
    r, g, b = (mask.point(lambda a, c=c: a * c // 255) for c in COLOR)
    return Image.merge("RGBA", (b, g, r, mask)).tobytes()


def _tab(hwnd: int) -> str:
    """The title of a browser window, that is its tab in front; "" for the other applications (« Enregistré »…).
    Without the digits: « (3) Inbox » is the same tab."""
    user = ctypes.windll.user32
    text = ctypes.create_unicode_buffer(300)
    user.GetClassNameW(wintypes.HWND(hwnd), text, 300)
    if text.value not in ("Chrome_WidgetWin_1", "MozillaWindowClass"):
        return ""
    user.GetWindowTextW(wintypes.HWND(hwnd), text, 300)
    return "".join(c for c in text.value if c.isalpha())


# ------------------------------------------------------------------------------------- following the reader
class Tracer:
    """Follows one reading, in its own thread, until `over()`."""

    def __init__(self, reader, selected: str, over, hwnd: int | None = None, page=_Page, marker=_Marker):
        self.reader, self.selected, self.over = reader, selected, over
        self.from_window = hwnd is not None
        self.hwnd = hwnd or ctypes.windll.user32.GetForegroundWindow()
        self._page, self._marker = page, marker
        self._title = _tab(self.hwnd)
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        marker = page = None
        try:
            marker = self._marker()
            page = self._open()
            if page is not None:
                self._follow(page, marker)
        except Exception:  # noqa: BLE001 — the reading itself goes on
            traceback.print_exc()
        finally:
            if marker is not None:
                marker.close()
            if page is not None:
                page.close()

    def _open(self):
        """A browser prepares its text once asked: try until the reading is over."""
        while not self.over():
            try:
                return self._page(self.hwnd, self.selected, self.from_window)
            except (OSError, LookupError):
                time.sleep(0.3)
        return None

    def _follow(self, page, marker) -> None:
        number, places, current = None, [], None
        was_visible, checked, scrolled = False, 0.0, 0.0
        while not self.over():
            marker.pump()
            now = self.reader.now()
            if now is None:
                time.sleep(TICK_S)
                continue
            try:
                piece, words, index = now
                if piece != number:
                    places, number, current = page.sentence(words), piece, None
                fresh = index != current
                if fresh:
                    current = index
                    # a word that is not found leaves the highlight where it was
                    fresh = places[index] is not None and page.place(*places[index])
                if fresh or time.monotonic() - checked > REFRESH_S:         # the page may have been scrolled
                    boxes = page.rects() if _tab(self.hwnd) == self._title else []     # hidden behind another tab
                    if fresh and not boxes and was_visible and time.monotonic() - scrolled > 0.4:
                        page.scroll()                    # read past the bottom: the text follows
                        scrolled = time.monotonic()
                        time.sleep(0.05)
                        boxes = page.rects()
                    checked = time.monotonic()
                    marker.show(marker.visible(boxes, self.hwnd))
                    # the application may take a moment to scroll; otherwise the user looks elsewhere: leave them
                    was_visible = bool(boxes) or checked - scrolled < 0.6
            except OSError:                              # the application is rebuilding its content
                marker.show([])
            time.sleep(TICK_S)
