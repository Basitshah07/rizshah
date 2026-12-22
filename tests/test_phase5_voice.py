"""Phase 5: voice input, push-to-talk, spoken output, language mirror."""
import tempfile
import unittest
from pathlib import Path

from rizshah.app import Rizshah
from rizshah.voice.controller import (
    InvalidVoiceTransition, MockPlayer, PushToTalkController,
    TTSPlaybackController, VoiceLoop,
)
from rizshah.voice.stt import (
    FasterWhisperProvider, MockAudioCapture, MockSTT,
    OptionalMicCapture, STTUnavailable, normalize_transcript,
)
from rizshah.voice.tts import make_voice_reply


class TestTranscriptNormalization(unittest.TestCase):
    def test_urdu_script_transcript_replies_roman_urdu(self):
        t = normalize_transcript("سسٹم کی معلومات دکھاؤ")
        self.assertEqual(t.language, "urdu_script")
        self.assertEqual(t.reply_language, "roman_urdu")

    def test_mixed_roman_urdu_preserved(self):
        t = normalize_transcript("  Chrome   kholo   please ")
        self.assertEqual(t.text, "Chrome kholo please")
        self.assertEqual(t.language, "roman_urdu")
        self.assertEqual(t.reply_language, "roman_urdu")

    def test_english_transcript_stays_english(self):
        t = normalize_transcript("show me the system information")
        self.assertEqual(t.language, "english")
        self.assertEqual(t.reply_language, "english")


class TestSTTProviders(unittest.TestCase):
    def test_mock_stt_queue(self):
        stt = MockSTT(["system info dikhao"])
        t = stt.transcribe("audio-payload")
        self.assertEqual(t.text, "system info dikhao")
        self.assertEqual(t.provider, "mock-stt")

    def test_faster_whisper_unavailable_is_honest(self):
        provider = FasterWhisperProvider()
        if provider.available():
            self.skipTest("faster-whisper installed on this machine")
        with self.assertRaises(STTUnavailable) as ctx:
            provider.transcribe("some.wav")
        self.assertIn("not installed", str(ctx.exception))

    def test_mic_capture_unavailable_is_honest(self):
        capture = OptionalMicCapture()
        if capture.available():
            self.skipTest("sounddevice installed on this machine")
        with self.assertRaises(STTUnavailable):
            capture.start()
        self.assertFalse(capture.recording)


class TestPushToTalk(unittest.TestCase):
    def make(self, transcripts):
        return PushToTalkController(
            capture=MockAudioCapture(payloads=["audio-1"]),
            stt=MockSTT(transcripts))

    def test_state_machine_and_mic_indicator(self):
        ptt = self.make(["system info dikhao"])
        self.assertEqual(ptt.state, "idle")
        self.assertFalse(ptt.mic_indicator)
        started = ptt.start_listening()
        self.assertTrue(started["ok"])
        self.assertTrue(ptt.mic_indicator)  # visible while recording
        transcript = ptt.stop_and_transcribe()
        self.assertEqual(transcript.text, "system info dikhao")
        self.assertEqual(ptt.state, "thinking")
        self.assertFalse(ptt.mic_indicator)
        ptt.begin_speaking()
        self.assertEqual(ptt.state, "speaking")
        ptt.finish()
        self.assertEqual(ptt.state, "idle")
        self.assertEqual(
            ptt.history,
            ["idle", "listening", "transcribing", "thinking",
             "speaking", "idle"])

    def test_no_transcribe_without_explicit_start(self):
        ptt = self.make(["hello"])
        with self.assertRaises(InvalidVoiceTransition):
            ptt.stop_and_transcribe()

    def test_cancel_discards_without_transcribing(self):
        stt = MockSTT(["should not be used"])
        ptt = PushToTalkController(capture=MockAudioCapture(["a"]),
                                   stt=stt)
        ptt.start_listening()
        outcome = ptt.cancel()
        self.assertEqual(outcome["state"], "idle")
        self.assertEqual(stt.calls, [])  # nothing transcribed


class TestPlayback(unittest.TestCase):
    def test_mock_player_speaks_and_marks_spoken(self):
        player = MockPlayer()
        controller = TTSPlaybackController(player=player)
        reply = make_voice_reply("Ho gaya Basit.", "roman_urdu")
        result = controller.speak(reply)
        self.assertTrue(result["spoken"])
        self.assertTrue(reply.spoken)
        self.assertEqual(reply.tts_voice, "ur-PK-AsadNeural")
        self.assertEqual(len(player.played), 1)

    def test_interrupt_stop_speaking(self):
        player = MockPlayer()
        controller = TTSPlaybackController(player=player)
        outcome = controller.interrupt()
        self.assertTrue(outcome["stopped"])
        self.assertFalse(controller.speaking)
        self.assertEqual(player.interrupted, 1)


class TestVoiceLoopEndToEnd(unittest.TestCase):
    def make_loop(self, transcripts):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        app = Rizshah(allowed_roots=[Path(tmp.name)])
        self.addCleanup(app.close)
        ptt = PushToTalkController(
            capture=MockAudioCapture(payloads=["audio"] * 4),
            stt=MockSTT(transcripts))
        player = MockPlayer()
        loop = VoiceLoop(app, ptt=ptt,
                         playback=TTSPlaybackController(player=player))
        return loop, player

    def test_roman_urdu_voice_in_roman_urdu_voice_out(self):
        loop, player = self.make_loop(["system info dikhao"])
        outcome = loop.run_once()
        self.assertTrue(outcome["ok"])
        self.assertEqual(outcome["transcript"]["language"], "roman_urdu")
        self.assertEqual(outcome["result"]["intent"], "system_info")
        self.assertEqual(outcome["result"]["result"]["status"],
                         "completed")
        self.assertEqual(outcome["voice"]["language"], "roman_urdu")
        self.assertEqual(outcome["voice"]["tts_voice"],
                         "ur-PK-AsadNeural")
        self.assertTrue(outcome["voice"]["spoken"])
        self.assertIn("Ho gaya", outcome["voice"]["text"])
        self.assertEqual(len(player.played), 1)
        self.assertEqual(outcome["state"], "idle")

    def test_english_voice_in_english_voice_out(self):
        loop, player = self.make_loop(["show system information"])
        outcome = loop.run_once()
        self.assertTrue(outcome["ok"])
        self.assertEqual(outcome["voice"]["language"], "english")
        self.assertEqual(outcome["voice"]["tts_voice"],
                         "en-GB-RyanNeural")
        self.assertIn("Done", outcome["voice"]["text"])


if __name__ == "__main__":
    unittest.main()
