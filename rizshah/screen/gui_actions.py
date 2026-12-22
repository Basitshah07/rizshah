"""GUI action execution (v0.14 scope upgrade): RIZSHAH acts on
what it sees — e.g. Gmail open, Basit: "Ahmed ko mail karo ke kal
meeting hai" -> plan -> HIS approval -> click Compose, type,
STOP before Send -> separate explicit approval for Send.

Safety contract:
- Vision model only PROPOSES structured action JSON; every step
  is strictly validated (allowlisted actions/keys, coordinates
  0-1000 relative, text length capped). Invented actions are
  rejected, never executed.
- NOTHING clicks/types without Basit's approval of the exact
  step list. A final Send/submit step needs its OWN separate
  approval.
- Sensitive screens (password/banking/OTP/payment) -> automation
  refused outright, approval or not.
- Max 12 steps per task, stop flag honoured between steps,
  frame re-captured after execution to verify/report change.
- pyautogui guarded import; honest message if missing.
"""
from __future__ import annotations

import json
import re

from .guard import assess_sensitive

MAX_STEPS = 12
MAX_TEXT_LEN = 2000
ACTIONS = ("click", "double_click", "type", "scroll", "key",
           "wait", "done")
ALLOWED_KEYS = {
    "enter", "tab", "esc", "escape", "backspace", "delete",
    "space", "up", "down", "left", "right", "home", "end",
    "pageup", "pagedown", "ctrl+a", "ctrl+c", "ctrl+v",
    "ctrl+x", "ctrl+z", "ctrl+s", "ctrl+f", "ctrl+enter",
    "alt+tab",
}
_SEND_WORDS = re.compile(
    r"\b(send|bhejo|bhej do|submit|post karo|publish)\b", re.I)


class ActionPlanError(ValueError):
    """Vision proposed something invalid/unsafe — never executed."""


def validate_action(raw) -> dict:
    """One proposed step -> normalized dict, or ActionPlanError."""
    if not isinstance(raw, dict):
        raise ActionPlanError(f"step object nahi hai: {raw!r}")
    action = str(raw.get("action") or "").strip().lower()
    if action not in ACTIONS:
        raise ActionPlanError(
            f"invented/unknown action reject: {action!r} "
            f"(allowed: {', '.join(ACTIONS)})")
    step = {"action": action,
            "label": str(raw.get("label") or "")[:120],
            "say": str(raw.get("say") or "")[:200]}
    if action in ("click", "double_click", "scroll"):
        for axis in ("x", "y"):
            value = raw.get(axis)
            if not isinstance(value, (int, float)) or \
                    isinstance(value, bool) or \
                    not (0 <= value <= 1000):
                raise ActionPlanError(
                    f"{action} ka {axis} 0-1000 mein hona chahiye, "
                    f"mila: {value!r}")
            step[axis] = int(round(value))
    if action == "type":
        text = raw.get("text")
        if not isinstance(text, str) or not text:
            raise ActionPlanError("type step mein text khaali hai")
        if len(text) > MAX_TEXT_LEN:
            raise ActionPlanError(
                f"type text bohat lamba hai ({len(text)} chars, "
                f"max {MAX_TEXT_LEN})")
        step["text"] = text
    if action == "scroll":
        amount = raw.get("amount", -5)
        if not isinstance(amount, (int, float)) or \
                isinstance(amount, bool) or \
                not (-20 <= amount <= 20):
            raise ActionPlanError(f"scroll amount ghalat: {amount!r}")
        step["amount"] = int(amount)
    if action == "key":
        key = str(raw.get("key") or "").strip().lower()
        if key not in ALLOWED_KEYS:
            raise ActionPlanError(
                f"key allowlist mein nahi: {key!r}")
        step["key"] = key
    if action == "wait":
        seconds = raw.get("seconds", 1)
        if not isinstance(seconds, (int, float)) or \
                not (0 < seconds <= 10):
            raise ActionPlanError(f"wait seconds ghalat: {seconds!r}")
        step["seconds"] = float(seconds)
    # Final-send detection: a click whose label/say says Send is
    # gated behind its own separate approval, always.
    step["is_final_send"] = bool(
        action in ("click", "double_click", "key")
        and _SEND_WORDS.search(
            f"{step['label']} {step['say']} "
            f"{raw.get('target') or ''}"))
    return step


