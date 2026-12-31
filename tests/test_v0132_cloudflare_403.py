"""v0.13.2 Cloudflare-403 honesty (Basit, 2026-12-22 night).

Basit made a proper Groq key on the official site and it still
"didn't work". Likely cause: urllib's default Python-urllib
User-Agent is blocked by Cloudflare in front of api.groq.com
(403, error 1010), and our code mapped 403 -> "unauthorized" with
a hardcoded "(401)" in the message, so a request block looked
like a bad key. Fixes under test: honest RIZSHAH User-Agent +
Accept headers, 401 vs 403 distinguished everywhere, actual
status + sanitized provider body snippet in messages, copyable
diagnostic line, no key leakage. All HTTP mocked — live Groq
from Basit's laptop remains the real proof.
"""
import json
import os
import tempfile
import unittest
import urllib.request
from unittest import mock

from rizshah.ai.brain import error_message
from rizshah.ai.config import (AIConfig, connection_error_text,
                               diagnostic_line)
from rizshah.ai.providers import (USER_AGENT, LLMHTTPError,
                                  OpenAICompatibleProvider,
                                  ProviderUnavailable,
                                  _default_http_post,
                                  sanitize_error_body)
from rizshah.app import Rizshah
from rizshah.client.chat_format import mode_content

KEY = "gsk_fakefakefakefake1234"


def groq_provider(post):
    return OpenAICompatibleProvider(
        model="openai/gpt-oss-120b",
        base_url="https://api.groq.com/openai/v1",
        api_key=KEY, http_post=post, name="groq",
        label="Groq (FREE — recommended)")


def failing_post(status, body=""):
    def post(url, payload, headers, timeout=30.0):
        raise LLMHTTPError(status, body)
    return post


class HeaderTests(unittest.TestCase):
    def test_default_post_sends_rizshah_user_agent_and_accept(self):
        captured = {}

        class FakeResponse:
            def read(self):
                return json.dumps({"ok": True}).encode()

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(request, timeout=None):
            captured["headers"] = dict(request.header_items())
            return FakeResponse()

        with mock.patch.object(urllib.request, "urlopen",
                               fake_urlopen):
            _default_http_post(
                "https://api.groq.com/openai/v1/chat/completions",
                {"model": "m", "messages": []},
                {"Authorization": f"Bearer {KEY}"})
        headers = {k.lower(): v for k, v in
                   captured["headers"].items()}
        self.assertEqual(headers["user-agent"], USER_AGENT)
        from rizshah import __version__
        self.assertIn(f"RIZSHAH/{__version__}",
                      headers["user-agent"])
        self.assertNotIn("python-urllib",
                         headers["user-agent"].lower())
        self.assertEqual(headers["accept"], "application/json")
        self.assertEqual(headers["authorization"],
                         f"Bearer {KEY}")


