import tempfile
import unittest
from pathlib import Path

from rizshah.app import Rizshah
from rizshah.core.permissions import PermissionEngine, RiskLevel
from rizshah.core.planner import Step


class PermissionTests(unittest.TestCase):
    def setUp(self):
        self.engine = PermissionEngine()

    def test_low_risk_allowed(self):
        self.assertTrue(self.engine.decide("system_info", RiskLevel.LOW).allowed)

    def test_moderate_needs_approval(self):
        decision = self.engine.decide("create_directory", RiskLevel.MODERATE)
        self.assertEqual(decision.status, "awaiting_approval")
        self.assertTrue(self.engine.decide(
            "create_directory", RiskLevel.MODERATE, approved=True).allowed)

    def test_high_needs_explicit_confirm(self):
        self.assertEqual(self.engine.decide(
            "close_application", RiskLevel.HIGH, approved=True).status,
            "awaiting_approval")
        self.assertTrue(self.engine.decide(
            "close_application", RiskLevel.HIGH, approved=True,
            explicit_confirm=True).allowed)

    def test_forbidden_never_allowed(self):
        for tool in ("permanent_delete", "arbitrary_shell"):
            decision = self.engine.decide(tool, RiskLevel.HIGH, approved=True,
                                          explicit_confirm=True)
            self.assertEqual(decision.status, "denied")


class ExecutorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.agent = Rizshah(allowed_roots=[self.root])

    def tearDown(self):
        self.agent.close()
        self.tmp.cleanup()

    def test_create_folder_blocked_without_approval(self):
        output = self.agent.handle("create folder named AI Projects")
        self.assertEqual(output["result"]["status"], "awaiting_approval")
        self.assertFalse((self.root / "AI Projects").exists())

    def test_create_folder_after_approval_and_verified(self):
        output = self.agent.handle("create folder named AI Projects",
                                   approved=True)
        self.assertEqual(output["result"]["status"], "completed")
        self.assertTrue((self.root / "AI Projects").is_dir())

    def test_system_info_runs(self):
        output = self.agent.handle("system info dikhao")
        self.assertEqual(output["result"]["status"], "completed")
        data = output["result"]["steps"][0]["data"]
        self.assertIn("cpu_count", data)

    def test_unknown_tool_fails_honestly(self):
        result = self.agent.executor.execute_step(
            Step("teleport_user", {}, "Teleport"))
        self.assertEqual(result.status, "failed")
        self.assertIn("not implemented", result.detail)

    def test_audit_log_written(self):
        self.agent.handle("system info")
        audit = self.agent.store.list_audit()
        self.assertTrue(any(a["tool_name"] == "system_info"
                            and a["status"] == "completed" for a in audit))

    def test_reminder_saved(self):
        output = self.agent.handle("remind me to call Salman")
        self.assertEqual(output["result"]["status"], "completed")
        reminders = self.agent.store.list_reminders()
        self.assertEqual(len(reminders), 1)
        self.assertIn("salman", reminders[0]["text"])


if __name__ == "__main__":
    unittest.main()
