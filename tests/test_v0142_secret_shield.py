"""v0.14.2 secret shield: a pasted key/password never reaches the
LLM, a tool, or stored history.

Regression: memory redaction covered sk-/ghp_ but NOT gsk_ (Basit's
own Groq key format), conversation titles and task descriptions were
stored unredacted, and handle() sent chat history to the LLM — so a
key pasted in chat would have persisted and been sent as context.
All secrets here are fake, built dynamically.
"""
import json
import tempfile
import unittest
from pathlib import Path

from rizshah.app import Rizshah
from rizshah.memory.store import (MemoryStore, SecretRefusedError,
                                  contains_secret, redact_secrets)

FAKE_GROQ = "gsk_" + "A" * 32
FAKE_XAI = "xai-" + "B" * 32
FAKE_GH = "github_pat_" + "C" * 30
FAKE_GOOGLE = "AIza" + "D" * 30
FAKE_JWT = "eyJ" + "e" * 15 + ".eyJ" + "f" * 15 + "." + "g" * 15


class ContainsSecretTests(unittest.TestCase):
    def test_token_formats_detected(self):
        for fake in (FAKE_GROQ, FAKE_XAI, FAKE_GH, FAKE_GOOGLE,
                     FAKE_JWT, "sk-" + "h" * 24, "ghp_" + "i" * 30):
            self.assertTrue(contains_secret(f"ye lo {fake}"), fake)
            self.assertNotIn(fake, redact_secrets(f"ye lo {fake}"))

    def test_labelled_english_and_roman_urdu(self):
        for text in ("my password is hunter2xyz",
                     "mera password ye hai hunter2xyz",
                     "mera password hunter2xyz hai",
                     "api key ye wali hai: abcdef123456",
                     "otp hai 482913"):
            self.assertTrue(contains_secret(text), text)
            self.assertNotIn("hunter2xyz", redact_secrets(text))

    def test_mere_mentions_are_not_secrets(self):
        for text in ("password manager kholo",
                     "mera password change karna hai",
                     "mera password kya hai",
                     "api key kahan se milegi",
                     "token budget kya hai",
                     "password bhool gaya hoon",
                     "Chrome kholo"):
            self.assertFalse(contains_secret(text), text)


class StorageRedactionTests(unittest.TestCase):
    def test_title_task_reminder_history_export_clean(self):
        store = MemoryStore(":memory:")
        cid = store.create_conversation(title=f"key {FAKE_GROQ}")
        store.add_message(cid, "user", f"meri key {FAKE_GROQ} hai")
        tid = store.create_task(f"do thing {FAKE_GROQ}", "chat")
        store.create_reminder(f"yaad dilao {FAKE_GROQ}")
        blob = json.dumps({
            "conversations": store.list_conversations(),
            "history": store.get_history(cid),
            "task": store.get_task(tid),
            "reminders": store.list_reminders(),
            "export": store.export_memory(),
        })
        self.assertNotIn(FAKE_GROQ, blob)
        self.assertIn("[REDACTED]", blob)

    def test_memory_refuses_groq_key_and_roman_urdu_password(self):
        store = MemoryStore(":memory:")
        with self.assertRaises(SecretRefusedError):
            store.save_memory(f"meri groq key {FAKE_GROQ}")
        with self.assertRaises(SecretRefusedError):
            store.save_memory("mera password ye hai hunter2xyz")


class RecordingProvider:
    name = "fake"
    label = "Fake"
    configured = True

    def __init__(self):
        self.calls = []

    def chat_llm(self, messages, system=""):
        self.calls.append(messages)
        return "Theek hai Basit."


class HandleInterceptTests(unittest.TestCase):
    def _app(self, tmp):
        provider = RecordingProvider()
        app = Rizshah(allowed_roots=[tmp], db_path=":memory:",
                      provider=provider)
        return app, provider

    def test_pasted_key_never_reaches_llm_or_storage(self):
        with tempfile.TemporaryDirectory() as tmp:
            app, provider = self._app(tmp)
            out = app.handle(f"Basit ki key ye hai {FAKE_GROQ} "
                             "lagao isay")
            self.assertEqual(out["result"]["status"],
                             "secret_refused")
            self.assertEqual(provider.calls, [])
            self.assertNotIn(FAKE_GROQ, json.dumps(out))
            history = app.store.get_history(out["conversation_id"])
            self.assertNotIn(FAKE_GROQ, json.dumps(history))
            self.assertIn("SETTINGS", out["reply"])

    def test_roman_urdu_password_intercepted_in_roman_urdu(self):
        with tempfile.TemporaryDirectory() as tmp:
            app, provider = self._app(tmp)
            out = app.handle("mera password ye hai hunter2xyz "
                             "yaad kar lo")
            self.assertEqual(out["result"]["status"],
                             "secret_refused")
            self.assertEqual(provider.calls, [])
            self.assertIn("chat mein kabhi nahi", out["reply"])

    def test_normal_password_mention_still_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            app, provider = self._app(tmp)
            out = app.handle("password manager kaise use karte hain")
            self.assertNotEqual(out["result"]["status"],
                                "secret_refused")


if __name__ == "__main__":
    unittest.main()
