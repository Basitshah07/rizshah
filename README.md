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

**Status (2027-01-02): v0.14.9, 415 unittest (1 skipped).** This
repo is public and pushed; Windows builds are produced by GitHub
Actions on every push (PyInstaller one-folder build, unsigned —
SmartScreen "More info -> Run anyway" expected). Basit has run
builds up to v0.14.1 on his laptop (HUD renders, Groq brain
connects, voice/screen feedback given); v0.14.2-v0.14.9 changes
(secret shield, wake word, tray + autostart, wake routing,
single-instance lock, scheduler tick, daily quota ledger,
persistent database, pre-vision sensitive gate) are
test-verified here but
**laptop-unverified** until his post-papers install. Wake-word
matching ("Riz" / "Rizshah") + activation gate landed in v0.14.3;
system-tray background mode + Windows autostart (default OFF,
Settings toggle) landed in v0.14.4; v0.14.5 wired the wake gate
into the tray listener (hidden in tray, only "Riz"/"Rizshah"
wakes RIZSHAH; HUD open stays always-listening); v0.14.6 added a
single-instance lock and a 60s scheduler tick so due
reminders/automations fire while RIZSHAH is open (Level 2+
actions still queue for approval, never auto-run); v0.14.7
added a daily self-imposed AI budget ledger (90 calls/day
Karachi time for the free provider; non-essential calls —
LIVE WATCH vision, result phrasing, connection test — are
refused first so real commands keep a reserve; it is
RIZSHAH's own limit, not Groq's verdict, and local fast-path
commands are never blocked). Wake
detection is still transcript-based via Groq Whisper;
local/offline detection is the next piece — see
`docs/IDEAL_ASSISTANT_GAPS.md`. Note honestly: if the app is
fully closed with no tray process, it cannot hear a wake word.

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
  automation refused even with approval; since v0.14.9 the
  foreground window title is also checked locally before any
  screenshot capture/upload on the vision, LIVE WATCH and GUI
  planning paths - a title heuristic, not OCR, so a clean
  title can still hide sensitive content), UI click/type/scroll as Level 3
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
  GitHub Actions Windows workflow (live in this repo; builds the
  .exe on a Windows runner on every push and uploads it as the
  `RIZSHAH-windows` artifact), first-run setup logic (approved
  folders, language, voice checklist) and bilingual
  `docs/INSTALLATION_GUIDE.md` + `docs/USER_GUIDE.md`.

## What does NOT work yet (honest list)

- **Windows build:** the .exe IS built by GitHub Actions
  (one-folder PyInstaller build, unsigned). It is not a signed
  one-click installer, and a clean-machine install test is still
  pending; keep the extracted folder together and run
  `RIZSHAH.exe` inside it.
- **HUD GUI verification:** Basit has seen the HUD render on his
  laptop (v0.12+). Newer surfaces (tray menu, wake states,
  single-instance message, scheduler bubbles) are code +
  mocked tests only until his next laptop install.
- **LLM chat quality:** Groq free is the live default with
  Basit's own key (connected on his laptop); reply quality in
  Roman Urdu is his to judge. Offline provider is honestly
  limited; Ollama is code + mocked tests only.
- **Voice audio:** always-listening VAD + Groq Whisper + edge-tts
  are built and mock-tested; real mic accuracy, barge-in and
  wake-word accuracy on Basit's laptop/room are unverified.
- **Screen intelligence:** LIVE WATCH + vision + approval-gated
  GUI clicks are built and mock-tested; click accuracy, real OCR
  (Tesseract binary) and Win32 window listing are unverified
  until Basit's Windows laptop.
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

### v0.14.3 — wake word matcher + activation gate (2026-12-28)

- "Riz" / "Rizshah" wake words: whole-token matching at the start
  of an utterance (greetings like "Oye Riz" / "Hey Riz" allowed,
  Urdu-script forms too). "Riz, Chrome kholo" runs the command
  after the wake word; "Riz" alone answers "Ji Basit, sun raha
  hoon" locally — no LLM, no quota. False positives guarded:
  "rizq", "Rizwan" and mid-sentence name mentions never wake it.
