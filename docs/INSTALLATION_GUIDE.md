# RIZSHAH Installation Guide

Honest status: **the ready-to-install `.exe` is not built yet.**
Phase 11 prepared everything needed to build it on Windows. There are
two routes; both are free and need no API key or card.

## Route A — Build on your own laptop (no GitHub needed)

1. Install Python 3.11+ from python.org. Tick
   **"Add python.exe to PATH"** during setup.
2. Unzip `RIZSHAH-source-v0.11.zip` somewhere simple, e.g.
   `C:\RIZSHAH`.
3. Open the folder, then double-click
   `packaging\build_windows.bat`
   (or in PowerShell: `.\packaging\build_windows.ps1`).
   The script creates a build environment, installs PySide6 +
   PyInstaller + Pillow, runs all tests, then builds the app.
   First run downloads packages, so it needs internet and a few
   minutes.
4. Your app appears at `dist\RIZSHAH\RIZSHAH.exe`.
   Keep the whole `dist\RIZSHAH` folder together — the `.exe` needs
   the files beside it. You can right-click the `.exe` →
   "Send to → Desktop (create shortcut)".
5. First launch may show a **Windows SmartScreen** warning because
   the build is unsigned (code signing costs money; we did not buy
   it). If you built it yourself from this source, choose
   **More info → Run anyway**.

## Route B — GitHub Actions Windows build

If the repo is pushed to GitHub (Basit's approval first), the
workflow in `.github/workflows/build-windows.yml` builds on a real
Windows runner and uploads `RIZSHAH-windows` as a downloadable
artifact. Download it, unzip, run `RIZSHAH.exe`.

## First run

RIZSHAH asks for:
- **Approved folders** — file tools only work inside these.
- **Language** — English or Roman Urdu (replies + voice mirror you).
- **Voice test** — a short mic/speaker checklist.

Optional extras (install only what you use):
`pip install PyMuPDF` (PDF reading), `pip install edge-tts`
(voice), `pip install faster-whisper sounddevice soundfile`
(voice input). Core RIZSHAH needs none of these.

## Uninstall

Delete the `dist\RIZSHAH` folder. Your data (memory database) lives
in the app data folder; delete that too if you want everything gone.
RIZSHAH installs no hidden background service.

---

# Roman Urdu Guide

Sach ye hai: **ready-to-install `.exe` abhi bani nahi hai.** Phase 11
mein Windows par build karne ki saari tayyari ho gayi hai. Do tareeqay
hain, dono free hain, koi API key ya card nahi chahiye.

## Tareeqa A — Apne laptop par build karo (GitHub ki zaroorat nahi)

1. python.org se Python 3.11+ install karo. Setup mein
   **"Add python.exe to PATH"** lazmi tick karna.
2. `RIZSHAH-source-v0.11.zip` ko asaan jagah unzip karo, maslan
   `C:\RIZSHAH`.
3. Folder kholo aur `packaging\build_windows.bat` par double-click
   karo. Script khud environment banayegi, PySide6 + PyInstaller +
   Pillow install karegi, saaray tests chalayegi, phir app banayegi.
   Pehli dafa internet chahiye hoga aur kuch minute lagengay.
4. App yahan milegi: `dist\RIZSHAH\RIZSHAH.exe`.
   Poora `dist\RIZSHAH` folder saath rakho — `.exe` ko saath wali
   files chahiye hoti hain. Desktop shortcut bana sakte ho.
5. Pehli dafa **SmartScreen warning** aa sakti hai kyunki build
   unsigned hai (code signing paid hoti hai, hum ne nahi li). Agar
   tum ne khud is source se build ki hai to
   **More info → Run anyway** choose karo.

## Tareeqa B — GitHub Actions se build

Agar repo GitHub par push ho jaye (pehle Basit ki ijazat), to
`.github/workflows/build-windows.yml` asal Windows machine par build
karke `RIZSHAH-windows` artifact de degi. Download karo, unzip karo,
`RIZSHAH.exe` chalao.

## Pehli dafa chalane par

RIZSHAH poochay ga:
- **Approved folders** — file walay kaam sirf in folders ke andar
  hongay.
- **Language** — English ya Roman Urdu (jawab aur awaaz tumhari
  language mein hogi).
- **Voice test** — mic/speaker ki chhoti si checklist.

## Uninstall

`dist\RIZSHAH` folder delete kar do. Koi hidden background service
install nahi hoti.
