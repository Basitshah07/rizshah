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
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from ..core.language import ENGLISH, ROMAN_URDU, detect_language, reply_language


class ProviderUnavailable(RuntimeError):
    """kind: no_key | unauthorized (401, key genuinely rejected) |
    blocked (403, request blocked before/at provider — Cloudflare /
    region, key may be fine) | rate_limited | offline |
    bad_response | provider_error — mapped to honest UI messages.
    status/detail carry the ACTUAL HTTP status and a sanitized
    snippet of the provider error body, never a guessed number."""

    def __init__(self, message, kind="provider_error", status=None,
                 detail=""):
        super().__init__(message)
        self.kind = kind
        self.status = status
        self.detail = detail


# v0.13.2: urllib's default "Python-urllib/x.y" User-Agent is
# commonly blocked by Cloudflare in front of api.groq.com (403,
# error 1010) even with a perfectly valid key. Identify honestly
# as RIZSHAH instead.
USER_AGENT = ("RIZSHAH/0.13.2 (Windows; "
              "+https://github.com/Basitshah07/rizshah)")


def sanitize_error_body(body: str, api_key: str | None = None,
                        cap: int = 200) -> str:
    """Short, safe snippet of a provider error body for display /
    screenshot diagnostics: strip anything key-like, collapse
    whitespace (Cloudflare HTML pages become one line), cap length."""
    text = body or ""
    if api_key:
        text = text.replace(api_key, "[key hidden]")
    text = re.sub(r"(?i)bearer\s+\S+", "Bearer [hidden]", text)
    text = re.sub(r"\b(?:gsk_|xai-|sk-)[A-Za-z0-9_\-]{6,}",
                  "[key hidden]", text)
    text = re.sub(r"\b[A-Za-z0-9_\-]{40,}\b", "[token hidden]", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:cap]


class LLMHTTPError(RuntimeError):
    def __init__(self, status, body=""):
        super().__init__(f"HTTP {status}")
        self.status = status
        self.body = (body or "")[:300]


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
        headers={"Content-Type": "application/json",
                 "User-Agent": USER_AGENT,
                 "Accept": "application/json", **headers},
        method="POST")
    try:
        with urllib.request.urlopen(request,
                                    timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Body may explain the error; it never contains our key.
        try:
            body = exc.read().decode("utf-8", "replace")
        except Exception:
            body = ""
        raise LLMHTTPError(exc.code, body) from exc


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
    label = "AI provider"

    def __init__(self, model: str = "gpt-4o-mini",
                 base_url: str = "https://api.openai.com/v1",
                 api_key: str | None = None, http_post=None,
                 name: str | None = None, label: str | None = None):
        if name:
            self.name = name
        if label:
            self.label = label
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

    def _complete(self, messages: list[dict]) -> str:
        """One chat-completions call; raises ProviderUnavailable with
        an exact kind. The key is only ever in the Authorization
        header — never in messages, logs or error text."""
        if not self.configured:
            raise ProviderUnavailable("No AI API key configured.",
                                      kind="no_key")
        payload = {"model": self.model, "messages": messages}
        try:
            data = self._http_post(
                f"{self.base_url}/chat/completions", payload,
                {"Authorization": f"Bearer {self._api_key}"})
        except LLMHTTPError as exc:
            # 401 = key genuinely rejected. 403 = request blocked
            # (Cloudflare/region) — the key may be perfectly fine;
            # never report it as a bad key (v0.13.2).
            kind = {401: "unauthorized", 403: "blocked",
                    429: "rate_limited"}.get(exc.status,
                                             "provider_error")
            detail = sanitize_error_body(exc.body, self._api_key)
            raise ProviderUnavailable(
                f"{self.label} HTTP {exc.status}.", kind=kind,
                status=exc.status, detail=detail) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ProviderUnavailable(
                f"Cannot reach {self.label} ({exc}).",
                kind="offline") from exc
        except ProviderUnavailable:
            raise
        except Exception as exc:
            # Mocked transports / unexpected failures: if the message
            # carries an HTTP status, map it; else provider_error.
            text = str(exc)
            for code, kind in ((401, "unauthorized"),
                               (403, "blocked"),
                               (429, "rate_limited")):
                if str(code) in text:
                    raise ProviderUnavailable(
                        text, kind=kind, status=code,
                        detail=sanitize_error_body(text,
                                                   self._api_key)
                    ) from exc
            raise ProviderUnavailable(
                f"{self.label} request failed ({exc}).",
                kind="provider_error") from exc
        try:
            text = data["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, TypeError, AttributeError) as exc:
            raise ProviderUnavailable(
                f"{self.label} returned an unexpected response shape.",
                kind="bad_response") from exc
        if not text:
            raise ProviderUnavailable(
                f"{self.label} returned an empty response.",
                kind="bad_response")
        return text

    def chat(self, messages: list[dict], language: str | None = None) -> AIResponse:
        user_text = next((m.get("content", "") for m in reversed(messages)
                          if m.get("role") == "user"), "")
        lang = reply_language(language or detect_language(user_text))
        text = self._complete(
            [{"role": "system", "content": system_prompt(lang)}]
            + messages)
        return AIResponse(text=text, provider=self.name, language=lang)

    def chat_llm(self, messages: list[dict], system: str) -> str:
        """Brain entry point: caller supplies the full system prompt
        (language rule + tool schema). Returns raw model text."""
        return self._complete(
            [{"role": "system", "content": system}] + list(messages))

    def test_connection(self) -> dict:
        """Honest connectivity check for the Settings dialog."""
        try:
            reply = self._complete(
                [{"role": "user", "content": "Reply with: OK"}])
        except ProviderUnavailable as exc:
            from .config import diagnostic_line, mask_key
            return {"ok": False, "kind": exc.kind,
                    "error": str(exc), "provider": self.name,
                    "model": self.model, "status": exc.status,
                    "detail": exc.detail,
                    "diagnostic": diagnostic_line(
                        self.name, self.model, exc.status, exc.kind,
                        exc.detail, mask_key(self._api_key or ""))}
        return {"ok": True, "kind": "ok", "reply": reply[:80],
                "provider": self.name, "model": self.model}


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


def provider_from_config(config=None, http_post=None):
    """Config file (Basit's laptop) wins; Groq free is the default
    provider there. No key -> honest offline provider."""
    from .config import PROVIDERS, load_config
    config = config if config is not None else load_config()
    if config.configured:
        return OpenAICompatibleProvider(
            model=config.model, base_url=config.base_url,
            api_key=config.api_key, http_post=http_post,
            name=config.provider,
            label=PROVIDERS[config.provider]["label"])
    return OfflineRuleProvider()


def chat_with_fallback(provider, messages, language=None) -> AIResponse:
    """Configured provider first; honest offline fallback, never fake."""
    try:
        return provider.chat(messages, language=language)
    except ProviderUnavailable:
        if isinstance(provider, OfflineRuleProvider):
            raise
        return OfflineRuleProvider().chat(messages, language=language)