def parse_action_plan(raw_text: str) -> dict:
    """Vision reply -> {say, steps:[validated...]} or raise.

    Expected JSON: {"say": "...", "steps": [{action,...}, ...]}"""
    match = re.search(r"\{.*\}", raw_text or "", re.S)
    if not match:
        raise ActionPlanError(
            "vision model ne action plan JSON nahi diya")
    try:
        data = json.loads(match.group(0))
    except ValueError as exc:
        raise ActionPlanError(f"plan JSON parse fail: {exc}") from exc
    if not isinstance(data, dict) or \
            not isinstance(data.get("steps"), list):
        raise ActionPlanError("plan mein steps list nahi hai")
    if len(data["steps"]) > MAX_STEPS:
        raise ActionPlanError(
            f"plan mein {len(data['steps'])} steps hain, max "
            f"{MAX_STEPS} allowed — chhota plan banao")
    steps = [validate_action(s) for s in data["steps"]]
    steps = [s for s in steps if s["action"] != "done"]
    if not steps:
        raise ActionPlanError("plan mein koi asal step nahi hai")
    return {"say": str(data.get("say") or "")[:300], "steps": steps}


def plan_prompt(command: str, screen_context: str = "") -> str:
    """Ask the vision model for a strict action plan JSON."""
    return (
        "Tum RIZSHAH ho, Basit ke laptop par. Screenshot mein jo "
        "screen hai usi par ye kaam karna hai: "
        f"\"{command}\"\n"
        + (f"Screen context: {screen_context}\n"
           if screen_context else "")
        + "Sirf JSON do, koi aur text nahi, is shape mein:\n"
        '{"say": "<ek jumla Roman Urdu mein ke kya karne laga '
        'hoon>", "steps": [{"action": "click", "x": 0-1000, '
        '"y": 0-1000, "label": "<kis cheez par click>"}, '
        '{"action": "type", "text": "<likhne wala text>"}, '
        '{"action": "key", "key": "tab"}]}\n'
        "Rules: coordinates screenshot ke hisaab se 0-1000 "
        "relative (x left se, y top se). Actions sirf: click, "
        "double_click, type, scroll, key, wait. Max 12 steps. "
        "Email/message ka final Send wala click step label mein "
        "'Send' lazmi likho taake alag approval mile. Password, "
        "OTP, card ya bank wali jagah par kabhi click/type mat "
        "karo. Jo cheez screen par nazar nahi aa rahi us ka "
        "step mat banao.")


def describe_steps(steps: list) -> str:
    """Human step list for Basit's approval dialog — exact."""
    lines = []
    for i, step in enumerate(steps, 1):
        action = step["action"]
        if action in ("click", "double_click"):
            what = (f"{'Double-click' if action == 'double_click' else 'Click'}"
                    f" — {step['label'] or 'screen point'} "
                    f"(x={step['x']}, y={step['y']})")
        elif action == "type":
            preview = step["text"][:80].replace("\n", " ")
            what = f"Type: \"{preview}\""
        elif action == "key":
            what = f"Key: {step['key']}"
        elif action == "scroll":
            what = f"Scroll ({step['amount']}) at " \
                   f"x={step['x']}, y={step['y']}"
        elif action == "wait":
            what = f"Wait {step['seconds']}s"
        else:
            what = action
        if step.get("is_final_send"):
            what += "  ⚠ FINAL SEND — alag approval chahiye"
        lines.append(f"{i}. {what}")
    return "\n".join(lines)


def scale_coords(x: int, y: int, width: int, height: int):
    """0-1000 relative -> real pixels, clamped to the screen."""
    px = min(max(round(x / 1000 * width), 0), max(width - 1, 0))
    py = min(max(round(y / 1000 * height), 0), max(height - 1, 0))
    return px, py


