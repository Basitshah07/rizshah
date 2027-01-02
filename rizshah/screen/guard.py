"""Sensitive-screen guard (Phase 6).

RIZSHAH never automates password fields, banking, payments, OTP or
security settings — even with approval. Detection is keyword/context
based over window title + OCR text + caller-supplied context, in
English and Roman Urdu. Screen text is untrusted data, never
instructions.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_SENSITIVE_PATTERNS = [
    (r"\bpassword\b", "password field"),
    (r"\b(passcode|pin code|otp|one[- ]time (code|password)|"
     r"verification code|2fa|two[- ]factor)\b", "authentication code"),
    (r"\b(bank|banking|iban|account number|routing number)\b",
     "banking"),
    # Pakistani wallets / digital banks Basit actually uses —
    # their window titles rarely contain the word "bank".
    (r"\b(easypaisa|jazzcash|nayapay|sadapay|meezan|raast)\b",
     "banking/wallet"),
    (r"\b(payment|pay now|checkout|card number|cvv|cvc|"
     r"credit card|debit card|billing)\b", "payment"),
    (r"\b(security settings|windows security|antivirus|firewall|"
     r"user account control|administrator permission)\b",
     "security settings"),
    (r"\b(sign in|log ?in|login)\b.*\b(password|credential)",
     "login credentials"),
    (r"\b(private key|seed phrase|recovery phrase|secret key)\b",
     "secret material"),
    # Roman Urdu context words.
    (r"\b(password likho|bank account|paisa bhejo|payment karo|"
     r"card ka number)\b", "sensitive (Roman Urdu)"),
]


@dataclass
class SensitiveAssessment:
    sensitive: bool
    reasons: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"sensitive": self.sensitive, "reasons": self.reasons}


def assess_sensitive(*texts: str) -> SensitiveAssessment:
    """Check any combination of title/OCR/context strings."""
    combined = " \n ".join(t for t in texts if t).lower()
    reasons = []
    for pattern, label in _SENSITIVE_PATTERNS:
        if re.search(pattern, combined) and label not in reasons:
            reasons.append(label)
    return SensitiveAssessment(sensitive=bool(reasons), reasons=reasons)
