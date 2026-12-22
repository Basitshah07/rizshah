"""Phase 4 desktop automation: discovery, processes, safe file mutation
with preview + overwrite protection + undo, duplicates/large/recent
finders, organize-execute with undo manifest, clipboard interface.

Every mutation is Level 2 (approval first), path-guarded, never
overwrites, and logs an undo entry that actually restores. Windows-only
paths are platform-guarded and labelled unverified until Basit's laptop.
"""
from __future__ import annotations

import hashlib
import os
import platform
import shutil
import sys
import time
from pathlib import Path

from ..core.permissions import RiskLevel
from ..core.registry import Tool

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


def _category_for(path: Path) -> str:
    for name, exts in _CATEGORIES.items():
        if path.suffix.lower() in exts:
            return name
    return "Other"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _walk_files(root: Path, limit: int = 5000):
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if not d.startswith(".") and d != "__pycache__"]
        for filename in filenames:
            yield Path(dirpath) / filename
            count += 1
            if count >= limit:
                return


# -- app discovery ----------------------------------------------------------
def _windows_app_dirs():
    roots = []
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        value = os.environ.get(env)
        if value:
            roots.append(Path(value))
    return roots


def _windows_registry_apps():
    """Installed apps from the Windows uninstall registry (win32 only,
    unverified until run on Basit's laptop)."""
    apps = []
    try:
        import winreg
    except ImportError:
        return apps
    keys = [
        (winreg.HKEY_LOCAL_MACHINE,
         r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER,
         r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, subkey in keys:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    try:
                        with winreg.OpenKey(key, winreg.EnumKey(key, i)) as sub:
                            name = winreg.QueryValueEx(sub, "DisplayName")[0]
                            location = ""
                            try:
                                location = winreg.QueryValueEx(
                                    sub, "InstallLocation")[0]
                            except OSError:
                                pass
                            apps.append({"name": str(name),
                                         "path": str(location),
                                         "source": "windows-registry"})
                    except OSError:
                        continue
        except OSError:
            continue
    return apps


def discover_applications(search_dirs=None, query: str = "") -> dict:
    """Testable discovery: injected dirs are scanned for executables /
    .desktop entries; platform defaults apply when none are injected."""
    apps: dict[str, dict] = {}
    if search_dirs is not None:
        dirs = [Path(d) for d in search_dirs]
        source = "injected"
    elif sys.platform == "win32":
        dirs = _windows_app_dirs()
        source = "windows"
        for app in _windows_registry_apps():
            apps[app["name"].lower()] = app
    elif sys.platform.startswith("linux"):
        dirs = [Path("/usr/share/applications"),
                Path.home() / ".local/share/applications"]
        source = "linux-desktop"
    else:
        dirs = []
        source = sys.platform

    for directory in dirs:
        if not directory.is_dir():
            continue
        for child in sorted(directory.iterdir()):
            if child.suffix == ".desktop" and child.is_file():
                name, exec_cmd = child.stem, ""
                try:
                    for line in child.read_text(
                            encoding="utf-8", errors="ignore").splitlines():
                        if line.startswith("Name=") and name == child.stem:
                            name = line[5:].strip()
                        if line.startswith("Exec="):
                            exec_cmd = line[5:].strip()
                except OSError:
                    continue
                apps[name.lower()] = {"name": name, "path": exec_cmd,
                                      "source": source}
            elif child.is_dir():
                # One level into app folders for executables (Windows
                # Program Files layout); bounded to stay fast.
                try:
                    for exe in sorted(child.glob("*.exe"))[:5]:
                        apps.setdefault(exe.stem.lower(),
                                        {"name": exe.stem,
                                         "path": str(exe),
                                         "source": source})
                except OSError:
                    continue
            elif child.suffix.lower() in (".exe",) and child.is_file():
                apps.setdefault(child.stem.lower(),
                                {"name": child.stem, "path": str(child),
                                 "source": source})
    found = sorted(apps.values(), key=lambda a: a["name"].lower())
    if query:
        q = query.lower()
        found = [a for a in found if q in a["name"].lower()]
    return {"ok": True, "verified": True, "count": len(found),
            "applications": found[:200], "source": source,
            "message": f"Found {len(found)} application(s)."}


def list_running_processes(limit: int = 100) -> dict:
    try:
        import psutil
        processes = []
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                processes.append({"pid": proc.info["pid"],
                                  "name": proc.info["name"] or ""})
            except Exception:
                continue
            if len(processes) >= limit:
                break
        return {"ok": True, "verified": True, "source": "psutil",
                "count": len(processes), "processes": processes,
                "message": f"{len(processes)} running process(es)."}
    except ImportError:
        pass
    proc_root = Path("/proc")
    if proc_root.is_dir():  # Linux fallback, no dependency
        processes = []
        for entry in sorted(proc_root.iterdir(), key=lambda p: p.name):
            if not entry.name.isdigit():
                continue
            try:
                name = (entry / "comm").read_text(
                    encoding="utf-8", errors="ignore").strip()
            except OSError:
                continue
            processes.append({"pid": int(entry.name), "name": name})
            if len(processes) >= limit:
                break
        return {"ok": True, "verified": True, "source": "procfs",
                "count": len(processes), "processes": processes,
                "message": f"{len(processes)} running process(es)."}
    if platform.system() == "Windows":
        # Built-in tasklist, argv form (no shell), CSV output.
        try:
            import csv as _csv
            import io as _io
            import subprocess as _sp
            out = _sp.run(["tasklist", "/fo", "csv", "/nh"],
                          capture_output=True, text=True, timeout=15)
            processes = []
            for row in _csv.reader(_io.StringIO(out.stdout or "")):
                if len(row) >= 2 and row[1].strip().isdigit():
                    processes.append({"pid": int(row[1]),
                                      "name": row[0].strip()})
                if len(processes) >= limit:
                    break
            if processes:
                return {"ok": True, "verified": True, "source": "tasklist",
                        "count": len(processes), "processes": processes,
                        "message": f"{len(processes)} running process(es)."}
        except Exception:
            pass
    return {"ok": False,
            "error": ("Process listing needs the optional psutil package "
                      "on this platform (pip install psutil). "
                      "Not faking a process list.")}


# -- clipboard ---------------------------------------------------------------
class WindowsClipboard:
    """ctypes user32 clipboard (win32 only; unverified until laptop)."""

    def get_text(self) -> str:
        import ctypes
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        CF_UNICODETEXT = 13
        if not user32.OpenClipboard(0):
            raise OSError("Could not open the Windows clipboard.")
        try:
            handle = user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return ""
            pointer = kernel32.GlobalLock(handle)
            try:
                return ctypes.wstring_at(pointer)
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()

    def set_text(self, text: str) -> None:
        import ctypes
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        CF_UNICODETEXT = 13
        GMEM_MOVEABLE = 0x0002
        if not user32.OpenClipboard(0):
            raise OSError("Could not open the Windows clipboard.")
        try:
            user32.EmptyClipboard()
            data = text.encode("utf-16-le") + b"\x00\x00"
            handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
            pointer = kernel32.GlobalLock(handle)
            ctypes.memmove(pointer, data, len(data))
            kernel32.GlobalUnlock(handle)
            user32.SetClipboardData(CF_UNICODETEXT, handle)
        finally:
            user32.CloseClipboard()


def _clipboard_backend(injected=None):
    if injected is not None:
        return injected, "injected"
    try:
        import pyperclip

        class _Pyperclip:
            def get_text(self):
                return pyperclip.paste()

            def set_text(self, text):
                pyperclip.copy(text)
        return _Pyperclip(), "pyperclip"
    except ImportError:
        pass
    if sys.platform == "win32":
        return WindowsClipboard(), "windows-ctypes"
    return None, "unavailable"


# -- registration --------------------------------------------------------------
def register_desktop_tools(registry, store, guard, app_search_dirs=None,
                           clipboard_backend=None) -> None:
    def discover(args):
        return discover_applications(
            search_dirs=app_search_dirs, query=args.get("query") or "")

    registry.register(Tool(
        "discover_applications", "Discover installed applications",
        RiskLevel.LOW, discover, {"query": {"type": "string"}},
        idempotent=True))

    def processes(args):
        return list_running_processes(limit=int(args.get("limit") or 100))

    registry.register(Tool(
        "list_running_processes", "List running processes",
        RiskLevel.LOW, processes, {"limit": {"type": "integer"}},
        idempotent=True))

    # -- safe file mutation with preview + undo ----------------------------
    def _mutation(operation, args):
        source = guard.resolve(args["source"])
        if operation == "rename_file":
            new_name = (args.get("new_name") or "").strip()
            if not new_name or "/" in new_name or "\\" in new_name:
                return {"ok": False,
                        "error": "Rename needs a plain new file name."}
            destination = guard.resolve(source.parent / new_name)
        else:
            destination = guard.resolve(args["destination"])
            if destination.is_dir():
                destination = guard.resolve(destination / source.name)
        if not source.exists():
            return {"ok": False, "error": f"Not found: {source}"}
        if destination.exists():
            return {"ok": False, "verified": True,
                    "error": (f"Refused: {destination} already exists. "
                              "RIZSHAH never overwrites.")}
        preview = {"operation": operation, "source": str(source),
                   "destination": str(destination)}
        if args.get("preview"):
            return {"ok": True, "verified": True, "preview": preview,
                    "moved": 0,
                    "message": (f"Preview: {operation} {source.name} -> "
                                f"{destination}. Nothing changed yet.")}
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():  # re-check right before mutating
            return {"ok": False, "verified": True,
                    "error": (f"Refused: {destination} already exists. "
                              "RIZSHAH never overwrites.")}
        if operation == "copy_file":
            if source.is_dir():
                shutil.copytree(source, destination)  # fails if exists
            else:
                # 'xb' fails instead of overwriting if the destination
                # appears between the check and the copy (race-safe).
                with source.open("rb") as src, \
                        destination.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                shutil.copystat(source, destination)
            verified = destination.exists()
            undo_payload = {"kind": "remove_copy",
                            "path": str(destination)}
        else:  # move / rename
            try:
                # Hard-link + unlink never overwrites an existing
                # destination on the same filesystem.
                os.link(source, destination)
                source.unlink()
            except FileExistsError:
                return {"ok": False, "verified": True,
                        "error": (f"Refused: {destination} already "
                                  "exists. RIZSHAH never overwrites.")}
            except OSError:
                # Cross-device or directory: final check, then move.
                if destination.exists():
                    return {"ok": False, "verified": True,
                            "error": (f"Refused: {destination} already "
                                      "exists. RIZSHAH never "
                                      "overwrites.")}
                shutil.move(str(source), str(destination))
            verified = destination.exists() and not source.exists()
            undo_payload = {"kind": "move_back",
                            "from": str(destination), "to": str(source)}
        if not verified:
            return {"ok": False,
                    "error": f"{operation} ran but verification failed."}
        undo_id = store.log_undo(operation, undo_payload)
        return {"ok": True, "verified": True, "preview": preview,
                "undo_id": undo_id,
                "message": f"{operation} completed: {source.name} -> "
                           f"{destination.name}. Undo is available."}

    for op, desc in (("copy_file", "Copy a file/folder (approval, undo)"),
                     ("move_file", "Move a file/folder (approval, undo)")):
        registry.register(Tool(
            op, desc, RiskLevel.MODERATE,
            (lambda operation: lambda args: _mutation(operation, args))(op),
            {"source": {"type": "string", "required": True},
             "destination": {"type": "string", "required": True},
             "preview": {"type": "boolean"}}))
    registry.register(Tool(
        "rename_file", "Rename a file/folder (approval, undo)",
        RiskLevel.MODERATE, lambda args: _mutation("rename_file", args),
        {"source": {"type": "string", "required": True},
         "new_name": {"type": "string", "required": True},
         "preview": {"type": "boolean"}}))

    def undo_last(args):
        entry = store.latest_undo()
        if entry is None:
            return {"ok": False, "error": "Nothing to undo."}
        payload = entry["payload"]
        kind = payload.get("kind")
        if kind == "remove_copy":
            path = guard.resolve(payload["path"])
            if not path.exists():
                store.mark_undone(entry["id"])
                return {"ok": True, "verified": True,
                        "message": "Copy already gone; undo recorded."}
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
            verified = not path.exists()
        elif kind == "move_back":
            src = guard.resolve(payload["from"])
            dst = guard.resolve(payload["to"])
            if dst.exists():
                return {"ok": False,
                        "error": (f"Undo refused: {dst} exists again. "
                                  "Nothing overwritten.")}
            if not src.exists():
                return {"ok": False,
                        "error": f"Undo impossible: {src} is missing."}
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            verified = dst.exists() and not src.exists()
        elif kind == "organize":
            restored, conflicts = 0, []
            for move in reversed(payload.get("moves", [])):
                src = guard.resolve(move["to"])
                dst = guard.resolve(move["from"])
                if dst.exists() or not src.exists():
                    conflicts.append(str(dst))
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))
                restored += 1
            verified = not conflicts
            if conflicts:
                return {"ok": False, "verified": False,
                        "restored": restored, "conflicts": conflicts,
                        "error": ("Undo partially blocked by conflicts; "
                                  f"{restored} file(s) restored, "
                                  f"{len(conflicts)} conflict(s).")}
        else:
            return {"ok": False, "error": f"Unknown undo kind: {kind}"}
        if not verified:
            return {"ok": False, "error": "Undo ran but verification failed."}
        store.mark_undone(entry["id"])
        return {"ok": True, "verified": True, "undo_id": entry["id"],
                "message": f"Undone: {entry['operation']}."}

    registry.register(Tool(
        "undo_last_operation", "Undo the last file operation (approval)",
        RiskLevel.MODERATE, undo_last, {}))

    # -- finders --------------------------------------------------------------
    def find_duplicates(args):
        root = guard.resolve(args["path"])
        if not root.is_dir():
            return {"ok": False, "error": f"Not a folder: {root}"}
        by_hash: dict[str, list[str]] = {}
        for path in _walk_files(root):
            try:
                if path.stat().st_size == 0:
                    continue
                by_hash.setdefault(_sha256(path), []).append(str(path))
            except OSError:
                continue
        groups = [{"sha256": h, "files": files}
                  for h, files in by_hash.items() if len(files) > 1]
        return {"ok": True, "verified": True, "groups": groups,
                "duplicate_groups": len(groups),
                "message": f"Found {len(groups)} duplicate group(s). "
                           "Nothing deleted."}

    registry.register(Tool(
        "find_duplicates", "Find duplicate files by SHA-256 hash",
        RiskLevel.LOW, find_duplicates,
        {"path": {"type": "string", "required": True}}, idempotent=True))

    def find_large(args):
        root = guard.resolve(args["path"])
        if not root.is_dir():
            return {"ok": False, "error": f"Not a folder: {root}"}
        min_bytes = int(float(args.get("min_size_mb") or 10) * 1024 * 1024)
        limit = int(args.get("limit") or 20)
        found = []
        for path in _walk_files(root):
            try:
                size = path.stat().st_size
            except OSError:
                continue
            if size >= min_bytes:
                found.append({"path": str(path), "size_bytes": size})
        found.sort(key=lambda f: -f["size_bytes"])
        return {"ok": True, "verified": True, "files": found[:limit],
                "count": len(found),
                "message": f"Found {len(found)} large file(s)."}

    registry.register(Tool(
        "find_large_files", "Find files at/above a size threshold",
        RiskLevel.LOW, find_large,
        {"path": {"type": "string", "required": True},
         "min_size_mb": {"type": "number"},
         "limit": {"type": "integer"}}, idempotent=True))

    def recent_files(args):
        root = guard.resolve(args["path"])
        if not root.is_dir():
            return {"ok": False, "error": f"Not a folder: {root}"}
        days = float(args.get("days") or 7)
        limit = int(args.get("limit") or 20)
        cutoff = time.time() - days * 86400
        found = []
        for path in _walk_files(root):
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            if mtime >= cutoff:
                found.append({"path": str(path), "modified_at": mtime})
        found.sort(key=lambda f: -f["modified_at"])
        return {"ok": True, "verified": True, "files": found[:limit],
                "count": len(found),
                "message": f"Found {len(found)} recently modified file(s)."}

    registry.register(Tool(
        "recent_files", "Find recently modified files",
        RiskLevel.LOW, recent_files,
        {"path": {"type": "string", "required": True},
         "days": {"type": "number"},
         "limit": {"type": "integer"}}, idempotent=True))

    # -- organize execute ------------------------------------------------------
    def organize_execute(args):
        root = guard.resolve(args["path"])
        if not root.is_dir():
            return {"ok": False, "error": f"Not a folder: {root}"}
        planned = []
        for child in sorted(root.iterdir()):
            if not child.is_file():
                continue
            destination = root / _category_for(child) / child.name
            planned.append((child, destination))
        if args.get("preview"):
            return {"ok": True, "verified": True, "moved": 0,
                    "planned": [{"from": str(s), "to": str(d)}
                                for s, d in planned],
                    "message": (f"Preview: {len(planned)} file(s) would "
                                "move. Nothing moved yet.")}
        moves, skipped = [], []
        for source, destination in planned:
            destination = guard.resolve(destination)
            if destination.exists():
                skipped.append(str(destination))
                continue  # never overwrite
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(destination))
            if destination.exists() and not source.exists():
                moves.append({"from": str(source), "to": str(destination)})
        undo_id = store.log_undo("organize_execute",
                                 {"kind": "organize", "moves": moves})
        return {"ok": True, "verified": True, "moved": len(moves),
                "skipped_conflicts": skipped, "undo_id": undo_id,
                "moves": moves,
                "message": (f"Organized {len(moves)} file(s); "
                            f"{len(skipped)} conflict(s) skipped. "
                            "Undo manifest saved.")}

    registry.register(Tool(
        "organize_execute",
        "Organize a folder for real (approval, undo manifest)",
        RiskLevel.MODERATE, organize_execute,
        {"path": {"type": "string", "required": True},
         "preview": {"type": "boolean"}}))

    # -- clipboard ---------------------------------------------------------------
    def clipboard_get(args):
        backend, source = _clipboard_backend(clipboard_backend)
        if backend is None:
            return {"ok": False,
                    "error": ("Clipboard is unavailable on this platform "
                              "without pyperclip; on Windows the built-in "
                              "clipboard is used. Not faking content.")}
        try:
            text = backend.get_text()
        except Exception as exc:
            return {"ok": False, "error": f"Clipboard read failed: {exc}"}
        return {"ok": True, "verified": True, "source": source,
                "text": text, "message": "Clipboard text read."}

    registry.register(Tool(
        "clipboard_get", "Read clipboard text (approval: privacy)",
        RiskLevel.MODERATE, clipboard_get, {}))

    def clipboard_set(args):
        backend, source = _clipboard_backend(clipboard_backend)
        if backend is None:
            return {"ok": False,
                    "error": ("Clipboard is unavailable on this platform "
                              "without pyperclip; on Windows the built-in "
                              "clipboard is used. Nothing was copied.")}
        try:
            backend.set_text(args["text"])
            verified = backend.get_text() == args["text"]
        except Exception as exc:
            return {"ok": False, "error": f"Clipboard write failed: {exc}"}
        return {"ok": True, "verified": verified, "source": source,
                "message": "Text copied to clipboard."}

    registry.register(Tool(
        "clipboard_set", "Copy text to clipboard (approval)",
        RiskLevel.MODERATE, clipboard_set,
        {"text": {"type": "string", "required": True}}))
