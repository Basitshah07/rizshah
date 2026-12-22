"""Permission engine. Safety is enforced here, not by the AI model."""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class RiskLevel(IntEnum):
    LOW = 1        # read-only / approved app launch: may run when enabled
    MODERATE = 2   # creates/moves/edits: preview + approval required
    HIGH = 3       # destructive/system/external: explicit approval required


# Actions RIZSHAH never performs automatically, even if asked.
FORBIDDEN_TOOLS = frozenset({
    "permanent_delete", "arbitrary_shell", "run_shell_command",
    "disable_security", "change_password", "make_payment",
})


@dataclass
class Decision:
    status: str  # "allowed" | "awaiting_approval" | "denied"
    reason: str

    @property
    def allowed(self) -> bool:
        return self.status == "allowed"


class PermissionEngine:
    def __init__(self, low_risk_enabled: bool = True):
        self.low_risk_enabled = low_risk_enabled

    def decide(self, tool_name: str, risk: RiskLevel,
               approved: bool = False,
               explicit_confirm: bool = False) -> Decision:
        if tool_name in FORBIDDEN_TOOLS:
            return Decision("denied",
                            f"'{tool_name}' is never performed automatically.")
        if risk == RiskLevel.LOW:
            if self.low_risk_enabled or approved:
                return Decision("allowed", "Low-risk action.")
            return Decision("awaiting_approval",
                            "Low-risk actions are disabled in settings.")
        if risk == RiskLevel.MODERATE:
            if approved:
                return Decision("allowed", "Approved by user.")
            return Decision("awaiting_approval",
                            "Moderate-risk action needs your approval first.")
        # HIGH
        if approved and explicit_confirm:
            return Decision("allowed", "Explicitly confirmed by user.")
        return Decision(
            "awaiting_approval",
            "High-risk action needs explicit confirmation immediately "
            "before execution.")
