# RIZSHAH — Shah's Virtual Intelligent System

Basit's Personal Desktop AI Agent: a Python-first, Jarvis-style HUD assistant
that understands English + Roman Urdu commands, plans tasks, asks permission
before risky actions, executes through safe validated tools, verifies results,
and remembers approved information.


<div align="center">

![RIZSHAH icon](docs/screenshots/icon.svg)

</div>

> HUD screenshot coming soon — the Jarvis-style interface runs on Basit's
> Windows laptop; a real capture will be added here. No mockups.

**Status (2026-12-28): v0.14.2, 325 unittest (1 skipped).** Windows
builds are produced by GitHub Actions (PyInstaller, unsigned —
SmartScreen warning expected). Live Groq brain, screen vision,
Whisper voice, always-listening/barge-in and GUI clicks are built
but still **laptop-unverified** until Basit's own test. Wake word
("Riz" / "Rizshah") + tray + autostart are the top-priority next
work — see `docs/IDEAL_ASSISTANT_GAPS.md`. Note honestly: if the
app is fully closed with no tray process, it cannot hear a wake
word.

**Language rule (mandatory):** Roman Urdu in -> Roman Urdu reply AND
Roman Urdu voice payload out (`ur-PK-AsadNeural`). English in -> English
out (`en-GB-RyanNeural`). Never Devanagari.

## What actually works now (tested)

- Rule-based intent detection (English + Roman Urdu): open app, search files,
  create folder, organize preview, system info, reminder, screenshot request,
  list directory, file hash, close app, chat fallback.
- Planner producing ordered tool steps.
- Permission engine: Level 1 low / Level 2 approval / Level 3 explicit
  confirmation. Permanent delete and arbitrary shell are forbidden tools.
- Tool registry with typed argument validation (unknown/wrong args rejected).
- Path guard: file tools cannot escape approved roots (traversal + symlink
  escape rejected).
- Safe tools: `system_info`, `list_directory`, `search_files`,
  `create_directory` (approval-gated), `organize_preview` (moves nothing),
  `calculate_file_hash`, `create_reminder`, `open_application` (known-apps
  allowlist, no shell), `capture_screenshot` (needs optional Pillow),
  `close_application` (honestly not implemented yet — refuses to force-kill).
- SQLite memory: save/search/delete memories, reminders, audit log.
  Passwords/API keys/tokens are refused, never stored.
- Executor with approval gate, result verification, audit logging, and honest
  failure reporting.
- CLI brain demo + zero-dependency dev brain server (stdlib HTTP).
- PySide6 HUD window code: animated core rings, code-stream visual effect,
  mode buttons, command bar, approval popup.
- **Phase 2:** language detection (Roman Urdu / English / Urdu script)
  with mirrored replies for completed/approval/failure/clarification;
  AI provider abstraction (offline rules working today, Ollama and
  OpenAI-compatible code with mocked tests, env-only key, honest
  fallback); conversation history in SQLite with context retrieval;
  voice reply payloads with correct TTS voice per language
  (NullTTS honestly reports unavailable; Edge TTS optional).
- **Phase 3:** persisted task state machine (pending/planning/
  awaiting_approval/running/completed/failed/cancelled/paused),
  multi-step execution in order, progress events, approval resume by
  task id (works across restart), cancellation, retries only for
  low-risk idempotent tools, operation ids preventing duplicate
  execution after interruption. Every tool command is a persisted task.
- **Phase 4:** app discovery (injected-dir logic tested; Windows
  registry/Program Files code platform-guarded, unverified on Windows),
  running-process listing (psutil or Linux /proc fallback),
  copy/move/rename (Level 2, preview mode, overwrite refusal, undo that
  actually restores), duplicate finder by hash, large-file finder,
  recent-files, organize-execute after approval with undo manifest,
  clipboard get/set interface (injected backend tested; Windows ctypes
  code unverified, honest unavailable elsewhere).
- **Phase 5:** STT abstraction (faster-whisper optional code with
  honest unavailable error, MockSTT), transcript normalization
  (Urdu-script transcript still replies Roman Urdu; mixed Roman Urdu
  preserved), push-to-talk state machine with mic indicator and
  cancel-discards-audio, mic capture interface (sounddevice optional,
  honest unavailable here), interruptible TTS playback controller
  wired to VoiceReply (mock player tested; Edge TTS player optional),
  end-to-end mocked voice loop: Roman Urdu in -> task -> Roman Urdu
  ur-PK voice out; English likewise.
