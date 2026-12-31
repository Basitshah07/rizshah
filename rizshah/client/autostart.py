"""Windows autostart + tray background mode (v0.14.4).

Basit (2026-12-28): saying "Rizshah" / "Riz" should enable
RIZSHAH without opening it manually. That needs a resident
process, so this module owns the two honest pieces:

- Windows autostart: an HKCU ``Run`` registry value (current
  user only, no admin rights) that launches RIZSHAH with
  ``--tray`` at login. Default OFF — Basit turns it on himself
  in Settings; nothing registers itself behind his back.
- The tray/close decision logic the HUD drives: closing the
  window hides to tray (still listening) instead of quitting,
  unless Basit disabled close-to-tray or chose Quit in the tray
  menu. Quit really quits.

Honest limit, stated in docs/UI and never hidden: if the app is
fully closed with no tray/background process running, it cannot
hear anything. Autostart + tray is what keeps a process alive
to hear the wake word; wake accuracy on Basit's mic/room stays
laptop-unverified until his own test.

The registry backend is injectable so every path is unit-tested
with a fake on any OS; the real ``winreg`` backend is imported
lazily and only on Windows.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "RIZSHAH"
TRAY_FLAG = "--tray"

CLOSED_APP_LIMIT_ROMAN_URDU = (
    "Agar RIZSHAH bilkul band ho aur tray mein bhi na chal raha "
    "ho to ye kuch nahi sun sakta — wake word ke liye background "
    "process chal raha hona zaroori hai. Isi liye Settings mein "
    "autostart on karne se ye login par khud tray mein aa jayega.")
CLOSED_APP_LIMIT_ENGLISH = (
    "If RIZSHAH is fully closed with no tray/background process "
    "running, it cannot hear anything — the wake word needs a "
    "resident process. Turning on autostart in Settings starts "
    "it in the tray at login.")


def _quote(path: str) -> str:
    path = str(path)
    return path if path.startswith('"') else f'"{path}"'


def build_autostart_command(executable: str | None = None,
                            frozen: bool | None = None) -> str:
    """The exact command Windows runs at login.

    Packaged build (PyInstaller): ``"C:\\...\\RIZSHAH.exe" --tray``
    so it starts hidden in the tray, listening. Source run:
    ``"python.exe" -m rizshah.client --tray``.
    """
    exe = executable or sys.executable
    is_frozen = bool(getattr(sys, "frozen", False)) \
        if frozen is None else frozen
    if is_frozen:
        return f"{_quote(exe)} {TRAY_FLAG}"
    return f"{_quote(exe)} -m rizshah.client {TRAY_FLAG}"


def starts_in_tray(argv: list[str] | None = None) -> bool:
    """True when launched by autostart (``--tray``): HUD stays
    hidden, tray icon + listening carry on."""
    args = sys.argv[1:] if argv is None else argv
    return TRAY_FLAG in args


@dataclass(frozen=True)
class CloseDecision:
    action: str            # "hide_to_tray" | "quit"
    notify: bool = False   # show the one-time tray explanation


def decide_close(*, close_to_tray_enabled: bool,
                 tray_available: bool, quitting: bool,
                 already_notified: bool) -> CloseDecision:
    """Window-close policy, pure and tested.

    Hide to tray only when Basit left close-to-tray on AND a
    tray actually exists — otherwise closing must really close,
    never strand a hidden process he cannot reach. An explicit
    tray Quit always quits."""
    if quitting or not close_to_tray_enabled or not tray_available:
        return CloseDecision("quit")
    return CloseDecision("hide_to_tray",
                         notify=not already_notified)


class WinRegBackend:
    """Real HKCU Run-key backend. Windows only; imported lazily
    so this module loads (and tests) on Linux/macOS."""

    def __init__(self):
        import winreg  # noqa: F401  (Windows stdlib)
        self._winreg = winreg

    def get(self) -> str | None:
        winreg = self._winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                RUN_KEY) as key:
                value, _ = winreg.QueryValueEx(key, VALUE_NAME)
                return str(value)
        except FileNotFoundError:
            return None

    def set(self, command: str) -> None:
        winreg = self._winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                              RUN_KEY) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0,
                              winreg.REG_SZ, command)

    def delete(self) -> None:
        winreg = self._winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY,
                                0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, VALUE_NAME)
        except FileNotFoundError:
            pass  # already off — that is the wanted state


class AutostartManager:
    """Autostart status/apply with honest results.

    ``backend`` is injectable for tests. Without one, the real
    registry is used on Windows and every call reports
    ``supported=False`` elsewhere instead of pretending."""

    def __init__(self, backend=None, platform: str | None = None,
                 command: str | None = None):
        self._platform = platform or sys.platform
        self._command = command or build_autostart_command()
        self._backend = backend
        self._backend_error = ""
        if backend is None and self.supported:
            try:
                self._backend = WinRegBackend()
            except Exception as exc:  # winreg missing/broken
                self._backend_error = str(exc)

    @property
    def supported(self) -> bool:
        return self._platform.startswith("win")

    @property
    def command(self) -> str:
        return self._command

    def status(self) -> dict:
        """{supported, enabled, matches, value, error}.

        ``enabled`` = a RIZSHAH Run value exists; ``matches`` =
        it is exactly this install's command (a stale path from
        an old folder reads enabled-but-not-matching, so the UI
        can offer to fix it instead of claiming all is well)."""
        if not self.supported:
            return {"supported": False, "enabled": False,
                    "matches": False, "value": None,
                    "error": "autostart sirf Windows par hai"}
        if self._backend is None:
            return {"supported": True, "enabled": False,
                    "matches": False, "value": None,
                    "error": self._backend_error or
                    "registry backend nahi mila"}
        try:
            value = self._backend.get()
        except OSError as exc:
            return {"supported": True, "enabled": False,
                    "matches": False, "value": None,
                    "error": str(exc)}
        return {"supported": True, "enabled": value is not None,
                "matches": value == self._command,
                "value": value, "error": ""}

    def set_enabled(self, enabled: bool) -> dict:
        """Apply and read back. Success is only claimed when the
        registry actually holds the wanted state afterwards —
        never from the write call alone."""
        if not self.supported:
            return {"ok": False, "enabled": False,
                    "message": "Autostart sirf Windows par kaam "
                    "karta hai — is system par on nahi hua. "
                    "(English: autostart is Windows-only.)"}
        if self._backend is None:
            return {"ok": False, "enabled": False,
                    "message": "Registry khul nahi saka"
                    f" ({self._backend_error}) — autostart "
                    "change nahi hua."}
        try:
            if enabled:
                self._backend.set(self._command)
            else:
                self._backend.delete()
        except OSError as exc:
            return {"ok": False,
                    "enabled": self.status()["enabled"],
                    "message": f"Registry mein likhna fail ho "
                    f"gaya ({exc}) — autostart change nahi hua."}
        after = self.status()
        ok = after["enabled"] is bool(enabled) and (
            after["matches"] if enabled else True)
        if ok and enabled:
            message = ("✓ Autostart ON hai — Windows login par "
                       "RIZSHAH khud tray mein aa jayega aur "
                       "'Riz' / 'Rizshah' sun sakega.")
        elif ok:
            message = ("✓ Autostart OFF kar diya — login par "
                       "RIZSHAH khud nahi khulega.")
        else:
            message = ("Registry likha gaya lekin wapas parhne "
                       "par wohi haal nahi mila — autostart ka "
                       "daawa nahi kar sakta, Settings dobara "
                       "check karo.")
        return {"ok": ok, "enabled": after["enabled"],
                "message": message}


def autostart_status_text(status: dict) -> str:
    """One honest Roman Urdu line for Settings/tray tooltip."""
    if not status.get("supported"):
        return "Autostart: sirf Windows par (is system par nahi)."
    if status.get("error"):
        return f"Autostart: check nahi ho saka ({status['error']})."
    if status.get("enabled") and status.get("matches"):
        return ("Autostart ON — login par tray mein khud aa "
                "jayega.")
    if status.get("enabled"):
        return ("Autostart entry hai lekin purani jagah ki taraf "
                "ishara karti hai — Save karne se is install ki "
                "sahi entry lag jayegi.")
    return ("Autostart OFF — login par khud nahi khulega; "
            "'Riz' sunne ke liye pehle khud kholna hoga.")


def default_manager() -> AutostartManager:
    return AutostartManager(
        command=build_autostart_command(
            executable=os.path.abspath(sys.executable)))
