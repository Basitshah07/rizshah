"""Phase 7: preferences, projects, retrieval, export/delete/disable,
approved-folder enforcement, summarizer, secret refusal."""
import json
import tempfile
import unittest
from pathlib import Path

from rizshah.app import Rizshah
from rizshah.core.path_guard import PathGuardError
from rizshah.memory.intelligence import (
    MemoryIntelligence, TfidfIndex, summarize_text,
)
from rizshah.memory.store import (
    MemoryDisabledError, MemoryStore, SecretRefusedError,
)


class TestPreferencesAndProjects(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore(":memory:")
        self.addCleanup(self.store.close)

    def test_structured_preferences(self):
        self.store.set_language_preference("roman_urdu")
        self.store.set_voice_speed(1.25)
        self.assertEqual(self.store.get_preference("language"),
                         "roman_urdu")
        self.assertEqual(self.store.get_preference("voice_speed"), 1.25)
        with self.assertRaises(ValueError):
            self.store.set_voice_speed(9)
        with self.assertRaises(ValueError):
            self.store.set_language_preference("devanagari")

    def test_project_registry_raasta(self):
        self.store.add_project(
            "RAASTA", path="C:/Users/Basit/raasta",
            stack="Flutter Node Express PostgreSQL",
            notes="Intercity carpooling FYP")
        project = self.store.get_project("raasta")
        self.assertEqual(project["name"], "RAASTA")
        self.assertIn("PostgreSQL", project["stack"])
        self.assertEqual(len(self.store.list_projects()), 1)
        self.assertTrue(self.store.delete_project("RAASTA"))
        self.assertIsNone(self.store.get_project("RAASTA"))

    def test_frequent_apps_ranking(self):
        self.store.record_app_use("chrome")
        self.store.record_app_use("chrome")
        self.store.record_app_use("vs code")
        apps = self.store.frequent_apps()
        self.assertEqual(apps[0]["app"], "chrome")
        self.assertEqual(apps[0]["uses"], 2)

    def test_secret_refused_in_preferences_and_projects(self):
        with self.assertRaises(SecretRefusedError):
            self.store.set_preference("api_key", "sk-1234567890abcdef1234")
        with self.assertRaises(SecretRefusedError):
            self.store.add_project("X", notes="password is hunter2")


class TestRetrieval(unittest.TestCase):
    def test_tfidf_ranking(self):
        index = TfidfIndex([
            {"id": 1, "text": "RAASTA intercity carpooling Flutter project"},
            {"id": 2, "text": "SpendWise expense tracker PKR budget"},
            {"id": 3, "text": "Gold trading ICT liquidity sweep"},
        ])
        results = index.search("carpooling project Flutter")
        self.assertEqual(results[0]["id"], 1)
        self.assertGreater(results[0]["score"], 0)

    def test_retrieve_over_memories_and_projects(self):
        store = MemoryStore(":memory:")
        self.addCleanup(store.close)
        store.save_memory("Basit ka FYP RAASTA carpooling hai",
                          category="project")
        store.save_memory("SpendWise viva mein 17 marks mile")
        store.add_project("VibeGuard", stack="Next.js security scanner")
        intel = MemoryIntelligence(store)
        results = intel.retrieve("carpooling FYP")
        self.assertTrue(results)
        self.assertIn("RAASTA", results[0]["text"])
        results = intel.retrieve("security scanner")
        self.assertEqual(results[0]["source"], "project")


class TestExportDeleteDisable(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore(":memory:")
        self.addCleanup(self.store.close)
        self.intel = MemoryIntelligence(self.store)

    def test_export_json_file(self):
        self.store.save_memory("Basit Roman Urdu pasand karta hai")
        self.store.add_project("RAASTA", stack="Flutter")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "export.json"
            outcome = self.intel.export_json(path)
            self.assertTrue(outcome["ok"])
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(len(data["memories"]), 1)
            self.assertEqual(data["projects"][0]["name"], "RAASTA")
            self.assertTrue(data["memory_enabled"])

    def test_delete_memory(self):
        memory_id = self.store.save_memory("temporary note")
        self.assertTrue(self.intel.delete_memory(memory_id))
        self.assertEqual(self.store.search_memories("temporary"), [])

    def test_disable_memory_blocks_save_and_retrieval(self):
        self.store.save_memory("carpooling note")
        self.intel.set_enabled(False)
        self.assertFalse(self.store.memory_enabled())
        with self.assertRaises(MemoryDisabledError):
            self.store.save_memory("new note")
        self.assertEqual(self.intel.retrieve("carpooling"), [])
        self.intel.set_enabled(True)
        self.assertTrue(self.intel.retrieve("carpooling"))


class TestApprovedFolders(unittest.TestCase):
    def test_enforcement_and_app_rescope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            approved = root / "approved"
            outside = root / "outside"
            approved.mkdir()
            outside.mkdir()
            (approved / "report.pdf").write_text("x")
            (outside / "secret.pdf").write_text("y")

            app = Rizshah(allowed_roots=[root])
            self.addCleanup(app.close)
            app.set_approved_folders([approved])
            self.assertTrue(app.memory.is_path_approved(
                approved / "report.pdf"))
            self.assertFalse(app.memory.is_path_approved(
                outside / "secret.pdf"))
            with self.assertRaises(PathGuardError):
                app.memory.enforce_approved(outside / "secret.pdf")

            # File tools are re-scoped: searching the approved root
            # finds only the approved file.
            result = app.handle("find pdf files")
            self.assertEqual(result["result"]["status"], "completed")
            matches = result["result"]["steps"][-1]["data"]["matches"]
            self.assertEqual(len(matches), 1)
            self.assertIn("approved", matches[0])


class TestSummarizer(unittest.TestCase):
    def test_extractive_summary_keeps_key_sentence(self):
        text = ("RIZSHAH voice phase complete ho gaya. "
                "Aaj mausam acha hai. "
                "RIZSHAH voice Roman Urdu mein jawab deta hai. "
                "Chai peeni hai. "
                "Voice loop tests pass ho gaye hain.")
        summary = summarize_text(text, max_sentences=2)
        self.assertIn("RIZSHAH", summary)
        self.assertLessEqual(summary.count("."), 3)

    def test_conversation_summary(self):
        store = MemoryStore(":memory:")
        self.addCleanup(store.close)
        cid = store.create_conversation("test", "roman_urdu")
        store.add_message(cid, "user", "Chrome kholo", "roman_urdu")
        store.add_message(cid, "assistant", "Ho gaya Basit.",
                          "roman_urdu")
        outcome = MemoryIntelligence(store).summarize_conversation(cid)
        self.assertEqual(outcome["message_count"], 2)
        self.assertIn("Chrome", outcome["summary"])


if __name__ == "__main__":
    unittest.main()
