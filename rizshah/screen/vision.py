"""Screen vision (v0.14): Basit asked "ye mere laptop ki screen ko
nahi dekh sakta aur na analyze kar sakta hai" — now it can, ONLY
when he explicitly commands it ("screen dekho" / 👁 SCREEN chip).

Privacy contract:
- Capture happens ONLY on his explicit command. Never background,
  never periodic, never on startup.
- The screenshot lives in memory as JPEG bytes; it is never written
  to disk by this path and is sent only to his configured provider
  (Groq free vision model qwen/qwen3.8-27b by default) with his key.
- Sensitive guard: questions asking for passwords/OTP/banking/card
  details are refused before any capture, AND (v0.14.9) the
  foreground window title is checked locally before capture —
  a banking/password/OTP/payment title means no screenshot is
  taken or sent at all. Title check is a heuristic, not OCR.
  The vision system prompt also forbids reading such details out.
"""
from __future__ import annotations

import base64
import io
import re

from ..core.language import ROMAN_URDU, reply_language
from .guard import assess_sensitive
from .providers import ScreenUnavailable, foreground_window_title

MAX_WIDTH = 1600
JPEG_QUALITY = 80

DEFAULT_QUESTION_UR = ("Meri laptop screen dekho aur tafseel se "
                       "batao ke screen par kya hai — kaun si apps/"
                       "windows khuli hain, kya text ya error nazar "
                       "aa raha hai.")
DEFAULT_QUESTION_EN = ("Look at my laptop screen and describe in "
                       "detail what is on it — which apps/windows "
                       "are open and what text or errors are visible.")

# Asking RIZSHAH to READ OUT secrets from the screen is refused
# outright, before capture. (Merely having a login page open while
# asking "screen par kya hai" is handled by the vision prompt's
# never-read-secrets rule + a warning line in the reply.)
_SECRET_ASK = re.compile(
    r"(password|passcode|otp|pin code|card number|cvv|iban|"
    r"account number|bank details?|secret key|seed phrase)"
    r"[^.]{0,40}(batao|dikhao|parho|read|tell|show|kya hai|"
    r"likha hai)|"
    r"(batao|dikhao|parho|read|tell me|show me)[^.]{0,40}"
    r"(password|passcode|otp|pin code|card number|cvv|iban|"
    r"account number|secret key|seed phrase)",
    re.I)


def foreground_sensitive_reasons(title_provider=None) -> list:
    """Pre-vision gate (v0.14.9, monitor P0): check the
    foreground window TITLE locally before any capture/upload.
    Returns refusal reasons or []. A title provider returning
    None (non-Windows, or the check itself failed) cannot
    prove the screen safe — callers proceed, and that limit
    is stated in README/KNOWN_ISSUES, never hidden. Title
    check is a heuristic, not OCR: a clean title can still
    hide sensitive content."""
    provider = title_provider or foreground_window_title
    try:
        title = provider()
    except Exception:
        title = None
    if not title:
        return []
    return assess_sensitive(title).reasons


def sensitive_question(question: str) -> list:
    """Reasons this screen question must be refused, or []."""
    if _SECRET_ASK.search(question or ""):
        return ["credentials/secrets parhne ki request"]
    return []


def capture_screen_jpeg(max_width: int = MAX_WIDTH,
                        quality: int = JPEG_QUALITY,
                        grabber=None) -> tuple[bytes, int, int]:
    """Full-screen capture -> (jpeg_bytes, width, height).

    In-memory only. Multi-monitor via all_screens=True where the
    platform supports it, plain grab() otherwise. `grabber` is
    injectable for tests (returns a PIL Image)."""
    if grabber is not None:
        image = grabber()
    else:
        try:
            from PIL import ImageGrab
        except ImportError as exc:
            raise ScreenUnavailable(
                "Screen capture needs Pillow, jo is build mein "
                "nahi mila. (Pillow missing — cannot capture, "
                "nothing was faked.)") from exc
        try:
            image = ImageGrab.grab(all_screens=True)
        except TypeError:
            image = ImageGrab.grab()
        except Exception as exc:
            raise ScreenUnavailable(
                "Screen capture fail ho gaya — ho sakta hai koi "
                "protected window (banking/DRM) screen par ho. "
                f"(detail: {exc})") from exc
    if image is None:
        raise ScreenUnavailable("Screen capture khaali aaya.")
    image = image.convert("RGB")
    if image.width > max_width:
        ratio = max_width / image.width
        image = image.resize(
            (max_width, max(1, round(image.height * ratio))))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue(), image.width, image.height


