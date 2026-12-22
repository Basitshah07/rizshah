# RIZSHAH Known Issues (honest list)

Updated 2026-12-22, v0.10.0. Nothing here is hidden from Basit.

## Not yet verified on Basit's Windows laptop

1. **HUD GUI** — PySide6 window code is syntax-checked only; no
   PySide6/display on the build server. Animations, layout and the
   approval popup need a first visual check on the laptop.
2. **Windows app discovery** (registry / Program Files), **Windows
   clipboard** (ctypes), **Win32 window listing**, **pyautogui**
   click/type/scroll — platform-guarded code, mock-tested logic only.
3. **Voice audio** — real microphone capture, faster-whisper
   transcription, Edge TTS playback and the Roman Urdu voice have not
   been heard yet. The mocked loop is tested end to end.
4. **OCR** — Tesseract binary path untested; screen explanation logic
   is mock-tested.
5. **Windows Task Scheduler registration** — XML generation tested;
   `schtasks` registration unverified.
6. **FastAPI server mode** — code present, FastAPI not installed on
   the build server; the stdlib dev server is the tested path.

## Functional limits (by design or pending)

7. **Safe close** — `close_application` honestly refuses; unsaved-work
   detection is not implemented, so RIZSHAH will not force-kill apps.
8. **Unknown apps refused** — opening apps outside the allowlist /
   discovery results is refused rather than guessed.
9. **Offline AI quality** — without Ollama or an API key, chat is
   rule-based and limited; it says so instead of faking intelligence.
10. **Live web search** — DuckDuckGo HTML provider is free/no-key but
    the remote page can change or rate-limit; failures are reported,
    results are never invented. Live behaviour unverified offline.
11. **PDF reading** needs optional PyMuPDF (`pip install PyMuPDF`);
    without it RIZSHAH refuses honestly. DOCX/XLSX/PPTX work via
    stdlib fallback with zero installs.
12. **Document summary/Q&A is extractive** — sentences from the
    document itself, no abstractive rewriting without an LLM.
13. **Automations do not run while RIZSHAH is closed** — by design
    (no hidden background tasks). Due items run on next launch/runner
    invocation and are reported. Windows Task Scheduler integration
    is the future route for wake-up runs, pending laptop verification.
14. **Tool timeout caveat** — a timed-out tool thread cannot be
    force-killed in Python; the task is reported failed and audited,
    but a mutating action should be checked before retrying.
15. **DNS-rebinding** — web fetch blocks localhost/private IP literals;
    a public hostname resolving to a private address is not defended
    against yet.
16. **Installer** — no `.exe` yet. Phase 11 provides the PyInstaller
    spec, build scripts and a GitHub Actions workflow; the real build
    + clean-machine test still need Windows (see INSTALLATION_GUIDE).
    Unsigned builds may trigger SmartScreen warnings.
