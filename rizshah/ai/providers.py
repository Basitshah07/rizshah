"""AI provider abstraction. Free-first, no key required to start.

- OfflineRuleProvider: works today, honestly limited.
- OllamaProvider: local model via HTTP (mocked in tests; needs Ollama
  running on Basit's laptop to verify live).
- OpenAICompatibleProvider: any OpenAI-compatible API; key ONLY from
  environment, never hardcoded, never stored in memory.

The system prompt enforces language mirroring: Roman Urdu stays Roman
Urdu (including voice), English stays English, never Devanagari.
"""
from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass

from ..core.language import ENGLISH, ROMAN_URDU, detect_language, reply_language


class ProviderUnavailable(RuntimeError):
    pass


@dataclass
class AIResponse:
    text: str
    provider: str
    language: str


def system_prompt(language: str) -> str:
    lang = reply_language(language)
    rule = (
        "The user is speaking Roman Urdu. Reply ONLY in Roman Urdu "
        "(Urdu written in Latin letters), exactly like the user. Never "
        "switch to English, never use Devanagari or Urdu script."
        if lang == ROMAN_URDU else
        "The user is speaking English. Reply in English.")
    return (
        "You are RIZSHAH, Basit Shah's personal desktop AI agent. "
        "Be honest, never claim an action happened unless a tool verified "
        "it, and ask for approval before risky actions. " + rule)


def _default_http_post(url: str, payload: dict, headers: dict,
                       timeout: float = 30.0) -> dict:
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


class OfflineRuleProvider:
    """No-key provider: greetings/help/capabilities + honest limits."""
    name = "offline-rules"

    def chat(self, messages: list[dict], language: str | None = None) -> AIResponse:
        user_text = ""
        for msg in reversed(messages):
            if msg.get("role") == "user":
                user_text = msg.get("content", "")
                break
        lang = reply_language(language or detect_language(user_text))
        t = user_text.lower()
        if any(w in t for w in ("assalamualaikum", "salam", "hello", "hi ")):
            text = ("Walaikum assalam Basit. Main RIZSHAH hoon, hazir hoon. "
                    "Batao kya karna hai?"
                    if lang == ROMAN_URDU else
                    "Hello Basit, RIZSHAH here and ready. What shall we do?")
        elif any(w in t for w in ("kya kar sakte", "kya kar sakty",
                                  "what can you do", "help", "madad")):
            text = ("Main abhi ye kar sakta hoon: application kholna, files "
                    "dhoondna, folder banana approval ke saath, downloads "
                    "organize ka preview, system info, reminder aur "
                    "screenshot approval ke saath. Bara AI model lagne par "
                    "main aur zyada samajhdar ho jaunga."
                    if lang == ROMAN_URDU else
                    "Right now I can open applications, search files, "
                    "create folders with approval, preview organizing "
                    "Downloads, read system info, save reminders and take "
                    "screenshots with approval. A larger AI model will "
                    "make me smarter.")
        elif any(w in t for w in ("shukriya", "thank")):
            text = ("Koi baat nahi Basit, ye mera kaam hai."
                    if lang == ROMAN_URDU else
                    "Any time, Basit. That is what I am here for.")
        else:
            text = ("Basit, is sawal ka jawab dene ke liye mujhe AI model "
                    "chahiye jo abhi connect nahi hai. Main jhoota jawab "
                    "nahi dunga. Filhal mujhe koi kaam bolo, jaise "
                    "'Chrome kholo' ya 'downloads organize karo'."
                    if lang == ROMAN_URDU else
                    "Basit, answering that needs an AI model that is not "
                    "connected yet, and I will not fake an answer. For now "
                    "give me a task, like 'open Chrome' or 'organize my "
                    "downloads'.")
        return AIResponse(text=text, provider=self.name, language=lang)


