"""Urdu-script -> Roman transliteration for voice commands (v0.12).

Why this exists: Google Web Speech with language ur-PK returns Urdu
SCRIPT text (e.g. "کروم کھولو"), but RIZSHAH's intent/language layer
matches Roman Urdu + English ("Chrome kholo"). Without this map a
perfectly heard Roman Urdu command would fall through to generic chat.

Strategy, in order:
1. Whole-word command vocabulary map (verbs, pronouns, app/folder
   nouns Basit actually says) -> exact Roman spellings the intent
   regexes already understand.
2. Character-level fallback transliteration for any remaining
   Urdu-script word, so nothing is silently dropped.

This is command-word transliteration, not literary translation, and it
never produces Devanagari.
"""
from __future__ import annotations

import re

# Whole words first: exact spellings the intent layer matches.
WORD_MAP = {
    # verbs / command words
    "کھولو": "kholo", "کھول": "khol", "کرو": "karo", "کر": "kar",
    "کردو": "kar do", "بناؤ": "banao", "بنا": "bana",
    "دکھاؤ": "dikhao", "دکھا": "dikha", "بتاؤ": "batao",
    "بتا": "bata", "سناؤ": "sunao", "چلاؤ": "chalao",
    "بند": "band", "ڈھونڈو": "dhoondo", "تلاش": "talash",
    "لگاؤ": "lagao", "دیکھو": "dekho", "رکھو": "rakho",
    "ہٹاؤ": "hatao", "مٹاؤ": "mitao", "بدلو": "badlo",
    "سمجھاؤ": "samjhao", "لکھو": "likho", "پڑھو": "parho",
    "منظم": "organize", "ترتیب": "tartib",
    # pronouns / postpositions / question words
    "میرا": "mera", "میری": "meri", "میرے": "mere", "مجھے": "mujhe",
    "کا": "ka", "کی": "ki", "کے": "ke", "کو": "ko",
    "میں": "mein", "اور": "aur", "بھی": "bhi", "نہیں": "nahi",
    "چاہیے": "chahiye", "نام": "naam", "ہے": "hai", "ہیں": "hain",
    "ہو": "ho", "کیا": "kya", "کیسے": "kaise", "کیوں": "kyun",
    "کب": "kab", "کہاں": "kahan", "آپ": "aap", "تم": "tum",
    "یہ": "yeh", "وہ": "woh", "ابھی": "abhi", "پھر": "phir",
    "پہلے": "pehle", "بعد": "baad", "ساتھ": "saath", "لیے": "liye",
    "والا": "wala", "والی": "wali", "کتنی": "kitni", "کتنا": "kitna",
    "یاد": "yaad", "دلاؤ": "dilao", "شکریہ": "shukriya",
    "ٹھیک": "theek", "اچھا": "acha", "السلام": "assalamualaikum",
    "وعلیکم": "", "سلام": "salam", "خلاصہ": "khulasa",
    "تحقیق": "tehqeeq", "وجہ": "wajah", "آج": "aaj",
    "واپس": "wapas", "پیچھے": "peeche", "بڑی": "bari",
    "بڑے": "bare", "نئی": "nayi", "نئے": "naye",
    "چل": "chal", "رہے": "rahe", "رہا": "raha", "رہی": "rahi",
    "گیا": "gaya", "گئی": "gayi", "دیا": "diya", "لیا": "liya",
    "کون": "kaun", "سی": "si", "سے": "se", "پر": "par",
    "اصل": "asal", "سچ": "sach", "روز": "roz",
    # nouns: apps, folders, system words (English nouns Basit mixes in)
    "کروم": "chrome", "فولڈر": "folder", "فائل": "file",
    "فائلیں": "files", "فائلوں": "files", "ڈاؤن": "down",
    "لوڈ": "load", "لوڈز": "loads", "ڈاؤنلوڈز": "downloads",
    "ڈاؤنلوڈ": "download", "سسٹم": "system",
    "معلومات": "info", "انفو": "info", "اسکرین": "screen",
    "سکرین": "screen", "شاٹ": "shot", "اسکرینشاٹ": "screenshot",
    "ریمائنڈر": "reminder", "نوٹپیڈ": "notepad",
    "کیلکولیٹر": "calculator", "ایکسپلورر": "explorer",
    "واٹس": "whats", "ایپ": "app", "ایپس": "apps",
    "پروگرام": "program", "ونڈوز": "windows", "ونڈو": "window",
    "ڈیسک": "desk", "ٹاپ": "top", "ڈیسکٹاپ": "desktop",
    "دستاویزات": "documents", "تصاویر": "pictures",
    "میوزک": "music", "ویڈیو": "video", "انٹرنیٹ": "internet",
    "ویب": "web", "آن": "on", "لائن": "line", "آنلائن": "online",
    "سرچ": "search", "ریسرچ": "research", "ایرر": "error",
    "غلطی": "error", "ڈپلیکیٹ": "duplicate", "ہیش": "hash",
    "میموری": "memory", "اسٹوریج": "storage", "ڈسک": "disk",
    "ریز": "riz", "رز": "riz", "شاہ": "shah", "رزشاہ": "rizshah",
    "بسط": "basit", "باسط": "basit",
}

