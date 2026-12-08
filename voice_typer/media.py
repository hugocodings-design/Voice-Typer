"""What the PC's other sounds do while you dictate (Réglages → Sortie, « Pendant la dictée »).

- "off"   : nothing (default).
- "mute"  : the speakers are muted for the dictation and unmuted at the end — only if they were not muted before.
            The start sound plays first (muting waits a quarter second), the end sound after unmuting.
- "pause" : if something is playing (music, video…), the media "play/pause" key pauses it, and the same key
            resumes it at the end. Nothing playing → no key sent (it would START the music).

Windows Core Audio (IAudioEndpointVolume / IAudioMeterInformation) through ctypes: no extra package. The
microphone is not affected (only the output device). The mute is undone at exit if a dictation was cut short.
"""

import atexit
import ctypes
import sys
import threading

MODES = ("off", "mute", "pause")
PLAYING_PEAK = 0.01          # output level above which "something is playing"
MUTE_DELAY_S = 0.25          # let the start sound play before muting
VK_MEDIA_PLAY_PAUSE = 0xB3


# ---- Windows Core Audio (default output device) -----------------------------------------------------------
class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8)]


def _guid(text: str) -> _GUID:
    g = _GUID()
    ctypes.oledll.ole32.CLSIDFromString(ctypes.c_wchar_p("{" + text + "}"), ctypes.byref(g))
    return g


def _method(ptr, index: int, *argtypes):
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)(vtbl[index])
    return lambda *args: fn(ptr, *args)


def _release(ptr) -> None:
    if ptr:
        vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])(ptr)


class WindowsAudio:
    """Mute state and current level of the default output device."""

    CLSID_ENUM = "BCDE0395-E52F-467C-8E3D-C4579291692E"
    IID_ENUM = "A95664D2-9614-4F35-A746-DE8DB63617E6"
    IID_VOLUME = "5CDF2C82-841E-4546-9722-0CF74078229A"
    IID_METER = "C02216F6-8C67-4B5B-9D00-D008E73E0064"

    def _activate(self, iid: str):
        ole32 = ctypes.oledll.ole32
        try:
            ole32.CoInitializeEx(None, 0)          # COINIT_MULTITHREADED; fine if already initialised
        except OSError:
            pass
        enum, device, iface = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        ole32.CoCreateInstance(ctypes.byref(_guid(self.CLSID_ENUM)), None, 0x17,   # CLSCTX_ALL
                               ctypes.byref(_guid(self.IID_ENUM)), ctypes.byref(enum))
        try:
            _method(enum, 4, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(
                0, 1, ctypes.byref(device))        # eRender, eMultimedia
            _method(device, 3, ctypes.POINTER(_GUID), ctypes.c_uint32, ctypes.c_void_p,
                    ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(_guid(iid)), 0x17, None, ctypes.byref(iface))
        finally:
            _release(device)
            _release(enum)
        return iface

    def get_mute(self) -> bool:
        vol = self._activate(self.IID_VOLUME)
        try:
            value = ctypes.c_int()
            _method(vol, 15, ctypes.POINTER(ctypes.c_int))(ctypes.byref(value))
            return bool(value.value)
        finally:
            _release(vol)

    def set_mute(self, on: bool) -> None:
        vol = self._activate(self.IID_VOLUME)
        try:
            _method(vol, 14, ctypes.c_int, ctypes.c_void_p)(1 if on else 0, None)
        finally:
            _release(vol)

    def peak(self) -> float:
        meter = self._activate(self.IID_METER)
        try:
            value = ctypes.c_float()
            _method(meter, 3, ctypes.POINTER(ctypes.c_float))(ctypes.byref(value))
            return float(value.value)
        finally:
            _release(meter)

    def play_pause_key(self) -> None:
        user32 = ctypes.windll.user32
        user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, 1, 0)          # KEYEVENTF_EXTENDEDKEY
        user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, 1 | 2, 0)      # + KEYEVENTF_KEYUP


# ---- what one dictation does --------------------------------------------------------------------------------
class Quiet:
    """begin() when the dictation starts, end() when it stops or is cancelled (safe to call twice)."""

    def __init__(self, mode: str, audio=None, delay: float = MUTE_DELAY_S, log=None):
        self.mode = mode if mode in MODES else "off"
        self.audio = audio if audio is not None else (WindowsAudio() if sys.platform == "win32" else None)
        self.delay = delay
        self.log = log or (lambda msg: None)
        self._muted = False          # we muted it: we unmute it
        self._paused = False         # we paused it: we resume it
        self._ended = threading.Event()

    def begin(self) -> None:
        if self.mode == "off" or self.audio is None:
            return
        try:
            if self.mode == "pause":
                if self.audio.peak() > PLAYING_PEAK:
                    self.audio.play_pause_key()
                    self._paused = True
            elif self.mode == "mute" and not self.audio.get_mute():
                if self.delay > 0 and self._ended.wait(self.delay):
                    return               # the dictation already ended
                self.audio.set_mute(True)
                self._muted = True
                _ACTIVE.add(self)
        except OSError as exc:
            self.log(f"Son pendant la dictée : {exc}")

    def end(self) -> None:
        self._ended.set()
        try:
            if self._muted:
                self.audio.set_mute(False)
            if self._paused:
                self.audio.play_pause_key()
        except OSError as exc:
            self.log(f"Son pendant la dictée : {exc}")
        finally:
            self._muted = self._paused = False
            _ACTIVE.discard(self)


_ACTIVE: set = set()


@atexit.register
def _restore_on_exit() -> None:   # never leave the PC muted because the app closed mid-dictation
    for quiet in list(_ACTIVE):
        quiet.end()

