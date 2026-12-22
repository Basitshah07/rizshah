"""v0.13 LLM brain: Groq-free default, Grok optional, tool routing.

All HTTP is mocked — no live Grok/Groq call is claimed. A live call
needs Basit's own key on his laptop.
"""
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from rizshah.ai.brain import (brain_system_prompt, error_message,
                              parse_tool_call)
from rizshah.ai.config import (DEFAULT_PROVIDER, PROVIDERS, AIConfig,
                               load_config, mask_key, save_config,
                               setup_hint_text)
from rizshah.ai.providers import (LLMHTTPError,
                                  OpenAICompatibleProvider,
                                  ProviderUnavailable,
                                  provider_from_config)
from rizshah.app import Rizshah

FAKE_KEY = "testkey-fakefakefake1234"  # not a real key


def ok_post(reply):
    calls = []

    def post(url, payload, headers, timeout=30.0):
        calls.append({"url": url, "payload": payload,
                      "headers": headers})
        text = reply(payload) if callable(reply) else reply
        return {"choices": [{"message": {"content": text}}]}
    post.calls = calls
    return post


def groq_provider(post):
    return OpenAICompatibleProvider(
        model="openai/gpt-oss-120b",
        base_url=PROVIDERS["groq"]["base_url"], api_key=FAKE_KEY,
        http_post=post, name="groq", label=PROVIDERS["groq"]["label"])


