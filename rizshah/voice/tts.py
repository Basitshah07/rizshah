"""Voice reply layer: language-mirrored TTS payloads.

Basit's rule: Roman Urdu in -> Roman Urdu voice out. The payload always
carries the correct language + voice. Actual audio synthesis needs the
optional edge-tts package and a speaker; on this build server nothing is
played or heard, and the code says so honestly instead of pretending.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..core.language import ENGLISH, ROMAN_URDU, URDU_SCRIPT, reply_language

# Edge TTS voices: Urdu voice reads Roman Urdu text; British English
# voice gives the Jarvis feel for English replies.
VOICE_FOR_LANGUAGE = {
    ROMAN_URDU: "ur-PK-AsadNeural",
    URDU_SCRIPT: "ur-PK-AsadNeural",
    ENGLISH: "en-GB-RyanNeural",
}


def voice_for_language(language: str) -> str:
    return VOICE_FOR_LANGUAGE.get(language, VOICE_FOR_LANGUAGE[ENGLISH])


@dataclass
class VoiceReply:
    text: str
    language: str          # roman_urdu | english
    tts_voice: str
    spoken: bool = False   # True only after real synthesis/playback

    def to_dict(self) -> dict:
        return {"text": self.text, "language": self.language,
                "tts_voice": self.tts_voice, "spoken": self.spoken}


def make_voice_reply(text: str, language: str) -> VoiceReply:
    lang = reply_language(language)
    return VoiceReply(text=text, language=lang,
                      tts_voice=voice_for_language(lang))


class NullTTS:
    """Honest fallback: reports voice unavailable, never fakes speech."""
    name = "null"

    def speak(self, reply: VoiceReply) -> dict:
        return {"ok": False, "spoken": False, "provider": self.name,
                "language": reply.language, "tts_voice": reply.tts_voice,
                "error": ("Voice output is not available on this machine "
                          "yet (install edge-tts on the laptop). The "
                          "voice payload is ready in the correct language.")}


class EdgeTTSProvider:
    """Optional dependency: pip install edge-tts (free, needs internet
    for Microsoft's speech service; Piper is the offline alternative
    planned for Phase 5)."""
    name = "edge-tts"

    def available(self) -> bool:
        try:
            import edge_tts  # noqa: F401
            return True
        except ImportError:
            return False

    def synthesize_to_file(self, reply: VoiceReply, out_path: str) -> dict:
        try:
            import edge_tts
        except ImportError:
            return {"ok": False, "spoken": False, "provider": self.name,
                    "language": reply.language,
                    "tts_voice": reply.tts_voice,
                    "error": ("edge-tts is not installed "
                              "(pip install edge-tts). No audio created.")}
        import asyncio

        async def _run():
            communicate = edge_tts.Communicate(reply.text,
                                               voice=reply.tts_voice)
            await communicate.save(out_path)

        try:
            asyncio.run(_run())
        except Exception as exc:
            return {"ok": False, "spoken": False, "provider": self.name,
                    "language": reply.language,
                    "tts_voice": reply.tts_voice,
                    "error": f"Speech synthesis failed: {exc}"}
        return {"ok": True, "spoken": False, "provider": self.name,
                "language": reply.language, "tts_voice": reply.tts_voice,
                "audio_path": out_path,
                "message": ("Audio file created. Playback on Basit's "
                            "laptop is verified there, not claimed here.")}

    def speak(self, reply: VoiceReply) -> dict:
        # Synthesis + OS playback is wired in the Windows client
        # (Phase 5); here we only produce the honest status.
        if not self.available():
            return NullTTS().speak(reply) | {"provider": self.name}
        return {"ok": False, "spoken": False, "provider": self.name,
                "language": reply.language, "tts_voice": reply.tts_voice,
                "error": ("Playback happens in the Windows client; "
                          "use synthesize_to_file for an audio file.")}
