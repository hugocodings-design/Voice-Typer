"""The PC's other sounds while dictating: mute, or pause the music and play it again (media.py)."""

import os

from voice_typer import media


class FakeAudio:
    def __init__(self, muted=False, peak=0.0):
        self.muted, self.level, self.keys = muted, peak, 0

    def get_mute(self):
        return self.muted

    def set_mute(self, on):
        self.muted = on

    def peak(self):
        return self.level

    def play_pause_key(self):
        self.keys += 1


def test_mute_then_sound_back():
    audio = FakeAudio()
    q = media.Quiet("mute", audio=audio, delay=0)
    q.begin()
    assert audio.muted
    q.end()
    assert not audio.muted
    q.end()                                    # twice is harmless
    assert not audio.muted


def test_already_muted_pc_stays_muted():
    audio = FakeAudio(muted=True)
    q = media.Quiet("mute", audio=audio, delay=0)
    q.begin()
    q.end()
    assert audio.muted                         # we didn't mute it, we don't unmute it


def test_a_very_short_dictation_never_mutes():
    audio = FakeAudio()
    q = media.Quiet("mute", audio=audio, delay=5)
    q.end()                                    # ended before the start sound finished
    q.begin()                                  # (the begin thread wakes up late)
    assert not audio.muted


def test_music_paused_then_played_again():
    audio = FakeAudio(peak=0.3)
    q = media.Quiet("pause", audio=audio)
    q.begin()
    assert audio.keys == 1
    q.end()
    assert audio.keys == 2


def test_nothing_playing_no_key_sent():
    """The play/pause key would START the music if nothing was playing."""
    audio = FakeAudio(peak=0.0)
    q = media.Quiet("pause", audio=audio)
    q.begin()
    q.end()
    assert audio.keys == 0


def test_off_and_errors_never_break_dictation():
    audio = FakeAudio(peak=0.5)
    media.Quiet("off", audio=audio).begin()
    assert audio.keys == 0 and not audio.muted

    class Broken(FakeAudio):
        def get_mute(self):
            raise OSError("no audio device")

    q = media.Quiet("mute", audio=Broken(), delay=0)
    q.begin()
    q.end()


def test_setting_is_saved_and_travels():
    from voice_typer.config import Config
    from voice_typer.transfer import PORTABLE

    assert Config().dictation_audio == "off" and "dictation_audio" in PORTABLE


def test_windows_core_audio_calls_do_not_crash():
    """On Windows: either an answer, or a clean OSError (CI machines often have no sound card)."""
    import sys

    import pytest

    if sys.platform != "win32":
        pytest.skip("Windows only")
    audio = media.WindowsAudio()
    for call in (audio.get_mute, audio.peak):
        try:
            call()
        except OSError:
            pass
    try:
        audio.unmute(audio.mute_others(os.getpid()))
    except OSError:
        pass



class SessionAudio(FakeAudio):
    """Per-program mute (0.20.11): Voice Typer's own sounds stay audible."""

    def __init__(self, programs):
        super().__init__()
        self.programs = dict(programs)          # pid → muted?

    def mute_others(self, own_pid):
        done = [pid for pid, muted in self.programs.items() if pid != own_pid and not muted]
        for pid in done:
            self.programs[pid] = True
        return done

    def unmute(self, sessions):
        for pid in sessions:
            self.programs[pid] = False


def test_other_programs_muted_voice_typer_still_heard():
    own = os.getpid()
    audio = SessionAudio({own: False, 111: False, 222: True})   # 222 (already muted by the user)
    q = media.Quiet("mute", audio=audio, delay=0)
    q.begin()
    assert audio.programs == {own: False, 111: True, 222: True}  # our start sound is not muted
    assert not audio.muted                                       # the speakers stay on
    q.end()
    assert audio.programs == {own: False, 111: False, 222: True} # only what we muted comes back


def test_dictation_ended_while_muting_puts_the_sound_back():
    audio = SessionAudio({111: False})
    q = media.Quiet("mute", audio=audio, delay=0)
    q._ended.set()                     # end() came first (very short dictation)
    q.begin()
    assert audio.programs == {111: False}
