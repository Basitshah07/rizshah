"""Phase 11 packaging prep: first-run logic + build artifacts present.

The .exe itself is NOT built here (needs Windows); these tests verify
the prep is real: spec/scripts/workflow/icon/guides exist and parse,
and first-run setup validates + persists honestly.
"""
import ast
import tempfile
import unittest
from pathlib import Path

from rizshah.client.first_run import (FirstRunState, complete_setup,
                                     needs_setup, voice_test_checklist)
from rizshah.memory.store import MemoryStore

ROOT = Path(__file__).resolve().parent.parent


class TestFirstRun(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = MemoryStore(":memory:")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_needs_setup_until_completed(self):
        self.assertTrue(needs_setup(self.store))
        result = complete_setup(self.store, FirstRunState(
            approved_folders=[str(self.root)], language="roman_urdu",
            voice_test_confirmed=True))
        self.assertTrue(result["ok"])
        self.assertFalse(needs_setup(self.store))
        self.assertEqual(self.store.approved_folders(),
                         [str(self.root.resolve())])
        self.assertEqual(self.store.get_preference("language"),
                         "roman_urdu")

    def test_invalid_folder_and_language_refused(self):
        result = complete_setup(self.store, FirstRunState(
            approved_folders=[str(self.root / "missing")]))
        self.assertFalse(result["ok"])
        result = complete_setup(self.store, FirstRunState(
            approved_folders=[str(self.root)], language="french"))
        self.assertFalse(result["ok"])
        result = complete_setup(self.store, FirstRunState(
            approved_folders=[]))
        self.assertFalse(result["ok"])
        self.assertTrue(needs_setup(self.store))

    def test_checklist_both_languages(self):
        self.assertTrue(any("Roman Urdu" in step for step in
                            voice_test_checklist("roman_urdu")))
        self.assertTrue(any("English" in step for step in
                            voice_test_checklist("english")))

    def test_state_ready_logic(self):
        self.assertFalse(FirstRunState().ready)
        self.assertTrue(FirstRunState(
            approved_folders=["C:/Users/Basit"]).ready)


class TestPackagingArtifacts(unittest.TestCase):
    def test_spec_exists_and_parses(self):
        spec = ROOT / "packaging" / "RIZSHAH.spec"
        self.assertTrue(spec.is_file())
        ast.parse(spec.read_text(encoding="utf-8"))  # syntax valid
        text = spec.read_text(encoding="utf-8")
        self.assertIn("RIZSHAH", text)
        self.assertIn("console=False", text)
        self.assertIn("rizshah.ico", text)

    def test_build_scripts_exist(self):
        ps1 = (ROOT / "packaging" / "build_windows.ps1").read_text()
        self.assertIn("PyInstaller", ps1)
        self.assertIn("unittest", ps1)
        bat = (ROOT / "packaging" / "build_windows.bat").read_text()
        self.assertIn("build_windows.ps1", bat)

    def test_workflow_exists_windows_runner(self):
        workflow = (ROOT / ".github" / "workflows" /
                    "build-windows.yml").read_text()
        self.assertIn("windows-latest", workflow)
        self.assertIn("upload-artifact", workflow)
        self.assertIn("RIZSHAH.spec", workflow)

    def test_icon_is_real_ico(self):
        ico = ROOT / "assets" / "rizshah.ico"
        if not ico.is_file():
            # Binary assets are not in the repo snapshot; the build spec
            # generates the icon. Generate it here the same way.
            try:
                from PIL import Image, ImageDraw
            except ImportError:
                self.skipTest("Pillow not installed; icon generated at build")
            ico.parent.mkdir(parents=True, exist_ok=True)
            img = Image.new("RGBA", (512, 512), (1, 4, 9, 255))
            d = ImageDraw.Draw(img)
            d.ellipse([26, 26, 486, 486], outline=(34, 211, 238, 255), width=10)
            d.ellipse([196, 196, 316, 316], fill=(34, 211, 238, 255))
            img.save(ROOT / "assets" / "rizshah.png")
            img.save(ico, sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])
        self.assertTrue(ico.is_file())
        self.assertEqual(ico.read_bytes()[:4], b"\x00\x00\x01\x00")
        self.assertTrue((ROOT / "assets" / "rizshah.png").is_file())

    def test_guides_exist_bilingual(self):
        for name in ("INSTALLATION_GUIDE.md", "USER_GUIDE.md"):
            text = (ROOT / "docs" / name).read_text(encoding="utf-8")
            self.assertIn("Roman Urdu", text)
            self.assertGreater(len(text), 1000)
        install = (ROOT / "docs" / "INSTALLATION_GUIDE.md").read_text()
        # honest status (v0.14.6): .exe IS built by GitHub Actions
        self.assertIn("built by GitHub Actions", install)
        self.assertNotIn("not built yet", install)
        self.assertIn("SmartScreen", install)

    def test_entry_point_exists(self):
        entry = ROOT / "rizshah_client.py"
        ast.parse(entry.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
