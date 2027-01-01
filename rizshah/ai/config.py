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
import re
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
        # Dec 2026: only FREE Groq vision model (preview — may
        # retire, hence editable in Settings). Llama 4 Scout gone.
        "default_vision_model": "qwen/qwen3.8-27b",
        "key_url": "https://console.groq.com/keys",
        "key_prefix": "gsk_",
        "paid": False,
    },
    "grok": {
        "label": "Grok by xAI (paid credits)",
        "base_url": "https://api.x.ai/v1",
        "default_model": "grok-4.3",
        "default_vision_model": "grok-4.3",
        "key_url": "https://console.x.ai",
        "key_prefix": "xai-",
        "paid": True,
    },
}
DEFAULT_PROVIDER = "groq"


def clean_api_key(key: str) -> str:
    """Paste hygiene (v0.13.1): a key copied from a browser often
    carries leading/trailing spaces, a trailing newline, or even a
    line-wrap in the middle — all of which make a VALID key look
    rejected (401). Real keys never contain whitespace, so remove
    ALL of it, plus one pair of surrounding quotes if pasted with
    them."""
    cleaned = re.sub(r"\s+", "", key or "")
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] \
            and cleaned[0] in "\"'`":
        cleaned = cleaned[1:-1]
    return cleaned


def validate_key(provider: str, key: str) -> tuple[bool, str, str]:
    """(ok, cleaned_key, bilingual_error). Wrong-prefix keys are
    refused BEFORE saving — almost always a wrong or incomplete
    copy, and saving one only produces a confusing 401 later."""
    cleaned = clean_api_key(key)
    info = PROVIDERS.get(provider) or PROVIDERS[DEFAULT_PROVIDER]
    prefix = info["key_prefix"]
    if not cleaned:
        return False, cleaned, (
            "Key khaali hai — pehle key paste karo, phir Save/Test "
            "dabao. (English: the key field is empty.)")
    if not cleaned.startswith(prefix):
        return False, cleaned, (
            f"Ye key {info['label']} ki nahi lagti — sahi key "
            f"'{prefix}' se shuru hoti hai, ye wali nahi hoti. "
            "Lagta hai ghalat ya adhoori key copy ho gayi hai, is "
            "liye save nahi ki. "
            f"{info['key_url'].removeprefix('https://')} se nayi "
            "key banao, poori copy karo aur dobara paste karo. "
            f"(English: this does not look like a {info['label']} "
            f"key — real ones start with '{prefix}'. It was NOT "
            "saved; create a fresh key, copy it fully and paste "
            "again.)")
    return True, cleaned, ""


def diagnostic_line(provider: str, model: str, status, kind: str,
                    detail: str = "", masked_key: str = "") -> str:
    """One plain-text line Basit can copy/paste to Muse with the
    REAL reason (actual status + sanitized provider body snippet).
    Masked key only — never the real key."""
    info = PROVIDERS.get(provider) or PROVIDERS[DEFAULT_PROVIDER]
    parts = [f"RIZSHAH diagnostic: provider={provider} "
             f"({info['label']})", f"model={model}",
             f"http_status={status if status is not None else 'none'}",
             f"kind={kind}", f"key={masked_key or '(masked)'}"]
    if detail:
        parts.append(f"provider_said={detail[:200]}")
    return " | ".join(parts)


def connection_error_text(provider: str, kind: str,
                          error: str = "", status=None,
                          detail: str = "") -> str:
    """Exact bilingual failure + fix for Settings test/save. Never
    claims a connection that a live test did not prove, and never
    prints a status number that was not actually received
    (v0.13.2: a Cloudflare 403 was being shown as "401")."""
    info = PROVIDERS.get(provider) or PROVIDERS[DEFAULT_PROVIDER]
    label = info["label"]
    site = info["key_url"].removeprefix("https://")
    code = f" (HTTP {status})" if status is not None else ""
    said = f" Provider ne kaha: {detail[:200]}" if detail else ""
    if kind == "unauthorized":
        return (
            f"✗ {label} ne key reject kar di{code} — brain CONNECT "
            "NAHI hua. Key ghalat, adhoori ya expire ho gayi lagti "
            f"hai.{said} Theek karne ke steps: 1) {site} kholo, "
            "2) nayi key banao (Create API Key), 3) poori key copy "
            "karo — shuru se aakhir tak, 4) yahan purani key mita "
            "kar nayi paste karo, 5) Save dabao, main khud test "
            "karke bataunga. (English: key rejected"
            f"{code} — create a fresh key, copy it fully, paste "
            "it here and Save.)")
    if kind == "blocked":
        return (
            f"✗ {label} tak request pohanchne se pehle rok di gayi"
            f"{code} — ye key ka masla NAHI lagta, aksar provider "
            "ke samne laga Cloudflare/region check aisi request "
            f"rok deta hai.{said} Brain CONNECT NAHI hua. Key "
            "dobara banane ki zaroorat nahi — pehle internet/VPN "
            "check karke Test Connection dobara dabao; masla "
            "rahe to neeche 'Copy diagnostic' dabaa kar woh line "
            "Muse ko bhej do, asal wajah usi mein hogi. "
            f"(English: request blocked{code} before/at the "
            "provider — likely Cloudflare/region, your key may be "
            "fine. Copy the diagnostic line and send it to "
            "Muse.)")
    if kind == "rate_limited":
        return (
            f"✗ {label} ki limit is waqt full hai{code} — key "
            "theek ho sakti hai lekin abhi test pass nahi hua, "
            "is liye brain ko connected nahi keh sakta. Thodi "
            "dair baad Test Connection dobara dabao. (English: "
            f"rate limited{code} — wait a bit and test again.)")
    if kind == "quota_budget":
        return (
            "✗ Aaj ka RIZSHAH ka apna AI budget khatam ho gaya "
            "hai, is liye test call bhi rok di hai taake asal "
            "commands ke liye quota bache. Ye Groq ka faisla "
            "nahi hai; kal (Pakistan time) reset hoga. "
            "(English: RIZSHAH's own daily budget is used up; "
            "the test was not sent.)")
    if kind == "offline":
        return (
            "✗ Internet se rabta nahi ho raha, is liye test pass "
            "nahi hua aur brain ko connected nahi keh sakta. "
            "Internet check karke Test Connection dobara dabao. "
            "(English: no internet — check the connection and "
            "test again.)")
    if kind == "no_key":
        return (
            "✗ Key lagi hi nahi hai. Pehle key paste karo, phir "
            "Save/Test dabao. (English: no key entered yet.)")
    detail_text = f" Detail: {error}" if error else ""
    return (
        f"✗ Test pass nahi hua ({kind}){code} — brain CONNECT "
        f"NAHI hua.{said}{detail_text} Thodi dair baad dobara "
        "try karo; masla rahe to SETTINGS mein provider aur "
        "model ka naam check karo, ya 'Copy diagnostic' wali "
        "line Muse ko bhej do. (English: the live test did "
        "not pass, so the brain is not connected.)")


