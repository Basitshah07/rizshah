"""Groq Whisper voice clarity (v0.14).

Basit: "ye meri baato ko sahi sy nahi samaj raha — shaaid meri
awaaz issy clearly nahi mil rahi." Google Web Speech was weak on
his Urdu. Primary STT is now Groq Whisper (whisper-large-v3, free
tier, language pinned to 'ur' so Urdu is never mislabeled Hindi/
Devanagari, prompt guides command-word spelling). Recording is
16kHz mono WAV via PyAudio with silence trim + volume
normalization in pure Python, auto-stop after ~2s of silence.
Fallback chain: Whisper fails / no key -> existing Google STT.
Every failure is honest; nothing is faked.
"""
from __future__ import annotations

import io
import math
import struct
import wave

from .live import LiveVoiceInput, VoiceUnavailable
from .stt import Transcript, normalize_transcript
from .transliterate import transliterate_urdu_to_roman

SAMPLE_RATE = 16000
CHUNK = 1024
MAX_SECONDS = 30.0
SILENCE_STOP_SECONDS = 2.0
NO_SPEECH_TIMEOUT = 6.0


# -- pure audio helpers (unit-tested, no mic needed) -------------------

def pcm_rms(pcm: bytes) -> float:
    """RMS level of 16-bit mono PCM."""
    if len(pcm) < 2:
        return 0.0
    count = len(pcm) // 2
    samples = struct.unpack(f"<{count}h", pcm[:count * 2])
    return math.sqrt(sum(s * s for s in samples) / count)


def normalize_pcm16(pcm: bytes, target_peak: int = 26000) -> bytes:
    """Boost quiet speech toward a healthy peak; never clip loud
    audio (gain capped, samples clamped)."""
    if len(pcm) < 2:
        return pcm
    count = len(pcm) // 2
    samples = list(struct.unpack(f"<{count}h", pcm[:count * 2]))
    peak = max((abs(s) for s in samples), default=0)
    if peak == 0 or peak >= target_peak:
        return pcm
    gain = min(target_peak / peak, 8.0)
    boosted = [max(-32767, min(32767, round(s * gain)))
               for s in samples]
    return struct.pack(f"<{count}h", *boosted)


def trim_silence(pcm: bytes, rate: int = SAMPLE_RATE,
                 threshold: float = 250.0,
                 pad_seconds: float = 0.15) -> bytes:
    """Cut leading/trailing silence (20ms windows), keep small pad."""
    window = int(rate * 0.02) * 2  # bytes per 20ms
    if len(pcm) <= window:
        return pcm
    first = last = None
    for start in range(0, len(pcm) - window + 1, window):
        if pcm_rms(pcm[start:start + window]) >= threshold:
            if first is None:
                first = start
            last = start + window
    if first is None:
        return b""
    pad = int(rate * pad_seconds) * 2
    return pcm[max(0, first - pad):min(len(pcm), last + pad)]


def build_wav_bytes(pcm: bytes, rate: int = SAMPLE_RATE) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm)
    return buffer.getvalue()


def prepare_wav(pcm: bytes, rate: int = SAMPLE_RATE) -> bytes:
    """Trim + normalize + WAV-wrap recorded PCM for Whisper."""
    trimmed = trim_silence(pcm, rate=rate)
    if not trimmed:
        raise VoiceUnavailable(
            "Awaaz bohat halki thi ya kuch suna hi nahi — mic ke "
            "qareeb se dobara bolo, ya command likh do. "
            "(I could not hear clear speech.)")
    return build_wav_bytes(normalize_pcm16(trimmed), rate=rate)


# -- microphone recording ----------------------------------------------

class MicRecorder:
    """Push-to-talk recorder: 16kHz mono, auto-stop on 2s silence
    after speech, hard cap 30s, no-speech timeout 6s. Stream
    factory injectable for tests."""

    def __init__(self, stream_factory=None, rate: int = SAMPLE_RATE,
                 chunk: int = CHUNK):
        self._stream_factory = stream_factory
        self.rate = rate
        self.chunk = chunk

    def _open_stream(self):
        if self._stream_factory is not None:
            return self._stream_factory()
        try:
            import pyaudio
        except ImportError as exc:
            raise VoiceUnavailable(
                "Voice input is not available: PyAudio is not "
                "installed in this build. Text commands still "
                "work fully.") from exc
        audio = pyaudio.PyAudio()
        try:
            stream = audio.open(
                format=pyaudio.paInt16, channels=1, rate=self.rate,
                input=True, frames_per_buffer=self.chunk)
        except Exception as exc:
            audio.terminate()
            raise VoiceUnavailable(
                "No microphone could be opened. Check that a mic "
                "is connected and selected as the Windows default "
                f"input, then try again. (detail: {exc})") from exc
        stream._rizshah_audio = audio  # terminate on close
        return stream

    def record_pcm(self, max_seconds: float = MAX_SECONDS,
                   silence_stop: float = SILENCE_STOP_SECONDS,
                   no_speech_timeout: float = NO_SPEECH_TIMEOUT
                   ) -> bytes:
        stream = self._open_stream()
        frames: list[bytes] = []
        chunk_seconds = self.chunk / self.rate
        elapsed = 0.0
        silence = 0.0
        heard_speech = False
        ambient: list[float] = []
        threshold = 350.0
        try:
            while elapsed < max_seconds:
                data = stream.read(self.chunk,
                                   exception_on_overflow=False) \
                    if self._stream_factory is None else \
                    stream.read(self.chunk)
                if not data:
                    break
                frames.append(data)
                elapsed += chunk_seconds
                level = pcm_rms(data)
                if elapsed <= 0.4:
                    ambient.append(level)
                    if ambient:
                        # Calibrate: speech must clearly beat room
                        # noise, with a sane floor.
                        threshold = max(
                            300.0, (sum(ambient) / len(ambient)) * 2.5)
                    continue
                if level >= threshold:
                    heard_speech = True
                    silence = 0.0
                elif heard_speech:
                    silence += chunk_seconds
                    if silence >= silence_stop:
                        break
                elif elapsed >= no_speech_timeout:
                    raise VoiceUnavailable(
                        "I did not hear anything. Press the mic "
                        "button and speak within a few seconds — "
                        "Bolo Basit, sun raha hoon.")
        finally:
            try:
                stream.stop_stream()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
            audio = getattr(stream, "_rizshah_audio", None)
            if audio is not None:
                try:
                    audio.terminate()
                except Exception:
                    pass
        if not heard_speech:
            raise VoiceUnavailable(
                "I did not hear clear speech. Mic ke qareeb se, "
                "thoda zor se bolo — ya command likh do.")
        return b"".join(frames)


