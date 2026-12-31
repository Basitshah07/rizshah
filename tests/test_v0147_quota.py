"""v0.14.7 daily quota budget (monitor P1, 2026-12-31)."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from rizshah.ai.config import AIConfig, connection_error_text
from rizshah.ai.providers import (OfflineRuleProvider,
                                  OpenAICompatibleProvider,
                                  ProviderUnavailable,
                                  provider_from_config)
from rizshah.ai.quota import DailyQuotaLedger, karachi_today


def ok_post(url, payload, headers):
    return {"choices": [{"message": {"content": "OK"}}]}


class QuotaLedgerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "quota.json"

    def tearDown(self):
        self.tmp.cleanup()

    def ledger(self, budget=10, clock=None, provider="groq"):
        return DailyQuotaLedger(provider=provider, path=self.path,
                                budget=budget, clock=clock)

    def test_karachi_date_not_utc(self):
        # 2026-12-31 20:30 UTC = 2027-01-01 01:30 Karachi.
        now = datetime(2026, 12, 31, 20, 30, tzinfo=timezone.utc)
        self.assertEqual(karachi_today(now), "2027-01-01")

    def test_rollover_resets_counts(self):
        day = [datetime(2026, 12, 31, 10, 0, tzinfo=timezone.utc)]
        led = self.ledger(clock=lambda: day[0])
        self.assertTrue(led.reserve("brain").allowed)
        self.assertEqual(led.status()["used"], 1)
        day[0] = datetime(2027, 1, 1, 10, 0, tzinfo=timezone.utc)
        self.assertEqual(led.status()["used"], 0)

    def test_persistence_across_instances_and_categories(self):
        self.ledger().reserve("brain")
        self.ledger().reserve("whisper")
        st = self.ledger().status()
        self.assertEqual(st["used"], 2)
        self.assertEqual(st["categories"]["brain"], 1)
        self.assertEqual(st["categories"]["whisper"], 1)
        # No key material in the ledger file.
        self.assertNotIn("api_key", self.path.read_text())

    def test_reserve_refuses_nonessential_first(self):
        led = self.ledger(budget=10)  # reserve from 7
        for _ in range(7):
            self.assertTrue(led.reserve("brain").allowed)
        refused = led.reserve("vision", essential=False)
        self.assertFalse(refused.allowed)
        self.assertIn("meri apni limit", refused.message)
        # Refused call not counted; essential still allowed.
        self.assertEqual(led.status()["used"], 7)
        self.assertTrue(led.reserve("brain").allowed)
        self.assertEqual(led.status()["level"], "reserve")

    def test_hard_cap_refuses_essential_with_honest_text(self):
        led = self.ledger(budget=3)
        for _ in range(3):
            led.reserve("whisper")
        refused = led.reserve("brain")
        self.assertFalse(refused.allowed)
        self.assertIn("Groq ka faisla nahi", refused.message)
        self.assertIn("Local commands", refused.message)
        self.assertEqual(led.status()["level"], "exhausted")
        self.assertEqual(led.status()["used"], 3)

    def test_corrupt_ledger_fails_open_honestly(self):
        self.path.write_text("{not json", encoding="utf-8")
        led = self.ledger()
        self.assertTrue(led.reserve("brain").allowed)
        st = led.status()
        self.assertTrue(st["corrupt_recovered"])
        self.assertIn("kharab", st["line"])
        self.assertEqual(st["used"], 1)

    def test_per_provider_counts_separate(self):
        self.ledger(provider="groq").reserve("brain")
        self.assertEqual(
            self.ledger(provider="grok").status()["used"], 0)
        self.assertEqual(
            self.ledger(provider="groq").status()["used"], 1)


class QuotaProviderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "quota.json"

    def tearDown(self):
        self.tmp.cleanup()

    def provider(self, budget=10, post=ok_post):
        quota = DailyQuotaLedger(provider="groq", path=self.path,
                                 budget=budget)
        return OpenAICompatibleProvider(
            model="m", base_url="https://api.groq.com/openai/v1",
            api_key="gsk_fake", http_post=post, name="groq",
            quota=quota)

    def test_brain_and_test_categories_counted_once_each(self):
        p = self.provider()
        p.chat_llm([{"role": "user", "content": "hi"}], system="S")
        self.assertTrue(p.test_connection()["ok"])
        cats = p.quota_status()["categories"]
        self.assertEqual(cats["brain"], 1)
        self.assertEqual(cats["test"], 1)

    def test_exhausted_budget_blocks_before_http(self):
        calls = []

        def counting(url, payload, headers):
            calls.append(1)
            return ok_post(url, payload, headers)

        p = self.provider(budget=1, post=counting)
        p.chat_llm([], system="S")
        with self.assertRaises(ProviderUnavailable) as ctx:
            p.chat_llm([], system="S")
        self.assertEqual(ctx.exception.kind, "quota_budget")
        self.assertEqual(len(calls), 1)  # second never sent

    def test_whisper_counted_and_refused_at_cap(self):
        p = self.provider(budget=1)
        p._http_post_multipart = lambda *a, **k: {"text": "salam"}
        self.assertEqual(p.transcribe_audio(b"wav"), "salam")
        with self.assertRaises(ProviderUnavailable) as ctx:
            p.transcribe_audio(b"wav")
        self.assertEqual(ctx.exception.kind, "quota_budget")

    def test_no_quota_provider_uncapped_offline_untouched(self):
        p = OpenAICompatibleProvider(
            model="m", api_key="gsk_fake", http_post=ok_post)
        self.assertIsNone(p.quota_status())
        self.assertTrue(p.quota_allows(essential=False))
        p.chat_llm([], system="S")  # no ledger, no crash
        self.assertFalse(hasattr(OfflineRuleProvider(),
                                 "quota_status"))

    def test_provider_from_config_free_gets_quota_paid_does_not(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ,
                             {"RIZSHAH_CONFIG_DIR": self.tmp.name}):
            groq = provider_from_config(
                AIConfig(provider="groq", api_key="gsk_fake"),
                http_post=ok_post)
            grok = provider_from_config(
                AIConfig(provider="grok", api_key="xai-fake"),
                http_post=ok_post)
        self.assertIsNotNone(groq.quota_status())
        self.assertIsNone(grok.quota_status())

    def test_connection_error_text_quota_budget(self):
        text = connection_error_text("groq", "quota_budget")
        self.assertIn("apna AI budget", text)
        self.assertIn("Groq ka faisla nahi", text)


if __name__ == "__main__":
    unittest.main()
