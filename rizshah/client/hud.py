"""RIZSHAH Jarvis Arc Reactor HUD (PySide6) — v0.12, Design 1.

Basit selected this design on 2026-12-22 after rejecting v0.11.1
(unresponsive, voice placeholder, weak UI). This rewrite fixes all
three for real:
- Commands run on a QThread worker; the UI never freezes, feedback
  (bubble + THINKING state + typing indicator) is instant.
- Always-listening voice (v0.14.1): no mic button, VAD
  captures speech automatically; barge-in stops TTS
  are spoken with edge-tts (see rizshah/voice/live.py). Failures show
  the exact reason in chat — never silence, never placeholder text.
- Premium glass HUD: layered translucent panels, detailed
  counter-rotating arc-reactor core with particles, state colors,
  animated waveform, syntax-colored code stream, chat bubbles.

The code stream is a VISUAL EFFECT ONLY (Basit's direction) — real
code runs in the background core, never as fake on-screen execution.

Status honesty: syntax-checked on the Linux build server; GUI visual,
microphone and TTS audio can only be verified on Basit's Windows
laptop after the CI build.
"""
from __future__ import annotations

import math
import random
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
    from PySide6.QtGui import (QAction, QColor, QFont, QIcon,
                               QLinearGradient, QPainter, QPen,
                               QRadialGradient)
    from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox,
                                   QDialog, QFrame, QHBoxLayout,
                                   QLabel, QLineEdit, QMainWindow,
                                   QMenu, QMessageBox, QPushButton,
                                   QScrollArea, QSizePolicy,
                                   QSystemTrayIcon, QTextEdit,
                                   QVBoxLayout, QWidget)
except ImportError as exc:  # clear, honest failure
    raise SystemExit(
        "RIZSHAH HUD needs PySide6:  pip install PySide6\n"
        f"(import error: {exc})") from exc

from .. import __version__
from ..app import Rizshah
from ..ai.config import (PROVIDERS, AIConfig, clean_api_key,
                         config_dir, database_path,
                         connection_error_text, diagnostic_line,
                         setup_hint_text, validate_key)
from ..voice.live import (LiveVoiceInput, LiveVoiceOutput,
                          VoiceUnavailable, voice_dependency_status)
from ..voice.always_listen import (AlwaysListener,
                                     is_hallucination,
                                     is_stop_command)
from ..voice.whisper import WhisperVoiceInput
from ..voice.wake_routing import (SLEEP_NO_TRAY_REPLY_ROMAN_URDU,
                                  TRAY_TRANSCRIPT_LIMIT_ROMAN_URDU,
                                  WakeRouter)
from .autostart import (CLOSED_APP_LIMIT_ROMAN_URDU,
                        autostart_status_text, decide_close,
                        starts_in_tray)
from .scheduler_tick import TICK_INTERVAL_MS, run_scheduler_tick
from .single_instance import (ALREADY_RUNNING_ROMAN_URDU,
                              acquire_single_instance,
                              second_launch_action)
from .chat_format import (MODES, QUICK_CHIPS, CoreState,
                          CoreStateMachine, bubble_html, mode_content,
                          typing_indicator)

CODE_LINES = [
    "class RizshahBrain:",
    "    intent = detect(user_voice)  # ur-PK -> Roman",
    "    plan = planner.build(intent)",
    "    for step in plan.steps:",
    "        tool = registry.validate(step)",
    "        permission.check(tool.risk)",
    "        if tool.risk >= 2: await basit.approve()",
    "        result = executor.run(tool)",
    "        verify(result)  # done, with evidence",
    "    memory.save('task complete')",
    "    speak('Basit, kaam ho gaya.', voice='ur-PK')",
    "",
    "core.state = LISTENING  # always listening, VAD on",
    "waveform.pulse(amplitude=voice.level)",
    "rings.rotate(counter=True, speed=state.spin)",
    "audit.log(event='command', intent=intent.name)",
]

STYLE = """
QMainWindow { background: #010409; }
QWidget { color: #E0F2FE; font-family: 'Segoe UI', sans-serif; }
QLabel#logo { font-size: 30px; font-weight: 900; letter-spacing: 5px;
    color: #F0F9FF; }
QLabel#sub { color: #67E8F9; font-size: 10px; letter-spacing: 2px; }
QLabel#panelTitle { color: #67E8F9; font-size: 11px; font-weight: 700;
    letter-spacing: 2px; }
QLabel#clock { color: #F0F9FF; font-size: 20px; font-weight: 700; }
QLabel#date { color: #7DD3FC; font-size: 10px; letter-spacing: 1px; }
QLabel#stateLabel { font-size: 13px; font-weight: 700;
    letter-spacing: 2px; }
QLabel#modeInfo { color: #BAE6FD; font-size: 12px; }
QTextEdit { background: rgba(2, 12, 27, 160); border: 1px solid #164E63;
    border-radius: 12px; color: #7DD3FC;
    font-family: Consolas, 'Courier New', monospace; font-size: 12px;
    padding: 8px; }
QLineEdit { background: rgba(2, 12, 27, 200);
    border: 1px solid #155E75; border-radius: 16px; padding: 13px 16px;
    color: #F0F9FF; font-size: 15px; selection-background-color: #0891B2; }
QLineEdit:focus { border: 1px solid #22D3EE; }
QPushButton { background: rgba(8, 47, 73, 140);
    border: 1px solid #155E75; color: #A5F3FC; border-radius: 14px;
    padding: 9px 14px; font-weight: 600; }
QPushButton:hover { background: #0891B2; color: white;
    border: 1px solid #22D3EE; }
QPushButton:disabled { background: rgba(15, 23, 42, 140);
    color: #475569; border: 1px solid #1E293B; }
QPushButton#modeActive { background: #0E7490; color: white;
    border: 1px solid #22D3EE; }
QPushButton#mic { border-radius: 26px; font-size: 13px;
    font-weight: 800; letter-spacing: 1px; padding: 12px 18px; }
QPushButton#micSpeaking { border-radius: 26px; font-size: 13px;
    font-weight: 800; padding: 12px 18px; background: #7F1D1D;
    color: #FECACA; border: 1px solid #EF4444; }
QPushButton#micListening { border-radius: 26px; font-size: 13px;
    font-weight: 800; background: #065F46; color: white;
    border: 2px solid #34D399; padding: 12px 18px; }
QPushButton#send { border-radius: 16px; font-size: 14px;
    font-weight: 800; background: #0E7490; color: white;
    border: 1px solid #22D3EE; padding: 12px 22px; }
QPushButton#chip { border-radius: 12px; padding: 6px 12px;
    font-size: 12px; }
QScrollArea { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #164E63; border-radius: 4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0; }
QMessageBox { background: #020617; }
QMessageBox QLabel { color: #E0F2FE; font-size: 14px; }
"""


def _karachi_now() -> datetime:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Asia/Karachi"))
    except Exception:
        # Pakistan is UTC+5 year-round (no DST): exact fallback.
        return datetime.now(timezone(timedelta(hours=5)))


def _syntax_html(line: str) -> str:
    """Tiny syntax highlighter for the visual code stream."""
    import html as _html
    safe = _html.escape(line)
    safe = re.sub(r"(#.*)$",
                  r'<span style="color:#475569;">\1</span>', safe)
    safe = re.sub(r"('[^']*')",
                  r'<span style="color:#FDE68A;">\1</span>', safe)
    safe = re.sub(r"\b(class|for|in|if|await|return|import)\b",
                  r'<span style="color:#F472B6;">\1</span>', safe)
    safe = re.sub(r"\b(detect|build|validate|check|run|verify|save|"
                  r"speak|approve|pulse|rotate|log)\b",
                  r'<span style="color:#67E8F9;">\1</span>', safe)
    return safe.replace(" ", "&nbsp;")


class BackgroundWidget(QWidget):
    """Deep-space gradient + faint grid + radial glow behind panels."""

    def paintEvent(self, event):  # noqa: N802 - Qt API
        painter = QPainter(self)
        gradient = QLinearGradient(0, 0, self.width(), self.height())
        gradient.setColorAt(0.0, QColor("#010409"))
        gradient.setColorAt(0.55, QColor("#02101F"))
        gradient.setColorAt(1.0, QColor("#010409"))
        painter.fillRect(self.rect(), gradient)
        glow = QRadialGradient(self.width() / 2, self.height() * 0.42,
                               self.width() * 0.42)
        glow.setColorAt(0.0, QColor(34, 211, 238, 42))
        glow.setColorAt(1.0, QColor(34, 211, 238, 0))
        painter.fillRect(self.rect(), glow)
        painter.setPen(QPen(QColor(34, 211, 238, 14), 1))
        step = 44
        for x in range(0, self.width(), step):
            painter.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), step):
            painter.drawLine(0, y, self.width(), y)


class GlassPanel(QFrame):
    """Translucent panel with a glowing double border."""

    def paintEvent(self, event):  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(1, 1, -2, -2)
        painter.setBrush(QColor(2, 16, 32, 168))
        painter.setPen(QPen(QColor(34, 211, 238, 90), 1))
        painter.drawRoundedRect(rect, 16, 16)
        inner = rect.adjusted(3, 3, -3, -3)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(103, 232, 249, 36), 1))
        painter.drawRoundedRect(inner, 13, 13)