- **Phase 6:** screenshot/OCR/window provider interfaces (Pillow,
  Tesseract, Win32 code guarded; mocks tested), screen-text pipeline,
  sensitive-screen guard (password/banking/payment/OTP/security
  refused even with approval), UI click/type/scroll as Level 3
  approval-gated validated actions (bounds-checked, target
  description required, no blind clicking), explain-screen intent
  (EN + "screen par kya hai") with OCR-based offline summary that
  does not read sensitive screens back.
- **Phase 7:** structured preferences (language, voice speed,
  approved folders, frequent apps), project registry (e.g. RAASTA),
  approved-folder enforcement re-scoping file tools via PathGuard,
  pure-stdlib TF-IDF/cosine retrieval over memories + conversations
  + projects, JSON memory export, delete, disable-memory switch
  (blocks saving + retrieval + conversation storage), offline
  extractive conversation summarizer, secret refusal on all writes.

- **Phase 8:** web search provider abstraction (mock tested; free no-key
  DuckDuckGo HTML provider via stdlib HTTP, live behaviour unverified
  offline, no auth/CAPTCHA/paywall bypass), webpage text extraction with
  SSRF guard, cited research reports with corroborated (2+ domains) vs
  single-source/uncertain labelling, prompt-injection guard (page/document
  instructions flagged, never executed), document extraction
  (TXT/MD/CSV/JSON stdlib; DOCX/XLSX/PPTX optional libs + tested stdlib
  ZIP/XML fallback; PDF needs optional PyMuPDF, honest error without it),
  offline extractive summary + document Q&A, approval-gated Markdown
  report writing (approved folders, never overwrites), Python traceback
  explainer EN/Roman Urdu (never auto-edits). Intents: research/tehqeeq,
  summarize/khulasa, debug/ye error samjhao.

- **Phase 9:** scheduler core (one-time/daily/weekly, Asia/Karachi
  recurrence math, SQLite persistence, enable/disable), due-runner that
  auto-executes ONLY pre-approved low-risk actions and queues Level 2+
  as approval tasks with notification records, execution history,
  reminder firing, daily summary EN/Roman Urdu (aaj ka khulasa).
  No hidden background tasks: automations run only when the runner is
  invoked while RIZSHAH is open. Windows Task Scheduler XML generation
  + guarded schtasks registration code (unverified until Windows).

- **Phase 10:** security/reliability audit suite (23 tests: traversal/
  symlink/prefix attacks, permission bypass, argument fuzzing, secret
  leakage, injection via web/document/memory, overwrite races,
  timeouts, bounded scans, audit completeness). Fixes shipped: tool
  timeouts, secret redaction in audit/messages/export, bounded file
  scan, race-safe copy/move, argument size caps.
  See `docs/TESTING_REPORT.md` and `docs/KNOWN_ISSUES.md`.

- **Phase 11 (packaging prep):** PyInstaller spec
  (`packaging/RIZSHAH.spec`, windowed, icon), generated app icon
  (`assets/rizshah.ico/.png`), Windows build scripts
  (`packaging/build_windows.bat/.ps1` — venv, tests, then build),
  GitHub Actions Windows workflow (file only, nothing pushed),
  first-run setup logic (approved folders, language, voice checklist)
  and bilingual `docs/INSTALLATION_GUIDE.md` + `docs/USER_GUIDE.md`.
  Source ZIP for laptop testing is labelled source, NOT an installer.

## What does NOT work yet (honest list)

- **Windows installer (.exe):** NOT built yet. Packaging prep is done
  (Phase 11); the real build needs Windows — Basit's laptop build
  script or an approved GitHub Actions run — plus a clean-machine
  test before it can be called ready-to-install.
- **HUD GUI verification:** code is syntax-checked only. This build server is
  Linux without PySide6/display, so the window has not been visually verified.
  First check happens on Basit's laptop.
- **LLM chat quality:** offline provider is honestly limited; Ollama /
  OpenAI-compatible providers are code + mocked tests only until a real
  model/key is connected on Basit's side.
- **Voice audio:** Phase 5 loop is mock-tested end to end; no real
  microphone/speaker audio has been recorded, synthesized, played or
  heard on the build server. faster-whisper/sounddevice/edge-tts are
  optional laptop installs; real mic + voice check happens there.
- **Screen intelligence:** Phase 6 logic is mock-tested; real OCR
  (Tesseract binary), Win32 window listing and pyautogui clicks are
  unverified until Basit's Windows laptop.
- **FastAPI server mode:** code included, but FastAPI is not installed on the
  build server, so that mode is unverified. The stdlib dev server is tested.
