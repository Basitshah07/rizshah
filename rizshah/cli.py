"""CLI demo: prove the RIZSHAH brain works without the GUI.

Examples:
    python -m rizshah.cli "system info dikhao"
    python -m rizshah.cli "AI Projects naam ka folder banao"
    python -m rizshah.cli --approve "create folder named AI Projects"
    python -m rizshah.cli "downloads organize karo"
    python -m rizshah.cli --json "find pdf files"
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .app import Rizshah


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="rizshah",
                                     description="RIZSHAH command brain")
    parser.add_argument("command", nargs="*", help="Natural-language command")
    parser.add_argument("--approve", action="store_true",
                        help="Approve moderate-risk actions (Level 2)")
    parser.add_argument("--confirm", action="store_true",
                        help="Explicitly confirm high-risk actions (Level 3)")
    parser.add_argument("--root", default=str(Path.home()),
                        help="Approved root folder (default: home)")
    parser.add_argument("--db", default=None,
                        help="SQLite path (default: in-memory for demo)")
    parser.add_argument("--json", action="store_true", help="JSON output")
    parser.add_argument("--voice", action="store_true",
                        help="Show the voice reply payload (language + TTS "
                             "voice). Roman Urdu in -> Roman Urdu voice.")
    parser.add_argument("--conversation", type=int, default=None,
                        help="Continue an existing conversation id "
                             "(needs --db for persistence across runs)")
    parser.add_argument("--approve-task", type=int, default=None,
                        help="Approve and resume a waiting task by id "
                             "(use with --db)")
    parser.add_argument("--cancel-task", type=int, default=None,
                        help="Cancel a task by id (use with --db)")
    args = parser.parse_args(argv)

    agent = Rizshah(allowed_roots=[args.root], db_path=args.db)
    try:
        if args.approve_task is not None:
            output = agent.approve_task(
                args.approve_task, explicit_confirm=args.confirm)
            print(f"RIZSHAH | task={output['task_id']} "
                  f"status={output['status']} "
                  f"language={output['language']}")
            print(f"  reply: {output['reply']}")
            if args.voice:
                voice = output["voice"]
                print(f"  voice: language={voice['language']} "
                      f"tts_voice={voice['tts_voice']} "
                      f"spoken={voice['spoken']}")
            return 0 if output["status"] == "completed" else 2
        if args.cancel_task is not None:
            output = agent.cancel_task(args.cancel_task)
            print(f"RIZSHAH | task={output['task_id']} "
                  f"status={output['status']}")
            print(f"  reply: {output['reply']}")
            return 0 if output["status"] == "cancelled" else 2
        if not args.command:
            parser.error("a command is required (or --approve-task / "
                         "--cancel-task)")
        output = agent.handle(" ".join(args.command),
                              approved=args.approve,
                              explicit_confirm=args.confirm,
                              conversation_id=args.conversation)
    finally:
        agent.close()

    if args.json:
        print(json.dumps(output, indent=2, ensure_ascii=False))
    else:
        result = output["result"]
        print(f"RIZSHAH | intent={output['intent']} "
              f"({output['confidence']:.0%}) status={result['status']} "
              f"language={output['language']} "
              f"conversation={output['conversation_id']} "
              f"task={output['task_id']}")
        for step in output["plan"]:
            print(f"  plan: {step['tool']} {step['args']}")
        print(f"  reply: {output['reply']}")
        if args.voice:
            voice = output["voice"]
            print(f"  voice: language={voice['language']} "
                  f"tts_voice={voice['tts_voice']} "
                  f"spoken={voice['spoken']}")
            print(f"  voice_text: {voice['text']}")
        for step in result["steps"]:
            data = step.get("data") or {}
            if data.get("matches"):
                for match in data["matches"][:10]:
                    print(f"    - {match}")
            if data.get("proposed"):
                for category, info in data["proposed"].items():
                    print(f"    - {category}: {info['count']} file(s)")
            if data.get("entries"):
                for entry in data["entries"][:15]:
                    print(f"    - {entry['name']} ({entry['type']})")
    return 0 if output["result"]["status"] in ("completed", "chat") else 2


if __name__ == "__main__":
    sys.exit(main())