class OllamaProvider:
    name = "ollama"

    def __init__(self, model: str = "llama3.1",
                 base_url: str = "http://127.0.0.1:11434",
                 http_post=None):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._http_post = http_post or _default_http_post

    def chat(self, messages: list[dict], language: str | None = None) -> AIResponse:
        user_text = next((m.get("content", "") for m in reversed(messages)
                          if m.get("role") == "user"), "")
        lang = reply_language(language or detect_language(user_text))
        payload = {"model": self.model, "stream": False,
                   "messages": [{"role": "system",
                                 "content": system_prompt(lang)}] + messages}
        try:
            data = self._http_post(f"{self.base_url}/api/chat", payload, {})
        except Exception as exc:
            raise ProviderUnavailable(
                f"Ollama is not reachable at {self.base_url} ({exc}). "
                "Is Ollama running on this machine?") from exc
        text = ((data.get("message") or {}).get("content") or "").strip()
        if not text:
            raise ProviderUnavailable("Ollama returned an empty response.")
        return AIResponse(text=text, provider=self.name, language=lang)


class OpenAICompatibleProvider:
    name = "openai-compatible"

    def __init__(self, model: str = "gpt-4o-mini",
                 base_url: str = "https://api.openai.com/v1",
                 api_key: str | None = None, http_post=None):
        self.model = model
        self.base_url = base_url.rstrip("/")
        # Key only from environment unless a test injects a fake one.
        self._api_key = api_key if api_key is not None else \
            os.environ.get("RIZSHAH_AI_API_KEY") or \
            os.environ.get("OPENAI_API_KEY")
        self._http_post = http_post or _default_http_post

    @property
    def configured(self) -> bool:
        return bool(self._api_key)

    def chat(self, messages: list[dict], language: str | None = None) -> AIResponse:
        if not self.configured:
            raise ProviderUnavailable(
                "No AI API key configured. Set RIZSHAH_AI_API_KEY in the "
                "environment, or use the free offline/Ollama provider. "
                "RIZSHAH works without a key for tool commands.")
        user_text = next((m.get("content", "") for m in reversed(messages)
                          if m.get("role") == "user"), "")
        lang = reply_language(language or detect_language(user_text))
        payload = {"model": self.model,
                   "messages": [{"role": "system",
                                 "content": system_prompt(lang)}] + messages}
        try:
            data = self._http_post(
                f"{self.base_url}/chat/completions", payload,
                {"Authorization": f"Bearer {self._api_key}"})
        except Exception as exc:
            raise ProviderUnavailable(
                f"AI provider request failed ({exc}).") from exc
        try:
            text = data["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, TypeError, AttributeError) as exc:
            raise ProviderUnavailable(
                "AI provider returned an unexpected response shape.") from exc
        if not text:
            raise ProviderUnavailable("AI provider returned an empty response.")
        return AIResponse(text=text, provider=self.name, language=lang)


def provider_from_env(http_post=None):
    """Free-first selection: offline unless Basit configures otherwise."""
    choice = (os.environ.get("RIZSHAH_AI_PROVIDER") or "offline").lower()
    if choice == "ollama":
        return OllamaProvider(
            model=os.environ.get("RIZSHAH_OLLAMA_MODEL", "llama3.1"),
            base_url=os.environ.get("RIZSHAH_OLLAMA_URL",
                                    "http://127.0.0.1:11434"),
            http_post=http_post)
    if choice in ("openai", "openai-compatible"):
        return OpenAICompatibleProvider(
            model=os.environ.get("RIZSHAH_AI_MODEL", "gpt-4o-mini"),
            base_url=os.environ.get("RIZSHAH_AI_BASE_URL",
                                    "https://api.openai.com/v1"),
            http_post=http_post)
    return OfflineRuleProvider()


def chat_with_fallback(provider, messages, language=None) -> AIResponse:
    """Configured provider first; honest offline fallback, never fake."""
    try:
        return provider.chat(messages, language=language)
    except ProviderUnavailable:
        if isinstance(provider, OfflineRuleProvider):
            raise
        return OfflineRuleProvider().chat(messages, language=language)
