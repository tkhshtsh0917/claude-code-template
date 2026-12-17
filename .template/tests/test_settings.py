"""The shipped settings must keep the protections the documentation describes.

The checks elsewhere only parse the JSON, so a misspelled key or a dropped
entry would pass them while the guard or the sandbox rule quietly stopped
applying.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path
from typing import Any

from tests.support import CLAUDE_DIR, ROOT, USER_DIR

PROTECTED = [
    ".claude/hooks",
    ".claude/skills",
    ".claude/agents",
    ".claude/commands",
    ".claude/rules",
    ".github/workflows",
    ".template",
]


GUARD_COMMAND = 'python3 -I "${CLAUDE_PROJECT_DIR}"/.claude/hooks/guard_bash.py'
SECRET_VARIABLES = [
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "HF_TOKEN",
    "GITHUB_TOKEN",
    "GH_TOKEN",
    "AWS_SECRET_ACCESS_KEY",
]


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


class ProjectSettingsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = load(CLAUDE_DIR / "settings.json")

    def test_the_guard_runs_on_every_shell_command_and_blocks_when_it_fails(self) -> None:
        entries = self.settings["hooks"]["PreToolUse"]
        guards = [hook for entry in entries for hook in entry["hooks"] if "guard_bash.py" in hook["command"]]
        matchers = [entry["matcher"] for entry in entries if any(h in guards for h in entry["hooks"])]

        self.assertEqual(len(guards), 1)
        self.assertEqual(guards[0]["command"], GUARD_COMMAND)  # a name in the text is not a guard that runs
        self.assertEqual(guards[0]["type"], "command")
        self.assertEqual(guards[0]["onFailure"], "block")
        self.assertEqual(set(matchers[0].split("|")), {"Bash", "PowerShell"})
        self.assertTrue((CLAUDE_DIR / "hooks" / "guard_bash.py").is_file())

    def test_no_layer_turns_the_hooks_off(self) -> None:
        # disableAllHooks stops every hook, the guard included, however it is registered.
        for path in (CLAUDE_DIR / "settings.json", USER_DIR / "settings.json"):
            with self.subTest(path=path.name):
                self.assertNotIn("disableAllHooks", load(path))

    def test_protected_files_are_asked_about_and_kept_from_sandboxed_writes(self) -> None:
        ask = self.settings["permissions"]["ask"]
        deny_write = self.settings["sandbox"]["filesystem"]["denyWrite"]
        for path in PROTECTED:
            with self.subTest(path=path):
                self.assertIn(f"Edit({path}/**)", ask)
                self.assertIn(f"./{path}", deny_write)
        for path in ("./.claude/CLAUDE.md", "./CLAUDE.md", "./mise.toml", "./.pre-commit-config.yaml"):
            self.assertIn(path, deny_write)

    def test_secrets_are_denied_and_bypass_mode_is_off(self) -> None:
        deny = self.settings["permissions"]["deny"]
        self.assertIn("Read(.env)", deny)
        self.assertIn("Read(~/.claude.json)", deny)  # Claude Code's own file, where API keys and MCP settings can live
        self.assertEqual(self.settings["permissions"]["disableBypassPermissionsMode"], "disable")


class UserSettingsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.sandbox = load(USER_DIR / "settings.json")["sandbox"]

    def test_the_sandbox_is_required_and_the_network_is_an_allowlist(self) -> None:
        self.assertTrue(self.sandbox["enabled"])
        self.assertTrue(self.sandbox["failIfUnavailable"])
        self.assertTrue(self.sandbox["network"]["strictAllowlist"])

    def test_commands_cannot_retry_outside_the_sandbox_and_keys_stay_hidden(self) -> None:
        self.assertIs(self.sandbox["allowUnsandboxedCommands"], False)
        denied = {entry["name"] for entry in self.sandbox["credentials"]["envVars"] if entry.get("mode") == "deny"}
        files = {entry["path"] for entry in self.sandbox["credentials"]["files"] if entry.get("mode") == "deny"}
        self.assertLessEqual(set(SECRET_VARIABLES), denied)
        self.assertLessEqual({"~/.git-credentials", "~/.config/gh", "~/.claude.json"}, files)

    def test_hosts_that_accept_uploads_are_left_to_each_project(self) -> None:
        hosts = self.sandbox["network"]["allowedDomains"]
        for host in hosts:
            with self.subTest(host=host):
                self.assertNotRegex(host, r"(^|\.)(github|githubusercontent|huggingface|hf)\.(com|co)$")


class PreCommitPatternTest(unittest.TestCase):
    def setUp(self) -> None:
        text = (ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
        hook = text[text.index("id: personal-or-secret-files") :]
        self.pattern = re.compile(re.search(r"files: '(.+)'", hook).group(1))  # type: ignore[union-attr]

    def test_personal_files_and_keys_are_refused(self) -> None:
        refused = [".env", "app/.env.prod", ".claude/settings.local.json", "CLAUDE.local.md", "k.pem", "id_ed25519"]
        refused += [".claude/settings.json.bak-20261213-060000", ".cache/huggingface/token"]
        for path in refused:
            with self.subTest(path=path):
                self.assertTrue(self.pattern.search(path))

    def test_examples_and_public_keys_are_allowed(self) -> None:
        for path in (".env.example", "id_ed25519.pub", "keys/id_rsa.pub", "docs/environment.md"):
            with self.subTest(path=path):
                self.assertIsNone(self.pattern.search(path))


if __name__ == "__main__":
    unittest.main()
