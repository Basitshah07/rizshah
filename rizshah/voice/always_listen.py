"""Always-listening voice (v0.14.1) — no button press.

Basit: "mic button press-to-talk scene khatam karo. Jab RIZSHAH ON
ho, ye hamesha sunta rahe — main bolun to wohi command hai."

One background thread owns the microphone:
- Normal mode: energy/ZCR voice-activity detection with ambient
  calibration. Speech start -> capture; ~1.2s silence -> utterance
  complete -> Whisper -> brain. Nothing is recorded to disk, and
  audio leaves the laptop ONLY when speech was detected (sent to
  Groq Whisper with Basit's own key).
- Speaking mode (RIZSHAH's own TTS playing): capture is suppressed
  and frames go to the barge-in detector instead, so its own voice
  (speaker echo) can never trigger a command; only sustained loud
  voice from Basit interrupts (see barge_in.py echo guards).
- Mute/pause toggle stops the stream fully — privacy state is
  always visible in the HUD indicator.

Pure segmentation logic is unit-tested on synthetic frames; the
thread/stream shell is thin and injectable.
"""
from __future__ import annotations

import re
import struct
import threading
import time
from collections import deque

from .barge_in import BargeInDetector
from .whisper import pcm_rms

SAMPLE_RATE = 16000
CHUNK = 1024                     # 64ms frames
END_SILENCE_SECONDS = 1.2
MIN_SPEECH_SECONDS = 0.4
MAX_UTTERANCE_SECONDS = 30.0
PRE_ROLL_SECONDS = 0.32
AMBIENT_CALIBRATION_SECONDS = 0.5

# Whisper silence/noise artifacts: alone, these are almost never a
# real command from Basit (brief: filter them).
HALLUCINATION_PHRASES = {
    "thank you", "thanks", "thank you for watching",
    "thanks for watching", "shukriya", "allah hafiz",
    "you", "bye", "okay", "ok", "hmm", "uh", "um",
    "subtitles by the amara org community",
}

_STOP_PATTERNS = (
    r"^(rizshah[ ,]*)?(ruk jao|ruko|ruk|stop|bas karo|band karo|"
    r"chup karo|khamosh|stop it|be quiet)[.! ]*$",
)


def zero_crossing_rate(pcm: bytes) -> float:
    if len(pcm) < 4:
        return 0.0
    count = len(pcm) // 2
    samples = struct.unpack(f"<{count}h", pcm[:count * 2])
    crossings = sum(1 for a, b in zip(samples, samples[1:])
                    if (a < 0) != (b < 0))
    return crossings / max(1, count - 1)


def frame_is_speech(pcm: bytes, threshold: float) -> bool:
    """Energy gate + ZCR sanity: hiss/fan noise is high-ZCR and
    must not count as speech even when loud."""
    if pcm_rms(pcm) < threshold:
        return False
    return zero_crossing_rate(pcm) < 0.35


def is_hallucination(text: str) -> bool:
    cleaned = re.sub(r"[^a-z ]", "", (text or "").lower())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned in HALLUCINATION_PHRASES


def is_stop_command(text: str) -> bool:
    cleaned = re.sub(r"\s+", " ", (text or "").lower()).strip()
    return any(re.match(p, cleaned) for p in _STOP_PATTERNS)


