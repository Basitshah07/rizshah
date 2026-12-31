"""v0.14.5: wake-word gate wired into tray listener routing.

HUD open = always-listening (v0.14.1 unchanged); hidden in tray
= sleeping until "Riz"/"Rizshah", everything else ignored with
no bubble/queue/brain. Pure logic + config persistence; HUD Qt
wiring and mic accuracy stay laptop-unverified.
"""
import tempfile
import unittest
from pathlib import Path

from rizshah.ai.config import AIConfig, load_config, save_config
from rizshah.voice.wake_routing import (
    TRAY_TRANSCRIPT_LIMIT_ROMAN_URDU, WakeRouter)
from rizshah.voice.wake_word import GateState


def tray_router(enabled=True):
    router = WakeRouter(enabled=enabled)
    router.set_hud_visible(False)
    return router


class TraySleepingTests(unittest.TestCase):
    def test_room_speech_ignored_in_tray(self):
        router = tray_router()
        for text in ("Chrome kholo", "mera dost Riz hai",
                     "rizq ki baat ho rahi thi", "ruk jao"):
            decision = router.route(text)
            self.assertEqual(decision.action, "ignore", text)
            self.assertFalse(decision.show_hud)
        self.assertEqual(router.state, GateState.SLEEPING)

    def test_wake_only_shows_hud_and_answers(self):
        decision = tray_router().route("Rizshah")
        self.assertEqual(decision.action, "wake_only")
        self.assertTrue(decision.show_hud)
        self.assertIn("sun raha hoon", decision.reply)

    def test_wake_with_command_runs_command(self):
        router = tray_router()
        decision = router.route("Riz, Chrome kholo")
        self.assertEqual(decision.action, "command")
        self.assertEqual(decision.command, "Chrome kholo")
        self.assertTrue(decision.show_hud)
        # Now visible/awake: next speech needs no wake word.
        follow = router.route("system info dikhao")
        self.assertEqual(follow.action, "command")
        self.assertEqual(follow.command, "system info dikhao")

    def test_wake_stop_stops(self):
        decision = tray_router().route("Rizshah ruk jao")
        self.assertEqual(decision.action, "stop")
        self.assertTrue(decision.show_hud)

    def test_english_greeting_wake_reply_english(self):
        decision = tray_router().route("Hey Riz")
        self.assertEqual(decision.language, "english")
        self.assertIn("listening", decision.reply)


class HudVisibleTests(unittest.TestCase):
    def test_visible_speech_is_command_without_wake(self):
        decision = WakeRouter().route("Chrome kholo")
        self.assertEqual(decision.action, "command")
        self.assertEqual(decision.command, "Chrome kholo")
        self.assertFalse(decision.show_hud)

    def test_visible_wake_prefix_stripped(self):
        decision = WakeRouter().route("Rizshah, notes kholo")
        self.assertEqual(decision.command, "notes kholo")

    def test_visible_stop_still_stops(self):
        self.assertEqual(WakeRouter().route("ruk jao").action,
                         "stop")

    def test_so_jao_sleeps_and_hides(self):
        router = WakeRouter()
        decision = router.route("Rizshah so jao")
        self.assertEqual(decision.action, "sleep")
        self.assertTrue(decision.hide_hud)
        router.set_hud_visible(False)  # HUD hid to tray
        self.assertEqual(router.route("Chrome kholo").action,
                         "ignore")
        self.assertEqual(router.route("Riz").action, "wake_only")

    def test_showing_hud_wakes_without_wake_word(self):
        router = tray_router()
        router.set_hud_visible(True)
        self.assertEqual(router.route("Chrome kholo").action,
                         "command")


class WakeDisabledTests(unittest.TestCase):
    def test_disabled_tray_any_speech_commands_and_shows(self):
        decision = tray_router(enabled=False).route("Chrome kholo")
        self.assertEqual(decision.action, "command")
        self.assertTrue(decision.show_hud)

    def test_toggle_off_then_on(self):
        router = tray_router()
        router.set_enabled(False)
        self.assertEqual(router.route("Chrome kholo").action,
                         "command")
        router.set_hud_visible(False)
        router.set_enabled(True)
        self.assertEqual(router.route("Chrome kholo").action,
                         "ignore")


class ConfigAndHonestyTests(unittest.TestCase):
    def test_wake_word_default_on_and_persists(self):
        self.assertTrue(AIConfig().wake_word_enabled)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(AIConfig(wake_word_enabled=False), path)
            self.assertFalse(load_config(path).wake_word_enabled)
            # Old config without the field defaults ON.
            path.write_text('{"provider": "groq"}',
                            encoding="utf-8")
            self.assertTrue(load_config(path).wake_word_enabled)

    def test_public_dict_has_no_key_and_has_toggle(self):
        public = AIConfig(wake_word_enabled=True).public_dict()
        self.assertTrue(public["wake_word_enabled"])
        self.assertNotIn("api_key", public)

    def test_transcript_limit_stated_honestly(self):
        # Never claim local/offline detection before it exists.
        self.assertIn("Whisper", TRAY_TRANSCRIPT_LIMIT_ROMAN_URDU)
        self.assertIn("agla step", TRAY_TRANSCRIPT_LIMIT_ROMAN_URDU)
        self.assertIn("ignore", tray_router().status_line())


if __name__ == "__main__":
    unittest.main()
