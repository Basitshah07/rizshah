"""v0.14.6 monitor fixes: single-instance + scheduler tick.

All mocked: no Qt display, no real lock contention with another
process, no network. The Level 2+ queue test uses the real
Scheduler + registry so the safety claim is proven, not assumed.
"""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rizshah.client.scheduler_tick import (
    TICK_INTERVAL_MS, format_tick_messages, run_scheduler_tick)
from rizshah.client.single_instance import (
    ALREADY_RUNNING_ROMAN_URDU, acquire_single_instance, lock_path,
    second_launch_action)


class FakeLock:
    def __init__(self, path, grant=True):
        self.path = path
        self.grant = grant

    def tryLock(self, timeout=0):  # noqa: N802 - Qt API name
        return self.grant


class SingleInstanceTests(unittest.TestCase):
    def test_second_launch_action(self):
        self.assertEqual(second_launch_action(["rizshah", "--tray"]),
                         "silent")
        self.assertEqual(second_launch_action(["rizshah"]), "message")
        self.assertEqual(second_launch_action([]), "message")
        self.assertEqual(second_launch_action(None), "message")

    def test_lock_path_in_config_dir(self):
        self.assertEqual(lock_path("/tmp/x"),
                         Path("/tmp/x/rizshah.lock"))

    def test_acquire_granted_keeps_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            acquired, lock = acquire_single_instance(
                tmp, lock_factory=lambda p: FakeLock(p, True))
            self.assertTrue(acquired)
            self.assertIsNotNone(lock)
            self.assertTrue(lock.path.endswith("rizshah.lock"))

    def test_acquire_denied_second_instance(self):
        with tempfile.TemporaryDirectory() as tmp:
            acquired, lock = acquire_single_instance(
                tmp, lock_factory=lambda p: FakeLock(p, False))
            self.assertFalse(acquired)
            self.assertIsNone(lock)

    def test_lock_failure_fails_open(self):
        def boom(path):
            raise RuntimeError("no Qt")
        with tempfile.TemporaryDirectory() as tmp:
            acquired, lock = acquire_single_instance(
                tmp, lock_factory=boom)
            self.assertTrue(acquired)  # guard never bricks the app
            self.assertIsNone(lock)

    def test_already_running_message_plain_roman_urdu(self):
        self.assertIn("pehle se chal raha hai",
                      ALREADY_RUNNING_ROMAN_URDU)


class SchedulerTickFormatTests(unittest.TestCase):
    def test_interval_is_60s(self):
        self.assertEqual(TICK_INTERVAL_MS, 60_000)

    def test_quiet_tick_no_messages(self):
        self.assertEqual(format_tick_messages(
            {"ran": 0, "results": []}, {"fired": 0, "reminders": []}),
            [])
        self.assertEqual(run_scheduler_tick(None), [])

    def test_reminder_spoken(self):
        msgs = format_tick_messages(
            {"results": []},
            {"reminders": [{"text": "pani peena hai"}]})
        self.assertEqual(len(msgs), 1)
        self.assertIn("reminder: pani peena hai", msgs[0]["text"])
        self.assertTrue(msgs[0]["speak"])

    def test_queued_approval_never_claims_ran(self):
        msgs = format_tick_messages(
            {"results": [{"name": "folder banao",
                          "status": "queued_approval"}]},
            {"reminders": []})
        self.assertIn("approval ke baghair nahi chalega",
                      msgs[0]["text"])
        self.assertTrue(msgs[0]["speak"])

    def test_completed_quiet_failed_spoken(self):
        msgs = format_tick_messages(
            {"results": [
                {"name": "info", "status": "completed"},
                {"name": "toota", "status": "failed",
                 "detail": "tool missing"}]},
            {"reminders": []})
        self.assertFalse(msgs[0]["speak"])
        self.assertTrue(msgs[1]["speak"])
        self.assertIn("tool missing", msgs[1]["text"])


class SchedulerTickRealSchedulerTests(unittest.TestCase):
    """Real Scheduler: due reminder fires; Level 2+ automation
    queues for approval and does NOT execute on tick."""

    def setUp(self):
        from rizshah.app import Rizshah
        self.tmp = tempfile.TemporaryDirectory()
        self.agent = Rizshah(
            allowed_roots=[self.tmp.name],
            db_path=str(Path(self.tmp.name) / "test.db"))
        self.scheduler = self.agent.scheduler
        self.assertIsNotNone(self.scheduler)

    def tearDown(self):
        # Close the SQLite connection BEFORE deleting the tmp dir:
        # on Windows an open connection locks test.db and cleanup
        # fails with PermissionError WinError 32 (CI run #14).
        self.agent.close()
        self.tmp.cleanup()

    def test_due_reminder_fires_on_tick(self):
        past = (datetime.now(timezone.utc)
                - timedelta(minutes=5)).isoformat()
        self.agent.store.create_reminder("dawai leni hai", past)
        msgs = run_scheduler_tick(self.scheduler)
        self.assertTrue(any("dawai leni hai" in m["text"]
                            for m in msgs))
        # Second tick: already fired, stays quiet.
        msgs2 = run_scheduler_tick(self.scheduler)
        self.assertFalse(any("dawai" in m["text"] for m in msgs2))

    def test_level2_automation_queued_not_executed(self):
        target = Path(self.tmp.name) / "tick-folder"
        self.scheduler.create_automation(
            name="folder banao", schedule_type="once",
            tool="create_directory",
            args={"path": str(target)},
            run_at=datetime.now(timezone.utc) - timedelta(minutes=1),
            pre_approved=True)  # even pre-approved: Level 2 queues
        msgs = run_scheduler_tick(self.scheduler)
        self.assertTrue(any(m["kind"] == "queued_approval"
                            for m in msgs))
        self.assertFalse(target.exists(),
                         "Level 2 action must not auto-execute")


if __name__ == "__main__":
    unittest.main()
