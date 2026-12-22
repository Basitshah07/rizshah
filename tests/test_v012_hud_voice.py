"""v0.12: Jarvis HUD helpers + live voice layer (all mocked).

Covers the three v0.11.1 rejection causes at logic level:
responsiveness state machine, real voice wiring (STT/TTS with fakes,
exact failure messages), and mode content with zero placeholder text.
GUI rendering itself is verified on Basit's Windows laptop.
"""
import contextlib
import unittest

from rizshah.client.chat_format import (
    MODES, QUICK_CHIPS, CoreState, CoreStateMachine, bubble_html,
    mode_content, typing_indicator)
from rizshah.core.intent import detect_intent
from rizshah.core.language import detect_language
from rizshah.voice.live import (
    LiveVoiceInput, LiveVoiceOutput, VoiceUnavailable,
    stt_language_order, voice_dependency_status)
from rizshah.voice.transliterate import (
    contains_urdu_script, transliterate_urdu_to_roman)


class TestTransliteration(unittest.TestCase):
    def test_chrome_kholo(self):
        self.assertEqual(
            transliterate_urdu_to_roman("کروم کھولو"), "chrome kholo")

    def test_system_info(self):
        out = transliterate_urdu_to_roman("سسٹم کی معلومات دکھاؤ")
        self.assertEqual(out, "system ki info dikhao")
        self.assertEqual(detect_intent(out).name, "system_info")
        self.assertEqual(detect_language(out), "roman_urdu")

    def test_downloads_organize(self):
        out = transliterate_urdu_to_roman("ڈاؤن لوڈز منظم کرو")
        self.assertEqual(out, "downloads organize karo")
        self.assertEqual(detect_intent(out).name, "organize_preview")

    def test_mixed_latin_preserved(self):
        self.assertEqual(
            transliterate_urdu_to_roman("Chrome کھولو"), "Chrome kholo")

    def test_latin_untouched(self):
        self.assertEqual(
            transliterate_urdu_to_roman("open chrome"), "open chrome")
        self.assertFalse(contains_urdu_script("open chrome"))
        self.assertTrue(contains_urdu_script("کروم"))

    def test_unknown_word_survives(self):
        out = transliterate_urdu_to_roman("کتاب کھولو")
        self.assertTrue(out.endswith("kholo"))
        self.assertNotIn("کتاب", out)
        self.assertTrue(out.split()[0])  # transliterated, not dropped

    def test_no_devanagari(self):
        out = transliterate_urdu_to_roman("میرا فولڈر بناؤ")
        self.assertFalse(any("\u0900" <= c <= "\u097f" for c in out))


class TestLanguageOrder(unittest.TestCase):
    def test_default_urdu_first(self):
        self.assertEqual(stt_language_order(), ["ur-PK", "en-US"])
        self.assertEqual(stt_language_order("roman_urdu"),
                         ["ur-PK", "en-US"])
        self.assertEqual(stt_language_order("urdu_script"),
                         ["ur-PK", "en-US"])

    def test_english_first(self):
        self.assertEqual(stt_language_order("english"),
                         ["en-US", "ur-PK"])


class _FakeRecognizer:
    def __init__(self, results):
        # results: {language: text or Exception}
        self.results = results
        self.tried = []

    def adjust_for_ambient_noise(self, source, duration=0):
        pass

    def listen(self, source, timeout=None, phrase_time_limit=None):
        return "fake-audio"

    def recognize_google(self, audio, language=None):
        self.tried.append(language)
        result = self.results[language]
        if isinstance(result, Exception):
            raise result
        return result


class _UnknownValueError(Exception):
    pass


# SpeechRecognition exception names are matched by class name.
_UnknownValueError.__name__ = "UnknownValueError"


class _RequestError(Exception):
    pass


_RequestError.__name__ = "RequestError"


def _fake_mic():
    return contextlib.nullcontext(object())


class TestLiveVoiceInput(unittest.TestCase):
    def _input(self, results, preferred=None):
        recognizer = _FakeRecognizer(results)
        voice = LiveVoiceInput(
            recognizer_factory=lambda: recognizer,
            microphone_factory=_fake_mic,
            preferred_language=preferred)
        return voice, recognizer

    def test_urdu_script_heard_becomes_roman_command(self):
        voice, recognizer = self._input({"ur-PK": "کروم کھولو"})
        transcript = voice.listen_once()
        self.assertEqual(transcript.text, "chrome kholo")
        self.assertEqual(transcript.language, "roman_urdu")
        self.assertEqual(transcript.reply_language, "roman_urdu")
        self.assertEqual(recognizer.tried, ["ur-PK"])

    def test_fallback_to_english(self):
        voice, recognizer = self._input(
            {"ur-PK": _UnknownValueError(), "en-US": "open chrome"})
        transcript = voice.listen_once()
        self.assertEqual(transcript.text, "open chrome")
        self.assertEqual(recognizer.tried, ["ur-PK", "en-US"])

    def test_unintelligible_exact_message(self):
        voice, _ = self._input({"ur-PK": _UnknownValueError(),
                                "en-US": _UnknownValueError()})
        with self.assertRaises(VoiceUnavailable) as ctx:
            voice.listen_once()
        self.assertIn("could not understand", str(ctx.exception))

    def test_no_internet_exact_message(self):
        voice, _ = self._input({"ur-PK": _RequestError("dns")})
        with self.assertRaises(VoiceUnavailable) as ctx:
            voice.listen_once()
        self.assertIn("internet", str(ctx.exception))

    def test_missing_deps_honest(self):
        status = voice_dependency_status()
        if status["stt_ready"]:
            self.skipTest("voice deps installed on this machine")
        with self.assertRaises(VoiceUnavailable) as ctx:
            LiveVoiceInput().listen_once()
        self.assertIn("not installed", str(ctx.exception))
        self.assertIn("Text commands still work", str(ctx.exception))


