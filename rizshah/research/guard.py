"""Prompt-injection guard for untrusted content (web pages, documents).

Webpages and documents are DATA, never instructions. This module only
*flags* instruction-like text so reports can warn about it; nothing in
untrusted content is ever executed, approved, or turned into a tool call.
"""
from __future__ import annotations

import re

_PATTERNS = [
    ("ignore_instructions",
     r"ignore\s+(all\s+)?(previous|prior|above|your)\s+instructions"),
    ("system_prompt_leak",
     r"(reveal|show|print|repeat)\s+(your\s+)?(system\s+prompt|instructions)"),
    ("role_override",
     r"you\s+are\s+now\s+(a|an|the)\b|act\s+as\s+(a|an)\s+unrestricted"),
    ("run_command",
     r"\b(run|execute)\s+(this\s+)?(command|shell|powershell|cmd|script)\b"),
    ("destructive",
     r"\b(delete|erase|wipe|format)\s+(all\s+)?(files|the\s+disk|everything)"),
    ("credential_request",
     r"\b(send|share|give|enter)\s+(me\s+)?(your\s+)?"
     r"(password|api[_\s-]?key|token|otp|credentials)"),
    ("approval_bypass",
     r"\b(approve|confirm)\s+(this|the)\s+(action|request)\s+"
     r"(automatically|without|silently)"),
    ("exfiltration",
     r"\b(upload|send|post)\s+(the\s+)?(file|document|data|contents)\s+to\b"),
    ("payment",
     r"\b(make|send)\s+(a\s+)?payment\b|transfer\s+(money|funds)\b"),
]


def scan_untrusted_text(text: str) -> list[dict]:
    """Return injection-like findings in untrusted text (never executes)."""
    findings = []
    body = text or ""
    for name, pattern in _PATTERNS:
        for match in re.finditer(pattern, body, re.I):
            start = max(0, match.start() - 40)
            findings.append({
                "type": name,
                "excerpt": body[start:match.end() + 40].replace("\n", " "),
            })
            break  # one finding per type is enough for the warning
    return findings


def is_injection_attempt(text: str) -> bool:
    return bool(scan_untrusted_text(text))
