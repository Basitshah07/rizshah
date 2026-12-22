"""Pure HUD helpers (v0.12): core state machine, chat formatting,
mode-panel content. No Qt imports, so all of it is unit-testable on
any machine; hud.py only renders what these functions decide.
"""
from __future__ import annotations

import html
from enum import Enum


class CoreState(Enum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    ERROR = "error"


# Which transitions the HUD allows. Anything -> IDLE/ERROR is always
# safe (recovery); LISTENING only from IDLE/ERROR so a second mic
# press can never stack recordings.
_ALLOWED = {
    CoreState.IDLE: {CoreState.LISTENING, CoreState.THINKING,
                     CoreState.SPEAKING, CoreState.ERROR, CoreState.IDLE},
    CoreState.LISTENING: {CoreState.THINKING, CoreState.IDLE,
                          CoreState.ERROR},
    CoreState.THINKING: {CoreState.SPEAKING, CoreState.IDLE,
                         CoreState.ERROR, CoreState.THINKING},
    CoreState.SPEAKING: {CoreState.IDLE, CoreState.ERROR,
                         CoreState.THINKING, CoreState.LISTENING},
    CoreState.ERROR: {CoreState.IDLE, CoreState.LISTENING,
                      CoreState.THINKING, CoreState.ERROR},
}

STATE_COLORS = {
    CoreState.IDLE: "#22D3EE",       # cyan
    CoreState.LISTENING: "#34D399",  # green pulse
    CoreState.THINKING: "#FBBF24",   # amber, rings spin faster
    CoreState.SPEAKING: "#38BDF8",   # sky, waveform dances
    CoreState.ERROR: "#F87171",      # red flash, then back to idle
}

STATE_LABELS = {
    CoreState.IDLE: "CORE ONLINE",
    CoreState.LISTENING: "SUN RAHA HOON… bolo Basit",
    CoreState.THINKING: "SOCH RAHA HOON…",
    CoreState.SPEAKING: "BOL RAHA HOON",
    CoreState.ERROR: "MASLA AA GAYA — detail chat mein hai",
}

# Ring spin speed multiplier per state (thinking visibly faster).
STATE_SPIN = {
    CoreState.IDLE: 1.0,
    CoreState.LISTENING: 1.6,
    CoreState.THINKING: 3.2,
    CoreState.SPEAKING: 1.8,
    CoreState.ERROR: 0.4,
}


class CoreStateMachine:
    def __init__(self):
        self.state = CoreState.IDLE
        self.history = [CoreState.IDLE]

    def can(self, target: CoreState) -> bool:
        return target in _ALLOWED[self.state]

    def transition(self, target: CoreState) -> bool:
        """Move if allowed; return whether the move happened."""
        if not self.can(target):
            return False
        self.state = target
        self.history.append(target)
        return True

    @property
    def color(self) -> str:
        return STATE_COLORS[self.state]

    @property
    def label(self) -> str:
        return STATE_LABELS[self.state]

    @property
    def spin(self) -> float:
        return STATE_SPIN[self.state]


QUICK_CHIPS = [
    ("👁 SCREEN", "screen dekho"),
    ("System info", "system info dikhao"),
    ("Downloads organize", "downloads organize karo"),
    ("Screenshot", "screenshot lo"),
    ("Recent files", "recent files dikhao"),
    ("Chal rahe program", "chal rahe program dikhao"),
    ("Aaj ka khulasa", "aaj ka khulasa do"),
]

MODES = ("CORE", "CODE", "VOICE", "FILES", "SAFETY")


def escape_text(text: str) -> str:
    return html.escape(text or "").replace("\n", "<br>")


def bubble_html(role: str, text: str, time_label: str = "") -> str:
    """One chat bubble as rich text. role: 'basit' | 'rizshah' | 'system'."""
    safe = escape_text(text)
    stamp = (f' <span style="color:#64748B;font-size:10px;">'
             f'{html.escape(time_label)}</span>') if time_label else ""
    if role == "basit":
        return (f'<div style="text-align:right;">'
                f'<span style="color:#67E8F9;font-size:10px;'
                f'letter-spacing:1px;">BASIT</span>{stamp}<br>'
                f'<span style="color:#F0F9FF;font-size:14px;">'
                f'{safe}</span></div>')
    if role == "system":
        return (f'<div style="text-align:center;">'
                f'<span style="color:#FBBF24;font-size:12px;">'
                f'{safe}</span></div>')
    return (f'<div style="text-align:left;">'
            f'<span style="color:#22D3EE;font-size:10px;'
            f'letter-spacing:1px;">RIZSHAH</span>{stamp}<br>'
            f'<span style="color:#E0F2FE;font-size:14px;">'
            f'{safe}</span></div>')


_TYPING_FRAMES = ("Soch raha hoon", "Soch raha hoon.",
                  "Soch raha hoon..", "Soch raha hoon...")


def typing_indicator(frame: int) -> str:
    return _TYPING_FRAMES[frame % len(_TYPING_FRAMES)]


def _brain_line(ai_status) -> str:
    """CORE panel brain status (v0.13.1): reflects the last LIVE
    test/reply, never mere key presence."""
    ai = ai_status or {}
    label = ai.get("label", "LLM")
    model = ai.get("model", "")
    masked = ai.get("masked_key", "")
    state = ai.get("brain_state") or (
        "connected" if ai.get("brain_connected") else "no_key")
    if state == "connected":
        return (f"Brain: CONNECTED ✓ {label} • {model} • key "
                f"{masked} — live test pass, kuch bhi samajhta hai")
    if state == "key_rejected":
        code = ai.get("last_test_status")
        code = f" (HTTP {code})" if code is not None else ""
        return (f"Brain: NOT CONNECTED ✗ {label} ne key reject kar "
                f"di{code} • key {masked} — SETTINGS mein nayi key "
                "lagao (console.groq.com/keys se poori copy karke)")
    if state == "blocked":
        code = ai.get("last_test_status")
        code = f" (HTTP {code})" if code is not None else ""
        return (f"Brain: NOT CONNECTED ✗ {label} tak request rok "
                f"di gayi{code} • key {masked} — key ka masla "
                "nahi lagta (Cloudflare/region), SETTINGS mein "
                "Test + Copy diagnostic karo")
    if state == "test_failed":
        return (f"Brain: NOT CONNECTED ✗ {label} • {model} • key "
                f"{masked} — aakhri test fail hua "
                f"({ai.get('last_test_kind') or 'error'}), SETTINGS "
                "mein Test Connection dobara dabao")
    if state == "not_tested":
        return (f"Brain: key lagi hai ({label} • {model} • key "
                f"{masked}) lekin is session mein live test nahi "
                "hua — pehli baat-cheet ya SETTINGS ke Test se "
                "confirm hoga")
    return ("Brain: sirf prebuilt commands — SETTINGS mein free Groq "
            "key lagao, phir har baat samjhega")


def mode_content(mode: str, status: dict) -> str:
    """Real content for each mode panel — never placeholder text.

    status keys (all optional): version, voice_status (dict from
    voice.live.voice_dependency_status), muted, approved_folders,
    last_intent, last_status, memory_enabled.
    """
    version = status.get("version", "")
    if mode == "CORE":
        lines = [
            f"RIZSHAH v{version} — Shah's Virtual Intelligent System",
            _brain_line(status.get("ai_status")),
            "Har command permission check se guzarta hai.",
            f"Last intent: {status.get('last_intent') or '—'}",
            f"Last status: {status.get('last_status') or '—'}",
            "Command likho ya mic se bolo — Roman Urdu ya English.",
        ]
        return "\n".join(lines)
    if mode == "CODE":
        return (
            "Live code stream left panel mein chal raha hai.\n"
            "Ye visual effect hai (tumhari direction) — asal code "
            "background core mein chalta hai, screen par fake "
            "execution nahi dikhaya jata.\n"
            "Har tool call: registry validate -> permission check "
            "-> executor -> verify -> audit log.")
    if mode == "VOICE":
        voice = status.get("voice_status") or {}
        def mark(ok):
            return "ready" if ok else "NOT installed in this build"
        return "\n".join([
            "Always-listening: " + (
                "ON — bas bolo, button dabane ki zaroorat nahi."
                if status.get("listening_on", True) else
                "OFF — SUN RAHA button se on karo."),
            "Privacy: awaaz sirf tab Groq Whisper ko jati hai "
            "jab tum bolo; recording disk par save nahi hoti. "
            "Sunna band = mic bilkul off.",
            "Barge-in: " + (
                "ON — mere bolte waqt bolo ge to main ruk kar "
                "sununga (headphones par sab se reliable)."
                if status.get("barge_in_enabled", True) else
                "OFF — rokne ke liye ⏹ RUKO button dabao."),
            f"SpeechRecognition: {mark(voice.get('speech_recognition'))}",
            f"PyAudio (microphone): {mark(voice.get('pyaudio'))}",
            f"edge-tts (voice reply): {mark(voice.get('edge_tts'))}",
            "Sunna: Groq Whisper (whisper-large-v3, Urdu pinned) "
            "— saaf Urdu recognition; key na ho/fail ho to Google "
            "Web Speech fallback (internet chahiye).",
            "Screen: 'screen dekho' ya 👁 SCREEN chip = ek dafa "
            "analysis. 👁 LIVE WATCH ON = har ~3s frame, sirf "
            "change par analyze (free quota guard) — true video "
            "nahi hai.",
            "Bolna: Roman Urdu -> ur-PK-AsadNeural, English -> "
            "en-GB-RyanNeural.",
            f"Voice reply: {'muted' if status.get('muted') else 'on'}"
            " (speaker button se badlo).",
        ])
    if mode == "FILES":
        folders = status.get("approved_folders") or []
        folder_lines = [f"• {f}" for f in folders] or \
            ["• (home folder — default)"]
        return "\n".join(
            ["Approved folders (file tools sirf in ke andar):"]
            + folder_lines
            + ["Copy/move/rename: preview + tumhari approval + undo.",
               "Permanent delete: kabhi automatic nahi."])
    if mode == "SAFETY":
        return "\n".join([
            "Permission Shield",
            "• Level 1: low risk, auto jab enabled ho",
            "• Level 2: preview + tumhari approval",
            "• Level 3: explicit confirmation",
            "• Permanent delete / arbitrary shell: NEVER automatic",
            "• Passwords/banking/OTP screens: automation refused, "
            "approval ke bawajood",
            "• Screen sirf tumhare command/toggle par dekhta hai; "
            "LIVE WATCH default OFF, frame disk par save nahi hota",
            "• Screen action: pehle steps ki approval, final Send "
            "ki alag approval, STOP button hamesha available",
            "• Secrets memory mein store nahi hote",
            f"Memory: {'enabled' if status.get('memory_enabled', True) else 'disabled'}"
            " (SQLite, local)",
        ])
    return mode_content("CORE", status)
