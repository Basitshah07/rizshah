"""v0.13.1 key honesty (Basit's laptop screenshot, 2026-12-22).

Bug: Save showed "AI brain connect ho gaya hai" with no live test,
then Groq returned 401. Fixes under test: paste hygiene (all
whitespace removed), wrong-prefix keys refused before saving,
Save-without-test never claims connected, CORE status reflects the
last LIVE result. All HTTP mocked — a live Groq call still needs
Basit's own valid key on his laptop.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rizshah.ai.config import (AIConfig, clean_api_key,
                               connection_error_text, load_config,
                               save_config, validate_key)
from rizshah.ai.providers import (LLMHTTPError,
                                  OpenAICompatibleProvider)
from rizshah.app import Rizshah
from rizshah.client.chat_format import mode_content

GROQ_KEY = "gsk_fakefakefakefake1234"
GROK_KEY = "xai-fakefakefakefake1234"


def ok_post(reply="OK"):
    calls = []

    def post(url, payload, headers, timeout=30.0):
        calls.append({"url": url, "payload": payload,
                      "headers": headers})
        return {"choices": [{"message": {"content": reply}}]}
    post.calls = calls
    return post


def failing_post(status):
    calls = []

    def post(url, payload, headers, timeout=30.0):
        calls.append(url)
        raise LLMHTTPError(status)
    post.calls = calls
    return post


def fake_provider_factory(post):
    """provider_from_config stand-in with mocked transport."""
    def factory(config, http_post=None):
        return OpenAICompatibleProvider(
            model=config.model, base_url=config.base_url,
            api_key=config.api_key, http_post=post,
            name=config.provider, label="Groq (FREE — recommended)")
    return factory


class CleanKeyTests(unittest.TestCase):
    def test_strips_outer_and_inner_whitespace(self):
        self.assertEqual(clean_api_key(f"  {GROQ_KEY}  \n"), GROQ_KEY)
        self.assertEqual(
            clean_api_key("gsk_fakefake\nfakefake1234\r\n"), GROQ_KEY)
        self.assertEqual(
            clean_api_key("gsk_ fake fake\tfakefake1234"),
            "gsk_fakefakefakefake1234")

    def test_strips_surrounding_quotes_and_handles_empty(self):
        self.assertEqual(clean_api_key(f'"{GROQ_KEY}"'), GROQ_KEY)
        self.assertEqual(clean_api_key(""), "")
        self.assertEqual(clean_api_key(None), "")
        self.assertEqual(clean_api_key("   \n "), "")

    def test_config_construction_and_load_clean_the_key(self):
        config = AIConfig(provider="groq",
                          api_key=f"\n {GROQ_KEY} \n")
        self.assertEqual(config.api_key, GROQ_KEY)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps(
                {"provider": "groq", "model": "",
                 "api_key": f" {GROQ_KEY}\n"}), encoding="utf-8")
            self.assertEqual(load_config(path).api_key, GROQ_KEY)


class ValidateKeyTests(unittest.TestCase):
    def test_correct_prefixes_pass_and_clean(self):
        ok, cleaned, error = validate_key("groq", f" {GROQ_KEY}\n")
        self.assertTrue(ok)
        self.assertEqual(cleaned, GROQ_KEY)
        self.assertEqual(error, "")
        ok, cleaned, _ = validate_key("grok", GROK_KEY)
        self.assertTrue(ok)
        self.assertEqual(cleaned, GROK_KEY)

    def test_wrong_prefix_refused_bilingual(self):
        for provider, key, prefix in (
                ("groq", "sk-someotherkey123456", "gsk_"),
                ("groq", GROK_KEY, "gsk_"),      # Grok key in Groq
                ("grok", GROQ_KEY, "xai-")):     # Groq key in Grok
            ok, _, error = validate_key(provider, key)
            self.assertFalse(ok)
            self.assertIn(prefix, error)
            self.assertIn("save nahi ki", error)
            self.assertIn("NOT", error)  # English half present

    def test_empty_key_refused(self):
        ok, _, error = validate_key("groq", "  \n ")
        self.assertFalse(ok)
        self.assertIn("khaali", error)


class ConnectionErrorTextTests(unittest.TestCase):
    def test_unauthorized_exact_steps_never_claims_connected(self):
        text = connection_error_text("groq", "unauthorized",
                                     status=401)
        self.assertIn("401", text)
        self.assertIn("CONNECT NAHI", text)
        self.assertIn("console.groq.com/keys", text)
        self.assertIn("nayi key banao", text)
        self.assertIn("poori", text)
        self.assertNotIn("connect ho gaya", text)

    def test_other_kinds_honest(self):
        for kind in ("rate_limited", "offline", "no_key",
                     "provider_error"):
            text = connection_error_text("groq", kind)
            self.assertIn("✗", text)
            self.assertNotIn("connect ho gaya", text)


class SaveHonestyTests(unittest.TestCase):
    def make_agent(self, tmp):
        env = mock.patch.dict(os.environ,
                              {"RIZSHAH_CONFIG_DIR": tmp})
        env.start()
        self.addCleanup(env.stop)
        agent = Rizshah()
        self.addCleanup(agent.close)
        return agent

    def test_save_alone_never_claims_connected(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = self.make_agent(tmp)
            status = agent.apply_ai_config(
                AIConfig(provider="groq", api_key=f" {GROQ_KEY}\n"))
            self.assertEqual(status["brain_state"], "not_tested")
            self.assertFalse(status["brain_connected"])
            saved = load_config(Path(tmp) / "config.json")
            self.assertEqual(saved.api_key, GROQ_KEY)  # cleaned

    def test_wrong_prefix_not_saved_at_all(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = self.make_agent(tmp)
            with self.assertRaises(ValueError) as ctx:
                agent.apply_ai_config(
                    AIConfig(provider="groq",
                             api_key="sk-wrongprefix123456"))
            self.assertIn("gsk_", str(ctx.exception))
            self.assertFalse((Path(tmp) / "config.json").exists())
            self.assertEqual(agent.ai_status()["brain_state"],
                             "no_key")

    def test_live_test_success_earns_connected(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = self.make_agent(tmp)
            config = AIConfig(provider="groq", api_key=GROQ_KEY)
            agent.apply_ai_config(config)
            post = ok_post("OK")
            with mock.patch("rizshah.app.provider_from_config",
                            fake_provider_factory(post)):
                result = agent.test_ai_connection(config)
            self.assertTrue(result["ok"])
            status = agent.ai_status()
            self.assertEqual(status["brain_state"], "connected")
            self.assertTrue(status["brain_connected"])

    def test_live_401_marks_key_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = self.make_agent(tmp)
            config = AIConfig(provider="groq", api_key=GROQ_KEY)
            agent.apply_ai_config(config)
            with mock.patch("rizshah.app.provider_from_config",
                            fake_provider_factory(failing_post(401))):
                result = agent.test_ai_connection(config)
            self.assertFalse(result["ok"])
            self.assertEqual(result["kind"], "unauthorized")
            status = agent.ai_status()
            self.assertEqual(status["brain_state"], "key_rejected")
            self.assertFalse(status["brain_connected"])

    def test_bad_prefix_test_makes_no_network_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = self.make_agent(tmp)
            post = ok_post()
            with mock.patch("rizshah.app.provider_from_config",
                            fake_provider_factory(post)):
                result = agent.test_ai_connection(
                    AIConfig(provider="groq",
                             api_key="sk-wrongprefix123456"))
            self.assertFalse(result["ok"])
            self.assertEqual(result["kind"], "bad_prefix")
            self.assertEqual(post.calls, [])

    def test_testing_other_key_does_not_bless_saved_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = self.make_agent(tmp)
            agent.apply_ai_config(
                AIConfig(provider="groq", api_key=GROQ_KEY))
            other = AIConfig(provider="groq",
                             api_key="gsk_otherotherother9999")
            with mock.patch("rizshah.app.provider_from_config",
                            fake_provider_factory(ok_post())):
                result = agent.test_ai_connection(other)
            self.assertTrue(result["ok"])
            # Saved key itself was never proven.
            self.assertEqual(agent.ai_status()["brain_state"],
                             "not_tested")
            self.assertFalse(agent.ai_status()["brain_connected"])

    def test_new_save_resets_previous_connected(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = self.make_agent(tmp)
            config = AIConfig(provider="groq", api_key=GROQ_KEY)
            agent.apply_ai_config(config)
            with mock.patch("rizshah.app.provider_from_config",
                            fake_provider_factory(ok_post())):
                agent.test_ai_connection(config)
            self.assertTrue(agent.ai_status()["brain_connected"])
            agent.apply_ai_config(
                AIConfig(provider="groq",
                         api_key="gsk_newnewnewnewnew5555"))
            self.assertEqual(agent.ai_status()["brain_state"],
                             "not_tested")
            self.assertFalse(agent.ai_status()["brain_connected"])


class LiveChatStatusTests(unittest.TestCase):
    """A live chat result flips CORE status too (screenshot flow:
    claimed connected, then the first real message got 401)."""

    def make_agent(self, tmp, post):
        env = mock.patch.dict(os.environ,
                              {"RIZSHAH_CONFIG_DIR": tmp})
        env.start()
        self.addCleanup(env.stop)
        provider = OpenAICompatibleProvider(
            model="openai/gpt-oss-120b",
            base_url="https://api.groq.com/openai/v1",
            api_key=GROQ_KEY, http_post=post, name="groq",
            label="Groq (FREE — recommended)")
        agent = Rizshah(provider=provider)
        self.addCleanup(agent.close)
        agent.ai_config = AIConfig(provider="groq",
                                   api_key=GROQ_KEY)
        return agent

    def test_chat_401_flips_to_key_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = self.make_agent(tmp, failing_post(401))
            out = agent.handle("mujhe kuch samjhao zara tafseel se")
            self.assertEqual(out["result"]["error_kind"],
                             "unauthorized")
            self.assertIn("401", out["reply"])
            self.assertIn("console.groq.com/keys", out["reply"])
            self.assertEqual(agent.ai_status()["brain_state"],
                             "key_rejected")
            self.assertFalse(agent.ai_status()["brain_connected"])

    def test_chat_success_flips_to_connected(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = self.make_agent(
                tmp, ok_post("Basit, ye raha jawab."))
            agent.handle("mujhe kuch samjhao zara tafseel se")
            self.assertEqual(agent.ai_status()["brain_state"],
                             "connected")
            self.assertTrue(agent.ai_status()["brain_connected"])


class CorePanelStatusTests(unittest.TestCase):
    def core(self, ai_status):
        return mode_content("CORE", {"version": "0.13.1",
                                     "ai_status": ai_status})

    def base(self, state, **extra):
        status = {"label": "Groq (FREE — recommended)",
                  "model": "openai/gpt-oss-120b",
                  "masked_key": "gsk_••••1234",
                  "brain_state": state,
                  "brain_connected": state == "connected"}
        status.update(extra)
        return status

    def test_each_state_wording(self):
        self.assertIn("CONNECTED ✓",
                      self.core(self.base("connected")))
        rejected = self.core(self.base("key_rejected",
                                       last_test_status=401))
        self.assertIn("NOT CONNECTED", rejected)
        self.assertIn("401", rejected)
        failed = self.core(self.base("test_failed",
                                     last_test_kind="offline"))
        self.assertIn("NOT CONNECTED", failed)
        self.assertIn("offline", failed)
        untested = self.core(self.base("not_tested"))
        self.assertIn("live test nahi hua", untested)
        self.assertNotIn("CONNECTED ✓", untested)
        self.assertIn("prebuilt commands",
                      self.core(self.base("no_key")))


if __name__ == "__main__":
    unittest.main()
