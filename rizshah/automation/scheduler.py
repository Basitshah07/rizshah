"""Scheduling + automation (Phase 9).

Honesty rule: there are NO hidden background tasks. Automations run
only when the due-runner is invoked (by the client while it is open, or
explicitly by the user). If RIZSHAH is closed, nothing runs silently;
due items are picked up on the next run and reported.

Safety rule: the runner auto-executes only pre-approved LOW-risk tool
actions. Level 2+ actions are queued as persisted tasks awaiting the
user's approval — a schedule can never approve its own risky action.
"""
from __future__ import annotations

import json
import platform
import re
import subprocess
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def load_tz(tz_name: str):
    """ZoneInfo with a fixed-offset fallback (Windows ships no tzdata;
    Asia/Karachi is UTC+5 year-round, no DST, so the fallback is exact)."""
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ModuleNotFoundError):
        if tz_name == "Asia/Karachi":
            return timezone(timedelta(hours=5), "PKT")
        if tz_name in ("UTC", "Etc/UTC"):
            return timezone.utc
        raise

from ..core.executor import Executor
from ..core.permissions import FORBIDDEN_TOOLS, RiskLevel
from ..core.planner import Plan, Step
from ..core.tasks import TaskEngine

DEFAULT_TZ = "Asia/Karachi"
SCHEDULE_TYPES = ("once", "daily", "weekly")


def _parse_hhmm(value: str) -> time:
    match = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", value or "")
    if not match:
        raise ValueError("time_of_day must be HH:MM (24-hour).")
    return time(int(match.group(1)), int(match.group(2)))


def compute_next_run(schedule_type: str, after: datetime,
                     run_at: datetime | None = None,
                     time_of_day: str = "09:00",
                     weekday: int | None = None,
                     tz_name: str = DEFAULT_TZ) -> datetime | None:
    """Next run strictly after *after*, in the automation's timezone."""
    if schedule_type not in SCHEDULE_TYPES:
        raise ValueError(f"Unknown schedule type: {schedule_type}")
    tz = load_tz(tz_name)
    after_local = after.astimezone(tz)
    if schedule_type == "once":
        if run_at is None:
            raise ValueError("One-time automation needs run_at.")
        candidate = run_at.astimezone(tz)
        return candidate if candidate > after_local else None
    at = _parse_hhmm(time_of_day)
    if schedule_type == "daily":
        candidate = datetime.combine(after_local.date(), at, tzinfo=tz)
        if candidate <= after_local:
            candidate += timedelta(days=1)
        return candidate
    # weekly: weekday Monday=0 .. Sunday=6
    if weekday is None or not 0 <= int(weekday) <= 6:
        raise ValueError("Weekly automation needs weekday 0-6 (Mon-Sun).")
    days_ahead = (int(weekday) - after_local.weekday()) % 7
    candidate = datetime.combine(
        after_local.date() + timedelta(days=days_ahead), at, tzinfo=tz)
    if candidate <= after_local:
        candidate += timedelta(days=7)
    return candidate


