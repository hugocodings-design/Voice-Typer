"""The spell checker built into Windows (the one that underlines words in many applications), through COM like media.py.

Used by the correction shortcut to find words that no dictionary knows and to refuse a « correction » that would write
one. Nothing leaves the PC and nothing is added to the Windows dictionary. A language not installed in Windows simply
gives None."""

import ctypes

from voice_typer.media import _guid, _method, _release

_CLSID, _IID = "7AB36653-1796-484B-BDFA-E74F1DB7C1DC", "8E018A9D-2415-4677-BF08-794EA61F94BB"
_TAGS = {"fr": ("fr-CA", "fr-FR"), "en": ("en-CA", "en-US", "en-GB")}
_PTR = ctypes.POINTER(ctypes.c_void_p)


def _wide(pointer) -> str:
    text = ctypes.wstring_at(pointer)
    ctypes.windll.ole32.CoTaskMemFree(pointer)
    return text


class Speller:
    """One language; used in the thread that created it. `close()` when done."""

    def __init__(self, lang: str):
        self._held = []
        try:
            ctypes.oledll.ole32.CoInitializeEx(None, 0)
        except OSError:
            pass
        factory = ctypes.c_void_p()
        ctypes.oledll.ole32.CoCreateInstance(ctypes.byref(_guid(_CLSID)), None, 1, ctypes.byref(_guid(_IID)),
                                             ctypes.byref(factory))
        self._held.append(factory)
        self._checker = None
        for tag in _TAGS[lang]:
            known = ctypes.c_int()
            _method(factory, 4, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_int))(tag, ctypes.byref(known))   # IsSupported
            if known.value:
                checker = ctypes.c_void_p()
                _method(factory, 5, ctypes.c_wchar_p, _PTR)(tag, ctypes.byref(checker))                     # CreateSpellChecker
                self._checker = checker
                self._held.append(checker)
                return
        self.close()
        raise LookupError(f"Windows has no {lang} spell checker")

    def close(self) -> None:
        while self._held:
            _release(self._held.pop())

    def errors(self, text: str) -> list[tuple[int, int]]:
        """[(start, end)] of the words that are not in the dictionary. Offsets are Python's (emoji count for one)."""
        if not text.strip():
            return []
        found, spots = ctypes.c_void_p(), []
        _method(self._checker, 4, ctypes.c_wchar_p, _PTR)(text, ctypes.byref(found))                        # Check
        if not found:
            return []
        units = [0]                                            # UTF-16 position of each character
        for c in text:
            units.append(units[-1] + (2 if ord(c) > 0xFFFF else 1))
        place = {u: i for i, u in enumerate(units)}
        try:
            while True:
                error = ctypes.c_void_p()
                _method(found, 3, _PTR)(ctypes.byref(error))                                                # Next
                if not error:
                    return spots
                start, length = ctypes.c_ulong(), ctypes.c_ulong()
                try:
                    _method(error, 3, ctypes.POINTER(ctypes.c_ulong))(ctypes.byref(start))
                    _method(error, 4, ctypes.POINTER(ctypes.c_ulong))(ctypes.byref(length))
                finally:
                    _release(error)
                a, b = place.get(start.value), place.get(start.value + length.value)
                if a is not None and b is not None:
                    spots.append((a, b))
        finally:
            _release(found)

    def knows(self, word: str) -> bool:
        return not self.errors(word)

    def suggest(self, word: str, limit: int = 3) -> list[str]:
        found, words = ctypes.c_void_p(), []
        _method(self._checker, 5, ctypes.c_wchar_p, _PTR)(word, ctypes.byref(found))                        # Suggest
        if not found:
            return []
        try:
            while len(words) < limit:
                item, got = ctypes.c_void_p(), ctypes.c_ulong()
                _method(found, 3, ctypes.c_ulong, _PTR, ctypes.POINTER(ctypes.c_ulong))(1, ctypes.byref(item),
                                                                                        ctypes.byref(got))  # IEnumString::Next
                if not item:
                    break
                words.append(_wide(item))
        finally:
            _release(found)
        return words


def speller(lang: str) -> Speller | None:
    try:
        return Speller(lang)
    except (OSError, LookupError, KeyError):
        return None