@dataclass
class AIConfig:
    provider: str = DEFAULT_PROVIDER
    model: str = ""
    vision_model: str = ""  # screen analysis (v0.14), editable
    api_key: str = ""
    # Auto barge-in (v0.14.1): speaking over RIZSHAH stops it and
    # starts listening. Default ON; Settings toggle for speakers
    # where echo may false-trigger.
    barge_in_enabled: bool = True
    # Wake-word resident process (v0.14.4): autostart default OFF
    # (Basit turns it on in Settings — nothing registers itself);
    # close-to-tray default ON so closing the HUD keeps the tray
    # process listening instead of killing the wake word.
    autostart_enabled: bool = False
    close_to_tray_enabled: bool = True
    # Wake word in tray mode (v0.14.5): ON by default — hidden
    # in tray, only "Riz"/"Rizshah" wakes RIZSHAH; HUD open
    # stays always-listening either way.
    wake_word_enabled: bool = True

    def __post_init__(self):
        if self.provider not in PROVIDERS:
            self.provider = DEFAULT_PROVIDER
        if not self.model:
            self.model = PROVIDERS[self.provider]["default_model"]
        if not self.vision_model:
            self.vision_model = PROVIDERS[self.provider][
                "default_vision_model"]
        # Paste hygiene everywhere a config is built (dialog,
        # disk load): whitespace can never be part of a real key.
        self.api_key = clean_api_key(self.api_key or "")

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
                "vision_model": self.vision_model,
                "configured": self.configured,
                "masked_key": self.masked_key(),
                "barge_in_enabled": self.barge_in_enabled,
                "autostart_enabled": self.autostart_enabled,
                "close_to_tray_enabled":
                    self.close_to_tray_enabled,
                "wake_word_enabled": self.wake_word_enabled,
                "label": PROVIDERS[self.provider]["label"]}


def mask_key(key: str) -> str:
    key = clean_api_key(key or "")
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


def database_path() -> Path:
    """Persistent SQLite database (v0.14.8, monitor P0).

    Lives beside config.json in the per-user config dir
    (%APPDATA%\\RIZSHAH\\rizshah.db on Windows) so memory,
    reminders, automations, conversations, task/approval state
    and approved folders survive Quit/restart/login. Before
    v0.14.8 the HUD built Rizshah() with no db_path, which fell
    back to ":memory:" — everything vanished on restart even
    though the library supported persistence."""
    return config_dir() / "rizshah.db"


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
                    vision_model=str(data.get("vision_model") or ""),
                    api_key=str(data.get("api_key") or ""),
                    barge_in_enabled=bool(
                        data.get("barge_in_enabled", True)),
                    autostart_enabled=bool(
                        data.get("autostart_enabled", False)),
                    close_to_tray_enabled=bool(
                        data.get("close_to_tray_enabled", True)),
                    wake_word_enabled=bool(
                        data.get("wake_word_enabled", True)))


def save_config(config: AIConfig, path: Path | None = None) -> Path:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"provider": config.provider, "model": config.model,
               "vision_model": config.vision_model,
               "api_key": config.api_key,
               "barge_in_enabled": config.barge_in_enabled,
               "autostart_enabled": config.autostart_enabled,
               "close_to_tray_enabled":
                   config.close_to_tray_enabled,
               "wake_word_enabled": config.wake_word_enabled}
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
