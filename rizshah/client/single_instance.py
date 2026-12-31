"""Single-instance guard (v0.14.6, monitor fix).

Two RIZSHAH processes = two mic listeners, two tray icons and
double commands. A QLockFile in the app-data dir makes the second
launch a no-op: a normal second launch shows a short message, a
``--tray`` (autostart) second launch exits silently.

Qt-free at import time so the decision logic is unit-testable on
the Linux build server; the real QLockFile is only constructed
through the injectable factory.
"""
from __future__ import annotations

from pathlib import Path

ALREADY_RUNNING_ROMAN_URDU = (
    "RIZSHAH pehle se chal raha hai. Dusri copy nahi kholi — "
    "pehli wali hi sun rahi hai. Tray icon ya khuli hui window "
    "se use karo.")


def lock_path(config_directory) -> Path:
    return Path(config_directory) / "rizshah.lock"


def second_launch_action(argv) -> str:
    """What a second launch should do: 'silent' for autostart
    (--tray), 'message' for a human double-click."""
    return "silent" if "--tray" in (argv or []) else "message"


def _default_lock_factory(path: str):
    from PySide6.QtCore import QLockFile
    lock = QLockFile(path)
    # A crashed instance must not lock Basit out forever: Qt
    # already reclaims locks whose PID is dead; stale timeout
    # additionally bounds a hung-but-alive holder's lock file.
    lock.setStaleLockTime(30_000)
    return lock


def acquire_single_instance(config_directory, lock_factory=None):
    """Try to become THE instance.

    Returns (acquired: bool, lock_or_none). The caller must keep
    the lock object alive for the process lifetime. Any failure
    to even create the lock (no Qt, unwritable dir) fails OPEN —
    RIZSHAH still starts; a guard must never brick the app.
    """
    factory = lock_factory or _default_lock_factory
    try:
        Path(config_directory).mkdir(parents=True, exist_ok=True)
        lock = factory(str(lock_path(config_directory)))
        acquired = bool(lock.tryLock(100))
    except Exception:
        return True, None
    return acquired, (lock if acquired else None)
