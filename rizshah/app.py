"""Application facade: language -> intent -> planner -> executor -> reply.

Language mirroring is mandatory: Roman Urdu in -> Roman Urdu reply and
Roman Urdu voice payload out; English in -> English out.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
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
from .memory.store import MemoryStore, contains_secret, \
    redact_secrets
from .tools.local import build_registry
from .voice.tts import NullTTS, make_voice_reply
from .voice.wake_word import (WAKE_ONLY_REPLY_ENGLISH,
                              WAKE_ONLY_REPLY_ROMAN_URDU,
                              match_wake_word)


def open_store(db_path):
    """Open the memory store without ever bricking startup
    (v0.14.8). Returns (store, note_or_None).

    - No path / ":memory:" -> in-memory (tests, CLI isolation).
    - A corrupt or unreadable database file is RENAMED aside
      (rizshah.db.corrupt-<timestamp>, never deleted), a fresh
      database is started, and a plain Roman Urdu note is
      returned so the HUD can tell Basit honestly.
    - If even that fails (e.g. folder not writable), fall back
      to in-memory for this session and say so in the note —
      RIZSHAH still opens, it just will not remember."""
    if not db_path or str(db_path) == ":memory:":
        return MemoryStore(":memory:"), None
    path = Path(db_path).expanduser()
    try:
        return MemoryStore(str(path)), None
    except (sqlite3.Error, OSError):
        pass
    moved = None
    try:
        stamp = datetime.now(timezone.utc).strftime(
            "%Y%m%d-%H%M%S")
        target = path.with_name(
            f"{path.name}.corrupt-{stamp}")
        counter = 1
        while target.exists():
            counter += 1
            target = path.with_name(
                f"{path.name}.corrupt-{stamp}-{counter}")
        if path.exists():
            path.replace(target)
            moved = target
            for suffix in ("-wal", "-shm"):
                sidecar = path.with_name(path.name + suffix)
                if sidecar.exists():
                    sidecar.replace(
                        target.with_name(target.name + suffix))
        return MemoryStore(str(path)), (
            "Basit, purani memory file kharab mili thi, is liye "
            "main ne usay delete kiye baghair alag rakh diya hai"
            + (f" ({moved.name})" if moved else "")
            + " aur nayi memory shuru kar di hai. Purani "
            "yaadein/reminders is nayi file mein nahi hain. "
            "(English: the old database was corrupt; it was set "
            "aside, not deleted, and a fresh one was started.)")
    except (sqlite3.Error, OSError):
        return MemoryStore(":memory:"), (
            "Basit, memory file khul nahi saki, is liye is dafa "
            "main sirf is session ki memory rakhunga — band "
            "karne par yaadein/reminders save nahi rahengay. "
            "Config folder ki permission check kar lena. "
            "(English: the database could not be opened, so "
            "memory will not persist this session.)")


class Rizshah:
    def __init__(self, allowed_roots=None, db_path=None, provider=None,
                 tts=None, screen_service=None, ui_backend=None,
                 search_provider=None, gui_executor=None,
                 watcher=None, title_provider=None):
        self.store, self.db_note = open_store(db_path)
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
        # v0.14 LIVE WATCH + GUI actions. Watch is OFF until
        # Basit toggles it in the HUD — never auto-starts.
        from .screen.gui_actions import GuiActionExecutor
        from .screen.watch import ScreenWatcher
        self.gui_executor = gui_executor or GuiActionExecutor()
        self._title_provider = title_provider
        self.watcher = watcher or ScreenWatcher(
            provider_getter=lambda: self.provider
            if self._llm_ready() else None,
            title_provider=title_provider)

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
        quota_status = getattr(self.provider, "quota_status", None)
        if callable(quota_status):
            status["quota"] = quota_status()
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

    def set_barge_in(self, enabled: bool) -> bool:
        """Persist auto barge-in toggle (v0.14.1) without touching
        the saved key/provider or brain-connected state."""
        self.ai_config.barge_in_enabled = bool(enabled)
        from .ai.config import save_config
        save_config(self.ai_config)
        return self.ai_config.barge_in_enabled

    def autostart_status(self, manager=None) -> dict:
        """Real registry state (v0.14.4), never the saved flag
        alone — a stale Run entry must read as stale."""
        from .client.autostart import default_manager
        return (manager or default_manager()).status()

    def apply_autostart(self, enabled: bool, manager=None) -> dict:
        """Write/remove the HKCU Run entry and persist the flag
        only as the registry actually reads back. Failure keeps
        the flag at the real state and says so."""
        from .client.autostart import default_manager
        result = (manager or default_manager()).set_enabled(
            bool(enabled))
        self.ai_config.autostart_enabled = bool(result["enabled"])
        from .ai.config import save_config
        save_config(self.ai_config)
        return result

    def set_wake_word(self, enabled: bool) -> bool:
        self.ai_config.wake_word_enabled = bool(enabled)
        from .ai.config import save_config
        save_config(self.ai_config)
        return self.ai_config.wake_word_enabled

    def set_close_to_tray(self, enabled: bool) -> bool:
        self.ai_config.close_to_tray_enabled = bool(enabled)
        from .ai.config import save_config
        save_config(self.ai_config)
        return self.ai_config.close_to_tray_enabled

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
        # v0.14.7: phrasing is a second, non-essential brain call —
        # skip it when the daily budget is in reserve (local text
        # is honest and free).
        allows = getattr(self.provider, "quota_allows", None)
        if callable(allows) and not allows(essential=False):
            return local
        try:
            return self.provider.chat_llm(
                [{"role": "user", "content":
                  f"Basit asked: {text}\nTool: {call['tool']}\n"
                  f"Status: {result['status']}\n"
                  f"Result: {summary[:1500]}"}],
                system=result_phrasing_prompt(language)).strip() or local
        except Exception:
            return local

    # -- LIVE WATCH + screen actions (v0.14) ------------------------
    def set_live_watch(self, enabled: bool) -> dict:
        state = self.watcher.set_enabled(enabled)
        return {"enabled": state.enabled,
                "status": state.status_line()}

    def poll_live_watch(self, force_analyze: bool = False) -> dict:
        outcome = self.watcher.poll_once(
            force_analyze=force_analyze)
        state = outcome["state"]
        return {"enabled": outcome["enabled"],
                "changed": outcome["changed"],
                "analyzed": outcome["analyzed"],
                "throttled": outcome["throttled"],
                "sensitive_blocked": outcome.get(
                    "sensitive_blocked", False),
                "app": state.app, "summary": state.summary,
                "elements": state.elements,
                "vision_calls": state.vision_calls,
                "last_error": state.last_error,
                "status": state.status_line()}

    def screen_context(self) -> str:
        return self.watcher.state.context_text()

    def plan_screen_task(self, command: str,
                         language: str) -> dict:
        """Vision model proposes a validated action plan for
        what's on screen NOW. Nothing executes here — Basit's
        approval of the exact steps comes first in the HUD."""
        from .ai.providers import ProviderUnavailable
        from .screen.gui_actions import (ActionPlanError,
                                         describe_steps,
                                         parse_action_plan,
                                         plan_prompt)
        from .screen.vision import (capture_screen_jpeg,
                                    image_data_uri,
                                    sensitive_question,
                                    vision_error_text)
        lang = reply_language(language)
        if sensitive_question(command):
            return {"ok": False, "kind": "sensitive_refused",
                    "reply": "Basit, password/OTP/bank wali cheez "
                             "par main action nahi karunga."}
        from .screen.vision import foreground_sensitive_reasons
        if foreground_sensitive_reasons(self._title_provider):
            return {"ok": False, "kind": "sensitive_refused",
                    "gate": "foreground_title",
                    "reply": "Basit, samne wali window "
                             "sensitive lag rahi hai - main "
                             "ne screen ki photo nahi li aur "
                             "is par automation bhi refused "
                             "hai, approval ke bawajood bhi."}
        context = self.screen_context()
        from .screen.guard import assess_sensitive
        if assess_sensitive(context).sensitive:
            return {"ok": False, "kind": "sensitive_refused",
                    "reply": "Basit, screen sensitive lag rahi "
                             "hai — is par automation refused "
                             "hai, approval ke bawajood bhi."}
        if not self._llm_ready():
            return {"ok": False, "kind": "no_key",
                    "reply": vision_error_text("no_key", lang)}
        jpeg = self.watcher.last_jpeg
        if jpeg is None:
            try:
                jpeg, _w, _h = capture_screen_jpeg()
            except Exception as exc:
                return {"ok": False, "kind": "capture_failed",
                        "reply": f"Basit, screen capture fail: "
                                 f"{exc}"}
        try:
            raw = self.provider.chat_vision(
                plan_prompt(command, context),
                image_data_uri(jpeg), language=lang)
        except ProviderUnavailable as exc:
            return {"ok": False, "kind": exc.kind,
                    "status": exc.status, "detail": exc.detail,
                    "reply": vision_error_text(
                        exc.kind, lang,
                        label=getattr(self.provider, "label", ""),
                        status=exc.status, detail=exc.detail,
                        vision_model=getattr(
                            self.provider, "vision_model", ""))}
        try:
            plan = parse_action_plan(raw)
        except ActionPlanError as exc:
            return {"ok": False, "kind": "bad_plan",
                    "reply": "Basit, vision model ka plan safe/"
                             f"valid nahi tha, is liye kuch "
                             f"execute nahi kiya. ({exc}) "
                             "Dobara bolo, main phir plan "
                             "banaunga."}
        return {"ok": True, "kind": "plan_ready",
                "say": plan["say"], "steps": plan["steps"],
                "description": describe_steps(plan["steps"]),
                "has_final_send": any(
                    st.get("is_final_send")
                    for st in plan["steps"])}

    def execute_screen_plan(self, steps: list,
                            approved: bool = False,
                            send_approved: bool = False) -> dict:
        """Execute an approved plan, then verify by re-capturing
        the frame and reporting whether the screen changed."""
        from .screen.watch import frame_difference, frame_thumbnail
        from .screen.vision import capture_screen_jpeg
        before = None
        try:
            jpeg, _w, _h = capture_screen_jpeg()
            before = frame_thumbnail(jpeg)
        except Exception:
            pass  # verification is best-effort, execution gated
        outcome = self.gui_executor.execute(
            steps, approved=approved,
            send_approved=send_approved,
            screen_context=self.screen_context())
        changed = None
        if outcome.get("executed"):
            try:
                jpeg, _w, _h = capture_screen_jpeg()
                if before is not None:
                    changed = frame_difference(
                        before, frame_thumbnail(jpeg)) >= 2.0
                # Refresh watch state after acting.
                if self.watcher.state.enabled:
                    self.watcher.poll_once(force_analyze=True)
            except Exception:
                changed = None
        outcome["screen_changed"] = changed
        if changed is True:
            outcome["message"] += (" Screen par tabdeeli "
                                   "confirm ho gayi hai.")
        elif changed is False and outcome.get("ok"):
            outcome["message"] += (" Lekin screen par koi "
                                   "tabdeeli nazar nahi aayi — "
                                   "ho sakta hai click miss ho "
                                   "gaya ho, check kar lo.")
        return outcome

    def stop_screen_task(self) -> dict:
        self.gui_executor.request_stop()
        return {"ok": True, "message": "Stop signal bhej diya."}

    def _screen_vision_reply(self, text: str, language: str):
        """v0.14: Basit's explicit "screen dekho" -> capture +
        Groq vision analysis in his language. Returns
        (reply, result_dict). Screenshot never touches disk."""
        from .screen.vision import analyze_screen
        provider = self.provider if self._llm_ready() else None
        outcome = analyze_screen(
            provider, text, language,
            title_provider=self._title_provider)
        if outcome["ok"]:
            self._record_ai_test(self.ai_config,
                                 {"ok": True, "kind": "ok"})
            result = {"status": "completed",
                      "summary": outcome["reply"], "steps": [],
                      "events": [], "tool": "screen_vision",
                      "vision_model": outcome.get("vision_model")}
        else:
            if outcome["kind"] in ("unauthorized", "blocked",
                                   "rate_limited", "offline",
                                   "model_not_found"):
                self._record_ai_test(
                    self.ai_config,
                    {"ok": False, "kind": outcome["kind"],
                     "status": outcome.get("status"),
                     "detail": outcome.get("detail", "")})
            result = {"status": "failed",
                      "summary": outcome["reply"], "steps": [],
                      "events": [], "tool": "screen_vision",
                      "error_kind": outcome["kind"]}
        return outcome["reply"], result

    def handle(self, text: str, approved: bool = False,
               explicit_confirm: bool = False,
               conversation_id: int | None = None,
               screen_context: str = "") -> dict:
        language = detect_language(text)
        if conversation_id is None or \
                not self.store.conversation_exists(conversation_id):
            conversation_id = self.store.create_conversation(
                title=(text or "")[:60], language=language)
        if self.store.memory_enabled():
            self.store.add_message(conversation_id, "user", text, language)

        # v0.14.3 wake word: "Riz, Chrome kholo" -> the command
        # after the wake word is what runs; "Riz" alone just
        # answers that it is listening (below, after the secret
        # shield). Mid-sentence name mentions never match.
        wake = match_wake_word(text)
        effective_text = wake.command if wake and wake.command \
            else text
        intent = detect_intent(effective_text)
        plan = build_plan(intent, self.allowed_roots[0])
        task_id = None
        reply = None
        if contains_secret(text):
            # v0.14.2 secret shield: a pasted key/password never
            # reaches the LLM, a tool, or stored history (the store
            # redacts on write). It stayed on this laptop, so no
            # rotation panic — just use SETTINGS for keys.
            if reply_language(language) == "roman_urdu":
                reply = ("Basit, rukho — tum ne chat mein key ya "
                         "password bhej diya hai. Maine ye na save "
                         "kiya hai, na kahin bheja hai, ye isi laptop "
                         "par raha. Key hamesha SETTINGS mein lagao, "
                         "chat mein kabhi nahi.")
            else:
                reply = ("Basit, stop — you pasted a key or password "
                         "in chat. I did not save it or send it "
                         "anywhere; it stayed on this laptop. Always "
                         "put keys in SETTINGS, never in chat.")
            result_dict = {"status": "secret_refused",
                           "summary": reply, "steps": [],
                           "events": [], "tool": "secret_shield"}
            voice = make_voice_reply(reply, language)
            if self.store.memory_enabled():
                self.store.add_message(conversation_id, "assistant",
                                       reply,
                                       reply_language(language))
            return {
                "input": redact_secrets(text),
                "language": language,
                "reply_language": reply_language(language),
                "reply": reply,
                "voice": voice.to_dict(),
                "conversation_id": conversation_id,
                "task_id": None,
                "intent": "secret_refused",
                "confidence": 1.0,
                "entities": {},
                "plan": [],
                "result": result_dict,
            }
        fast_path = intent.name != "chat" and \
            intent.confidence >= self.FAST_PATH_CONFIDENCE

        if wake is not None and wake.wake_only:
            # Wake word alone: answer locally, no LLM/tool/quota.
            english = wake.greeting in ("hey", "hello", "hi")
            reply = (WAKE_ONLY_REPLY_ENGLISH if english
                     else WAKE_ONLY_REPLY_ROMAN_URDU)
            result_dict = {"status": "wake", "summary": reply,
                           "steps": [], "events": [],
                           "tool": "wake_word",
                           "wake_word": wake.wake_word}
        elif self.watcher.state.enabled and \
                _is_screen_action_command(effective_text):
            # Context command against the watched screen, e.g.
            # Gmail open + "Ahmed ko mail karo ke kal meeting
            # hai" -> validated plan -> Basit's approval in HUD.
            screen_plan = self.plan_screen_task(effective_text, language)
            if screen_plan["ok"]:
                reply = ((screen_plan["say"] + "\n")
                         if screen_plan["say"] else "") + \
                    "Ye steps karne laga hoon — approval do to " \
                    "shuru karunga, Send se pehle alag poochunga:" \
                    "\n" + screen_plan["description"]
                result_dict = {
                    "status": "awaiting_approval",
                    "summary": screen_plan["description"],
                    "steps": [], "events": [],
                    "tool": "screen_action_plan",
                    "screen_plan": screen_plan["steps"],
                    "has_final_send": screen_plan["has_final_send"]}
            else:
                reply = screen_plan["reply"]
                result_dict = {"status": "failed",
                               "summary": reply, "steps": [],
                               "events": [],
                               "tool": "screen_action_plan",
                               "error_kind": screen_plan["kind"]}
        elif intent.name == "explain_screen" and \
                (self._llm_ready() or _asks_for_secrets(effective_text)):
            # Screen vision (v0.14) — explicit command only.
            # With a key: real vision analysis. Secret-reading
            # requests are refused here even without a key.
            # No key + normal question falls through to the
            # approval-gated OCR explain (Phase 6) below.
            reply, result_dict = self._screen_vision_reply(
                text, language)
        elif fast_path or (intent.name != "chat" and
                           not self._llm_ready()):
            # Prebuilt command: local, instant, works offline/no key.
            task_id = self.tasks.create_task(plan, description=effective_text,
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
                        home_hint=str(self.allowed_roots[0]))
                    + (("\n\n" + (screen_context
                                   or self.screen_context()))
                       if (screen_context
                           or self.screen_context()) else ""))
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
                if call is not None and \
                        call["tool"] == "explain_screen":
                    # LLM understood a screen request in novel
                    # words: run real vision, not the OCR tool.
                    reply, result_dict = \
                        self._screen_vision_reply(text, language)
                    result_dict["provider"] = self.provider.name
                elif call is None:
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
            if "AI model" in reply or "connect nahi" in reply \
                    or "connect hona chahiye" in reply:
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
            "input": redact_secrets(text),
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


import re as _re

_SCREEN_ACTION = _re.compile(
    r"\b(mail karo|email karo|mail karni|email karni|is par|"
    r"is pe|ye wala|yeh wala|button dabao|click karo|"
    r"is error ko|reply karo|compose karo|bhej do|send karo|"
    r"is ko theek|ye theek karo|form bharo|type karo is)\b",
    _re.I)


def _is_screen_action_command(text: str) -> bool:
    """Commands that refer to what's on the watched screen."""
    return bool(_SCREEN_ACTION.search(text or ""))


def _asks_for_secrets(text: str) -> bool:
    from .screen.vision import sensitive_question
    return bool(sensitive_question(text))
