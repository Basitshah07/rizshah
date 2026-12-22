"""Phase 3: persisted task state machine."""
import tempfile
import unittest
from pathlib import Path

from rizshah.app import Rizshah
from rizshah.core.permissions import RiskLevel
from rizshah.core.planner import Plan, Step
from rizshah.core.registry import Tool, ToolRegistry
from rizshah.core.tasks import TaskEngine
from rizshah.memory.store import MemoryStore


def make_engine():
    store = MemoryStore(":memory:")
    registry = ToolRegistry()
    calls = []

    def recorder(name):
        def handler(args):
            calls.append(name)
            return {"ok": True, "verified": True, "message": f"{name} done"}
        return handler

    registry.register(Tool("step_a", "a", RiskLevel.LOW, recorder("a"),
                           {}, idempotent=True))
    registry.register(Tool("step_b", "b", RiskLevel.LOW, recorder("b"),
                           {}, idempotent=True))
    registry.register(Tool("moderate_step", "m", RiskLevel.MODERATE,
                           recorder("moderate"), {}))
    return TaskEngine(registry, store), store, calls


class TaskEngineTests(unittest.TestCase):
    def test_multi_step_order_and_progress_events(self):
        engine, store, calls = make_engine()
        plan = Plan("test", [Step("step_a", {}, "A"),
                             Step("step_b", {}, "B")], "two steps")
        task_id = engine.create_task(plan, "do both")
        events = []
        report = engine.run_task(task_id, progress=events.append)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(calls, ["a", "b"])
        kinds = [e["event"] for e in events]
        self.assertIn("task_started", kinds)
        self.assertIn("task_completed", kinds)
        self.assertEqual(store.get_task(task_id)["status"], "completed")

    def test_approval_pause_and_resume_by_id(self):
        engine, store, calls = make_engine()
        plan = Plan("test", [Step("step_a", {}, "A"),
                             Step("moderate_step", {}, "M"),
                             Step("step_b", {}, "B")], "needs approval")
        task_id = engine.create_task(plan, "mixed")
        report = engine.run_task(task_id)
        self.assertEqual(report["status"], "awaiting_approval")
        self.assertEqual(calls, ["a"])  # b must not run before approval
        report = engine.approve_task(task_id)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(calls, ["a", "moderate", "b"])  # a not repeated

    def test_cancel_between_steps(self):
        engine, store, calls = make_engine()
        plan = Plan("test", [Step("step_a", {}, "A"),
                             Step("step_b", {}, "B")], "cancel me")
        task_id = engine.create_task(plan, "cancel")

        def canceller(event):
            if event["event"] == "step_completed":
                engine.cancel_task(task_id)

        report = engine.run_task(task_id, progress=canceller)
        self.assertEqual(report["status"], "cancelled")
        self.assertEqual(calls, ["a"])

    def test_cancel_terminal_task_refused(self):
        engine, store, calls = make_engine()
        task_id = engine.create_task(
            Plan("test", [Step("step_a", {}, "A")], ""), "x")
        engine.run_task(task_id)
        self.assertFalse(engine.cancel_task(task_id)["ok"])

    def test_no_duplicate_after_interruption(self):
        engine, store, calls = make_engine()
        plan = Plan("test", [Step("step_a", {}, "A")], "once only")
        task_id = engine.create_task(plan, "once")
        # Simulate: tool ran and operation completed, process died before
        # the step row was marked completed.
        store.start_operation(f"task-{task_id}-step-0", task_id, 0, "step_a")
        store.complete_operation(
            f"task-{task_id}-step-0", "completed",
            {"tool": "step_a", "status": "completed",
             "detail": "a done", "data": {}})
        report = engine.run_task(task_id)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(calls, [])  # handler never re-executed
        # Re-running a completed task also does nothing.
        engine.run_task(task_id)
        self.assertEqual(calls, [])

    def test_retry_only_idempotent_low_risk(self):
        store = MemoryStore(":memory:")
        registry = ToolRegistry()
        attempts = {"flaky": 0, "moderate": 0}

        def flaky(args):
            attempts["flaky"] += 1
            if attempts["flaky"] < 3:
                return {"ok": False, "error": "transient"}
            return {"ok": True, "verified": True, "message": "ok now"}

        def moderate_fail(args):
            attempts["moderate"] += 1
            return {"ok": False, "error": "nope"}

        registry.register(Tool("flaky", "f", RiskLevel.LOW, flaky, {},
                               idempotent=True))
        registry.register(Tool("moderate_fail", "m", RiskLevel.MODERATE,
                               moderate_fail, {}))
        engine = TaskEngine(registry, store)

        task_id = engine.create_task(
            Plan("t", [Step("flaky", {}, "F")], ""), "flaky")
        report = engine.run_task(task_id, max_retries=2)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(attempts["flaky"], 3)

        task_id = engine.create_task(
            Plan("t", [Step("moderate_fail", {}, "M")], ""), "moderate")
        report = engine.run_task(task_id, approved=True, max_retries=5)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(attempts["moderate"], 1)  # never auto-retried

    def test_retry_limit_respected(self):
        store = MemoryStore(":memory:")
        registry = ToolRegistry()
        count = {"n": 0}

        def always_fail(args):
            count["n"] += 1
            return {"ok": False, "error": "down"}

        registry.register(Tool("always_fail", "f", RiskLevel.LOW,
                               always_fail, {}, idempotent=True))
        engine = TaskEngine(registry, store)
        task_id = engine.create_task(
            Plan("t", [Step("always_fail", {}, "F")], ""), "fail")
        report = engine.run_task(task_id, max_retries=2)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(count["n"], 3)  # 1 + 2 retries, then stops


class AppTaskIntegrationTests(unittest.TestCase):
    def test_approval_resume_across_restart_roman_urdu(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "rizshah.db")
            agent = Rizshah(allowed_roots=[tmp], db_path=db)
            out = agent.handle("AI Projects naam ka folder banao")
            self.assertEqual(out["result"]["status"], "awaiting_approval")
            task_id = out["task_id"]
            self.assertFalse((Path(tmp) / "AI Projects").exists())
            agent.close()
            # Restart: approve by id, folder created, reply Roman Urdu.
            agent2 = Rizshah(allowed_roots=[tmp], db_path=db)
            resumed = agent2.approve_task(task_id)
            self.assertEqual(resumed["status"], "completed")
            self.assertTrue((Path(tmp) / "AI Projects").is_dir())
            self.assertIn("Ho gaya", resumed["reply"])
            self.assertEqual(resumed["voice"]["language"], "roman_urdu")
            agent2.close()


if __name__ == "__main__":
    unittest.main()
