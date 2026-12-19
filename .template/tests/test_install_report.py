"""What install_project.py says at the end: "updated" only when it wrote something."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "install_project.py"


def install(repository: Path, *options: str) -> str:
    command = [sys.executable, "-I", str(SCRIPT), str(repository), *options]
    return subprocess.run(command, capture_output=True, text=True, check=True, timeout=60).stdout


def git(repository: Path, *args: str) -> str:
    command = ["git", "-C", str(repository), "-c", "user.name=t", "-c", "user.email=t@example.com", *args]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout


class ReportTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q")

    def test_the_last_line_follows_what_was_written(self) -> None:
        preview = install(self.repo)
        untouched = not (self.repo / ".claude").exists()
        first = install(self.repo, "--write")
        again = install(self.repo, "--write")

        self.assertTrue(preview.rstrip().endswith("run again with --write to apply"))
        self.assertTrue(untouched)
        self.assertIn(f"updated: {self.repo.resolve()}", first)
        self.assertEqual(again, "nothing to change\n")

    def test_a_kept_file_alone_is_not_an_update(self) -> None:
        install(self.repo, "--write")
        (self.repo / ".claude/README.md").write_text("ours\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "install")

        for options in ((), ("--write",), ("--update",), ("--update", "--write")):
            with self.subTest(options=options):
                said = install(self.repo, *options)
                self.assertIn("keep ", said.splitlines()[0])  # the difference is still pointed out
                self.assertTrue(said.rstrip().endswith("nothing to change"), said)
                self.assertNotIn("updated:", said)
                self.assertNotIn("run again", said)
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")

    def test_an_update_that_replaces_a_hook_file_says_updated(self) -> None:
        install(self.repo, "--write")
        (self.repo / ".claude/hooks/guard/model.py").write_text("# an older version\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "an older install")

        said = install(self.repo, "--update", "--write")

        self.assertIn("replace ", said)
        self.assertIn("updated:", said)


if __name__ == "__main__":
    unittest.main()
