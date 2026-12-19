#!/usr/bin/env python3
"""PreToolUse hook for the Bash tool: block or confirm risky shell commands.

PowerShell commands, which it cannot read, always go to the permission prompt.

Reads the hook event as JSON on stdin and answers the way Claude Code expects:
exit 2 with the reason on stderr blocks the call, a JSON ``ask`` decision on
stdout sends it to the permission prompt, and exit 0 with no output leaves the
decision to the normal permission rules. Any failure blocks the call.

Run it as ``python3 -I`` so that PYTHON* variables cannot change what it
imports. It needs Python 3.9 or later and no third-party packages.
"""

from __future__ import annotations

import json
import os
import posixpath
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from guard.decide import decide  # noqa: E402
from guard.model import Context, Level, Verdict, ask  # noqa: E402
from guard.paths import in_project_spelling  # noqa: E402

TEMP_DIRS = ("/tmp", "/private/tmp", "/var/tmp", "/var/folders", "/private/var/folders")


def main() -> int:
    """Read one hook event from stdin and answer it. Returns the exit code."""
    try:
        event = json.load(sys.stdin)
        verdict = _judge(event)
    except Exception as exc:  # fail closed on anything unexpected
        print(f"bash guard could not check this command ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 2
    return _answer(verdict)


def _judge(event: dict[str, Any]) -> Verdict:
    if event.get("tool_name") == "PowerShell":  # opt-in on macOS and Linux; the rules here read Bash syntax
        return ask("the bash guard cannot read PowerShell; check this command yourself")
    command = _command(event)
    if command is None:
        if event.get("tool_name") == "Bash":
            raise ValueError("tool_input.command is missing")
        return ask(f"cannot read the command of {event.get('tool_name')!r}")
    return decide(command, _context(event))


def _command(event: dict[str, Any]) -> str | None:
    tool_input = event.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    return command if isinstance(command, str) else None


def _context(event: dict[str, Any]) -> Context:
    cwd = event.get("cwd") if isinstance(event.get("cwd"), str) else ""
    project = os.environ.get("CLAUDE_PROJECT_DIR") or cwd or os.getcwd()
    tmpdir = os.environ.get("TMPDIR")
    temp_dirs = ((_normalize(tmpdir),) if tmpdir else ()) + TEMP_DIRS
    ctx = Context(
        project_dir=_normalize(project),
        cwd=_normalize(cwd or project),
        home=_normalize(os.path.expanduser("~")),
        temp_dirs=temp_dirs,
        tmpdir=_normalize(tmpdir) if tmpdir else "",
        project_real=os.path.realpath(project),
    )
    return ctx.with_cwd(in_project_spelling(ctx.cwd, ctx, whole=True))  # cwd may spell the project another way


def _normalize(path: str) -> str:
    return posixpath.normpath(os.path.abspath(path))


def _answer(verdict: Verdict) -> int:
    if verdict.level == Level.DENY:
        print(f"Blocked by the bash guard: {verdict.reason}", file=sys.stderr)
        return 2
    if verdict.level == Level.ASK:
        decision = {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": f"bash guard: {verdict.reason}",
        }
        json.dump({"hookSpecificOutput": decision}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
