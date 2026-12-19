"""install_project.py --update must bring .claude/hooks/ in line with the template, and only in a clean git checkout."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from install_project import run  # noqa: E402

GUARD = 'python3 -I "${CLAUDE_PROJECT_DIR}"/.claude/hooks/guard_bash.py'


def entry(matcher: str, command: str) -> dict:
    return {"matcher": matcher, "hooks": [{"type": "command", "command": command}]}


def write_tree(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def git(repository: Path, *args: str) -> str:
    command = ["git", "-C", str(repository), "-c", "user.name=t", "-c", "user.email=t@example.com", *args]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout


class UpdateTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.template, self.repo = Path(tmp.name) / "template", Path(tmp.name) / "repo"
        write_tree(self.template, {
            ".claude/hooks/guard_bash.py": "# new guard\n",
            ".claude/hooks/guard/rules.py": "new rules\n",
            ".claude/CLAUDE.md": "template claude\n",
            ".claude/settings.json": json.dumps({"hooks": {"PreToolUse": [entry("Bash|PowerShell", GUARD)]}}),
        })  # fmt: skip
        settings = {"hooks": {"PreToolUse": [entry("Bash", GUARD), entry("Edit", "./lint.sh")]}}
        write_tree(self.repo, {
            ".claude/hooks/guard_bash.py": "old guard\n",
            ".claude/hooks/guard/retired.py": "old module\n",
            ".claude/CLAUDE.md": "our rules\n",
            ".claude/settings.json": json.dumps(settings),
        })  # fmt: skip
        git(self.repo, "init", "-q")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "install an old version")

    def hooks(self) -> list:
        return json.loads((self.repo / ".claude/settings.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"]

    def test_the_hooks_become_the_templates_and_the_rest_is_kept(self) -> None:
        run(self.repo, self.template, write=True, update=True)

        hooks = self.repo / ".claude/hooks"
        self.assertEqual((hooks / "guard_bash.py").read_text(encoding="utf-8"), "# new guard\n")
        self.assertEqual((hooks / "guard/rules.py").read_text(encoding="utf-8"), "new rules\n")
        self.assertFalse((hooks / "guard/retired.py").exists())
        self.assertEqual((self.repo / ".claude/CLAUDE.md").read_text(encoding="utf-8"), "our rules\n")
        self.assertEqual(self.hooks(), [entry("Edit", "./lint.sh"), entry("Bash|PowerShell", GUARD)])

    def test_a_preview_changes_nothing(self) -> None:
        notes = run(self.repo, self.template, write=False, update=True)

        self.assertIn("remove " + str(self.repo / ".claude/hooks/guard/retired.py"), notes)
        self.assertIn("replace the guard's entry in hooks.PreToolUse", notes)  # its matcher is an older one
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")

    def test_uncommitted_changes_in_the_hooks_stop_it(self) -> None:
        (self.repo / ".claude/hooks/guard_bash.py").write_text("local fix\n", encoding="utf-8")

        with self.assertRaises(SystemExit) as raised:
            run(self.repo, self.template, write=True, update=True)

        self.assertIn("uncommitted", str(raised.exception))
        self.assertEqual((self.repo / ".claude/hooks/guard_bash.py").read_text(encoding="utf-8"), "local fix\n")

    def test_ignored_hook_files_stop_it(self) -> None:
        # git status does not show ignored files, so git could not restore them after an update.
        (self.repo / ".gitignore").write_text(".claude/hooks/local.py\n", encoding="utf-8")
        git(self.repo, "add", ".gitignore")
        git(self.repo, "commit", "-qm", "ignore a local hook file")
        (self.repo / ".claude/hooks/local.py").write_text("ours\n", encoding="utf-8")

        with self.assertRaises(SystemExit) as raised:
            run(self.repo, self.template, write=True, update=True)

        self.assertIn("not tracked by git", str(raised.exception))
        self.assertTrue((self.repo / ".claude/hooks/local.py").exists())

    def test_other_hooks_in_the_guards_group_are_kept(self) -> None:
        settings = {
            "hooks": {
                "PreToolUse": [
                    {
                        "matcher": "Bash",
                        "hooks": [
                            {"type": "command", "command": GUARD},
                            {"type": "command", "command": "./audit.sh guard_bash.py"},
                        ],
                    }
                ]
            }
        }
        (self.repo / ".claude/settings.json").write_text(json.dumps(settings), encoding="utf-8")
        git(self.repo, "commit", "-qam", "add an audit hook beside the guard")

        run(self.repo, self.template, write=True, update=True)

        audit = {"matcher": "Bash", "hooks": [{"type": "command", "command": "./audit.sh guard_bash.py"}]}
        self.assertEqual(self.hooks(), [audit, entry("Bash|PowerShell", GUARD)])

    def test_edits_git_was_told_to_ignore_stop_it(self) -> None:
        git(self.repo, "update-index", "--assume-unchanged", ".claude/hooks/guard_bash.py")
        (self.repo / ".claude/hooks/guard_bash.py").write_text("local edit\n", encoding="utf-8")

        with self.assertRaises(SystemExit) as raised:
            run(self.repo, self.template, write=True, update=True)

        self.assertIn("assume-unchanged", str(raised.exception))
        self.assertEqual((self.repo / ".claude/hooks/guard_bash.py").read_text(encoding="utf-8"), "local edit\n")

    def test_a_linked_hook_file_stops_it_before_the_settings_change(self) -> None:
        hook = self.repo / ".claude/hooks/guard_bash.py"
        hook.rename(self.repo / "guard-local.py")
        hook.symlink_to("../../guard-local.py")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "link the guard")
        before = (self.repo / ".claude/settings.json").read_text(encoding="utf-8")

        with self.assertRaises(SystemExit):
            run(self.repo, self.template, write=True, update=True)

        self.assertEqual((self.repo / ".claude/settings.json").read_text(encoding="utf-8"), before)

    def test_a_linked_file_in_the_template_is_never_registered(self) -> None:
        shipped = self.template / ".claude/hooks/guard_bash.py"
        shipped.rename(self.template / "shipped.py")
        shipped.symlink_to("../../shipped.py")
        fresh = self.repo.parent / "fresh"
        write_tree(fresh, {".claude/hooks/guard_bash.py": "someone else's guard\n"})

        notes = run(fresh, self.template, write=True)

        self.assertTrue(any("not registering the guard" in note for note in notes))
        written = fresh / ".claude/settings.json"
        self.assertFalse(written.exists() and "guard_bash" in written.read_text(encoding="utf-8"))

    def test_it_needs_a_git_checkout(self) -> None:
        plain = self.repo.parent / "plain"
        write_tree(plain, {".claude/hooks/guard_bash.py": "old guard\n"})

        with self.assertRaises(SystemExit) as raised:
            run(plain, self.template, write=True, update=True)

        self.assertIn("not a git checkout", str(raised.exception))

    def test_without_update_the_old_guard_is_kept_and_update_is_suggested(self) -> None:
        notes = run(self.repo, self.template, write=True)

        self.assertEqual((self.repo / ".claude/hooks/guard_bash.py").read_text(encoding="utf-8"), "old guard\n")
        self.assertTrue(any("--update" in note for note in notes))
        self.assertEqual(self.hooks()[0], entry("Bash", GUARD))


if __name__ == "__main__":
    unittest.main()
