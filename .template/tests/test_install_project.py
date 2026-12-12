"""Installing into an existing repository and the user layer's skills must never overwrite files."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import install_files  # noqa: E402
from install_project import run  # noqa: E402

TEMPLATE_FILES = {
    ".claude/settings.json": json.dumps({"permissions": {"deny": ["Read(.env)"]}}),
    ".claude/skills/demo/SKILL.md": "---\nname: demo\n---\n",
    ".claude/hooks/__pycache__/x.pyc": "cache",
    ".claude/rules/review.md": "template review rules\n",
    ".claude/CLAUDE.md": "template claude\n",
    ".claude/README.md": "template readme\n",
}


def write_tree(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


class InstallProjectTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.template = Path(self.tmp.name) / "template"
        self.repo = Path(self.tmp.name) / "repo"
        write_tree(self.template, TEMPLATE_FILES)
        write_tree(self.repo, {
            "README.md": "our project\n",
            ".claude/CLAUDE.md": "our own rules\n",
            ".gitignore": "node_modules/",
            ".claude/settings.json": json.dumps({"permissions": {"deny": ["Read(secrets/**)"]}, "model": "opus"}),
        })  # fmt: skip

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_dry_run_changes_nothing(self) -> None:
        notes = run(self.repo, self.template, write=False)
        self.assertTrue(any("keep" in n and "CLAUDE.md" in n for n in notes))
        self.assertFalse((self.repo / ".claude/rules/review.md").exists())

    def test_write_adds_missing_files_and_keeps_existing_ones(self) -> None:
        run(self.repo, self.template, write=True)

        self.assertEqual((self.repo / ".claude/CLAUDE.md").read_text(), "our own rules\n")
        self.assertEqual((self.repo / "README.md").read_text(), "our project\n")
        self.assertEqual((self.repo / ".claude/README.md").read_text(), "template readme\n")
        self.assertEqual((self.repo / ".claude/rules/review.md").read_text(), "template review rules\n")
        self.assertTrue((self.repo / ".claude/skills/demo/SKILL.md").exists())
        self.assertFalse((self.repo / ".claude/hooks/__pycache__").exists())

        settings = json.loads((self.repo / ".claude/settings.json").read_text())
        self.assertEqual(settings["permissions"]["deny"], ["Read(secrets/**)", "Read(.env)"])
        self.assertEqual(settings["model"], "opus")

        ignore = (self.repo / ".gitignore").read_text().splitlines()
        self.assertEqual(ignore[0], "node_modules/")
        self.assertIn(".claude/settings.local.json", ignore)

    def test_second_run_has_only_the_kept_conflict(self) -> None:
        run(self.repo, self.template, write=True)
        notes = run(self.repo, self.template, write=False)
        self.assertEqual(len(notes), 1)
        self.assertIn("CLAUDE.md", notes[0])

    def test_linked_settings_and_gitignore_are_not_written_through(self) -> None:
        outside = Path(self.tmp.name) / "outside"
        write_tree(outside, {"settings.json": "{}", "ignore": "keep\n"})
        (self.repo / ".claude/settings.json").unlink()
        (self.repo / ".claude/settings.json").symlink_to(outside / "settings.json")
        (self.repo / ".gitignore").unlink()
        (self.repo / ".gitignore").symlink_to(outside / "ignore")

        notes = run(self.repo, self.template, write=True)

        self.assertEqual((outside / "settings.json").read_text(), "{}")
        self.assertEqual((outside / "ignore").read_text(), "keep\n")
        self.assertTrue((self.repo / ".gitignore").is_symlink())
        self.assertEqual(sum("a symbolic link is in the way; merge it by hand" in n for n in notes), 2)


class InstallFilesTest(unittest.TestCase):
    def test_conflicts_are_reported_and_kept(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / "s", Path(tmp) / "t"
            write_tree(source, {"skills/a/SKILL.md": "new", "skills/b/SKILL.md": "same"})
            write_tree(target, {"skills/a/SKILL.md": "mine", "skills/b/SKILL.md": "same"})
            copies = install_files.plan(source, target, ["skills", "agents"])
            install_files.apply(copies)

            self.assertEqual([c.action for c in copies], ["conflict", "same"])
            self.assertEqual((target / "skills/a/SKILL.md").read_text(), "mine")

    def test_symbolic_links_are_not_followed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source, target, outside = Path(tmp) / "s", Path(tmp) / "t", Path(tmp) / "outside"
            write_tree(source, {"skills/a/SKILL.md": "new"})
            outside.mkdir()
            target.mkdir()
            (target / "skills").symlink_to(outside, target_is_directory=True)
            copies = install_files.plan(source, target, ["skills"])
            install_files.apply(copies)

            self.assertEqual([c.action for c in copies], ["link"])
            self.assertEqual(list(outside.iterdir()), [])


class SymlinkSettingsTest(unittest.TestCase):
    def test_a_linked_settings_file_stays_a_link(self) -> None:
        from install_user import write_atomically

        with tempfile.TemporaryDirectory() as tmp:
            real, link = Path(tmp) / "dotfiles.json", Path(tmp) / "settings.json"
            real.write_text("{}", encoding="utf-8")
            link.symlink_to(real)
            write_atomically(link, {"a": 1})

            self.assertTrue(link.is_symlink())
            self.assertEqual(json.loads(real.read_text()), {"a": 1})


class InstallUserFilesTest(unittest.TestCase):
    def test_user_skills_are_copied_next_to_the_settings(self) -> None:
        script = Path(__file__).resolve().parents[1] / "install_user.py"
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "settings.json"
            done = subprocess.run([sys.executable, "-I", str(script), "--target", str(target), "--write"],
                                  capture_output=True, text=True, timeout=30)  # fmt: skip
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertTrue((Path(tmp) / "skills/knowledge-maintenance/SKILL.md").exists())
            self.assertTrue((Path(tmp) / "skills/knowledge-maintenance/scripts/knowledge_audit.py").exists())


if __name__ == "__main__":
    unittest.main()
