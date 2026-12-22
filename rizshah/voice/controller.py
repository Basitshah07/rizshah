"""Push-to-talk + spoken-output control (Phase 5).

Privacy by design: the microphone only records after an explicit
start (push-to-talk), the mic indicator state is always queryable,
and cancel discards audio without transcribing. Playback supports
interrupt/stop; `spoken` is True only when a player actually played.
"""
from __future__ import annotations

from .stt import MockAudioCapture, MockSTT, STTUnavailable, Transcript
from .tts import EdgeTTSProvider, VoiceReply, make_voice_reply

PTT_STATES = ("idle", "listening", "transcribing", "thinking",
              "speaking", "error")


class InvalidVoiceTransition(RuntimeError):
    pass


class PushToTalkController:
    """State machine: idle -> listening -> transcribing -> thinking
    -> speaking -> idle. No transition records secretly."""

    def __init__(self, capture=None, stt=None):
        self.capture = capture or MockAudioCapture()
        self.stt = stt or MockSTT()
        self.state = "idle"
        self.history = ["idle"]
        self.last_transcript: Transcript | None = None
        self.last_error: str | None = None

    @property
    def mic_indicator(self) -> bool:
        """True exactly while the mic is live. UI must show this."""
        return self.state == "listening"

    def _set(self, state: str) -> None:
        self.state = state
        self.history.append(state)

    def start_listening(self) -> dict:
        if self.state not in ("idle", "error"):
            raise InvalidVoiceTransition(
                f"Cannot start listening from state '{self.state}'.")
        try:
            self.capture.start()
        except STTUnavailable as exc:
            self.last_error = str(exc)
            self._set("error")
            return {"ok": False, "state": self.state,
                    "mic_indicator": False, "error": str(exc)}
        self._set("listening")
        return {"ok": True, "state": self.state, "mic_indicator": True}

    def stop_and_transcribe(self, language: str | None = None) -> Transcript:
        if self.state != "listening":
            raise InvalidVoiceTransition(
                f"Cannot transcribe from state '{self.state}'; "
                "push-to-talk must be started first.")
        audio = self.capture.stop()
        # CapturedAudio -> file path for real STT; mock payloads pass
        # through as-is for MockSTT.
        payload = getattr(audio, "path", audio)
        self._set("transcribing")
        try:
            transcript = self.stt.transcribe(payload, language=language)
        except STTUnavailable as exc:
            self.last_error = str(exc)
            self._set("error")
            raise
        self.last_transcript = transcript
        self._set("thinking")
        return transcript

    def cancel(self) -> dict:
        """Discard any recording; nothing is transcribed or stored."""
        if hasattr(self.capture, "cancel"):
            self.capture.cancel()
        self._set("idle")
        return {"ok": True, "state": self.state, "mic_indicator": False,
                "message": "Recording discarded; nothing transcribed."}

    def begin_speaking(self) -> None:
        if self.state not in ("thinking", "idle"):
            raise InvalidVoiceTransition(
                f"Cannot speak from state '{self.state}'.")
        self._set("speaking")

    def finish(self) -> None:
        self._set("idle")


# -- TTS playback ------------------------------------------------------------

class MockPlayer:
    """Test player: records what would be spoken; supports interrupt."""
    name = "mock-player"

    def __init__(self):
        self.played: list[VoiceReply] = []
        self.playing = False
        self.interrupted = 0

    def play(self, reply: VoiceReply) -> dict:
        self.playing = True
        self.played.append(reply)
        self.playing = False
        return {"ok": True, "spoken": True, "provider": self.name,
                "language": reply.language, "tts_voice": reply.tts_voice}

    def stop(self) -> dict:
        was = self.playing
        self.playing = False
        self.interrupted += 1
        return {"ok": True, "stopped": True, "was_playing": was}