- Activation gate state machine (disabled / sleeping / awake /
  paused): while sleeping only the wake word is acted on and
  everything else is ignored, never processed; awake expires
  after 30s idle or on "so jao"; pause is a full privacy mute.
- Honest status: this is tested transcript logic (17 new tests).
  At v0.14.3 local/offline wake detection, tray mode and
  autostart were not built yet (tray + autostart landed in
  v0.14.4, wake routing in v0.14.5; local/offline detection is
  still pending). Wake accuracy on a real mic is
  laptop-unverified. If the app is fully closed with no tray
  process, it cannot hear anything.

### v0.14.4 — system tray + Windows autostart (2026-12-29)

- System-tray background mode: closing the HUD hides it to the
  tray and RIZSHAH keeps listening (one-time tray notice says
  so); tray menu has Open, Pause/Resume listening, and Quit —
  Quit is the one true exit. If no tray exists on the system,
  closing really closes; no hidden stranded process.
- Windows autostart (HKCU Run key, current user, no admin):
  OFF by default, turned on only by Basit's Settings toggle.
  It launches RIZSHAH with `--tray` at login (resident +
  listening, HUD hidden). Success is claimed only after the
  registry reads back the wanted state; a stale entry from an
  old folder is reported as stale, not as working.
- Settings gained both toggles with the honest limit in plain
  Roman Urdu: fully closed with no tray process = cannot hear
  anything. 14 new tests (fake registry; no real registry
  touched). Tray rendering, real registry write and wake
  accuracy on a real mic remain laptop-unverified.

### v0.14.5 — wake gate wired into tray listener (2026-12-30)

- Hidden in tray (close-to-tray or autostart `--tray`), RIZSHAH
  now sleeps: only "Riz"/"Rizshah" wakes it — HUD shows, a
  command after the wake word ("Riz, Chrome kholo") runs, wake
  word alone answers "Ji Basit, sun raha hoon". Other room
  speech is ignored completely: no bubble, no queue, no brain,
  no storage. "Rizshah ruk jao" still stops; "so jao" with the
  HUD open sleeps back into the tray (no tray = stays awake and
  says why, never strands a hidden process).
- HUD open is unchanged always-listening (v0.14.1): speech is
  the command, no wake word needed. Settings toggle (default
  ON) can turn wake routing off, restoring tray any-speech
  commands. Tray tooltip shows the real sleeping/awake state.
