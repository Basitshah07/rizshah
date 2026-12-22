"""Speech-to-text providers (Phase 5).

Free-first and honest: faster-whisper is an optional local dependency.
On a machine without it (this build server) transcription reports
unavailable clearly instead of faking a transcript. MockSTT exists so
the full voice loop is testable without a microphone.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass

from ..core.language import detect_language, reply_language


class STTUnavailable(RuntimeError):
    pass


@dataclass
class Transcript:
    text: str
    language: str            # detected: roman_urdu | english | urdu_script
    reply_language: str      # urdu_script -> roman_urdu (mandatory rule)
    provider: str
    confidence: float | None = None
    heard: str = ""  # raw transcript as heard (HUD "Maine suna:")

    def to_dict(self) -> dict:
        return {"text": self.text, "language": self.language,
                "reply_language": self.reply_language,
                "provider": self.provider,
                "confidence": self.confidence,
                "heard": self.heard}


def normalize_transcript(text: str, provider: str = "unknown",
                         confidence: float | None = None) -> Transcript:
    """Clean a raw transcript and decide the reply language.

    - Whitespace/punctuation spacing is normalized; the user's words
      (including mixed Roman Urdu + English nouns like "Chrome kholo")
      are preserved, never translated.
    - Urdu-script transcripts still get a Roman Urdu reply, per
      Basit's standing rule. Devanagari is never produced.
    """
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    cleaned = re.sub(r"\s+([,.!?])", r"\1", cleaned)
    language = detect_language(cleaned)
    return Transcript(text=cleaned, language=language,
                      reply_language=reply_language(language),
                      provider=provider, confidence=confidence)


class MockSTT:
    """Deterministic STT for tests: returns queued transcripts."""
    name = "mock-stt"

    def __init__(self, transcripts=None):
        self._queue = list(transcripts or [])
        self.calls = []

    def available(self) -> bool:
        return True

    def transcribe(self, audio=None, language: str | None = None) -> Transcript:
        self.calls.append(audio)
        if self._queue:
            return normalize_transcript(self._queue.pop(0),
                                        provider=self.name,
                                        confidence=1.0)
        if isinstance(audio, str) and audio.strip():
            # A text payload stands in for recorded audio in tests.
            return normalize_transcript(audio, provider=self.name,
                                        confidence=1.0)
        raise STTUnavailable("MockSTT has no queued transcript.")


class FasterWhisperProvider:
    """Optional local STT: pip install faster-whisper (free, offline
    after the model download). Model is loaded lazily on first use so
    importing RIZSHAH never downloads anything."""
    name = "faster-whisper"

    def __init__(self, model_size: str = "small", device: str = "cpu",
                 compute_type: str = "int8"):
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self._model = None

    def available(self) -> bool:
        try:
            import faster_whisper  # noqa: F401
            return True
        except ImportError:
            return False

    def _load_model(self):
        if self._model is not None:
            return self._model
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise STTUnavailable(
                "faster-whisper is not installed on this machine "
                "(pip install faster-whisper). Voice input cannot run "
                "here yet; no transcript was faked.") from exc
        self._model = WhisperModel(self.model_size, device=self.device,
                                   compute_type=self.compute_type)
        return self._model

    def transcribe(self, audio, language: str | None = None) -> Transcript:
        """audio: path to a wav/mp3 file recorded by the client."""
        if not audio or not isinstance(audio, (str, bytes)):
            raise STTUnavailable(
                "No audio file was provided to transcribe.")
        model = self._load_model()
        # Urdu speech is transcribed as Urdu; reply language is then
        # mapped to Roman Urdu by normalize_transcript.
        whisper_lang = {"roman_urdu": "ur", "urdu_script": "ur",
                        "english": "en"}.get(language or "", None)
        segments, info = model.transcribe(audio, language=whisper_lang,
                                          vad_filter=True)
        text = " ".join(seg.text.strip() for seg in segments).strip()
        if not text:
            raise STTUnavailable(
                "Speech was not recognized (empty transcript). "
                "Please try again closer to the microphone.")
        return normalize_transcript(
            text, provider=self.name,
            confidence=getattr(info, "language_probability", None))


# -- audio capture ---------------------------------------------------------

@dataclass
class CapturedAudio:
    path: str | None
    duration_seconds: float | None
    provider: str


class MockAudioCapture:
    """Test capture: records nothing, returns queued payloads."""
    name = "mock-capture"

    def __init__(self, payloads=None):
        self._queue = list(payloads or [])
        self.recording = False
        self.started = 0
        self.stopped = 0

    def available(self) -> bool:
        return True

    def start(self) -> None:
        self.recording = True
        self.started += 1

    def stop(self):
        self.recording = False
        self.stopped += 1
        return self._queue.pop(0) if self._queue else "mock-audio"

    def cancel(self) -> None:
        self.recording = False


class OptionalMicCapture:
    """Real microphone capture via optional sounddevice + soundfile.

    Platform-guarded and dependency-guarded: on this Linux build
    server (no mic, packages not installed) it reports unavailable
    honestly. On Basit's Windows laptop: pip install sounddevice
    soundfile, then push-to-talk records only while explicitly held.
    """
    name = "sounddevice-mic"

    def __init__(self, sample_rate: int = 16000):
        self.sample_rate = sample_rate
        self.recording = False
        self._frames = []
        self._stream = None

    def available(self) -> bool:
        try:
            import sounddevice  # noqa: F401
            import soundfile  # noqa: F401
            return True
        except ImportError:
            return False

    def _require(self):
        if not self.available():
            raise STTUnavailable(
                "Microphone capture is unavailable on this machine "
                f"({sys.platform}): install sounddevice + soundfile on "
                "the Windows laptop. Nothing was recorded.")

    def start(self) -> None:
        self._require()
        import sounddevice as sd
        self._frames = []

        def _callback(indata, frames, time_info, status):
            self._frames.append(indata.copy())

        self._stream = sd.InputStream(
            samplerate=self.sample_rate, channels=1, dtype="float32",
            callback=_callback)
        self._stream.start()
        self.recording = True

    def stop(self, out_path: str = "rizshah-voice.wav") -> CapturedAudio:
        self._require()
        import numpy as np
        import soundfile as sf
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        self.recording = False
        audio = (np.concatenate(self._frames, axis=0)
                 if self._frames else np.zeros((0, 1), dtype="float32"))
        sf.write(out_path, audio, self.sample_rate)
        duration = len(audio) / float(self.sample_rate) if len(audio) else 0.0
        return CapturedAudio(path=out_path, duration_seconds=duration,
                             provider=self.name)

    def cancel(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        self._frames = []
        self.recording = False
