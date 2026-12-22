"""v0.14.1: plain Urdu style, short spoken replies, barge-in,
always-listening VAD. All mocked — no mic/speaker/network."""
import math
import struct
import threading
import time
import unittest

from rizshah.ai.brain import brain_system_prompt, language_rule
from rizshah.ai.config import AIConfig, load_config, save_config
from rizshah.ai.providers import OfflineRuleProvider, system_prompt
from rizshah.app import Rizshah
from rizshah.client.chat_format import CoreState, CoreStateMachine
from rizshah.voice.always_listen import (
    AlwaysListener, UtteranceSegmenter, frame_is_speech,
    is_hallucination, is_stop_command)
from rizshah.voice.barge_in import BargeInDetector
from rizshah.voice.live import LiveVoiceOutput
from rizshah.voice.tts import make_voice_reply, spoken_text
import tempfile
from pathlib import Path


def tone_pcm(amplitude=6000, freq=220, seconds=0.064, rate=16000):
    count = int(rate * seconds)
    return struct.pack(
        f"<{count}h",
        *[int(amplitude * math.sin(2 * math.pi * freq * i / rate))
          for i in range(count)])


def silence_pcm(seconds=0.064, rate=16000):
    return b"\x00\x00" * int(rate * seconds)


def noise_pcm(amplitude=6000, seconds=0.064, rate=16000):
    # Alternating extremes = very high zero-crossing rate (hiss).
    count = int(rate * seconds)
    return struct.pack(f"<{count}h",
                       *[amplitude if i % 2 else -amplitude
                         for i in range(count)])


class PlainUrduStyleTests(unittest.TestCase):
    def test_language_rule_forbids_dialect_and_colorful(self):
        rule = language_rule("roman_urdu")
        self.assertIn("Islamabad/Lahore", rule)
        self.assertIn("Pathan/Pashto-flavored", rule)
        self.assertIn("colorful, poetic, filmy", rule)
        self.assertIn("excessive slang", rule)
        self.assertIn("archaic", rule)
        self.assertIn("Basit, ho gaya hai. Aur kuch "
                      "chahiye to batao.", rule)
        self.assertIn("2-3 short sentences", rule)

    def test_brain_and_provider_prompts_share_style(self):
        agent = Rizshah()
        prompt = brain_system_prompt("roman_urdu", agent.registry)
        self.assertIn("Pathan/Pashto-flavored", prompt)
        self.assertIn("2-3 short sentences", prompt)
        self.assertIn("Pathan/Pashto-flavored",
                      system_prompt("roman_urdu"))
        en = system_prompt("english")
        self.assertIn("simple English", en)

    def test_offline_reply_plain(self):
        reply = OfflineRuleProvider().chat(
            [{"role": "user", "content": "assalamualaikum"}],
            language="roman_urdu")
        self.assertNotIn("hazir", reply.text)
        self.assertIn("Batao, kya karna hai?", reply.text)


class SpokenCapTests(unittest.TestCase):
    def test_short_reply_unchanged(self):
        text, truncated = spoken_text("Basit, ho gaya hai.",
                                      "roman_urdu")
        self.assertEqual(text, "Basit, ho gaya hai.")
        self.assertFalse(truncated)

    def test_long_reply_cut_at_sentence_boundary(self):
        long = " ".join(
            f"Ye jumla number {i} hai aur kaafi lamba hai taake "
            f"limit cross ho jaye aaram se." for i in range(10))
        text, truncated = spoken_text(long, "roman_urdu")
        self.assertTrue(truncated)
        self.assertLessEqual(len(text), 300)
        self.assertTrue(text.endswith("Baqi tafseel chat mein hai."))
        # Cut at a sentence boundary, not mid-word.
        body = text.replace(" Baqi tafseel chat mein hai.", "")
        self.assertTrue(body.endswith("."))

    def test_sentence_count_cap(self):
        text, truncated = spoken_text(
            "Ek. Do. Teen. Chaar. Paanch.", "roman_urdu")
        self.assertTrue(truncated)
        self.assertIn("Ek. Do. Teen.", text)
        self.assertNotIn("Chaar", text)

    def test_single_huge_sentence_word_cut(self):
        text, truncated = spoken_text("lafz " * 200, "english")
        self.assertTrue(truncated)
        self.assertTrue(text.endswith("The rest is in the chat."))
        self.assertLessEqual(len(text), 300)

    def test_voice_reply_keeps_full_text(self):
        full = " ".join(["Lamba jawab hai ye."] * 30)
        reply = make_voice_reply(full, "roman_urdu")
        self.assertTrue(reply.truncated)
        self.assertEqual(reply.full_text, full)
        self.assertLess(len(reply.text), len(full))


