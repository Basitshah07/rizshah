"""Controlled UI actions (Phase 6): click / type / scroll.

Rules enforced in code, not by the model:
- Every action needs a human-readable target description
  ("the Save button") — no blind random clicking.
- Coordinates are bounds-checked against the real screen size.
- Actions are Level 3: explicit confirmation immediately before.
- Sensitive screens (password/banking/payment/security) are refused
  even with approval.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass

from .guard import assess_sensitive
from .providers import ScreenUnavailable

ACTION_KINDS = ("click", "type", "scroll")


@dataclass
class UIAction:
    kind: str                     # click | type | scroll
    target: str                   # required description, e.g. "Save button"
    x: int | None = None
    y: int | None = None
    text: str = ""                # for type
    direction: str = "down"       # for scroll: up | down
    amount: int = 3               # scroll clicks, 1..20
    screen_width: int = 1920
    screen_height: int = 1080
    context: str = ""             # window title / OCR text for guard

    def validate(self) -> list[str]:
        errors = []
        if self.kind not in ACTION_KINDS:
            errors.append(f"Unknown UI action kind: {self.kind}")
        if not (self.target or "").strip():
            errors.append(
                "Target description is required (no blind clicking).")
        if self.kind == "click":
            if self.x is None or self.y is None:
                errors.append("Click needs x and y coordinates.")
            elif not (0 <= self.x < self.screen_width
                      and 0 <= self.y < self.screen_height):
                errors.append(
                    f"Click ({self.x},{self.y}) is outside the screen "
                    f"({self.screen_width}x{self.screen_height}).")
        if self.kind == "type" and not self.text:
            errors.append("Type action needs text.")
        if self.kind == "scroll":
            if self.direction not in ("up", "down"):
                errors.append("Scroll direction must be up or down.")
            if not (1 <= int(self.amount) <= 20):
                errors.append("Scroll amount must be between 1 and 20.")
        return errors

    def describe(self) -> str:
        if self.kind == "click":
            return (f"Click '{self.target}' at ({self.x},{self.y})")
        if self.kind == "type":
            return f"Type into '{self.target}': {self.text[:60]!r}"
        return (f"Scroll {self.direction} {self.amount} on "
                f"'{self.target}'")


def plan_ui_action(action: UIAction) -> dict:
    """Validate + guard-check an action without executing it."""
    errors = action.validate()
    if errors:
        return {"ok": False, "status": "invalid", "errors": errors,
                "description": action.describe()}
    assessment = assess_sensitive(action.context, action.target)
    if assessment.sensitive:
        return {"ok": False, "status": "denied",
                "description": action.describe(),
                "sensitive": assessment.to_dict(),
                "error": ("Refused: this looks like a sensitive screen "
                          f"({', '.join(assessment.reasons)}). RIZSHAH "
                          "never automates password, banking, payment "
                          "or security screens.")}
    return {"ok": True, "status": "awaiting_approval",
            "risk_level": 3, "description": action.describe(),
            "message": ("Level 3 action: explicit confirmation "
                        "required immediately before execution.")}


class MockUIBackend:
    """Test backend: records actions instead of moving a real mouse."""
    name = "mock-ui"

    def __init__(self):
        self.performed: list[UIAction] = []

    def perform(self, action: UIAction) -> dict:
        self.performed.append(action)
        return {"ok": True, "verified": True, "provider": self.name,
                "message": f"Performed: {action.describe()}"}


class PyAutoGUIBackend:
    """Optional real backend: pip install pyautogui (Windows laptop).

    Guarded: unavailable package or non-Windows desktop session
    reports honestly. Never runs on this build server in tests.
    """
    name = "pyautogui"

    def available(self) -> bool:
        try:
            import pyautogui  # noqa: F401
            return True
        except ImportError:
            return False

    def perform(self, action: UIAction) -> dict:
        try:
            import pyautogui
        except ImportError as exc:
            raise ScreenUnavailable(
                "UI automation needs the optional pyautogui package "
                "(pip install pyautogui) on the Windows laptop. "
                "No mouse/keyboard action was faked.") from exc
        pyautogui.FAILSAFE = True  # slam mouse to corner to abort
        if action.kind == "click":
            pyautogui.click(action.x, action.y)
        elif action.kind == "type":
            pyautogui.typewrite(action.text, interval=0.02)
        elif action.kind == "scroll":
            clicks = action.amount if action.direction == "up" \
                else -action.amount
            pyautogui.scroll(clicks)
        return {"ok": True, "verified": False, "provider": self.name,
                "message": (f"Sent: {action.describe()} "
                            "(verify visually on the laptop).")}


def execute_ui_action(action: UIAction, backend=None,
                      approved: bool = False,
                      explicit_confirm: bool = False) -> dict:
    """Level 3 gate + sensitive guard + validated execution."""
    plan = plan_ui_action(action)
    if not plan["ok"]:
        return plan
    if not (approved and explicit_confirm):
        return plan  # awaiting_approval, nothing executed
    backend = backend or PyAutoGUIBackend()
    try:
        result = backend.perform(action)
    except ScreenUnavailable as exc:
        return {"ok": False, "status": "failed",
                "description": action.describe(), "error": str(exc)}
    return {"status": "completed", "description": action.describe(),
            **result}
