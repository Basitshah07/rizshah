# RIZSHAH Testing Report

Last full run: 2026-12-22, build server (Linux, Python 3.12.3).
Command: `python -m unittest discover -s tests`

**Result: 185 tests, OK, 1 skipped** (Phase 11 prep added 10) (the skipped test is the
screenshot-unavailable path; Pillow is installed on the build server,
so that branch cannot be exercised there). Total Python: ~8,800 lines
across 60 files (app + tests).

## Per-file counts

| Test file | Tests | Covers |
|---|---|---|
| test_intent_planner | 13 | Intent EN/Roman Urdu, planner |
| test_permissions_executor | 10 | Permission levels, approval gate, audit |
| test_tools_memory | 13 | Safe tools, SQLite memory, secret refusal |
| test_phase2_language_ai_voice | 20 | Language mirroring, AI providers (mocked), voice payload |
| test_phase3_tasks | 8 | Task state machine, resume, dedupe, cancel |
| test_phase4_desktop | 15 | Discovery, copy/move/rename+undo, finders, clipboard |
| test_phase5_voice | 13 | Push-to-talk, STT/TTS abstractions, voice loop (mocked) |
| test_phase6_screen | 18 (1 skipped) | Screen guard, OCR pipeline (mocked), UI actions |
| test_phase7_memory | 12 | Preferences, projects, TF-IDF, export/disable |
| test_phase8_research_documents | 17 | Search parsing, injection guard, reports, document extraction incl. stdlib Office fallbacks, summary/Q&A, traceback helper |
| test_phase9_automation | 13 | Recurrence math (Asia/Karachi), runner, approval queue, reminders, summary |
| test_phase10_security | 23 | Traversal/symlink/prefix attacks, permission bypass, arg fuzzing, secret leakage, injection surfaces, overwrite races, timeouts, scan bounds, audit completeness |
| test_phase11_packaging | 10 | First-run setup logic, spec/scripts/workflow/icon/guides present + parse |
| **Total** | **185** | |

## Phase 10 audit findings (fixed, with regression tests)

1. **No tool timeout** — a hung tool hung the task forever. Fixed:
   per-tool `timeout_seconds` (default 30s), executor reports an honest
   timeout failure and audits it; the pool never blocks on the stuck
   thread. Caveat stated in the error: a background thread cannot be
   force-killed, so mutating actions need a check before retry.
2. **Secret leakage paths** — audit details, stored conversation
   messages and memory export could contain a secret the user pasted.
   Fixed: `redact_secrets` applied to audit log, message storage and
   export (defence-in-depth; memory writes already refused secrets).
3. **Unbounded folder scan** — `search_files` walked the whole tree if
   few matches existed. Fixed: 20,000-entry scan cap with a
   `truncated` flag; result cap (100) already existed.
4. **Copy/move overwrite race** — destination appearing between the
   exists-check and the copy/move could be overwritten. Fixed:
   copy uses exclusive-create (`xb`), move uses hard-link+unlink
   (fails if destination exists) with a re-check fallback.
5. **Oversized tool arguments** — validation now caps strings at
   200k chars and arrays at 1000 items.

## What tests do NOT prove (honest)

- Windows behaviour: HUD GUI, registry app discovery, clipboard,
  Win32 windows, pyautogui, Task Scheduler registration — all
  platform-guarded code, unverified until Basit's laptop.
- Real audio: microphone, faster-whisper, Edge TTS playback.
- Live web search (DuckDuckGo HTML) and live LLM providers
  (Ollama/OpenAI-compatible): mocked/parsed offline only.
- PDF extraction: PyMuPDF not installed on the build server; the
  honest-unavailable path is tested, real PDF reading is not.
- The `.exe`: built by GitHub Actions (unsigned one-folder build);
  clean-machine install test still pending.
