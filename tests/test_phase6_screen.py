"""Phase 6: screen intelligence, sensitive guard, UI action safety."""
import tempfile
import unittest
from pathlib import Path

from rizshah.app import Rizshah
from rizshah.core.intent import detect_intent
from rizshah.screen.actions import (
    MockUIBackend, UIAction, execute_ui_action, plan_ui_action,
)
from rizshah.screen.explain import explain_screen_text
from rizshah.screen.guard import assess_sensitive
from rizshah.screen.providers import (
    MockOCRProvider, MockScreenshotProvider, MockWindowProvider,
    PillowScreenshotProvider, ScreenService, ScreenUnavailable,
    TesseractOCRProvider, WindowInfo, WindowsWindowProvider,
)


def mock_service(text="RAASTA Dashboard\n3 rides today\nTotal 1500"):
    return ScreenService(
        screenshot_provider=MockScreenshotProvider(),
        ocr_provider=MockOCRProvider(text),
        window_provider=MockWindowProvider(
            [WindowInfo(title="RAASTA - VS Code", process="Code")]))


class TestProviders(unittest.TestCase):
    def test_mock_pipeline_extracts_text(self):
        result = mock_service().extract_screen_text()
        self.assertTrue(result["ok"])
        self.assertIn("RAASTA Dashboard", result["text"])
        self.assertEqual(result["providers"]["ocr"], "mock-ocr")

    def test_pillow_unavailable_is_honest(self):
        provider = PillowScreenshotProvider()
        if provider.available():
            self.skipTest("Pillow installed on this machine")
        with self.assertRaises(ScreenUnavailable):
            provider.capture()

    def test_tesseract_unavailable_is_honest(self):
        provider = TesseractOCRProvider()
        if provider.available():
            self.skipTest("Tesseract installed on this machine")
        shot = MockScreenshotProvider().capture()
        with self.assertRaises(ScreenUnavailable):
            provider.extract_text(shot)

    def test_windows_provider_refuses_on_linux(self):
        provider = WindowsWindowProvider()
        if provider.available():
            self.skipTest("running on Windows")
        with self.assertRaises(ScreenUnavailable):
            provider.list_windows()

    def test_list_windows_mock(self):
        result = mock_service().list_windows()
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["windows"][0]["title"],
                         "RAASTA - VS Code")


class TestSensitiveGuard(unittest.TestCase):
    def test_password_screen_detected(self):
        a = assess_sensitive("Enter your password to continue")
        self.assertTrue(a.sensitive)
        self.assertIn("password field", a.reasons)

    def test_banking_payment_detected(self):
        a = assess_sensitive("Bank checkout - card number and CVV")
        self.assertTrue(a.sensitive)

    def test_normal_screen_not_sensitive(self):
        a = assess_sensitive("RAASTA Dashboard, 3 rides today")
        self.assertFalse(a.sensitive)


class TestUIActions(unittest.TestCase):
    def test_click_requires_target_description(self):
        plan = plan_ui_action(UIAction("click", "", x=10, y=10))
        self.assertEqual(plan["status"], "invalid")

    def test_click_bounds_checked(self):
        plan = plan_ui_action(UIAction(
            "click", "Save button", x=5000, y=10,
            screen_width=1920, screen_height=1080))
        self.assertEqual(plan["status"], "invalid")
        self.assertIn("outside the screen", plan["errors"][0])

    def test_approval_gate_blocks_execution(self):
        backend = MockUIBackend()
        action = UIAction("click", "Save button", x=100, y=200)
        result = execute_ui_action(action, backend=backend)
        self.assertEqual(result["status"], "awaiting_approval")
        self.assertEqual(backend.performed, [])  # nothing clicked

    def test_approved_click_executes_on_mock(self):
        backend = MockUIBackend()
        action = UIAction("click", "Save button", x=100, y=200)
        result = execute_ui_action(action, backend=backend,
                                   approved=True, explicit_confirm=True)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(backend.performed), 1)

    def test_sensitive_screen_refused_even_with_approval(self):
        backend = MockUIBackend()
        action = UIAction(
            "click", "Pay now button", x=100, y=200,
            context="Bank payment checkout, enter card number")
        result = execute_ui_action(action, backend=backend,
                                   approved=True, explicit_confirm=True)
        self.assertEqual(result["status"], "denied")
        self.assertEqual(backend.performed, [])

    def test_type_and_scroll_validation(self):
        self.assertEqual(
            plan_ui_action(UIAction("type", "Search box"))["status"],
            "invalid")
        self.assertEqual(
            plan_ui_action(UIAction("scroll", "Page", amount=99)
                           )["status"], "invalid")
        self.assertEqual(
            plan_ui_action(UIAction("scroll", "Page", amount=3)
                           )["status"], "awaiting_approval")


class TestExplainScreen(unittest.TestCase):
    def test_intent_roman_urdu_and_english(self):
        self.assertEqual(detect_intent("screen par kya hai").name,
                         "explain_screen")
        self.assertEqual(detect_intent("what is on my screen").name,
                         "explain_screen")

    def test_explain_roman_urdu_summary(self):
        result = explain_screen_text(
            "RAASTA Dashboard\n3 rides today", language="roman_urdu",
            window_titles=["RAASTA - VS Code"])
        self.assertIn("Screen par", result["summary"])
        self.assertIn("RAASTA Dashboard", result["summary"])

    def test_explain_sensitive_not_read_back(self):
        result = explain_screen_text(
            "Enter password\nsecret123", language="english")
        self.assertTrue(result["sensitive"])
        self.assertNotIn("secret123", result["summary"])

    def test_explain_via_app_needs_approval_then_works(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        app = Rizshah(allowed_roots=[Path(tmp.name)],
                      screen_service=mock_service())
        self.addCleanup(app.close)
        waiting = app.handle("screen par kya hai")
        self.assertEqual(waiting["intent"], "explain_screen")
        self.assertEqual(waiting["result"]["status"],
                         "awaiting_approval")
        done = app.handle("screen par kya hai", approved=True)
        self.assertEqual(done["result"]["status"], "completed")
        self.assertEqual(done["reply_language"], "roman_urdu")
        self.assertIn("RAASTA Dashboard", done["reply"])
        self.assertEqual(done["voice"]["tts_voice"],
                         "ur-PK-AsadNeural")


if __name__ == "__main__":
    unittest.main()
