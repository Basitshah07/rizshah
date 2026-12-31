"""v0.14.3 wake word: "Riz"/"Rizshah" matcher + activation gate.

Pure logic only — local/offline detection, tray and autostart are
later increments; wake accuracy on Basit's mic is laptop-unverified.
"""
import tempfile
import unittest
from pathlib import Path

from rizshah.app import Rizshah
from rizshah.voice.wake_word import (
    CLOSED_APP_LIMIT_ROMAN_URDU, GateState, WakeWordGate,
    is_sleep_phrase, match_wake_word)


class MatcherTests(unittest.TestCase):
    def test_wake_only_both_words(self):
        for text, canonical in (("Riz", "riz"), ("Rizshah", "rizshah"),
                                ("riz!", "riz"), ("RIZSHAH.", "rizshah")):
            match = match_wake_word(text)
            self.assertIsNotNone(match, text)
            self.assertEqual(match.wake_word, canonical)
            self.assertTrue(match.wake_only)

    def test_wake_plus_command_keeps_remainder(self):
        match = match_wake_word("Riz, Chrome kholo")
        self.assertEqual(match.command, "Chrome kholo")
        match = match_wake_word("Rizshah system info dikhao")
        self.assertEqual(match.wake_word, "rizshah")
        self.assertEqual(match.command, "system info dikhao")

    def test_two_word_and_variant_forms(self):
        self.assertEqual(match_wake_word("Riz Shah, notes kholo")
                         .wake_word, "rizshah")
        self.assertEqual(match_wake_word("Riz Shah, notes kholo")
                         .command, "notes kholo")
        self.assertEqual(match_wake_word("Reez, sunno").wake_word,
                         "riz")

    def test_greeting_before_wake(self):
        for text in ("Oye Riz, Chrome kholo", "Sunno Rizshah",
                     "Hey Riz, open Chrome",
                     "Assalamualaikum Rizshah, system info dikhao"):
            self.assertIsNotNone(match_wake_word(text), text)
        self.assertIsNone(match_wake_word("Assalamualaikum"))
        self.assertIsNone(match_wake_word("Hey"))

    def test_urdu_script_wake(self):
        self.assertEqual(match_wake_word("رزشاہ").wake_word,
                         "rizshah")
        match = match_wake_word("ریز شاہ، کروم کھولو")
        self.assertEqual(match.wake_word, "rizshah")
        self.assertEqual(match.command, "chrome kholo")
        self.assertEqual(match_wake_word("رز").wake_word, "riz")

    def test_false_positives_never_wake(self):
        for text in ("rizq ki dua karo", "Rizwan ko call karo",
                     "mera dost Riz hai", "Shah sahab aye hain",
                     "Chrome kholo", "", "   ",
                     "yeh Rizshah ka project hai"):
            self.assertIsNone(match_wake_word(text), text)

    def test_sleep_phrases(self):
        self.assertTrue(is_sleep_phrase("so jao"))
        self.assertTrue(is_sleep_phrase("Riz, so jao"))
        self.assertTrue(is_sleep_phrase("go to sleep"))
        self.assertFalse(is_sleep_phrase("Chrome band karo"))


class GateTests(unittest.TestCase):
    def test_sleeping_ignores_non_wake(self):
        gate = WakeWordGate()
        self.assertIs(gate.state, GateState.SLEEPING)
        decision = gate.on_transcript("Chrome kholo", now=100.0)
        self.assertEqual(decision.action, "ignore")
        self.assertIs(gate.state, GateState.SLEEPING)

    def test_wake_then_commands_then_sleep_phrase(self):
        gate = WakeWordGate()
        decision = gate.on_transcript("Riz", now=100.0)
        self.assertEqual(decision.action, "wake")
        self.assertIs(gate.state, GateState.AWAKE)
        decision = gate.on_transcript("Chrome kholo", now=105.0)
        self.assertEqual(decision.action, "command")
        self.assertEqual(decision.command, "Chrome kholo")
        decision = gate.on_transcript("so jao", now=110.0)
        self.assertEqual(decision.action, "sleep")
        self.assertIs(gate.state, GateState.SLEEPING)

    def test_wake_with_command_in_one_utterance(self):
        gate = WakeWordGate()
        decision = gate.on_transcript("Rizshah, system info dikhao",
                                      now=0.0)
        self.assertEqual(decision.action, "wake")
        self.assertEqual(decision.command, "system info dikhao")
        self.assertIs(gate.state, GateState.AWAKE)

    def test_awake_idle_timeout_returns_to_sleeping(self):
        gate = WakeWordGate(awake_timeout=30.0)
        gate.on_transcript("Riz", now=0.0)
        self.assertIs(gate.tick(now=29.0), GateState.AWAKE)
        gate.note_activity(now=29.0)
        self.assertIs(gate.tick(now=58.0), GateState.AWAKE)
        self.assertIs(gate.tick(now=60.0), GateState.SLEEPING)
        # After timeout a plain command is ignored again.
        self.assertEqual(
            gate.on_transcript("Chrome kholo", now=61.0).action,
            "ignore")

    def test_pause_and_disable_block_everything(self):
        gate = WakeWordGate()
        gate.pause()
        self.assertEqual(gate.on_transcript("Riz", now=0.0).action,
                         "ignore")
        gate.resume()
        self.assertIs(gate.state, GateState.SLEEPING)
        gate.disable()
        self.assertEqual(gate.on_transcript("Riz", now=1.0).action,
                         "ignore")
        gate.enable()
        self.assertEqual(gate.on_transcript("Riz", now=2.0).action,
                         "wake")

    def test_rewake_while_awake_strips_prefix(self):
        gate = WakeWordGate()
        gate.on_transcript("Riz", now=0.0)
        decision = gate.on_transcript("Riz, notes kholo", now=5.0)
        self.assertEqual(decision.action, "wake")
        self.assertEqual(decision.command, "notes kholo")

    def test_status_line_states_closed_app_limit(self):
        gate = WakeWordGate()
        self.assertIn(CLOSED_APP_LIMIT_ROMAN_URDU,
                      gate.status_line())
        self.assertIn("cannot hear anything",
                      gate.status_line("english"))


class AppWakeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.app = Rizshah(allowed_roots=[Path(self._tmp.name)],
                           db_path=":memory:")

    def tearDown(self):
        self.app.close()  # same Windows file-lock hygiene as v0.14.6
        self._tmp.cleanup()

    def test_wake_only_answers_locally(self):
        out = self.app.handle("Riz")
        self.assertEqual(out["result"]["status"], "wake")
        self.assertIn("sun raha hoon", out["reply"])

    def test_wake_prefix_command_runs_command(self):
        out = self.app.handle("Rizshah, system info dikhao")
        self.assertNotEqual(out["result"]["status"], "wake")
        self.assertEqual(out["intent"], "system_info")

    def test_mid_sentence_name_is_not_wake(self):
        out = self.app.handle("mera dost Riz hai")
        self.assertNotEqual(out["result"].get("status"), "wake")


if __name__ == "__main__":
    unittest.main()
