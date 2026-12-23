"""Reads a text aloud, sentence by sentence: the first one plays while the next ones are being prepared.

`Reader.speak()` returns at once; `stop()` cuts the sound within a few hundredths of a second. The text is only kept
in memory while it is read: never written to the history, the log or a file."""

import queue
import re
import threading
import time
import traceback

import numpy as np

from voice_typer import pacing, voices

MAX_CHARS = 240        # one piece of speech: short enough to start (and stop) quickly
AHEAD = 3              # pieces prepared in advance
BLOCK_S = 0.05         # sound is sent in small blocks so that stop() is immediate
IDLE_S = 300           # the voice leaves the memory after 5 minutes without reading
PAUSE_S, PARAGRAPH_S = 0.12, 0.40

_URL = re.compile(r"(?:https?://|www\.)([^\s/<>()\"]+)[^\s<>()\"]*", re.I)
_ABBREVIATION = re.compile(r"(?:^|[\s(])(?:M|MM|Mr|Mrs|Ms|Mme|Mlle|Dr|Me|St|Ste|No|no|ex|etc|p|vs|e\.g|i\.e|[A-Z])\.$")


def clean(text: str) -> str:
    """What is worth hearing: a link becomes its site name, bullets and formatting signs are dropped, and lines cut
    by the page width (PDF, e-mails) are joined."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00ad", "").replace("\ufeff", "")
    # words cut at the end of a line: « ex-press » (PDFs mark the cut with a control character)
    text = re.sub(r"[\x02\ufffe]\n?", "", text)
    text = re.sub(r"(?<=[^\W\d_])-\n[ \t]*(?=[a-zà-ÿ])", "", text)
    text = _URL.sub(lambda m: re.sub(r"^www\.", "", m.group(1), flags=re.I).rstrip(".,;:!?"), text)
    out: list[str] = []
    joinable = long = False      # may the next line continue this one?
    for raw in text.split("\n"):
        line = re.sub(r"^\s*(?:[-*•▪◦‣–—>#]+\s+)", "", raw)
        bullet = line != raw and bool(raw.strip())
        line = re.sub(r"[*_`~|#<>\\]{1,}", " ", line)
        line = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200b-\u200f]", "", line)
        line = re.sub(r"\s+", " ", line).strip()
        if not line:
            joinable = False
            continue
        if joinable and not bullet and (line[0].islower() or long):
            out[-1] += " " + line
        else:
            out.append(line)
        joinable = out[-1][-1] not in ".!?:;…"
        long = len(line) >= 45          # a full line without a full stop goes on, even before a capital letter
    return "\n".join(out)


def _sentences(paragraph: str) -> list[str]:
    parts: list[str] = []
    for piece in re.split(r"(?<=[.!?…])[»\"”)]*\s+(?=[^\s.!?…»])", paragraph):
        if parts and _ABBREVIATION.search(parts[-1]):
            parts[-1] += " " + piece       # « M. Tremblay » is not two sentences
        else:
            parts.append(piece)
    return parts


def split(text: str) -> list[tuple[str, bool]]:
    """[(piece to say, last piece of its paragraph)]: a sentence each, long ones cut at a comma or a space."""
    pieces: list[tuple[str, bool]] = []
    for paragraph in clean(text).split("\n"):
        found: list[str] = []
        for sentence in _sentences(paragraph):
            while len(sentence) > MAX_CHARS:
                head = sentence[:MAX_CHARS]
                cut = max(head.rfind(c) for c in (", ", "; ", ": ", " – ", " — "))
                cut = cut + 1 if cut > MAX_CHARS // 3 else head.rfind(" ")
                cut = cut if cut > 0 else MAX_CHARS
                found.append(sentence[:cut].strip())
                sentence = sentence[cut:].strip()
            found.append(sentence)
        found = [f for f in found if re.search(r"\w", f)]
        pieces += [(f, i == len(found) - 1) for i, f in enumerate(found)]
    return pieces


class _Job:
    def __init__(self):
        self.stop = threading.Event()
        self.finished = threading.Event()


class Reader:
    def __init__(self, emit, create_engine=voices.create_engine, open_stream=None):
        self.emit = emit                    # emit(kind, payload): "reading_loading" | "reading" | "reading_done" | "read_error"
        self.level = 0.0                    # loudness of what is being played (the wave on screen)
        self._create = create_engine
        self._open = open_stream or _open_output
        self._lock = threading.Lock()
        self._job: _Job | None = None
        self._engine = None                 # (key, engine)
        self._engine_lock = threading.Lock()
        self._timer: threading.Timer | None = None
        self._playing = None                # (number of the piece, its words, when each one is said) → now()

    @property
    def active(self) -> bool:
        return self._job is not None

    def now(self) -> tuple[int, list[str], int] | None:
        """(number of the piece being read, its words, which one is being said) — for the highlight."""
        playing = self._playing
        if playing is None:
            return None
        number, words, starts = playing
        index = int(np.searchsorted(starts, time.monotonic(), side="right")) - 1
        return number, words, max(0, index)

    def speak(self, text: str, voice: voices.Voice, speed: float = 1.0, more=None) -> bool:
        """False when there is nothing to say. `more`: iterator of texts that come later (the next pages)."""
        pieces = split(text)
        if not pieces:
            return False
        self.stop()
        job = _Job()
        with self._lock:
            self._job = job
        threading.Thread(target=self._run, args=(job, self._chain(pieces, more), voice, speed), daemon=True).start()
        return True

    @staticmethod
    def _chain(pieces, more):
        yield from pieces
        for text in more or ():
            yield from split(text)

    def stop(self, wait: float = 1.0) -> bool:
        """Silence now. True if something was being read."""
        with self._lock:
            job = self._job
        if job is None:
            return False
        job.stop.set()
        job.finished.wait(wait)             # the sound output is closed (a dictation may start)
        return True

    # ------------------------------------------------------------------ worker threads
    def _run(self, job: _Job, pieces, voice, speed) -> None:
        ready: queue.Queue = queue.Queue(maxsize=AHEAD)
        threading.Thread(target=self._prepare, args=(job, pieces, voice, speed, ready), daemon=True).start()
        stream = None
        error = None
        number = 0
        try:
            while not job.stop.is_set():
                try:
                    item = ready.get(timeout=0.05)
                except queue.Empty:
                    continue
                if item is None:
                    break
                if isinstance(item, Exception):
                    raise item
                samples, rate, last, words = item
                number += 1
                if stream is None:
                    stream = self._open(rate)
                    self.emit("reading", voice.language)
                pause = np.zeros(int(rate * (PARAGRAPH_S if last else PAUSE_S)), dtype=np.float32)
                # what is written now is heard once the sound card has played what it already holds
                heard = time.monotonic() + getattr(stream, "delay", 0.0)
                if words:
                    self._playing = number, [w for w, _ in words], np.array([heard + t for _, t in words])
                self._play(job, stream, np.concatenate([samples, pause]), rate)
        except Exception as exc:  # noqa: BLE001 — said on screen, never a crash
            traceback.print_exc()
            error = f"{type(exc).__name__}: {exc}"
        finally:
            stopped = job.stop.is_set()
            job.stop.set()                  # the preparing thread stops too
            self.level = 0.0
            self._playing = None
            if stream is not None:
                try:
                    stream.close(stopped)
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
            with self._lock:
                if self._job is job:
                    self._job = None
            job.finished.set()
            self._free_later()
            if error:
                self.emit("read_error", error)
            self.emit("reading_done", None)

    def _play(self, job: _Job, stream, samples, rate: int) -> None:
        step = max(1, int(rate * BLOCK_S))
        for i in range(0, len(samples), step):
            if job.stop.is_set():
                return
            block = samples[i:i + step]
            self.level = float(np.sqrt(np.mean(block * block)))
            stream.write(block)

    def _prepare(self, job: _Job, pieces, voice, speed, ready: queue.Queue) -> None:
        def put(item) -> None:
            while not job.stop.is_set():
                try:
                    ready.put(item, timeout=0.05)
                    return
                except queue.Full:
                    pass

        try:
            with self._engine_lock:
                engine = self._load(voice)
                for text, last in pieces:
                    if job.stop.is_set():
                        return
                    audio = engine.generate(text, sid=voice.sid, speed=speed)
                    samples = np.clip(np.asarray(audio.samples, dtype=np.float32), -1.0, 1.0)
                    if samples.size:
                        put((samples, audio.sample_rate, last,
                             pacing.word_times(text, samples, audio.sample_rate, voice.language)))
            put(None)
        except Exception as exc:  # noqa: BLE001
            put(exc)

    def _load(self, voice):
        key = (voice.pack_id, voice.language, voice.british)   # the speakers of a model share it
        if self._engine is None or self._engine[0] != key:
            self.emit("reading_loading", voice.name)
            self._engine = None
            self._engine = (key, self._create(voice))
        return self._engine[1]

    def _free_later(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(IDLE_S, self._free)
            self._timer.daemon = True
            self._timer.start()

    def _free(self) -> None:
        if not self.active and self._engine_lock.acquire(blocking=False):
            try:
                self._engine = None
            finally:
                self._engine_lock.release()


class _Output:
    """The Windows default speakers, through PortAudio like the microphone."""

    def __init__(self, rate: int):
        import sounddevice as sd

        from voice_typer import recorder

        self._recorder = recorder
        recorder.stream_opened()            # the devices are not re-scanned while a sound plays
        try:
            self._stream = sd.OutputStream(samplerate=rate, channels=1, dtype="float32")
            self._stream.start()
            self.delay = float(self._stream.latency)
        except Exception:
            recorder.stream_closed()
            raise

    def write(self, block) -> None:
        self._stream.write(block.reshape(-1, 1))

    def close(self, now: bool) -> None:
        try:
            self._stream.abort() if now else self._stream.stop()   # stop() lets the last words out
            self._stream.close()
        finally:
            self._recorder.stream_closed()


def _open_output(rate: int) -> _Output:
    return _Output(rate)