class InterruptTests(unittest.TestCase):
    def test_state_machine_speaking_to_listening(self):
        sm = CoreStateMachine()
        self.assertTrue(sm.transition(CoreState.SPEAKING))
        self.assertTrue(sm.transition(CoreState.LISTENING))

    def test_tts_stop_called_and_no_resume(self):
        started = threading.Event()
        stopped = []

        def player(path, stop_event):
            started.set()
            stop_event.wait(timeout=5)

        output = LiveVoiceOutput(
            synthesizer=lambda text, voice, path: None,
            player=player,
            player_stop=lambda: stopped.append(True),
            platform="win32")
        result = {}
        thread = threading.Thread(
            target=lambda: result.update(output.speak_blocking(
                "Basit, ye lamba jawab hai. " * 5, "roman_urdu")))
        thread.start()
        self.assertTrue(started.wait(timeout=2))
        self.assertTrue(output.is_speaking)
        self.assertTrue(output.stop())
        thread.join(timeout=2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(stopped, [True])
        self.assertTrue(result["interrupted"])
        self.assertFalse(result["spoken"])
        self.assertFalse(output.is_speaking)

    def test_stop_during_synthesis_skips_playback(self):
        played = []
        holder = {}

        def synthesizer(text, voice, path):
            holder["output"].stop()

        output = LiveVoiceOutput(
            synthesizer=synthesizer,
            player=lambda path: played.append(path),
            platform="win32")
        holder["output"] = output
        result = output.speak_blocking("Ho gaya Basit.",
                                       "roman_urdu")
        self.assertTrue(result["interrupted"])
        self.assertEqual(played, [])

    def test_next_utterance_not_killed_by_old_stop(self):
        output = LiveVoiceOutput(
            synthesizer=lambda text, voice, path: None,
            player=lambda path: None, platform="win32")
        output.stop()  # nothing speaking
        result = output.speak_blocking("Ho gaya.", "roman_urdu")
        self.assertTrue(result["spoken"])
        self.assertFalse(result["interrupted"])


class BargeInDetectorTests(unittest.TestCase):
    def test_sustained_loud_voice_triggers(self):
        d = BargeInDetector()
        self.assertFalse(d.feed(4000, 0.0))    # ignore window
        self.assertFalse(d.feed(4000, 0.6))    # loud starts
        self.assertFalse(d.feed(4000, 0.9))    # 0.3s sustained
        self.assertTrue(d.feed(4000, 1.05))    # >=0.4s sustained
        self.assertFalse(d.feed(4000, 1.2))    # only once

    def test_spike_does_not_trigger(self):
        d = BargeInDetector()
        d.feed(0, 0.0)
        self.assertFalse(d.feed(6000, 0.6))
        self.assertFalse(d.feed(100, 0.7))     # spike ends
        self.assertFalse(d.feed(6000, 0.8))
        self.assertFalse(d.feed(6000, 1.0))    # only 0.2s

    def test_echo_level_never_triggers(self):
        d = BargeInDetector()
        t = 0.0
        for _ in range(100):
            self.assertFalse(d.feed(1200, t))  # speaker echo level
            t += 0.064

    def test_first_500ms_ignored(self):
        d = BargeInDetector()
        self.assertFalse(d.feed(8000, 0.0))
        self.assertFalse(d.feed(8000, 0.45))
        # Loud run only starts counting after ignore window.
        self.assertFalse(d.feed(8000, 0.55))
        self.assertFalse(d.feed(8000, 0.9))
        self.assertTrue(d.feed(8000, 0.96))


class VadSegmenterTests(unittest.TestCase):
    def _feed(self, seg, frames, start=0.0):
        now = start
        result = None
        for frame in frames:
            result = seg.feed(frame, now) or result
            now += 0.064
        return result, now

    def test_speech_then_silence_yields_utterance(self):
        seg = UtteranceSegmenter()
        frames = [silence_pcm()] * 10 + [tone_pcm()] * 16 \
            + [silence_pcm()] * 25
        utterance, _ = self._feed(seg, frames)
        self.assertIsNotNone(utterance)
        self.assertGreater(len(utterance), 16000)

    def test_short_blip_discarded(self):
        seg = UtteranceSegmenter()
        frames = [silence_pcm()] * 10 + [tone_pcm()] * 3 \
            + [silence_pcm()] * 25
        utterance, _ = self._feed(seg, frames)
        self.assertIsNone(utterance)  # <0.4s speech

    def test_hiss_is_not_speech(self):
        self.assertFalse(frame_is_speech(noise_pcm(), 350.0))
        self.assertTrue(frame_is_speech(tone_pcm(), 350.0))
        seg = UtteranceSegmenter()
        frames = [silence_pcm()] * 10 + [noise_pcm()] * 30
        utterance, _ = self._feed(seg, frames)
        self.assertIsNone(utterance)

    def test_max_duration_cut(self):
        seg = UtteranceSegmenter(max_seconds=1.0)
        frames = [silence_pcm()] * 10 + [tone_pcm()] * 40
        utterance, _ = self._feed(seg, frames)
        self.assertIsNotNone(utterance)


class FilterAndStopTests(unittest.TestCase):
    def test_hallucinations_filtered(self):
        for text in ("Thank you", "thank you.", "Shukriya",
                     "Thanks for watching"):
            self.assertTrue(is_hallucination(text), text)
        self.assertFalse(is_hallucination(
            "shukriya, ab Chrome kholo"))
        self.assertFalse(is_hallucination("system info dikhao"))

    def test_stop_commands(self):
        for text in ("ruk jao", "Ruk jao.", "stop", "bas karo",
                     "RIZSHAH, ruk jao"):
            self.assertTrue(is_stop_command(text), text)
        self.assertFalse(is_stop_command("Chrome kholo"))
        self.assertFalse(is_stop_command(
            "stopwatch kholo aur timer lagao"))


class FakeStream:
    def __init__(self, frames):
        self._frames = list(frames)
        self.closed = False

    def read(self, chunk):
        if self._frames:
            return self._frames.pop(0)
        time.sleep(0.01)
        return silence_pcm()

    def stop_stream(self):
        pass

    def close(self):
        self.closed = True


class AlwaysListenerTests(unittest.TestCase):
    def test_utterance_captured_and_mute_stops_stream(self):
        frames = [silence_pcm()] * 10 + [tone_pcm()] * 16 \
            + [silence_pcm()] * 30
        stream = FakeStream(frames)
        heard = []
        listener = AlwaysListener(
            on_utterance=heard.append,
            stream_factory=lambda: stream)
        self.assertTrue(listener.start())
        deadline = time.time() + 3
        while not heard and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(len(heard), 1)
        listener.stop()
        deadline = time.time() + 2
        while not stream.closed and time.time() < deadline:
            time.sleep(0.02)
        self.assertTrue(stream.closed)  # mute = stream fully closed
        self.assertFalse(listener.running)

    def test_tts_echo_suppressed_no_command(self):
        # While speaking, even loud-ish echo frames must not
        # produce an utterance; only barge-level sustained voice.
        frames = [tone_pcm(amplitude=1200)] * 80
        stream = FakeStream(frames)
        heard, barges = [], []
        listener = AlwaysListener(
            on_utterance=heard.append,
            on_barge=lambda: barges.append(True),
            stream_factory=lambda: stream)
        listener.set_speaking(True)
        self.assertTrue(listener.start())
        time.sleep(0.6)
        listener.stop()
        self.assertEqual(heard, [])
        self.assertEqual(barges, [])

    def test_barge_in_fires_on_loud_voice_over_tts(self):
        frames = [tone_pcm(amplitude=6000)] * 80
        stream = FakeStream(frames)
        barges = []
        listener = AlwaysListener(
            on_utterance=lambda pcm: None,
            on_barge=lambda: barges.append(True),
            stream_factory=lambda: stream)
        listener.set_speaking(True)
        self.assertTrue(listener.start())
        deadline = time.time() + 3
        while not barges and time.time() < deadline:
            time.sleep(0.02)
        listener.stop()
        self.assertEqual(barges, [True])
        self.assertFalse(listener.speaking)

    def test_barge_disabled_never_interrupts(self):
        frames = [tone_pcm(amplitude=8000)] * 60
        stream = FakeStream(frames)
        barges = []
        listener = AlwaysListener(
            on_utterance=lambda pcm: None,
            on_barge=lambda: barges.append(True),
            stream_factory=lambda: stream, barge_enabled=False)
        listener.set_speaking(True)
        self.assertTrue(listener.start())
        time.sleep(0.5)
        listener.stop()
        self.assertEqual(barges, [])

    def test_mic_failure_honest_error(self):
        errors = []

        def boom():
            raise RuntimeError("no mic")

        listener = AlwaysListener(
            on_utterance=lambda pcm: None,
            on_error=errors.append, stream_factory=boom)
        self.assertFalse(listener.start())
        self.assertEqual(len(errors), 1)
        self.assertIn("Microphone nahi khul saka", errors[0])


class QueueLogicTests(unittest.TestCase):
    """Queue-during-execution semantics mirrored from HUD rules:
    utterances wait while busy/modal, then process in order."""

    def test_queue_order_and_hold(self):
        queue = []
        busy = True
        modal = False
        processed = []

        def process():
            while queue and not busy and not modal:
                processed.append(queue.pop(0))

        queue.extend([b"one", b"two"])
        process()
        self.assertEqual(processed, [])       # held while busy
        busy = False
        modal = True
        process()
        self.assertEqual(processed, [])       # held during approval
        modal = False
        process()
        self.assertEqual(processed, [b"one", b"two"])  # in order


class ConfigToggleTests(unittest.TestCase):
    def test_barge_toggle_persists_default_on(self):
        self.assertTrue(AIConfig().barge_in_enabled)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(AIConfig(barge_in_enabled=False), path)
            self.assertFalse(load_config(path).barge_in_enabled)


if __name__ == "__main__":
    unittest.main()
