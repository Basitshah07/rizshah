"""Scheduler tick for the HUD (v0.14.6, monitor fix).

Before this, due automations/reminders only ran when Basit
manually invoked run_due_automations — a reminder could sit due
forever while RIZSHAH was open. The HUD now ticks every 60s.

Safety is inherited from Scheduler.run_due: only LOW-risk +
pre-approved automations execute; Level 2+ (or not pre-approved)
actions are queued as approval tasks and NEVER auto-executed.
This module only formats what happened, in plain Roman Urdu.
"""
from __future__ import annotations

TICK_INTERVAL_MS = 60_000


def format_tick_messages(outcome: dict, reminders: dict) -> list[dict]:
    """[{text, speak}] for everything a tick fired. Empty = quiet."""
    messages: list[dict] = []
    for reminder in (reminders or {}).get("reminders", []):
        text = (reminder.get("text") or "").strip()
        if text:
            messages.append({
                "text": f"Basit, reminder: {text}",
                "speak": True, "kind": "reminder"})
    for result in (outcome or {}).get("results", []):
        name = result.get("name", "automation")
        status = result.get("status", "")
        if status == "queued_approval":
            messages.append({
                "text": (f"Automation '{name}' ka waqt ho gaya hai, "
                         "lekin ye action tumhari approval ke baghair "
                         "nahi chalega. Approval queue mein dal diya "
                         "hai — bolo 'pending approvals dikhao'."),
                "speak": True, "kind": "queued_approval"})
        elif status == "completed":
            messages.append({
                "text": f"Automation '{name}' chal gaya hai.",
                "speak": False, "kind": "completed"})
        elif status == "failed":
            detail = (result.get("detail") or "").strip()
            messages.append({
                "text": (f"Automation '{name}' nahi chal saka."
                         + (f" Wajah: {detail}" if detail else "")),
                "speak": True, "kind": "failed"})
    return messages


def run_scheduler_tick(scheduler) -> list[dict]:
    """One tick: due automations + due reminders -> messages.

    Scheduler may be None (partial wiring) -> quiet no-op.
    Exceptions propagate to the HUD worker, which reports them
    honestly instead of dying silently.
    """
    if scheduler is None:
        return []
    outcome = scheduler.run_due()
    reminders = scheduler.check_reminders()
    return format_tick_messages(outcome, reminders)
