"""Screen providers (Phase 6): screenshot, OCR, window listing.

Optional dependencies (Pillow, pytesseract + Tesseract binary) and
Windows APIs are platform/dependency guarded. On this Linux build
server they report unavailable honestly; mocks make the pipeline and
safety logic fully testable.
"""
from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass, field


class ScreenUnavailable(RuntimeError):
    pass


@dataclass
class Screenshot:
    path: str | None
    width: int
    height: int
    provider: str
    # In-memory placeholder for mocks; real captures are files.
    image: object | None = None


@dataclass
class OCRResult:
    text: str
    provider: str
    lines: list = field(default_factory=list)

    def __post_init__(self):
        if not self.lines:
            self.lines = [ln.strip() for ln in self.text.splitlines()
                          if ln.strip()]


@dataclass
class WindowInfo:
    title: str
    process: str = ""
    handle: int | None = None
    bounds: tuple | None = None  # (x, y, width, height)


# -- screenshot --------------------------------------------------------------

class MockScreenshotProvider:
    name = "mock-screenshot"

    def __init__(self, width: int = 1920, height: int = 1080):
        self.width = width
        self.height = height
        self.captures = 0

    def available(self) -> bool:
        return True

    def capture(self, out_path: str | None = None) -> Screenshot:
        self.captures += 1
        return Screenshot(path=out_path, width=self.width,
                          height=self.height, provider=self.name)


class PillowScreenshotProvider:
    """Optional: pip install Pillow. Real capture on Windows laptop."""
    name = "pillow-screenshot"

    def available(self) -> bool:
        try:
            from PIL import ImageGrab  # noqa: F401
            return True
        except ImportError:
            return False

    def capture(self, out_path: str | None = None) -> Screenshot:
        try:
            from PIL import ImageGrab
        except ImportError as exc:
            raise ScreenUnavailable(
                "Screenshot needs the optional Pillow package "
                "(pip install Pillow). Not faking a capture.") from exc
        image = ImageGrab.grab()
        if out_path:
            image.save(out_path)
        return Screenshot(path=out_path, width=image.width,
                          height=image.height, provider=self.name,
                          image=image)


# -- OCR ---------------------------------------------------------------------

class MockOCRProvider:
    name = "mock-ocr"

    def __init__(self, text: str = ""):
        self.text = text
        self.calls = 0

    def available(self) -> bool:
        return True

    def extract_text(self, screenshot: Screenshot) -> OCRResult:
        self.calls += 1
        return OCRResult(text=self.text, provider=self.name)


class TesseractOCRProvider:
    """Optional: pip install pytesseract + Tesseract OCR binary
    installed on the laptop (free). Both are checked; missing either
    one is reported, never faked."""
    name = "tesseract-ocr"

    def available(self) -> bool:
        try:
            import pytesseract  # noqa: F401
        except ImportError:
            return False
        return shutil.which("tesseract") is not None

    def extract_text(self, screenshot: Screenshot) -> OCRResult:
        try:
            import pytesseract
        except ImportError as exc:
            raise ScreenUnavailable(
                "OCR needs the optional pytesseract package "
                "(pip install pytesseract) plus the Tesseract binary. "
                "No text was faked.") from exc
        if shutil.which("tesseract") is None:
            raise ScreenUnavailable(
                "Tesseract OCR binary is not installed on this "
                "machine. Install it on the laptop to enable OCR.")
        image = screenshot.image
        if image is None and screenshot.path:
            from PIL import Image
            image = Image.open(screenshot.path)
        if image is None:
            raise ScreenUnavailable(
                "No screenshot image available for OCR.")
        text = pytesseract.image_to_string(image)
        return OCRResult(text=text, provider=self.name)


# -- windows -----------------------------------------------------------------

class MockWindowProvider:
    name = "mock-windows"

    def __init__(self, windows=None):
        self.windows = list(windows or [])

    def available(self) -> bool:
        return True

    def list_windows(self) -> list[WindowInfo]:
        return list(self.windows)


class WindowsWindowProvider:
    """Win32 EnumWindows via ctypes. Windows-only, unverified until
    run on Basit's laptop; refuses honestly elsewhere."""
    name = "windows-win32"

    def available(self) -> bool:
        return sys.platform == "win32"

    def list_windows(self) -> list[WindowInfo]:
        if sys.platform != "win32":
            raise ScreenUnavailable(
                f"Window listing via Win32 is unavailable on "
                f"{sys.platform}; it runs in the Windows client.")
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        windows: list[WindowInfo] = []
        callback_type = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _callback(hwnd, _lparam):
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buffer = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buffer, length + 1)
                    rect = wintypes.RECT()
                    user32.GetWindowRect(hwnd, ctypes.byref(rect))
                    windows.append(WindowInfo(
                        title=buffer.value, handle=int(hwnd),
                        bounds=(rect.left, rect.top,
                                rect.right - rect.left,
                                rect.bottom - rect.top)))
            return True

        user32.EnumWindows(callback_type(_callback), 0)
        return windows


def foreground_window_title(_user32=None):
    """Title of the foreground window, or None (v0.14.9).

    Feeds the pre-vision sensitive gate: the title is checked
    locally BEFORE any screenshot is captured or sent. Windows
    via ctypes GetForegroundWindow + GetWindowTextW; other
    platforms return None honestly (gate then cannot check —
    stated in docs, never faked). `_user32` is injectable for
    tests. Any failure returns None rather than raising."""
    try:
        if _user32 is None:
            if sys.platform != "win32":
                return None
            import ctypes
            _user32 = ctypes.windll.user32
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return None
        length = _user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        import ctypes
        buffer = ctypes.create_unicode_buffer(length + 1)
        _user32.GetWindowTextW(hwnd, buffer, length + 1)
        return buffer.value
    except Exception:
        return None


# -- pipeline ----------------------------------------------------------------

class ScreenService:
    """Screenshot -> OCR -> text, with injectable providers."""

    def __init__(self, screenshot_provider=None, ocr_provider=None,
                 window_provider=None):
        self.screenshot_provider = (screenshot_provider
                                    or PillowScreenshotProvider())
        self.ocr_provider = ocr_provider or TesseractOCRProvider()
        self.window_provider = window_provider or WindowsWindowProvider()

    def extract_screen_text(self, out_path: str | None = None) -> dict:
        shot = self.screenshot_provider.capture(out_path)
        ocr = self.ocr_provider.extract_text(shot)
        return {"ok": True, "verified": True,
                "width": shot.width, "height": shot.height,
                "screenshot_path": shot.path,
                "text": ocr.text, "lines": ocr.lines,
                "providers": {"screenshot": shot.provider,
                              "ocr": ocr.provider},
                "message": f"Read {len(ocr.lines)} line(s) from screen."}

    def list_windows(self) -> dict:
        windows = self.window_provider.list_windows()
        return {"ok": True, "verified": True, "count": len(windows),
                "windows": [{"title": w.title, "process": w.process,
                             "bounds": w.bounds} for w in windows],
                "message": f"{len(windows)} window(s) visible."}
