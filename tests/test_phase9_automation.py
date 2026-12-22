"""Phase 9: scheduling/automation (Asia/Karachi, approval queueing)."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from rizshah.app import Rizshah
from rizshah.automation import (Scheduler, compute_next_run,
                                register_windows_task, windows_task_xml)
from rizshah.core.intent import detect_intent
from rizshah.memory.store import MemoryStore
from rizshah.tools.local import build_registry

try:
    PKT = ZoneInfo("Asia/Karachi")
except Exception:  # Windows without tzdata: PKT is fixed UTC+5
    from datetime import timedelta, timezone as _tz
    PKT = _tz(timedelta(hours=5), "PKT")


class TestRecurrenceMath(unittest.TestCase):
    def test_daily_before_and_after_time(self):
        after = datetime(2026, 12, 22, 8, 0, tzinfo=PKT)
        nxt = compute_next_run("daily", after, time_of_day="09:30")
        self.assertEqual(nxt, datetime(2026, 12, 22, 9, 30, tzinfo=PKT))
        after = datetime(2026, 12, 22, 10, 0, tzinfo=PKT)
        nxt = compute_next_run("daily", after, time_of_day="09:30")
        self.assertEqual(nxt, datetime(2026, 12, 23, 9, 30, tzinfo=PKT))

    def test_daily_from_utc_input_uses_karachi(self):
        # 04:00 UTC = 09:00 PKT; a 10:00 PKT daily runs today 10:00 PKT.
        after = datetime(2026, 12, 22, 4, 0, tzinfo=timezone.utc)
        nxt = compute_next_run("daily", after, time_of_day="10:00")
        self.assertEqual(nxt.utcoffset(), timedelta(hours=5))
        self.assertEqual(nxt.hour, 10)
        self.assertEqual(nxt.day, 22)

    def test_weekly(self):
        # 2026-12-22 is a Tuesday (weekday 1). Next Monday (0) 09:00.
        after = datetime(2026, 12, 22, 12, 0, tzinfo=PKT)
        self.assertEqual(after.weekday(), 1)
        nxt = compute_next_run("weekly", after, time_of_day="09:00",
                               weekday=0)
        self.assertEqual(nxt.date().isoformat(), "2026-12-28")
        # Same weekday but time already passed -> next week.
        nxt = compute_next_run("weekly", after, time_of_day="09:00",
                               weekday=1)
        self.assertEqual(nxt.date().isoformat(), "2026-12-29")

    def test_once_and_validation(self):
        after = datetime(2026, 12, 22, 12, 0, tzinfo=PKT)
        future = after + timedelta(hours=2)
        self.assertEqual(compute_next_run("once", after, run_at=future),
                         future)
        self.assertIsNone(compute_next_run(
            "once", after, run_at=after - timedelta(hours=1)))
        with self.assertRaises(ValueError):
            compute_next_run("hourly", after)
        with self.assertRaises(ValueError):
            compute_next_run("daily", after, time_of_day="25:99")
        with self.assertRaises(ValueError):
            compute_next_run("weekly", after, weekday=9)


class TestSchedulerRunner(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = MemoryStore(":memory:")
        self.registry = build_registry(self.store, [self.root])
        self.scheduler = Scheduler(self.store, self.registry)
        self.now = datetime(2026, 12, 22, 12, 0, tzinfo=PKT)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_low_risk_preapproved_runs_and_history(self):
        automation = self.scheduler.create_automation(
            "Morning system check", "daily", tool="system_info",
            time_of_day="09:00", pre_approved=True,
            now=self.now - timedelta(days=1))
        # Force due.
        outcome = self.scheduler.run_due(now=self.now)
        self.assertEqual(outcome["ran"], 1)
        self.assertEqual(outcome["results"][0]["status"], "completed")
        runs = self.scheduler.list_runs(automation["id"])
        self.assertEqual(runs[0]["status"], "completed")
        refreshed = self.scheduler.get_automation(automation["id"])
        self.assertGreater(
            datetime.fromisoformat(refreshed["next_run_at"]), self.now)
        # Not due again immediately.
        self.assertEqual(self.scheduler.run_due(now=self.now)["ran"], 0)

    def test_level2_queues_approval_never_auto_runs(self):
        automation = self.scheduler.create_automation(
            "Make folder daily", "daily", tool="create_directory",
            args={"path": str(self.root / "AutoFolder")},
            time_of_day="09:00", pre_approved=True,
            now=self.now - timedelta(days=1))
        outcome = self.scheduler.run_due(now=self.now)
        self.assertEqual(outcome["results"][0]["status"],
                         "queued_approval")
        self.assertFalse((self.root / "AutoFolder").exists())
        task_id = outcome["results"][0]["task_id"]
        self.assertIsNotNone(task_id)
        self.assertEqual(self.store.get_task(task_id)["status"],
                         "awaiting_approval")
        notes = self.scheduler.list_notifications(unread_only=True)
        self.assertTrue(any("queued" in n["kind"] for n in notes))

    def test_disabled_never_runs(self):
        automation = self.scheduler.create_automation(
            "Off one", "once", tool="system_info",
            run_at=self.now - timedelta(hours=1), pre_approved=True,
            now=self.now - timedelta(days=1))
        self.scheduler.set_enabled(automation["id"], False)
        self.assertEqual(self.scheduler.run_due(now=self.now)["ran"], 0)
        self.assertEqual(self.scheduler.list_runs(), [])

    def test_once_disables_after_run_and_failure_notifies(self):
        automation = self.scheduler.create_automation(
            "Bad tool", "once", tool="no_such_tool",
            run_at=self.now - timedelta(minutes=5), pre_approved=True,
            now=self.now - timedelta(days=1))
        outcome = self.scheduler.run_due(now=self.now)
        self.assertEqual(outcome["results"][0]["status"], "failed")
        refreshed = self.scheduler.get_automation(automation["id"])
        self.assertEqual(refreshed["enabled"], 0)
        self.assertTrue(self.scheduler.list_notifications())

    def test_forbidden_tool_cannot_be_scheduled(self):
        with self.assertRaises(ValueError):
            self.scheduler.create_automation(
                "Evil", "daily", tool="permanent_delete")

    def test_reminder_firing_once(self):
        self.store.create_reminder(
            "Paani piyo", due_at=(self.now - timedelta(minutes=1))
            .isoformat())
        self.store.create_reminder(
            "Future", due_at=(self.now + timedelta(hours=3)).isoformat())
        fired = self.scheduler.check_reminders(now=self.now)
        self.assertEqual(fired["fired"], 1)
        self.assertEqual(
            self.scheduler.check_reminders(now=self.now)["fired"], 0)

    def test_daily_summary_en_and_roman(self):
        self.scheduler.create_automation(
            "Check", "daily", tool="system_info", pre_approved=True)
        en = self.scheduler.daily_summary("english")
        self.assertIn("Daily summary", en["summary"])
        ur = self.scheduler.daily_summary("roman_urdu")
        self.assertIn("khulasa", ur["summary"])

    def test_windows_xml_and_guarded_register(self):
        xml = windows_task_xml("Morning Check", "RIZSHAH.exe --run-due",
                               "09:00")
        self.assertIn("CalendarTrigger", xml)
        self.assertIn("RIZSHAH.exe", xml)
        result = register_windows_task("Morning Check", xml)
        # On this Linux server it must refuse honestly.
        import platform
        if platform.system() != "Windows":
            self.assertFalse(result["ok"])
            self.assertIn("unverified", result["error"])


class TestPhase9Wiring(unittest.TestCase):
    def test_intents_and_app_flow(self):
        self.assertEqual(detect_intent("daily summary").name,
                         "daily_summary")
        self.assertEqual(detect_intent("aaj ka khulasa batao").name,
                         "daily_summary")
        self.assertEqual(detect_intent("automations dikhao").name,
                         "list_automations")
        with tempfile.TemporaryDirectory() as tmp:
            app = Rizshah(allowed_roots=[Path(tmp)])
            try:
                out = app.handle("aaj ka khulasa batao")
                self.assertEqual(out["result"]["status"], "completed")
                self.assertEqual(out["reply_language"], "roman_urdu")
                self.assertIsNotNone(app.scheduler)
            finally:
                app.close()


if __name__ == "__main__":
    unittest.main()
