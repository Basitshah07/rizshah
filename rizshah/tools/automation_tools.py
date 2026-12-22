"""Phase 9 tools: automations, due-runner, daily summary."""
from __future__ import annotations

from datetime import datetime

from ..automation import Scheduler
from ..core.permissions import RiskLevel
from ..core.registry import Tool


def register_automation_tools(registry, store) -> Scheduler:
    scheduler = Scheduler(store, registry)

    def list_automations(args):
        items = scheduler.list_automations()
        return {"ok": True, "verified": True,
                "message": f"{len(items)} automation(s) saved. They "
                           "only run when RIZSHAH is open / the runner "
                           "is invoked; nothing runs hidden.",
                "automations": items}

    registry.register(Tool(
        "list_automations", "List saved automations and next run times",
        RiskLevel.LOW, list_automations, {}, idempotent=True))

    def create_automation(args):
        run_at = None
        if args.get("run_at"):
            try:
                run_at = datetime.fromisoformat(args["run_at"])
            except ValueError:
                return {"ok": False,
                        "error": "run_at must be ISO format, e.g. "
                                 "2026-12-23T09:00:00+05:00"}
        try:
            automation = scheduler.create_automation(
                name=args["name"], schedule_type=args["schedule_type"],
                tool=args.get("tool", ""), args=args.get("args") or {},
                command=args.get("command", ""), run_at=run_at,
                time_of_day=args.get("time_of_day", "09:00"),
                weekday=args.get("weekday"),
                pre_approved=bool(args.get("pre_approved", False)))
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "verified": True,
                "message": f"Automation '{automation['name']}' saved; "
                           f"next run {automation['next_run_at']}. "
                           "Risky actions will still ask approval.",
                "automation": automation}

    registry.register(Tool(
        "create_automation",
        "Create a scheduled automation (approval-gated creation)",
        RiskLevel.MODERATE, create_automation,
        {"name": {"type": "string", "required": True},
         "schedule_type": {"type": "string", "required": True},
         "tool": {"type": "string"}, "args": {"type": "object"},
         "command": {"type": "string"}, "run_at": {"type": "string"},
         "time_of_day": {"type": "string"},
         "weekday": {"type": "integer"},
         "pre_approved": {"type": "boolean"}}))

    def run_due_automations(args):
        outcome = scheduler.run_due()
        reminders = scheduler.check_reminders()
        return {"ok": True, "verified": True,
                "message": f"Ran {outcome['ran']} due automation(s); "
                           f"{reminders['fired']} reminder(s) fired.",
                **outcome, "reminders_fired": reminders["fired"]}

    registry.register(Tool(
        "run_due_automations",
        "Run due automations now (low-risk pre-approved only; risky "
        "actions queue for approval)",
        RiskLevel.MODERATE, run_due_automations, {}))

    def daily_summary(args):
        summary = scheduler.daily_summary(
            language=args.get("language", "english"))
        return {"ok": True, "verified": True,
                "message": summary["summary"], **summary}

    registry.register(Tool(
        "daily_summary", "Today's tasks/reminders/automations summary",
        RiskLevel.LOW, daily_summary,
        {"language": {"type": "string"}}, idempotent=True))

    return scheduler
