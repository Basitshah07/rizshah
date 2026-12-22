"""v0.14: screen vision + LIVE WATCH + GUI actions + Whisper.

All mocked: no screen, no mic, no network, no real clicks.
"""
import io
import json
import struct
import unittest

from rizshah.ai.config import AIConfig
from rizshah.ai.providers import (LLMHTTPError,
                                  OpenAICompatibleProvider,
                                  ProviderUnavailable,
                                  build_multipart)
from rizshah.app import Rizshah
from rizshah.screen.gui_actions import (ActionPlanError,
                                        GuiActionExecutor,
                                        parse_action_plan,
                                        scale_coords,
                                        validate_action)
from rizshah.screen.vision import (analyze_screen,
                                   capture_screen_jpeg,
                                   image_data_uri,
                                   sensitive_question)
from rizshah.screen.watch import (ScreenWatcher, frame_difference,
                                  frame_thumbnail, parse_watch_state)
from rizshah.voice.live import VoiceUnavailable
from rizshah.voice.stt import normalize_transcript
from rizshah.voice.whisper import (MicRecorder, WhisperVoiceInput,
                                   build_wav_bytes, normalize_pcm16,
                                   pcm_rms, prepare_wav, trim_silence)


def jpeg_bytes(color=(10, 20, 30), size=(320, 180)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG")
    return buf.getvalue()


def tone_pcm(seconds=0.5, amplitude=8000, rate=16000):
    frames = int(seconds * rate)
    return struct.pack(f"<{frames}h",
                       *([amplitude, -amplitude] * (frames // 2)))


class FakeVisionProvider:
    name = "groq"
    label = "Groq (FREE — recommended)"
    configured = True
    vision_model = "qwen/qwen3.8-27b"

    def __init__(self, reply="Screen par Gmail khula hai."):
        self.reply = reply
        self.calls = []

    def chat_vision(self, question, uri, language=None):
        self.calls.append((question, uri, language))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class TestMultipartAndWhisperRequest(unittest.TestCase):
    def test_multipart_shape(self):
        body, ctype = build_multipart(
            {"model": "whisper-large-v3", "language": "ur"},
            "file", "a.wav", b"RIFFDATA")
        self.assertIn("multipart/form-data; boundary=", ctype)
        self.assertIn(b'name="model"', body)
        self.assertIn(b"whisper-large-v3", body)
        self.assertIn(b'name="language"', body)
        self.assertIn(b"\r\n\r\nur\r\n", body)
        self.assertIn(b'filename="a.wav"', body)
        self.assertIn(b"RIFFDATA", body)

    def test_whisper_fields_language_pinned_ur(self):
        captured = {}

        def fake_multipart(url, body, ctype, headers):
            captured.update(url=url, body=body, ctype=ctype,
                            headers=headers)
            return {"text": "کروم کھولو"}

        provider = OpenAICompatibleProvider(
            model="openai/gpt-oss-120b",
            base_url="https://api.groq.com/openai/v1",
            api_key="gsk_fake_key_for_tests",
            http_post_multipart=fake_multipart)
        text = provider.transcribe_audio(b"RIFFfake")
        self.assertEqual(text, "کروم کھولو")
        self.assertTrue(captured["url"].endswith(
            "/audio/transcriptions"))
        body = captured["body"]
        self.assertIn(b"whisper-large-v3", body)
        self.assertIn(b'name="language"', body)
        self.assertIn(b"\r\n\r\nur\r\n", body)  # pinned, not auto
        self.assertIn(b"Chrome kholo", body)     # prompt guide
        self.assertIn(b'name="temperature"', body)
        self.assertEqual(captured["headers"]["Authorization"],
                         "Bearer gsk_fake_key_for_tests")
        self.assertNotIn(b"gsk_fake_key_for_tests", body)

    def test_whisper_429_maps_rate_limited(self):
        def boom(*a):
            raise LLMHTTPError(429, "rate limit")
        provider = OpenAICompatibleProvider(
            api_key="gsk_fake", http_post_multipart=boom)
        with self.assertRaises(ProviderUnavailable) as ctx:
            provider.transcribe_audio(b"x")
        self.assertEqual(ctx.exception.kind, "rate_limited")
        self.assertEqual(ctx.exception.status, 429)


class TestAudioHelpers(unittest.TestCase):
    def test_normalize_boosts_quiet(self):
        quiet = tone_pcm(0.2, amplitude=500)
        loud = normalize_pcm16(quiet)
        self.assertGreater(pcm_rms(loud), pcm_rms(quiet) * 3)

    def test_trim_silence(self):
        pcm = b"\x00\x00" * 16000 + tone_pcm(0.3) + b"\x00\x00" * 16000
        trimmed = trim_silence(pcm)
        self.assertLess(len(trimmed), len(pcm) // 2)
        self.assertGreater(len(trimmed), 0)

    def test_prepare_wav_and_silence_refusal(self):
        wav = prepare_wav(tone_pcm(0.4))
        self.assertTrue(wav.startswith(b"RIFF"))
        with self.assertRaises(VoiceUnavailable):
            prepare_wav(b"\x00\x00" * 16000)

    def test_recorder_silence_autostop(self):
        chunks = [tone_pcm(0.064, amplitude=100)] * 7 + \
                 [tone_pcm(0.064, amplitude=9000)] * 10 + \
                 [b"\x00\x00" * 1024] * 60
        it = iter(chunks)

        class FakeStream:
            def read(self, n):
                return next(it, b"\x00\x00" * 1024)
            def stop_stream(self): pass
            def close(self): pass

        recorder = MicRecorder(stream_factory=FakeStream)
        pcm = recorder.record_pcm()
        # Stopped ~2s after speech, not the full 30s cap.
        self.assertLess(len(pcm), 16000 * 2 * 6)
        self.assertGreater(len(pcm), 0)


class TestWhisperVoiceInput(unittest.TestCase):
    def test_whisper_primary_transliterates_and_heard(self):
        class FakeRecorder:
            def record_pcm(self, **kw):
                return tone_pcm(0.5)

        class FakeProvider:
            configured = True
            def transcribe_audio(self, wav):
                assert wav.startswith(b"RIFF")
                return "کروم کھولو"

        voice = WhisperVoiceInput(
            recorder=FakeRecorder(),
            provider_factory=FakeProvider,
            fallback=object())
        transcript = voice.listen_once()
        self.assertEqual(transcript.provider, "groq-whisper")
        self.assertEqual(transcript.heard, "کروم کھولو")
        self.assertIn("chrome", transcript.text.lower())

    def test_fallback_to_google_on_whisper_failure(self):
        class FakeRecorder:
            def record_pcm(self, **kw):
                return tone_pcm(0.5)

        class BadProvider:
            configured = True
            def transcribe_audio(self, wav):
                raise ProviderUnavailable("HTTP 429",
                                          kind="rate_limited",
                                          status=429)

        class FakeFallback:
            def listen_once(self, timeout=6.0,
                            phrase_time_limit=12.0):
                return normalize_transcript(
                    "system info dikhao",
                    provider="google-web-speech")

        voice = WhisperVoiceInput(
            recorder=FakeRecorder(),
            provider_factory=BadProvider,
            fallback=FakeFallback())
        transcript = voice.listen_once()
        self.assertEqual(transcript.provider, "google-web-speech")
        self.assertEqual(transcript.heard, "system info dikhao")


class TestScreenVision(unittest.TestCase):
    def test_capture_resize_and_data_uri(self):
        from PIL import Image
        big = Image.new("RGB", (3200, 1800), (200, 30, 30))
        jpeg, w, h = capture_screen_jpeg(grabber=lambda: big)
        self.assertEqual(w, 1600)
        self.assertEqual(h, 900)
        self.assertTrue(image_data_uri(jpeg).startswith(
            "data:image/jpeg;base64,"))

    def test_vision_request_content_blocks(self):
        captured = {}

        def fake_post(url, payload, headers):
            captured.update(url=url, payload=payload)
            return {"choices": [{"message": {
                "content": "Gmail khula hai, inbox nazar aa "
                           "raha hai."}}]}

        provider = OpenAICompatibleProvider(
            model="openai/gpt-oss-120b",
            vision_model="qwen/qwen3.8-27b",
            base_url="https://api.groq.com/openai/v1",
            api_key="gsk_fake", http_post=fake_post)
        out = provider.chat_vision(
            "screen par kya hai", "data:image/jpeg;base64,AAA",
            language="roman_urdu")
        self.assertIn("Gmail", out)
        self.assertEqual(captured["payload"]["model"],
                         "qwen/qwen3.8-27b")
        content = captured["payload"]["messages"][1]["content"]
        self.assertEqual(content[0]["type"], "text")
        self.assertEqual(content[1]["type"], "image_url")
        self.assertTrue(content[1]["image_url"]["url"].startswith(
            "data:image/jpeg;base64,"))
        system = captured["payload"]["messages"][0]["content"]
        self.assertIn("Roman Urdu", system)
        self.assertIn("Never read out passwords", system)

    def test_analyze_screen_ok_and_no_key_and_sensitive(self):
        provider = FakeVisionProvider()
        outcome = analyze_screen(
            provider, "screen dekho", "roman_urdu",
            capture_fn=lambda: (jpeg_bytes(), 320, 180))
        self.assertTrue(outcome["ok"])
        self.assertIn("Gmail", outcome["reply"])

        outcome = analyze_screen(None, "screen dekho",
                                 "roman_urdu")
        self.assertEqual(outcome["kind"], "no_key")
        self.assertIn("SETTINGS", outcome["reply"])

        self.assertTrue(sensitive_question(
            "screen par password batao"))
        outcome = analyze_screen(
            provider, "mera password screen se parh kar batao",
            "roman_urdu",
            capture_fn=lambda: (_ for _ in ()).throw(
                AssertionError("capture must not happen")))
        self.assertEqual(outcome["kind"], "sensitive_refused")

    def test_vision_404_honest_model_message(self):
        provider = FakeVisionProvider(reply=ProviderUnavailable(
            "HTTP 404", kind="model_not_found", status=404,
            detail="model not found"))
        outcome = analyze_screen(
            provider, "screen dekho", "roman_urdu",
            capture_fn=lambda: (jpeg_bytes(), 320, 180))
        self.assertFalse(outcome["ok"])
        self.assertIn("qwen/qwen3.8-27b", outcome["reply"])
        self.assertIn("Vision model", outcome["reply"])
        self.assertIn("Diagnostic:", outcome["reply"])


class TestLiveWatch(unittest.TestCase):
    def make_watcher(self, frames, clock_values=None):
        it = iter(frames)
        provider = FakeVisionProvider(reply=json.dumps({
            "app": "Gmail", "summary": "Inbox khula hai",
            "elements": ["Compose", "Inbox"]}))
        times = iter(clock_values or [0, 100, 200, 300, 400])
        watcher = ScreenWatcher(
            provider_getter=lambda: provider,
            capture_fn=lambda: (next(it), 320, 180),
            clock=lambda: next(times))
        return watcher, provider

    def test_default_off_no_capture(self):
        watcher, provider = self.make_watcher([])
        self.assertFalse(watcher.state.enabled)
        outcome = watcher.poll_once()
        self.assertFalse(outcome["analyzed"])
        self.assertEqual(provider.calls, [])
        self.assertIn("OFF", watcher.state.status_line())

    def test_diff_and_throttle_and_cache(self):
        same = jpeg_bytes((10, 20, 30))
        changed = jpeg_bytes((240, 240, 240))
        watcher, provider = self.make_watcher(
            [same, same, changed, changed],
            clock_values=[0, 3, 5, 20])
        watcher.set_enabled(True)
        first = watcher.poll_once()          # first frame: analyze
        self.assertTrue(first["analyzed"])
        self.assertEqual(watcher.state.app, "Gmail")
        second = watcher.poll_once()         # unchanged: cached
        self.assertFalse(second["changed"])
        self.assertFalse(second["analyzed"])
        third = watcher.poll_once()          # changed but <10s
        self.assertTrue(third["changed"])
        self.assertTrue(third["throttled"])
        self.assertFalse(third["analyzed"])
        fourth = watcher.poll_once()         # interval passed
        self.assertTrue(fourth["analyzed"])
        self.assertEqual(watcher.state.vision_calls, 2)
        self.assertIn("Gmail", watcher.state.context_text())

    def test_frame_difference(self):
        a = frame_thumbnail(jpeg_bytes((0, 0, 0)))
        b = frame_thumbnail(jpeg_bytes((255, 255, 255)))
        self.assertGreater(frame_difference(a, b), 200)
        self.assertEqual(frame_difference(a, a), 0)

    def test_parse_watch_state_prose_fallback(self):
        state = parse_watch_state("Chrome mein YouTube chal raha hai")
        self.assertIn("YouTube", state["summary"])


class FakeGui:
    def __init__(self):
        self.calls = []

    def click(self, x, y): self.calls.append(("click", x, y))
    def doubleClick(self, x, y): self.calls.append(("dbl", x, y))
    def write(self, text, interval=0):
        self.calls.append(("write", text))
    def scroll(self, amount, x=None, y=None):
        self.calls.append(("scroll", amount, x, y))
    def press(self, key): self.calls.append(("press", key))
    def hotkey(self, *keys): self.calls.append(("hotkey", keys))
    def size(self): return (1920, 1080)


GMAIL_PLAN = json.dumps({
    "say": "Gmail par Ahmed ko mail likhta hoon.",
    "steps": [
        {"action": "click", "x": 120, "y": 200,
         "label": "Compose button"},
        {"action": "type", "text": "ahmed@example.com"},
        {"action": "key", "key": "tab"},
        {"action": "type", "text": "Meeting"},
        {"action": "key", "key": "tab"},
        {"action": "type",
         "text": "Assalamualaikum, kal meeting hai."},
        {"action": "click", "x": 180, "y": 900,
         "label": "Send button"},
    ]})


class TestGuiActions(unittest.TestCase):
    def test_validate_rejects_invented_and_oob(self):
        with self.assertRaises(ActionPlanError):
            validate_action({"action": "shell", "cmd": "rm"})
        with self.assertRaises(ActionPlanError):
            validate_action({"action": "click", "x": 1500, "y": 10})
        with self.assertRaises(ActionPlanError):
            validate_action({"action": "key", "key": "ctrl+alt+del"})
        with self.assertRaises(ActionPlanError):
            parse_action_plan("koi json nahi")
        with self.assertRaises(ActionPlanError):
            parse_action_plan(json.dumps({"steps": [
                {"action": "wait", "seconds": 1}] * 13}))

    def test_coordinate_scaling(self):
        self.assertEqual(scale_coords(500, 500, 1920, 1080),
                         (960, 540))
        self.assertEqual(scale_coords(1000, 1000, 1920, 1080),
                         (1919, 1079))
        self.assertEqual(scale_coords(0, 0, 1920, 1080), (0, 0))

    def test_gmail_flow_approval_and_send_gate(self):
        plan = parse_action_plan(GMAIL_PLAN)
        self.assertTrue(plan["steps"][-1]["is_final_send"])
        gui = FakeGui()
        executor = GuiActionExecutor(pyautogui_module=gui,
                                     screen_size=(1920, 1080),
                                     sleeper=lambda s: None)
        # No approval: nothing clicks.
        outcome = executor.execute(plan["steps"], approved=False)
        self.assertEqual(outcome["kind"], "not_approved")
        self.assertEqual(gui.calls, [])
        # Batch approval: runs until Send, stops there.
        outcome = executor.execute(plan["steps"], approved=True,
                                   send_approved=False,
                                   screen_context="Gmail inbox")
        self.assertEqual(outcome["kind"], "send_approval_needed")
        self.assertEqual(outcome["executed"], 6)
        clicks = [c for c in gui.calls if c[0] == "click"]
        self.assertEqual(len(clicks), 1)  # Compose only, not Send
        # Separate Send approval: remaining step executes.
        outcome = executor.execute(plan["steps"][6:],
                                   approved=True,
                                   send_approved=True,
                                   screen_context="Gmail compose")
        self.assertTrue(outcome["ok"])
        clicks = [c for c in gui.calls if c[0] == "click"]
        self.assertEqual(len(clicks), 2)

    def test_sensitive_screen_refused(self):
        plan = parse_action_plan(GMAIL_PLAN)
        gui = FakeGui()
        executor = GuiActionExecutor(pyautogui_module=gui,
                                     screen_size=(1920, 1080),
                                     sleeper=lambda s: None)
        outcome = executor.execute(
            plan["steps"], approved=True, send_approved=True,
            screen_context="Bank login password field")
        self.assertEqual(outcome["kind"], "sensitive_refused")
        self.assertEqual(gui.calls, [])


class TestAppScreenFlow(unittest.TestCase):
    def make_agent(self):
        gui = FakeGui()
        executor = GuiActionExecutor(pyautogui_module=gui,
                                     screen_size=(1920, 1080),
                                     sleeper=lambda s: None)
        agent = Rizshah(gui_executor=executor)
        agent.ai_config = AIConfig(
            provider="groq", api_key="gsk_fake_key_for_tests")
        agent.provider = FakeVisionProvider(reply=GMAIL_PLAN)
        agent.provider.configured = True
        agent.provider.chat_llm = lambda msgs, system: "ok"
        return agent, gui

    def test_watch_default_off_and_toggle(self):
        agent, _gui = self.make_agent()
        self.assertFalse(agent.watcher.state.enabled)
        outcome = agent.set_live_watch(True)
        self.assertTrue(outcome["enabled"])
        agent.set_live_watch(False)
        self.assertFalse(agent.watcher.state.enabled)

    def test_context_command_plans_then_approval(self):
        agent, gui = self.make_agent()
        agent.set_live_watch(True)
        agent.watcher.state.app = "Gmail"
        agent.watcher.state.summary = "Inbox khula hai"
        agent.watcher._last_jpeg = jpeg_bytes()
        output = agent.handle(
            "RIZSHAH, Ahmed ko mail karo ke kal meeting hai")
        self.assertEqual(output["result"]["status"],
                         "awaiting_approval")
        self.assertTrue(output["result"]["screen_plan"])
        self.assertTrue(output["result"]["has_final_send"])
        self.assertEqual(gui.calls, [])  # nothing clicked yet
        outcome = agent.execute_screen_plan(
            output["result"]["screen_plan"], approved=True,
            send_approved=False)
        self.assertEqual(outcome["kind"], "send_approval_needed")

    def test_screen_dekho_no_key_ocr_approval_fallback(self):
        # No key: approval-gated OCR explain (Phase 6) instead of
        # vision; analyze_screen's no-key hint is tested above.
        agent = Rizshah()
        agent.ai_config = AIConfig()  # no key
        from rizshah.ai.providers import OfflineRuleProvider
        agent.provider = OfflineRuleProvider()
        output = agent.handle("screen dekho")
        self.assertEqual(output["result"]["status"],
                         "awaiting_approval")


if __name__ == "__main__":
    unittest.main()
