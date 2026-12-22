"""RIZSHAH Jarvis-style HUD window (PySide6).

Design: near-black theme, cyan glow, animated rotating core rings, voice
waveform bars, and a live-looking code stream panel. The code stream is a
VISUAL EFFECT ONLY (Basit's direction) — real code runs in the background
core, never as fake on-screen execution.

Status honesty: this file is syntax-checked on the Linux build server but
CANNOT be GUI-verified there (no display / no PySide6). First real visual
verification happens on Basit's Windows laptop or a Windows CI runner.
"""
from __future__ import annotations

import math
import sys

try:
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QColor, QPainter, QPen
    from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel,
                                   QLineEdit, QMainWindow, QMessageBox,
                                   QPushButton, QTextEdit, QVBoxLayout,
                                   QWidget)
except ImportError as exc:  # clear, honest failure
    raise SystemExit(
        "RIZSHAH HUD needs PySide6:  pip install PySide6\n"
        f"(import error: {exc})") from exc

from ..app import Rizshah

CODE_LINES = [
    "class RizshahBrain:",
    "    intent = detect(user_voice)",
    "    plan = planner.build(intent)",
    "    for step in plan.steps:",
    "        tool = registry.validate(step)",
    "        permission.check(tool.risk)",
    "        result = executor.run(tool)",
    "        verify(result)  # done",
    "    memory.save('task complete')",
    "    speak('Basit, kaam ho gaya.')",
]

STYLE = """
QMainWindow, QWidget { background: #010409; color: #E0F2FE;
    font-family: 'Segoe UI', sans-serif; }
QLabel#logo { font-size: 28px; font-weight: 900; letter-spacing: 4px;
    color: #F0F9FF; }
QLabel#sub { color: #67E8F9; font-size: 10px; letter-spacing: 2px; }
QLabel#panelTitle { color: #67E8F9; font-size: 11px; letter-spacing: 2px; }
QTextEdit { background: #020617; border: 1px solid #164E63;
    border-radius: 12px; color: #7DD3FC;
    font-family: Consolas, monospace; font-size: 12px; }
QLineEdit { background: #010409; border: 1px solid #155E75;
    border-radius: 12px; padding: 12px; color: #F0F9FF; font-size: 14px; }
QPushButton { background: #020617; border: 1px solid #155E75;
    color: #A5F3FC; border-radius: 14px; padding: 8px 14px; }
QPushButton:hover { background: #0891B2; color: white; }
"""


