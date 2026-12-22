"""Language detection + mirrored response composition.

Basit's mandatory rule (2026-12-22): Roman Urdu in -> Roman Urdu out,
including voice. English in -> English out. Never Devanagari.
"""
from __future__ import annotations

import re

ROMAN_URDU = "roman_urdu"
ENGLISH = "english"
URDU_SCRIPT = "urdu_script"

# Strong Roman Urdu markers (verbs/pronouns/postpositions). Nouns shared
# with English (chrome, downloads, folder, system) deliberately excluded.
_ROMAN_MARKERS = {
    "kholo", "khol", "karo", "kar", "mera", "meri", "mere", "mujhe",
    "banao", "bana", "dikhao", "dikha", "hai", "hain", "ho", "naam",
    "ka", "ki", "ke", "ko", "mein", "main", "aur", "bhi", "nahi",
    "chahiye", "chalao", "band", "dhoondo", "dhoondho", "talash",
    "yaad", "dilao", "lagao", "kitni", "kitna", "kya", "kaise", "kyun",
    "kab", "kahan", "aap", "tum", "yeh", "ye", "woh", "wo", "abhi",
    "phir", "pehle", "baad", "sath", "saath", "liye", "wala", "wali",
    "assalamualaikum", "salam", "shukriya", "theek", "acha", "accha",
    "batao", "bata", "sunao", "likho", "parho", "samjhao", "dekho",
    "rakho", "hatao", "mitao", "badlo", "set", "karna", "karke",
    "hoga", "hogi", "raha", "rahi", "gaya", "gayi", "diya", "liya",
    "khulasa", "tehqeeq", "samjhao", "wajah",
}
# 'set'/'main'/'kar' can be English; they only count with another marker.
_WEAK_ROMAN = {"set", "main", "kar", "ho", "ye", "wo"}

_ENGLISH_MARKERS = {
    "open", "close", "please", "find", "search", "create", "make",
    "show", "list", "organize", "organise", "remind", "reminder",
    "the", "my", "me", "what", "how", "why", "when", "where", "is",
    "are", "can", "you", "hello", "hi", "thanks", "thank", "help",
    "tell", "give", "take", "screenshot", "system", "information",
    "named", "called", "folder", "files", "file", "downloads",
}

_URDU_SCRIPT_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")


def detect_language(text: str) -> str:
    """Return 'roman_urdu' | 'english' | 'urdu_script'."""
    raw = text or ""
    if _URDU_SCRIPT_RE.search(raw):
        return URDU_SCRIPT
    words = re.findall(r"[a-z']+", raw.lower())
    if not words:
        return ENGLISH
    roman = sum(1 for w in words if w in _ROMAN_MARKERS)
    strong_roman = sum(1 for w in words
                       if w in _ROMAN_MARKERS and w not in _WEAK_ROMAN)
    english = sum(1 for w in words if w in _ENGLISH_MARKERS)
    # A single strong Roman Urdu verb/pronoun wins over shared nouns:
    # "Chrome kholo", "mera downloads organize karo" -> Roman Urdu.
    if strong_roman >= 1 and strong_roman >= english - 1:
        return ROMAN_URDU
    if roman >= 2 and roman > english:
        return ROMAN_URDU
    return ENGLISH


def reply_language(user_language: str) -> str:
    """Urdu script is answered in Roman Urdu (Basit reads Roman Urdu;
    Devanagari is never used)."""
    return ROMAN_URDU if user_language == URDU_SCRIPT else user_language


# -- mirrored templates ---------------------------------------------------
_T = {
    "completed": {
        ROMAN_URDU: "Ho gaya Basit. {detail}",
        ENGLISH: "Done, Basit. {detail}",
    },
    "awaiting_approval": {
        ROMAN_URDU: ("Basit, ye kaam karne se pehle tumhari ijazat chahiye. "
                     "{detail} Approve karo to main aage barhta hoon."),
        ENGLISH: ("Basit, I need your approval before doing this. "
                  "{detail} Approve it and I will proceed."),
    },
    "failed": {
        ROMAN_URDU: "Basit, ye kaam nahi ho saka. {detail}",
        ENGLISH: "Basit, that could not be completed. {detail}",
    },
    "denied": {
        ROMAN_URDU: "Basit, ye kaam main khud se nahi kar sakta. {detail}",
        ENGLISH: "Basit, I cannot do that automatically. {detail}",
    },
    "clarification": {
        ROMAN_URDU: "Basit, thora sa aur bata do taake main sahi kaam karun. {detail}",
        ENGLISH: "Basit, tell me a little more so I do the right thing. {detail}",
    },
    "cancelled": {
        ROMAN_URDU: "Theek hai Basit, kaam rok diya hai. {detail}",
        ENGLISH: "Okay Basit, the task has been cancelled. {detail}",
    },
}

