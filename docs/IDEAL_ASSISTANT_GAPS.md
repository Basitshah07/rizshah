# RIZSHAH — Ideal-assistant gaps checklist

Benchmark (Basit, 2026-12-28): daily improvement during his papers,
modelled on an ideal AI assistant; after ~2 weeks he installs the
best form, able to fulfil every legitimate demand within
permission/safety limits. DONE = tested evidence. Laptop-only
behaviour stays PARTIAL/NOT VERIFIED until Basit's own test — never
claimed from unit tests alone.

## Top priority (Basit, 2026-12-28): wake word + autostart + tray

Requirement: saying **"Rizshah"** or **"Riz"** enables RIZSHAH
without opening it manually.

Honest limit, to state in docs/UI and never hide: **if the app is
fully closed with no tray/background process running, it cannot hear
anything.** Wake word needs a resident process: Windows autostart +
system-tray background mode listening locally for the wake word.

| Piece | Status | Plan / evidence |
|---|---|---|
| Wake-word matcher ("riz" / "rizshah", Urdu-script + Roman variants, false-positive guards e.g. "rizq", names inside sentences) | NOT DONE | Next increment: pure matcher + state machine with unit tests |
| Local/offline wake detection (audio leaves laptop only after wake/command, nothing saved) | NOT DONE | Evaluate free options that survive PyInstaller Windows build (e.g. openWakeWord ONNX, Vosk small model, Porcupine free tier limits); guard fallback honestly if none fits free-first |
| Always-listening integration: wake -> HUD show + listen; sleep/pause states; barge-in unchanged | PARTIAL | Always-listening + barge-in exist (v0.14.1, laptop-unverified); wake gating not wired |
| System tray background mode (minimize/close-to-tray, tray menu: open/pause/quit, honest "listening" indicator) | NOT DONE | PySide6 QSystemTrayIcon; mock-tested logic, tray rendering laptop-verified |
| Windows autostart setting (HKCU Run key, user toggle in Settings, default ask-first) | NOT DONE | Registry logic unit-tested with mocked winreg; real registry write laptop-verified |
| Wake accuracy on Basit's mic/room | NOT VERIFIED | Only his laptop test can confirm; never claim before that |

## Benchmark audit (2026-12-28, v0.14.2)

| Area | Status | Evidence / gap |
|---|---|---|
| Tool use + permission gates | DONE (logic) | Allowlisted registry, Level 1/2/3, approval resume/cancel, no arbitrary shell; 325 tests |
| Honest status | DONE (logic) | Save+Test honesty, 401 vs 403 diagnostics, brain_state never claims connected untested |
| Plain Roman Urdu + mirroring | PARTIAL | Prompt rules + templates tested; real tone on laptop unverified |
| Memory refuses secrets | DONE (v0.14.2) | Secret shield: gsk_/xai-/github_pat_/AIza/JWT + Roman Urdu labelled secrets refused/redacted everywhere; pasted secret intercepted before LLM/storage; 8 new tests |
| Proactive, approval-bound | PARTIAL | Scheduler queues Level 2+ for approval; no hidden background; proactive suggestions limited |
| Screen context + sensitive refusal | PARTIAL | Vision/LIVE WATCH/GUI plan approval built; live accuracy laptop-unverified |
| Planning/task state resume/cancel | DONE (logic) | Persisted task machine, dedupe, safe retry |
| Error recovery + diagnostics | PARTIAL | Provider errors classified with sanitized detail + copy diagnostic; tool timeout thread cannot be force-killed (known issue) |
| Speed fast-path | DONE (logic) | Known commands local at confidence >= 0.88, no quota |
| Privacy audio/screenshots | PARTIAL | Audio only on speech, screenshots in-memory; laptop-verified pending |
| Always-listening + barge-in | PARTIAL | Built v0.14.1; mic/speaker/echo behaviour laptop-unverified |
| Spoken replies 2-3 sentences | DONE (logic) | TTS cap + prompt rule tested |
| Safe close app | NOT DONE | Honestly refuses; unsaved-work detection pending |
| Wake word / tray / autostart | NOT DONE | See top priority above |
| Installer clean-machine test | NOT DONE | Actions build works; clean Windows profile test pending Basit |

## Daily increment order (papers period)

1. v0.14.2 secret shield (this increment, tested).
2. Wake-word matcher + activation state machine (pure logic + tests).
3. Local wake detection evaluation + integration behind honest
   fallback; tray background mode.
4. Autostart setting + Settings toggles + UI/docs honest limits.
5. Safe-close unsaved-work detection; proactive daily summary polish.
6. Full regression + Actions Windows build; install checklist for
   Basit with exact laptop tests (wake word, barge-in, vision).
