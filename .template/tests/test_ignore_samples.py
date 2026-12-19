"""Sample env files and the .gitignore: exceptions the repository already has, and lines version 0.4.0 wrote."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from env_samples import MARKER  # noqa: E402
from install_project import ROOT, run  # noqa: E402

# What version 0.4.0 appended: the two last lines re-include the samples in every folder.
OLD_BLOCK = ["", MARKER, ".claude/settings.local.json", ".env", ".env.*", "!.env.example", "!.env.sample", ""]


def git(repository: Path, *args: str) -> str:
    command = ["git", "-C", str(repository), "-c", "user.name=t", "-c", "user.email=t@example.com", *args]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout


class IgnoreSamplesTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        (self.repo / "service").mkdir(parents=True)
        git(self.repo, "init", "-q")
        self.ignore = self.repo / ".gitignore"

    def shown(self) -> list[str]:
        return sorted(git(self.repo, "ls-files", "--others", "--exclude-standard", "--", "*.env.*").split())

    def test_exceptions_written_before_the_new_entries_keep_their_effect(self) -> None:
        self.ignore.write_text(".env*\n!/.env.example\n!/service/.env.sample\n", encoding="utf-8")
        for name in (".env.example", ".env.sample", "service/.env.sample", "service/.env.example"):
            (self.repo / name).write_text("X=\n", encoding="utf-8")
        before = self.shown()

        run(self.repo, ROOT, write=True)
        once = self.ignore.read_text(encoding="utf-8")
        again = run(self.repo, ROOT, write=True)

        self.assertEqual(before, [".env.example", "service/.env.sample"])
        self.assertEqual(self.shown(), before)  # neither hidden by ".env.*", nor one more shown
        self.assertEqual((again, self.ignore.read_text(encoding="utf-8")), ([], once))

    def test_the_broad_lines_of_version_0_4_0_are_reported_and_left_alone(self) -> None:
        text = "\n".join(["service/.env.example", *OLD_BLOCK])
        self.ignore.write_text(text, encoding="utf-8")
        (self.repo / "service/.env.example").write_text("X=\n", encoding="utf-8")

        warnings = [note for note in run(self.repo, ROOT, write=True, update=False) if "version 0.4.0" in note]

        self.assertEqual(len(warnings), 1)
        self.assertIn("Git now shows service/.env.example because of it", warnings[0])
        self.assertIn("'!/.env.example' and '!/.env.sample'", warnings[0])
        self.assertTrue(self.ignore.read_text(encoding="utf-8").startswith(text))

    def test_following_the_warning_ends_it_and_restores_the_repositorys_rule(self) -> None:
        self.ignore.write_text("\n".join(["service/.env.example", *OLD_BLOCK]), encoding="utf-8")
        (self.repo / "service/.env.example").write_text("X=\n", encoding="utf-8")
        run(self.repo, ROOT, write=True)

        fixed = self.ignore.read_text(encoding="utf-8").replace("\n!.env.", "\n!/.env.")
        self.ignore.write_text(fixed, encoding="utf-8")
        notes = run(self.repo, ROOT, write=True)

        self.assertFalse([note for note in notes if "version 0.4.0" in note])
        self.assertEqual(self.shown(), [])

    def test_a_broad_line_of_the_repositorys_own_is_not_reported(self) -> None:
        self.ignore.write_text(".env*\n!.env.example\n", encoding="utf-8")
        (self.repo / "service/.env.example").write_text("X=\n", encoding="utf-8")

        notes = run(self.repo, ROOT, write=True)

        self.assertFalse([note for note in notes if "version 0.4.0" in note])
        self.assertEqual(self.shown(), ["service/.env.example"])  # as the repository's own line has it


if __name__ == "__main__":
    unittest.main()