# -- Whisper-first voice input with Google fallback ---------------------

class WhisperVoiceInput:
    """Primary: Groq Whisper (clear Urdu). Fallback: Google STT.

    `config_getter` returns the current AIConfig (so a key saved
    in Settings works immediately); `provider_factory` injectable
    for tests. Transcript.heard carries what was actually heard
    so the HUD can show "Maine suna: ..." — Basit sees exactly
    where recognition went wrong, if it did."""
    name = "groq-whisper"

    def __init__(self, config_getter=None, recorder=None,
                 fallback=None, provider_factory=None):
        self._config_getter = config_getter
        self._recorder = recorder or MicRecorder()
        self._fallback = fallback or LiveVoiceInput()
        self._provider_factory = provider_factory

    def _provider(self):
        if self._provider_factory is not None:
            return self._provider_factory()
        if self._config_getter is None:
            return None
        config = self._config_getter()
        if config is None or not getattr(config, "configured", False):
            return None
        from ..ai.providers import provider_from_config
        return provider_from_config(config)

    def available(self) -> bool:
        return True  # fallback decides; errors stay honest

    def transcribe_pcm(self, pcm: bytes) -> Transcript:
        """Transcribe already-captured PCM (always-listening VAD
        utterance, v0.14.1). Whisper primary; Google fallback on
        the same audio via SpeechRecognition AudioData."""
        provider = self._provider()
        whisper_error = None
        if provider is not None and \
                hasattr(provider, "transcribe_audio"):
            try:
                raw = provider.transcribe_audio(prepare_wav(pcm))
            except VoiceUnavailable:
                raise
            except Exception as exc:
                whisper_error = exc
            else:
                heard = (raw or "").strip()
                text = transliterate_urdu_to_roman(heard)
                if text:
                    transcript = normalize_transcript(
                        text, provider=self.name)
                    transcript.heard = heard
                    return transcript
                whisper_error = VoiceUnavailable(
                    "Whisper transcript khaali aaya.")
        # Google fallback on the captured audio itself.
        try:
            import speech_recognition as sr
            recognizer = sr.Recognizer()
            audio = sr.AudioData(pcm, SAMPLE_RATE, 2)
            for language in ("ur-PK", "en-US"):
                try:
                    raw = recognizer.recognize_google(
                        audio, language=language)
                except Exception:
                    continue
                heard = (raw or "").strip()
                text = transliterate_urdu_to_roman(heard)
                if text:
                    transcript = normalize_transcript(
                        text, provider="google-web-speech")
                    transcript.heard = heard
                    return transcript
        except Exception:
            pass
        raise VoiceUnavailable(
            "Awaaz saaf samajh nahi aayi. Thoda qareeb se, "
            "aaram se dobara bolo."
            + (f" (Whisper: {whisper_error})"
               if whisper_error else ""))

    def listen_once(self, timeout: float = 6.0,
                    phrase_time_limit: float = 30.0) -> Transcript:
        provider = self._provider()
        if provider is not None and \
                hasattr(provider, "transcribe_audio"):
            pcm = self._recorder.record_pcm(
                max_seconds=min(phrase_time_limit, MAX_SECONDS),
                no_speech_timeout=timeout)
            try:
                return self.transcribe_pcm(pcm)
            except VoiceUnavailable as exc:
                return self._fallback_listen(
                    timeout, phrase_time_limit,
                    whisper_error=exc)
        return self._fallback_listen(timeout, phrase_time_limit)

    def _fallback_listen(self, timeout, phrase_time_limit,
                         whisper_error=None) -> Transcript:
        try:
            transcript = self._fallback.listen_once(
                timeout=timeout,
                phrase_time_limit=min(phrase_time_limit, 12.0))
            if not getattr(transcript, "heard", ""):
                transcript.heard = transcript.text
            return transcript
        except VoiceUnavailable as exc:
            if whisper_error is not None:
                raise VoiceUnavailable(
                    f"{exc} (Whisper bhi fail hua: "
                    f"{whisper_error})") from exc
            raise
