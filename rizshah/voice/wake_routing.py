"""Wake-word routing wired into the HUD listener (v0.14.5).

Before this, the tray process listened like the open HUD: any
speech in the room became a command. Now the two states differ,
exactly as Basit asked ("Riz"/"Rizshah" bolo to enable ho jaye):

- HUD visible: always-listening as in v0.14.1 — speech itself is
  the command, no wake word needed. "Riz, ..." still works and
  the wake prefix is stripped; "Riz" alone just answers.
- HUD hidden in tray + wake word ON: sleeping. Only an utterance
  starting with "Riz"/"Rizshah" wakes RIZSHAH (HUD shows, the
  command after the wake word runs). Everything else is IGNORED:
  no bubble, no queue, no brain, no storage.
- "So jao" while visible: back to sleep + hide to tray (the HUD
  only hides when a tray actually exists).
- Wake word OFF in Settings: tray mode behaves like v0.14.4
  (any speech is a command and brings the HUD up).

Honest privacy limit, stated in Settings/docs: wake detection
is still transcript-based, so in tray mode a speech segment is
sent to Groq Whisper (Basit's own key, nothing saved) before the
wake word can be checked. Local/offline detection that keeps
audio on the laptop until the wake word is the next piece; this
module never claims otherwise. Fully closed with no tray
process = hears nothing.
"""
from __future__ import annotations

from dataclasses import dataclass

from .always_listen import is_stop_command
from .wake_word import (WAKE_ONLY_REPLY_ENGLISH,
                        WAKE_ONLY_REPLY_ROMAN_URDU, GateState,
                        WakeWordGate, is_sleep_phrase,
                        match_wake_word)

TRAY_TRANSCRIPT_LIMIT_ROMAN_URDU = (
    "Note: abhi wake word transcript se pehchana jata hai, is "
    "liye tray mode mein boli gayi awaaz pehle Groq Whisper ko "
    "jati hai (tumhari apni key, kuch save nahi hota), phir "
    "'Riz'/'Rizshah' check hota hai. Local/offline detection, "
    "jis mein awaaz wake word se pehle laptop se bahar na jaye, "
    "agla step hai.")

SLEEP_REPLY_ROMAN_URDU = (
    "Theek hai Basit, so raha hoon — tray mein rahunga. "
    "'Riz' ya 'Rizshah' bolo ge to jaag jaunga.")
SLEEP_NO_TRAY_REPLY_ROMAN_URDU = (
    "Basit, is system par tray nahi mila, is liye chhup kar "
    "sun nahi sakta — window band karne se main bilkul band "
    "ho jaunga aur kuch nahi sun sakunga. Is liye jaaga "
    "reh raha hoon.")


@dataclass(frozen=True)
class RouteDecision:
    # ignore | wake_only | command | stop | sleep
    action: str
    command: str = ""        # text to submit for "command"
    reply: str = ""          # spoken/shown reply, if any
    language: str = "roman_urdu"
    show_hud: bool = False
    hide_hud: bool = False   # sleep: hide only if tray exists


class WakeRouter:
    """Decides what one voice transcript means given HUD state.

    Pure logic (no Qt, no mic): the HUD feeds transcripts and
    visibility changes in and acts on the decision. Typed input
    never goes through here — typing is already addressed to
    RIZSHAH.
    """

    def __init__(self, enabled: bool = True,
                 awake_timeout: float = 30.0):
        self._gate = WakeWordGate(awake_timeout=awake_timeout,
                                  enabled=enabled)
        self._hud_visible = True

    @property
    def enabled(self) -> bool:
        return self._gate.state is not GateState.DISABLED

    @property
    def state(self) -> GateState:
        return self._gate.state

    @property
    def hud_visible(self) -> bool:
        return self._hud_visible

    def set_enabled(self, enabled: bool):
        if enabled:
            self._gate.enable()
            if self._hud_visible:
                self._wake_gate()
        else:
            self._gate.disable()

    def set_hud_visible(self, visible: bool):
        self._hud_visible = bool(visible)
        if not self.enabled:
            return
        if visible:
            self._wake_gate()
        elif self._gate.state is GateState.AWAKE:
            self._gate.sleep()

    def _wake_gate(self):
        # Showing the HUD is Basit addressing RIZSHAH directly:
        # awake without needing the wake word.
        if self._gate.state is GateState.SLEEPING:
            self._gate.on_transcript("Rizshah")

    def route(self, text: str,
              now: float | None = None) -> RouteDecision:
        cleaned = (text or "").strip()
        if not cleaned:
            return RouteDecision("ignore")
        match = match_wake_word(cleaned)
        english = bool(match and match.greeting
                       in ("hey", "hello", "hi"))
        language = "english" if english else "roman_urdu"

        if self._hud_visible or not self.enabled:
            # v0.14.1 behaviour: speech is the command. In tray
            # with wake word OFF the command still brings the
            # HUD up so approvals are never hidden.
            show = not self._hud_visible
            if is_sleep_phrase(cleaned) and self.enabled \
                    and self._hud_visible:
                self._gate.sleep()
                return RouteDecision(
                    "sleep", reply=SLEEP_REPLY_ROMAN_URDU,
                    hide_hud=True)
            if is_stop_command(cleaned) or (
                    match and is_stop_command(match.command)):
                return RouteDecision("stop", show_hud=show)
            if match is not None and match.wake_only:
                return RouteDecision(
                    "wake_only",
                    reply=(WAKE_ONLY_REPLY_ENGLISH if english
                           else WAKE_ONLY_REPLY_ROMAN_URDU),
                    language=language, show_hud=show)
            command = match.command if match else cleaned
            return RouteDecision("command", command=command,
                                 show_hud=show)

        # HUD hidden, wake word ON: sleeping until addressed.
        decision = self._gate.on_transcript(cleaned, now=now)
        if decision.action == "ignore":
            # Not addressed to RIZSHAH: no bubble/queue/brain.
            return RouteDecision("ignore")
        if decision.action == "sleep":
            return RouteDecision("sleep",
                                 reply=SLEEP_REPLY_ROMAN_URDU)
        # Woke up: HUD comes up and stays awake while visible.
        self._hud_visible = True
        if is_stop_command(decision.command):
            return RouteDecision("stop", show_hud=True)
        if not decision.command:
            return RouteDecision(
                "wake_only",
                reply=(WAKE_ONLY_REPLY_ENGLISH if english
                       else WAKE_ONLY_REPLY_ROMAN_URDU),
                language=language, show_hud=True)
        return RouteDecision("command", command=decision.command,
                             show_hud=True)

    def status_line(self) -> str:
        if not self.enabled:
            return ("Wake word band hai — tray mein bhi har "
                    "awaaz command banegi.")
        if self._hud_visible:
            return ("HUD khula hai — bas bolo, wake word ki "
                    "zaroorat nahi. 'So jao' bolo ge to tray "
                    "mein so jaunga.")
        return ("Tray mein so raha hoon — 'Riz' ya 'Rizshah' "
                "bolo to jaag jaunga, baqi baatein ignore "
                "karunga.")
