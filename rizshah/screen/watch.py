"""LIVE SCREEN WATCH (v0.14 scope upgrade).

Basit: one-time screenshot is not enough — RIZSHAH should properly
watch his screen, know what is running, and act on context
commands ("is Gmail par mail karni hai").

Honest design within the free tier (~100 Groq requests/day):
- OFF by default. Only Basit's explicit toggle turns it on, with
  a clear ON indicator. Never starts by itself.
- While ON, a frame is captured locally every ~3s (Pillow) and a
  cheap local diff decides if the screen changed meaningfully.
- Vision analysis is sent ONLY on meaningful change or command,
  throttled to at most one call per ~10s, last analysis cached.
  Unchanged screen = zero quota spent. This is NOT true video.
- Current screen state (active app/site + summary + elements) is
  kept for the HUD panel and fed to the brain as context.
- Frames live in memory; nothing is written to disk.
- v0.14.9: foreground window title is checked locally before
  every capture; a sensitive title (banking/password/OTP/
  payment/wallet) pauses watch - no capture, no upload.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from .vision import (capture_screen_jpeg,
                     foreground_sensitive_reasons, image_data_uri)

POLL_SECONDS = 3.0
MIN_VISION_INTERVAL = 10.0     # quota guard: max ~6 vision/min
DIFF_THRESHOLD = 6.0           # mean abs pixel diff (0-255 scale)
THUMB_SIZE = (64, 36)

WATCH_QUESTION = (
    "Ye meri laptop screen hai. Sirf JSON do, koi aur text nahi: "
    '{"app": "<active app ya website ka naam>", '
    '"summary": "<ek jumla: screen par kya ho raha hai>", '
    '"elements": ["<visible buttons/fields ke naam, max 8>"]} '
    "Password/OTP/card/bank details kabhi mat likho.")


def frame_thumbnail(jpeg_bytes: bytes):
    """Tiny grayscale fingerprint for cheap local diffing."""
    import io
    from PIL import Image
    image = Image.open(io.BytesIO(jpeg_bytes)).convert("L")
    return image.resize(THUMB_SIZE)


def frame_difference(prev_thumb, cur_thumb) -> float:
    """Mean absolute pixel difference between two thumbnails."""
    if prev_thumb is None or cur_thumb is None:
        return 255.0
    prev = list(prev_thumb.getdata())
    cur = list(cur_thumb.getdata())
    if len(prev) != len(cur) or not prev:
        return 255.0
    return sum(abs(a - b) for a, b in zip(prev, cur)) / len(prev)


def parse_watch_state(raw: str) -> dict:
    """Tolerant parse of the vision JSON state reply."""
    match = re.search(r"\{.*\}", raw or "", re.S)
    if match:
        try:
            data = json.loads(match.group(0))
            if isinstance(data, dict):
                elements = data.get("elements") or []
                return {
                    "app": str(data.get("app") or "")[:80],
                    "summary": str(data.get("summary") or "")[:300],
                    "elements": [str(e)[:60] for e in elements
                                 if str(e).strip()][:8],
                }
        except (ValueError, TypeError):
            pass
    # Model answered in prose: keep it as the summary, honestly.
    return {"app": "", "summary": (raw or "").strip()[:300],
            "elements": []}


@dataclass
class WatchState:
    enabled: bool = False           # default OFF, Basit's toggle
    app: str = ""
    summary: str = ""
    elements: list = field(default_factory=list)
    last_vision_at: float = float('-inf')
    vision_calls: int = 0
    last_error: str = ""
    last_change_at: float = 0.0

    def status_line(self) -> str:
        if not self.enabled:
            return ("👁 LIVE WATCH: OFF — screen nahi dekh raha. "
                    "ON karne par hi watch shuru hoga.")
        where = self.app or "screen"
        detail = self.summary or "pehla frame analyze ho raha hai…"
        return (f"👁 LIVE WATCH: ON — {where}: {detail} "
                f"(vision calls is session: {self.vision_calls}, "
                "quota bachane ke liye sirf change par analyze "
                "karta hoon)")

    def context_text(self) -> str:
        """Screen context fed to the brain for commands like
        'is par mail karo' / 'ye wala button dabao'."""
        if not self.enabled or not (self.app or self.summary):
            return ""
        parts = [f"Current screen (live watch): app/site = "
                 f"{self.app or 'unknown'}; {self.summary}"]
        if self.elements:
            parts.append("Visible elements: "
                         + ", ".join(self.elements))
        return " ".join(parts)


class ScreenWatcher:
    """Poll -> local diff -> throttled vision analysis -> state.

    All collaborators injectable (capture, provider, clock) so
    diff/throttle/cache logic is unit-tested without a screen."""

    def __init__(self, provider_getter=None, capture_fn=None,
                 clock=None, min_interval: float = MIN_VISION_INTERVAL,
                 diff_threshold: float = DIFF_THRESHOLD,
                 title_provider=None):
        # v0.14.9 pre-vision gate: foreground title checked
        # locally before capture; None = real Win32 title.
        self._title_provider = title_provider
        self.state = WatchState()
        self._provider_getter = provider_getter
        self._capture_fn = capture_fn or capture_screen_jpeg
        self._clock = clock or time.monotonic
        self.min_interval = min_interval
        self.diff_threshold = diff_threshold
        self._last_thumb = None
        self._last_jpeg: bytes | None = None
        self._pending_change = False

    # -- toggle -----------------------------------------------------
    def set_enabled(self, enabled: bool) -> WatchState:
        self.state.enabled = bool(enabled)
        if not enabled:
            # Turning OFF forgets the frame immediately.
            self._last_thumb = None
            self._last_jpeg = None
            self._pending_change = False
        return self.state

    @property
    def last_jpeg(self) -> bytes | None:
        """Latest frame (memory only) for action planning."""
        return self._last_jpeg

    # -- polling ------------------------------------------------------
    def poll_once(self, force_analyze: bool = False) -> dict:
        """One watch tick. Returns {enabled, changed, analyzed,
        throttled, state}. Vision is called only on meaningful
        change (or force, e.g. Basit just gave a command) and
        never more often than min_interval — free quota guard."""
        if not self.state.enabled:
            return {"enabled": False, "changed": False,
                    "analyzed": False, "throttled": False,
                    "sensitive_blocked": False,
                    "state": self.state}
        reasons = foreground_sensitive_reasons(
            self._title_provider)
        if reasons:
            # Sensitive foreground window: do not even capture,
            # forget the previous frame so action planning
            # cannot reuse it, spend zero quota. Title check
            # each tick is local and cheap.
            self._last_thumb = None
            self._last_jpeg = None
            self._pending_change = False
            self.state.app = ""
            self.state.summary = (
                "sensitive screen samne hai - LIVE WATCH ne "
                "photo nahi li aur kuch bheja nahi")
            self.state.elements = []
            self.state.last_error = (
                "Samne wali window sensitive lag rahi hai "
                f"({', '.join(reasons)}), is liye LIVE WATCH "
                "ruk gaya hai - koi screenshot nahi liya, "
                "kuch Groq ko nahi gaya. Window band karne "
                "par watch khud dobara shuru ho jayega.")
            return {"enabled": True, "changed": False,
                    "analyzed": False, "throttled": False,
                    "sensitive_blocked": True,
                    "state": self.state}
        jpeg, _w, _h = self._capture_fn()
        thumb = frame_thumbnail(jpeg)
        diff = frame_difference(self._last_thumb, thumb)
        changed = self._last_thumb is None or \
            diff >= self.diff_threshold
        self._last_thumb = thumb
        self._last_jpeg = jpeg
        now = self._clock()
        if changed:
            self.state.last_change_at = now
            self._pending_change = True
        want = force_analyze or self._pending_change
        if not want:
            return {"enabled": True, "changed": changed,
                    "analyzed": False, "throttled": False,
                    "sensitive_blocked": False,
                    "state": self.state}
        if not force_analyze and \
                now - self.state.last_vision_at < self.min_interval:
            # Changed, but too soon: keep cached analysis, spend
            # zero quota, retry next tick.
            return {"enabled": True, "changed": changed,
                    "analyzed": False, "throttled": True,
                    "sensitive_blocked": False,
                    "state": self.state}
        analyzed = self._analyze(jpeg, now)
        return {"enabled": True, "changed": changed,
                "analyzed": analyzed, "throttled": False,
                "sensitive_blocked": False,
                "state": self.state}

    def _analyze(self, jpeg: bytes, now: float) -> bool:
        provider = self._provider_getter() \
            if self._provider_getter else None
        if provider is None or not getattr(provider, "configured",
                                           False) or \
                not hasattr(provider, "chat_vision"):
            self.state.last_error = (
                "Vision ke liye Groq key chahiye — SETTINGS mein "
                "free key lagao, phir LIVE WATCH asal analyze "
                "karega. Abhi sirf local change detect ho raha "
                "hai, screen ki tafseel nahi aa sakti.")
            self.state.last_vision_at = now  # don't spam retries
            return False
        try:
            try:
                # LIVE WATCH is non-essential for the daily budget:
                # refused first when quota is in reserve (v0.14.7).
                raw = provider.chat_vision(
                    WATCH_QUESTION, image_data_uri(jpeg),
                    language="roman_urdu", essential=False)
            except TypeError:
                raw = provider.chat_vision(
                    WATCH_QUESTION, image_data_uri(jpeg),
                    language="roman_urdu")
        except Exception as exc:  # honest state, keep watching
            self.state.last_error = (
                f"Vision analyze fail: {exc} — cached state "
                "dikhaya ja raha hai, quota bachane ke liye "
                "thodi dair baad dobara try hoga.")
            self.state.last_vision_at = now
            return False
        parsed = parse_watch_state(raw)
        self.state.app = parsed["app"]
        self.state.summary = parsed["summary"]
        self.state.elements = parsed["elements"]
        self.state.last_error = ""
        self.state.last_vision_at = now
        self.state.vision_calls += 1
        self._pending_change = False
        return True
