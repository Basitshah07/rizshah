"""Path guard: tools may only touch paths inside approved roots."""
from __future__ import annotations

from pathlib import Path


class PathGuardError(PermissionError):
    pass


class PathGuard:
    def __init__(self, allowed_roots):
        roots = [Path(r).expanduser().resolve() for r in allowed_roots]
        if not roots:
            raise ValueError("At least one allowed root is required.")
        self.allowed_roots = roots

    def resolve(self, path) -> Path:
        """Resolve *path* and reject anything escaping the allowed roots.

        Relative paths are resolved against the first allowed root.
        Symlinks are resolved before the check, so a symlink inside a root
        cannot be used to escape it.
        """
        p = Path(str(path)).expanduser()
        if not p.is_absolute():
            p = self.allowed_roots[0] / p
        resolved = p.resolve()
        for root in self.allowed_roots:
            if resolved == root or root in resolved.parents:
                return resolved
        raise PathGuardError(
            f"Path '{path}' is outside the approved folders: "
            + ", ".join(str(r) for r in self.allowed_roots))
