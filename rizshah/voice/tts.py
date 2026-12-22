"""Voice reply layer: language-mirrored TTS payloads.

Basit's rule: Roman Urdu in -> Roman Urdu voice out. The payload always
carries the correct language + voice. Actual audio synthesis needs the
optional edge-tts package and a speaker; on this build server nothing is
played or heard, and the code says so honestly instead of pretending.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..core.language import ENGLISH, ROMAN_URDU, URDU_SCRIPT, reply_language

# Spoken replies are capped (v0.14.1): Basit said long answers keep
# speaking and he cannot get a word in. Voice speaks a concise
# version; the full text always stays in the chat bubble.
SPOKEN_MAX_CHARS = 280
SPOKEN_MAX_SENTENCES = 3
_TRUNCATED_NOTE = {
    ROMAN_URDU: "Baqi tafseel chat mein hai.",
    URDU_SCRIPT: "Baqi tafseel chat mein hai.",
    ENGLISH: "The rest is in the chat.",
}
_SENTENCE_RE = re.compile(r"[^.!?…\n]+[.!?…]*", re.S)


def split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in _SENTENCE_RE.findall(text or "")]
    return [p for p in parts if p]


def spoken_text(text: str, language: str,
                max_chars: int = SPOKEN_MAX_CHARS,
                max_sentences: int = SPOKEN_MAX_SENTENCES
                ) -> tuple[str, bool]:
    """(text_to_speak, was_truncated). Cuts at a sentence boundary
    within ~max_chars / max_sentences; a single over-long sentence
    is cut at a word boundary. Truncation adds a short note that
    the rest is in chat, in Basit's language."""
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    if not clean:
        return "", False
    sentences = split_sentences(clean)
    if len(clean) <= max_chars and len(sentences) <= max_sentences:
        return clean, False
    note = _TRUNCATED_NOTE.get(reply_language(language),
                               _TRUNCATED_NOTE[ENGLISH])
    budget = max(40, max_chars - len(note) - 1)
    chosen: list[str] = []
    total = 0
    for sentence in sentences[:max_sentences]:
        extra = len(sentence) + (1 if chosen else 0)
        if chosen and total + extra > budget:
            break
        if not chosen and len(sentence) > budget:
            cut = sentence[:budget].rsplit(" ", 1)[0].rstrip(",;:")
            chosen.append(cut + ".")
            total = len(chosen[0])
            break
        chosen.append(sentence)
        total += extra
    if not chosen:  # pragma: no cover - defensive
        chosen = [clean[:budget].rsplit(" ", 1)[0] + "."]
    return " ".join(chosen) + " " + note, True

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
    text: str              # concise text actually spoken (capped)
    language: str          # roman_urdu | english
    tts_voice: str
    spoken: bool = False   # True only after real synthesis/playback
    truncated: bool = False
    full_text: str = ""    # complete reply (chat bubble keeps this)

    def to_dict(self) -> dict:
        return {"text": self.text, "language": self.language,
                "tts_voice": self.tts_voice, "spoken": self.spoken,
                "truncated": self.truncated,
                "full_text": self.full_text or self.text}


def make_voice_reply(text: str, language: str) -> VoiceReply:
    lang = reply_language(language)
    speak, truncated = spoken_text(text, lang)
    return VoiceReply(text=speak, language=lang,
                      tts_voice=voice_for_language(lang),
                      truncated=truncated, full_text=text or "")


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
