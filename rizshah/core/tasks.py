"""Persisted task state machine (Phase 3).

States: pending -> planning -> running -> completed | failed |
awaiting_approval | paused | cancelled. Approval resume continues a
paused-for-approval task by id. Operation ids make re-running a task
after interruption safe: a completed operation is never executed twice.
Retries happen only for low-risk idempotent tools, never destructive.
"""
from __future__ import annotations

from .executor import Executor
from .permissions import PermissionEngine, RiskLevel
from .planner import Plan, Step

TASK_STATES = ("pending", "planning", "awaiting_approval", "running",
               "completed", "failed", "cancelled", "paused")
TERMINAL_STATES = ("completed", "failed", "cancelled")


class TaskEngine:
    def __init__(self, registry, store, permissions=None):
        self.registry = registry
        self.store = store
        self.executor = Executor(registry,
                                 permissions or PermissionEngine(),
                                 store=store)

    # -- creation -----------------------------------------------------------
    def create_task(self, plan: Plan, description: str = "",
                    language: str = "english") -> int:
        task_id = self.store.create_task(description, plan.intent, language)
        self.store.update_task(task_id, status="planning")
        for idx, step in enumerate(plan.steps):
            self.store.add_task_step(
                task_id, idx, step.tool, dict(step.args), step.description,
                operation_id=f"task-{task_id}-step-{idx}")
        self.store.update_task(task_id, status="pending",
                               summary=plan.summary)
        return task_id

    # -- control ------------------------------------------------------------
    def cancel_task(self, task_id: int) -> dict:
        task = self.store.get_task(task_id)
        if task is None:
            return {"ok": False, "error": f"Task {task_id} does not exist."}
        if task["status"] in TERMINAL_STATES:
            return {"ok": False,
                    "error": f"Task {task_id} is already {task['status']}."}
        self.store.update_task(task_id, status="cancelled",
                               summary="Cancelled by user.")
        return {"ok": True, "task_id": task_id, "status": "cancelled"}

    def pause_task(self, task_id: int) -> dict:
        task = self.store.get_task(task_id)
        if task is None:
            return {"ok": False, "error": f"Task {task_id} does not exist."}
        if task["status"] in TERMINAL_STATES:
            return {"ok": False,
                    "error": f"Task {task_id} is already {task['status']}."}
        self.store.update_task(task_id, status="paused")
        return {"ok": True, "task_id": task_id, "status": "paused"}

    def approve_task(self, task_id: int, explicit_confirm: bool = False,
                     progress=None) -> dict:
        """Approve a task waiting for approval and continue it."""
        return self.run_task(task_id, approved=True,
                             explicit_confirm=explicit_confirm,
                             progress=progress)

    # -- execution ------------------------------------------------------------
    def run_task(self, task_id: int, approved: bool = False,
                 explicit_confirm: bool = False, max_retries: int = 2,
                 progress=None) -> dict:
        task = self.store.get_task(task_id)
        if task is None:
            return {"ok": False, "task_id": task_id, "status": "failed",
                    "summary": f"Task {task_id} does not exist.",
                    "steps": [], "events": []}
        if task["status"] in TERMINAL_STATES:
            return self._report(task_id, [])
        events: list[dict] = []

        def emit(event: str, **extra):
            entry = {"event": event, "task_id": task_id, **extra}
            events.append(entry)
            if progress is not None:
                progress(entry)

        self.store.update_task(task_id, status="running")
        emit("task_started")
        steps = self.store.get_task_steps(task_id)
        if not steps:
            self.store.update_task(task_id, status="completed",
                                   summary="No tool steps needed.")
            emit("task_completed")
            return self._report(task_id, events)

        for step in steps:
            # Cancellation/pause requested between steps (e.g. from a
            # progress callback or another thread) is honoured here.
            current = self.store.get_task(task_id)
            if current["status"] in ("cancelled", "paused"):
                emit(f"task_{current['status']}")
                return self._report(task_id, events)
            if step["status"] == "completed":
                emit("step_skipped_completed", step=step["idx"],
                     tool=step["tool"])
                continue

            operation = self.store.start_operation(
                step["operation_id"], task_id, step["idx"], step["tool"])
            if operation["status"] == "completed":
                # Interrupted after the tool ran but before the step was
                # marked: reuse the stored result, never run it twice.
                self.store.update_task_step(
                    task_id, step["idx"], "completed",
                    result=operation["result"])
                emit("step_skipped_duplicate", step=step["idx"],
                     tool=step["tool"])
                continue

            tool = self.registry.get(step["tool"])
            retryable = bool(tool and tool.idempotent
                             and tool.risk == RiskLevel.LOW)
            attempts_allowed = 1 + (max_retries if retryable else 0)
            result = None
            attempts = step["attempts"]
            for _ in range(attempts_allowed):
                attempts += 1
                emit("step_started", step=step["idx"], tool=step["tool"],
                     attempt=attempts)
                result = self.executor.execute_step(
                    Step(step["tool"], dict(step["args"]),
                         step["description"]),
                    approved=approved, explicit_confirm=explicit_confirm)
                if result.status == "completed":
                    break
                if result.status in ("awaiting_approval", "denied"):
                    break  # approval problems are not retried
                emit("step_failed_attempt", step=step["idx"],
                     tool=step["tool"], attempt=attempts,
                     detail=result.detail)
            assert result is not None
            result_dict = result.to_dict()
            self.store.update_task_step(task_id, step["idx"], result.status,
                                        result=result_dict,
                                        attempts=attempts)
            self.store.update_task(task_id, current_step=step["idx"])

            if result.status == "completed":
                self.store.complete_operation(step["operation_id"],
                                              "completed", result_dict)
                emit("step_completed", step=step["idx"], tool=step["tool"])
                continue
            if result.status == "awaiting_approval":
                self.store.update_task(task_id,
                                       status="awaiting_approval",
                                       summary=result.detail)
                emit("task_awaiting_approval", step=step["idx"],
                     tool=step["tool"])
                return self._report(task_id, events)
            # failed / denied: record operation so it is not blindly
            # re-executed, unless it was a retryable tool that exhausted
            # retries (still recorded; a manual rerun creates a new task).
            self.store.complete_operation(step["operation_id"],
                                          result.status, result_dict)
            self.store.update_task(task_id, status="failed",
                                   summary=result.detail)
            emit("task_failed", step=step["idx"], tool=step["tool"],
                 detail=result.detail)
            return self._report(task_id, events)

        last = self.store.get_task_steps(task_id)[-1]
        summary = (last["result"] or {}).get("detail", "Task completed.")
        self.store.update_task(task_id, status="completed", summary=summary)
        emit("task_completed")
        return self._report(task_id, events)

    def _report(self, task_id: int, events: list) -> dict:
        task = self.store.get_task(task_id)
        steps = self.store.get_task_steps(task_id)
        return {
            "ok": task["status"] == "completed",
            "task_id": task_id,
            "status": task["status"],
            "intent": task["intent"],
            "language": task["language"],
            "summary": task["summary"],
            "steps": [{"tool": s["tool"], "status": s["status"],
                       "detail": (s["result"] or {}).get("detail", ""),
                       "data": (s["result"] or {}).get("data", {}),
                       "attempts": s["attempts"],
                       "operation_id": s["operation_id"]} for s in steps],
            "events": events,
        }