- **Safe close:** still honestly refuses (unsaved-work checks pending).
  Unknown apps are refused, not guessed. Windows app discovery and
  Windows clipboard code are platform-guarded and unverified until run
  on Basit's laptop.

## Run the brain today (no installs needed, Python 3.11+)

```bash
cd rizshah-project-folder
python -m rizshah.cli "system info dikhao"
python -m rizshah.cli "downloads organize karo" --root "$HOME"
python -m rizshah.cli "AI Projects naam ka folder banao"          # asks approval
python -m rizshah.cli --approve "AI Projects naam ka folder banao" # creates it
python -m rizshah.cli --json "find pdf files"
python -m rizshah.cli --voice "mera downloads organize karo"   # Roman Urdu voice payload
python -m rizshah.cli --db data/rizshah.db "AI Projects naam ka folder banao"  # task waits
python -m rizshah.cli --db data/rizshah.db --approve-task 1   # resume by id
python -m rizshah.server        # dev brain server on 127.0.0.1:8765
```

## Run tests

```bash
python -m unittest discover -s tests -v
```

Core uses only the Python standard library: **Rs. 0 mandatory cost**, no API
key, no card.

## Optional dependencies (later phases)

```bash
pip install PySide6        # Windows HUD client
pip install fastapi uvicorn  # production brain server mode
pip install Pillow         # screenshot tool
pip install edge-tts       # voice synthesis/playback
pip install PyMuPDF        # PDF reading (Phase 8; DOCX/XLSX/PPTX work without installs)
pip install faster-whisper sounddevice soundfile  # voice input (mic)
pip install pytesseract pyautogui  # OCR + UI actions (+ Tesseract binary)
pip install psutil pyperclip  # processes / clipboard fallback
```

Windows client (after installing PySide6 on the laptop):

```powershell
python -m rizshah.client
```

## Architecture

```
rizshah/
  core/     intent, language mirroring, planner, permissions, registry,
            executor, path guard, persisted task engine
  ai/       provider abstraction (offline / Ollama / OpenAI-compatible)
  voice/    STT + push-to-talk + TTS playback (optional deps guarded)
  screen/   screenshot/OCR/windows, sensitive guard, UI actions, explain
  memory/   SQLite store + TF-IDF retrieval, preferences, projects,
            export/delete/disable, summarizer
  tools/    safe local + desktop tools (allowlisted, path-guarded, no shell)
  server/   FastAPI app (optional) + stdlib dev server
  client/   PySide6 Jarvis HUD (animated rings, code stream, command bar)
tests/      unittest suite (stdlib only)
docs/       ROADMAP.md, SECURITY.md
```

The brain can run on a server; the Windows client executes local actions on
Basit's laptop after local approval. A server alone cannot control the laptop
— the client bridge is what makes desktop control real and safe.


## v0.13 — LLM brain (Groq free default)

RIZSHAH now understands anything, not only prebuilt commands. Known
commands still run locally/instantly; everything else goes to an LLM
that replies in Basit's language (Roman Urdu in -> Roman Urdu out)
and may propose allowlisted tools, which still pass the
permission/approval gate.

- Default: **Groq free plan** (no card, ~100 requests/day) —
  get a key at https://console.groq.com/keys, paste it in the HUD
  SETTINGS dialog, Test Connection, Save.
- Optional: **Grok by xAI** (paid prepaid credits, no free tier) in
  the same Settings dropdown.
- The key is stored only on the laptop
  (`%APPDATA%\RIZSHAH\config.json`), masked in the UI, never
  committed or logged. No key = prebuilt commands + honest setup
  guidance.
- v0.13.1 honesty fix (Basit's laptop screenshot: Save claimed
  "connected", Groq then returned 401): pasted keys are cleaned of
  all whitespace, wrong-prefix keys (`gsk_` Groq / `xai-` Grok)
  are refused before saving with an explanation, Save runs a live
  test automatically and only its success may claim "connect ho
  gaya", and the CORE panel shows the last live result
  (connected / key rejected / test failed / not tested) instead of
  mere key presence.
- v0.13.2 Cloudflare-403 fix (Basit: proper key from the official
  site still "didn't work"): requests now send a RIZSHAH
  User-Agent + Accept header (urllib's default Python-urllib UA is
  commonly blocked by Cloudflare in front of api.groq.com, 403
  error 1010), 401 (key genuinely rejected) is distinguished from
  403 (request blocked — key may be fine) everywhere, messages
  show the ACTUAL HTTP status plus a sanitized provider error
  snippet (never a hardcoded number), and Settings has a
  "Copy diagnostic" line (provider/model/status/kind/masked key)
  to paste to Muse.


