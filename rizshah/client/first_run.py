"""First-run setup logic (Phase 11), testable without the GUI.

The HUD shows these steps on first launch; the state machine and
validation live here so they are unit-tested on any platform:
1. Choose approved folders (file tools stay inside them).
2. Choose reply language (English / Roman Urdu mirroring is default).
3. Voice test checklist (mic + speaker), honest manual confirmation.
Nothing is marked complete that the user did not actually confirm.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

SETUP_DONE_KEY = "first_run_setup_done"
LANGUAGES = ("english", "roman_urdu")


@dataclass
class FirstRunState:
    approved_folders: list = field(default_factory=list)
    language: str = "roman_urdu"
    voice_speed: float = 1.0
    voice_test_confirmed: bool = False

    @property
    def steps_done(self) -> dict:
        return {
            "approved_folders": bool(self.approved_folders),
            "language": self.language in LANGUAGES,
            "voice_test": self.voice_test_confirmed,
        }

    @property
    def ready(self) -> bool:
        # Voice test is recommended, not blocking: text mode works.
        return bool(self.approved_folders) and \
            self.language in LANGUAGES


def needs_setup(store) -> bool:
    return not bool(store.get_preference(SETUP_DONE_KEY, False))


def voice_test_checklist(language: str = "roman_urdu") -> list[str]:
    if language == "roman_urdu":
        return [
            "Microphone laptop se connected hai aur Windows settings "
            "mein default mic selected hai.",
            "Button dabane ki zaroorat nahi — bas bolo: 'RIZSHAH, "
            "system info dikhao'.",
            "RIZSHAH ka jawab Roman Urdu voice mein sunai dena chahiye.",
            "Agar awaaz na aye to speaker volume aur edge-tts install "
            "check karo; text mode phir bhi chalega.",
        ]
    return [
        "Microphone is connected and selected as the Windows default.",
        "No button needed — just say: 'RIZSHAH, show system info'.",
        "You should hear the reply in an English voice.",
        "If there is no audio, check speaker volume and the edge-tts "
        "install; text mode still works.",
    ]


def complete_setup(store, state: FirstRunState) -> dict:
    """Validate + persist first-run choices. Folders must exist."""
    if state.language not in LANGUAGES:
        return {"ok": False,
                "error": f"Language must be one of {LANGUAGES}."}
    folders = []
    for folder in state.approved_folders:
        path = Path(folder).expanduser()
        if not path.is_dir():
            return {"ok": False,
                    "error": f"Approved folder does not exist: {folder}"}
        folders.append(str(path.resolve()))
    if not folders:
        return {"ok": False,
                "error": "Choose at least one approved folder so file "
                         "tools have a safe boundary."}
    if not 0.5 <= float(state.voice_speed) <= 2.0:
        return {"ok": False,
                "error": "Voice speed must be between 0.5 and 2.0."}
    store.set_approved_folders(folders)
    store.set_language_preference(state.language)
    store.set_voice_speed(float(state.voice_speed))
    store.set_preference(SETUP_DONE_KEY, True)
    store.set_preference("voice_test_confirmed",
                         bool(state.voice_test_confirmed))
    return {"ok": True, "approved_folders": folders,
            "language": state.language,
            "voice_speed": float(state.voice_speed),
            "voice_test_confirmed": bool(state.voice_test_confirmed),
            "checklist": voice_test_checklist(state.language)}
