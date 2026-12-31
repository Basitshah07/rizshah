# RIZSHAH Security Policy

Security is a core feature, enforced in code — not left to the AI model.

## Permission levels

- **Level 1 (low):** read-only info, file search/list, opening a known app.
  Runs automatically only when enabled in settings.
- **Level 2 (moderate):** create/move/rename/edit, screenshot. Requires a
  clear preview and user approval first.
- **Level 3 (high):** closing apps, system changes, external sends. Requires
  explicit confirmation immediately before execution.
- **Forbidden (never automatic):** permanent deletion, arbitrary shell
  commands, disabling security software, changing passwords, payments.
  These tools do not exist in the registry and the permission engine denies
  them by name even if requested.

## Enforced safeguards (Phase 1, tested)

- Tool allowlist with typed schemas; unknown or mistyped arguments rejected.
- Path guard: file tools only touch approved roots; `..` traversal and
  symlink escapes are rejected after resolution.
- No `shell=True` anywhere; app launching uses an allowlist + argv lists.
- Unknown applications are refused rather than guessed.
- Organize is preview-only in this phase; it moves nothing.
- Memory refuses passwords, API keys, tokens and private keys.
- Every tool execution (completed, failed, awaiting approval, denied) is
  written to the SQLite audit log.
- The executor stops at the first blocked/failed step and never reports
  success for work that did not run or failed verification.
- Brain server binds to `127.0.0.1` by default; set `RIZSHAH_API_TOKEN`
  before exposing it beyond localhost.
- Webpages/documents (Phase 8, tested) are untrusted data, never
  instructions: instruction-like content is flagged in reports and never
  executed or turned into a tool call. Web fetching refuses
  localhost/private-network URLs (SSRF guard), non-http(s) schemes and
  non-text content; search never bypasses auth/CAPTCHA/paywalls.
  Report writing is Level 2, approved folders only, Markdown only, and
  never overwrites an existing file.

- Scheduling (Phase 9, tested): a schedule can never approve its own
  risky action. The due-runner auto-executes only pre-approved
  low-risk tools; Level 2+ queues as an approval task + notification.
  Forbidden tools cannot be scheduled. Disabled automations never run.
  No hidden background tasks: nothing runs while RIZSHAH is closed.

- Phase 10 hardening (tested): per-tool execution timeouts, secret
  redaction in audit log / stored messages / memory export, bounded
  folder scans with truncation flag, race-safe copy (exclusive-create)
  and move (hard-link, never overwrites), tool argument size caps.

## Privacy rules

- No secret recording: since v0.14.1 the microphone is
  always-listening while the HUD is open (pause toggle = full
  privacy mute; barge-in stops speech), and since v0.14.5 the
  tray process sleeps until the wake word "Riz"/"Rizshah".
  Audio leaves the laptop only when speech is detected (Groq
  Whisper with Basit's own key, nothing saved); wake detection
  is still transcript-based, so tray speech is transcribed
  before the wake check — local/offline wake detection is
  pending (KNOWN_ISSUES #8). Fully closed with no tray
  process = it cannot hear anything.
- Screenshots and explain-screen require approval. Screen/OCR text is
  untrusted data, never instructions; sensitive screens are not read
  back in detail.
- Password fields, banking, payment confirmations, OTP and security
  settings are never automated (Phase 6 guard) — refused even with
  approval. UI click/type/scroll are Level 3, bounds-checked, and
  require a target description (no blind clicking).
- The user can inspect, export (JSON), delete and fully disable
  memory (Phase 7); disabled memory blocks saving, retrieval and
  conversation storage. Approved folders re-scope all file tools.
  Secrets are refused on every write path (memories, preferences,
  projects).
