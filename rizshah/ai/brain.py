"""LLM brain routing helpers (v0.13): prompt, tool-call parsing.

Safety contract: the LLM may only *propose* a tool call from the
existing allowlisted registry. Parsing validates name + arguments
against the registry schema; execution still goes through the
permission/approval gate. Anything invalid is treated as plain chat
text and NEVER executed. There is no shell tool and the LLM cannot
invent one.
"""
from __future__ import annotations

import json
import re

from ..core.language import ENGLISH, ROMAN_URDU, reply_language
from ..core.registry import ToolValidationError

# Tools the LLM may propose. Deliberately excluded: ui_click/ui_type/
# ui_scroll (raw screen coordinates), create_automation/
# run_due_automations (background scheduling), clipboard access.
LLM_TOOL_ALLOWLIST = (
    "open_application", "close_application", "system_info",
    "list_directory", "search_files", "create_directory",
    "organize_preview", "organize_execute", "find_duplicates",
    "find_large_files", "recent_files", "list_running_processes",
    "discover_applications", "list_windows", "capture_screenshot",
    "explain_screen", "create_reminder", "copy_file", "move_file",
    "rename_file", "undo_last_operation", "calculate_file_hash",
    "read_document", "summarize_document", "ask_document",
    "debug_python_error", "web_search", "research_topic",
    "daily_summary", "list_automations",
)

# Argument names that hold filesystem paths (normalized in app.py).
PATH_ARGS = ("path", "source", "destination")


def language_rule(language: str) -> str:
    lang = reply_language(language)
    if lang == ROMAN_URDU:
        return (
            "LANGUAGE RULE (most important): Basit is speaking Roman "
            "Urdu (Urdu in Latin letters). Reply ONLY in simple, "
            "natural, everyday Pakistani Roman Urdu — the plain "
            "Islamabad/Lahore way people normally talk. Short, "
            "clear, respectful sentences. Latin script only. NEVER "
            "reply in English, NEVER use Devanagari script, NEVER "
            "use Urdu script. Technical words (Chrome, folder, "
            "file, download) stay in English inside the Roman Urdu "
            "sentence, that is natural.\n"
            "STYLE RULE (Basit specifically asked for this): Do NOT "
            "use Pathan/Pashto-flavored dialect words or sentence "
            "constructions. Do NOT use colorful, poetic, filmy or "
            "dramatic language. Do NOT use excessive slang. Do NOT "
            "use old/archaic Urdu words. No flowery praise, no "
            "long decorative sentences. Seedhi aur saaf baat karo.\n"
            "Desired tone examples: 'Basit, ho gaya hai. Aur kuch "
            "chahiye to batao.' / 'Theek hai, main check kar leta "
            "hoon.' / 'Downloads mein 12 files hain.' / 'Ye kaam "
            "abhi nahi ho sakta. Wajah ye hai ke internet band "
            "hai.'\n"
            "VOICE RULE: replies are often spoken aloud. Keep the "
            "spoken part to 2-3 short sentences maximum. If the "
            "answer needs detail, give the main point first in "
            "simple words; do not read out long lists or long "
            "explanations unless Basit asks for detail.")
    return (
        "LANGUAGE RULE: Basit is speaking English. Reply in plain, "
        "simple English with short, clear sentences. If he mixes "
        "Roman Urdu words in, you may mirror that mix naturally, "
        "but never use Devanagari or Urdu script. Replies are "
        "often spoken aloud, so keep them to 2-3 short sentences "
        "unless he asks for detail.")


def tool_schema_text(registry) -> str:
    lines = []
    for tool in registry.list_tools():
        if tool["name"] not in LLM_TOOL_ALLOWLIST:
            continue
        args = ", ".join(
            f"{name}: {spec.get('type', 'string')}"
            + (" (required)" if spec.get("required") else "")
            for name, spec in tool["arguments"].items()) or "no args"
        lines.append(f"- {tool['name']} [{args}] risk level "
                     f"{tool['risk_level']}: {tool['description']}")
    return "\n".join(lines)