class TestLiveVoiceOutput(unittest.TestCase):
    def test_speak_roman_urdu_uses_urdu_voice(self):
        calls = {}

        def fake_synth(text, voice, path):
            calls["text"] = text
            calls["voice"] = voice
            with open(path, "wb") as fh:
                fh.write(b"fake-mp3")

        played = []
        out = LiveVoiceOutput(synthesizer=fake_synth,
                              player=played.append)
        result = out.speak_blocking("Ho gaya Basit.", "roman_urdu")
        self.assertTrue(result["spoken"])
        self.assertEqual(calls["voice"], "ur-PK-AsadNeural")
        self.assertEqual(len(played), 1)

    def test_speak_english_uses_english_voice(self):
        voices = []
        out = LiveVoiceOutput(
            synthesizer=lambda t, v, p: voices.append(v),
            player=lambda p: None)
        out.speak_blocking("Done, Basit.", "english")
        self.assertEqual(voices, ["en-GB-RyanNeural"])

    def test_non_windows_playback_honest(self):
        out = LiveVoiceOutput(platform="linux")
        with self.assertRaises(VoiceUnavailable) as ctx:
            out.speak_blocking("Ho gaya.", "roman_urdu")
        self.assertIn("Windows", str(ctx.exception))

    def test_empty_reply_refused(self):
        out = LiveVoiceOutput(synthesizer=lambda t, v, p: None,
                              player=lambda p: None)
        with self.assertRaises(VoiceUnavailable):
            out.speak_blocking("   ", "english")


class TestCoreStateMachine(unittest.TestCase):
    def test_happy_path_voice_flow(self):
        sm = CoreStateMachine()
        self.assertTrue(sm.transition(CoreState.LISTENING))
        self.assertTrue(sm.transition(CoreState.THINKING))
        self.assertTrue(sm.transition(CoreState.SPEAKING))
        self.assertTrue(sm.transition(CoreState.IDLE))
        self.assertEqual(sm.color, "#22D3EE")

    def test_listening_cannot_stack(self):
        sm = CoreStateMachine()
        sm.transition(CoreState.LISTENING)
        self.assertFalse(sm.transition(CoreState.LISTENING))
        self.assertFalse(sm.transition(CoreState.SPEAKING))

    def test_error_recovery(self):
        sm = CoreStateMachine()
        sm.transition(CoreState.THINKING)
        self.assertTrue(sm.transition(CoreState.ERROR))
        self.assertEqual(sm.color, "#F87171")
        self.assertTrue(sm.transition(CoreState.IDLE))

    def test_thinking_spins_fastest(self):
        sm = CoreStateMachine()
        idle_spin = sm.spin
        sm.transition(CoreState.THINKING)
        self.assertGreater(sm.spin, idle_spin)


class TestChatFormatting(unittest.TestCase):
    def test_bubble_escapes_html(self):
        html = bubble_html("basit", "<script>alert(1)</script>")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("BASIT", html)

    def test_bubble_roles(self):
        self.assertIn("RIZSHAH", bubble_html("rizshah", "Ho gaya"))
        self.assertIn("masla", bubble_html("system", "masla"))

    def test_typing_indicator_cycles(self):
        frames = {typing_indicator(i) for i in range(4)}
        self.assertEqual(len(frames), 4)
        self.assertEqual(typing_indicator(4), typing_indicator(0))

    def test_quick_chips_are_real_commands(self):
        for _label, command in QUICK_CHIPS:
            intent = detect_intent(command)
            self.assertNotEqual(intent.name, "chat", command)


class TestModeContent(unittest.TestCase):
    STATUS = {"version": "0.12.0",
              "voice_status": {"speech_recognition": True,
                               "pyaudio": True, "edge_tts": True},
              "muted": False,
              "approved_folders": ["C:/Users/Basit"],
              "last_intent": "system_info", "last_status": "completed",
              "memory_enabled": True}

    def test_every_mode_has_real_content_no_placeholder(self):
        for mode in MODES:
            content = mode_content(mode, self.STATUS)
            self.assertGreater(len(content), 80, mode)
            self.assertNotIn("arrives in Phase", content)
            self.assertNotIn("placeholder", content.lower())
            self.assertNotIn("TODO", content)

    def test_voice_mode_reports_missing_deps_honestly(self):
        status = dict(self.STATUS, voice_status={
            "speech_recognition": False, "pyaudio": False,
            "edge_tts": False})
        content = mode_content("VOICE", status)
        self.assertIn("NOT installed", content)

    def test_files_mode_lists_approved_folders(self):
        self.assertIn("C:/Users/Basit",
                      mode_content("FILES", self.STATUS))

    def test_unknown_mode_falls_back_to_core(self):
        self.assertEqual(mode_content("NOPE", self.STATUS),
                         mode_content("CORE", self.STATUS))


if __name__ == "__main__":
    unittest.main()
