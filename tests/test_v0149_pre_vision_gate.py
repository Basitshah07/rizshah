"""v0.14.9 pre-vision sensitive gate + DB conn close (2027-01-02).

Monitor P0: until now only the QUESTION text was checked before
a screenshot went to Groq — a banking page in front of a plain
"screen dekho" (or LIVE WATCH change) uploaded the whole frame.
Now the foreground window title is checked locally BEFORE any
capture on all three paths (explicit vision, LIVE WATCH, GUI
action planning). Title check is a heuristic, not OCR.

Monitor P0b: MemoryStore left its sqlite connection open when
schema init failed on a corrupt file; on Windows that blocks
renaming the corrupt DB aside (likely Actions build failure).
"""
import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rizshah.app import Rizshah
from rizshah.memory import store as store_module
from rizshah.memory.store import MemoryStore
from rizshah.screen.guard import assess_sensitive
from rizshah.screen.providers import foreground_window_title
from rizshah.screen.vision import (analyze_screen,
                                   foreground_sensitive_reasons)
from rizshah.screen.watch import ScreenWatcher


def jpeg_bytes(color=(10, 20, 30), size=(320, 180)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG")
    return buf.getvalue()


class FakeVisionProvider:
    name = "groq"
    label = "Groq (FREE)"
    configured = True
    vision_model = "qwen/qwen3.8-27b"

    def __init__(self, reply="Screen par Gmail khula hai."):
        self.reply = reply
        self.calls = []

    def chat_vision(self, question, uri, language=None):
        self.calls.append((question, uri, language))
        return self.reply


def exploding_capture():
    raise AssertionError("capture must not happen")


class GuardWalletTitlesTest(unittest.TestCase):
    def test_pakistani_wallet_titles_sensitive(self):
        for title in ("Easypaisa - Google Chrome",
                      "JazzCash Mobile Account",
                      "Meezan Bank Internet Banking",
                      "NayaPay - Login"):
            self.assertTrue(assess_sensitive(title).sensitive,
                            title)

    def test_normal_titles_not_sensitive(self):
        # RAASTA (Basit's FYP) must not trip the "raast" rule.
        for title in ("RAASTA FYP - Visual Studio Code",
                      "Inbox (3) - Gmail - Google Chrome",
                      "YouTube - Google Chrome",
                      "RIZSHAH"):
            self.assertFalse(assess_sensitive(title).sensitive,
                             title)


class ForegroundTitleTest(unittest.TestCase):
    def test_fake_user32_title_read(self):
        class FakeUser32:
            def GetForegroundWindow(self):
                return 42

            def GetWindowTextLengthW(self, hwnd):
                return len("Meezan Bank - Login")

            def GetWindowTextW(self, hwnd, buffer, size):
                buffer.value = "Meezan Bank - Login"
                return len(buffer.value)

        self.assertEqual(
            foreground_window_title(_user32=FakeUser32()),
            "Meezan Bank - Login")

    def test_no_foreground_window_and_failure_are_none(self):
        class NoWindow:
            def GetForegroundWindow(self):
                return 0

        class Broken:
            def GetForegroundWindow(self):
                raise OSError("win32 gone")

        self.assertIsNone(foreground_window_title(
            _user32=NoWindow()))
        self.assertIsNone(foreground_window_title(
            _user32=Broken()))
        # Non-Windows default: honest None, never a fake title.
        if os.name != "nt":
            self.assertIsNone(foreground_window_title())


class AnalyzeScreenGateTest(unittest.TestCase):
    def test_sensitive_title_no_capture_no_provider_call(self):
        provider = FakeVisionProvider()
        outcome = analyze_screen(
            provider, "screen dekho", "roman_urdu",
            capture_fn=exploding_capture,
            title_provider=lambda: "Meezan Bank - Login")
        self.assertFalse(outcome["ok"])
        self.assertEqual(outcome["kind"], "sensitive_refused")
        self.assertEqual(outcome["gate"], "foreground_title")
        self.assertEqual(provider.calls, [])
        self.assertIn("photo li hi nahi", outcome["reply"])

    def test_wallet_title_blocked_english_reply(self):
        provider = FakeVisionProvider()
        outcome = analyze_screen(
            provider, "look at my screen", "english",
            capture_fn=exploding_capture,
            title_provider=lambda: "Easypaisa - Google Chrome")
        self.assertEqual(outcome["kind"], "sensitive_refused")
        self.assertEqual(provider.calls, [])
        self.assertIn("did not capture", outcome["reply"])

    def test_normal_and_unknown_title_proceed(self):
        for title in ("Inbox - Gmail - Google Chrome", None, ""):
            provider = FakeVisionProvider()
            outcome = analyze_screen(
                provider, "screen dekho", "roman_urdu",
                capture_fn=lambda: (jpeg_bytes(), 320, 180),
                title_provider=lambda t=title: t)
            self.assertTrue(outcome["ok"], title)
            self.assertEqual(len(provider.calls), 1)

    def test_title_provider_exception_does_not_crash(self):
        def broken():
            raise RuntimeError("nope")
        self.assertEqual(foreground_sensitive_reasons(broken), [])


class LiveWatchGateTest(unittest.TestCase):
    def test_sensitive_frame_never_captured_then_recovers(self):
        title = {"value": "Inbox - Gmail - Google Chrome"}
        captures = []

        def capture():
            captures.append(1)
            return jpeg_bytes(), 320, 180

        provider = FakeVisionProvider(reply=json.dumps({
            "app": "Gmail", "summary": "Inbox khula hai",
            "elements": ["Compose"]}))
        times = iter([0, 100, 200, 300])
        watcher = ScreenWatcher(
            provider_getter=lambda: provider,
            capture_fn=capture,
            clock=lambda: next(times),
            title_provider=lambda: title["value"])
        watcher.set_enabled(True)

        first = watcher.poll_once()
        self.assertTrue(first["analyzed"])
        self.assertIsNotNone(watcher.last_jpeg)

        # Bank opens in front: no capture, no upload, old frame
        # forgotten so action planning cannot reuse it.
        title["value"] = "Meezan Bank - Login"
        blocked = watcher.poll_once()
        self.assertTrue(blocked["sensitive_blocked"])
        self.assertFalse(blocked["analyzed"])
        self.assertEqual(len(captures), 1)
        self.assertEqual(len(provider.calls), 1)
        self.assertIsNone(watcher.last_jpeg)
        self.assertIn("koi screenshot nahi liya",
                      watcher.state.last_error)

        # Back to a normal window: watch resumes by itself.
        title["value"] = "Inbox - Gmail - Google Chrome"
        resumed = watcher.poll_once()
        self.assertFalse(resumed["sensitive_blocked"])
        self.assertTrue(resumed["analyzed"])
        self.assertEqual(len(provider.calls), 2)


class PlanScreenTaskGateTest(unittest.TestCase):
    def test_plan_refused_before_capture_on_sensitive_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            provider = FakeVisionProvider()
            with mock.patch.dict(os.environ,
                                 {"RIZSHAH_CONFIG_DIR": tmp}):
                app = Rizshah(
                    allowed_roots=[tmp], db_path=":memory:",
                    provider=provider,
                    title_provider=lambda: "JazzCash - Login")
                try:
                    outcome = app.plan_screen_task(
                        "is par click karo", "roman_urdu")
                finally:
                    app.store.close()
            self.assertFalse(outcome["ok"])
            self.assertEqual(outcome["kind"], "sensitive_refused")
            self.assertEqual(outcome["gate"], "foreground_title")
            self.assertEqual(provider.calls, [])


class MemoryStoreCloseOnFailureTest(unittest.TestCase):
    def test_connection_closed_when_schema_init_fails(self):
        class FakeConn:
            row_factory = None

            def __init__(self):
                self.closed = False

            def executescript(self, _sql):
                raise sqlite3.DatabaseError("file is not a database")

            def close(self):
                self.closed = True

        fake = FakeConn()
        with mock.patch.object(store_module.sqlite3, "connect",
                               return_value=fake):
            with self.assertRaises(sqlite3.DatabaseError):
                MemoryStore(":memory:")
        # The Windows rename-aside recovery depends on this.
        self.assertTrue(fake.closed)

    def test_corrupt_file_renamable_after_failed_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "rizshah.db"
            db.write_bytes(b"this is not sqlite at all" * 10)
            with self.assertRaises(sqlite3.Error):
                MemoryStore(str(db))
            moved = db.with_name("rizshah.db.corrupt-test")
            db.replace(moved)  # must not be blocked by a handle
            fresh = MemoryStore(str(db))
            try:
                fresh.save_memory("theek hai", category="general")
                self.assertEqual(
                    len(fresh.search_memories("theek")), 1)
            finally:
                fresh.close()


if __name__ == "__main__":
    unittest.main()
