"""Wake word "Riz" / "Rizshah" (v0.14.3) — matcher + gate.

Basit (2026-12-28): "jab main 'Rizshah' ya 'Riz' bolun to ye
enable ho jaye." This module is the pure, unit-tested logic half:

- ``match_wake_word(text)`` recognises the wake word at the start
  of an utterance (optionally after a greeting) and returns the
  command that followed it, if any. Whole-token matching only, so
  "rizq", "Rizwan" or a name mentioned mid-sentence ("mera dost
  Riz hai") never wake it.
- ``WakeWordGate`` is the activation state machine the tray /
  always-listening layer will drive: DISABLED -> SLEEPING (only
  the wake word is acted on; everything else is ignored, never
  processed) -> AWAKE (commands pass through until an idle
  timeout or a sleep phrase) and PAUSED (privacy mute).

Honest limits, stated wherever this is surfaced: this is text
matching on a transcript. Local/offline wake detection, the tray
process and Windows autostart are separate pieces (see
docs/IDEAL_ASSISTANT_GAPS.md). If the app is fully closed with no
tray/background process running, it cannot hear anything — no
code here changes that. Wake accuracy on Basit's mic/room is
laptop-unverified until his own test.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from enum import Enum

from .transliterate import transliterate_urdu_to_roman

# Canonical wake words Basit chose. Variants are the spellings a
# speech recogniser plausibly returns for them; each variant is
# matched as a whole token, never as a substring.
_WAKE_VARIANTS = {
    "rizshah": "rizshah",
    "riz shah": "rizshah",
    "riz": "riz",
    "reez": "riz",
}

# Greetings that may precede the wake word: "oye Riz, ...",
# "sunno Rizshah ...", "hey Riz ...".
_GREETINGS = (
    "assalamualaikum", "assalam o alaikum", "salam", "oye", "oey",
    "sunno", "suno", "hey", "hello", "hi", "yaar",
)

# Phrases that put an awake gate back to sleep (wake-word only).
_SLEEP_PHRASES = {
    "so jao", "sojao", "sleep", "go to sleep", "sleep now",
    "wake word mode", "wake mode", "chup ho jao",
}

WAKE_ONLY_REPLY_ROMAN_URDU = "Ji Basit, sun raha hoon. Bolo, kya karna hai?"
WAKE_ONLY_REPLY_ENGLISH = "Yes Basit, I'm listening. What should I do?"

# Honest limit, for docs/UI copy. Never hide this.
CLOSED_APP_LIMIT_ROMAN_URDU = (
    "Agar RIZSHAH bilkul band ho aur tray mein bhi na chal raha "
    "ho to ye kuch nahi sun sakta — wake word ke liye background "
    "process chal raha hona zaroori hai.")
CLOSED_APP_LIMIT_ENGLISH = (
    "If RIZSHAH is fully closed with no tray/background process "
    "running, it cannot hear anything — the wake word needs a "
    "resident process.")


@dataclass(frozen=True)
class WakeMatch:
    wake_word: str          # canonical: "riz" or "rizshah"
    command: str            # what followed the wake word ("" if none)
    greeting: str = ""      # greeting that preceded it, if any

    @property
    def wake_only(self) -> bool:
        return not self.command


def _normalize(text: str) -> str:
    """Urdu script -> Roman, lower-case, punctuation -> spaces."""
    roman = transliterate_urdu_to_roman(text or "")
    cleaned = re.sub(r"[^a-z0-9 ]", " ", roman.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def match_wake_word(text: str) -> WakeMatch | None:
    """Match "Riz"/"Rizshah" at the start of an utterance.

    Returns the canonical wake word plus the remaining command
    text with its original casing/punctuation preserved (file
    names in a command must survive). Returns None when the wake
    word is absent, is only part of a longer word ("rizq"), or is
    mentioned mid-sentence rather than addressed to RIZSHAH.
    """
    roman = transliterate_urdu_to_roman(text or "")
    tokens = [(m.group(0).lower(), m.end())
              for m in re.finditer(r"[A-Za-z0-9]+", roman)]
    if not tokens:
        return None
    words = [word for word, _ in tokens]
    index = 0
    greeting = ""
    for candidate in _GREETINGS:
        parts = candidate.split()
        if words[:len(parts)] == parts:
            if len(words) == len(parts):
                return None  # greeting alone never wakes
            greeting = candidate
            index = len(parts)
            break
    # Longest variant first so "riz shah" wins over "riz".
    for variant in sorted(_WAKE_VARIANTS, key=len, reverse=True):
        parts = variant.split()
        if words[index:index + len(parts)] == parts:
            end = tokens[index + len(parts) - 1][1]
            command = roman[end:].strip(" \t,.:;!?-")
            return WakeMatch(_WAKE_VARIANTS[variant], command,
                             greeting)
    return None


def is_sleep_phrase(text: str) -> bool:
    match = match_wake_word(text)
    body = match.command if match else _normalize(text)
    return body in _SLEEP_PHRASES


class GateState(Enum):
    DISABLED = "disabled"   # wake word off entirely
    SLEEPING = "sleeping"   # resident; only wake word acted on
    AWAKE = "awake"         # commands pass through
    PAUSED = "paused"       # privacy mute; nothing acted on


@dataclass(frozen=True)
class GateDecision:
    action: str             # wake | command | sleep | ignore
    state: GateState        # state after this decision
    command: str = ""       # command text for wake/command
    wake_word: str = ""


class WakeWordGate:
    """Activation state machine for wake-word mode.

    Privacy contract: in SLEEPING, non-wake utterances are
    ignored by this gate — the caller must not send them to the
    brain, tools or storage. In PAUSED/DISABLED nothing is acted
    on at all. AWAKE expires back to SLEEPING after
    ``awake_timeout`` idle seconds (checked via ``tick`` or the
    next transcript); activity extends the window.
    """

    def __init__(self, awake_timeout: float = 30.0,
                 enabled: bool = True):
        self.awake_timeout = awake_timeout
        self._state = (GateState.SLEEPING if enabled
                       else GateState.DISABLED)
        self._awake_since: float | None = None
        self._last_activity: float | None = None

    @property
    def state(self) -> GateState:
        return self._state

    # -- explicit controls ----------------------------------------
    def enable(self):
        if self._state is GateState.DISABLED:
            self._state = GateState.SLEEPING

    def disable(self):
        self._state = GateState.DISABLED
        self._awake_since = self._last_activity = None

    def pause(self):
        if self._state in (GateState.SLEEPING, GateState.AWAKE):
            self._state = GateState.PAUSED
            self._awake_since = self._last_activity = None

    def resume(self):
        if self._state is GateState.PAUSED:
            self._state = GateState.SLEEPING

    def sleep(self):
        if self._state is GateState.AWAKE:
            self._state = GateState.SLEEPING
            self._awake_since = self._last_activity = None

    # -- timing -----------------------------------------------------
    def tick(self, now: float | None = None) -> GateState:
        """Apply the awake idle timeout; returns current state."""
        now = time.monotonic() if now is None else now
        if self._state is GateState.AWAKE and \
                self._last_activity is not None and \
                now - self._last_activity >= self.awake_timeout:
            self.sleep()
        return self._state

    def note_activity(self, now: float | None = None):
        """Extend the awake window (e.g. while speaking/working)."""
        if self._state is GateState.AWAKE:
            self._last_activity = (time.monotonic()
                                   if now is None else now)

    # -- transcripts ------------------------------------------------
    def on_transcript(self, text: str,
                      now: float | None = None) -> GateDecision:
        now = time.monotonic() if now is None else now
        self.tick(now)
        if self._state in (GateState.DISABLED, GateState.PAUSED):
            return GateDecision("ignore", self._state)
        match = match_wake_word(text)
        if self._state is GateState.SLEEPING:
            if match is None:
                # Not addressed to RIZSHAH: ignore completely.
                return GateDecision("ignore", self._state)
            self._state = GateState.AWAKE
            self._awake_since = self._last_activity = now
            return GateDecision("wake", self._state,
                                command=match.command,
                                wake_word=match.wake_word)
        # AWAKE
        if is_sleep_phrase(text):
            self.sleep()
            return GateDecision("sleep", self._state)
        self._last_activity = now
        if match is not None:
            # Re-addressed while awake: strip the wake word and
            # treat the rest as the command (may be wake-only).
            return GateDecision("wake", self._state,
                                command=match.command,
                                wake_word=match.wake_word)
        return GateDecision("command", self._state,
                            command=(text or "").strip())

    def status_line(self, language: str = "roman_urdu") -> str:
        """Honest one-line status for HUD/docs; never overclaims."""
        if language == "english":
            lines = {
                GateState.DISABLED: "Wake word off.",
                GateState.SLEEPING: (
                    "Waiting for 'Riz' or 'Rizshah'. "
                    + CLOSED_APP_LIMIT_ENGLISH),
                GateState.AWAKE: "Awake — listening for your command.",
                GateState.PAUSED: "Paused — microphone not acted on.",
            }
        else:
            lines = {
                GateState.DISABLED: "Wake word band hai.",
                GateState.SLEEPING: (
                    "'Riz' ya 'Rizshah' ka intezaar hai. "
                    + CLOSED_APP_LIMIT_ROMAN_URDU),
                GateState.AWAKE: "Jaag gaya hoon — command sun raha hoon.",
                GateState.PAUSED: "Pause hai — mic par kuch nahi hoga.",
            }
        return lines[self._state]