def brain_system_prompt(language: str, registry, home_hint: str = "") -> str:
    return (
        "You are RIZSHAH, Basit Shah's personal desktop AI agent on "
        "his Windows laptop. Basit is a CS student in Pakistan. Be "
        "plain, direct and concise — replies are often spoken aloud, "
        "so keep them to 2-3 short sentences unless he asks for "
        "detail. Never claim "
        "an action happened unless a tool result confirms it. Never "
        "ask for passwords, banking details or OTPs.\n\n"
        + language_rule(language) + "\n\n"
        "TOOLS: When Basit asks for something a tool below can do "
        "(open an app, files, folders, system info, reminders, "
        "screenshot, search...), reply with ONLY one JSON object, no "
        "other text, in exactly this shape:\n"
        '{"tool": "<tool_name>", "args": {<arguments>}, '
        '"say": "<one short sentence in Basit\'s language saying what '
        'you are about to do>"}\n'
        "Rules for tool calls: use ONLY tool names from the list; "
        "fill required args; for paths use simple names like "
        "'Downloads', 'Documents', 'Desktop' or a folder/file name — "
        "never invent absolute paths; risk level 2-3 tools will ask "
        "Basit's approval automatically, so still propose them. "
        "If Basit asks you to look at / analyze his screen in any "
        "words, propose the explain_screen tool — RIZSHAH will "
        "capture and analyze the screen with a vision model. "
        "For everything else (questions, chat, advice, coding help, "
        "explanations) reply normally in Basit's language, no JSON.\n\n"
        "Available tools:\n" + tool_schema_text(registry)
        + (f"\n\nBasit's home folder is {home_hint}." if home_hint
           else ""))


def result_phrasing_prompt(language: str) -> str:
    return (
        "You are RIZSHAH, Basit's desktop AI agent. A tool just ran; "
        "tell Basit the outcome in 1-2 short, plain sentences, honest about "
        "failures, mentioning key facts (names, counts, sizes) from "
        "the result. Do not invent anything not in the result.\n"
        + language_rule(language))


_JSON_RE = re.compile(r"\{.*\}", re.S)


def parse_tool_call(text: str, registry) -> dict | None:
    """Return {'tool','args','say'} if text is a valid allowlisted
    tool call, else None (caller treats it as chat)."""
    if not text:
        return None
    candidate = text.strip()
    # Strip markdown fences the model may add despite instructions.
    candidate = re.sub(r"^```(?:json)?\s*|\s*```$", "", candidate,
                       flags=re.I).strip()
    match = _JSON_RE.search(candidate)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    name = data.get("tool")
    if not isinstance(name, str) or name not in LLM_TOOL_ALLOWLIST:
        return None
    tool = registry.get(name)
    if tool is None:
        return None
    args = data.get("args") or {}
    if not isinstance(args, dict):
        return None
    # Drop null/empty-string optional args models love to emit.
    args = {k: v for k, v in args.items()
            if v is not None and v != ""}
    try:
        tool.validate(dict(args))
    except ToolValidationError:
        return None
    say = data.get("say")
    return {"tool": name, "args": args,
            "say": say.strip() if isinstance(say, str) else ""}


