"""Phase 2: language mirroring, AI providers, history, voice payload."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rizshah.ai.providers import (
    OfflineRuleProvider, OllamaProvider, OpenAICompatibleProvider,
    ProviderUnavailable, chat_with_fallback, system_prompt,
)
from rizshah.app import Rizshah
from rizshah.core.language import (
    ENGLISH, ROMAN_URDU, URDU_SCRIPT, compose_reply, detect_language,
)
from rizshah.voice.tts import EdgeTTSProvider, NullTTS, make_voice_reply


class LanguageDetectionTests(unittest.TestCase):
    def test_roman_urdu_commands(self):
        for text in ("Chrome kholo", "mera downloads organize karo",
                     "system info dikhao", "AI Projects naam ka folder banao",
                     "mujhe yaad dilao ke call karna hai",
                     "assalamualaikum, kya haal hai"):
            self.assertEqual(detect_language(text), ROMAN_URDU, text)

    def test_english_commands(self):
        for text in ("open chrome please", "find my pdf files",
                     "create a folder named AI Projects",
                     "what can you do?", "show system information"):
            self.assertEqual(detect_language(text), ENGLISH, text)

    def test_urdu_script_detected(self):
        self.assertEqual(detect_language("کروم کھولو"), URDU_SCRIPT)

    def test_mixed_roman_wins_with_strong_verb(self):
        self.assertEqual(detect_language("please Chrome kholo"), ROMAN_URDU)


class MirroringTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.agent = Rizshah(allowed_roots=[self.tmp.name])

    def tearDown(self):
        self.agent.close()
        self.tmp.cleanup()

    def test_roman_urdu_in_roman_urdu_out(self):
        out = self.agent.handle("system info dikhao")
        self.assertEqual(out["language"], ROMAN_URDU)
        self.assertEqual(out["reply_language"], ROMAN_URDU)
        self.assertIn("Ho gaya", out["reply"])
        self.assertEqual(out["voice"]["language"], ROMAN_URDU)
        self.assertTrue(out["voice"]["tts_voice"].startswith("ur-PK"))
        self.assertFalse(out["voice"]["spoken"])  # never faked

    def test_english_in_english_out(self):
        out = self.agent.handle("show system information")
        self.assertEqual(out["language"], ENGLISH)
        self.assertIn("Done", out["reply"])
        self.assertEqual(out["voice"]["language"], ENGLISH)
        self.assertTrue(out["voice"]["tts_voice"].startswith("en-"))

    def test_approval_reply_mirrored(self):
        out = self.agent.handle("AI Projects naam ka folder banao")
        self.assertEqual(out["result"]["status"], "awaiting_approval")
        self.assertIn("ijazat", out["reply"])
        self.assertEqual(out["voice"]["language"], ROMAN_URDU)

    def test_chat_mirrored_and_honest_offline(self):
        out = self.agent.handle("tum kya kar sakte ho?")
        self.assertEqual(out["result"]["status"], "chat")
        self.assertIn("kar sakta hoon", out["reply"])

    def test_compose_templates_both_languages(self):
        self.assertIn("ijazat", compose_reply(
            "awaiting_approval", ROMAN_URDU, detail="x"))
        self.assertIn("approval", compose_reply(
            "awaiting_approval", ENGLISH, detail="x"))
        self.assertIn("nahi ho saka", compose_reply(
            "failed", ROMAN_URDU, detail="x"))


class ProviderTests(unittest.TestCase):
    def test_offline_provider_mirrors(self):
        provider = OfflineRuleProvider()
        ru = provider.chat([{"role": "user", "content": "salam, kya haal hai"}])
        self.assertEqual(ru.language, ROMAN_URDU)
        en = provider.chat([{"role": "user", "content": "hello there"}])
        self.assertEqual(en.language, ENGLISH)

    def test_system_prompt_enforces_roman_urdu(self):
        prompt = system_prompt(ROMAN_URDU)
        self.assertIn("Roman Urdu", prompt)
        self.assertIn("Devanagari", prompt)

    def test_ollama_mocked(self):
        def fake_post(url, payload, headers):
            self.assertTrue(url.endswith("/api/chat"))
            self.assertIn("Roman Urdu", payload["messages"][0]["content"])
            return {"message": {"content": "Theek hai Basit."}}
        provider = OllamaProvider(http_post=fake_post)
        out = provider.chat([{"role": "user", "content": "chrome kholo"}])
        self.assertEqual(out.text, "Theek hai Basit.")
        self.assertEqual(out.language, ROMAN_URDU)

    def test_ollama_unreachable_is_honest(self):
        def boom(url, payload, headers):
            raise ConnectionError("refused")
        with self.assertRaises(ProviderUnavailable):
            OllamaProvider(http_post=boom).chat(
                [{"role": "user", "content": "hello"}])

    def test_openai_compatible_mocked(self):
        def fake_post(url, payload, headers):
            self.assertIn("Authorization", headers)
            return {"choices": [{"message": {"content": "Done."}}]}
        provider = OpenAICompatibleProvider(api_key="test-fake",
                                            http_post=fake_post)
        out = provider.chat([{"role": "user", "content": "hello"}])
        self.assertEqual(out.text, "Done.")

    def test_openai_compatible_no_key_unavailable(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            provider = OpenAICompatibleProvider()
            self.assertFalse(provider.configured)
            with self.assertRaises(ProviderUnavailable):
                provider.chat([{"role": "user", "content": "hello"}])

    def test_fallback_to_offline_never_fakes(self):
        def boom(url, payload, headers):
            raise ConnectionError("down")
        out = chat_with_fallback(
            OllamaProvider(http_post=boom),
            [{"role": "user", "content": "tum kya kar sakte ho?"}])
        self.assertEqual(out.provider, "offline-rules")
        self.assertEqual(out.language, ROMAN_URDU)


class HistoryTests(unittest.TestCase):
    def test_conversation_continuity_and_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "rizshah.db")
            agent = Rizshah(allowed_roots=[tmp], db_path=db)
            first = agent.handle("salam")
            cid = first["conversation_id"]
            agent.handle("system info dikhao", conversation_id=cid)
            history = agent.store.get_history(cid, limit=20)
            self.assertEqual([m["role"] for m in history],
                             ["user", "assistant", "user", "assistant"])
            self.assertEqual(history[2]["language"], ROMAN_URDU)
            agent.close()
            # Reopen: history survives restart.
            agent2 = Rizshah(allowed_roots=[tmp], db_path=db)
            self.assertEqual(len(agent2.store.get_history(cid)), 4)
            agent2.close()


class VoiceTests(unittest.TestCase):
    def test_voice_selection_by_language(self):
        ru = make_voice_reply("Ho gaya Basit.", ROMAN_URDU)
        self.assertEqual(ru.tts_voice, "ur-PK-AsadNeural")
        en = make_voice_reply("Done, Basit.", ENGLISH)
        self.assertEqual(en.tts_voice, "en-GB-RyanNeural")

    def test_null_tts_honest(self):
        result = NullTTS().speak(make_voice_reply("Ho gaya.", ROMAN_URDU))
        self.assertFalse(result["ok"])
        self.assertFalse(result["spoken"])
        self.assertIn("not available", result["error"])

    def test_edge_tts_absent_is_honest(self):
        provider = EdgeTTSProvider()
        if provider.available():
            self.skipTest("edge-tts installed here; absence path untested")
        result = provider.synthesize_to_file(
            make_voice_reply("Ho gaya.", ROMAN_URDU), "/tmp/x.mp3")
        self.assertFalse(result["ok"])
        self.assertIn("not installed", result["error"])


if __name__ == "__main__":
    unittest.main()