class EdgeTTSPlayer:
    """Optional real playback: Edge TTS synthesis + OS player.

    Synthesis needs edge-tts + internet; playback uses the Windows
    default player via os.startfile on the laptop. On this server it
    reports unavailable honestly and never claims audio was heard.
    """
    name = "edge-tts-player"

    def __init__(self, synth=None):
        self.synth = synth or EdgeTTSProvider()
        self.playing = False

    def play(self, reply: VoiceReply, out_path: str = "rizshah-reply.mp3") -> dict:
        result = self.synth.synthesize_to_file(reply, out_path)
        if not result.get("ok"):
            return result | {"spoken": False}
        import sys
        if sys.platform != "win32":
            return {"ok": False, "spoken": False, "provider": self.name,
                    "language": reply.language,
                    "tts_voice": reply.tts_voice,
                    "audio_path": out_path,
                    "error": ("Audio file synthesized, but playback is "
                              "wired for the Windows client; not "
                              "claimed as heard on this machine.")}
        import os
        self.playing = True
        try:
            os.startfile(out_path)  # noqa: S606 - our own generated file
        finally:
            self.playing = False
        return {"ok": True, "spoken": True, "provider": self.name,
                "language": reply.language, "tts_voice": reply.tts_voice,
                "audio_path": out_path}

    def stop(self) -> dict:
        # os.startfile playback cannot be force-stopped portably; say so.
        self.playing = False
        return {"ok": False, "stopped": False,
                "error": ("Stop-speaking for OS-player playback is not "
                          "available yet; use the HUD player backend "
                          "on the laptop for interruptible speech.")}


class TTSPlaybackController:
    """Interruptible spoken output wired to Phase 2 VoiceReply."""

    def __init__(self, player=None, speed: float = 1.0):
        self.player = player or MockPlayer()
        self.speed = speed
        self.current: VoiceReply | None = None
        self.speaking = False

    def speak(self, reply: VoiceReply) -> dict:
        self.current = reply
        self.speaking = True
        try:
            result = self.player.play(reply)
        finally:
            self.speaking = False
        if result.get("ok") and result.get("spoken"):
            reply.spoken = True
        return result | {"text": reply.text, "speed": self.speed}

    def speak_text(self, text: str, language: str) -> dict:
        return self.speak(make_voice_reply(text, language))

    def interrupt(self) -> dict:
        """Stop speaking now (barge-in). Safe to call when idle."""
        result = self.player.stop()
        self.speaking = False
        return result | {"speaking": False}

    # Alias matching the user-facing wording.
    stop_speaking = interrupt


class VoiceLoop:
    """End-to-end: push-to-talk transcript -> RIZSHAH task -> spoken
    mirrored reply. With mocks this is fully testable; with real
    providers it is the laptop voice path."""

    def __init__(self, app, ptt: PushToTalkController | None = None,
                 playback: TTSPlaybackController | None = None):
        self.app = app
        self.ptt = ptt or PushToTalkController()
        self.playback = playback or TTSPlaybackController()

    def process_transcript(self, transcript: Transcript,
                           approved: bool = False,
                           explicit_confirm: bool = False) -> dict:
        result = self.app.handle(transcript.text, approved=approved,
                                 explicit_confirm=explicit_confirm)
        voice = result["voice"]
        reply = VoiceReply(text=voice["text"],
                           language=voice["language"],
                           tts_voice=voice["tts_voice"])
        if self.ptt.state == "thinking":
            self.ptt.begin_speaking()
        playback = self.playback.speak(reply)
        self.ptt.finish()
        return {"transcript": transcript.to_dict(), "result": result,
                "voice": reply.to_dict(), "playback": playback,
                "state": self.ptt.state}

    def run_once(self, approved: bool = False,
                 explicit_confirm: bool = False) -> dict:
        """One full push-to-talk cycle (start must be explicit)."""
        started = self.ptt.start_listening()
        if not started["ok"]:
            return {"ok": False, "state": self.ptt.state,
                    "error": started["error"]}
        transcript = self.ptt.stop_and_transcribe()
        outcome = self.process_transcript(
            transcript, approved=approved,
            explicit_confirm=explicit_confirm)
        return {"ok": True, **outcome}