class Scheduler:
    def __init__(self, store, registry=None):
        self.store = store
        self.registry = registry
        self._conn = store._conn
        self._lock = store._lock
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS automations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    tool TEXT NOT NULL DEFAULT '',
                    args_json TEXT NOT NULL DEFAULT '{}',
                    command TEXT NOT NULL DEFAULT '',
                    schedule_type TEXT NOT NULL,
                    run_at TEXT,
                    time_of_day TEXT NOT NULL DEFAULT '09:00',
                    weekday INTEGER,
                    timezone TEXT NOT NULL DEFAULT 'Asia/Karachi',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    pre_approved INTEGER NOT NULL DEFAULT 0,
                    next_run_at TEXT,
                    last_run_at TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS automation_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    automation_id INTEGER NOT NULL
                        REFERENCES automations(id),
                    status TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT '',
                    task_id INTEGER,
                    ran_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL DEFAULT '',
                    is_read INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                """)
            self._conn.commit()

    # -- CRUD -----------------------------------------------------------------
    def create_automation(self, name: str, schedule_type: str,
                          tool: str = "", args: dict | None = None,
                          command: str = "",
                          run_at: datetime | None = None,
                          time_of_day: str = "09:00",
                          weekday: int | None = None,
                          tz_name: str = DEFAULT_TZ,
                          pre_approved: bool = False,
                          now: datetime | None = None) -> dict:
        if not (name or "").strip():
            raise ValueError("Automation needs a name.")
        if not tool and not command:
            raise ValueError("Automation needs a tool or a command.")
        if tool in FORBIDDEN_TOOLS:
            raise ValueError(
                f"'{tool}' is forbidden and can never be scheduled.")
        now = now or datetime.now(timezone.utc)
        if schedule_type == "once":
            if run_at is None:
                raise ValueError("One-time automation needs run_at.")
            next_run = run_at  # may already be due; runner picks it up
        else:
            next_run = compute_next_run(
                schedule_type, now, time_of_day=time_of_day,
                weekday=weekday, tz_name=tz_name)
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO automations (name, tool, args_json, command,"
                " schedule_type, run_at, time_of_day, weekday, timezone,"
                " enabled, pre_approved, next_run_at, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
                (name.strip(), tool, json.dumps(args or {}), command,
                 schedule_type,
                 run_at.isoformat() if run_at else None,
                 time_of_day, weekday, tz_name,
                 1 if pre_approved else 0,
                 next_run.isoformat() if next_run else None,
                 now.isoformat()))
            self._conn.commit()
            automation_id = int(cur.lastrowid)
        return self.get_automation(automation_id)

    def get_automation(self, automation_id: int) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM automations WHERE id = ?",
                (automation_id,)).fetchone()
        return dict(row) if row else None

    def list_automations(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM automations ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    def set_enabled(self, automation_id: int, enabled: bool) -> dict:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE automations SET enabled = ? WHERE id = ?",
                (1 if enabled else 0, automation_id))
            self._conn.commit()
        if cur.rowcount == 0:
            return {"ok": False,
                    "error": f"Automation {automation_id} does not exist."}
        return {"ok": True, "automation": self.get_automation(automation_id)}

    def delete_automation(self, automation_id: int) -> dict:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM automations WHERE id = ?", (automation_id,))
            self._conn.commit()
        return {"ok": cur.rowcount > 0}

    def list_runs(self, automation_id: int | None = None,
                  limit: int = 50) -> list[dict]:
        with self._lock:
            if automation_id is None:
                rows = self._conn.execute(
                    "SELECT * FROM automation_runs ORDER BY id DESC"
                    " LIMIT ?", (limit,)).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM automation_runs"
                    " WHERE automation_id = ? ORDER BY id DESC LIMIT ?",
                    (automation_id, limit)).fetchall()
        return [dict(r) for r in rows]

    # -- notifications ---------------------------------------------------------
    def notify(self, kind: str, title: str, body: str = "") -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO notifications (kind, title, body, created_at)"
                " VALUES (?, ?, ?, ?)",
                (kind, title, body, datetime.now(timezone.utc).isoformat()))
            self._conn.commit()
            return int(cur.lastrowid)

    def list_notifications(self, unread_only: bool = False,
                           limit: int = 50) -> list[dict]:
        sql = "SELECT * FROM notifications"
        if unread_only:
            sql += " WHERE is_read = 0"
        sql += " ORDER BY id DESC LIMIT ?"
        with self._lock:
            rows = self._conn.execute(sql, (limit,)).fetchall()
        return [dict(r) for r in rows]

    def mark_notification_read(self, notification_id: int) -> dict:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE notifications SET is_read = 1 WHERE id = ?",
                (notification_id,))
            self._conn.commit()
        return {"ok": cur.rowcount > 0}

    # -- runner ------------------------------------------------------------------
    def due_automations(self, now: datetime | None = None) -> list[dict]:
        now = now or datetime.now(timezone.utc)
        due = []
        for automation in self.list_automations():
            if not automation["enabled"] or not automation["next_run_at"]:
                continue
            next_run = datetime.fromisoformat(automation["next_run_at"])
            if next_run.tzinfo is None:
                next_run = next_run.replace(tzinfo=timezone.utc)
            if next_run <= now:
                due.append(automation)
        return due

    def _record_run(self, automation_id: int, status: str, detail: str,
                    task_id: int | None, now: datetime) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO automation_runs (automation_id, status,"
                " detail, task_id, ran_at) VALUES (?, ?, ?, ?, ?)",
                (automation_id, status, detail[:500], task_id,
                 now.isoformat()))
            self._conn.commit()

    def _advance(self, automation: dict, now: datetime) -> None:
        if automation["schedule_type"] == "once":
            next_run, enabled = None, 0
        else:
            next_run = compute_next_run(
                automation["schedule_type"], now,
                time_of_day=automation["time_of_day"],
                weekday=automation["weekday"],
                tz_name=automation["timezone"])
            enabled = automation["enabled"]
        with self._lock:
            self._conn.execute(
                "UPDATE automations SET next_run_at = ?, enabled = ?,"
                " last_run_at = ? WHERE id = ?",
                (next_run.isoformat() if next_run else None, enabled,
                 now.isoformat(), automation["id"]))
            self._conn.commit()

    def run_due(self, now: datetime | None = None,
                command_runner=None) -> dict:
        """Run due automations once. Called by client/user, never hidden."""
        now = now or datetime.now(timezone.utc)
        results = []
        for automation in self.due_automations(now):
            status, detail, task_id = self._run_one(
                automation, command_runner)
            self._record_run(automation["id"], status, detail,
                             task_id, now)
            if status in ("failed", "queued_approval"):
                self.notify(
                    "automation_" + status,
                    f"Automation '{automation['name']}': {status}",
                    detail)
            self._advance(automation, now)
            results.append({"automation_id": automation["id"],
                            "name": automation["name"], "status": status,
                            "detail": detail, "task_id": task_id})
        return {"ran": len(results), "results": results,
                "note": "Automations only run when this runner is "
                        "invoked (client open / user action). Nothing "
                        "runs hidden in the background."}

    def _run_one(self, automation: dict, command_runner):
        tool_name = automation["tool"]
        if not tool_name:
            if command_runner is None:
                return ("failed",
                        "Command automation has no runner wired in; "
                        "nothing was executed.", None)
            try:
                outcome = command_runner(automation["command"])
            except Exception as exc:
                return ("failed", f"Command failed: {exc}", None)
            status = outcome.get("status", "completed") \
                if isinstance(outcome, dict) else "completed"
            if status == "awaiting_approval":
                return ("queued_approval",
                        "Command needs your approval; queued as a task.",
                        outcome.get("task_id"))
            return (status if status in ("completed", "failed")
                    else "completed",
                    str(outcome.get("summary", ""))[:300]
                    if isinstance(outcome, dict) else "", None)
        if self.registry is None:
            return ("failed", "No tool registry wired into scheduler.",
                    None)
        tool = self.registry.get(tool_name)
        if tool is None or tool_name in FORBIDDEN_TOOLS:
            return ("failed",
                    f"Tool '{tool_name}' is unknown/forbidden; refused.",
                    None)
        args = json.loads(automation["args_json"] or "{}")
        if tool.risk == RiskLevel.LOW and automation["pre_approved"]:
            executor = Executor(self.registry, store=self.store)
            result = executor.execute_step(
                Step(tool_name, args,
                     f"Scheduled: {automation['name']}"),
                approved=True)
            return (result.status, result.detail, None)
        # Level 2+ (or low-risk not pre-approved): queue for approval.
        engine = TaskEngine(self.registry, self.store)
        plan = Plan("automation",
                    [Step(tool_name, args,
                          f"Scheduled: {automation['name']}")],
                    "Scheduled action awaiting your approval.")
        task_id = engine.create_task(
            plan, description=f"Automation: {automation['name']}")
        report = engine.run_task(task_id, approved=False)
        return ("queued_approval",
                f"Risk level {int(tool.risk)} action queued; approve "
                f"task {task_id} to run it. ({report['status']})",
                task_id)

    # -- reminders + daily summary ---------------------------------------------
    def check_reminders(self, now: datetime | None = None) -> dict:
        now = now or datetime.now(timezone.utc)
        fired = []
        for reminder in self.store.list_reminders():
            due_at = reminder.get("due_at")
            if not due_at:
                continue
            try:
                due = datetime.fromisoformat(due_at)
            except ValueError:
                continue
            if due.tzinfo is None:
                due = due.replace(tzinfo=load_tz(DEFAULT_TZ))
            if due <= now:
                self.notify("reminder", "Reminder", reminder["text"])
                with self._lock:
                    self._conn.execute(
                        "UPDATE reminders SET done = 1 WHERE id = ?",
                        (reminder["id"],))
                    self._conn.commit()
                fired.append(reminder)
        return {"fired": len(fired), "reminders": fired}

    def daily_summary(self, language: str = "english",
                      now: datetime | None = None) -> dict:
        now = now or datetime.now(load_tz(DEFAULT_TZ))
        today = now.astimezone(load_tz(DEFAULT_TZ)).date().isoformat()
        tasks = self.store.list_tasks(limit=500)
        todays = [t for t in tasks
                  if (t.get("created_at") or "").startswith(today)]
        by_status: dict[str, int] = {}
        for task in todays:
            by_status[task["status"]] = by_status.get(task["status"], 0) + 1
        pending_reminders = self.store.list_reminders()
        automations = self.list_automations()
        unread = self.list_notifications(unread_only=True)
        roman = language in ("roman_urdu", "urdu_script")
        if roman:
            text = (f"Aaj ({today}) ka khulasa: {len(todays)} task(s) "
                    f"({by_status or 'koi nahi'}), "
                    f"{len(pending_reminders)} reminder(s) baqi, "
                    f"{sum(a['enabled'] for a in automations)} automation "
                    f"on, {len(unread)} nayi notification(s).")
        else:
            text = (f"Daily summary for {today}: {len(todays)} task(s) "
                    f"({by_status or 'none'}), "
                    f"{len(pending_reminders)} pending reminder(s), "
                    f"{sum(a['enabled'] for a in automations)} automation(s) "
                    f"enabled, {len(unread)} unread notification(s).")
        return {"date": today, "summary": text,
                "tasks_today": len(todays), "tasks_by_status": by_status,
                "pending_reminders": len(pending_reminders),
                "automations_enabled":
                    sum(a["enabled"] for a in automations),
                "unread_notifications": len(unread)}


# -- Windows Task Scheduler (guarded, unverified on Windows) ------------------
def windows_task_xml(name: str, command: str, time_of_day: str = "09:00",
                     daily: bool = True) -> str:
    """Generate Task Scheduler XML. File/string only; registering it on
    Windows is platform-guarded below and unverified until Basit's laptop."""
    _parse_hhmm(time_of_day)
    trigger = ("<CalendarTrigger><ScheduleByDay><DaysInterval>1"
               "</DaysInterval></ScheduleByDay>"
               f"<StartBoundary>2026-01-01T{time_of_day}:00"
               "</StartBoundary></CalendarTrigger>" if daily else
               f"<TimeTrigger><StartBoundary>2026-01-01T{time_of_day}:00"
               "</StartBoundary></TimeTrigger>")
    safe_name = re.sub(r"[^\w\- ]", "", name)
    safe_command = (command.replace("&", "&amp;").replace("<", "&lt;")
                    .replace(">", "&gt;"))
    return ('<?xml version="1.0" encoding="UTF-16"?>\n'
            '<Task xmlns="http://schemas.microsoft.com/windows/2004/02/'
            'mim/task"><RegistrationInfo>'
            f"<Description>RIZSHAH automation: {safe_name}</Description>"
            f"</RegistrationInfo><Triggers>{trigger}</Triggers>"
            "<Actions><Exec>"
            f"<Command>{safe_command}</Command>"
            "</Exec></Actions></Task>")


def register_windows_task(name: str, xml: str) -> dict:
    """Register with schtasks.exe. Windows-only; UNVERIFIED until laptop."""
    if platform.system() != "Windows":
        return {"ok": False, "verified": False,
                "error": "Windows Task Scheduler registration only runs "
                         "on Windows; this code path is unverified "
                         "until Basit's laptop."}
    import tempfile
    from pathlib import Path
    with tempfile.NamedTemporaryFile(
            "w", suffix=".xml", delete=False, encoding="utf-16") as fh:
        fh.write(xml)
        xml_path = fh.name
    try:
        proc = subprocess.run(
            ["schtasks", "/Create", "/TN", f"RIZSHAH\\{name}",
             "/XML", xml_path, "/F"],
            capture_output=True, text=True, timeout=30)
        return {"ok": proc.returncode == 0, "verified": False,
                "stdout": proc.stdout.strip(),
                "stderr": proc.stderr.strip(),
                "note": "Unverified until checked on the laptop."}
    finally:
        Path(xml_path).unlink(missing_ok=True)
