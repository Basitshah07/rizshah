"""Executor: permission gate -> validated tool call -> verification -> audit.

Never reports success for work that did not run.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass, field

from .permissions import PermissionEngine
from .planner import Plan, Step
from .registry import ToolRegistry, ToolValidationError


@dataclass
class StepResult:
    tool: str
    status: str  # completed | failed | awaiting_approval | denied
    detail: str = ""
    data: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"tool": self.tool, "status": self.status,
                "detail": self.detail, "data": self.data}


@dataclass
class ExecutionResult:
    intent: str
    status: str  # completed | failed | awaiting_approval | denied | chat
    summary: str
    steps: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"intent": self.intent, "status": self.status,
                "summary": self.summary,
                "steps": [s.to_dict() for s in self.steps]}


class Executor:
    def __init__(self, registry: ToolRegistry,
                 permissions: PermissionEngine | None = None,
                 store=None):
        self.registry = registry
        self.permissions = permissions or PermissionEngine()
        self.store = store  # MemoryStore, used for the audit log

    def _audit(self, tool: str, status: str, detail: str) -> None:
        if self.store is not None:
            try:
                self.store.log_audit(tool, status, detail)
            except Exception:
                pass  # audit failure must not crash the task

    def execute_step(self, step: Step, approved: bool = False,
                     explicit_confirm: bool = False) -> StepResult:
        tool = self.registry.get(step.tool)
        if tool is None:
            result = StepResult(step.tool, "failed",
                                f"Tool '{step.tool}' is not implemented yet.")
            self._audit(step.tool, result.status, result.detail)
            return result

        decision = self.permissions.decide(step.tool, tool.risk,
                                           approved=approved,
                                           explicit_confirm=explicit_confirm)
        if not decision.allowed:
            status = ("denied" if decision.status == "denied"
                      else "awaiting_approval")
            result = StepResult(step.tool, status,
                                f"{step.description}. {decision.reason}")
            self._audit(step.tool, status, result.detail)
            return result

        try:
            args = tool.validate(dict(step.args))
        except ToolValidationError as exc:
            result = StepResult(step.tool, "failed", str(exc))
            self._audit(step.tool, result.status, result.detail)
            return result

        try:
            timeout = max(0.05, float(tool.timeout_seconds or 30.0))
            pool = ThreadPoolExecutor(max_workers=1)
            try:
                future = pool.submit(tool.handler, args)
                try:
                    data = future.result(timeout=timeout)
                except FutureTimeout:
                    result = StepResult(
                        step.tool, "failed",
                        f"Tool timed out after {timeout:g}s and was "
                        "reported failed instead of hanging. A "
                        "background thread cannot be force-killed, so "
                        "check before retrying a mutating action.")
                    self._audit(step.tool, result.status, result.detail)
                    return result
            finally:
                # Never block on a timed-out tool thread.
                pool.shutdown(wait=False)
        except Exception as exc:  # tool errors are reported, never hidden
            result = StepResult(step.tool, "failed",
                                f"{type(exc).__name__}: {exc}")
            self._audit(step.tool, result.status, result.detail)
            return result

        if not isinstance(data, dict) or not data.get("ok", False):
            detail = (data or {}).get("error", "Tool reported failure.") \
                if isinstance(data, dict) else "Tool returned invalid output."
            result = StepResult(step.tool, "failed", str(detail),
                                data if isinstance(data, dict) else {})
            self._audit(step.tool, result.status, result.detail)
            return result

        # Verification: tools may supply a verify callable result flag.
        if data.get("verified") is False:
            result = StepResult(step.tool, "failed",
                                "Tool ran but verification failed.", data)
            self._audit(step.tool, result.status, result.detail)
            return result

        result = StepResult(step.tool, "completed",
                            data.get("message", step.description), data)
        self._audit(step.tool, result.status, result.detail)
        return result

    def execute_plan(self, plan: Plan, approved: bool = False,
                     explicit_confirm: bool = False) -> ExecutionResult:
        if not plan.steps:
            return ExecutionResult(plan.intent, "chat", plan.summary, [])
        results: list[StepResult] = []
        for step in plan.steps:
            result = self.execute_step(step, approved=approved,
                                       explicit_confirm=explicit_confirm)
            results.append(result)
            if result.status != "completed":
                # Stop at the first blocked/failed step; later steps that
                # depend on it must not run blindly.
                return ExecutionResult(plan.intent, result.status,
                                       result.detail, results)
        return ExecutionResult(plan.intent, "completed",
                               results[-1].detail, results)
