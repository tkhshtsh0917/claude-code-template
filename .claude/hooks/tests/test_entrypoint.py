"""Run guard_bash.py the way Claude Code does and check what it answers."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

SCRIPT = Path(__file__).resolve().parents[1] / "guard_bash.py"


def run_hook(payload: Any, raw: bool = False) -> tuple[int, str, str]:
    """Return (exit code, stdout, stderr) for one hook invocation."""
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp) / "proj"
        project.mkdir()
        env = {"PATH": os.environ.get("PATH", ""), "HOME": tmp, "CLAUDE_PROJECT_DIR": str(project)}
        data = payload if raw else json.dumps(payload)
        proc = subprocess.run(
            [sys.executable, "-I", str(SCRIPT)],
            input=data,
            capture_output=True,
            text=True,
            env=env,
            cwd=str(project),
            timeout=30,
        )
    return proc.returncode, proc.stdout, proc.stderr


def bash_event(command: str) -> dict[str, Any]:
    return {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}


class EntrypointTest(unittest.TestCase):
    def test_deny_exits_2_with_reason(self) -> None:
        code, out, err = run_hook(bash_event("rm -rf ~"))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("bash guard", err)

    def test_ask_prints_a_decision(self) -> None:
        code, out, _ = run_hook(bash_event("git push"))
        self.assertEqual(code, 0)
        decision = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(decision["hookEventName"], "PreToolUse")
        self.assertEqual(decision["permissionDecision"], "ask")
        self.assertTrue(decision["permissionDecisionReason"])

    def test_powershell_commands_ask(self) -> None:
        event = {"hook_event_name": "PreToolUse", "tool_name": "PowerShell", "tool_input": {"command": "Get-ChildItem"}}
        code, out, _ = run_hook(event)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_allow_is_silent(self) -> None:
        self.assertEqual(run_hook(bash_event("ls -la")), (0, "", ""))

    def test_malformed_input_fails_closed(self) -> None:
        for payload in ("not json", "", "[]"):
            with self.subTest(payload=payload):
                self.assertEqual(run_hook(payload, raw=True)[0], 2)

    def test_bash_without_command_fails_closed(self) -> None:
        self.assertEqual(run_hook({"tool_name": "Bash", "tool_input": {}})[0], 2)

    def test_other_tool_without_command_asks(self) -> None:
        code, out, _ = run_hook({"tool_name": "Monitor", "tool_input": {"x": 1}})
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "ask")


if __name__ == "__main__":
    unittest.main()
