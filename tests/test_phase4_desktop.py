"""Phase 4: desktop automation. All mutation in temp dirs only."""
import os
import tempfile
import time
import unittest
from pathlib import Path

from rizshah.app import Rizshah
from rizshah.core.executor import Executor
from rizshah.core.planner import Step
from rizshah.memory.store import MemoryStore
from rizshah.tools.desktop import discover_applications, list_running_processes
from rizshah.tools.local import build_registry


class FakeClipboard:
    def __init__(self):
        self.text = ""

    def get_text(self):
        return self.text

    def set_text(self, text):
        self.text = text


class DesktopToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = MemoryStore(":memory:")
        self.clipboard = FakeClipboard()
        self.registry = build_registry(
            self.store, [self.root], app_search_dirs=[self.root / "apps"],
            clipboard_backend=self.clipboard)
        self.executor = Executor(self.registry, store=self.store)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def run_tool(self, tool, args, approved=True):
        return self.executor.execute_step(
            Step(tool, args, tool), approved=approved)

    def write(self, rel, content=b"data"):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    # -- discovery / processes ---------------------------------------------
    def test_discover_apps_injected_dirs(self):
        apps_dir = self.root / "apps"
        (apps_dir / "Chrome").mkdir(parents=True)
        (apps_dir / "Chrome" / "chrome.exe").write_bytes(b"x")
        (apps_dir / "editor.desktop").write_text(
            "[Desktop Entry]\nName=My Editor\nExec=myeditor\n")
        result = discover_applications(search_dirs=[apps_dir])
        names = {a["name"] for a in result["applications"]}
        self.assertIn("chrome", names)
        self.assertIn("My Editor", names)
        filtered = discover_applications(search_dirs=[apps_dir],
                                         query="editor")
        self.assertEqual(filtered["count"], 1)

    def test_running_processes_honest_source(self):
        result = list_running_processes(limit=10)
        self.assertTrue(result["ok"], result)
        self.assertIn(result["source"], ("psutil", "procfs", "tasklist"))
        self.assertGreater(result["count"], 0)

    # -- mutation + preview + overwrite + undo -------------------------------
    def test_copy_preview_changes_nothing_then_copy_and_undo(self):
        source = self.write("a.txt", b"hello")
        dest = self.root / "sub" / "a.txt"
        preview = self.run_tool("copy_file", {
            "source": str(source), "destination": str(dest),
            "preview": True})
        self.assertEqual(preview.status, "completed")
        self.assertFalse(dest.exists())
        result = self.run_tool("copy_file", {
            "source": str(source), "destination": str(dest)})
        self.assertEqual(result.status, "completed")
        self.assertEqual(dest.read_bytes(), b"hello")
        undo = self.run_tool("undo_last_operation", {})
        self.assertEqual(undo.status, "completed")
        self.assertFalse(dest.exists())       # copy removed
        self.assertTrue(source.exists())      # original untouched

    def test_move_and_undo_restores(self):
        source = self.write("move-me.txt", b"payload")
        dest = self.root / "elsewhere" / "move-me.txt"
        result = self.run_tool("move_file", {
            "source": str(source), "destination": str(dest)})
        self.assertEqual(result.status, "completed")
        self.assertFalse(source.exists())
        self.assertTrue(dest.exists())
        undo = self.run_tool("undo_last_operation", {})
        self.assertEqual(undo.status, "completed")
        self.assertTrue(source.exists())
        self.assertEqual(source.read_bytes(), b"payload")
        self.assertFalse(dest.exists())

    def test_rename_and_undo_restores(self):
        source = self.write("old-name.txt")
        result = self.run_tool("rename_file", {
            "source": str(source), "new_name": "new-name.txt"})
        self.assertEqual(result.status, "completed")
        self.assertTrue((self.root / "new-name.txt").exists())
        self.run_tool("undo_last_operation", {})
        self.assertTrue(source.exists())

    def test_overwrite_refused(self):
        source = self.write("a.txt", b"new")
        dest = self.write("b.txt", b"original")
        result = self.run_tool("copy_file", {
            "source": str(source), "destination": str(dest)})
        self.assertEqual(result.status, "failed")
        self.assertIn("never overwrites", result.detail)
        self.assertEqual(dest.read_bytes(), b"original")

    def test_mutation_requires_approval(self):
        source = self.write("a.txt")
        dest = self.root / "b.txt"
        result = self.run_tool("copy_file", {
            "source": str(source), "destination": str(dest)},
            approved=False)
        self.assertEqual(result.status, "awaiting_approval")
        self.assertFalse(dest.exists())

    def test_undo_with_nothing_to_undo(self):
        result = self.run_tool("undo_last_operation", {})
        self.assertEqual(result.status, "failed")
        self.assertIn("Nothing to undo", result.detail)

    # -- finders --------------------------------------------------------------
    def test_find_duplicates_by_hash(self):
        self.write("one.txt", b"same-content")
        self.write("two.txt", b"same-content")
        self.write("three.txt", b"different")
        result = self.run_tool("find_duplicates",
                               {"path": str(self.root)}, approved=False)
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.data["duplicate_groups"], 1)
        self.assertEqual(len(result.data["groups"][0]["files"]), 2)

    def test_find_large_files(self):
        self.write("big.bin", b"x" * (2 * 1024 * 1024))
        self.write("small.txt", b"x")
        result = self.run_tool("find_large_files", {
            "path": str(self.root), "min_size_mb": 1}, approved=False)
        self.assertEqual(result.data["count"], 1)
        self.assertTrue(result.data["files"][0]["path"].endswith("big.bin"))

    def test_recent_files(self):
        fresh = self.write("fresh.txt")
        old = self.write("old.txt")
        long_ago = time.time() - 30 * 86400
        os.utime(old, (long_ago, long_ago))
        result = self.run_tool("recent_files", {
            "path": str(self.root), "days": 7}, approved=False)
        paths = [str(Path(f["path"]).resolve())
                 for f in result.data["files"]]
        self.assertIn(str(fresh.resolve()), paths)
        self.assertNotIn(str(old.resolve()), paths)

    # -- organize execute -------------------------------------------------------
    def test_organize_execute_and_undo_manifest(self):
        downloads = self.root / "Downloads"
        downloads.mkdir()
        (downloads / "report.pdf").write_bytes(b"pdf")
        (downloads / "photo.png").write_bytes(b"png")
        (downloads / "notes.txt").write_bytes(b"txt")
        # Pre-existing conflict must be skipped, never overwritten.
        conflict_dir = downloads / "Documents" / "PDF"
        conflict_dir.mkdir(parents=True)
        (conflict_dir / "report.pdf").write_bytes(b"keep-me")

        preview = self.run_tool("organize_execute", {
            "path": str(downloads), "preview": True})
        self.assertEqual(preview.data["moved"], 0)
        self.assertTrue((downloads / "photo.png").exists())

        result = self.run_tool("organize_execute",
                               {"path": str(downloads)})
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.data["moved"], 2)
        self.assertEqual(len(result.data["skipped_conflicts"]), 1)
        self.assertEqual((conflict_dir / "report.pdf").read_bytes(),
                         b"keep-me")
        self.assertTrue((downloads / "Pictures" / "photo.png").exists())

        undo = self.run_tool("undo_last_operation", {})
        self.assertEqual(undo.status, "completed")
        self.assertTrue((downloads / "photo.png").exists())
        self.assertTrue((downloads / "notes.txt").exists())

    def test_organize_execute_requires_approval(self):
        downloads = self.root / "Downloads"
        downloads.mkdir()
        (downloads / "photo.png").write_bytes(b"png")
        result = self.run_tool("organize_execute",
                               {"path": str(downloads)}, approved=False)
        self.assertEqual(result.status, "awaiting_approval")
        self.assertTrue((downloads / "photo.png").exists())

    # -- clipboard ---------------------------------------------------------------
    def test_clipboard_roundtrip_injected_backend(self):
        result = self.run_tool("clipboard_set", {"text": "salam Basit"})
        self.assertEqual(result.status, "completed")
        self.assertTrue(result.data["verified"])
        got = self.run_tool("clipboard_get", {})
        self.assertEqual(got.data["text"], "salam Basit")


class Phase4IntentTests(unittest.TestCase):
    def test_roman_urdu_desktop_intents_mirrored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Downloads").mkdir()
            (root / "Downloads" / "a.txt").write_bytes(b"same")
            (root / "Downloads" / "b.txt").write_bytes(b"same")
            agent = Rizshah(allowed_roots=[tmp])
            out = agent.handle("downloads mein duplicate files dhoondo")
            self.assertEqual(out["intent"], "find_duplicates")
            self.assertEqual(out["language"], "roman_urdu")
            self.assertIn("Ho gaya", out["reply"])
            self.assertEqual(out["voice"]["language"], "roman_urdu")
            agent.close()


if __name__ == "__main__":
    unittest.main()
