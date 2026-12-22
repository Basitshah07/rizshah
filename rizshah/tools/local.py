"""Safe local tools. Every file tool goes through the PathGuard.

No arbitrary shell. Application launching uses an allowlist and argv-style
subprocess calls (never shell=True). Platform-specific actions that cannot
run here fail honestly instead of pretending.
"""
from __future__ import annotations

import hashlib
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from ..core.path_guard import PathGuard
from ..core.permissions import RiskLevel
from ..core.registry import Tool, ToolRegistry

# Known applications -> executable names per platform (discovery expands
# this in Phase 4; unknown apps are refused rather than guessed).
KNOWN_APPS = {
    "chrome": {"win32": "chrome.exe", "linux": "google-chrome",
               "darwin": "Google Chrome"},
    "google chrome": {"win32": "chrome.exe", "linux": "google-chrome",
                      "darwin": "Google Chrome"},
    "vs code": {"win32": "Code.exe", "linux": "code", "darwin": "Visual Studio Code"},
    "vscode": {"win32": "Code.exe", "linux": "code", "darwin": "Visual Studio Code"},
    "visual studio code": {"win32": "Code.exe", "linux": "code",
                           "darwin": "Visual Studio Code"},
    "notepad": {"win32": "notepad.exe"},
    "calculator": {"win32": "calc.exe", "linux": "gnome-calculator"},
    "explorer": {"win32": "explorer.exe"},
    "file explorer": {"win32": "explorer.exe"},
    "edge": {"win32": "msedge.exe"},
    "microsoft edge": {"win32": "msedge.exe"},
    "firefox": {"win32": "firefox.exe", "linux": "firefox"},
    "terminal": {"win32": "wt.exe", "linux": "gnome-terminal"},
    "powershell": {"win32": "powershell.exe"},
    "word": {"win32": "WINWORD.EXE"},
    "excel": {"win32": "EXCEL.EXE"},
    "powerpoint": {"win32": "POWERPNT.EXE"},
}

