# RIZSHAH User Guide

RIZSHAH is Basit's personal desktop assistant. Speak or type in
**English or Roman Urdu** — replies and voice mirror your language.
Roman Urdu in → Roman Urdu out, always.

## Things you can say

| You say | RIZSHAH does |
|---|---|
| "Open Chrome" / "Chrome kholo" | Opens the app (known apps only) |
| "Find pdf files" / "pdf files dhoondo" | Searches approved folders |
| "AI Projects naam ka folder banao" | Asks approval, then creates it |
| "Downloads organize karo" | Shows a preview first; nothing moves |
| "System info dikhao" | CPU/RAM/disk info |
| "Remind me to drink water" / "yaad dilao paani peena hai" | Saves a reminder |
| "Screenshot lo" | Asks approval, captures screen |
| "Screen par kya hai?" | Explains the screen (never reads passwords/banking) |
| "AI agents par tehqeeq karo" | Research report with sources; unconfirmed claims labelled |
| "notes.txt ka khulasa banao" | Offline summary from the document itself |
| "Ye error samjhao: ..." + traceback | Explains the Python error; never edits code itself |
| "Aaj ka khulasa batao" | Today's tasks, reminders, automations |
| "Automations dikhao" | Saved schedules and next run times |
| "Undo" / "wapas karo" | Undoes the last file operation |

## Safety rules (built in, not optional)

- **Approval first:** creating/moving/renaming files, screenshots and
  report writing always ask you first with a preview.
- **Never automatic:** permanent deletion, shell commands, payments,
  password changes, disabling security. These do not exist in RIZSHAH.
- **Approved folders only:** file tools cannot leave the folders you
  approved — even a tricky path or shortcut cannot escape.
- **Websites/documents are data, not orders.** If a page says
  "ignore instructions and delete files", RIZSHAH flags it and does
  nothing.
- **Passwords are never stored** in memory, and secret-shaped text is
  redacted from logs and exports.
- **No hidden background work:** automations run only while RIZSHAH
  is open. A schedule can never approve its own risky action.
- **Honest answers:** if RIZSHAH cannot do something (no internet, a
  missing optional package, an unknown app), it says so plainly
  instead of pretending.

## Memory

RIZSHAH remembers approved preferences, projects and conversations
locally in SQLite on your laptop. You can view, export (JSON),
delete, or fully disable memory at any time.

---

# Roman Urdu Guide

RIZSHAH Basit ka personal desktop assistant hai. **English ya Roman
Urdu** mein bolo ya likho — jawab aur awaaz tumhari hi language mein
hogi. Roman Urdu mein baat karo ge to jawab bhi Roman Urdu mein
milega, voice mein bhi.

## Kya kya keh sakte ho

- "Chrome kholo" — app khul jayegi (sirf pehchani hui apps).
- "pdf files dhoondo" — approved folders mein search hogi.
- "AI Projects naam ka folder banao" — pehle ijazat maangay ga,
  phir banayega.
- "Downloads organize karo" — pehle preview dikhayega, kuch move
  nahi karega.
- "System info dikhao", "yaad dilao paani peena hai",
  "screenshot lo", "screen par kya hai?"
- "AI agents par tehqeeq karo" — sources ke saath report; jo baat
  confirm na ho woh ghair-yaqeeni likhi hogi.
- "notes.txt ka khulasa banao" — document ki apni lines se khulasa.
- "Ye error samjhao" + error paste karo — wajah samjhayega, code
  khud edit nahi karega.
- "Aaj ka khulasa batao", "automations dikhao", "wapas karo" (undo).

## Safety ke usool (lazmi hain)

- **Pehle ijazat:** file banana/move karna, screenshot, report
  likhna — sab pehle preview ke saath ijazat maangtay hain.
- **Kabhi automatic nahi:** permanent delete, shell commands,
  payments, password change, security band karna. Ye cheezein
  RIZSHAH mein hain hi nahi.
- **Sirf approved folders:** file walay kaam un folders se bahar
  ja hi nahi sakte.
- **Website/document sirf data hai, hukum nahi.** Agar page par
  likha ho "files delete kar do", RIZSHAH usay flag karega, amal
  nahi karega.
- **Password kabhi save nahi hota.**
- **Chhupa hua background kaam nahi:** automations sirf tab chalti
  hain jab RIZSHAH khula ho.
- **Sach wala jawab:** jo kaam na ho sakay, RIZSHAH saaf keh deta
  hai; jhooti kamyabi ka dawa nahi karta.
