"""The text that follows the selection in the focused application (reading aloud « en continu »).

Asked through Windows UI Automation, the interface screen readers use: nothing is typed, selected or scrolled in the
application. Works where the application offers its text (browsers, Word, Outlook, most text boxes…); elsewhere
`text_after_selection` returns None and only the selection is read. ctypes COM like media.py: no extra package."""

import ctypes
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
_PTR = ctypes.POINTER(ctypes.c_void_p)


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
        _method(rest, 15, ctypes.c_int, ctypes.c_void_p, ctypes.c_int)(_START, selection, _END)
        text = ctypes.c_void_p()                                             # MoveEndpointByRange, then GetText
        _method(rest, 12, ctypes.c_int, _PTR)(MAX_CHARS, ctypes.byref(text))
        if not text:
            return ""
        try:
            return ctypes.wstring_at(text)
        finally:
            ctypes.windll.oleaut32.SysFreeString(text)


def _ask(hwnd: int | None, deadline: float) -> str | None:
    """A browser only prepares its text when first asked: try again for a moment."""
    while True:
        automation = _Automation()
        try:
            element = automation.from_window(hwnd) if hwnd else automation.focused()
            pattern = automation.text_pattern(element)
            text = automation.after_selection(pattern) if pattern is not None else None
        finally:
            automation.close()
        if text is not None or time.monotonic() > deadline:
            return text
        time.sleep(0.25)


def text_after_selection(hwnd: int | None = None, wait: float = WAIT_S) -> str | None:
    """Everything after the selection (or the cursor); None when the application does not give its text."""
    answer: list = [None]

    def work():
        try:
            answer[0] = _ask(hwnd, time.monotonic() + wait * 0.6)
        except Exception:  # noqa: BLE001 — the selection alone is still read
            traceback.print_exc()

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(wait)
    text = answer[0]
    return None if text is None else text.replace("\r\n", "\n").replace("\r", "\n").replace("\x0b", "\n").replace(
        "\ufffc", " ")
