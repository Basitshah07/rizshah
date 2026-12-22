"""Explain-screen (Phase 6): OCR text -> honest offline summary.

Screen text is untrusted data. It is summarized, never obeyed as
instructions. Sensitive screens are not read back in detail.
"""
from __future__ import annotations

import re

from ..core.language import ROMAN_URDU, reply_language
from .guard import assess_sensitive


def explain_screen_text(text: str, language: str = "english",
                        window_titles=None) -> dict:
    lang = reply_language(language)
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    assessment = assess_sensitive(text or "",
                                  " ".join(window_titles or []))
    if assessment.sensitive:
        summary = (
            "Basit, screen par sensitive cheez lag rahi hai "
            f"({', '.join(assessment.reasons)}). Main isay tafseel se "
            "nahi parhunga aur is par koi automation bhi nahi karunga."
            if lang == ROMAN_URDU else
            "Basit, this looks like a sensitive screen "
            f"({', '.join(assessment.reasons)}). I will not read it "
            "back in detail or automate anything on it.")
        return {"ok": True, "verified": True, "sensitive": True,
                "reasons": assessment.reasons, "summary": summary,
                "message": summary, "line_count": len(lines)}
    if not lines:
        summary = (
            "Basit, screen par parhne layak text nahi mila. Ho sakta "
            "hai screen khali ho ya OCR ko text nazar na aaya ho."
            if lang == ROMAN_URDU else
            "Basit, I could not read any text on the screen. It may "
            "be blank, or OCR could not see the text.")
        return {"ok": True, "verified": True, "sensitive": False,
                "summary": summary, "message": summary, "line_count": 0}

    headings = lines[:3]
    numbers = re.findall(r"\b\d[\d,.:%]*\b", text or "")
    windows = [t for t in (window_titles or []) if t][:3]
    if lang == ROMAN_URDU:
        parts = [f"Screen par {len(lines)} line(s) parhi hain."]
        parts.append("Upar ye nazar aa raha hai: "
                     + " | ".join(headings) + ".")
        if windows:
            parts.append("Khuli windows: " + ", ".join(windows) + ".")
        if numbers:
            parts.append(f"Kuch numbers bhi hain, jaise {numbers[0]}.")
    else:
        parts = [f"I read {len(lines)} line(s) on the screen."]
        parts.append("At the top it shows: "
                     + " | ".join(headings) + ".")
        if windows:
            parts.append("Open windows: " + ", ".join(windows) + ".")
        if numbers:
            parts.append(f"There are numbers too, e.g. {numbers[0]}.")
    summary = " ".join(parts)
    return {"ok": True, "verified": True, "sensitive": False,
            "summary": summary, "message": summary,
            "line_count": len(lines), "headings": headings,
            "windows": windows}