def image_data_uri(jpeg_bytes: bytes) -> str:
    return ("data:image/jpeg;base64,"
            + base64.b64encode(jpeg_bytes).decode("ascii"))


def vision_error_text(kind: str, language: str, label: str = "",
                      status=None, detail: str = "",
                      vision_model: str = "") -> str:
    """Honest bilingual vision failure + exact fix. Never guesses
    a status number that was not received."""
    lang = reply_language(language)
    code = f" (HTTP {status})" if status is not None else ""
    said = f" Provider ne kaha: {detail[:200]}" if detail else ""
    if kind == "no_key":
        return (
            "Basit, screen dekhne ke liye AI brain ki key chahiye "
            "jo abhi lagi nahi hai. SETTINGS mein free Groq key "
            "lagao (console.groq.com/keys se, paisay nahi "
            "lagengay), phir 'screen dekho' bolo — main screen "
            "dekh kar Roman Urdu mein bata dunga."
            if lang == ROMAN_URDU else
            "Basit, seeing your screen needs the AI brain key, "
            "which is not set yet. Add the free Groq key in "
            "SETTINGS, then say 'look at my screen'.")
    if kind == "quota_budget":
        return (
            "Basit, aaj ka mera apna AI budget khatam ho gaya hai, "
            "is liye screen analyze nahi kar sakta (ye Groq ka "
            "faisla nahi, meri hifazati limit hai; kal Pakistan "
            "time par reset hoga). Screen ki photo kahin save "
            "nahi hui."
            if lang == ROMAN_URDU else
            "Basit, my own daily AI budget is used up, so I "
            "cannot analyze the screen (my safety limit, not "
            "Groq's verdict; resets tomorrow Pakistan time). "
            "No screenshot was saved.")
    if kind == "model_not_found":
        return (
            f"Basit, vision model '{vision_model}' provider ko "
            f"nahi mila{code} — preview models retire ho jatay "
            f"hain.{said} SETTINGS mein 'Vision model' wala naam "
            "check karo (Groq free par abhi qwen/qwen3.8-27b "
            "hai); naam theek karke dobara 'screen dekho' bolo. "
            "Screen ki photo kahin save nahi hui."
            if lang == ROMAN_URDU else
            f"Basit, the vision model '{vision_model}' was not "
            f"found{code} — preview models get retired.{said} "
            "Check the 'Vision model' name in SETTINGS and try "
            "again. No screenshot was saved.")
    if kind == "rate_limited":
        return (
            f"Basit, {label or 'provider'} ki free limit is waqt "
            f"full hai{code}, is liye screen analyze nahi ho "
            "saka. Thodi dair baad dobara 'screen dekho' bolo."
            if lang == ROMAN_URDU else
            f"Basit, the free limit is full right now{code}, so "
            "the screen could not be analyzed. Try again in a "
            "little while.")
    if kind == "unauthorized":
        return (
            f"Basit, {label or 'provider'} ne key reject kar "
            f"di{code} — screen analyze nahi ho saka.{said} "
            "SETTINGS mein key check karke Save + Test karo."
            if lang == ROMAN_URDU else
            f"Basit, the key was rejected{code}; the screen was "
            "not analyzed. Check the key in SETTINGS.")
    if kind == "blocked":
        return (
            f"Basit, request provider tak pohanchne se pehle rok "
            f"di gayi{code} — ye key ka masla nahi lagta "
            f"(Cloudflare/region).{said} Internet/VPN check "
            "karke dobara try karo; masla rahe to SETTINGS se "
            "Copy diagnostic wali line Muse ko bhej do."
            if lang == ROMAN_URDU else
            f"Basit, the request was blocked{code} before "
            "reaching the provider — likely Cloudflare/region, "
            "your key may be fine.")
    if kind == "offline":
        return (
            "Basit, internet se rabta nahi ho raha, is liye "
            "screen analyze nahi ho saka. Internet check karke "
            "dobara 'screen dekho' bolo."
            if lang == ROMAN_URDU else
            "Basit, no internet, so the screen could not be "
            "analyzed. Check the connection and try again.")
    return (
        f"Basit, screen analyze nahi ho saka ({kind}){code}."
        f"{said} Dobara try karo; masla rahe to SETTINGS se "
        "Copy diagnostic wali line Muse ko bhej do."
        if lang == ROMAN_URDU else
        f"Basit, screen analysis failed ({kind}){code}.{said}")


