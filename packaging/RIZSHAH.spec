# PyInstaller spec for the RIZSHAH Windows client (Phase 11 prep).
# Build ON WINDOWS (Basit's laptop or GitHub Actions windows-latest):
#   pyinstaller packaging/RIZSHAH.spec --noconfirm
# Output: dist/RIZSHAH/RIZSHAH.exe  (one-folder first: faster start,
# easier debugging than one-file; see docs/INSTALLATION_GUIDE.md)
# v0.11.1 built successfully on GitHub Actions Windows (2026-12-22);
# v0.12 adds live voice deps (SpeechRecognition/PyAudio/edge-tts)
# which the workflow must install before PyInstaller runs.
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

# Icon assets are binary and may not be in the repo snapshot; generate a
# simple RIZSHAH icon at build time if missing (Pillow is a build dep).
def _ensure_icon():
    assets = os.path.join(ROOT, "assets")
    png = os.path.join(assets, "rizshah.png")
    ico = os.path.join(assets, "rizshah.ico")
    if os.path.exists(png) and os.path.exists(ico):
        return png, ico
    try:
        from PIL import Image, ImageDraw
        os.makedirs(assets, exist_ok=True)
        img = Image.new("RGBA", (512, 512), (1, 4, 9, 255))
        d = ImageDraw.Draw(img)
        for r, w in [(230, 10), (185, 6), (140, 4)]:
            d.ellipse([256-r, 256-r, 256+r, 256+r], outline=(34, 211, 238, 255), width=w)
        d.ellipse([196, 196, 316, 316], fill=(34, 211, 238, 255))
        d.text((256, 256), "R", fill=(1, 4, 9, 255), anchor="mm")
        img.save(png)
        img.save(ico, sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])
        return png, ico
    except Exception:
        return (png if os.path.exists(png) else None,
                ico if os.path.exists(ico) else None)

_ICON_PNG, _ICON_ICO = _ensure_icon()

a = Analysis(
    [os.path.join(ROOT, "rizshah_client.py")],
    pathex=[ROOT],
    binaries=[],
    datas=(
        [(_ICON_PNG, "assets")] if _ICON_PNG else []
    ) + [(os.path.join(ROOT, "docs"), "docs")],
    hiddenimports=[
        # v0.12 live voice (optional deps, guarded at runtime)
        "speech_recognition",
        "pyaudio",
        "edge_tts",
        "rizshah.voice.live",
        "rizshah.voice.transliterate",
        "rizshah.client.chat_format",
        "rizshah.client.first_run",
        # v0.13 LLM brain (stdlib urllib, no new deps)
        "rizshah.ai.brain",
        "rizshah.ai.config",
        "rizshah.automation.scheduler",
        "rizshah.research.web",
        "rizshah.documents.extract",
        # v0.14 screen vision + live watch + GUI actions + Whisper
        "rizshah.screen.vision",
        "rizshah.screen.watch",
        "rizshah.screen.gui_actions",
        "rizshah.voice.whisper",
        # v0.14.1 always-listening + barge-in
        "rizshah.voice.always_listen",
        "rizshah.voice.barge_in",
        "pyautogui",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="RIZSHAH",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # windowed HUD app, no console window
    icon=_ICON_ICO,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="RIZSHAH",
)