class UtteranceSegmenter:
    """Feed PCM frames with timestamps; returns complete utterance
    PCM when speech ends (~1.2s silence) or max duration hits.
    Utterances with <0.4s of actual speech are discarded."""

    def __init__(self, end_silence: float = END_SILENCE_SECONDS,
                 min_speech: float = MIN_SPEECH_SECONDS,
                 max_seconds: float = MAX_UTTERANCE_SECONDS,
                 pre_roll: float = PRE_ROLL_SECONDS):
        self.end_silence = end_silence
        self.min_speech = min_speech
        self.max_seconds = max_seconds
        self._pre_roll_frames = max(1, int(pre_roll / (CHUNK / SAMPLE_RATE)))
        self._pre_roll: deque[bytes] = deque(
            maxlen=self._pre_roll_frames)
        self._frames: list[bytes] = []
        self._speech_seconds = 0.0
        self._silence_seconds = 0.0
        self._started_at: float | None = None
        self._ambient: list[float] = []
        self.threshold = 350.0
        self.capturing = False
        # Audio-frame clock (not wall time): timing must follow
        # the audio itself, however fast frames are delivered.
        self._elapsed = 0.0

    def reset(self):
        self._pre_roll.clear()
        self._frames = []
        self._speech_seconds = 0.0
        self._silence_seconds = 0.0
        self._started_at = None
        self.capturing = False

    def _calibrate(self, level: float) -> bool:
        """True while still in the ambient-calibration window."""
        if self._elapsed > AMBIENT_CALIBRATION_SECONDS:
            return False
        self._ambient.append(level)
        average = sum(self._ambient) / len(self._ambient)
        self.threshold = max(300.0, average * 2.5)
        return True

    def feed(self, pcm: bytes, now: float = 0.0) -> bytes | None:
        frame_seconds = (len(pcm) / 2) / SAMPLE_RATE
        self._elapsed += frame_seconds
        level = pcm_rms(pcm)
        calibrating = self._calibrate(level)
        speech = (not calibrating
                  and frame_is_speech(pcm, self.threshold))

        if not self.capturing:
            self._pre_roll.append(pcm)
            if not speech:
                # Slow ambient tracking so a fan starting later
                # raises the bar instead of false-triggering.
                if not calibrating:
                    self.threshold = max(
                        300.0, min(self.threshold,
                                   max(self.threshold * 0.98,
                                       level * 2.5))
                        if level > self.threshold / 2.5
                        else self.threshold * 0.995)
                return None
            self.capturing = True
            self._frames = list(self._pre_roll)
            self._started_at = self._elapsed
            self._speech_seconds = frame_seconds
            self._silence_seconds = 0.0
            return None

        self._frames.append(pcm)
        if speech:
            self._speech_seconds += frame_seconds
            self._silence_seconds = 0.0
        else:
            self._silence_seconds += frame_seconds
        duration = self._elapsed - (self._started_at or self._elapsed)
        if self._silence_seconds >= self.end_silence or \
                duration >= self.max_seconds:
            utterance = b"".join(self._frames)
            speech_seconds = self._speech_seconds
            self.reset()
            if speech_seconds < self.min_speech:
                return None  # click/cough/noise blip — ignore
            return utterance
        return None


class AlwaysListener:
    """Background always-listening thread owning the mic stream.

    Callbacks (from listener thread): on_utterance(pcm_bytes),
    on_barge() when Basit talks over TTS, on_error(message) once
    if the mic cannot open. set_speaking(True) switches frames to
    barge-in detection (echo suppression); set_speaking(False)
    resumes normal capture. stop() = mute: stream fully closed.
    """

    def __init__(self, on_utterance, on_barge=None, on_error=None,
                 stream_factory=None, barge_enabled: bool = True):
        self._on_utterance = on_utterance
        self._on_barge = on_barge
        self._on_error = on_error
        self._stream_factory = stream_factory
        self.barge_enabled = barge_enabled
        self._segmenter = UtteranceSegmenter()
        self._barge = BargeInDetector()
        self._speaking = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.running = False

    # -- state -----------------------------------------------------
    @property
    def speaking(self) -> bool:
        return self._speaking

    def set_speaking(self, speaking: bool):
        self._speaking = speaking
        self._segmenter.reset()
        self._barge.reset()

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
                self._on_error(
                    "Microphone nahi khul saka — hamesha sunne "
                    "wala mode band hai. Mic connect karke aur "
                    "Windows default input check karke SUN RAHA "
                    f"button se dobara on karo. (detail: {exc})")
            return False
        self._stop.clear()
        self._segmenter = UtteranceSegmenter()
        self.running = True
        self._thread = threading.Thread(
            target=self._run, args=(stream,), daemon=True,
            name="rizshah-always-listen")
        self._thread.start()
        return True

    def stop(self):
        """Mute: mic stream closes fully (thread exits)."""
        self._stop.set()
        self.running = False

    # -- thread ------------------------------------------------------
    def _run(self, stream):
        frame_clock = 0.0  # audio time, not wall time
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
                frame_clock += (len(data) / 2) / SAMPLE_RATE
                now = frame_clock
                if self._speaking:
                    # Own TTS playing: NEVER capture a command
                    # from echo. Only sustained loud voice from
                    # Basit (barge-in) interrupts.
                    if self.barge_enabled and self._barge.feed(
                            pcm_rms(data), now):
                        self._speaking = False
                        self._segmenter.reset()
                        if self._on_barge is not None:
                            try:
                                self._on_barge()
                            except Exception:
                                pass
                    continue
                utterance = self._segmenter.feed(data, now)
                if utterance:
                    try:
                        self._on_utterance(utterance)
                    except Exception:
                        pass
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
