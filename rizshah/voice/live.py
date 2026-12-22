"""Live voice for the Windows client (v0.12): real mic in, real voice out.

STT: SpeechRecognition + PyAudio microphone, Google Web Speech
(free, needs internet). Language order is ur-PK first (Basit speaks
Roman Urdu; ur-PK returns Urdu script, which transliterate.py turns
back into Roman so the intent layer matches), en-US fallback.

TTS: edge-tts synthesis (ur-PK-AsadNeural for Roman Urdu replies,
en-GB-RyanNeural for English — see tts.py) played through the Windows
winmm MCI interface via ctypes. No shell, no extra player dependency.

Honesty rules: every failure raises VoiceUnavailable with the exact
reason (missing package, no microphone, silence, unintelligible,
no internet) so the HUD can show it. Nothing is faked, and importing
this module never requires the optional packages.
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading

from ..core.language import ENGLISH, ROMAN_URDU, URDU_SCRIPT
from .stt import Transcript, normalize_transcript
from .transliterate import transliterate_urdu_to_roman
from .tts import make_voice_reply

UR_PK = "ur-PK"
EN_US = "en-US"


class VoiceUnavailable(RuntimeError):
    """Voice failed for a specific, user-showable reason."""


def stt_language_order(preferred: str | None = None) -> list[str]:
    """Recognition languages to try, in order.

    Roman Urdu / Urdu-script preference -> ur-PK first, en-US fallback.
    English preference -> en-US first, ur-PK fallback. Default (Basit)
    is ur-PK first.
    """
    if preferred == ENGLISH:
        return [EN_US, UR_PK]
    return [UR_PK, EN_US]


def voice_dependency_status() -> dict:
    """Which optional voice packages are importable right now."""
    status = {}
    for label, module in (("speech_recognition", "speech_recognition"),
                          ("pyaudio", "pyaudio"),
                          ("edge_tts", "edge_tts")):
        try:
            __import__(module)
            status[label] = True
        except Exception:
            status[label] = False
    status["platform"] = sys.platform
    status["stt_ready"] = bool(status["speech_recognition"]
                               and status["pyaudio"])
    status["tts_ready"] = bool(status["edge_tts"]
                               and sys.platform == "win32")
    return status


def _missing_stt_message(status: dict) -> str:
    missing = [name for name in ("speech_recognition", "pyaudio")
               if not status.get(name)]
    pretty = {"speech_recognition": "SpeechRecognition",
              "pyaudio": "PyAudio"}
    names = " + ".join(pretty[m] for m in missing)
    return (f"Voice input is not available: {names} is not installed "
            f"in this build. Text commands still work fully.")


class LiveVoiceInput:
    """Push-to-talk microphone recognition (blocking; run in a thread).

    `recognizer_factory` / `microphone_factory` are injectable so the
    full flow is unit-testable with fakes and no microphone.
    """
    name = "google-web-speech"

    def __init__(self, recognizer_factory=None, microphone_factory=None,
                 preferred_language: str | None = None):
        self._recognizer_factory = recognizer_factory
        self._microphone_factory = microphone_factory
        self.preferred_language = preferred_language

    def available(self) -> bool:
        if self._recognizer_factory is not None:
            return True
        return voice_dependency_status()["stt_ready"]

    def _make_recognizer(self):
        if self._recognizer_factory is not None:
            return self._recognizer_factory()
        status = voice_dependency_status()
        if not status["stt_ready"]:
            raise VoiceUnavailable(_missing_stt_message(status))
        import speech_recognition as sr
        return sr.Recognizer()

    def _open_microphone(self):
        if self._microphone_factory is not None:
            return self._microphone_factory()
        import speech_recognition as sr
        try:
            return sr.Microphone()
        except Exception as exc:
            raise VoiceUnavailable(
                "No microphone could be opened. Check that a mic is "
                "connected and selected as the Windows default input, "
                f"then try again. (detail: {exc})") from exc

    def listen_once(self, timeout: float = 6.0,
                    phrase_time_limit: float = 12.0) -> Transcript:
        """Record one utterance and return its transcript.

        Raises VoiceUnavailable with the exact reason on any failure.
        """
        recognizer = self._make_recognizer()
        microphone = self._open_microphone()
        try:
            with microphone as source:
                try:
                    recognizer.adjust_for_ambient_noise(
                        source, duration=0.4)
                except Exception:
                    pass  # calibration is best-effort, never fatal
                try:
                    audio = recognizer.listen(
                        source, timeout=timeout,
                        phrase_time_limit=phrase_time_limit)
                except Exception as exc:
                    if exc.__class__.__name__ == "WaitTimeoutError":
                        raise VoiceUnavailable(
                            "I did not hear anything. Press the mic "
                            "button and speak within a few seconds.") \
                            from exc
                    raise VoiceUnavailable(
                        "Microphone recording failed. Check the mic "
                        f"and Windows privacy settings. (detail: {exc})"
                    ) from exc
        except VoiceUnavailable:
            raise
        except Exception as exc:
            raise VoiceUnavailable(
                "No microphone could be opened. Check that a mic is "
                "connected and selected as the Windows default input, "
                f"then try again. (detail: {exc})") from exc

        errors = []
        for language in stt_language_order(self.preferred_language):
            try:
                raw = recognizer.recognize_google(audio,
                                                  language=language)
            except Exception as exc:
                kind = exc.__class__.__name__
                if kind == "RequestError":
                    raise VoiceUnavailable(
                        "Speech recognition needs internet and could "
                        "not reach Google's speech service. Check "
                        "your connection, or type the command."
                    ) from exc
                errors.append(kind)  # UnknownValueError etc: try next
                continue
            text = transliterate_urdu_to_roman((raw or "").strip())
            if text:
                return normalize_transcript(text, provider=self.name)
            errors.append("empty")
        raise VoiceUnavailable(
            "I heard sound but could not understand the words. "
            "Please speak a little slower and closer to the mic, "
            "in Roman Urdu or English.")


# -- spoken output ---------------------------------------------------------

def _play_mp3_windows(path: str) -> None:
    """Play an mp3 through winmm MCI (blocking until finished).

    Fixed MCI command strings with a generated temp path only — no
    user text ever reaches this, and no shell is involved.
    """
    import ctypes
    winmm = ctypes.windll.winmm
    alias = "rizshah_voice"
    winmm.mciSendStringW(f'close {alias}', None, 0, None)
    opened = winmm.mciSendStringW(
        f'open "{path}" type mpegvideo alias {alias}', None, 0, None)
    if opened != 0:
        raise VoiceUnavailable(
            "Windows could not open the voice audio for playback.")
    try:
        winmm.mciSendStringW(f'play {alias} wait', None, 0, None)
    finally:
        winmm.mciSendStringW(f'close {alias}', None, 0, None)


class LiveVoiceOutput:
    """edge-tts synthesis + Windows playback (blocking; use a thread)."""
    name = "edge-tts+winmm"

    def __init__(self, synthesizer=None, player=None, platform=None):
        # Injectable for tests; defaults are the real implementations.
        self._synthesizer = synthesizer
        self._player = player
        self._platform = platform or sys.platform
        self._lock = threading.Lock()

    def available(self) -> bool:
        if self._synthesizer is not None:
            return True
        return voice_dependency_status()["tts_ready"]

    def _synthesize(self, text: str, voice: str, out_path: str) -> None:
        if self._synthesizer is not None:
            self._synthesizer(text, voice, out_path)
            return
        try:
            import edge_tts
        except ImportError as exc:
            raise VoiceUnavailable(
                "Voice output is not available: edge-tts is not "
                "installed in this build. The reply is on screen."
            ) from exc
        import asyncio

        async def _run():
            communicate = edge_tts.Communicate(text, voice=voice)
            await communicate.save(out_path)

        try:
            asyncio.run(_run())
        except VoiceUnavailable:
            raise
        except Exception as exc:
            raise VoiceUnavailable(
                "Voice synthesis failed (edge-tts needs internet). "
                f"The reply is on screen. (detail: {exc})") from exc

    def speak_blocking(self, text: str, language: str) -> dict:
        """Synthesize and play one reply. Returns a status dict;
        raises VoiceUnavailable with the exact reason on failure."""
        reply = make_voice_reply(text, language)
        if not (text or "").strip():
            raise VoiceUnavailable("Nothing to speak (empty reply).")
        if self._player is None and self._platform != "win32":
            raise VoiceUnavailable(
                "Voice playback runs on Windows; this machine is "
                f"{self._platform}. The reply is on screen.")
        with self._lock:
            fd, path = tempfile.mkstemp(prefix="rizshah-voice-",
                                        suffix=".mp3")
            os.close(fd)
            try:
                self._synthesize(reply.text, reply.tts_voice, path)
                player = self._player or _play_mp3_windows
                player(path)
            finally:
                try:
                    os.remove(path)
                except OSError:
                    pass
        return {"ok": True, "spoken": True, "provider": self.name,
                "language": reply.language,
                "tts_voice": reply.tts_voice}
