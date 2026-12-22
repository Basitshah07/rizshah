# RIZSHAH Roadmap

Dream-project rule: authentic only. A phase is DONE only with tested evidence.
No placeholder is ever reported complete.

| Phase | Scope | Status |
|---|---|---|
| 0 | Plan + Jarvis HUD UI direction (RIZSHAH name confirmed) | DONE (design preview) |
| 1 | Foundation + working core: intent, planner, permissions, registry, executor, path guard, safe tools, SQLite memory, CLI, dev server, HUD code, tests | DONE for core (see README honest list); HUD GUI unverified until Windows |
| 2 | AI provider layer (offline rules working; Ollama/OpenAI-compatible code + mocked tests), language mirroring Roman Urdu/English incl. voice payload, conversation history | DONE for core (56/56 cumulative at phase end); live model + TTS audio PARTIAL/unverified |
| 3 | Persisted task state machine, multi-step order, progress events, approval resume by id, cancellation, safe-only retry, operation-id dedupe | DONE (64/64 cumulative at phase end) |
| 4 | Desktop automation: app discovery, processes, copy/move/rename with preview+undo, duplicates/large/recent, organize-execute with undo manifest, clipboard interface | DONE for tested logic (79/79 cumulative); Windows registry/clipboard code PARTIAL (platform-guarded, unverified on Windows); safe close NOT DONE (honest refusal) |
| 5 | Voice input: push-to-talk state machine + mic indicator, faster-whisper STT abstraction, transcript normalization (Urdu script -> Roman Urdu reply), interruptible TTS playback, mocked end-to-end voice loop EN + Roman Urdu | DONE for tested logic (92 cumulative); real mic/speaker/faster-whisper/edge-tts PARTIAL — unverified until laptop installs + mic test |
| 6 | Screen intelligence: screenshot/OCR/window providers, explain screen EN + Roman Urdu, Level 3 validated click/type/scroll, sensitive-screen guard | DONE for tested logic (110 cumulative, 1 skipped); Tesseract binary, Win32 windows, pyautogui PARTIAL — unverified until Windows laptop |
| 7 | Memory intelligence: structured preferences, project registry, approved-folder enforcement, TF-IDF retrieval, export/delete/disable, extractive summarizer | DONE (122 cumulative, 1 skipped); approved-folders GUI screen still client work |
| 8 | Research + documents: search providers, extraction, cited reports, injection guard, document summary/Q&A, report writing, traceback helper | DONE for tested logic (139 cumulative, 1 skipped); live web search + PDF/PyMuPDF PARTIAL until laptop/online check |
| 9 | Automation: scheduler (once/daily/weekly, Asia/Karachi), approval-queueing runner, history, notifications, reminders, daily summary | DONE for tested logic (152 cumulative, 1 skipped); Windows Task Scheduler registration PARTIAL/unverified; no hidden background execution by design |
| 10 | Security + reliability audit, full test report | DONE (175 cumulative, 1 skipped); 5 audit findings fixed with regression tests; docs/TESTING_REPORT.md + docs/KNOWN_ISSUES.md |
| 11 | **Windows installer**: PyInstaller build on Windows / GitHub Actions Windows runner, first-run setup, clean-machine test, user guide | PACKAGING PREP DONE (185 cumulative, 1 skipped): spec, icon, build scripts, Actions workflow file, first-run logic, bilingual guides, verified source ZIP. **.exe NOT built** — needs Windows build (laptop script or approved GitHub push) + clean-machine test |

## Installer route (Phase 11, decided now so nothing is faked early)

1. Freeze client + core with PyInstaller (`--windowed`, one-folder first for
   debuggability, one-file only if startup stays fast).
2. Build on a real Windows environment (Basit's laptop or GitHub Actions
   `windows-latest` runner) — a Linux server cannot produce a trustworthy
   Windows `.exe`.
3. Test on a clean Windows profile: install, first run, approval flow,
   uninstall. Only then call it ready-to-install.
4. Code signing is optional/paid later; unsigned builds may show SmartScreen
   warnings, which will be explained honestly in the install guide.
