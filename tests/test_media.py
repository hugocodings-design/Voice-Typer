"""The PC's other sounds while dictating: mute, or pause the music and play it again (media.py)."""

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
