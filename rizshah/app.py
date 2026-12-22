"""Application facade: language -> intent -> planner -> executor -> reply.

Language mirroring is mandatory: Roman Urdu in -> Roman Urdu reply and
Roman Urdu voice payload out; English in -> English out.
"""
from __future__ import annotations

from pathlib import Path

from .ai.brain import (PATH_ARGS, brain_system_prompt, error_message,
                       parse_tool_call, result_phrasing_prompt)
from .ai.config import (PROVIDERS, clean_api_key, load_config,
                        setup_hint_text, validate_key)
from .ai.providers import (OfflineRuleProvider, ProviderUnavailable,
                           chat_with_fallback, provider_from_config,
                           provider_from_env)
from .core.executor import Executor
from .core.intent import detect_intent
from .core.language import compose_reply, detect_language, reply_language
from .core.permissions import PermissionEngine
from .core.planner import Plan, Step, build_plan
from .core.tasks import TaskEngine
from .memory.intelligence import MemoryIntelligence
from .memory.store import MemoryStore
from .tools.local import build_registry
from .voice.tts import NullTTS, make_voice_reply


class Rizshah:
    def __init__(self, allowed_roots=None, db_path=None, provider=None,
                 tts=None, screen_service=None, ui_backend=None,
                 search_provider=None):
        self.store = MemoryStore(db_path or ":memory:")
        self.memory = MemoryIntelligence(self.store)
        if allowed_roots:
            roots = allowed_roots
        else:
            # Phase 7: persisted approved folders win over the home
            # default, so file tools stay inside what Basit approved.
            roots = self.store.approved_folders() or [Path.home()]
        self.allowed_roots = [Path(r).expanduser() for r in roots]
        self.screen_service = screen_service
        self.ui_backend = ui_backend
        self.search_provider = search_provider
        self._build_engines()
        # v0.13: saved config (Groq free default) beats env/offline.
        self.ai_config = load_config()
        self.provider = provider or (
            provider_from_config(self.ai_config)
            if self.ai_config.configured else provider_from_env())
        # v0.13.1 honesty: "connected" is earned by a live test /
        # live reply in THIS session, never by key presence alone
        # (Basit's screenshot: Save claimed connected, Groq then
        # returned 401). None = not tested yet.
        self._ai_last_test: dict | None = None
        self.tts = tts or NullTTS()

    def _build_engines(self) -> None:
        self.registry = build_registry(
            self.store, self.allowed_roots,
            screen_service=self.screen_service,
            ui_backend=self.ui_backend,
            search_provider=self.search_provider)
        self.executor = Executor(self.registry, PermissionEngine(),
                                 store=self.store)
        self.tasks = TaskEngine(self.registry, self.store)
        self.scheduler = getattr(self.registry, 'scheduler', None)

    # -- AI brain settings (v0.13, honesty fix v0.13.1) -----------------
    def _record_ai_test(self, config, result: dict) -> None:
        """Remember the last LIVE result, fingerprinted to the exact
        provider/model/key it tested (masked only — never the key),
        so a test of some other unsaved key can never make the
        saved config look connected."""
        self._ai_last_test = {
            "ok": bool(result.get("ok")),
            "kind": result.get("kind", "ok" if result.get("ok")
                               else "provider_error"),
            "provider": config.provider,
            "model": config.model,
            "masked_key": config.masked_key(),
            "status": result.get("status"),
            "detail": result.get("detail", ""),
        }

    def ai_status(self) -> dict:
        status = self.ai_config.public_dict()
        if not self.ai_config.configured:
            state = "no_key"
        else:
            last = self._ai_last_test or {}
            same = (last.get("provider") == self.ai_config.provider
                    and last.get("model") == self.ai_config.model
                    and last.get("masked_key")
                    == self.ai_config.masked_key())
            if not same:
                state = "not_tested"
            elif last.get("ok"):
                state = "connected"
            elif last.get("kind") == "unauthorized":
                state = "key_rejected"
            elif last.get("kind") == "blocked":
                state = "blocked"
            else:
                state = "test_failed"
        status["brain_state"] = state
        # True ONLY after a live test/reply succeeded for the
        # currently saved config. Key presence proves nothing.
        status["brain_connected"] = state == "connected"
        status["last_test_kind"] = (self._ai_last_test or {}).get(
            "kind", "")
        status["last_test_status"] = (self._ai_last_test or {}).get(
            "status")
        status["last_test_detail"] = (self._ai_last_test or {}).get(
            "detail", "")
        return status

    def apply_ai_config(self, config) -> dict:
        """Save locally + hot-swap provider. Key never leaves laptop.

        Refuses a wrong-prefix key (ValueError with the bilingual
        explanation) instead of saving a future 401. Saving alone
        does NOT mark the brain connected — the caller must run
        test_ai_connection and only its success earns that claim.
        """
        config.api_key = clean_api_key(config.api_key)
        if config.configured:
            ok, cleaned, error = validate_key(config.provider,
                                              config.api_key)
            if not ok:
                raise ValueError(error)
            config.api_key = cleaned
        from .ai.config import save_config
        save_config(config)
        self.ai_config = config
        self.provider = provider_from_config(config)
        self._ai_last_test = None  # new config: unproven until tested
        return self.ai_status()

    def test_ai_connection(self, config) -> dict:
        config.api_key = clean_api_key(config.api_key)
        if config.configured:
            ok, cleaned, error = validate_key(config.provider,
                                              config.api_key)
            if not ok:
                result = {"ok": False, "kind": "bad_prefix",
                          "error": error,
                          "provider": config.provider,
                          "model": config.model}
                self._record_ai_test(config, result)
                return result
            config.api_key = cleaned
        provider = provider_from_config(config)
        if isinstance(provider, OfflineRuleProvider):
            result = {"ok": False, "kind": "no_key",
                      "error": "Pehle key likho, phir test karo.",
                      "provider": config.provider,
                      "model": config.model}
            self._record_ai_test(config, result)
            return result
        result = provider.test_connection()
        self._record_ai_test(config, result)
        return result

    def set_approved_folders(self, folders) -> dict:
        """Persist approved folders and re-scope file tools to them."""
        self.store.set_approved_folders(folders)
        self.allowed_roots = [Path(f).expanduser()
                              for f in self.store.approved_folders()]
        self._build_engines()
        return {"ok": True,
                "approved_folders": [str(p) for p in self.allowed_roots]}

    # Known commands at/above this confidence run locally, instantly,
    # no API quota spent. Everything else goes to the LLM brain.
    FAST_PATH_CONFIDENCE = 0.88

    def _llm_ready(self) -> bool:
        return bool(getattr(self.provider, "configured", False)) and \
            hasattr(self.provider, "chat_llm")

    def _history(self, conversation_id: int) -> list[dict]:
        # Last ~10 turns (20 messages) of context for the brain.
        return [{"role": m["role"], "content": m["content"]}
                for m in self.store.get_history(conversation_id,
                                                limit=20)
                if m["role"] in ("user", "assistant")]

    def _normalize_tool_args(self, args: dict) -> dict:
        """LLM gives simple names ('Downloads'); resolve inside the
        approved root. Absolute paths pass through (path guard in
        the tools still enforces approved folders)."""
        root = self.allowed_roots[0]
        out = dict(args)
        for key in PATH_ARGS:
            value = out.get(key)
            if isinstance(value, str) and value.strip():
                candidate = Path(value).expanduser()
                if not candidate.is_absolute():
                    candidate = root / value.strip()
                out[key] = str(candidate)
        return out

    def _run_llm_tool(self, call: dict, text: str, language: str,
                      approved: bool, explicit_confirm: bool):
        args = self._normalize_tool_args(call["args"])
        plan = Plan("llm_tool",
                    [Step(call["tool"], args,
                          call.get("say") or f"Run {call['tool']}")],
                    f"LLM-proposed tool: {call['tool']}")
        task_id = self.tasks.create_task(plan, description=text,
                                         language=language)
        report = self.tasks.run_task(
            task_id, approved=approved,
            explicit_confirm=explicit_confirm)
        result = {"status": report["status"],
                  "summary": report["summary"],
                  "steps": report["steps"], "events": report["events"],
                  "tool": call["tool"]}
        return task_id, plan, result

    def _phrase_result(self, text: str, call: dict, result: dict,
                       language: str) -> str:
        """LLM phrases the tool outcome in Basit's language; honest
        local fallback if that call fails (quota/offline)."""
        fallback = (call.get("say") or "").strip()
        summary = (result.get("summary") or "").strip()
        local = " ".join(x for x in (fallback, summary) if x) or \
            compose_reply(result["status"], language,
                          intent=call["tool"], detail=summary)
        try:
            return self.provider.chat_llm(
                [{"role": "user", "content":
                  f"Basit asked: {text}\nTool: {call['tool']}\n"
                  f"Status: {result['status']}\n"
                  f"Result: {summary[:1500]}"}],
                system=result_phrasing_prompt(language)).strip() or local
        except Exception:
            return local

    def handle(self, text: str, approved: bool = False,
               explicit_confirm: bool = False,
               conversation_id: int | None = None) -> dict:
        language = detect_language(text)
        if conversation_id is None or \
                not self.store.conversation_exists(conversation_id):
            conversation_id = self.store.create_conversation(
                title=(text or "")[:60], language=language)
        if self.store.memory_enabled():
            self.store.add_message(conversation_id, "user", text, language)

        intent = detect_intent(text)
        plan = build_plan(intent, self.allowed_roots[0])
        task_id = None
        reply = None
        fast_path = intent.name != "chat" and \
            intent.confidence >= self.FAST_PATH_CONFIDENCE

        if fast_path or (intent.name != "chat" and not self._llm_ready()):
            # Prebuilt command: local, instant, works offline/no key.
            task_id = self.tasks.create_task(plan, description=text,
                                             language=language)
            report = self.tasks.run_task(
                task_id, approved=approved,
                explicit_confirm=explicit_confirm)
            result_dict = {"status": report["status"],
                           "summary": report["summary"],
                           "steps": report["steps"],
                           "events": report["events"]}
            step_data = {}
            if result_dict["steps"]:
                step_data = result_dict["steps"][-1].get("data") or {}
            reply = compose_reply(result_dict["status"], language,
                                  intent=intent.name,
                                  detail=result_dict["summary"],
                                  data=step_data)
        elif self._llm_ready():
            # LLM brain: understands anything, may propose a tool.
            result_dict = {"status": "chat", "summary": "", "steps": [],
                           "provider": self.provider.name}
            try:
                raw = self.provider.chat_llm(
                    self._history(conversation_id),
                    system=brain_system_prompt(
                        language, self.registry,
                        home_hint=str(self.allowed_roots[0])))
            except ProviderUnavailable as exc:
                # A live 401 etc. must flip CORE status too — the
                # panel may never keep claiming "connected".
                self._record_ai_test(
                    self.ai_config,
                    {"ok": False, "kind": exc.kind,
                     "status": getattr(exc, "status", None),
                     "detail": getattr(exc, "detail", "")})
                reply = error_message(
                    exc.kind, language,
                    provider_label=getattr(self.provider, "label", ""),
                    status=getattr(exc, "status", None),
                    detail=getattr(exc, "detail", ""))
                result_dict["summary"] = reply
                result_dict["error_kind"] = exc.kind
            else:
                self._record_ai_test(self.ai_config,
                                     {"ok": True, "kind": "ok"})
                call = parse_tool_call(raw, self.registry)
                if call is None:
                    reply = raw.strip()
                    result_dict["summary"] = reply
                else:
                    task_id, plan, result_dict = self._run_llm_tool(
                        call, text, language, approved,
                        explicit_confirm)
                    result_dict["provider"] = self.provider.name
                    if result_dict["status"] == "awaiting_approval":
                        reply = (call.get("say") or "").strip() or \
                            compose_reply("awaiting_approval", language,
                                          intent=call["tool"],
                                          detail=result_dict["summary"])
                    else:
                        reply = self._phrase_result(
                            text, call, result_dict, language)
                        result_dict["summary"] = reply
        else:
            # No key: honest offline chat + exact free-key steps.
            ai = chat_with_fallback(self.provider,
                                    self._history(conversation_id),
                                    language=language)
            reply = ai.text
            if "AI model" in reply or "connect nahi" in reply:
                reply = reply + "\n\n" + setup_hint_text()
            result_dict = {"status": "chat", "summary": reply,
                           "steps": [], "provider": ai.provider}

        if intent.name == "open_app" and \
                result_dict.get("status") == "completed":
            try:
                self.store.record_app_use(intent.entities.get("app", ""))
            except Exception:
                pass
        voice = make_voice_reply(reply, language)
        if self.store.memory_enabled():
            self.store.add_message(conversation_id, "assistant", reply,
                                   reply_language(language))
        return {
            "input": text,
            "language": language,
            "reply_language": reply_language(language),
            "reply": reply,
            "voice": voice.to_dict(),
            "conversation_id": conversation_id,
            "task_id": task_id,
            "intent": intent.name,
            "confidence": intent.confidence,
            "entities": intent.entities,
            "plan": [{"tool": s.tool, "args": s.args,
                      "description": s.description} for s in plan.steps],
            "result": result_dict,
        }

    def approve_task(self, task_id: int,
                     explicit_confirm: bool = False) -> dict:
        """Resume a task that was waiting for approval (mirrored reply)."""
        task = self.store.get_task(task_id)
        language = task["language"] if task else "english"
        report = self.tasks.approve_task(
            task_id, explicit_confirm=explicit_confirm)
        step_data = {}
        if report["steps"]:
            step_data = report["steps"][-1].get("data") or {}
        reply = compose_reply(report["status"], language,
                              intent=report.get("intent", ""),
                              detail=report["summary"], data=step_data)
        voice = make_voice_reply(reply, language)
        return {"task_id": task_id, "status": report["status"],
                "language": language, "reply": reply,
                "voice": voice.to_dict(), "result": report}

    def cancel_task(self, task_id: int) -> dict:
        task = self.store.get_task(task_id)
        language = task["language"] if task else "english"
        outcome = self.tasks.cancel_task(task_id)
        status = "cancelled" if outcome.get("ok") else "failed"
        reply = compose_reply(status, language,
                              detail=outcome.get("error", ""))
        voice = make_voice_reply(reply, language)
        return {"task_id": task_id, "status": status,
                "language": language, "reply": reply,
                "voice": voice.to_dict(), "result": outcome}

    def close(self) -> None:
        self.store.close()