class CoreWidget(QWidget):
    """Animated arc-reactor style core: rotating rings + pulsing orb."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(240, 240)
        self._angle = 0
        self._pulse = 0.0
        timer = QTimer(self)
        timer.timeout.connect(self._tick)
        timer.start(33)  # ~30 fps, light on laptop CPU

    def _tick(self):
        self._angle = (self._angle + 2) % 360
        self._pulse += 0.08
        self.update()

    def paintEvent(self, event):  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        cx, cy = self.width() / 2, self.height() / 2
        base = min(self.width(), self.height()) / 2 - 8
        rings = [(base, 2, self._angle, Qt.DashLine),
                 (base * 0.82, 1, -self._angle * 2, Qt.SolidLine),
                 (base * 0.64, 2, self._angle, Qt.DotLine)]
        for radius, width, start, style in rings:
            pen = QPen(QColor("#22D3EE"), width, style)
            painter.setPen(pen)
            painter.drawArc(int(cx - radius), int(cy - radius),
                            int(radius * 2), int(radius * 2),
                            int(start * 16), 300 * 16)
        orb_r = base * 0.42 * (1 + 0.06 * math.sin(self._pulse))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#22D3EE"))
        painter.drawEllipse(int(cx - orb_r), int(cy - orb_r),
                            int(orb_r * 2), int(orb_r * 2))
        painter.setPen(QColor("#082F49"))
        painter.drawText(self.rect(), Qt.AlignCenter, "RIZSHAH")


class RizshahWindow(QMainWindow):
    def __init__(self, agent: Rizshah | None = None):
        super().__init__()
        self.agent = agent or Rizshah()
        self.setWindowTitle("RIZSHAH — Shah's Virtual Intelligent System")
        self.resize(1180, 720)
        self.setStyleSheet(STYLE)

        root = QWidget()
        layout = QVBoxLayout(root)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        logo = QLabel("RIZSHAH")
        logo.setObjectName("logo")
        sub = QLabel("SHAH'S VIRTUAL INTELLIGENT SYSTEM  •  CORE ONLINE")
        sub.setObjectName("sub")
        titles.addWidget(logo)
        titles.addWidget(sub)
        header.addLayout(titles)
        header.addStretch()
        layout.addLayout(header)

        body = QHBoxLayout()
        # Left: live-looking code stream (visual effect only)
        left = QVBoxLayout()
        left.addWidget(self._title("LIVE CODE STREAM"))
        self.code_view = QTextEdit(readOnly=True)
        left.addWidget(self.code_view)
        body.addLayout(left, 3)

        # Center: animated core
        center = QVBoxLayout()
        self.core = CoreWidget()
        center.addWidget(self.core)
        self.status_label = QLabel("Assalamualaikum Basit. Main hazir hoon.")
        self.status_label.setAlignment(Qt.AlignCenter)
        center.addWidget(self.status_label)
        body.addLayout(center, 3)

        # Right: result / system panel
        right = QVBoxLayout()
        right.addWidget(self._title("SYSTEM INTELLIGENCE"))
        self.output_view = QTextEdit(readOnly=True)
        self.output_view.setPlainText(
            "Brain: connected (local core)\n"
            "Tools: permission-gated\n"
            "Memory: SQLite\n"
            "Voice: Phase 5\n\n"
            "Command likho ya bolo — masalan:\n"
            "• system info dikhao\n"
            "• downloads organize karo\n"
            "• AI Projects naam ka folder banao")
        right.addWidget(self.output_view)
        body.addLayout(right, 3)
        layout.addLayout(body)

        modes = QHBoxLayout()
        for mode in ("CORE", "CODE", "VOICE", "FILES", "SAFETY"):
            button = QPushButton(mode)
            button.clicked.connect(
                lambda _=False, m=mode: self._set_mode(m))
            modes.addWidget(button)
        layout.addLayout(modes)

        self.command_input = QLineEdit()
        self.command_input.setPlaceholderText(
            "Command:  RIZSHAH, organize my Downloads…")
        self.command_input.returnPressed.connect(self._run_command)
        layout.addWidget(self.command_input)

        self.setCentralWidget(root)

        # Code-stream animation timer
        self._code_index = 0
        self._code_shown: list[str] = []
        code_timer = QTimer(self)
        code_timer.timeout.connect(self._tick_code)
        code_timer.start(850)

    @staticmethod
    def _title(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("panelTitle")
        return label

    def _tick_code(self):
        self._code_shown.append(CODE_LINES[self._code_index % len(CODE_LINES)])
        self._code_shown = self._code_shown[-14:]
        self._code_index += 1
        self.code_view.setPlainText("\n".join(self._code_shown) + "\n▌")

    def _set_mode(self, mode: str):
        self.status_label.setText(f"{mode} MODE")
        if mode == "SAFETY":
            self.output_view.setPlainText(
                "Permission Shield\n"
                "• Level 1: low risk, auto when enabled\n"
                "• Level 2: preview + your approval\n"
                "• Level 3: explicit confirmation\n"
                "• Permanent delete / shell: NEVER automatic\n"
                "• Passwords: never stored, never touched")
        elif mode == "VOICE":
            self.output_view.setPlainText(
                "Voice interface arrives in Phase 5 "
                "(push-to-talk, English + Roman Urdu).")

    def _run_command(self):
        text = self.command_input.text().strip()
        if not text:
            return
        self.command_input.clear()
        output = self.agent.handle(text)
        result = output["result"]
        if result["status"] == "awaiting_approval":
            answer = QMessageBox.question(
                self, "RIZSHAH — Approval",
                f"{result['summary']}\n\nApprove karein?")
            if answer == QMessageBox.Yes:
                output = self.agent.handle(text, approved=True,
                                           explicit_confirm=True)
                result = output["result"]
        self.status_label.setText(
            f"{output['intent']} • {result['status']}")
        self.output_view.setPlainText(
            f"Command: {text}\nIntent: {output['intent']}\n"
            f"Status: {result['status']}\n\n{result['summary']}")


def main() -> int:
    app = QApplication(sys.argv)
    window = RizshahWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
