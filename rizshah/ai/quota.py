"""Daily self-imposed API budget ledger (v0.14.7, monitor P1).

Groq's free tier is roughly ~100 requests/day shared across brain,
Whisper and vision (checked 2026-12-22; actual per-model limits
vary, so this is RIZSHAH's OWN conservative budget, never presented
as Groq's verdict). Without a counter the budget could silently
exhaust — tray-mode room speech, LIVE WATCH vision and the second
"phrase the result" brain call all burn it — and Basit would only
learn from raw 429s, with no reserve left for real commands.

Design:
- Persistent JSON ledger in config_dir() (no key material, counts
  only), per provider, Asia/Karachi date rollover. Reloaded on
  every decision so separate provider instances (brain, Whisper)
  and Settings-save recreations share one count.
- Reserve logic: non-essential calls (LIVE WATCH vision, result
  phrasing, connection test) are refused first once usage reaches
  the reserve line; essential chat/Whisper/explicit vision run
  until the hard budget, then refuse honestly in Roman Urdu.
  Fast-path local commands never touch this ledger.
- Corrupt ledger: fail open with a fresh count and an honest note
  in the status line — never invent a number.
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

CATEGORIES = ("brain", "whisper", "vision", "test")
DEFAULT_BUDGET = 90          # conservative under ~100/day free tier
RESERVE_FRACTION = 0.70      # non-essential refused from 70% used
WARN_FRACTION = 0.90


def karachi_today(now: datetime | None = None) -> str:
    """Asia/Karachi calendar date (Basit's day, not UTC/server)."""
    if now is None:
        now = datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        local = now.astimezone(ZoneInfo("Asia/Karachi"))
    except Exception:
        # Pakistan has no DST; fixed UTC+5 is exact.
        local = now.astimezone(timezone(timedelta(hours=5)))
    return local.date().isoformat()


@dataclass
class QuotaDecision:
    allowed: bool
    status: dict
    message: str = ""


@dataclass
class DailyQuotaLedger:
    provider: str = "groq"
    path: Path | None = None
    budget: int = DEFAULT_BUDGET
    clock: object = None  # callable -> datetime, injectable in tests
    _lock: threading.RLock = field(default_factory=threading.RLock,
                                  repr=False)
    corrupt_recovered: bool = False

    def __post_init__(self):
        if self.path is None:
            from .config import config_dir
            self.path = config_dir() / "quota.json"
        self.path = Path(self.path)
        self.budget = max(1, int(self.budget))

    @property
    def reserve_from(self) -> int:
        return max(1, int(self.budget * RESERVE_FRACTION))

    def _today(self) -> str:
        now = self.clock() if callable(self.clock) else None
        return karachi_today(now)

    def _load(self, today: str) -> dict:
        """Today's per-category counts for this provider."""
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {c: 0 for c in CATEGORIES}
        except OSError:
            return {c: 0 for c in CATEGORIES}
        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("not a dict")
        except Exception:
            self.corrupt_recovered = True
            return {c: 0 for c in CATEGORIES}
        if data.get("date") != today:
            return {c: 0 for c in CATEGORIES}  # new Karachi day
        counts = ((data.get("providers") or {}).get(self.provider)
                  or {})
        out = {}
        for cat in CATEGORIES:
            try:
                out[cat] = max(0, int(counts.get(cat) or 0))
            except (TypeError, ValueError):
                out[cat] = 0
        return out

    def _save(self, today: str, counts: dict) -> None:
        # Preserve other providers' counts for the same day.
        providers = {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("date") == today:
                providers = dict(data.get("providers") or {})
        except Exception:
            providers = {}
        providers[self.provider] = counts
        payload = {"date": today, "providers": providers}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2),
                       encoding="utf-8")
        tmp.replace(self.path)

    def status(self) -> dict:
        with self._lock:
            today = self._today()
            counts = self._load(today)
        used = sum(counts.values())
        remaining = max(0, self.budget - used)
        if used >= self.budget:
            level = "exhausted"
        elif used >= int(self.budget * WARN_FRACTION):
            level = "warn90"
        elif used >= self.reserve_from:
            level = "reserve"
        else:
            level = "ok"
        line = (
            f"Aaj ke AI calls: {used}/{self.budget} "
            f"(ye RIZSHAH ka apna budget hai, Groq ki limit nahi).")
        if level == "reserve":
            line += (" Budget kam reh gaya hai — LIVE WATCH aur "
                     "extra calls rok di hain, asal commands ke "
                     "liye reserve rakha hai.")
        elif level == "warn90":
            line += " Budget khatam honay ke qareeb hai."
        elif level == "exhausted":
            line += (" Aaj ka budget khatam — kal (Pakistan time) "
                     "reset hoga. Local commands phir bhi chaltay "
                     "rahengay.")
        if self.corrupt_recovered:
            line += (" Note: purani quota file kharab mili thi, "
                     "count fresh shuru kiya hai.")
        return {"provider": self.provider, "date": today,
                "used": used, "budget": self.budget,
                "remaining": remaining, "categories": counts,
                "reserve_from": self.reserve_from,
                "level": level, "line": line,
                "corrupt_recovered": self.corrupt_recovered}

    def allows(self, essential: bool = True) -> bool:
        st = self.status()
        if st["used"] >= self.budget:
            return False
        if not essential and st["used"] >= self.reserve_from:
            return False
        return True

    def reserve(self, category: str,
                essential: bool = True) -> QuotaDecision:
        """Count one real provider attempt, or refuse it before it
        is made. A refused call is never counted; an allowed call
        counts once even if the provider then errors (the request
        was really spent)."""
        if category not in CATEGORIES:
            category = "brain"
        with self._lock:
            today = self._today()
            counts = self._load(today)
            used = sum(counts.values())
            if used >= self.budget or (
                    not essential and used >= self.reserve_from):
                st = self.status()
                if used >= self.budget:
                    msg = (
                        "Basit, aaj ka mera apna AI budget khatam "
                        f"ho gaya hai ({used}/{self.budget} calls, "
                        "Pakistan time ke hisaab se kal reset "
                        "hoga). Ye Groq ka faisla nahi, meri apni "
                        "hifazati limit hai taake free quota achanak "
                        "khatam na ho. Local commands — jaise "
                        "'Chrome kholo' ya 'system info dikhao' — "
                        "phir bhi chaltay rahenge.")
                else:
                    msg = (
                        "Basit, aaj ka AI budget kam reh gaya hai "
                        f"({used}/{self.budget}), is liye ye extra "
                        "call rok di hai taake tumhare asal "
                        "commands ke liye quota bacha rahe. Ye "
                        "meri apni limit hai, Groq ki nahi.")
                return QuotaDecision(False, st, msg)
            counts[category] += 1
            try:
                self._save(today, counts)
            except OSError:
                # Ledger unwritable: fail open, never block Basit
                # because of bookkeeping; status stays honest via
                # the on-disk count.
                pass
            return QuotaDecision(True, self.status())
