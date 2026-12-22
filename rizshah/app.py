"""Application facade: language -> intent -> planner -> executor -> reply.

Language mirroring is mandatory: Roman Urdu in -> Roman Urdu reply and
Roman Urdu voice payload out; English in -> English out.
"""
from __future__ import annotations

from pathlib import Path

from .ai.providers import chat_with_fallback, provider_from_env
from .core.executor import Executor
from .core.intent import detect_intent
from .core.language import compose_reply, detect_language, reply_language
from .core.permissions import PermissionEngine
from .core.planner import build_plan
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
        self.provider = provider or provider_from_env()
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

    def set_approved_folders(self, folders) -> dict:
        """Persist approved folders and re-scope file tools to them."""
        self.store.set_approved_folders(folders)
        self.allowed_roots = [Path(f).expanduser()
                              for f in self.store.approved_folders()]
        self._build_engines()
        return {"ok": True,
                "approved_folders": [str(p) for p in self.allowed_roots]}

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
        if intent.name == "chat":
            result_dict = {"status": "chat", "summary": "", "steps": []}
        else:
            # Every tool command is a persisted task (Phase 3): it can be
            # approved/resumed/cancelled by id, even after a restart.
            task_id = self.tasks.create_task(plan, description=text,
                                             language=language)
            report = self.tasks.run_task(
                task_id, approved=approved,
                explicit_confirm=explicit_confirm)
            result_dict = {"status": report["status"],
                           "summary": report["summary"],
                           "steps": report["steps"],
                           "events": report["events"]}

        if intent.name == "chat":
            history = [{"role": m["role"], "content": m["content"]}
                       for m in self.store.get_history(conversation_id,
                                                       limit=20)
                       if m["role"] in ("user", "assistant")]
            ai = chat_with_fallback(self.provider, history,
                                    language=language)
            reply = ai.text
            result_dict["status"] = "chat"
            result_dict["summary"] = ai.text
            result_dict["provider"] = ai.provider
        else:
            step_data = {}
            if result_dict["steps"]:
                step_data = result_dict["steps"][-1].get("data") or {}
            reply = compose_reply(result_dict["status"], language,
                                  intent=intent.name,
                                  detail=result_dict["summary"],
                                  data=step_data)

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
