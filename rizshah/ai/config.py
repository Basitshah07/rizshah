"""Local AI provider configuration (v0.13).

Basit's choice (2026-12-22): "Groq free wala lagao, paisay nahi
laganay" — Groq's free plan is the DEFAULT; xAI Grok (paid, prepaid
credits, no free tier) stays as an optional alternative.

The API key lives ONLY in a config file on Basit's own laptop
(%APPDATA%\\RIZSHAH\\config.json on Windows, ~/.rizshah/config.json
elsewhere). It is never committed to the repo, never logged, and only
ever shown masked in the UI.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

# Checked 2026-12-22: Groq free plan = no card, ~100 requests/day,
# OpenAI-compatible. xAI Grok = prepaid credits only, no free tier.
PROVIDERS = {
    "groq": {
        "label": "Groq (FREE — recommended)",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "openai/gpt-oss-120b",
        "key_url": "https://console.groq.com/keys",
        "paid": False,
    },
    "grok": {
        "label": "Grok by xAI (paid credits)",
        "base_url": "https://api.x.ai/v1",
        "default_model": "grok-4.3",
        "key_url": "https://console.x.ai",
        "paid": True,
    },
}
DEFAULT_PROVIDER = "groq"


@dataclass
class AIConfig:
    provider: str = DEFAULT_PROVIDER
    model: str = ""
    api_key: str = ""

    def __post_init__(self):
        if self.provider not in PROVIDERS:
            self.provider = DEFAULT_PROVIDER
        if not self.model:
            self.model = PROVIDERS[self.provider]["default_model"]
        self.api_key = (self.api_key or "").strip()

    @property
    def base_url(self) -> str:
        return PROVIDERS[self.provider]["base_url"]

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def masked_key(self) -> str:
        return mask_key(self.api_key)

    def public_dict(self) -> dict:
        """Safe for UI/logs: never contains the real key."""
        return {"provider": self.provider, "model": self.model,
                "configured": self.configured,
                "masked_key": self.masked_key(),
                "label": PROVIDERS[self.provider]["label"]}


def mask_key(key: str) -> str:
    key = (key or "").strip()
    if not key:
        return "(no key)"
    if len(key) <= 8:
        return "•" * len(key)
    return f"{key[:4]}••••{key[-4:]}"


def config_dir() -> Path:
    override = os.environ.get("RIZSHAH_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "RIZSHAH"
    return Path.home() / ".rizshah"


def config_path() -> Path:
    return config_dir() / "config.json"


def load_config(path: Path | None = None) -> AIConfig:
    path = path or config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return AIConfig()
    if not isinstance(data, dict):
        return AIConfig()
    return AIConfig(provider=str(data.get("provider") or DEFAULT_PROVIDER),
                    model=str(data.get("model") or ""),
                    api_key=str(data.get("api_key") or ""))


def save_config(config: AIConfig, path: Path | None = None) -> Path:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"provider": config.provider, "model": config.model,
               "api_key": config.api_key}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)  # owner-only where the OS supports it
    except OSError:
        pass
    tmp.replace(path)
    return path


def setup_hint_text() -> str:
    """First-run guidance, Roman Urdu + English, exact steps."""
    return (
        "Basit, abhi mera AI brain connect nahi hai, is liye main sirf "
        "pehle se sikhaye hue commands samajhta hoon. Har baat samajhne "
        "ke liye FREE Groq key lagao — paisay bilkul nahi lagengay, "
        "card bhi nahi chahiye:\n"
        "1) Browser mein console.groq.com/keys kholo aur free account "
        "banao (Google se sign in ho jata hai).\n"
        "2) 'Create API Key' dabao aur key copy karo.\n"
        "3) RIZSHAH mein upar SETTINGS button dabao, key paste karo, "
        "Test Connection, phir Save.\n"
        "Key sirf tumhare laptop par save hogi, kahin upload nahi "
        "hogi. Us ke baad Roman Urdu mein jo marzi bolo — main samajh "
        "kar Roman Urdu mein hi jawab dunga.\n"
        "(English: add a free Groq API key in SETTINGS so I can "
        "understand anything, not just prebuilt commands. Grok by xAI "
        "is also available in Settings, but it needs paid credits.)")