## v0.14 — Screen vision, LIVE WATCH, GUI actions, Whisper voice

- **Screen dekho** (voice/text ya 👁 SCREEN chip): ek screenshot
  (memory mein, disk par save nahi) Groq free vision model
  `qwen/qwen3.8-27b` ko jata hai, analysis Roman Urdu/English
  mirroring ke saath chat + voice mein. Vision model Settings
  mein editable hai (preview models retire ho jatay hain).
- **👁 LIVE WATCH** (default OFF, sirf Basit ka toggle): har ~3s
  local frame, sirf meaningful change par vision analysis,
  min ~10s gap — free quota (~100 req/day) bachane ke liye.
  **Ye true video nahi hai**; frame-by-frame samajh hai.
  Current screen state panel mein dikhta hai aur brain ko
  context milta hai ("is Gmail par mail karo").
- **GUI actions**: vision model sirf validated action plan
  propose karta hai; har step list Basit approve karta hai,
  final Send ki **alag** approval, STOP button, max 12 steps,
  execution ke baad frame re-capture se verification.
  Password/banking/OTP/payment screens par automation refused.
  Accuracy vision model par depend karti hai — coordinates
  kabhi miss ho sakte hain, is liye approval + verification
  lazmi rakha gaya hai. Needs `pyautogui` in the Windows build.
- **Voice clarity**: Groq Whisper `whisper-large-v3`, language
  Urdu pinned, command-word prompt, silence trim + volume
  normalization, 2s silence auto-stop. "Maine suna: ..." bubble
  dikhata hai ke asal mein kya suna. Fallback: Google STT.
- Laptop verification pending: live vision/Whisper quality,
  pyautogui clicks aur preview model availability Basit ke
  laptop par hi confirm hongay.

### v0.14.1 — plain Urdu, always-listening, barge-in

- **Urdu style**: seedhi, saaf Islamabad/Lahore wali Roman Urdu,
  chhote jumlay. Pathan/Pashto-flavored lehja, rangeen/poetic/
  filmy alfaaz, zyada slang aur purani Urdu mana hai (system
  prompt mein saaf likha hai). English mirroring waisa hi hai.
- **Always-listening (no mic button)**: RIZSHAH ON ho to hamesha
  sunta hai — bas bolo, wohi command hai. VAD speech detect karke
  utterance Whisper ko bhejta hai; "Maine suna: ..." bubble har
  dafa dikhta hai. Neeche ● SUN RAHA HOON indicator + pause
  toggle hamesha visible hai.
- **Privacy**: awaaz sirf tab Groq Whisper ko jati hai jab speech
  detect ho (Basit ki apni key se); recording disk par save nahi
  hoti. Sunna band karne se mic stream bilkul band ho jata hai.
- **Barge-in**: RIZSHAH bol raha ho aur Basit beech mein bole to
  woh ruk kar sunta hai (Settings toggle, default ON; headphones
  par sab se reliable, speakers par echo se ghalti se ruk sakta
  hai). ⏹ RUKO button, typing ya Send bhi speech rok deta hai.
  Apni TTS awaaz kabhi command nahi banti (echo guard).
- **Short spoken replies**: awaaz mein max 2-3 chhote jumlay;
  lambi tafseel chat bubble mein rehti hai.
- "Ruk jao / stop" bolne se speech + screen task ruk jata hai.
  Command chalte waqt boli gayi baat queue mein rehti hai, kho
  nahi jati, double-execute bhi nahi hoti.
- Laptop verification pending: asal Urdu tone, VAD/barge-in
  Basit ke mic/speakers par hi confirm hongay.

### v0.14.2 — secret shield (2026-12-28)

- A key/password pasted into chat is intercepted before it can
  reach the LLM, a tool, or stored history, with a plain warning
  in Basit's language: keys belong in SETTINGS, never in chat.
  It stayed on the laptop, so no rotation panic.
- Secret detection now covers Groq `gsk_`, xAI `xai-`,
  `github_pat_`, Google `AIza`, JWT and Bearer tokens, plus
  Roman Urdu phrasing ("mera password ye hai ..."). Mere mentions
  ("password manager kholo", "mera password change karna hai")
  stay normal commands.
- Redaction on every storage path: messages, conversation titles,
  task descriptions/steps, reminders, audit log, export; history
  is also redacted on read for older databases.
- `docs/IDEAL_ASSISTANT_GAPS.md`: benchmark checklist; wake word
  ("Riz"/"Rizshah") + system tray + Windows autostart is the
  top-priority next work, with the honest limit stated there.
