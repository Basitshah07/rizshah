import unittest
from pathlib import Path

from rizshah.core.intent import detect_intent
from rizshah.core.planner import build_plan


class IntentTests(unittest.TestCase):
    def test_open_app_english(self):
        intent = detect_intent("Open Chrome")
        self.assertEqual(intent.name, "open_app")
        self.assertEqual(intent.entities["app"], "chrome")

    def test_open_app_roman_urdu(self):
        intent = detect_intent("VS Code kholo")
        self.assertEqual(intent.name, "open_app")
        self.assertEqual(intent.entities["app"], "vs code")

    def test_search_pdf(self):
        intent = detect_intent("find machine learning pdf files")
        self.assertEqual(intent.name, "search_files")
        self.assertEqual(intent.entities["extension"], "pdf")
        self.assertIn("machine learning", intent.entities["query"])

    def test_search_roman_urdu(self):
        self.assertEqual(detect_intent("meri report dhoondo").name,
                         "search_files")

    def test_create_folder_named(self):
        intent = detect_intent("create a folder named AI Projects")
        self.assertEqual(intent.name, "create_folder")
        self.assertEqual(intent.entities["name"], "AI Projects")

    def test_create_folder_roman_urdu(self):
        intent = detect_intent("AI Projects naam ka folder banao")
        self.assertEqual(intent.name, "create_folder")
        self.assertIn("AI Projects", intent.entities["name"])

    def test_organize_downloads(self):
        intent = detect_intent("downloads organize karo")
        self.assertEqual(intent.name, "organize_preview")
        self.assertEqual(intent.entities["target"], "Downloads")

    def test_system_info(self):
        self.assertEqual(detect_intent("system info dikhao").name,
                         "system_info")
        self.assertEqual(detect_intent("ram kitni hai").name, "system_info")

    def test_reminder(self):
        intent = detect_intent("remind me to submit the FYP report")
        self.assertEqual(intent.name, "create_reminder")
        self.assertIn("submit", intent.entities["text"])

    def test_screenshot(self):
        self.assertEqual(detect_intent("take a screenshot").name, "screenshot")

    def test_unknown_is_chat(self):
        self.assertEqual(detect_intent("tum kaise ho").name, "chat")


class PlannerTests(unittest.TestCase):
    def test_plan_steps_ordered_with_tools(self):
        plan = build_plan(detect_intent("create folder named Demo"),
                          Path("/tmp/root"))
        self.assertEqual([s.tool for s in plan.steps], ["create_directory"])
        self.assertTrue(plan.steps[0].args["path"].endswith("Demo"))

    def test_chat_plan_has_no_tools(self):
        plan = build_plan(detect_intent("hello"), Path("/tmp"))
        self.assertEqual(plan.steps, [])


if __name__ == "__main__":
    unittest.main()
