import hashlib
import tempfile
import unittest
from pathlib import Path

from rizshah.app import Rizshah
from rizshah.core.path_guard import PathGuard, PathGuardError
from rizshah.core.planner import Step
from rizshah.memory.store import MemoryStore, SecretRefusedError
from rizshah.server.app import handle_command


class PathGuardTests(unittest.TestCase):
    def test_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            guard = PathGuard([tmp])
            with self.assertRaises(PathGuardError):
                guard.resolve(Path(tmp) / ".." / "outside.txt")
            with self.assertRaises(PathGuardError):
                guard.resolve("/etc/passwd")

    def test_inside_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            guard = PathGuard([tmp])
            resolved = guard.resolve("notes.txt")
            self.assertTrue(str(resolved).startswith(str(Path(tmp).resolve())))


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "report.pdf").write_bytes(b"%PDF-demo")
        (self.root / "photo.png").write_bytes(b"png-demo")
        (self.root / "notes.txt").write_text("hello", encoding="utf-8")
        self.agent = Rizshah(allowed_roots=[self.root])

    def tearDown(self):
        self.agent.close()
        self.tmp.cleanup()

    def test_search_files_by_extension(self):
        output = self.agent.handle("find pdf files")
        self.assertEqual(output["result"]["status"], "completed")
        matches = output["result"]["steps"][0]["data"]["matches"]
        self.assertEqual(len(matches), 1)
        self.assertTrue(matches[0].endswith("report.pdf"))

    def test_list_directory(self):
        result = self.agent.executor.execute_step(
            Step("list_directory", {"path": str(self.root)}, "List"))
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.data["count"], 3)

    def test_organize_preview_moves_nothing(self):
        before = sorted(p.name for p in self.root.iterdir())
        output = self.agent.handle("organize my folder")
        self.assertEqual(output["result"]["status"], "completed")
        data = output["result"]["steps"][0]["data"]
        self.assertEqual(data["moved"], 0)
        self.assertEqual(data["total_files"], 3)
        self.assertIn("Documents/PDF", data["proposed"])
        after = sorted(p.name for p in self.root.iterdir())
        self.assertEqual(before, after)  # nothing moved, nothing created

    def test_file_hash_correct(self):
        target = self.root / "notes.txt"
        result = self.agent.executor.execute_step(
            Step("calculate_file_hash", {"path": str(target)}, "Hash"))
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.data["sha256"],
                         hashlib.sha256(b"hello").hexdigest())

    def test_tool_rejects_outside_path(self):
        result = self.agent.executor.execute_step(
            Step("list_directory", {"path": "/etc"}, "List"))
        self.assertEqual(result.status, "failed")

    def test_tool_argument_validation(self):
        result = self.agent.executor.execute_step(
            Step("list_directory", {"path": 123}, "List"))
        self.assertEqual(result.status, "failed")
        result = self.agent.executor.execute_step(
            Step("list_directory", {"path": str(self.root), "evil": "x"},
                 "List"))
        self.assertEqual(result.status, "failed")

    def test_open_unknown_app_refused_not_faked(self):
        output = self.agent.handle("open someunknownapp")
        self.assertEqual(output["result"]["status"], "failed")
        self.assertIn("not in the known-apps list",
                      output["result"]["summary"])


class MemoryTests(unittest.TestCase):
    def test_save_search_delete(self):
        store = MemoryStore(":memory:")
        memory_id = store.save_memory("Basit ka FYP RAASTA hai", "project")
        self.assertEqual(len(store.search_memories("RAASTA")), 1)
        self.assertTrue(store.delete_memory(memory_id))
        self.assertEqual(store.search_memories("RAASTA"), [])
        store.close()

    def test_secrets_refused(self):
        store = MemoryStore(":memory:")
        for bad in ("my password is hunter2",
                    "api key: abcdefghijklmnop",
                    "token = xyz",
                    "sk-1234567890abcdefghij"):
            with self.assertRaises(SecretRefusedError, msg=bad):
                store.save_memory(bad)
        self.assertEqual(store.search_memories(), [])
        store.close()


class ThreadedStoreTests(unittest.TestCase):
    def test_store_usable_from_worker_threads(self):
        # Regression: brain server threads hit sqlite3 thread check.
        import threading
        store = MemoryStore(":memory:")
        errors = []

        def worker(n):
            try:
                store.create_reminder(f"task {n}")
                store.log_audit("system_info", "completed", "ok")
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,))
                   for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(store.list_reminders()), 8)
        store.close()


class ServerHandlerTests(unittest.TestCase):
    def test_handle_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = Rizshah(allowed_roots=[tmp])
            output = handle_command(agent, {"text": "system info"})
            self.assertEqual(output["result"]["status"], "completed")
            self.assertIn("error", handle_command(agent, {}))
            agent.close()


if __name__ == "__main__":
    unittest.main()
