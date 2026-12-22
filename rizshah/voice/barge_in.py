"""Auto barge-in monitor (v0.14.1).

Basit: "agar main beech mein respond karoon to isko chahiye ke ye
ruke aur meri baat sune." While RIZSHAH is speaking, this monitor
watches microphone energy; sustained loud voice (Basit talking
over it) stops TTS and the HUD starts listening.

Echo guards, because laptop speakers feed back into the mic:
- a HIGH energy threshold (normal speaker echo at the mic is far
  quieter than a person speaking close to it),
- the first 500ms of playback are ignored (TTS onset transient),
- energy must stay above threshold for ~400ms continuously, so a
  cough, click or echo spike never triggers.
Headphones make it reliable; on speakers it can false-trigger,
which is why Settings has a toggle (default ON). Manual interrupt
(MIC button / typing) always works even if this monitor cannot
open the mic.
"""
from __future__ import annotations

import threading
import time

# int16 RMS. Speech close to a laptop mic is typically 3000+;
# speaker echo picked up by the same mic is usually well under
# 1500 at normal volume. Conservative on purpose.
BARGE_THRESHOLD_RMS = 2200.0
BARGE_SUSTAIN_SECONDS = 0.4
BARGE_IGNORE_SECONDS = 0.5
SAMPLE_RATE = 16000
CHUNK = 1024


class BargeInDetector:
    """Pure logic: feed (rms_level, timestamp) -> True once when
    sustained loud voice is detected. Unit-tested without a mic."""

    def __init__(self, threshold: float = BARGE_THRESHOLD_RMS,
                 sustain_seconds: float = BARGE_SUSTAIN_SECONDS,
                 ignore_seconds: float = BARGE_IGNORE_SECONDS):
        self.threshold = threshold
        self.sustain_seconds = sustain_seconds
        self.ignore_seconds = ignore_seconds
        self._started_at: float | None = None
        self._loud_since: float | None = None
        self._triggered = False

    def reset(self):
        self._started_at = None
        self._loud_since = None
        self._triggered = False

    def feed(self, level: float, now: float) -> bool:
        if self._triggered:
            return False
        if self._started_at is None:
            self._started_at = now
        if now - self._started_at < self.ignore_seconds:
            self._loud_since = None
            return False
        if level < self.threshold:
            self._loud_since = None  # spike/echo: not sustained
            return False
        if self._loud_since is None:
            self._loud_since = now
            return False
        if now - self._loud_since >= self.sustain_seconds:
            self._triggered = True
            return True
        return False


class BargeInMonitor:
    """Background mic-energy watcher during TTS playback.

    `on_barge` is called (from the monitor thread) once when
    Basit's voice is detected. `stream_factory` injectable for
    tests. start() returns False honestly if the mic cannot be
    opened — manual interrupt still works in that case."""

    def __init__(self, on_barge, stream_factory=None,
                 detector: BargeInDetector | None = None,
                 on_error=None):
        self._on_barge = on_barge
        self._stream_factory = stream_factory
        self._detector = detector or BargeInDetector()
        self._on_error = on_error
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.running = False

    def _open_stream(self):
        if self._stream_factory is not None:
            return self._stream_factory()
        import pyaudio
        audio = pyaudio.PyAudio()
        try:
            stream = audio.open(
                format=pyaudio.paInt16, channels=1,
                rate=SAMPLE_RATE, input=True,
                frames_per_buffer=CHUNK)
        except Exception:
            audio.terminate()
            raise
        stream._rizshah_audio = audio
        return stream

    def start(self) -> bool:
        if self.running:
            return True
        try:
            stream = self._open_stream()
        except Exception as exc:
            if self._on_error is not None:
                self._on_error(str(exc))
            return False
        self._stop.clear()
        self._detector.reset()
        self.running = True
        self._thread = threading.Thread(
            target=self._run, args=(stream,), daemon=True,
            name="rizshah-barge-in")
        self._thread.start()
        return True

    def stop(self):
        self._stop.set()
        self.running = False

    def _run(self, stream):
        from .whisper import pcm_rms
        try:
            while not self._stop.is_set():
                try:
                    data = stream.read(
                        CHUNK, exception_on_overflow=False) \
                        if self._stream_factory is None else \
                        stream.read(CHUNK)
                except Exception:
                    break
                if not data:
                    break
                if self._detector.feed(pcm_rms(data),
                                       time.monotonic()):
                    self.running = False
                    try:
                        self._on_barge()
                    except Exception:
                        pass
                    break
        finally:
            self.running = False
            for closer in ("stop_stream", "close"):
                try:
                    getattr(stream, closer)()
                except Exception:
                    pass
            audio = getattr(stream, "_rizshah_audio", None)
            if audio is not None:
                try:
                    audio.terminate()
                except Exception:
                    pass
