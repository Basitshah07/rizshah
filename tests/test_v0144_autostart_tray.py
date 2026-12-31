"""v0.14.4 — Windows autostart + tray background mode.

Registry is faked; no test touches a real registry, and the
non-Windows path must refuse honestly instead of pretending.
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rizshah.ai.config import AIConfig, load_config, save_config
from rizshah.client.autostart import (AutostartManager,
                                      autostart_status_text,
                                      build_autostart_command,
                                      decide_close, starts_in_tray)


class FakeBackend:
    def __init__(self, value=None, fail=False):
        self.value = value
        self.fail = fail

    def get(self):
        return self.value

    def set(self, command):
        if self.fail:
            raise OSError("access denied")
        self.value = command

    def delete(self):
        if self.fail:
            raise OSError("access denied")
        self.value = None


CMD = r'"C:\Users\Basit\RIZSHAH\RIZSHAH.exe" --tray'


def manager(backend, platform="win32"):
    return AutostartManager(backend=backend, platform=platform,
                            command=CMD)


class CommandTests(unittest.TestCase):
    def test_frozen_command_quoted_with_tray_flag(self):
        cmd = build_autostart_command(
            r"C:\Program Files\RIZSHAH\RIZSHAH.exe", frozen=True)
        self.assertEqual(
            cmd, r'"C:\Program Files\RIZSHAH\RIZSHAH.exe" --tray')

    def test_source_command_uses_module(self):
        cmd = build_autostart_command(r"C:\Python\python.exe",
                                      frozen=False)
        self.assertEqual(
            cmd, r'"C:\Python\python.exe" -m rizshah.client --tray')

    def test_starts_in_tray_flag(self):
        self.assertTrue(starts_in_tray(["--tray"]))
        self.assertFalse(starts_in_tray([]))
        self.assertFalse(starts_in_tray(["--trayy"]))


class ManagerTests(unittest.TestCase):
    def test_enable_writes_and_reads_back(self):
        backend = FakeBackend()
        result = manager(backend).set_enabled(True)
        self.assertTrue(result["ok"])
        self.assertTrue(result["enabled"])
        self.assertEqual(backend.value, CMD)

    def test_disable_removes_entry(self):
        backend = FakeBackend(CMD)
        result = manager(backend).set_enabled(False)
        self.assertTrue(result["ok"])
        self.assertFalse(result["enabled"])
        self.assertIsNone(backend.value)

    def test_stale_entry_enabled_but_not_matching(self):
        backend = FakeBackend(r'"C:\Old\RIZSHAH.exe" --tray')
        status = manager(backend).status()
        self.assertTrue(status["enabled"])
        self.assertFalse(status["matches"])
        self.assertIn("purani jagah",
                      autostart_status_text(status))

    def test_registry_failure_is_honest(self):
        backend = FakeBackend(fail=True)
        result = manager(backend).set_enabled(True)
        self.assertFalse(result["ok"])
        self.assertIn("fail", result["message"])

    def test_non_windows_refuses(self):
        backend = FakeBackend()
        mgr = manager(backend, platform="linux")
        self.assertFalse(mgr.status()["supported"])
        result = mgr.set_enabled(True)
        self.assertFalse(result["ok"])
        self.assertIsNone(backend.value)  # nothing written


class CloseDecisionTests(unittest.TestCase):
    def test_close_hides_to_tray_with_one_notice(self):
        first = decide_close(close_to_tray_enabled=True,
                             tray_available=True, quitting=False,
                             already_notified=False)
        self.assertEqual(first.action, "hide_to_tray")
        self.assertTrue(first.notify)
        again = decide_close(close_to_tray_enabled=True,
                             tray_available=True, quitting=False,
                             already_notified=True)
        self.assertEqual(again.action, "hide_to_tray")
        self.assertFalse(again.notify)

    def test_quit_always_quits(self):
        d = decide_close(close_to_tray_enabled=True,
                         tray_available=True, quitting=True,
                         already_notified=False)
        self.assertEqual(d.action, "quit")

    def test_no_tray_or_disabled_really_closes(self):
        for kwargs in ({"close_to_tray_enabled": False,
                        "tray_available": True},
                       {"close_to_tray_enabled": True,
                        "tray_available": False}):
            d = decide_close(quitting=False,
                             already_notified=False, **kwargs)
            self.assertEqual(d.action, "quit")


class ConfigTests(unittest.TestCase):
    def test_defaults_autostart_off_close_to_tray_on(self):
        config = AIConfig()
        self.assertFalse(config.autostart_enabled)
        self.assertTrue(config.close_to_tray_enabled)

    def test_round_trip_and_old_config_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(AIConfig(autostart_enabled=True,
                                 close_to_tray_enabled=False),
                        path)
            loaded = load_config(path)
            self.assertTrue(loaded.autostart_enabled)
            self.assertFalse(loaded.close_to_tray_enabled)
            path.write_text('{"provider": "groq"}',
                            encoding="utf-8")
            old = load_config(path)
            self.assertFalse(old.autostart_enabled)
            self.assertTrue(old.close_to_tray_enabled)


class AgentApplyTests(unittest.TestCase):
    def test_flag_follows_registry_readback_not_request(self):
        from rizshah.app import Rizshah
        with tempfile.TemporaryDirectory() as tmp:
            env = {"RIZSHAH_CONFIG_DIR": tmp}
            with mock.patch.dict(os.environ, env):
                agent = Rizshah()
                failing = manager(FakeBackend(fail=True))
                result = agent.apply_autostart(True,
                                               manager=failing)
                self.assertFalse(result["ok"])
                self.assertFalse(agent.ai_config.autostart_enabled)
                working = manager(FakeBackend())
                result = agent.apply_autostart(True,
                                               manager=working)
                self.assertTrue(result["ok"])
                self.assertTrue(agent.ai_config.autostart_enabled)
                self.assertFalse(agent.set_close_to_tray(False))
                self.assertFalse(
                    agent.ai_config.close_to_tray_enabled)


if __name__ == "__main__":
    unittest.main()
