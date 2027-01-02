# RIZSHAH Known Issues (honest list)

Updated 2027-01-02, v0.14.9 (415 unittest, 1 skipped). Nothing
here is hidden from Basit. The repo is public and pushed; the
Windows .exe is built by GitHub Actions on every push
(one-folder PyInstaller build, unsigned — SmartScreen warning
expected). Basit has run builds up to v0.14.1 on his laptop;
v0.14.2-v0.14.9 are test-verified on the build server but
laptop-unverified until his post-papers install.

## Not yet verified on Basit's Windows laptop

1. **Newer HUD surfaces** — tray menu/tooltip, wake sleeping/
   awake states, single-instance message, scheduler-tick
   bubbles. The base HUD renders on his laptop (v0.12+); these
   additions are code + mocked tests only.
2. **Windows autostart** (HKCU Run key) and **tray wake
   routing** — fake-registry/mock-tested; real registry write,
   login launch and wake accuracy on his mic are unverified.
3. **Voice** — always-listening VAD, Groq Whisper Urdu accuracy,
   barge-in and edge-tts playback on his mic/speakers/room.
4. **Screen** — LIVE WATCH vision quality (preview model
   `qwen/qwen3.8-27b` may retire; editable in Settings),
   pyautogui click accuracy, OCR (Tesseract binary), Win32
   window listing, Windows app discovery and clipboard.
5. **Windows Task Scheduler registration** — XML generation
   tested; `schtasks` registration unverified. Automations run
   via the HUD's 60s tick while RIZSHAH is open (v0.14.6).
6. **FastAPI server mode** — code present, FastAPI not installed
   on the build server; the stdlib dev server is the tested path.
7. **Clean-machine install** — no signed one-click installer
   yet; keep the extracted folder together, run `RIZSHAH.exe`
   inside it.

## Functional limits (by design or pending)

8. **Wake word is transcript-based** — in tray mode a speech
   segment goes to Groq Whisper (Basit's key, nothing saved)
   before the wake word is checked. Local/offline wake
   detection is pending. Fully closed with no tray process =
   cannot hear anything.
9. **Free-tier quota** — Groq free is ~100 requests/day shared
   across brain + Whisper + vision (per-model limits vary).
   Since v0.14.7 RIZSHAH keeps its own daily budget ledger
   (90 calls/day Karachi time, free provider only): from 70%
   used, non-essential calls (LIVE WATCH vision, result
   phrasing, connection test) are refused first so real
   commands keep a reserve; at the hard budget it refuses in
   Roman Urdu, saying it is RIZSHAH's own limit, not Groq's.
   Local fast-path commands are never blocked.
10. **API key storage** — config file on Basit's laptop only,
    masked in UI, never in repo/logs; DPAPI encryption at rest
    is pending.
11. **Safe close** — `close_application` honestly refuses;
    unsaved-work detection is not implemented, so RIZSHAH will
    not force-kill apps. Unknown apps are refused, not guessed.
12. **Offline AI quality** — without a key, chat is rule-based
    and limited; it says so instead of faking intelligence.
13. **Live web search** — DuckDuckGo HTML provider is
    free/no-key but the remote page can change or rate-limit;
    failures are reported, results are never invented.
14. **PDF reading** needs optional PyMuPDF; without it RIZSHAH
    refuses honestly. DOCX/XLSX/PPTX work via stdlib fallback.
15. **Document summary/Q&A is extractive** — sentences from the
    document itself, no abstractive rewriting without an LLM.
16. **Automations do not run while RIZSHAH is fully closed** —
    by design (no hidden background tasks). Due items fire on
    the next HUD tick after launch and are reported. Level 2+
    actions always queue for approval, never auto-execute.
17. **Tool timeout caveat** — a timed-out tool thread cannot be
    force-killed in Python; the task is reported failed and
    audited, but a mutating action should be checked before
    retrying.
18. **DNS-rebinding** — web fetch blocks localhost/private IP
    literals; a public hostname resolving to a private address
    is not defended against yet.
19. **Database location (v0.14.8)** — memory, reminders,
    automations, conversations, tasks/approvals and approved
    folders now genuinely persist in
    `%APPDATA%\RIZSHAH\rizshah.db` (beside config.json).
    Before v0.14.8 the HUD ran in-memory and lost all of it on
    restart. To reset memory completely: quit RIZSHAH and
    delete that one file (config/key stay). A corrupt file is
    renamed `rizshah.db.corrupt-<timestamp>`, never deleted,
    and the HUD says so. Chat history therefore persists too;
    secret-shield redaction applies on write, and the
    memory-disable switch still applies. Conversation-history
    retention/pruning is not built yet.
20. **Pre-vision gate is a title heuristic (v0.14.9)** -
    before any screenshot capture/upload (explicit vision,
    LIVE WATCH, GUI planning) the foreground window title
    is checked locally; a sensitive title (banking/password/
    OTP/payment/Easypaisa/JazzCash-type wallets) blocks the
    capture entirely. But it is NOT OCR: a clean title can
    still hide sensitive content in the frame, and the
    vision prompt's never-read-secrets rule is the second
    layer, not a guarantee. Keep banking windows closed
    while LIVE WATCH is on.
