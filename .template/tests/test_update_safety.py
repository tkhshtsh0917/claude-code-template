"""install_project.py --update must keep the guard registered and leave the repository's files and modes alone."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from install_project import ROOT, run  # noqa: E402


def git(repository: Path, *args: str) -> str:
    command = ["git", "-C", str(repository), "-c", "user.name=t", "-c", "user.email=t@example.com", *args]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout


class UpdateSafetyTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def installed(self, name: str) -> Path:
        """A git checkout at ``<tmp>/<name>`` with the template installed, CLAUDE.md edited and all committed."""
        repo = self.tmp / name
        repo.mkdir(parents=True)
        git(repo, "init", "-q")
        run(repo, ROOT, write=True)
        (repo / ".claude/CLAUDE.md").write_text("our rules\n", encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "install")
        return repo

    def registered(self, repo: Path) -> int:
        return (repo / ".claude/settings.json").read_text(encoding="utf-8").count("guard_bash.py")

    def test_a_parent_folder_named_hooks_does_not_drop_the_guard(self) -> None:
        repo = self.installed("hooks/app")

        notes = run(repo, ROOT, write=True, update=True)

        self.assertEqual(self.registered(repo), 1)
        self.assertFalse([note for note in notes if "not registering" in note])
        self.assertEqual((repo / ".claude/CLAUDE.md").read_text(encoding="utf-8"), "our rules\n")

    def test_an_update_that_cannot_register_the_guard_changes_nothing(self) -> None:
        repo = self.installed("app")
        template = self.tmp / "template"
        shutil.copytree(ROOT / ".claude", template / ".claude", ignore=shutil.ignore_patterns("__pycache__"))
        (template / ".claude/hooks/guard/model.py").write_text("raise SystemExit(2)\n", encoding="utf-8")
        before = (repo / ".claude/settings.json").read_bytes()

        with self.assertRaises(SystemExit) as raised:
            run(repo, template, write=True, update=True)

        self.assertIn("nothing was changed", str(raised.exception))
        self.assertEqual((repo / ".claude/settings.json").read_bytes(), before)
        self.assertEqual(git(repo, "status", "--porcelain"), "")

    def test_an_extra_name_for_a_shipped_file_stops_it(self) -> None:
        # A hard link stands in for a name that differs only in case on a file system that ignores case.
        # Its name differs in more than case, so that the link can be made on such a file system too.
        repo = self.installed("app")
        hooks = repo / ".claude/hooks"
        os.link(hooks / "guard_bash.py", hooks / "guard_alias.py")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "a second name")

        with self.assertRaises(SystemExit) as raised:
            run(repo, ROOT, write=True, update=True)

        self.assertIn("are the same file here", str(raised.exception))
        self.assertTrue((hooks / "guard_bash.py").is_file() and (hooks / "guard_alias.py").is_file())
        self.assertEqual(git(repo, "status", "--porcelain"), "")

    def test_an_update_of_what_is_already_current_reports_nothing(self) -> None:
        repo = self.installed("app")
        (repo / ".claude/CLAUDE.md").write_bytes((ROOT / ".claude/CLAUDE.md").read_bytes())
        before = (repo / ".claude/settings.json").read_bytes()

        notes = run(repo, ROOT, write=True, update=True)

        self.assertEqual(notes, [])
        self.assertEqual((repo / ".claude/settings.json").read_bytes(), before)

    def test_replaced_files_keep_their_narrower_mode(self) -> None:
        repo = self.installed("app")
        module = repo / ".claude/hooks/guard/decide.py"
        module.write_text("# an older version\n", encoding="utf-8")
        module.chmod(0o600)
        git(repo, "commit", "-qam", "an older module")

        run(repo, ROOT, write=True, update=True)

        self.assertEqual(module.stat().st_mode & 0o777, 0o600)
        self.assertEqual(module.read_bytes(), (ROOT / ".claude/hooks/guard/decide.py").read_bytes())


if __name__ == "__main__":
    unittest.main()