class CoreWidget(QWidget):
    """Arc-reactor core: tick ring, counter-rotating arcs, orbiting
    particles, pulsing gradient orb. Color/speed follow CoreState."""

    def __init__(self, state_machine: CoreStateMachine, parent=None):
        super().__init__(parent)
        self._sm = state_machine
        self.setMinimumSize(300, 300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._angle = 0.0
        self._pulse = 0.0
        rng = random.Random(7)
        self._particles = [
            (rng.uniform(0, 360), rng.uniform(0.86, 1.0),
             rng.uniform(0.4, 1.4), rng.uniform(1.2, 2.6))
            for _ in range(46)]
        timer = QTimer(self)
        timer.timeout.connect(self._tick)
        timer.start(33)

    def _tick(self):
        self._angle = (self._angle + 1.6 * self._sm.spin) % 360
        self._pulse += 0.09 * (1.6 if self._sm.state
                                is CoreState.LISTENING else 1.0)
        self.update()

    def paintEvent(self, event):  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        cx, cy = self.width() / 2, self.height() / 2
        base = min(self.width(), self.height()) / 2 - 10
        color = QColor(self._sm.color)

        # Outer glow halo
        halo = QRadialGradient(cx, cy, base * 1.08)
        halo.setColorAt(0.55, QColor(color.red(), color.green(),
                                     color.blue(), 0))
        halo.setColorAt(0.82, QColor(color.red(), color.green(),
                                     color.blue(), 46))
        halo.setColorAt(1.0, QColor(color.red(), color.green(),
                                    color.blue(), 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(int(cx - base * 1.08), int(cy - base * 1.08),
                            int(base * 2.16), int(base * 2.16))

        # Tick ring (60 ticks, every 5th longer)
        for i in range(60):
            ang = math.radians(i * 6 + self._angle * 0.25)
            long_tick = i % 5 == 0
            r1 = base * (0.93 if long_tick else 0.96)
            r2 = base * 0.995
            alpha = 200 if long_tick else 90
            painter.setPen(QPen(QColor(color.red(), color.green(),
                                       color.blue(), alpha),
                                2 if long_tick else 1))
            painter.drawLine(int(cx + r1 * math.cos(ang)),
                             int(cy + r1 * math.sin(ang)),
                             int(cx + r2 * math.cos(ang)),
                             int(cy + r2 * math.sin(ang)))

        # Counter-rotating arcs with gaps
        arcs = [(0.88, 5, self._angle, 250),
                (0.79, 2, -self._angle * 1.7, 300),
                (0.70, 4, self._angle * 0.8 + 120, 210),
                (0.61, 1, -self._angle * 2.3, 320)]
        for radius_f, width, start, span in arcs:
            r = base * radius_f
            glow_pen = QPen(QColor(color.red(), color.green(),
                                   color.blue(), 60), width + 5)
            glow_pen.setCapStyle(Qt.RoundCap)
            painter.setPen(glow_pen)
            painter.drawArc(int(cx - r), int(cy - r), int(r * 2),
                            int(r * 2), int(start * 16), int(span * 16))
            pen = QPen(color, width)
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.drawArc(int(cx - r), int(cy - r), int(r * 2),
                            int(r * 2), int(start * 16), int(span * 16))

        # Orbiting particles
        painter.setPen(Qt.NoPen)
        for start_ang, radius_f, speed, size in self._particles:
            ang = math.radians(start_ang + self._angle * speed)
            r = base * radius_f
            painter.setBrush(QColor(color.red(), color.green(),
                                    color.blue(), 170))
            painter.drawEllipse(
                int(cx + r * math.cos(ang) - size),
                int(cy + r * math.sin(ang) - size),
                int(size * 2), int(size * 2))

        # Pulsing orb with radial gradient
        pulse_amp = 0.10 if self._sm.state is CoreState.LISTENING \
            else 0.05
        orb_r = base * 0.46 * (1 + pulse_amp * math.sin(self._pulse))
        orb = QRadialGradient(cx - orb_r * 0.3, cy - orb_r * 0.3,
                              orb_r * 1.5)
        orb.setColorAt(0.0, QColor("#ECFEFF"))
        orb.setColorAt(0.35, color)
        orb.setColorAt(1.0, QColor(8, 47, 73, 235))
        painter.setBrush(orb)
        painter.drawEllipse(int(cx - orb_r), int(cy - orb_r),
                            int(orb_r * 2), int(orb_r * 2))
        painter.setPen(QPen(QColor(236, 254, 255, 200), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(int(cx - orb_r), int(cy - orb_r),
                            int(orb_r * 2), int(orb_r * 2))
        font = QFont("Segoe UI", max(11, int(base * 0.11)),
                     QFont.Weight.Black)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3)
        painter.setFont(font)
        painter.setPen(QColor("#082F49"))
        painter.drawText(self.rect(), Qt.AlignCenter, "RIZSHAH")


class WaveformWidget(QWidget):
    """Animated voice bars; amplitude follows the core state."""

    BARS = 36

    def __init__(self, state_machine: CoreStateMachine, parent=None):
        super().__init__(parent)
        self._sm = state_machine
        self.setMinimumHeight(46)
        self.setMaximumHeight(58)
        self._phase = 0.0
        rng = random.Random(11)
        self._seeds = [rng.uniform(0.5, 1.0) for _ in range(self.BARS)]
        timer = QTimer(self)
        timer.timeout.connect(self._tick)
        timer.start(50)

    def _tick(self):
        self._phase += 0.35
        self.update()

    def _amplitude(self) -> float:
        return {CoreState.IDLE: 0.16, CoreState.LISTENING: 0.95,
                CoreState.THINKING: 0.45, CoreState.SPEAKING: 0.85,
                CoreState.ERROR: 0.08}[self._sm.state]

    def paintEvent(self, event):  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        color = QColor(self._sm.color)
        slot = self.width() / self.BARS
        bar_w = max(3.0, slot * 0.52)
        mid = self.height() / 2
        amp = self._amplitude()
        painter.setPen(Qt.NoPen)
        for i, seed in enumerate(self._seeds):
            wave = abs(math.sin(self._phase + i * 0.55)) * seed
            h = max(3.0, wave * amp * (self.height() - 8))
            x = i * slot + (slot - bar_w) / 2
            painter.setBrush(QColor(color.red(), color.green(),
                                    color.blue(), 215))
            painter.drawRoundedRect(int(x), int(mid - h / 2),
                                    int(bar_w), int(h), 3, 3)


class CommandWorker(QThread):
    """Runs agent.handle / approve_task off the UI thread."""
    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(self, agent, text=None, task_id=None,
                 conversation_id=None, parent=None):
        super().__init__(parent)
        self._agent = agent
        self._text = text
        self._task_id = task_id
        self._conversation_id = conversation_id

    def run(self):
        try:
            if self._task_id is not None:
                output = self._agent.approve_task(
                    self._task_id, explicit_confirm=True)
                output = {"reply": output.get("reply", ""),
                          "language": output.get("language", "english"),
                          "reply_language": output.get("language",
                                                       "english"),
                          "intent": "(approved task)",
                          "task_id": self._task_id,
                          "result": {"status": output.get("status", ""),
                                     "summary": (output.get("result")
                                                 or {}).get("summary",
                                                            "")}}
            else:
                output = self._agent.handle(
                    self._text,
                    conversation_id=self._conversation_id)
            self.finished_ok.emit(output)
        except Exception as exc:  # never silent, never freeze
            self.failed.emit(f"{exc.__class__.__name__}: {exc}")


class VoiceWorker(QThread):
    """Transcribe one always-listening utterance (captured PCM)
    off the UI thread. heard(text, raw_heard, provider) powers
    the "Maine suna: ..." bubble."""
    heard = Signal(str, str, str)
    failed = Signal(str)

    def __init__(self, voice_input, pcm: bytes, parent=None):
        super().__init__(parent)
        self._voice_input = voice_input
        self._pcm = pcm

    def run(self):
        try:
            transcript = self._voice_input.transcribe_pcm(self._pcm)
            self.heard.emit(transcript.text,
                            getattr(transcript, "heard", "")
                            or transcript.text,
                            transcript.provider)
        except VoiceUnavailable as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(
                f"Voice samajh nahi aayi ({exc.__class__.__name__}: "
                f"{exc}). Dobara bolo ya likh do.")


class _VoiceSignals(QObject):
    """Bridge: listener thread -> UI thread (queued signals)."""
    utterance = Signal(bytes)
    barge = Signal()
    error = Signal(str)


class WatchWorker(QThread):
    """One LIVE WATCH poll (capture+diff+maybe vision) off UI."""
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, agent, force=False, parent=None):
        super().__init__(parent)
        self._agent = agent
        self._force = force

    def run(self):
        try:
            self.done.emit(self._agent.poll_live_watch(
                force_analyze=self._force))
        except Exception as exc:
            self.failed.emit(
                f"Live watch poll fail ({exc.__class__.__name__}: "
                f"{exc})")


class ScreenPlanWorker(QThread):
    """Execute an approved screen plan off the UI thread."""
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, agent, steps, send_approved=False,
                 parent=None):
        super().__init__(parent)
        self._agent = agent
        self._steps = steps
        self._send_approved = send_approved

    def run(self):
        try:
            self.done.emit(self._agent.execute_screen_plan(
                self._steps, approved=True,
                send_approved=self._send_approved))
        except Exception as exc:
            self.failed.emit(
                f"Screen action fail ({exc.__class__.__name__}: "
                f"{exc})")


class SpeakWorker(QThread):
    """edge-tts synthesis + playback, off the UI thread.
    Stoppable mid-speech via voice_output.stop() (barge-in)."""
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, voice_output: LiveVoiceOutput, text, language,
                 parent=None):
        super().__init__(parent)
        self._voice_output = voice_output
        self._text = text
        self._language = language

    def run(self):
        try:
            result = self._voice_output.speak_blocking(
                self._text, self._language)
            self.done.emit(result or {})
        except VoiceUnavailable as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(
                f"Voice reply failed ({exc.__class__.__name__}: {exc}).")


class SettingsTestWorker(QThread):
    """Test Connection off the UI thread (network call)."""
    done = Signal(dict)

    def __init__(self, agent, config, parent=None):
        super().__init__(parent)
        self._agent = agent
        self._config = config

    def run(self):
        try:
            self.done.emit(self._agent.test_ai_connection(
                self._config))
        except Exception as exc:
            self.done.emit({"ok": False, "kind": "provider_error",
                            "error": f"{exc.__class__.__name__}: {exc}"})


class SchedulerTickWorker(QThread):
    """One 60s scheduler tick off the UI thread (v0.14.6).
    Level 2+ automations queue for approval inside run_due;
    they are never auto-executed here."""
    done = Signal(list)
    failed = Signal(str)

    def __init__(self, scheduler, parent=None):
        super().__init__(parent)
        self._scheduler = scheduler

    def run(self):
        try:
            self.done.emit(run_scheduler_tick(self._scheduler))
        except Exception as exc:
            self.failed.emit(
                f"Scheduler tick fail ({exc.__class__.__name__}: "
                f"{exc})")


class SettingsDialog(QDialog):
    """AI brain settings: Groq FREE default, Grok xAI optional.
    Key is password-masked, saved only on this laptop."""

    def __init__(self, agent, parent=None):
        super().__init__(parent)
        self.agent = agent
        # {"saved": bool, "test": result|None, "provider": str}
        # Window reads this even if user Cancels after a failed
        # save-test, so the chat bubble stays honest either way.
        self.outcome = None
        self._pending_purpose = "test"
        self.setWindowTitle("RIZSHAH — AI Brain Settings")
        self.setMinimumWidth(520)
        self.setStyleSheet(STYLE)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        title = QLabel("AI BRAIN — kuch bhi samajhne ke liye")
        title.setObjectName("panelTitle")
        layout.addWidget(title)
        note = QLabel(
            "Groq FREE hai (card nahi chahiye, roz ~100 requests). "
            "Grok by xAI paid credits mangta hai. Key sirf is laptop "
            "par save hogi — kahin upload nahi hogi.")
        note.setWordWrap(True)
        layout.addWidget(note)

        current = agent.ai_config
        self.provider_box = QComboBox()
        for key in ("groq", "grok"):  # free first, Basit's choice
            self.provider_box.addItem(PROVIDERS[key]["label"], key)
        self.provider_box.setCurrentIndex(
            0 if current.provider == "groq" else 1)
        self.provider_box.currentIndexChanged.connect(
            self._provider_changed)
        layout.addWidget(QLabel("Provider"))
        layout.addWidget(self.provider_box)

        layout.addWidget(QLabel("API key (console.groq.com/keys se "
                                "free milti hai)"))
        self.key_input = QLineEdit()
        self.key_input.setEchoMode(QLineEdit.Password)
        self.key_input.setPlaceholderText(
            "Key yahan paste karo — screen par nazar nahi aayegi")
        if current.configured:
            self.key_input.setPlaceholderText(
                f"Saved key: {current.masked_key()} — badalna ho to "
                "nayi key paste karo")
        layout.addWidget(self.key_input)

        layout.addWidget(QLabel("Model"))
        self.model_input = QLineEdit(current.model)
        layout.addWidget(self.model_input)

        layout.addWidget(QLabel(
            "Vision model (screen dekhne ke liye — Groq free: "
            "qwen/qwen3.8-27b)"))
        self.vision_model_input = QLineEdit(current.vision_model)
        self.vision_model_input.setToolTip(
            "Preview vision models retire ho jatay hain — screen "
            "analyze 404 de to yahan naya naam likho")
        layout.addWidget(self.vision_model_input)

        # Auto barge-in (v0.14.1): bolne par RIZSHAH ruk jaye.
        self.barge_checkbox = QCheckBox(
            "Auto barge-in: main bolun to RIZSHAH ruk jaye aur "
            "meri baat sune")
        self.barge_checkbox.setChecked(
            bool(getattr(current, "barge_in_enabled", True)))
        layout.addWidget(self.barge_checkbox)
        barge_note = QLabel(
            "Headphones ke saath ye sab se reliable hai. Laptop "
            "speakers par RIZSHAH ki apni awaaz mic mein ja kar "
            "ghalti se rok sakti hai — aisa ho to ye band kar do. "
            "Band ho tab bhi bolte waqt ⏹ RUKO button se rok "
            "sakte ho. Hamesha sunna (always-listening) alag hai: "
            "awaaz sirf tab Groq Whisper ko jati hai jab tum "
            "bolo, recording disk par save nahi hoti.")
        barge_note.setWordWrap(True)
        layout.addWidget(barge_note)

        # Wake-word resident process (v0.14.4): autostart +
        # close-to-tray. Toggles apply when this dialog closes
        # (same as barge-in above), registry read-back decides
        # the honest result shown in chat.
        self.autostart_checkbox = QCheckBox(
            "Autostart: Windows login par RIZSHAH khud tray "
            "mein aa jaye ('Riz' / 'Rizshah' sunne ke liye)")
        self.autostart_checkbox.setChecked(bool(
            agent.autostart_status().get("enabled")))
        layout.addWidget(self.autostart_checkbox)
        self.close_tray_checkbox = QCheckBox(
            "Window band karun to tray mein chalta rahe "
            "(sunna band nahi hoga); asal band tray menu ke "
            "Quit se hoga")
        self.close_tray_checkbox.setChecked(bool(getattr(
            current, "close_to_tray_enabled", True)))
        layout.addWidget(self.close_tray_checkbox)
        self.wake_checkbox = QCheckBox(
            "Wake word: tray mein chhupa hoon to sirf 'Riz' / "
            "'Rizshah' par jaagun, baqi baatein ignore karun "
            "(HUD khula ho to hamesha sunta rahunga)")
        self.wake_checkbox.setChecked(bool(getattr(
            current, "wake_word_enabled", True)))
        layout.addWidget(self.wake_checkbox)
        tray_note = QLabel(
            autostart_status_text(agent.autostart_status())
            + " " + CLOSED_APP_LIMIT_ROMAN_URDU
            + " " + TRAY_TRANSCRIPT_LIMIT_ROMAN_URDU)
        tray_note.setWordWrap(True)
        layout.addWidget(tray_note)

        self.status_label = QLabel(self._initial_status_text())
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        row = QHBoxLayout()
        self.test_button = QPushButton("Test Connection")
        self.test_button.clicked.connect(self._test)
        row.addWidget(self.test_button)
        self.save_button = QPushButton("Save + Test")
        self.save_button.setObjectName("send")
        self.save_button.setToolTip(
            "Key save karke foran live test hoga — connected ka "
            "daawa sirf test pass honay par")
        self.save_button.clicked.connect(self._save)
        row.addWidget(self.save_button)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        layout.addLayout(row)
        # v0.13.2: one copyable line with the REAL failure reason
        # (actual HTTP status + provider body snippet, masked key)
        # so Basit can paste it to Muse instead of guessing.
        self.copy_diag_button = QPushButton("Copy diagnostic")
        self.copy_diag_button.setToolTip(
            "Aakhri test ki asal wajah ek line mein copy karo — "
            "Muse ko bhejne ke liye")
        self.copy_diag_button.clicked.connect(self._copy_diagnostic)
        self.copy_diag_button.setEnabled(False)
        layout.addWidget(self.copy_diag_button)
        self._last_diagnostic = ""
        self._worker = None

    def _provider_changed(self):
        key = self.provider_box.currentData()
        # Only auto-fill when the field still holds a default model.
        defaults = {v["default_model"] for v in PROVIDERS.values()}
        if self.model_input.text().strip() in defaults | {""}:
            self.model_input.setText(PROVIDERS[key]["default_model"])
        vision_defaults = {v["default_vision_model"]
                           for v in PROVIDERS.values()}
        if self.vision_model_input.text().strip() in \
                vision_defaults | {""}:
            self.vision_model_input.setText(
                PROVIDERS[key]["default_vision_model"])

    def _initial_status_text(self) -> str:
        """Honest opening status from the last LIVE result — key
        presence alone never reads as 'connected' (v0.13.1)."""
        status = self.agent.ai_status()
        state = status.get("brain_state", "no_key")
        if state == "connected":
            return ("✓ Brain CONNECTED hai — live test pass ho "
                    f"chuka hai ({status['label']}, key "
                    f"{status['masked_key']}).")
        if state in ("key_rejected", "blocked", "test_failed"):
            return connection_error_text(
                status["provider"],
                status.get("last_test_kind") or "provider_error",
                status=status.get("last_test_status"),
                detail=status.get("last_test_detail", ""))
        if state == "not_tested":
            return ("Key save hai lekin is session mein live test "
                    "nahi hua — connected ka daawa test pass "
                    "honay par hi hoga. Test Connection dabao.")
        return ("Abhi key nahi lagi — sirf prebuilt commands "
                "chaltay hain.")

    def _collect(self) -> AIConfig:
        # Paste hygiene: spaces/newlines from copying are removed
        # before anything else sees the key.
        key = clean_api_key(self.key_input.text())
        if not key and self.agent.ai_config.configured and \
                self.provider_box.currentData() == \
                self.agent.ai_config.provider:
            key = self.agent.ai_config.api_key  # keep saved key
        return AIConfig(provider=self.provider_box.currentData(),
                        model=self.model_input.text().strip(),
                        vision_model=(
                            self.vision_model_input.text()
                            .strip()),
                        api_key=key,
                        barge_in_enabled=(
                            self.barge_checkbox.isChecked()),
                        autostart_enabled=(
                            self.autostart_checkbox.isChecked()),
                        close_to_tray_enabled=(
                            self.close_tray_checkbox.isChecked()),
                        wake_word_enabled=(
                            self.wake_checkbox.isChecked()))

    def _validated(self, config: AIConfig) -> bool:
        """Prefix gate: wrong/incomplete copy is explained and
        NOT saved, instead of becoming a confusing 401 later."""
        if not config.configured:
            self.status_label.setText(
                "Key khaali hai — free key console.groq.com/keys "
                "se lao, paste karo, phir Save + Test dabao.")
            return False
        ok, cleaned, error = validate_key(config.provider,
                                          config.api_key)
        if not ok:
            self.status_label.setText("✗ " + error)
            return False
        config.api_key = cleaned
        return True

    def _set_busy(self, busy: bool):
        self.test_button.setEnabled(not busy)
        self.save_button.setEnabled(not busy)

    def _run_test(self, config: AIConfig, purpose: str):
        self._pending_purpose = purpose
        self._set_busy(True)
        self._worker = SettingsTestWorker(self.agent, config, self)
        self._worker.done.connect(self._test_done)
        self._worker.start()

    def _test(self):
        config = self._collect()
        if not self._validated(config):
            return
        self.status_label.setText(
            "Live test ho raha hai… connected ka faisla isi "
            "test se hoga.")
        self._run_test(config, "test")

    def _remember_diagnostic(self, result: dict):
        diag = result.get("diagnostic") or diagnostic_line(
            result.get("provider") or
            self.provider_box.currentData(),
            result.get("model") or self.model_input.text().strip(),
            result.get("status"), result.get("kind", ""),
            result.get("detail", ""),
            self.agent.ai_config.masked_key())
        self._last_diagnostic = diag
        self.copy_diag_button.setEnabled(True)

    def _copy_diagnostic(self):
        if not self._last_diagnostic:
            return
        QApplication.clipboard().setText(self._last_diagnostic)
        self.status_label.setText(
            "✓ Diagnostic line copy ho gayi — Muse ko chat mein "
            "paste kar do, asal wajah usi mein hai:\n"
            + self._last_diagnostic)

    def _test_done(self, result: dict):
        self._set_busy(False)
        provider = result.get("provider") or \
            self.provider_box.currentData()
        if self._pending_purpose == "save":
            if self.outcome is not None:
                self.outcome["test"] = result
            if result.get("ok"):
                self.status_label.setText(
                    "✓ Live test pass — brain CONNECTED hai.")
                self.accept()
            else:
                # Stay open: key is saved but NOT connected, and
                # the exact fix is right here to act on.
                self._remember_diagnostic(result)
                self.status_label.setText(
                    connection_error_text(
                        provider, result.get("kind", ""),
                        result.get("error", ""),
                        status=result.get("status"),
                        detail=result.get("detail", ""))
                    + "\nKey save ho chuki hai lekin brain "
                    "CONNECT NAHI hua. Key theek karke dobara "
                    "Save + Test dabao, ya Cancel se band karo — "
                    "chat mein bhi yehi sach likha jayega.")
            return
        if result.get("ok"):
            self.status_label.setText(
                f"✓ Live test pass — {provider} / "
                f"{result.get('model')} asal mein jawab de raha "
                "hai. Save + Test dabao to key save karke dobara "
                "confirm kar dunga.")
        else:
            self._remember_diagnostic(result)
            self.status_label.setText(connection_error_text(
                provider, result.get("kind", ""),
                result.get("error", ""),
                status=result.get("status"),
                detail=result.get("detail", "")))

    def _save(self):
        config = self._collect()
        if not self._validated(config):
            return  # explained above; nothing saved
        try:
            self.agent.apply_ai_config(config)
        except ValueError as exc:  # prefix gate, defence in depth
            self.status_label.setText("✗ " + str(exc))
            return
        self.outcome = {"saved": True, "test": None,
                        "provider": config.provider}
        # Saving proves nothing — run the live test NOW and only
        # its success may produce a "connect ho gaya" claim.
        self.status_label.setText(
            "Key save ho gayi — ab live test ho raha hai. "
            "Connected ka daawa sirf test pass honay par karunga…")
        self._run_test(config, "save")


class RizshahWindow(QMainWindow):
    def __init__(self, agent: Rizshah | None = None):
        super().__init__()
        # v0.14.8 (monitor P0): persistent database beside
        # config.json. Without db_path this fell back to
        # ":memory:" and memory/reminders/automations vanished
        # on every restart. Corrupt-file recovery lives in
        # app.open_store; its honest note is shown below.
        self.agent = agent or Rizshah(
            db_path=str(database_path()))
        self.sm = CoreStateMachine()
        # v0.14: Groq Whisper primary (clear Urdu), Google
        # fallback. Config getter = saved key works immediately.
        self.voice_input = WhisperVoiceInput(
            config_getter=lambda: self.agent.ai_config,
            fallback=LiveVoiceInput())
        self._watch_on = False
        self._watch_busy = False
        self._pending_plan = None
        self.voice_output = LiveVoiceOutput()
        self.muted = False
        self._busy = False
        # Always-listening (v0.14.1): no mic button. Listener
        # owns the mic; utterances queue while a command runs or
        # an approval dialog is open — never lost, never doubled.
        self._listening_on = True
        # Wake-word routing (v0.14.5): HUD open = always
        # listening; hidden in tray = sleeping until
        # "Riz"/"Rizshah" (Settings toggle, default ON).
        self._wake_router = WakeRouter(enabled=bool(getattr(
            self.agent.ai_config, "wake_word_enabled", True)))
        self._speaking = False
        self._speak_worker = None
        self._transcribing = False
        self._modal_open = False
        self._utterance_queue: list[bytes] = []
        self._text_queue: list[str] = []
        self._voice_signals = _VoiceSignals()
        self._voice_signals.utterance.connect(self._on_utterance)
        self._voice_signals.barge.connect(self._on_barge_in)
        self._voice_signals.error.connect(self._on_listener_error)
        self.listener = AlwaysListener(
            on_utterance=self._voice_signals.utterance.emit,
            on_barge=self._voice_signals.barge.emit,
            on_error=self._voice_signals.error.emit,
            barge_enabled=bool(getattr(
                self.agent.ai_config, "barge_in_enabled", True)))
        self._workers: list[QThread] = []
        self._last_intent = ""
        self._last_status = ""
        self._mode = "CORE"
        self._conversation_id = None
        self.setWindowTitle(
            "RIZSHAH — Shah's Virtual Intelligent System")
        self.resize(1280, 800)
        self.setMinimumSize(1080, 660)
        self.setStyleSheet(STYLE)

        root = BackgroundWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(10)
        layout.addLayout(self._build_header())
        layout.addLayout(self._build_body(), 1)
        layout.addLayout(self._build_modes())
        layout.addLayout(self._build_chips())
        layout.addLayout(self._build_command_bar())
        self.setCentralWidget(root)

        self._code_index = 0
        self._code_shown: list[str] = []
        code_timer = QTimer(self)
        code_timer.timeout.connect(self._tick_code)
        code_timer.start(650)
        self._tick_code()

        clock_timer = QTimer(self)
        clock_timer.timeout.connect(self._tick_clock)
        clock_timer.start(1000)
        self._tick_clock()

        self._typing_frame = 0
        self._typing_timer = QTimer(self)
        self._typing_timer.timeout.connect(self._tick_typing)
        self._typing_label: QLabel | None = None

        self._set_state(CoreState.IDLE)
        self._set_mode("CORE")
        self._add_bubble(
            "rizshah",
            "Assalamualaikum Basit. Main RIZSHAH hoon. "
            "Main hamesha sun raha hoon — button dabane ki zaroorat "
            "nahi, bas bolo. Roman Urdu mein bolo ge to Roman Urdu "
            "mein hi jawab dunga. Sunna band karna ho to neeche "
            "SUN RAHA button dabao.")
        if getattr(self.agent, "db_note", None):
            self._add_bubble("system", self.agent.db_note)
        if self.agent.ai_status().get("brain_state") == "no_key":
            self._add_bubble("system", setup_hint_text())
        # LIVE WATCH poll timer — only ticks work when Basit
        # has toggled watch ON (default OFF).
        self._watch_timer = QTimer(self)
        self._watch_timer.timeout.connect(self._poll_watch)
        self._watch_timer.start(3000)
        # Scheduler tick (v0.14.6): due reminders/automations
        # fire while RIZSHAH is open instead of waiting for a
        # manual run_due_automations command.
        self._tick_busy = False
        self._scheduler_timer = QTimer(self)
        self._scheduler_timer.timeout.connect(self._tick_scheduler)
        self._scheduler_timer.start(TICK_INTERVAL_MS)
        QTimer.singleShot(5000, self._tick_scheduler)
        self._quitting = False
        self._tray_notified = False
        self._tray = None
        self._setup_tray()
        self.command_input.setFocus()
        # Always listening from startup (Basit's direction).
        # Failure is shown honestly via _on_listener_error.
        self.listener.start()
        self._refresh_listen_button()

    # -- layout pieces -----------------------------------------------------
    def _build_header(self):
        header = QHBoxLayout()
        titles = QVBoxLayout()
        logo = QLabel("RIZSHAH")
        logo.setObjectName("logo")
        sub = QLabel("SHAH'S VIRTUAL INTELLIGENT SYSTEM")
        sub.setObjectName("sub")
        titles.addWidget(logo)
        titles.addWidget(sub)
        header.addLayout(titles)
        header.addStretch()
        self.status_pill = QLabel("● CORE ONLINE")
        self.status_pill.setStyleSheet(
            "color:#34D399; font-weight:800; letter-spacing:2px; "
            "border:1px solid #065F46; border-radius:12px; "
            "padding:6px 14px; background:rgba(6,78,59,90);")
        header.addWidget(self.status_pill)
        header.addSpacing(14)
        clock_box = QVBoxLayout()
        self.clock_label = QLabel("--:--")
        self.clock_label.setObjectName("clock")
        self.clock_label.setAlignment(Qt.AlignRight)
        self.date_label = QLabel("")
        self.date_label.setObjectName("date")
        self.date_label.setAlignment(Qt.AlignRight)
        clock_box.addWidget(self.clock_label)
        clock_box.addWidget(self.date_label)
        header.addLayout(clock_box)
        header.addSpacing(12)
        self.watch_button = QPushButton("👁 LIVE WATCH: OFF")
        self.watch_button.setToolTip(
            "ON karne par RIZSHAH screen watch karega (har ~3s "
            "frame, sirf change par analyze — quota bachata hai). "
            "Default OFF hai, tumhare toggle ke baghair kabhi "
            "screen nahi dekhta.")
        self.watch_button.clicked.connect(self._toggle_watch)
        header.addWidget(self.watch_button)
        header.addSpacing(8)
        self.settings_button = QPushButton("⚙ SETTINGS")
        self.settings_button.setToolTip(
            "AI brain ki free Groq key yahan lagao")
        self.settings_button.clicked.connect(self._open_settings)
        header.addWidget(self.settings_button)
        header.addSpacing(8)
        self.mute_button = QPushButton("VOICE ON")
        self.mute_button.setToolTip(
            "Spoken replies on/off (text hamesha aayega)")
        self.mute_button.clicked.connect(self._toggle_mute)
        header.addWidget(self.mute_button)
        return header

    def _panel(self, title: str):
        panel = GlassPanel()
        box = QVBoxLayout(panel)
        box.setContentsMargins(12, 10, 12, 12)
        label = QLabel(title)
        label.setObjectName("panelTitle")
        box.addWidget(label)
        return panel, box

    def _build_body(self):
        body = QHBoxLayout()
        body.setSpacing(12)

        left_panel, left = self._panel("LIVE CODE STREAM")
        self.code_view = QTextEdit(readOnly=True)
        self.code_view.setVerticalScrollBarPolicy(
            Qt.ScrollBarAlwaysOff)
        left.addWidget(self.code_view, 1)
        code_note = QLabel("visual effect — asal code background mein")
        code_note.setStyleSheet("color:#475569; font-size:10px;")
        left.addWidget(code_note)
        body.addWidget(left_panel, 3)

        center_panel, center = self._panel("ARC REACTOR CORE")
        self.core = CoreWidget(self.sm)
        center.addWidget(self.core, 1)
        self.waveform = WaveformWidget(self.sm)
        center.addWidget(self.waveform)
        self.state_label = QLabel("")
        self.state_label.setObjectName("stateLabel")
        self.state_label.setAlignment(Qt.AlignCenter)
        center.addWidget(self.state_label)
        self.mode_info = QLabel("")
        self.mode_info.setObjectName("modeInfo")
        self.mode_info.setWordWrap(True)
        self.mode_info.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        center.addWidget(self.mode_info)
        self.watch_label = QLabel(
            "👁 LIVE WATCH: OFF — screen nahi dekh raha.")
        self.watch_label.setWordWrap(True)
        self.watch_label.setStyleSheet(
            "color:#64748B; font-size:11px; padding-top:6px;")
        center.addWidget(self.watch_label)
        body.addWidget(center_panel, 4)

        right_panel, right = self._panel("CONVERSATION")
        self.chat_scroll = QScrollArea()
        self.chat_scroll.setWidgetResizable(True)
        self.chat_scroll.setFrameShape(QFrame.NoFrame)
        self.chat_scroll.viewport().setAutoFillBackground(False)
        chat_host = QWidget()
        chat_host.setStyleSheet("background: transparent;")
        self.chat_layout = QVBoxLayout(chat_host)
        self.chat_layout.setContentsMargins(4, 4, 4, 4)
        self.chat_layout.setSpacing(10)
        self.chat_layout.addStretch()
        self.chat_scroll.setWidget(chat_host)
        right.addWidget(self.chat_scroll, 1)
        body.addWidget(right_panel, 4)
        return body

    def _build_modes(self):
        row = QHBoxLayout()
        row.setSpacing(8)
        self.mode_buttons = {}
        for mode in MODES:
            button = QPushButton(mode)
            button.clicked.connect(
                lambda _=False, m=mode: self._set_mode(m))
            self.mode_buttons[mode] = button
            row.addWidget(button, 1)
        return row

    def _build_chips(self):
        row = QHBoxLayout()
        row.setSpacing(8)
        self.chip_buttons = []
        for label, command in QUICK_CHIPS:
            chip = QPushButton(label)
            chip.setObjectName("chip")
            chip.clicked.connect(
                lambda _=False, c=command: self._submit(c))
            self.chip_buttons.append(chip)
            row.addWidget(chip)
        row.addStretch()
        version = QLabel(f"v{__version__} • Design 1: Jarvis Arc Reactor")
        version.setStyleSheet("color:#475569; font-size:11px;")
        row.addWidget(version)
        return row

    def _build_command_bar(self):
        row = QHBoxLayout()
        row.setSpacing(10)
        # No push-to-talk (v0.14.1): this is the always-listening
        # indicator + pause toggle. While RIZSHAH speaks it
        # becomes ⏹ RUKO (stop + listen).
        self.mic_button = QPushButton("● SUN RAHA HOON")
        self.mic_button.setObjectName("micListening")
        self.mic_button.setToolTip(
            "RIZSHAH hamesha sun raha hai — bas bolo, button "
            "dabane ki zaroorat nahi. Click = sunna pause/resume. "
            "Bolte waqt ye ⏹ RUKO ban jata hai.")
        self.mic_button.clicked.connect(self._listen_button_clicked)
        row.addWidget(self.mic_button)
        self.command_input = QLineEdit()
        self.command_input.setPlaceholderText(
            "Command likho… masalan: Chrome kholo / system info dikhao")
        self.command_input.returnPressed.connect(
            lambda: self._submit(self.command_input.text()))
        self.command_input.textChanged.connect(
            self._on_command_text_changed)
        row.addWidget(self.command_input, 1)
        self.send_button = QPushButton("SEND ➤")
        self.send_button.setObjectName("send")
        self.send_button.clicked.connect(
            lambda: self._submit(self.command_input.text()))
        row.addWidget(self.send_button)
        self.stop_button = QPushButton("■ STOP")
        self.stop_button.setToolTip(
            "Screen action task foran roko")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self._stop_screen_task)
        row.addWidget(self.stop_button)
        return row

    # -- state / chrome ------------------------------------------------------
    def _set_state(self, state: CoreState):
        self.sm.transition(state)
        self.state_label.setText(self.sm.label)
        self.state_label.setStyleSheet(
            f"color:{self.sm.color}; font-size:13px; font-weight:700;"
            "letter-spacing:2px;")
        self._refresh_listen_button()
        self.status_pill.setText(
            "● CORE ONLINE" if self.sm.state is not CoreState.ERROR
            else "● MASLA — CHAT DEKHO")

    def _set_busy(self, busy: bool):
        self._busy = busy
        self.send_button.setEnabled(not busy)
        # Listen/RUKO button stays enabled always: utterances
        # queue while busy, and speech must be stoppable.
        self.mic_button.setEnabled(True)
        for chip in self.chip_buttons:
            chip.setEnabled(not busy)
        if not busy:
            QTimer.singleShot(50, self._process_utterance_queue)

    def _open_settings(self):
        dialog = SettingsDialog(self.agent, self)
        dialog.exec()
        # Barge toggle saves even if key save was cancelled.
        self.agent.set_barge_in(dialog.barge_checkbox.isChecked())
        self.listener.barge_enabled = bool(getattr(
            self.agent.ai_config, "barge_in_enabled", True))
        self.agent.set_close_to_tray(
            dialog.close_tray_checkbox.isChecked())
        self.agent.set_wake_word(
            dialog.wake_checkbox.isChecked())
        self._wake_router.set_enabled(
            dialog.wake_checkbox.isChecked())
        self._refresh_tray_tooltip()
        wanted = dialog.autostart_checkbox.isChecked()
        before = self.agent.autostart_status()
        if wanted != bool(before.get("enabled")) or (
                wanted and not before.get("matches")):
            result = self.agent.apply_autostart(wanted)
            self._add_bubble("system", result["message"])
        outcome = dialog.outcome or {}
        if not outcome.get("saved"):
            return
        status = self.agent.ai_status()
        result = outcome.get("test") or {}
        if result.get("ok") and status["brain_connected"]:
            # Earned claim: a live test just succeeded.
            self._add_bubble(
                "rizshah",
                f"Ho gaya Basit. AI brain connect ho gaya hai — "
                f"live test pass, {status['label']}, model "
                f"{status['model']}, key {status['masked_key']}. "
                "Ab jo marzi bolo, Roman Urdu mein bolo ge to "
                "Roman Urdu mein hi jawab dunga.")
        else:
            # Saved but NOT connected — say exactly that, with
            # the fix, never a false "connect ho gaya".
            self._add_bubble(
                "rizshah",
                "Basit, key save ho gayi hai lekin AI brain "
                "CONNECT NAHI hua — live test pass nahi hua.\n"
                + connection_error_text(
                    outcome.get("provider", status["provider"]),
                    result.get("kind", "provider_error"),
                    result.get("error", ""),
                    status=result.get("status"),
                    detail=result.get("detail", ""))
                + ("\nDiagnostic: " + result["diagnostic"]
                   if result.get("diagnostic") else "")
                + "\nTab tak pehle walay commands chaltay "
                "rahengay.")
        self._refresh_mode_info()

    def _toggle_mute(self):
        self.muted = not self.muted
        if self.muted and self._speaking:
            self._stop_speaking()
        self.mute_button.setText("VOICE OFF" if self.muted else "VOICE ON")
        self._add_bubble(
            "system",
            "Voice reply band kar diya — text jawab aata rahega."
            if self.muted else
            "Voice reply on hai — jawab awaaz mein bhi aayega.")
        if self._mode == "VOICE":
            self._refresh_mode_info()

    def _set_mode(self, mode: str):
        self._mode = mode
        for name, button in self.mode_buttons.items():
            button.setObjectName("modeActive" if name == mode else "")
            button.style().unpolish(button)
            button.style().polish(button)
        self._refresh_mode_info()
        if mode == "VOICE":
            self._add_bubble(
                "system",
                "Voice mode: main hamesha sun raha hoon, button "
                "dabane ki zaroorat nahi — bas bolo. Roman Urdu "
                "bolo ge to jawab bhi Roman Urdu awaaz mein "
                "milega. Mere bolte waqt bolo ge to main ruk "
                "kar tumhari baat sununga.")

    def _refresh_mode_info(self):
        status = {
            "version": __version__,
            "voice_status": voice_dependency_status(),
            "muted": self.muted,
            "approved_folders": [str(p)
                                 for p in self.agent.allowed_roots],
            "last_intent": self._last_intent,
            "last_status": self._last_status,
            "memory_enabled": self.agent.store.memory_enabled(),
            "ai_status": self.agent.ai_status(),
            "listening_on": self._listening_on,
            "barge_in_enabled": bool(getattr(
                self.agent.ai_config, "barge_in_enabled", True)),
        }
        self.mode_info.setText(mode_content(self._mode, status))

    def _tick_clock(self):
        now = _karachi_now()
        self.clock_label.setText(now.strftime("%I:%M %p"))
        self.date_label.setText(
            now.strftime("%A, %d %B %Y") + " • Pakistan")

    def _tick_code(self):
        self._code_shown.append(
            CODE_LINES[self._code_index % len(CODE_LINES)])
        self._code_shown = self._code_shown[-22:]
        self._code_index += 1
        html = "<br>".join(_syntax_html(line)
                           for line in self._code_shown)
        self.code_view.setHtml(
            f'<div style="font-family:Consolas,monospace;'
            f'font-size:12px; color:#7DD3FC;">{html}'
            f'<span style="color:#22D3EE;">▌</span></div>')
        bar = self.code_view.verticalScrollBar()
        bar.setValue(bar.maximum())

    # -- chat ------------------------------------------------------------------
    def _add_bubble(self, role: str, text: str) -> QLabel:
        stamp = _karachi_now().strftime("%I:%M %p")
        label = QLabel(bubble_html(role, text, stamp))
        label.setWordWrap(True)
        label.setTextFormat(Qt.RichText)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        styles = {
            "basit": "background:rgba(8,145,178,70);"
                     "border:1px solid #155E75;border-radius:14px;"
                     "padding:9px 12px;",
            "rizshah": "background:rgba(2,32,54,190);"
                       "border:1px solid #164E63;border-radius:14px;"
                       "padding:9px 12px;",
            "system": "background:rgba(69,26,3,120);"
                      "border:1px solid #92400E;border-radius:12px;"
                      "padding:7px 10px;",
        }
        label.setStyleSheet(styles.get(role, styles["rizshah"]))
        row = QHBoxLayout()
        if role == "basit":
            row.addStretch(1)
            row.addWidget(label, 4)
        elif role == "system":
            row.addWidget(label, 1)
        else:
            row.addWidget(label, 4)
            row.addStretch(1)
        self.chat_layout.insertLayout(self.chat_layout.count() - 1, row)
        QTimer.singleShot(30, self._scroll_chat_bottom)
        return label

    def _scroll_chat_bottom(self):
        bar = self.chat_scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _show_typing(self):
        self._hide_typing()
        self._typing_label = self._add_bubble(
            "rizshah", typing_indicator(0))
        self._typing_frame = 0
        self._typing_timer.start(350)

    def _tick_typing(self):
        self._typing_frame += 1
        if self._typing_label is not None:
            self._typing_label.setText(bubble_html(
                "rizshah", typing_indicator(self._typing_frame)))

    def _hide_typing(self):
        self._typing_timer.stop()
        if self._typing_label is not None:
            self._typing_label.hide()
            self._typing_label.deleteLater()
            self._typing_label = None

    # -- command flow ------------------------------------------------------------
    def _track(self, worker: QThread):
        self._workers.append(worker)
        worker.finished.connect(
            lambda w=worker: self._workers.remove(w)
            if w in self._workers else None)
        worker.start()

    def _submit(self, text: str):
        text = (text or "").strip()
        if not text:
            return
        if self._speaking:
            self._stop_speaking()  # new command interrupts speech
        if self._busy:
            self._add_bubble(
                "system",
                "Ek command abhi chal raha hai — us ke complete "
                "hotay hi agla bhej dena.")
            return
        self.command_input.clear()
        self._add_bubble("basit", text)
        self._run_worker(CommandWorker(
            self.agent, text=text,
            conversation_id=self._conversation_id, parent=self))

    def _run_worker(self, worker: CommandWorker):
        self._set_busy(True)
        self._set_state(CoreState.THINKING)
        self._show_typing()
        worker.finished_ok.connect(self._on_command_done)
        worker.failed.connect(self._on_command_failed)
        self._track(worker)

    def _on_command_failed(self, message: str):
        self._hide_typing()
        self._set_busy(False)
        self._set_state(CoreState.ERROR)
        self._add_bubble(
            "system",
            f"Command run nahi ho saka: {message} "
            "Dobara try karo; masla barqarar rahe to ye message "
            "Muse ko bhej dena.")
        QTimer.singleShot(2600, lambda: self._set_state(CoreState.IDLE))

    def _on_command_done(self, output: dict):
        self._hide_typing()
        result = output.get("result") or {}
        status = result.get("status", "")
        self._last_intent = output.get("intent", "")
        self._last_status = status
        if output.get("conversation_id"):
            self._conversation_id = output["conversation_id"]
        reply = output.get("reply") or result.get("summary") or \
            "Kaam ho gaya."
        language = output.get("reply_language") or \
            output.get("language") or "english"
        self._refresh_mode_info()

        if status == "awaiting_approval" and \
                result.get("screen_plan"):
            self._set_busy(False)
            self._set_state(CoreState.IDLE)
            self._add_bubble("rizshah", reply)
            self._modal_open = True
            answer = QMessageBox.question(
                self, "RIZSHAH — Screen action approval",
                "Ye steps screen par karun?\n\n"
                + result.get("summary", "")
                + "\n\nSend wala step hoga to us se pehle "
                "alag approval mangunga.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            self._modal_open = False
            QTimer.singleShot(60, self._process_utterance_queue)
            if answer == QMessageBox.Yes:
                self._add_bubble(
                    "system", "Approval mil gaya — screen par "
                    "kaam shuru. Rukna ho to STOP dabao.")
                self._execute_plan(result["screen_plan"],
                                   send_approved=False)
            else:
                self._add_bubble(
                    "rizshah", "Theek hai Basit, approval nahi "
                    "mila — screen par kuch nahi kiya.")
            return

        if status == "awaiting_approval":
            self._set_busy(False)
            self._set_state(CoreState.IDLE)
            self._add_bubble("rizshah", reply)
            summary = result.get("summary") or reply
            self._modal_open = True
            answer = QMessageBox.question(
                self, "RIZSHAH — Approval chahiye",
                f"{summary}\n\nYe kaam karun? Approve karne par hi "
                "aage barhunga.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            self._modal_open = False
            QTimer.singleShot(60, self._process_utterance_queue)
            if answer == QMessageBox.Yes:
                self._add_bubble("system",
                                 "Approval mil gaya — kaam jaari hai.")
                self._run_worker(CommandWorker(
                    self.agent, task_id=output.get("task_id"),
                    parent=self))
            else:
                self._add_bubble(
                    "rizshah",
                    "Theek hai Basit, approval nahi mila is liye "
                    "kaam rok diya hai. Kuch change nahi hua.")
            return

        self._set_busy(False)
        self._add_bubble("rizshah", reply)
        if status in ("failed", "denied"):
            self._set_state(CoreState.ERROR)
            QTimer.singleShot(2600,
                              lambda: self._set_state(CoreState.IDLE))
        else:
            self._set_state(CoreState.IDLE)
        self._speak(reply, language)

    # -- always-listening voice flow (v0.14.1) ----------------------
    def _refresh_listen_button(self):
        if not hasattr(self, "mic_button"):
            return
        if self._speaking:
            self.mic_button.setObjectName("micSpeaking")
            self.mic_button.setText("⏹ RUKO")
        elif self._listening_on:
            self.mic_button.setObjectName("micListening")
            self.mic_button.setText("● SUN RAHA HOON")
        else:
            self.mic_button.setObjectName("mic")
            self.mic_button.setText("○ SUNNA BAND")
        self.mic_button.style().unpolish(self.mic_button)
        self.mic_button.style().polish(self.mic_button)

    def _listen_button_clicked(self):
        if self._speaking:
            # Manual interrupt: stop speech, listen to Basit.
            self._stop_speaking()
            self._add_bubble(
                "system", "Theek hai Basit, ruk gaya hoon. Bolo.")
            return
        self._listening_on = not self._listening_on
        if self._listening_on:
            started = self.listener.start()
            self._add_bubble(
                "system",
                "● Sunna on hai — bas bolo, button dabane ki "
                "zaroorat nahi." if started else
                "Mic nahi khul saka — sunna on nahi hua. "
                "Detail upar wale message mein hai.")
            if not started:
                self._listening_on = False
        else:
            self.listener.stop()  # mic stream fully closed
            self._utterance_queue.clear()
            self._add_bubble(
                "system",
                "○ Sunna band kar diya — mic bilkul off hai. "
                "Dobara on karne ke liye SUN RAHA button dabao.")
        self._refresh_listen_button()
        if self._mode == "VOICE":
            self._refresh_mode_info()

    def _on_listener_error(self, message: str):
        self._listening_on = False
        self._refresh_listen_button()
        self._add_bubble("system", message)

    def _on_utterance(self, pcm: bytes):
        """Speech detected (listener thread -> UI via signal).
        Queue while transcribing / command running / approval
        dialog open: nothing lost, nothing double-executed."""
        self._utterance_queue.append(pcm)
        self._process_utterance_queue()

    def _process_utterance_queue(self):
        if self._transcribing or self._busy or self._modal_open:
            return
        if self._text_queue:
            self._submit(self._text_queue.pop(0))
            return
        if not self._utterance_queue:
            return
        pcm = self._utterance_queue.pop(0)
        self._transcribing = True
        self._set_state(CoreState.LISTENING)
        worker = VoiceWorker(self.voice_input, pcm, parent=self)
        worker.heard.connect(self._on_heard)
        worker.failed.connect(self._on_voice_failed)
        self._track(worker)

    def _on_heard(self, text: str, heard: str = "",
                  provider: str = ""):
        self._transcribing = False
        self._set_state(CoreState.IDLE)
        # Whisper silence artifacts from noise: ignore quietly.
        if is_hallucination(text) or is_hallucination(heard):
            self._process_utterance_queue()
            return
        # Wake-word routing (v0.14.5): hidden in tray, anything
        # not addressed to RIZSHAH is ignored completely — no
        # bubble, no queue, no brain, no storage.
        decision = self._wake_router.route(text)
        if decision.action == "ignore":
            self._process_utterance_queue()
            return
        if decision.show_hud:
            self._show_from_tray()
        if heard:
            self._add_bubble(
                "system",
                f"Maine suna: \"{heard}\""
                + (f"  ({provider})" if provider else ""))
        if decision.action == "sleep":
            if self.tray_available:
                self._add_bubble("rizshah", decision.reply)
                self._speak(decision.reply, "roman_urdu")
                self.hide()
                self._wake_router.set_hud_visible(False)
                self._refresh_tray_tooltip()
            else:
                # No tray: hiding would strand RIZSHAH where it
                # cannot hear the wake word. Stay awake, say so.
                self._wake_router.set_hud_visible(True)
                self._add_bubble(
                    "rizshah", SLEEP_NO_TRAY_REPLY_ROMAN_URDU)
                self._speak(SLEEP_NO_TRAY_REPLY_ROMAN_URDU,
                            "roman_urdu")
            self._process_utterance_queue()
            return
        if decision.action == "wake_only":
            self._add_bubble("rizshah", decision.reply)
            self._speak(decision.reply, decision.language)
            self._process_utterance_queue()
            return
        if decision.action == "stop":
            # "ruk jao / stop": cancel speech + screen task,
            # drop queued utterances, answer the stop itself.
            self._stop_speaking()
            self.agent.stop_screen_task()
            self.stop_button.setEnabled(False)
            self._utterance_queue.clear()
            self._text_queue.clear()
            self._add_bubble(
                "rizshah",
                "Theek hai Basit, ruk gaya hoon. Ab bolo, "
                "kya karna hai?")
            return
        if self._busy or self._modal_open:
            self._text_queue.append(decision.command)
            self._add_bubble(
                "system",
                "Sun liya hai — pehla kaam khatam hotay hi "
                "ye command chala dunga.")
            return
        self._submit(decision.command)

    def _on_voice_failed(self, message: str):
        self._transcribing = False
        self._set_state(CoreState.IDLE)
        self._add_bubble("system", message)
        self._process_utterance_queue()

    def _on_barge_in(self):
        """Basit spoke over TTS: stop now, listen to him. The
        cancelled speech never resumes; his continuing words are
        captured as the next utterance automatically."""
        self._stop_speaking()
        self._add_bubble(
            "system", "Theek hai Basit, ruk gaya hoon. Bolo, "
            "sun raha hoon.")

    # -- LIVE WATCH + screen actions (v0.14) -------------------------
    def _toggle_watch(self):
        self._watch_on = not self._watch_on
        outcome = self.agent.set_live_watch(self._watch_on)
        self.watch_button.setText(
            "👁 LIVE WATCH: ON" if self._watch_on
            else "👁 LIVE WATCH: OFF")
        self.watch_button.setStyleSheet(
            "background:rgba(6,78,59,160); color:#6EE7B7; "
            "border:1px solid #059669; font-weight:800;"
            if self._watch_on else "")
        self.watch_label.setText(outcome["status"])
        self.watch_label.setStyleSheet(
            "color:#6EE7B7; font-size:11px; padding-top:6px;"
            if self._watch_on else
            "color:#64748B; font-size:11px; padding-top:6px;")
        self._add_bubble(
            "system",
            "👁 LIVE WATCH ON — ab main screen dekh raha hoon. "
            "Har ~3 second frame check hoga, sirf tabdeeli par "
            "analyze karunga taake free quota bache. Ab bolo "
            "maslan: 'is Gmail par Ahmed ko mail karo ke kal "
            "meeting hai'."
            if self._watch_on else
            "👁 LIVE WATCH OFF — ab screen nahi dekh raha. "
            "Frame bhi bhool gaya hoon.")
        if self._watch_on:
            self._poll_watch(force=True)

    def _poll_watch(self, force: bool = False):
        if not self._watch_on or self._watch_busy:
            return
        self._watch_busy = True
        worker = WatchWorker(self.agent, force=force, parent=self)
        worker.done.connect(self._on_watch_poll)
        worker.failed.connect(self._on_watch_failed)
        self._track(worker)

    def _on_watch_poll(self, outcome: dict):
        self._watch_busy = False
        if not self._watch_on:
            return
        text = outcome.get("status", "")
        if outcome.get("last_error"):
            text += "\n⚠ " + outcome["last_error"]
        self.watch_label.setText(text)

    def _on_watch_failed(self, message: str):
        self._watch_busy = False
        self.watch_label.setText("👁 LIVE WATCH: " + message)

    def _execute_plan(self, steps, send_approved: bool):
        self._pending_plan = steps
        self._set_busy(True)
        self.stop_button.setEnabled(True)
        self._set_state(CoreState.THINKING)
        worker = ScreenPlanWorker(
            self.agent, steps, send_approved=send_approved,
            parent=self)
        worker.done.connect(self._on_plan_done)
        worker.failed.connect(self._on_plan_failed)
        self._track(worker)

    def _on_plan_done(self, outcome: dict):
        self.stop_button.setEnabled(False)
        if outcome.get("kind") == "send_approval_needed":
            self._set_busy(False)
            self._set_state(CoreState.IDLE)
            self._add_bubble("rizshah", outcome.get("message", ""))
            self._modal_open = True
            answer = QMessageBox.question(
                self, "RIZSHAH — FINAL SEND approval",
                "Sab tayyar hai. Ab FINAL Send dabaa dun?\n\n"
                "Ye alag approval hai — No kaha to kuch nahi "
                "bheja jayega.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            self._modal_open = False
            QTimer.singleShot(60, self._process_utterance_queue)
            if answer == QMessageBox.Yes:
                remaining = (self._pending_plan or [])[
                    outcome.get("executed", 0):]
                self._add_bubble(
                    "system", "Send approval mil gaya — bhej "
                    "raha hoon.")
                self._execute_plan(remaining, send_approved=True)
            else:
                self._add_bubble(
                    "rizshah", "Theek hai, Send nahi dabaya — "
                    "mail draft ki surat mein screen par hai, "
                    "bheja nahi gaya.")
            return
        self._set_busy(False)
        self._set_state(CoreState.IDLE if outcome.get("ok")
                        else CoreState.ERROR)
        self._add_bubble("rizshah", outcome.get("message", ""))
        if self._watch_on:
            self._poll_watch(force=True)
        self._speak(outcome.get("message", ""), "roman_urdu")

    def _on_plan_failed(self, message: str):
        self.stop_button.setEnabled(False)
        self._set_busy(False)
        self._set_state(CoreState.ERROR)
        self._add_bubble("system", message)

    def _stop_screen_task(self):
        self.agent.stop_screen_task()
        self._add_bubble("system", "STOP — screen action rok "
                         "diya gaya hai.")

    def _stop_speaking(self) -> bool:
        """Interrupt TTS immediately (mic/RUKO, typing, Send,
        barge-in, mute). Returns True if it was speaking."""
        was = self._speaking
        self.voice_output.stop()
        self.listener.set_speaking(False)
        self._speaking = False
        self._refresh_listen_button()
        if was and self.sm.state is CoreState.SPEAKING:
            self._set_state(CoreState.IDLE)
        return was

    def _speak(self, text: str, language: str):
        if self.muted or not (text or "").strip():
            return
        if self._speaking:
            self._stop_speaking()  # new reply replaces old speech
        self._speaking = True
        # While speaking, listener suppresses capture (echo
        # guard) and only barge-in voice interrupts.
        self.listener.barge_enabled = bool(getattr(
            self.agent.ai_config, "barge_in_enabled", True))
        self.listener.set_speaking(True)
        self._set_state(CoreState.SPEAKING)
        self._refresh_listen_button()
        worker = SpeakWorker(self.voice_output, text, language,
                             parent=self)
        self._speak_worker = worker
        worker.done.connect(
            lambda result, w=worker: self._on_speak_done(w, result))
        worker.failed.connect(
            lambda message, w=worker:
            self._on_speak_failed(w, message))
        self._track(worker)

    def _on_speak_done(self, worker, result: dict):
        if worker is not self._speak_worker:
            return  # superseded/interrupted utterance: ignore
        self._speak_worker = None
        self._speaking = False
        self.listener.set_speaking(False)
        self._refresh_listen_button()
        if self.sm.state is CoreState.SPEAKING:
            self._set_state(CoreState.IDLE)
        self._process_utterance_queue()

    def _on_speak_failed(self, worker, message: str):
        if worker is not self._speak_worker:
            return
        self._speak_worker = None
        self._speaking = False
        self.listener.set_speaking(False)
        self._refresh_listen_button()
        self._set_state(CoreState.IDLE)
        self._add_bubble("system", message)
        self._process_utterance_queue()

    # -- system tray (v0.14.4) ------------------------------------
    def _setup_tray(self):
        """Tray icon so RIZSHAH stays resident (and listening
        for 'Riz'/'Rizshah') with the HUD closed. No tray on
        this system = close really closes; never strand a
        hidden process Basit cannot reach."""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self._tray = None
            return
        icon = QIcon()
        for candidate in (
                getattr(sys, "_MEIPASS", ""),
                str(Path(__file__).resolve().parents[2])):
            if candidate:
                path = Path(candidate) / "assets" / "rizshah.png"
                if path.exists():
                    icon = QIcon(str(path))
                    break
        if icon.isNull():
            icon = self.style().standardIcon(
                self.style().StandardPixmap.SP_ComputerIcon)
        self.setWindowIcon(icon)
        tray = QSystemTrayIcon(icon, self)
        tray.setToolTip(
            "RIZSHAH — sun raha hoon ('Riz' / 'Rizshah' bolo). "
            "Double-click: HUD kholo.")
        menu = QMenu()
        open_action = QAction("RIZSHAH kholo", self)
        open_action.triggered.connect(self._show_from_tray)
        menu.addAction(open_action)
        self._tray_listen_action = QAction(
            "Sunna band karo", self)
        self._tray_listen_action.triggered.connect(
            self._tray_toggle_listen)
        menu.addAction(self._tray_listen_action)
        menu.addSeparator()
        quit_action = QAction("Quit — bilkul band karo", self)
        quit_action.triggered.connect(self._quit_from_tray)
        menu.addAction(quit_action)
        tray.setContextMenu(menu)
        tray.activated.connect(self._tray_activated)
        tray.show()
        self._tray = tray

    @property
    def tray_available(self) -> bool:
        return self._tray is not None

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.DoubleClick,
                      QSystemTrayIcon.ActivationReason.Trigger):
            self._show_from_tray()

    def _refresh_tray_tooltip(self):
        if getattr(self, "_tray", None) is not None:
            self._tray.setToolTip(
                "RIZSHAH — " + self._wake_router.status_line()
                + " Double-click: HUD kholo.")

    def _tick_scheduler(self):
        if self._tick_busy or self._quitting:
            return
        scheduler = getattr(self.agent, "scheduler", None)
        if scheduler is None:
            return
        self._tick_busy = True
        worker = SchedulerTickWorker(scheduler, parent=self)
        worker.done.connect(self._on_scheduler_tick)
        worker.failed.connect(self._on_scheduler_tick_failed)
        self._track(worker)

    def _on_scheduler_tick(self, messages):
        self._tick_busy = False
        spoken = []
        for message in messages or []:
            self._add_bubble("rizshah", message["text"])
            if message.get("speak"):
                spoken.append(message["text"])
            if (self._tray is not None and not self.isVisible()):
                self._tray.showMessage("RIZSHAH", message["text"])
        if spoken and not self._speaking and not self._modal_open:
            self._speak(" ".join(spoken), "roman_urdu")

    def _on_scheduler_tick_failed(self, message):
        self._tick_busy = False
        self._add_bubble("system", message)

    def _show_from_tray(self):
        self._wake_router.set_hud_visible(True)
        self.show()
        self.raise_()
        self.activateWindow()
        self._refresh_tray_tooltip()

    def _tray_toggle_listen(self):
        self._listen_button_clicked()
        self._tray_listen_action.setText(
            "Sunna band karo" if self._listening_on
            else "Sunna on karo")

    def _quit_from_tray(self):
        # The one true exit: after this, nothing can hear the
        # wake word until RIZSHAH is opened again (or autostart
        # brings it back at next login).
        self._quitting = True
        self._stop_speaking()
        self.listener.stop()
        if self._tray is not None:
            self._tray.hide()
        QApplication.quit()

    def closeEvent(self, event):  # noqa: N802 - Qt API
        decision = decide_close(
            close_to_tray_enabled=bool(getattr(
                self.agent.ai_config,
                "close_to_tray_enabled", True)),
            tray_available=self.tray_available,
            quitting=self._quitting,
            already_notified=self._tray_notified)
        if decision.action == "hide_to_tray":
            event.ignore()
            self.hide()
            self._wake_router.set_hud_visible(False)
            self._refresh_tray_tooltip()
            if decision.notify:
                self._tray_notified = True
                self._tray.showMessage(
                    "RIZSHAH tray mein chal raha hai",
                    "Window band hua, sunna nahi — 'Riz' / "
                    "'Rizshah' bolo to aa jaunga. Bilkul band "
                    "karna ho to tray icon par right-click → "
                    "Quit.")
            return
        self._stop_speaking()
        self.listener.stop()
        super().closeEvent(event)

    def _on_command_text_changed(self, text: str):
        # Typing while RIZSHAH speaks = interrupt, like talking.
        if text.strip() and self._speaking:
            self._stop_speaking()


_INSTANCE_LOCK = None  # kept alive for the process lifetime


def main() -> int:
    global _INSTANCE_LOCK
    app = QApplication(sys.argv)
    acquired, _INSTANCE_LOCK = acquire_single_instance(config_dir())
    if not acquired:
        # Second launch: never a second listener/tray. Autostart
        # (--tray) exits silently; a human double-click gets told.
        if second_launch_action(sys.argv) == "message":
            QMessageBox.information(
                None, "RIZSHAH", ALREADY_RUNNING_ROMAN_URDU)
        return 0
    window = RizshahWindow()
    if window.tray_available:
        # Closing the HUD must not kill the tray listener.
        app.setQuitOnLastWindowClosed(False)
    if starts_in_tray() and window.tray_available:
        # Autostart launch: resident + sleeping in tray, HUD
        # hidden until Basit says 'Riz'/'Rizshah' or opens
        # the tray (wake routing v0.14.5).
        window._wake_router.set_hud_visible(False)
        window._refresh_tray_tooltip()
    else:
        window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