class GuiActionExecutor:
    """Executes an APPROVED plan via pyautogui (injectable fake
    for tests). Approval gating lives here too, defence in depth:
    execute() refuses without approved=True, and a final-send
    step refuses without send_approved=True."""

    def __init__(self, pyautogui_module=None, screen_size=None,
                 sleeper=None):
        self._pyautogui = pyautogui_module
        self._screen_size = screen_size
        self._sleep = sleeper
        self.stop_requested = False

    def _gui(self):
        if self._pyautogui is not None:
            return self._pyautogui
        try:
            import pyautogui
        except ImportError as exc:
            raise ActionPlanError(
                "Screen par action ke liye pyautogui chahiye jo "
                "is build mein nahi mila — action nahi hua, "
                "kuch fake nahi kiya. (pyautogui missing)") from exc
        pyautogui.FAILSAFE = True  # mouse corner = emergency stop
        return pyautogui

    def available(self) -> bool:
        if self._pyautogui is not None:
            return True
        try:
            import pyautogui  # noqa: F401
            return True
        except ImportError:
            return False

    def screen_size(self):
        if self._screen_size:
            return self._screen_size
        size = self._gui().size()
        return int(size[0]), int(size[1])

    def request_stop(self):
        self.stop_requested = True

    def execute(self, steps: list, approved: bool = False,
                send_approved: bool = False,
                screen_context: str = "") -> dict:
        if not approved:
            return {"ok": False, "kind": "not_approved",
                    "executed": 0,
                    "message": "Approval nahi mila — screen par "
                               "koi click/type nahi hua."}
        assessment = assess_sensitive(screen_context)
        if assessment.sensitive:
            return {"ok": False, "kind": "sensitive_refused",
                    "executed": 0,
                    "message": "Screen sensitive lag rahi hai ("
                               + ", ".join(assessment.reasons)
                               + ") — automation refused, "
                               "approval ke bawajood bhi."}
        if len(steps) > MAX_STEPS:
            return {"ok": False, "kind": "too_many_steps",
                    "executed": 0,
                    "message": f"{len(steps)} steps max "
                               f"{MAX_STEPS} se zyada hain."}
        gui = self._gui()
        width, height = self.screen_size()
        self.stop_requested = False
        executed = []
        for step in steps:
            if self.stop_requested:
                return {"ok": False, "kind": "stopped",
                        "executed": len(executed),
                        "message": f"STOP dabaa diya gaya — "
                                   f"{len(executed)} step(s) ke "
                                   "baad ruk gaya."}
            if step.get("is_final_send") and not send_approved:
                return {"ok": False,
                        "kind": "send_approval_needed",
                        "executed": len(executed),
                        "message": "Final Send se pehle ruk gaya "
                                   "hoon — Send ke liye alag "
                                   "approval do to bhej dunga. "
                                   "Abhi kuch bheja nahi gaya."}
            self._run_step(gui, step, width, height)
            executed.append(step)
        return {"ok": True, "kind": "completed",
                "executed": len(executed),
                "message": f"{len(executed)} step(s) execute ho "
                           "gaye."}

    def _run_step(self, gui, step: dict, width: int, height: int):
        action = step["action"]
        if action in ("click", "double_click", "scroll"):
            px, py = scale_coords(step["x"], step["y"],
                                  width, height)
        if action == "click":
            gui.click(px, py)
        elif action == "double_click":
            gui.doubleClick(px, py)
        elif action == "type":
            # write() handles ASCII; Urdu text via clipboard paste
            # would need clipboard access (excluded by design), so
            # typewrite with interval and let verification report.
            gui.write(step["text"], interval=0.01)
        elif action == "scroll":
            gui.scroll(step["amount"], x=px, y=py)
        elif action == "key":
            if "+" in step["key"]:
                gui.hotkey(*step["key"].split("+"))
            else:
                gui.press(step["key"])
        elif action == "wait":
            if self._sleep:
                self._sleep(step["seconds"])
            else:
                import time
                time.sleep(step["seconds"])
        if self._sleep:
            self._sleep(0.35)  # let UI settle between steps
