"""Planner: turns an intent into ordered, permission-checked tool steps."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .intent import Intent
from .language import detect_language


@dataclass
class Step:
    tool: str
    args: dict
    description: str


@dataclass
class Plan:
    intent: str
    steps: list = field(default_factory=list)
    summary: str = ""


def build_plan(intent: Intent, default_root) -> Plan:
    root = Path(default_root)
    e = intent.entities
    name = intent.name

    def target_path() -> str:
        target = e.get("target") or ""
        return str(root / target) if target else str(root)

    if name == "open_app":
        return Plan(name, [Step("open_application", {"app": e.get("app", "")},
                                f"Open {e.get('app', 'application')}")],
                    "Launch the requested application.")
    if name == "close_app":
        return Plan(name, [Step("close_application", {"app": e.get("app", "")},
                                f"Close {e.get('app', 'application')}")],
                    "Closing apps is high-risk and needs explicit confirmation.")
    if name == "search_files":
        return Plan(name, [Step("search_files",
                                {"path": str(root),
                                 "query": e.get("query", ""),
                                 "extension": e.get("extension", "")},
                                "Search approved folders for matching files")],
                    "Search files by name/extension.")
    if name == "create_folder":
        folder = e.get("name") or "New Folder"
        return Plan(name, [Step("create_directory",
                                {"path": str(root / folder)},
                                f"Create folder '{folder}'")],
                    "Create the folder after approval.")
    if name == "organize_preview":
        return Plan(name, [Step("organize_preview", {"path": target_path()},
                                "Preview how files would be organized "
                                "(moves nothing)")],
                    "Preview only. No file is moved in this phase.")
    if name == "system_info":
        return Plan(name, [Step("system_info", {}, "Read system information")],
                    "Report CPU/RAM/disk/platform.")
    if name == "create_reminder":
        return Plan(name, [Step("create_reminder",
                                {"text": e.get("text", "Reminder")},
                                "Save the reminder")],
                    "Store the reminder in local memory.")
    if name == "explain_screen":
        return Plan(name, [Step("explain_screen",
                                {"language": detect_language(intent.raw)},
                                "Read the screen with OCR and explain "
                                "it (approval required)")],
                    "Explain the screen after approval; sensitive "
                    "screens are not read in detail.")
    if name == "list_windows":
        return Plan(name, [Step("list_windows", {},
                                "List visible windows")],
                    "Report visible window titles.")
    if name == "screenshot":
        return Plan(name, [Step("capture_screenshot", {},
                                "Capture the screen after approval")],
                    "Screenshot needs approval (privacy).")
    if name == "list_directory":
        return Plan(name, [Step("list_directory", {"path": target_path()},
                                "List files in the folder")],
                    "List directory contents.")
    if name == "file_hash":
        return Plan(name, [Step("calculate_file_hash",
                                {"path": e.get("path", "")},
                                "Calculate the file hash")],
                    "Hash the requested file.")
    if name == "undo_last":
        return Plan(name, [Step("undo_last_operation", {},
                                "Undo the last file operation")],
                    "Undo after approval.")
    if name == "find_duplicates":
        return Plan(name, [Step("find_duplicates",
                                {"path": target_path()},
                                "Find duplicate files by hash")],
                    "Report duplicates; delete nothing.")
    if name == "find_large_files":
        return Plan(name, [Step("find_large_files",
                                {"path": target_path()},
                                "Find large files")],
                    "List the largest files.")
    if name == "recent_files":
        return Plan(name, [Step("recent_files",
                                {"path": target_path()},
                                "Find recently modified files")],
                    "List recent files.")
    if name == "list_processes":
        return Plan(name, [Step("list_running_processes", {},
                                "List running processes")],
                    "Report running processes.")
    if name == "discover_apps":
        return Plan(name, [Step("discover_applications", {},
                                "Discover installed applications")],
                    "List installed applications.")
    if name == "organize_execute":
        return Plan(name, [Step("organize_execute",
                                {"path": target_path()},
                                "Organize files for real (undo saved)")],
                    "Move files into categories after approval; "
                    "undo manifest is saved.")
    if name == "research":
        return Plan(name, [Step("research_topic",
                                {"query": e.get("query", ""),
                                 "language": detect_language(intent.raw)},
                                "Research the topic with cited sources")],
                    "Build a cited research report; single-source "
                    "claims stay labelled uncertain.")
    if name == "summarize_document":
        return Plan(name, [Step("summarize_document",
                                {"path": e.get("path", ""),
                                 "language": detect_language(intent.raw)},
                                "Summarize the document offline")],
                    "Extractive summary from the document's own lines.")
    if name == "debug_error":
        return Plan(name, [Step("debug_python_error",
                                {"traceback": e.get("traceback", intent.raw),
                                 "language": detect_language(intent.raw)},
                                "Explain the Python error")],
                    "Explain the traceback; never auto-edit code.")
    if name == "daily_summary":
        return Plan(name, [Step("daily_summary",
                                {"language": detect_language(intent.raw)},
                                "Build today's summary")],
                    "Summarize today's tasks, reminders, automations.")
    if name == "list_automations":
        return Plan(name, [Step("list_automations", {},
                                "List saved automations")],
                    "Show automations and next run times.")
    return Plan("chat", [],
                "No tool needed. RIZSHAH will answer conversationally "
                "(LLM provider arrives in Phase 2; rule-based core "
                "honestly reports this instead of faking an answer).")
