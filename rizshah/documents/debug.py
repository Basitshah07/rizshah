"""Python traceback explainer (Phase 8 code-debug helper).

Parses a traceback, explains the likely cause in the user's language
(English / Roman Urdu) and suggests a fix. It NEVER edits code itself;
any edit stays an approval-gated action for the user.
"""
from __future__ import annotations

import re

# error -> (english cause, roman urdu cause, english fix, roman urdu fix)
_KNOWN = {
    "NameError": (
        "A name is used before it is defined (typo, or the variable/"
        "function was never created, or it is out of scope).",
        "Ek naam use ho raha hai jo pehle define hi nahi hua (spelling "
        "ghalat ho sakti hai, ya variable/function banaya hi nahi, ya "
        "woh is jagah available nahi).",
        "Check the spelling, define the name before this line, and make "
        "sure any needed import is present.",
        "Spelling check karo, naam ko is line se pehle define karo, aur "
        "agar import chahiye to woh bhi add karo."),
    "ModuleNotFoundError": (
        "Python cannot find a module you imported; it is not installed "
        "in this environment or the name is misspelled.",
        "Jo module import kiya hai woh Python ko nahi mil raha; ya to "
        "woh installed nahi hai ya naam ghalat likha hai.",
        "Install it into the same environment (pip install <name>) or "
        "fix the import name. I will not install anything without your "
        "approval.",
        "Usi environment mein install karo (pip install <name>) ya "
        "import ka naam theek karo. Main tumhari ijazat ke baghair kuch "
        "install nahi karunga."),
    "ImportError": (
        "An import failed: the module exists but the name inside it "
        "does not, or there is a circular import.",
        "Import fail ho gaya: module hai lekin us ke andar woh naam "
        "nahi, ya circular import ban gaya hai.",
        "Check the exact name inside the module and look for two files "
        "importing each other.",
        "Module ke andar exact naam check karo, aur dekho kahin do "
        "files ek dusre ko import to nahi kar rahi."),
    "TypeError": (
        "An operation was applied to a value of the wrong type, or a "
        "function got the wrong number/kind of arguments.",
        "Operation ghalat type ki value par chal gaya, ya function ko "
        "arguments ki tadaad/type ghalat mili.",
        "Print type(value) before the line and compare with what the "
        "function expects.",
        "Line se pehle type(value) print karke dekho ke function kya "
        "expect kar raha hai."),
    "ValueError": (
        "The type is right but the value is not acceptable (for example "
        "int('abc') or unpacking the wrong number of items).",
        "Type theek hai lekin value qabool nahi (jaise int('abc'), ya "
        "unpack karte waqt items ki tadaad ghalat).",
        "Validate the value before converting/unpacking it.",
        "Convert ya unpack karne se pehle value ko validate karo."),
    "IndexError": (
        "A list index is outside the list (the list is shorter than "
        "expected, possibly empty).",
        "List ka index list se bahar hai (list umeed se chhoti hai, "
        "shayad khaali hai).",
        "Check len(list) first and guard the access.",
        "Pehle len(list) check karo aur access ko guard karo."),
    "KeyError": (
        "A dictionary key does not exist in the dictionary.",
        "Dictionary mein woh key maujood hi nahi hai.",
        "Use dict.get(key, default) or check the keys that actually "
        "exist (print list(d.keys())).",
        "dict.get(key, default) use karo ya pehle asal keys print "
        "karke dekho."),
    "AttributeError": (
        "The object has no attribute/method with that name (often the "
        "value is None, or a typo).",
        "Object ke paas is naam ki attribute/method nahi hai (aksar "
        "value None hoti hai, ya spelling ghalat hoti hai).",
        "Print the object and type(object); check for None and typos.",
        "Object aur type(object) print karo; None aur spelling check "
        "karo."),
    "FileNotFoundError": (
        "The file path does not exist (wrong folder, wrong name, or "
        "the program runs from a different working directory).",
        "File ka path maujood nahi hai (folder ghalat, naam ghalat, ya "
        "program kisi aur working directory se chal raha hai).",
        "Print the absolute path and check it in Explorer; prefer "
        "paths relative to the script file.",
        "Absolute path print karke Explorer mein check karo; script "
        "file ke hisaab se relative path behtar hai."),
    "ZeroDivisionError": (
        "A number was divided by zero.",
        "Kisi number ko zero se divide kar diya gaya.",
        "Guard the denominator: only divide when it is not zero.",
        "Denominator ko guard karo: sirf tab divide karo jab woh zero "
        "na ho."),
    "IndentationError": (
        "Python indentation is inconsistent (mixed tabs/spaces or a "
        "block is not indented as expected).",
        "Indentation theek nahi hai (tabs aur spaces mix ho gaye hain "
        "ya block sahi indent nahi hua).",
        "Use 4 spaces everywhere; let the editor show whitespace.",
        "Har jagah 4 spaces use karo; editor mein whitespace show "
        "karwa lo."),
    "SyntaxError": (
        "The code itself is not valid Python (missing bracket, colon "
        "or quote near the reported line).",
        "Code khud valid Python nahi hai (reported line ke qareeb "
        "bracket, colon ya quote miss hai).",
        "Look at the reported line and the one above it for an "
        "unclosed bracket/quote.",
        "Reported line aur us se upar wali line mein band na hua "
        "bracket/quote dhoondo."),
    "PermissionError": (
        "The operating system refused access to a file/folder "
        "(locked, read-only, or needs rights you do not have).",
        "Operating system ne file/folder tak rasai rok di (file lock "
        "hai, read-only hai, ya rights nahi hain).",
        "Close programs using the file and check the folder is one "
        "you may write to. Never run as admin just to force it.",
        "File use karne walay program band karo aur check karo folder "
        "writable hai. Zabardasti ke liye admin mode mat chalao."),
    "RecursionError": (
        "A function called itself too many times without stopping "
        "(missing or wrong base case).",
        "Function ne khud ko itni dafa call kar liya ke ruk hi nahi "
        "raha (base case miss ya ghalat hai).",
        "Add/fix the base case that stops the recursion.",
        "Recursion rokne wala base case add ya theek karo."),
    "KeyboardInterrupt": (
        "The program was stopped with Ctrl+C.",
        "Program Ctrl+C se roka gaya tha.",
        "Nothing is broken; run it again when ready.",
        "Kuch kharab nahi hua; jab tayyar ho dobara chala lo."),
}