class ConfigTests(unittest.TestCase):
    def test_groq_free_is_default(self):
        self.assertEqual(DEFAULT_PROVIDER, "groq")
        config = AIConfig()
        self.assertEqual(config.provider, "groq")
        self.assertEqual(config.model, "openai/gpt-oss-120b")
        self.assertFalse(PROVIDERS["groq"]["paid"])
        self.assertTrue(PROVIDERS["grok"]["paid"])
        self.assertEqual(PROVIDERS["grok"]["default_model"], "grok-4.3")
        self.assertEqual(PROVIDERS["grok"]["base_url"],
                         "https://api.x.ai/v1")

    def test_save_load_roundtrip_and_masking(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(AIConfig(provider="groq", api_key=FAKE_KEY),
                        path)
            loaded = load_config(path)
            self.assertTrue(loaded.configured)
            self.assertEqual(loaded.api_key, FAKE_KEY)
            public = loaded.public_dict()
            self.assertNotIn(FAKE_KEY, json.dumps(public))
            self.assertEqual(public["masked_key"], mask_key(FAKE_KEY))
            self.assertNotIn(FAKE_KEY[4:-4], public["masked_key"])

    def test_missing_or_broken_config_is_safe_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            self.assertFalse(load_config(path).configured)
            path.write_text("{not json", encoding="utf-8")
            config = load_config(path)
            self.assertEqual(config.provider, "groq")
            self.assertFalse(config.configured)

    def test_setup_hint_exact_free_steps(self):
        hint = setup_hint_text()
        self.assertIn("console.groq.com/keys", hint)
        self.assertIn("SETTINGS", hint)
        self.assertIn("paisay", hint)


class ProviderClientTests(unittest.TestCase):
    def test_chat_llm_sends_bearer_and_model(self):
        post = ok_post("Theek hai Basit")
        out = groq_provider(post).chat_llm(
            [{"role": "user", "content": "salam"}], system="SYS")
        self.assertEqual(out, "Theek hai Basit")
        call = post.calls[0]
        self.assertEqual(
            call["url"],
            "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(call["headers"]["Authorization"],
                         f"Bearer {FAKE_KEY}")
        self.assertEqual(call["payload"]["model"],
                         "openai/gpt-oss-120b")
        self.assertEqual(call["payload"]["messages"][0],
                         {"role": "system", "content": "SYS"})
        # Key never inside the payload/messages.
        self.assertNotIn(FAKE_KEY, json.dumps(call["payload"]))

    def test_error_mapping_401_429_offline_bad_shape(self):
        def raising(exc):
            def post(url, payload, headers, timeout=30.0):
                raise exc
            return post
        cases = [
            (LLMHTTPError(401, "bad key"), "unauthorized"),
            (LLMHTTPError(429, "slow down"), "rate_limited"),
            (LLMHTTPError(500, "oops"), "provider_error"),
            (urllib.error.URLError("no route"), "offline"),
        ]
        for exc, kind in cases:
            with self.assertRaises(ProviderUnavailable) as ctx:
                groq_provider(raising(exc)).chat_llm([], system="S")
            self.assertEqual(ctx.exception.kind, kind)
            self.assertNotIn(FAKE_KEY, str(ctx.exception))
        bad = groq_provider(lambda *a, **k: {"nope": 1})
        with self.assertRaises(ProviderUnavailable) as ctx:
            bad.chat_llm([], system="S")
        self.assertEqual(ctx.exception.kind, "bad_response")

    def test_no_key_and_test_connection(self):
        provider = OpenAICompatibleProvider(api_key="")
        with self.assertRaises(ProviderUnavailable) as ctx:
            provider.chat_llm([], system="S")
        self.assertEqual(ctx.exception.kind, "no_key")
        result = groq_provider(ok_post("OK")).test_connection()
        self.assertTrue(result["ok"])
        def boom(url, payload, headers, timeout=30.0):
            raise LLMHTTPError(401)
        result = groq_provider(boom).test_connection()
        self.assertFalse(result["ok"])
        self.assertEqual(result["kind"], "unauthorized")

    def test_provider_from_config(self):
        offline = provider_from_config(AIConfig())
        self.assertEqual(offline.name, "offline-rules")
        grok = provider_from_config(
            AIConfig(provider="grok", api_key=FAKE_KEY),
            http_post=ok_post("hi"))
        self.assertEqual(grok.name, "grok")
        self.assertEqual(grok.base_url, "https://api.x.ai/v1")
        self.assertEqual(grok.model, "grok-4.3")


class BrainPromptAndParsingTests(unittest.TestCase):
    def setUp(self):
        self.agent = Rizshah(provider=groq_provider(ok_post("x")))

    def tearDown(self):
        self.agent.close()

    def test_prompt_language_rule_and_tools(self):
        prompt = brain_system_prompt("roman_urdu",
                                     self.agent.registry)
        self.assertIn("ONLY in simple, natural", prompt)
        self.assertIn("Roman Urdu", prompt)
        self.assertIn("NEVER use Devanagari", prompt)
        self.assertIn("open_application", prompt)
        self.assertIn('"tool"', prompt)
        # Dangerous raw-coordinate tools are never offered.
        self.assertNotIn("ui_click", prompt)
        self.assertNotIn("create_automation", prompt)
        en = brain_system_prompt("english", self.agent.registry)
        self.assertIn("speaking English", en)

    def test_parse_valid_tool_call(self):
        call = parse_tool_call(
            '{"tool": "open_application", "args": {"app": "chrome"},'
            ' "say": "Chrome khol raha hoon"}', self.agent.registry)
        self.assertEqual(call["tool"], "open_application")
        self.assertEqual(call["args"], {"app": "chrome"})

    def test_parse_rejects_invalid_never_executes(self):
        registry = self.agent.registry
        bad = [
            "Basit, ye raha jawab",                      # plain chat
            '{"tool": "run_shell", "args": {"cmd": "del"}}',
            '{"tool": "ui_click", "args": {"x": 1, "y": 2,'
            ' "target": "ok"}}',                          # not allowlisted
            '{"tool": "open_application", "args": {}}',  # missing req
            '{"tool": "open_application", "args": {"app": 5}}',
            '{"tool": "open_application", "args": '
            '{"app": "x", "evil": true}}',                # unknown arg
            "{not json}",
            "",
        ]
        for text in bad:
            self.assertIsNone(parse_tool_call(text, registry), text)

    def test_error_messages_bilingual_and_exact(self):
        ru = error_message("rate_limited", "roman_urdu", "Groq",
                           status=429)
        self.assertIn("429", ru)
        self.assertIn("Basit", ru)
        en = error_message("unauthorized", "english", "Groq",
                           status=401)
        self.assertIn("401", en)
        self.assertIn("SETTINGS", en)


class RoutingTests(unittest.TestCase):
    def make_agent(self, post):
        return Rizshah(provider=groq_provider(post))

    def test_known_command_stays_local_no_api_call(self):
        post = ok_post("should not be called")
        agent = self.make_agent(post)
        out = agent.handle("system info dikhao")
        self.assertEqual(out["intent"], "system_info")
        self.assertEqual(out["result"]["status"], "completed")
        self.assertEqual(post.calls, [])
        agent.close()

    def test_unknown_question_goes_to_llm_roman_urdu(self):
        post = ok_post("Basit, joke ye hai ke computer thak gaya tha.")
        agent = self.make_agent(post)
        out = agent.handle("mujhe ek mazay ka joke sunao")
        self.assertIn("joke ye hai", out["reply"])
        self.assertEqual(out["result"]["provider"], "groq")
        system = post.calls[0]["payload"]["messages"][0]["content"]
        self.assertIn("Roman Urdu", system)
        agent.close()

    def test_llm_tool_call_executes_and_phrases_result(self):
        replies = iter([
            '{"tool": "system_info", "args": {}, '
            '"say": "System check kar raha hoon"}',
            "Basit, system theek chal raha hai, tafseel mil gayi hai.",
        ])
        post = ok_post(lambda payload: next(replies))
        agent = self.make_agent(post)
        # Phrasing the prebuilt intent misses -> LLM proposes tool.
        out = agent.handle("mere laptop ki halat kaisi hai aaj kal")
        self.assertEqual(out["result"]["status"], "completed")
        self.assertEqual(out["result"]["tool"], "system_info")
        self.assertIn("system theek", out["reply"])
        self.assertEqual(len(post.calls), 2)  # propose + phrase
        agent.close()

    def test_llm_level2_tool_still_needs_approval(self):
        post = ok_post(
            '{"tool": "create_directory", '
            '"args": {"path": "RizshahTestFolder"}, '
            '"say": "Folder bana raha hoon"}')
        with tempfile.TemporaryDirectory() as tmp:
            agent = Rizshah(allowed_roots=[tmp],
                            provider=groq_provider(post))
            # Phrasing misses prebuilt intents -> LLM proposes tool.
            out = agent.handle(
                "mere liye ek alag jagah bana do jahan main apni "
                "files rakh sakun")
            self.assertEqual(out["result"]["status"],
                             "awaiting_approval")
            self.assertFalse((Path(tmp) / "RizshahTestFolder").exists())
            approved = agent.approve_task(out["task_id"])
            self.assertEqual(approved["status"], "completed")
            self.assertTrue((Path(tmp) / "RizshahTestFolder").is_dir())
            agent.close()

    def test_invalid_tool_json_treated_as_chat(self):
        post = ok_post('{"tool": "run_shell", "args": {"cmd": "x"}}')
        agent = self.make_agent(post)
        out = agent.handle("kuch ajeeb sa sawal hai mera")
        self.assertEqual(out["result"]["status"], "chat")
        self.assertIsNone(out["task_id"])
        agent.close()

    def test_llm_errors_honest_bubble_prebuilt_still_works(self):
        def boom(url, payload, headers, timeout=30.0):
            raise LLMHTTPError(429)
        agent = self.make_agent(boom)
        out = agent.handle("mujhe kuch samjhao zara tafseel se")
        self.assertIn("429", out["reply"])
        self.assertEqual(out["result"]["error_kind"], "rate_limited")
        out2 = agent.handle("system info dikhao")
        self.assertEqual(out2["result"]["status"], "completed")
        agent.close()

    def test_no_key_offline_reply_with_setup_hint(self):
        with mock.patch.dict(os.environ,
                             {"RIZSHAH_CONFIG_DIR": "/nonexistent-x"}):
            agent = Rizshah()
            out = agent.handle("mujhe ek joke sunao")
            self.assertIn("console.groq.com/keys", out["reply"])
            self.assertFalse(agent.ai_status()["brain_connected"])
            agent.close()

    def test_history_context_sent(self):
        post = ok_post("Theek hai Basit, yaad rakh liya.")
        agent = self.make_agent(post)
        first = agent.handle("mera naam Basit hai, yaad rakho")
        agent.handle("mera naam kya hai?",
                     conversation_id=first["conversation_id"])
        messages = post.calls[1]["payload"]["messages"]
        contents = [m["content"] for m in messages]
        self.assertTrue(any("mera naam Basit" in c for c in contents))
        agent.close()

    def test_apply_ai_config_saves_locally_masked(self):
        # v0.13.1: saving alone must NOT claim connected (Basit's
        # screenshot bug) — only a live test earns that.
        key = "gsk_" + FAKE_KEY
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ,
                                 {"RIZSHAH_CONFIG_DIR": tmp}):
                agent = Rizshah()
                status = agent.apply_ai_config(
                    AIConfig(provider="groq", api_key=key))
                self.assertFalse(status["brain_connected"])
                self.assertEqual(status["brain_state"], "not_tested")
                self.assertNotIn(key, json.dumps(status))
                saved = load_config(Path(tmp) / "config.json")
                self.assertEqual(saved.api_key, key)
                agent.close()


if __name__ == "__main__":
    unittest.main()