# Character fallback for words not in WORD_MAP. Approximate Roman
# spellings; good enough that the word survives into the transcript.
_CHAR_MAP = {
    "ا": "a", "آ": "aa", "ب": "b", "پ": "p", "ت": "t", "ٹ": "t",
    "ث": "s", "ج": "j", "چ": "ch", "ح": "h", "خ": "kh", "د": "d",
    "ڈ": "d", "ذ": "z", "ر": "r", "ڑ": "r", "ز": "z", "ژ": "zh",
    "س": "s", "ش": "sh", "ص": "s", "ض": "z", "ط": "t", "ظ": "z",
    "ع": "a", "غ": "gh", "ف": "f", "ق": "q", "ک": "k", "گ": "g",
    "ل": "l", "م": "m", "ن": "n", "ں": "n", "و": "o", "ہ": "h",
    "ھ": "h", "ء": "", "ی": "i", "ے": "e", "ئ": "i",
    "َ": "a", "ِ": "i", "ُ": "u", "ّ": "", "ْ": "",
    "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4",
    "۵": "5", "۶": "6", "۷": "7", "۸": "8", "۹": "9",
}

_URDU_WORD_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F]+")
_URDU_SCRIPT_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F]")


def contains_urdu_script(text: str) -> bool:
    return bool(_URDU_SCRIPT_RE.search(text or ""))


def _transliterate_word(word: str) -> str:
    if word in WORD_MAP:
        return WORD_MAP[word]
    return "".join(_CHAR_MAP.get(ch, "") for ch in word)


def transliterate_urdu_to_roman(text: str) -> str:
    """Convert Urdu-script words to Roman; leave Latin text untouched.

    "کروم کھولو" -> "chrome kholo"
    "سسٹم کی معلومات دکھاؤ" -> "system ki info dikhao"
    "Chrome کھولو" -> "Chrome kholo"
    """
    if not text or not contains_urdu_script(text):
        return text or ""
    converted = _URDU_WORD_RE.sub(
        lambda m: _transliterate_word(m.group(0)), text)
    # Urdu punctuation that may survive recognition.
    converted = converted.replace("؟", "?").replace("۔", ".") \
        .replace("،", ",")
    converted = re.sub(r"\s+", " ", converted).strip()
    # Multi-word nouns recognition splits apart.
    for split_form, joined in (("down loads", "downloads"),
                               ("down load", "download"),
                               ("whats app", "whatsapp"),
                               ("desk top", "desktop"),
                               ("on line", "online")):
        converted = re.sub(rf"\b{split_form}\b", joined, converted,
                           flags=re.IGNORECASE)
    return converted