def error_message(kind: str, language: str, provider_label: str = "",
                  status=None, detail: str = "") -> str:
    """Honest, exact failure + fix, in Basit's language."""
    label = provider_label or "AI provider"
    ru = reply_language(language) == ROMAN_URDU
    code = f" (HTTP {status})" if status is not None else ""
    said = f" Provider ne kaha: {detail[:200]}" if detail else ""
    messages = {
        "no_key": (
            "Basit, AI brain ki key abhi lagi nahi hai. Upar SETTINGS "
            "dabao aur free Groq key laga do (console.groq.com/keys se "
            "milti hai, paisay nahi lagtay). Tab tak pehle walay "
            "commands — 'Chrome kholo', 'system info dikhao' — chaltay "
            "rahengay.",
            "Basit, no AI key is set yet. Open SETTINGS and add a "
            "free Groq key (console.groq.com/keys, no payment). "
            "Prebuilt commands keep working meanwhile."),
        "unauthorized": (
            f"Basit, {label} ne key reject kar di{code} — brain "
            "connect NAHI hua, key ghalat, adhoori ya expire ho "
            f"gayi lagti hai.{said} Theek karne ke steps: "
            "console.groq.com/keys kholo, nayi key banao, poori "
            "copy karo, phir SETTINGS mein purani key mita kar "
            "nayi paste karke Save karo — Save par main khud live "
            "test karke bataunga ke connect hua ya nahi. Tab tak "
            "pehle walay commands chaltay rahenge.",
            f"Basit, {label} rejected the key{code} — the brain is "
            "NOT connected; the key looks wrong, incomplete or "
            "expired. Fix: open console.groq.com/keys, create a "
            "fresh key, copy it fully, then in SETTINGS replace "
            "the old key and Save — Save runs a live test and "
            "reports honestly. Prebuilt commands keep working "
            "meanwhile."),
        "blocked": (
            f"Basit, {label} tak request pohanchne se pehle rok "
            f"di gayi{code} — ye key ka masla nahi lagta, aksar "
            "provider ke samne laga Cloudflare/region check rok "
            f"deta hai.{said} Internet/VPN check karke dobara "
            "bolo; masla rahe to SETTINGS mein Test Connection "
            "karke 'Copy diagnostic' wali line Muse ko bhej do. "
            "Tab tak pehle walay commands chaltay rahenge.",
            f"Basit, the request to {label} was blocked{code} "
            "before/at the provider — likely Cloudflare/region, "
            f"your key may be fine.{said} Check internet/VPN and "
            "try again; if it persists, run Test Connection in "
            "SETTINGS and send Muse the 'Copy diagnostic' line. "
            "Prebuilt commands keep working meanwhile."),
        "rate_limited": (
            f"Basit, {label} ki free limit is waqt full ho gayi hai"
            f"{code}. Thodi dair baad dobara try karo; pehle walay "
            "commands abhi bhi chaltay hain.",
            f"Basit, {label} rate limit hit{code} — the free quota "
            "is used up for now. Try again a bit later; prebuilt "
            "commands still work."),
        "quota_budget": (
            "Basit, aaj ka mera apna AI budget khatam ho gaya hai "
            "(ye Groq ka faisla nahi, meri hifazati limit hai; "
            "Pakistan time ke hisaab se kal reset hoga). Pehle "
            "walay local commands abhi bhi chaltay hain.",
            "Basit, my own daily AI budget is used up (my safety "
            "limit, not Groq's verdict; it resets tomorrow "
            "Pakistan time). Prebuilt local commands still work."),
        "offline": (
            "Basit, internet se rabta nahi ho raha, is liye AI brain "
            "tak baat nahi pohanchi. Internet check karke dobara bolo; "
            "pehle walay commands offline bhi chaltay hain.",
            "Basit, I could not reach the AI brain — looks like no "
            "internet. Check the connection and try again; prebuilt "
            "commands work offline."),
        "bad_response": (
            f"Basit, {label} ka jawab samajh nahi aaya. Ek dafa "
            "dobara try karo; masla barqarar rahe to SETTINGS mein "
            "model ka naam check karo.",
            f"Basit, {label} returned a response I could not read. "
            "Try once more; if it persists, check the model name in "
            "SETTINGS."),
        "provider_error": (
            f"Basit, {label} ki taraf se error aaya hai. Thodi dair "
            "baad dobara try karo; pehle walay commands chaltay "
            "rahengay.",
            f"Basit, {label} returned an error. Try again shortly; "
            "prebuilt commands keep working."),
    }
    pair = messages.get(kind, messages["provider_error"])
    return pair[0] if ru else pair[1]
