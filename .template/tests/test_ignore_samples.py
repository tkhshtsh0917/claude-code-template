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

    def old_lines_note(self, write: bool = True) -> str:
        notes = [note for note in run(self.repo, ROOT, write=write) if "version 0.4.0" in note]
        self.assertEqual(len(notes), 1)
        return notes[0]

    def test_a_sample_tracked_under_the_old_lines_stays_tracked_and_the_named_command_finds_it(self) -> None:
        self.ignore.write_text("\n".join(["service/.env.example", *OLD_BLOCK]), encoding="utf-8")
        (self.repo / "service/.env.example").write_text("X=\n", encoding="utf-8")
        git(self.repo, "add", "service/.env.example")
        text, index = self.ignore.read_bytes(), git(self.repo, "ls-files", "--stage")

        preview = self.old_lines_note(write=False)
        self.assertEqual((self.ignore.read_bytes(), git(self.repo, "ls-files", "--stage")), (text, index))
        self.assertIn("'git ls-files -ci --exclude-standard'", preview)
        self.ignore.write_text(text.decode().replace("\n!.env.", "\n!/.env."), encoding="utf-8")
        notes = run(self.repo, ROOT, write=True)
        fixed = self.ignore.read_bytes()

        self.assertFalse([note for note in notes if "version 0.4.0" in note])
        self.assertEqual(git(self.repo, "ls-files", "--stage"), index)  # still tracked: nothing is untracked for you
        self.assertEqual(git(self.repo, "ls-files", "-ci", "--exclude-standard").split(), ["service/.env.example"])
        self.assertEqual((run(self.repo, ROOT, write=True), self.ignore.read_bytes()), ([], fixed))  # once is enough

    def test_the_old_lines_are_blamed_only_for_samples_git_shows_because_of_them(self) -> None:
        rules = ["service/.env.*", "!.env.example", "!.env.sample"]
        for name in (".env.example", ".env.sample"):
            (self.repo / "service" / name).write_text("X=\n", encoding="utf-8")
        layouts = {
            "yours after": [*OLD_BLOCK, "# Project rules", *rules],
            "yours before": [*rules, *OLD_BLOCK],
            "two blocks": [*rules, *OLD_BLOCK, *OLD_BLOCK[1:]],
        }
        for layout, lines in layouts.items():
            with self.subTest(layout=layout):
                self.ignore.write_text("\n".join(lines), encoding="utf-8")
                note = self.old_lines_note(write=False)
                deciding = git(self.repo, "check-ignore", "-v", "--no-index", "service/.env.sample").split(":")[1]

                if layout == "yours after":
                    self.assertNotIn("Git now shows", note)  # git goes by lines 11 and 12, which are yours
                    self.assertGreater(int(deciding), len(OLD_BLOCK))
                else:
                    self.assertIn("Git now shows service/.env.example, service/.env.sample because of it", note)
                self.assertIn("'!/.env.example' and '!/.env.sample'", note)


if __name__ == "__main__":
    unittest.main()
