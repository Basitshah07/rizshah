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
| Wake-word matcher ("riz" / "rizshah", Urdu-script + Roman variants, false-positive guards e.g. "rizq", names inside sentences) | DONE (logic, v0.14.3) | rizshah/voice/wake_word.py: whole-token start-of-utterance matching, greeting prefixes, remainder command preserved; app.handle strips wake prefix, wake-only answers locally; 17 new tests |
| Local/offline wake detection (audio leaves laptop only after wake/command, nothing saved) | NOT DONE | Evaluate free options that survive PyInstaller Windows build (e.g. openWakeWord ONNX, Vosk small model, Porcupine free tier limits); guard fallback honestly if none fits free-first |
| Always-listening integration: wake -> HUD show + listen; sleep/pause states; barge-in unchanged | DONE (logic, v0.14.5) | WakeRouter wired into HUD _on_heard: hidden in tray = sleeping, only "Riz"/"Rizshah" wakes (HUD shows, command runs, other speech ignored with no bubble/queue/brain); HUD open stays always-listening; "so jao" sleeps to tray, Settings toggle default ON; 15 new tests. Mic/barge-in laptop-unverified |
| System tray background mode (close-to-tray, tray menu: open/pause/quit, honest "listening" tooltip) | DONE (logic, v0.14.4) | QSystemTrayIcon wired in HUD; close decision pure+tested (no tray = really closes); tray rendering laptop-unverified |
| Windows autostart setting (HKCU Run key, user toggle in Settings, default OFF) | DONE (logic, v0.14.4) | rizshah/client/autostart.py: read-back-verified apply, stale-entry detection, `--tray` login launch; fake-registry tests; real registry write laptop-unverified |
| Wake accuracy on Basit's mic/room | NOT VERIFIED | Only his laptop test can confirm; never claim before that |

## Benchmark audit (2026-12-28, v0.14.3)

| Area | Status | Evidence / gap |
|---|---|---|
| Tool use + permission gates | DONE (logic) | Allowlisted registry, Level 1/2/3, approval resume/cancel, no arbitrary shell; 403 tests |
| Honest status | DONE (logic) | Save+Test honesty, 401 vs 403 diagnostics, brain_state never claims connected untested |
| Plain Roman Urdu + mirroring | PARTIAL | Prompt rules + templates tested; real tone on laptop unverified |
| Memory refuses secrets | DONE (v0.14.2) | Secret shield: gsk_/xai-/github_pat_/AIza/JWT + Roman Urdu labelled secrets refused/redacted everywhere; pasted secret intercepted before LLM/storage; 8 new tests |
| Proactive, approval-bound | PARTIAL | Scheduler queues Level 2+ for approval; no hidden background; daily quota budget with reserve + Roman Urdu warnings since v0.14.7; proactive suggestions limited |
| Screen context + sensitive refusal | PARTIAL | Vision/LIVE WATCH/GUI plan approval built; v0.14.9 foreground-title gate before any capture/upload on all three paths (heuristic, not OCR); live accuracy laptop-unverified |
| Planning/task state resume/cancel | DONE (logic) | Persisted task machine, dedupe, safe retry; HUD wired to persistent DB v0.14.8 (was in-memory in shipped HUD — monitor P0) |
| Error recovery + diagnostics | PARTIAL | Provider errors classified with sanitized detail + copy diagnostic; tool timeout thread cannot be force-killed (known issue) |
| Speed fast-path | DONE (logic) | Known commands local at confidence >= 0.88, no quota |
| Privacy audio/screenshots | PARTIAL | Audio only on speech, screenshots in-memory; laptop-verified pending |
| Always-listening + barge-in | PARTIAL | Built v0.14.1; mic/speaker/echo behaviour laptop-unverified |
| Spoken replies 2-3 sentences | DONE (logic) | TTS cap + prompt rule tested |
| Safe close app | NOT DONE | Honestly refuses; unsaved-work detection pending |
| Wake word / tray / autostart | PARTIAL | Matcher + gate v0.14.3, tray + autostart v0.14.4, gate wired into tray listener v0.14.5 (logic); local/offline detection NOT DONE — tray speech still transcribed via Groq Whisper before wake check, stated in Settings |
| Installer clean-machine test | NOT DONE | Actions build works; clean Windows profile test pending Basit |

## Daily increment order (papers period)

1. v0.14.2 secret shield (tested).
2. v0.14.3 wake-word matcher + activation state machine (tested, 342 total).
3. Local wake detection evaluation + integration behind honest
   fallback (transcript-based wake check until then, stated in
   Settings v0.14.5).
4. DONE v0.14.5: WakeWordGate wired into tray listener
   (sleeping until wake word) + Settings toggle.
5. DONE v0.14.7: daily Groq quota ledger. DONE v0.14.8:
   persistent HUD database + corrupt-file recovery (monitor P0).
6. DONE v0.14.9: pre-vision sensitive gate (foreground-title
   check before capture on vision/LIVE WATCH/GUI-plan paths;
   heuristic, not OCR) + MemoryStore conn-close on corrupt DB
   (likely Windows Actions build fix). Next (monitor order
   2027-01-02): pending-approvals intent (scheduler_tick
   promises 'pending approvals dikhao' but no such intent
   exists yet); bounded utterance/text queue with TTL;
   DPAPI key encryption; local wake evaluation spike;
   safe-close unsaved-work detection.
7. Full regression + Actions Windows build; install checklist for
   Basit with exact laptop tests (wake word, barge-in, vision).
