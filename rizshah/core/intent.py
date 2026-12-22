"""Rule-based intent detection (English + Roman Urdu basics).

This is deliberately transparent and testable. An LLM provider can replace or
augment this layer later, but the tool/permission layer below it stays the
same, so a model can never bypass safety checks.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Intent:
    name: str
    confidence: float
    entities: dict = field(default_factory=dict)
    raw: str = ""


_EXTENSIONS = ("pdf", "docx", "xlsx", "pptx", "txt", "csv", "py", "js", "ts",
               "json", "md", "png", "jpg", "jpeg", "zip", "mp4", "mp3")


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip(" .!?\"'")


def detect_intent(text: str) -> Intent:
    raw = text or ""
    t = _clean(raw.lower())
    if not t:
        return Intent("chat", 0.0, {}, raw)

    # --- screen vision (v0.14, before screenshot) -------------------------
    # Basit's explicit command only: "screen dekho" etc. The full
    # text rides along as the vision question ("screen par error
    # kya hai, parh kar batao").
    if re.search(r"\b(screen dekho|meri screen dekho|screen check "
                 r"karo|screen analy[sz]e|screen parho|screen par kya|"
                 r"screen pe kya|screen mein kya|screen par .*batao|"
                 r"screen pe .*batao|what is on (my |the )?screen|"
                 r"explain (my |the )?screen|look at (my |the )?"
                 r"screen|screen explain karo|screen par kya nazar|"
                 r"ye screen par kya hai)\b", t):
        return Intent("explain_screen", 0.95, {"question": raw}, raw)
    if re.search(r"\b(open windows|visible windows|kaun si windows|"
                 r"windows dikhao)\b", t):
        return Intent("list_windows", 0.88, {}, raw)

    # --- Phase 8: debug / summarize / research ---------------------------
    if "traceback" in t or re.search(
            r"\b(debug|error samjhao|ye error|is error|error ki wajah|"
            r"error explain)\b", t):
        return Intent("debug_error", 0.9, {"traceback": raw}, raw)
    if re.search(r"\b(daily summary|aaj ka khulasa|roz ka khulasa|"
                 r"aaj ki report)\b", t):
        return Intent("daily_summary", 0.92, {}, raw)
    if re.search(r"\b(summarize|summarise|summary|khulasa)\b", t):
        m = re.search(r"([\w\-./\\]+\.(?:pdf|docx|xlsx|pptx|txt|md|csv|json))",
                      raw, re.I)
        return Intent("summarize_document", 0.9,
                      {"path": m.group(1) if m else ""}, raw)
    if re.search(r"\b(research|tehqeeq)\b", t) or \
            "internet par" in t or "web par search" in t or \
            "online maloomat" in t:
        query = re.sub(
            r"\b(research|tehqeeq|karo|kar do|please|internet par|"
            r"web par search|online maloomat|about|on|ke baare mein|"
            r"par)\b", " ", t)
        return Intent("research", 0.9, {"query": _clean(query)}, raw)

    # --- Phase 9: daily summary / automations -----------------------------
    if re.search(r"\b(daily summary|aaj ka khulasa|roz ka khulasa|"
                 r"aaj ki report)\b", t):
        return Intent("daily_summary", 0.9, {}, raw)
    if re.search(r"\b(automations?|schedules?)\b", t) and \
            re.search(r"\b(list|show|dikhao|kya hain)\b", t):
        return Intent("list_automations", 0.88, {}, raw)

    # --- screenshot -----------------------------------------------------
    if re.search(r"\b(screenshot|screen\s?shot|screen capture)\b", t) or \
            "screen ki photo" in t:
        return Intent("screenshot", 0.95, {}, raw)

    # --- system info ----------------------------------------------------
    if re.search(r"\b(system info|system information|cpu|ram|disk space|"
                 r"storage|memory kitni|system ki info|pc ki info)\b", t):
        return Intent("system_info", 0.92, {}, raw)

    # --- Phase 4 desktop intents -----------------------------------------
    if re.search(r"\b(undo|wapas karo|wapas kar do|peeche karo)\b", t):
        return Intent("undo_last", 0.92, {}, raw)
    if re.search(r"\b(duplicate|duplicates)\b", t):
        target = "Downloads" if "download" in t else ""
        return Intent("find_duplicates", 0.9, {"target": target}, raw)
    if re.search(r"\b(large|bari|badi|big)\b.*\bfiles?\b", t) or \
            "bari files" in t:
        target = "Downloads" if "download" in t else ""
        return Intent("find_large_files", 0.88, {"target": target}, raw)
    if re.search(r"\b(recent|recently|haal hi|nayi|naye)\b.*\bfiles?\b", t):
        target = "Downloads" if "download" in t else ""
        return Intent("recent_files", 0.88, {"target": target}, raw)
    if re.search(r"\b(running processes|processes|chal rahe program|"
                 r"kaun se program chal)\b", t):
        return Intent("list_processes", 0.9, {}, raw)
    if re.search(r"\b(installed apps|installed applications|"
                 r"kaun si apps|apps dikhao|applications list)\b", t):
        return Intent("discover_apps", 0.88, {}, raw)
    if ("organize" in t or "tartib" in t) and \
            re.search(r"\b(move|execute|asal mein|sach mein|kar do)\b", t):
        target = "Downloads" if "download" in t else ""
        return Intent("organize_execute", 0.9, {"target": target}, raw)

    # --- organize preview ----------------------------------------------
    if ("organize" in t or "organise" in t or "tartib" in t) and \
            re.search(r"\b(downloads?|folder|files?)\b", t):
        target = "Downloads" if "download" in t else ""
        return Intent("organize_preview", 0.9, {"target": target}, raw)

    # --- reminder --------------------------------------------------------
    m = re.search(r"(?:remind me(?: to)?|reminder(?: lagao| set karo)?|"
                  r"yaad dilao(?: ke)?)\s+(.+)", t)
    if m or t.startswith("reminder"):
        reminder_text = _clean(m.group(1)) if m else _clean(t.replace("reminder", "", 1))
        return Intent("create_reminder", 0.9,
                      {"text": reminder_text or "Reminder"}, raw)

    # --- create folder ---------------------------------------------------
    if re.search(r"\b(folder|directory)\b", t) and \
            re.search(r"\b(create|make|banao|bana do|new)\b", t):
        name = ""
        # Preserve the user's casing for the folder name ("AI Projects",
        # not "ai projects"): match on the original text, case-insensitively.
        original = _clean(raw)
        # Roman Urdu first: "AI Projects naam ka folder banao"
        m = re.search(r"^([\w\- ]+?)\s+naam ka\s+folder\s+banao",
                      original, re.I)
        if m:
            name = _clean(m.group(1))
        if not name:
            m = re.search(r"(?:named|called)\s+([\w\- ]+)$", original, re.I)
            if m:
                name = _clean(m.group(1))
        if not name:
            m = re.search(r"^([\w\- ]+?)\s+folder\s+banao", original, re.I)
            if m:
                name = _clean(m.group(1))
        if not name:
            m = re.search(r"folder\s+(?:banao\s+)?([\w\-]+)$", original, re.I)
            if m and m.group(1).lower() not in ("banao", "create", "make"):
                name = _clean(m.group(1))
        return Intent("create_folder", 0.9, {"name": name or "New Folder"}, raw)

    # --- close app -------------------------------------------------------
    m = re.search(r"^(?:close|band karo|band kar do)\s+(.+)$", t) or \
        re.search(r"^(.+?)\s+(?:band karo|band kar do|close karo)$", t)
    if m:
        return Intent("close_app", 0.88, {"app": _clean(m.group(1))}, raw)

    # --- open app --------------------------------------------------------
    m = re.search(r"^(?:please\s+)?(?:open|launch|start|kholo|chalao)\s+(.+)$", t) or \
        re.search(r"^(.+?)\s+(?:kholo|chalao|open karo|launch karo)$", t)
    if m:
        app = _clean(re.sub(r"\b(app|application|please)\b", "", m.group(1)))
        # "open my downloads folder" is a folder request, not an app.
        if "folder" not in app and "file" not in app:
            return Intent("open_app", 0.9, {"app": app}, raw)

    # --- file hash -------------------------------------------------------
    if "hash" in t:
        m = re.search(r"(?:of|for|ka)\s+(\S+)", t)
        return Intent("file_hash", 0.85,
                      {"path": m.group(1) if m else ""}, raw)

    # --- list directory --------------------------------------------------
    if re.search(r"\b(list|show|dikhao)\b.*\b(files?|folder|directory)\b", t) or \
            re.search(r"\bfiles?\s+dikhao\b", t):
        target = "Downloads" if "download" in t else ""
        return Intent("list_directory", 0.85, {"target": target}, raw)

    # --- search files ----------------------------------------------------
    if re.search(r"\b(find|search|dhoondo|dhoondho|talash|locate)\b", t):
        query = re.sub(r"\b(find|search|dhoondo|dhoondho|talash|locate|"
                       r"for|my|the|file|files|karo|please)\b", " ", t)
        query = _clean(query)
        ext = ""
        for candidate in _EXTENSIONS:
            if re.search(rf"\b{candidate}\b", t):
                ext = candidate
                query = _clean(re.sub(rf"\b{candidate}\b", " ", query))
                break
        return Intent("search_files", 0.88,
                      {"query": query, "extension": ext}, raw)

    # --- fallback chat ---------------------------------------------------
    return Intent("chat", 0.4, {}, raw)