# Localized detail per intent for completed results, so a Roman Urdu
# reply is fully Roman Urdu instead of an English tool message.
_INTENT_DETAIL = {
    "system_info": {ROMAN_URDU: "System ki info parh li hai.",
                    ENGLISH: "I have read the system information."},
    "organize_preview": {
        ROMAN_URDU: "Preview tayyar hai, abhi kuch move nahi kiya.",
        ENGLISH: "Preview is ready; nothing has been moved yet."},
    "create_folder": {ROMAN_URDU: "Folder bana diya hai.",
                      ENGLISH: "The folder has been created."},
    "create_reminder": {ROMAN_URDU: "Reminder save kar diya hai.",
                        ENGLISH: "The reminder has been saved."},
    "search_files": {ROMAN_URDU: "Files dhoond li hain.",
                     ENGLISH: "I searched for the files."},
    "list_directory": {ROMAN_URDU: "Folder ki files dikha di hain.",
                       ENGLISH: "I have listed the folder contents."},
    "open_app": {ROMAN_URDU: "Application khol di hai.",
                 ENGLISH: "The application has been opened."},
    "screenshot": {ROMAN_URDU: "Screenshot le liya hai.",
                   ENGLISH: "The screenshot has been captured."},
    "file_hash": {ROMAN_URDU: "File ka hash nikaal liya hai.",
                  ENGLISH: "I calculated the file hash."},
    "undo_last": {ROMAN_URDU: "Aakhri kaam wapas kar diya hai.",
                  ENGLISH: "The last operation has been undone."},
    "find_duplicates": {ROMAN_URDU: "Duplicate files dhoond li hain, "
                                    "kuch delete nahi kiya.",
                        ENGLISH: "I found the duplicate files; "
                                 "nothing was deleted."},
    "find_large_files": {ROMAN_URDU: "Bari files ki list tayyar hai.",
                         ENGLISH: "The large-file list is ready."},
    "recent_files": {ROMAN_URDU: "Haal hi ki files dikha di hain.",
                     ENGLISH: "I have listed the recent files."},
    "list_processes": {ROMAN_URDU: "Chal rahe program dikha diye hain.",
                       ENGLISH: "I have listed the running processes."},
    "discover_apps": {ROMAN_URDU: "Installed applications dhoond li hain.",
                      ENGLISH: "I discovered the installed applications."},
    "explain_screen": {ROMAN_URDU: "Screen parh li hai.",
                       ENGLISH: "I have read the screen."},
    "list_windows": {ROMAN_URDU: "Khuli windows dikha di hain.",
                     ENGLISH: "I have listed the open windows."},
    "research": {ROMAN_URDU: "Research report tayyar hai, sources ke "
                             "saath. Jo baat confirm nahi hui woh "
                             "ghair-yaqeeni likhi hai.",
                 ENGLISH: "The research report is ready with sources; "
                          "unconfirmed claims are labelled uncertain."},
    "summarize_document": {
        ROMAN_URDU: "Document ka khulasa tayyar hai.",
        ENGLISH: "The document summary is ready."},
    "debug_error": {ROMAN_URDU: "Error ki wajah samjha di hai, code "
                                "khud edit nahi kiya.",
                    ENGLISH: "I explained the error; I did not edit "
                             "your code."},
    "daily_summary": {ROMAN_URDU: "Aaj ka khulasa tayyar hai.",
                      ENGLISH: "Today's summary is ready."},
    "list_automations": {
        ROMAN_URDU: "Automations dikha di hain; ye sirf tab chalti "
                    "hain jab RIZSHAH khula ho.",
        ENGLISH: "Automations listed; they only run while RIZSHAH "
                 "is open."},
    "organize_execute": {ROMAN_URDU: "Files organize kar di hain, undo "
                                     "bhi save hai.",
                         ENGLISH: "Files are organized and undo is saved."},
}


def compose_reply(status: str, language: str, intent: str = "",
                  detail: str = "", data: dict | None = None) -> str:
    """Build the user-facing reply in the user's own language."""
    lang = reply_language(language)
    data = data or {}
    if status == "completed" and intent == "explain_screen" \
            and data.get("summary"):
        # The OCR summary is already composed in the user's language.
        return data["summary"]
    if status == "completed" and intent in _INTENT_DETAIL:
        text = _INTENT_DETAIL[intent][lang]
        # Attach useful counts without switching language.
        if intent == "organize_preview" and data.get("total_files") is not None:
            n = data["total_files"]
            text += (f" Kul {n} file(s) organize hongi." if lang == ROMAN_URDU
                     else f" {n} file(s) would be organized.")
        if intent == "search_files" and data.get("count") is not None:
            n = data["count"]
            text += (f" {n} file(s) mili hain." if lang == ROMAN_URDU
                     else f" Found {n} file(s).")
        return _T["completed"][lang].format(detail=text)
    if status == "awaiting_approval" and intent in _INTENT_DETAIL:
        # Fully mirrored approval text (no English diagnostic inside a
        # Roman Urdu reply); the exact action is in the plan/preview UI.
        action = {
            ROMAN_URDU: "Ye moderate-risk kaam hai.",
            ENGLISH: "This is a moderate-risk action.",
        }[lang]
        return _T["awaiting_approval"][lang].format(detail=action)
    template = _T.get(status, _T["failed"])[lang]
    # For failures the technical detail may be English; keep it
    # (it is diagnostic), but the framing sentence mirrors the user.
    return template.format(detail=detail).strip()
