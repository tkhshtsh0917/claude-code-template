#!/usr/bin/env python3
"""Verify the references of a paper survey and keep it from finishing with unverified ones.

Run with ``python3 -I`` (Python 3.9+, standard library only):

    refs.py start   --project P --session S --notes-dir D --question Q
    refs.py resolve --project P --session S   # candidates.json -> resolved.json, prints front matter
    refs.py check   --project P --session S   # lists what is still missing; exit 1 if anything
    refs.py abandon --project P --session S   # stop enforcing; the survey stays incomplete
    refs.py stop-hook                         # Stop hook: reads the hook event on stdin

One survey is tracked per Claude Code session; ``start`` replaces the previous one.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from refs_lookup import resolve  # noqa: E402
from refs_notes import check, front_matter, load_json, note_names, save_json, slug, state_dir  # noqa: E402


def cmd_start(args: argparse.Namespace) -> int:
    """Create the session state and say where the candidates go."""
    directory = state_dir(args.project, args.session)
    notes_dir = (args.project / args.notes_dir).resolve()
    survey_note = f"survey-{time.strftime('%Y%m%d')}-{slug(args.question) or 'papers'}.md"
    state = {"question": args.question, "notes_dir": str(notes_dir), "survey_note": survey_note, "status": "open"}
    save_json(directory / "state.json", state)
    print(f"candidates file: {directory / 'candidates.json'}")
    print(f"notes directory: {notes_dir}")
    print(f"survey note: {survey_note}")
    return 0


def cmd_resolve(args: argparse.Namespace) -> int:
    """Look up every candidate and print the front matter of the accepted ones."""
    directory = state_dir(args.project, args.session)
    candidates = load_json(directory / "candidates.json")
    if not isinstance(candidates, list):
        print("candidates.json must hold a JSON array of objects", file=sys.stderr)
        return 1
    results = []
    for index, ref in enumerate(c for c in candidates if isinstance(c, dict)):
        if index:
            time.sleep(args.pause)  # be gentle with the public APIs
        results.append(resolve(ref))
    save_json(directory / "resolved.json", results)

    for result in results:
        title = result["found"]["title"] if result["found"] else result["cited"].get("title") or "(no title)"
        print(f"{result['status']:>10} {result['score']:>3}  {title}")
        for error in result["errors"]:
            print(f"{'':>15}lookup error: {error}")
    for result, name in zip(results, note_names(results)):
        if name:
            print(f"\n### {name}\n{front_matter(result)}", end="")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    """Print what keeps the survey from being complete; mark it complete if nothing does."""
    directory = state_dir(args.project, args.session)
    state = load_json(directory / "state.json")
    problems = _problems(directory, state)
    if problems:
        print("\n".join(problems))
        return 1
    save_json(directory / "state.json", dict(state, status="complete"))
    print("survey complete: every note matches a verified record")
    return 0


def cmd_abandon(args: argparse.Namespace) -> int:
    """Stop enforcing completeness for this session."""
    path = state_dir(args.project, args.session) / "state.json"
    save_json(path, dict(load_json(path), status="abandoned"))
    print("no longer enforced; report the survey as incomplete")
    return 0


def stop_hook() -> int:
    """Block the end of the turn while the session's survey is open and incomplete."""
    event = json.load(sys.stdin)
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or ".")
    try:
        directory = state_dir(project, str(event.get("session_id", "")))
    except ValueError:
        return 0
    if not (directory / "state.json").exists():
        return 0
    state = load_json(directory / "state.json")
    if state.get("status") != "open":
        return 0

    problems = _problems(directory, state)
    if not problems:
        save_json(directory / "state.json", dict(state, status="complete"))
        return 0
    reason = "The paper survey is not complete:\n- " + "\n- ".join(problems[:20])
    reason += "\nFix these. If the user asked to stop, run `refs.py abandon` and report the survey as incomplete."
    print(json.dumps({"decision": "block", "reason": reason}))
    return 0


def _problems(directory: Path, state: dict) -> list[str]:
    if not (directory / "resolved.json").exists():
        return ["the references are not resolved yet: run `refs.py resolve`"]
    return check(state, load_json(directory / "resolved.json"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("start", "resolve", "check", "abandon"):
        sub = commands.add_parser(name)
        sub.add_argument("--project", type=Path, default=Path(os.environ.get("CLAUDE_PROJECT_DIR") or "."))
        sub.add_argument("--session", required=True)
        if name == "start":
            sub.add_argument("--notes-dir", default="docs/papers")
            sub.add_argument("--question", required=True)
        if name == "resolve":
            sub.add_argument("--pause", type=float, default=1.0, help="seconds between references")
    commands.add_parser("stop-hook")
    args = parser.parse_args()

    if args.command == "stop-hook":
        return stop_hook()
    handlers = {"start": cmd_start, "resolve": cmd_resolve, "check": cmd_check, "abandon": cmd_abandon}
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