class StatusDistinctionTests(unittest.TestCase):
    def test_403_is_blocked_not_unauthorized(self):
        provider = groq_provider(failing_post(
            403, "<html><title>Attention Required!</title>"
                 "Error 1010</html>"))
        with self.assertRaises(ProviderUnavailable) as ctx:
            provider.chat_llm([{"role": "user", "content": "hi"}],
                              system="s")
        exc = ctx.exception
        self.assertEqual(exc.kind, "blocked")
        self.assertEqual(exc.status, 403)
        self.assertIn("1010", exc.detail)
        self.assertNotIn("<html>", exc.detail)

    def test_401_stays_unauthorized(self):
        provider = groq_provider(failing_post(
            401, '{"error":{"message":"Invalid API Key"}}'))
        result = provider.test_connection()
        self.assertFalse(result["ok"])
        self.assertEqual(result["kind"], "unauthorized")
        self.assertEqual(result["status"], 401)
        self.assertIn("Invalid API Key", result["detail"])

    def test_test_connection_403_diagnostic_line(self):
        provider = groq_provider(failing_post(403, "Error 1010"))
        result = provider.test_connection()
        self.assertEqual(result["kind"], "blocked")
        diag = result["diagnostic"]
        self.assertIn("provider=groq", diag)
        self.assertIn("model=openai/gpt-oss-120b", diag)
        self.assertIn("http_status=403", diag)
        self.assertIn("kind=blocked", diag)
        self.assertIn("1010", diag)
        self.assertIn("gsk_••••1234", diag)
        self.assertNotIn(KEY, diag)

    def test_messages_never_hardcode_unreceived_status(self):
        for text in (
                connection_error_text("groq", "unauthorized"),
                connection_error_text("groq", "blocked"),
                error_message("unauthorized", "english", "Groq"),
                error_message("blocked", "roman_urdu", "Groq")):
            self.assertNotIn("401", text)
            self.assertNotIn("403", text)

    def test_blocked_message_says_key_may_be_fine(self):
        text = connection_error_text("groq", "blocked", status=403,
                                     detail="Error 1010")
        self.assertIn("HTTP 403", text)
        self.assertIn("1010", text)
        self.assertIn("key ka masla NAHI", text)
        self.assertIn("Copy diagnostic", text)
        self.assertNotIn("nayi key banao", text)
        ru = error_message("blocked", "roman_urdu", "Groq",
                           status=403, detail="Error 1010")
        self.assertIn("HTTP 403", ru)
        self.assertIn("key ka masla nahi", ru)

    def test_unauthorized_message_uses_actual_status_and_detail(self):
        text = connection_error_text(
            "groq", "unauthorized", status=401,
            detail="Invalid API Key")
        self.assertIn("HTTP 401", text)
        self.assertIn("Invalid API Key", text)
        self.assertIn("nayi key banao", text)


class SanitizeTests(unittest.TestCase):
    def test_strips_keys_tokens_html_and_caps(self):
        body = ("<html><body>Error 1010 for key " + KEY +
                " Bearer abcdefghijklmnopqrstuvwxyz "
                "gsk_anotherfake123456 " + "x" * 500 +
                "</body></html>")
        out = sanitize_error_body(body, KEY)
        self.assertNotIn(KEY, out)
        self.assertNotIn("gsk_anotherfake123456", out)
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz", out)
        self.assertNotIn("<html>", out)
        self.assertIn("1010", out)
        self.assertLessEqual(len(out), 200)

    def test_diagnostic_line_masked_and_capped(self):
        diag = diagnostic_line("groq", "m", 403, "blocked",
                               "y" * 500, "gsk_••••1234")
        self.assertIn("http_status=403", diag)
        self.assertNotIn(KEY, diag)
        self.assertLess(len(diag), 400)


class BrainStateTests(unittest.TestCase):
    def make_agent(self, tmp, post):
        env = mock.patch.dict(os.environ,
                              {"RIZSHAH_CONFIG_DIR": tmp})
        env.start()
        self.addCleanup(env.stop)
        agent = Rizshah()
        agent.apply_ai_config(AIConfig(provider="groq",
                                       api_key=KEY))
        self._post = post
        return agent

    def test_403_test_marks_blocked_not_key_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = self.make_agent(
                tmp, failing_post(403, "Error 1010"))
            def factory(config, http_post=None):
                return groq_provider(self._post)
            with mock.patch("rizshah.app.provider_from_config",
                            factory):
                result = agent.test_ai_connection(
                    AIConfig(provider="groq", api_key=KEY))
            self.assertEqual(result["kind"], "blocked")
            status = agent.ai_status()
            self.assertEqual(status["brain_state"], "blocked")
            self.assertFalse(status["brain_connected"])
            self.assertEqual(status["last_test_status"], 403)
            core = mode_content("CORE", {"version": "0.13.2",
                                         "ai_status": status})
            self.assertIn("HTTP 403", core)
            self.assertIn("key ka masla nahi lagta", core)
            self.assertNotIn("401", core)


if __name__ == "__main__":
    unittest.main()