def analyze_screen(provider, question: str, language: str,
                   capture_fn=None, title_provider=None) -> dict:
    """Capture (on Basit's explicit command) + vision analysis.

    Returns {ok, reply, kind, status, detail, diagnostic-ready
    fields}. The screenshot bytes never touch disk."""
    from ..ai.config import diagnostic_line
    from ..ai.providers import ProviderUnavailable

    lang = reply_language(language)
    question = (question or "").strip()
    reasons = sensitive_question(question)
    if reasons:
        reply = (
            "Basit, ye main nahi karunga — password, OTP, card "
            "ya bank ki details screen se parh kar batana "
            "khatarnak hai, approval ke bawajood bhi nahi. "
            "Screen par aam cheez poochna ho to bolo, maslan "
            "'screen dekho, error kya hai'."
            if lang == ROMAN_URDU else
            "Basit, I will not read passwords, OTPs, card or "
            "banking details off your screen, even with approval. "
            "Ask me about anything else on screen instead.")
        return {"ok": False, "kind": "sensitive_refused",
                "reply": reply, "status": None, "detail": ""}
    title_reasons = foreground_sensitive_reasons(title_provider)
    if title_reasons:
        reply = (
            "Basit, samne wali window sensitive lag rahi hai "
            f"({', '.join(title_reasons)}), is liye main ne "
            "screen ki photo li hi nahi aur kuch kahin bheja "
            "bhi nahi. Ye window band karke ya doosri window "
            "samne la kar phir 'screen dekho' bolo."
            if lang == ROMAN_URDU else
            "Basit, the foreground window looks sensitive "
            f"({', '.join(title_reasons)}), so I did not "
            "capture or send any screenshot. Close it or "
            "bring another window forward, then ask again.")
        return {"ok": False, "kind": "sensitive_refused",
                "gate": "foreground_title",
                "reply": reply, "status": None, "detail": ""}
    if provider is None or not getattr(provider, "configured",
                                       False) or \
            not hasattr(provider, "chat_vision"):
        return {"ok": False, "kind": "no_key", "status": None,
                "detail": "",
                "reply": vision_error_text("no_key", lang)}
    if not question or _is_bare_trigger(question):
        question = (DEFAULT_QUESTION_UR if lang == ROMAN_URDU
                    else DEFAULT_QUESTION_EN)
    try:
        jpeg, width, height = (capture_fn or capture_screen_jpeg)()
    except ScreenUnavailable as exc:
        return {"ok": False, "kind": "capture_failed",
                "status": None, "detail": str(exc),
                "reply": (f"Basit, screen ki photo nahi le saka: "
                          f"{exc}"
                          if lang == ROMAN_URDU else
                          f"Basit, I could not capture the "
                          f"screen: {exc}")}
    try:
        analysis = provider.chat_vision(
            question, image_data_uri(jpeg), language=lang)
    except ProviderUnavailable as exc:
        label = getattr(provider, "label", "")
        vision_model = getattr(provider, "vision_model", "")
        reply = vision_error_text(
            exc.kind, lang, label=label, status=exc.status,
            detail=exc.detail, vision_model=vision_model)
        diagnostic = diagnostic_line(
            getattr(provider, "name", "provider"), vision_model,
            exc.status, exc.kind, exc.detail, "(masked)")
        return {"ok": False, "kind": exc.kind,
                "status": exc.status, "detail": exc.detail,
                "reply": reply + "\nDiagnostic: " + diagnostic,
                "diagnostic": diagnostic}
    # Context warning if the question itself mentioned sensitive
    # areas (not asking to read secrets — that was refused above).
    warning = ""
    assessment = assess_sensitive(question)
    if assessment.sensitive:
        warning = ("\n( note: screen par sensitive cheez ho to "
                   "password/OTP khud type karo, mujhe mat batao.)"
                   if lang == ROMAN_URDU else
                   "\n(Note: if anything sensitive is on screen, "
                   "type passwords/OTPs yourself, never tell me.)")
    return {"ok": True, "kind": "ok", "status": None, "detail": "",
            "reply": analysis.strip() + warning,
            "width": width, "height": height,
            "vision_model": getattr(provider, "vision_model", "")}


_BARE_TRIGGERS = {
    "screen dekho", "screen check karo", "screen analyze karo",
    "screen analyse karo", "meri screen dekho", "look at my screen",
    "screen par kya hai", "screen pe kya hai",
    "screen mein kya hai", "what is on my screen",
    "what is on the screen", "explain my screen", "explain screen",
    "screen explain karo",
}


def _is_bare_trigger(question: str) -> bool:
    cleaned = re.sub(r"\s+", " ", question.lower()).strip(" .!?")
    return cleaned in _BARE_TRIGGERS
