"""Extensible tool registry with typed argument validation."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .permissions import RiskLevel

_TYPES = {"string": str, "integer": int, "number": (int, float),
          "boolean": bool, "array": list, "object": dict}


class ToolValidationError(ValueError):
    pass


@dataclass
class Tool:
    name: str
    description: str
    risk: RiskLevel
    handler: Callable[[dict], dict]
    # schema: {arg_name: {"type": "string", "required": True}}
    schema: dict = field(default_factory=dict)
    # Idempotent tools may be retried after a transient failure.
    # Only low-risk idempotent tools are ever auto-retried (Phase 3).
    idempotent: bool = False
    # Hard execution budget (Phase 10): the executor stops waiting after
    # this many seconds and reports a timeout instead of hanging.
    timeout_seconds: float = 30.0

    def validate(self, args: dict) -> dict:
        if not isinstance(args, dict):
            raise ToolValidationError("Tool arguments must be an object.")
        unknown = set(args) - set(self.schema)
        if unknown:
            raise ToolValidationError(
                f"Unknown argument(s) for {self.name}: {sorted(unknown)}")
        for name, spec in self.schema.items():
            if spec.get("required") and name not in args:
                raise ToolValidationError(
                    f"Missing required argument '{name}' for {self.name}.")
            if name in args:
                expected = _TYPES.get(spec.get("type", "string"), str)
                value = args[name]
                # bool is a subclass of int; reject it for numeric fields.
                if isinstance(value, bool) and expected is not bool:
                    raise ToolValidationError(
                        f"Argument '{name}' has the wrong type.")
                if not isinstance(value, expected):
                    raise ToolValidationError(
                        f"Argument '{name}' must be {spec.get('type')}.")
                if isinstance(value, str) and len(value) > 200_000:
                    raise ToolValidationError(
                        f"Argument '{name}' is too large.")
                if isinstance(value, list) and len(value) > 1000:
                    raise ToolValidationError(
                        f"Argument '{name}' has too many items.")
        return args


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> Tool:
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' is already registered.")
        self._tools[tool.name] = tool
        return tool

    def get(self, name: str):
        return self._tools.get(name)

    def list_tools(self) -> list[dict]:
        return [{"name": t.name, "description": t.description,
                 "risk_level": int(t.risk),
                 "arguments": t.schema}
                for t in sorted(self._tools.values(), key=lambda x: x.name)]