_CATEGORIES = {
    "Documents/PDF": {".pdf"},
    "Documents": {".docx", ".doc", ".txt", ".md", ".rtf", ".odt"},
    "Spreadsheets": {".xlsx", ".xls", ".csv"},
    "Presentations": {".pptx", ".ppt"},
    "Pictures": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"},
    "Videos": {".mp4", ".mkv", ".mov", ".avi"},
    "Music": {".mp3", ".wav", ".flac"},
    "Software": {".exe", ".msi", ".apk"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Code": {".py", ".js", ".ts", ".html", ".css", ".json", ".java", ".cpp"},
}


def _memory_info() -> dict:
    try:  # Linux
        info = {}
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                key, _, rest = line.partition(":")
                if key in ("MemTotal", "MemAvailable"):
                    info[key] = int(rest.split()[0]) * 1024
        if info:
            return {"total_bytes": info.get("MemTotal"),
                    "available_bytes": info.get("MemAvailable")}
    except OSError:
        pass
    return {"total_bytes": None, "available_bytes": None,
            "note": "Detailed RAM info needs psutil on this platform."}


def build_registry(store, allowed_roots, app_search_dirs=None,
                   clipboard_backend=None, screen_service=None,
                   ui_backend=None, search_provider=None) -> ToolRegistry:
    guard = PathGuard(allowed_roots)
    registry = ToolRegistry()

    # -- system -----------------------------------------------------------
    def system_info(args):
        disk = shutil.disk_usage(str(guard.allowed_roots[0]))
        return {"ok": True, "verified": True,
                "message": "System information read.",
                "platform": platform.platform(),
                "system": platform.system(),
                "python": sys.version.split()[0],
                "cpu_count": os.cpu_count(),
                "memory": _memory_info(),
                "disk": {"total_bytes": disk.total, "free_bytes": disk.free}}

    registry.register(Tool("system_info", "Read CPU/RAM/disk/platform info",
                           RiskLevel.LOW, system_info, {}, idempotent=True))

    # -- files ------------------------------------------------------------
    def list_directory(args):
        path = guard.resolve(args["path"])
        if not path.is_dir():
            return {"ok": False, "error": f"Not a folder: {path}"}
        entries = []
        for child in sorted(path.iterdir(), key=lambda p: p.name.lower()):
            entries.append({"name": child.name,
                            "type": "folder" if child.is_dir() else "file",
                            "size_bytes": child.stat().st_size
                            if child.is_file() else None})
        return {"ok": True, "verified": True, "path": str(path),
                "count": len(entries), "entries": entries[:200],
                "message": f"{len(entries)} item(s) in {path.name or path}."}

    registry.register(Tool(
        "list_directory", "List files in an approved folder", RiskLevel.LOW,
        list_directory, {"path": {"type": "string", "required": True}}, idempotent=True))

    def search_files(args):
        root = guard.resolve(args["path"])
        query = (args.get("query") or "").lower()
        ext = (args.get("extension") or "").lower().lstrip(".")
        matches = []
        scanned = 0
        truncated = False
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames
                           if not d.startswith(".") and d != "__pycache__"]
            for filename in filenames:
                scanned += 1
                if scanned > 20000:  # bounded scan (Phase 10)
                    truncated = True
                    break
                if ext and not filename.lower().endswith("." + ext):
                    continue
                if query and query not in filename.lower():
                    continue
                matches.append(str(Path(dirpath) / filename))
                if len(matches) >= 100:
                    break
            if len(matches) >= 100 or truncated:
                break
        return {"ok": True, "verified": True, "count": len(matches),
                "matches": matches, "scanned": scanned,
                "truncated": truncated,
                "message": f"Found {len(matches)} matching file(s)."}

    registry.register(Tool(
        "search_files", "Search files by name/extension in approved folders",
        RiskLevel.LOW, search_files,
        {"path": {"type": "string", "required": True},
         "query": {"type": "string"},
         "extension": {"type": "string"}}, idempotent=True))

    def create_directory(args):
        path = guard.resolve(args["path"])
        if path.exists():
            return {"ok": True, "verified": path.is_dir(),
                    "path": str(path),
                    "message": f"Folder already exists: {path.name}"}
        path.mkdir(parents=True)
        return {"ok": True, "verified": path.is_dir(), "path": str(path),
                "message": f"Folder created: {path.name}"}

    registry.register(Tool(
        "create_directory", "Create a folder (approval required)",
        RiskLevel.MODERATE, create_directory,
        {"path": {"type": "string", "required": True}}))

    def organize_preview(args):
        """Preview only. This tool moves NOTHING, by design."""
        root = guard.resolve(args["path"])
        if not root.is_dir():
            return {"ok": False, "error": f"Not a folder: {root}"}
        plan: dict[str, list[str]] = {}
        seen_hashes: dict[str, str] = {}
        duplicates = []
        for child in sorted(root.iterdir()):
            if not child.is_file():
                continue
            category = "Other"
            for name, exts in _CATEGORIES.items():
                if child.suffix.lower() in exts:
                    category = name
                    break
            plan.setdefault(category, []).append(child.name)
            digest = hashlib.sha256(child.read_bytes()).hexdigest() \
                if child.stat().st_size <= 20 * 1024 * 1024 else None
            if digest:
                if digest in seen_hashes:
                    duplicates.append(child.name)
                seen_hashes[digest] = child.name
        total = sum(len(v) for v in plan.values())
        return {"ok": True, "verified": True, "path": str(root),
                "total_files": total,
                "proposed": {k: {"count": len(v), "files": v}
                             for k, v in sorted(plan.items())},
                "duplicates": duplicates,
                "moved": 0,
                "message": (f"Preview ready: {total} file(s) would be "
                            f"organized. Nothing was moved.")}

    registry.register(Tool(
        "organize_preview",
        "Preview file organization without moving anything",
        RiskLevel.LOW, organize_preview,
        {"path": {"type": "string", "required": True}}, idempotent=True))

    def calculate_file_hash(args):
        path = guard.resolve(args["path"])
        if not path.is_file():
            return {"ok": False, "error": f"Not a file: {path}"}
        digest = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
        hex_digest = digest.hexdigest()
        return {"ok": True, "verified": len(hex_digest) == 64,
                "path": str(path), "sha256": hex_digest,
                "message": f"SHA-256 calculated for {path.name}."}

    registry.register(Tool(
        "calculate_file_hash", "Calculate a file's SHA-256 hash",
        RiskLevel.LOW, calculate_file_hash,
        {"path": {"type": "string", "required": True}}, idempotent=True))

    # -- reminders / memory ------------------------------------------------
    def create_reminder(args):
        reminder_id = store.create_reminder(args["text"],
                                            args.get("due_at") or None)
        return {"ok": True, "verified": True, "reminder_id": reminder_id,
                "message": f"Reminder saved: {args['text']}"}

    registry.register(Tool(
        "create_reminder", "Save a reminder", RiskLevel.LOW,
        create_reminder,
        {"text": {"type": "string", "required": True},
         "due_at": {"type": "string"}}))

    # -- applications -------------------------------------------------------
    def open_application(args):
        app = (args.get("app") or "").strip().lower()
        entry = KNOWN_APPS.get(app)
        if entry is None:
            return {"ok": False,
                    "error": (f"'{app}' is not in the known-apps list yet. "
                              "App discovery arrives in Phase 4; RIZSHAH "
                              "will not guess executable paths.")}
        exe = entry.get(sys.platform) or entry.get("linux") \
            if sys.platform.startswith("linux") else entry.get(sys.platform)
        if not exe:
            return {"ok": False,
                    "error": f"{app} is not available on {sys.platform}."}
        resolved = shutil.which(exe)
        if resolved is None and sys.platform == "win32":
            # Windows app paths are often not on PATH; os.startfile uses
            # the registered name without a shell.
            try:
                os.startfile(exe)  # noqa: S606 - allowlisted name only
                return {"ok": True,
                        "message": f"Launch requested for {app} "
                                   "(Windows startfile; verify visually)."}
            except OSError as exc:
                return {"ok": False, "error": f"Could not open {app}: {exc}"}
        if resolved is None:
            return {"ok": False,
                    "error": f"{app} ({exe}) is not installed on this machine."}
        subprocess.Popen([resolved], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)  # argv list, no shell
        return {"ok": True, "verified": True,
                "message": f"Opened {app}."}

    registry.register(Tool(
        "open_application", "Open a known application", RiskLevel.LOW,
        open_application, {"app": {"type": "string", "required": True}}))

    def close_application(args):
        # Honest partial: safely closing apps with unsaved-work detection
        # is Phase 4 work. Refuse rather than kill processes blindly.
        return {"ok": False,
                "error": ("Closing applications safely (with unsaved-work "
                          "checks) is not implemented yet. RIZSHAH will "
                          "not force-kill processes.")}

    registry.register(Tool(
        "close_application",
        "Close an application (explicit confirmation; Phase 4)",
        RiskLevel.HIGH, close_application,
        {"app": {"type": "string", "required": True}}))

    # -- screenshot ---------------------------------------------------------
    def capture_screenshot(args):
        try:
            from PIL import ImageGrab  # optional dependency
        except ImportError:
            return {"ok": False,
                    "error": ("Screenshot needs the optional Pillow package "
                              "(pip install Pillow). Not faking a capture.")}
        out_dir = guard.allowed_roots[0] / "RIZSHAH Screenshots"
        out_dir.mkdir(exist_ok=True)
        from datetime import datetime
        out = out_dir / datetime.now().strftime("screenshot-%Y%m%d-%H%M%S.png")
        ImageGrab.grab().save(out)
        return {"ok": True, "verified": out.is_file(), "path": str(out),
                "message": f"Screenshot saved: {out.name}"}

    registry.register(Tool(
        "capture_screenshot", "Capture the screen (approval required)",
        RiskLevel.MODERATE, capture_screenshot, {}))

    # -- screen intelligence (Phase 6) --------------------------------------
    from ..screen.actions import UIAction, execute_ui_action
    from ..screen.explain import explain_screen_text
    from ..screen.providers import ScreenService, ScreenUnavailable
    service = screen_service or ScreenService()

    def explain_screen(args):
        try:
            extracted = service.extract_screen_text()
        except ScreenUnavailable as exc:
            return {"ok": False, "error": str(exc)}
        titles = []
        try:
            titles = [w["title"]
                      for w in service.list_windows()["windows"]]
        except Exception:
            titles = []  # window listing is best-effort context
        result = explain_screen_text(extracted["text"],
                                     language=args.get("language")
                                     or "english",
                                     window_titles=titles)
        result["providers"] = extracted["providers"]
        return result

    registry.register(Tool(
        "explain_screen",
        "Read the screen with OCR and explain it (approval required)",
        RiskLevel.MODERATE, explain_screen,
        {"language": {"type": "string"}}, idempotent=True))

    def list_windows(args):
        try:
            return service.list_windows()
        except ScreenUnavailable as exc:
            return {"ok": False, "error": str(exc)}

    registry.register(Tool(
        "list_windows", "List visible windows", RiskLevel.LOW,
        list_windows, {}, idempotent=True))

    def _ui_tool(kind):
        def handler(args):
            action = UIAction(
                kind=kind, target=args.get("target", ""),
                x=args.get("x"), y=args.get("y"),
                text=args.get("text", ""),
                direction=args.get("direction", "down"),
                amount=args.get("amount", 3),
                screen_width=args.get("screen_width", 1920),
                screen_height=args.get("screen_height", 1080),
                context=args.get("context", ""))
            # The executor already enforced Level 3 approval before
            # this handler runs; execute_ui_action re-checks the
            # sensitive guard and validation as defence in depth.
            result = execute_ui_action(
                action, backend=ui_backend, approved=True,
                explicit_confirm=True)
            if not result.get("ok"):
                return {"ok": False,
                        "error": result.get("error")
                        or "; ".join(result.get("errors", []))
                        or result.get("status", "UI action refused.")}
            return result
        return handler

    _ui_schema = {
        "target": {"type": "string", "required": True},
        "context": {"type": "string"},
        "screen_width": {"type": "integer"},
        "screen_height": {"type": "integer"},
    }
    registry.register(Tool(
        "ui_click", "Click a described UI element (Level 3, guarded)",
        RiskLevel.HIGH, _ui_tool("click"),
        {**_ui_schema, "x": {"type": "integer", "required": True},
         "y": {"type": "integer", "required": True}}))
    registry.register(Tool(
        "ui_type", "Type into a described field (Level 3, guarded)",
        RiskLevel.HIGH, _ui_tool("type"),
        {**_ui_schema, "text": {"type": "string", "required": True}}))
    registry.register(Tool(
        "ui_scroll", "Scroll a described area (Level 3, guarded)",
        RiskLevel.HIGH, _ui_tool("scroll"),
        {**_ui_schema, "direction": {"type": "string"},
         "amount": {"type": "integer"}}))

    # Phase 4 desktop automation (discovery, processes, safe mutation
    # with undo, finders, organize-execute, clipboard).
    from .desktop import register_desktop_tools
    register_desktop_tools(registry, store, guard,
                           app_search_dirs=app_search_dirs,
                           clipboard_backend=clipboard_backend)

    # Phase 8 research + documents.
    from .research_docs import register_research_document_tools
    register_research_document_tools(registry, store, guard,
                                     search_provider=search_provider)

    # Phase 9 scheduling/automation (scheduler kept on the registry so
    # the app facade can expose the same instance).
    from .automation_tools import register_automation_tools
    registry.scheduler = register_automation_tools(registry, store)

    return registry