_FRAME_RE = re.compile(
    r'File "([^"]+)", line (\d+)(?:, in (\S+))?')
_EXCEPTION_RE = re.compile(
    r"^([A-Za-z_][\w.]*(?:Error|Exception|Interrupt|Exit|Warning))"
    r"(?::\s*(.*))?$", re.M)


def parse_traceback(text: str) -> dict:
    frames = [{"file": m.group(1), "line": int(m.group(2)),
               "function": m.group(3) or ""}
              for m in _FRAME_RE.finditer(text or "")]
    matches = list(_EXCEPTION_RE.finditer(text or ""))
    error_type, message = "", ""
    if matches:
        last = matches[-1]
        error_type = last.group(1).split(".")[-1]
        message = (last.group(2) or "").strip()
    return {"error_type": error_type, "message": message,
            "frames": frames,
            "last_frame": frames[-1] if frames else None}


def explain_traceback(text: str, language: str = "english") -> dict:
    roman = language in ("roman_urdu", "urdu_script")
    parsed = parse_traceback(text)
    error = parsed["error_type"]
    known = _KNOWN.get(error)
    if known:
        cause = known[1] if roman else known[0]
        fix = known[3] if roman else known[2]
    elif error:
        cause = (f"Ye {error} hai. Is ki aam wajah code ke us hissay "
                 "mein hoti hai jahan error aya; aakhri frame wali line "
                 "se shuru karo." if roman else
                 f"This is a {error}. Start from the last frame line "
                 "and check the values involved there.")
        fix = ("Us line ki values print karke dekho ke asal mein kya "
               "aa raha hai." if roman else
               "Print the values on that line to see what is really "
               "arriving there.")
    else:
        cause = ("Mujhe is text mein Python traceback nazar nahi aya. "
                 "Poora error copy karke bhejo to main samjha dunga."
                 if roman else
                 "I could not find a Python traceback in that text. "
                 "Paste the full error and I will explain it.")
        fix = ""
    where = ""
    if parsed["last_frame"]:
        frame = parsed["last_frame"]
        where = (f"{frame['file']} ki line {frame['line']}"
                 if roman else
                 f"line {frame['line']} of {frame['file']}")
    explanation = cause
    if where:
        explanation += (f" Error yahan aya: {where}." if roman
                        else f" It happened at {where}.")
    if parsed["message"]:
        explanation += f" ({error}: {parsed['message']})"
    return {"error_type": error, "message": parsed["message"],
            "frames": parsed["frames"], "explanation": explanation,
            "suggested_fix": fix, "auto_edit": False,
            "note": ("Main code khud edit nahi karunga; fix tumhari "
                     "approval ke baad hi hoga." if roman else
                     "I will not edit your code myself; any fix "
                     "happens only with your approval.")}