- Honest limit, in Settings and docs: wake detection is still
  transcript-based, so in tray mode a speech segment goes to
  Groq Whisper (Basit's own key, nothing saved) before the wake
  word is checked. Local/offline detection — audio staying on
  the laptop until the wake word — is the next piece, not done.
  15 new tests; mic/wake accuracy laptop-unverified.

### v0.14.6 — monitor fixes: single-instance + scheduler tick (2026-12-31)

- Push manifest regenerated: 8 files that existed locally but
  were missing from the manifest (autostart, wake word/routing,
  IDEAL_ASSISTANT_GAPS, v0.14.2-v0.14.5 tests) are now included,
  so a fresh clone actually contains the code the HUD imports.
- Single-instance lock (QLockFile in the app-data dir): a second
  launch no longer starts a second mic listener/tray — a human
  double-click gets a plain Roman Urdu message, an autostart
  `--tray` second launch exits silently. Lock failure fails
  open so the guard can never brick the app.
- Scheduler tick in the HUD: every 60s (plus once shortly after
  startup) due reminders are shown + spoken and due automations
  run through the existing safety rules — only LOW-risk
  pre-approved actions execute; Level 2+ actions queue for
  Basit's approval and are never auto-executed.
- Docs truth pass (this README + KNOWN_ISSUES): stale
  "installer not built / nothing pushed" lines removed,
  version/test counts corrected, laptop-unverified items
  labelled. Provider User-Agent now derives from the package
  version so it cannot go stale again.
- 13 new tests (384 total, 1 skipped). Tray/lock/tick behaviour
  on Basit's laptop remains unverified until his install.

### v0.14.7 — daily AI budget ledger (2026-12-31)

- Monitor P1: no quota counter existed, so tray speech, LIVE
  WATCH vision and the second result-phrasing brain call could
  silently burn the free tier (~100 Groq requests/day shared)
  and Basit would learn only from raw 429s.
- New `rizshah/ai/quota.py`: persistent per-provider daily
  ledger (counts only, no key material) in the config dir,
  Asia/Karachi rollover, categories brain/whisper/vision/test,
  counted at the two provider choke points. Budget 90/day for
  the free provider only (paid Grok uncapped, offline never
  counts). From 70% used, non-essential calls (LIVE WATCH
  vision, result phrasing, connection test) are refused first
  with local fallback; essential chat/Whisper/explicit vision
  run to the hard budget, then refuse in plain Roman Urdu
  saying it is RIZSHAH's own limit, not Groq's. Fast-path
  local commands never touch the ledger. Corrupt ledger fails
  open with an honest note. `ai_status` now carries the quota
  status line.
- `docs/SECURITY.md` corrected: microphone is always-listening
  (v0.14.1) + tray wake routing (v0.14.5), not push-to-talk.
- 13 new tests (397 total, 1 skipped). Laptop behaviour of
  v0.14.2-v0.14.7 remains unverified until Basit's install.

### v0.14.8 — persistent database for the HUD (2027-01-01)

- Monitor P0 (new find): the shipped HUD built `Rizshah()` with
  no `db_path`, so it ran on an in-memory database — memory,
  reminders, automations, conversations, task/approval state
  and approved folders all vanished on Quit/restart/login,
  even though the library supported SQLite persistence.
- Fix: `database_path()` in `rizshah/ai/config.py` (beside
  config.json, `%APPDATA%\RIZSHAH\rizshah.db` on Windows); the
  HUD now passes it. The `Rizshah()` in-memory default stays
  for tests/CLI isolation.
- Corrupt/unreadable database never bricks startup: the bad
  file is renamed aside (`rizshah.db.corrupt-<timestamp>`,
  never deleted), a fresh one starts, and the HUD shows one
  honest Roman Urdu bubble. If the folder is unwritable, it
  falls back to in-memory for that session and says memory
  will not persist.
- 6 new tests (403 total, 1 skipped): path location, memory +
  reminder + approved folders surviving a new instance,
  corrupt-file recovery, unwritable fallback, HUD wiring.
  Laptop behaviour of v0.14.2-v0.14.8 remains unverified
  until Basit's post-papers install.

### v0.14.9 - pre-vision sensitive gate (2027-01-02)

- Monitor P0: until now only the question text was checked
  before a screenshot went to Groq - a banking page in front
  of a plain "screen dekho", a LIVE WATCH change, or a GUI
  action plan uploaded the whole frame unchecked.
- Fix: the foreground window title is checked locally BEFORE
  any capture on all three paths (`foreground_window_title`
  via Win32 ctypes; Easypaisa/JazzCash/NayaPay/SadaPay/
  Meezan/Raast titles included, RAASTA does not trip it). A
  sensitive title means no screenshot is taken, nothing is
  sent, zero quota spent, and LIVE WATCH forgets its last
  frame and resumes by itself when the window closes.
  Honest limit: title heuristic, not OCR - a clean title can
  still hide sensitive content; non-Windows cannot read the
  title and proceeds (stated, never faked).
- Monitor P0b: `MemoryStore` now closes its sqlite connection
  when schema init fails on a corrupt file - an open handle
  blocks renaming the corrupt DB aside on Windows (sharing
  violation), the likely cause of the failed Windows Actions
  build on v0.14.8 while Linux tests passed.
- 12 new tests (415 total, 1 skipped). Laptop behaviour of
  v0.14.2-v0.14.9 remains unverified until Basit's
  post-papers install.
