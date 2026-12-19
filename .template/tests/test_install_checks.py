"""What install_project.py tells about a repository: local settings, git's ignore rules and a broken template."""

from __future__ import annotations

import json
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


class InstallChecksTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q")

    def registered(self) -> bool:
        settings = self.repo / ".claude/settings.json"
        return settings.exists() and "guard_bash.py" in settings.read_text(encoding="utf-8")

    def test_local_settings_that_turn_the_hooks_off_are_reported(self) -> None:
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude/settings.local.json").write_text('{"disableAllHooks": true}', encoding="utf-8")

        notes = run(self.repo, ROOT, write=True)

        local = str(self.repo / ".claude/settings.local.json")
        self.assertTrue(any(n.startswith(f"warning: {local}: disableAllHooks") for n in notes))
        self.assertEqual(json.loads((self.repo / ".claude/settings.local.json").read_text()), {"disableAllHooks": True})

    def test_installed_files_git_ignores_are_reported(self) -> None:
        (self.repo / ".gitignore").write_text(".claude/hooks/\n", encoding="utf-8")

        notes = run(self.repo, ROOT, write=True)

        self.assertEqual(sum(n.startswith("warning: git ignores .claude/hooks/") for n in notes), 1)

    def test_a_normal_install_reports_nothing_about_git(self) -> None:
        notes = run(self.repo, ROOT, write=True)

        self.assertFalse([n for n in notes if n.startswith("warning:")])

    def test_env_files_are_ignored_and_samples_are_not(self) -> None:
        run(self.repo, ROOT, write=True)
        for name in (".env", ".env.local", ".env.example", ".env.sample"):
            (self.repo / name).write_text("X=\n", encoding="utf-8")

        git(self.repo, "add", ".")

        tracked = git(self.repo, "ls-files", ".env*").split()
        self.assertEqual(sorted(tracked), [".env.example", ".env.sample"])

    def test_a_stricter_rule_for_samples_is_kept(self) -> None:
        (self.repo / ".gitignore").write_text(".env*\n", encoding="utf-8")

        run(self.repo, ROOT, write=True)
        (self.repo / ".env.example").write_text("X=\n", encoding="utf-8")

        self.assertNotIn("!.env.example", (self.repo / ".gitignore").read_text(encoding="utf-8"))
        self.assertEqual(git(self.repo, "status", "--porcelain", "--", ".env.example"), "")

    def test_samples_the_repository_ignores_elsewhere_stay_ignored(self) -> None:
        (self.repo / ".gitignore").write_text("service/.env.example\n", encoding="utf-8")
        for folder in ("service", "open api", "tracked"):
            (self.repo / folder).mkdir()
            (self.repo / folder / ".env.example").write_text("X=\n", encoding="utf-8")
        git(self.repo, "add", "tracked/.env.example")

        notes = run(self.repo, ROOT, write=True)
        (self.repo / "later").mkdir()
        (self.repo / "later" / ".env.example").write_text("X=\n", encoding="utf-8")

        shown = git(self.repo, "status", "--porcelain", "-uall", "--", "*.env.example").splitlines()
        self.assertEqual(sorted(shown), ['?? "open api/.env.example"', "A  tracked/.env.example"])
        self.assertNotIn("although it should be ignored", "\n".join(notes))
        self.assertEqual(run(self.repo, ROOT, write=True), [])  # nothing more to add the second time

    def test_ignored_shared_settings_are_reported(self) -> None:
        (self.repo / ".gitignore").write_text(".claude/settings.json\n", encoding="utf-8")

        notes = run(self.repo, ROOT, write=True)

        self.assertEqual(sum(n.startswith("warning: git ignores .claude/settings.json") for n in notes), 1)

    def test_a_template_with_a_linked_guard_file_is_never_started(self) -> None:
        for linked in ("guard_bash.py", "guard"):
            with self.subTest(linked=linked):
                template = self.tmp / f"template-{linked}"
                shutil.copytree(ROOT / ".claude", template / ".claude", ignore=shutil.ignore_patterns("__pycache__"))
                marker = self.tmp / f"ran-{linked}"
                elsewhere = self.tmp / f"elsewhere-{linked}"
                elsewhere.mkdir()
                (elsewhere / "__init__.py").write_text(f"open({str(marker)!r}, 'w').close()\n", encoding="utf-8")
                target = template / ".claude/hooks" / linked
                shutil.rmtree(target) if target.is_dir() else target.unlink()
                target.symlink_to(elsewhere if linked == "guard" else elsewhere / "__init__.py")

                notes = run(self.repo, template, write=False)

                self.assertFalse(marker.exists())
                self.assertIn(f"{target} is a symbolic link", "\n".join(notes))

    def test_tracked_files_that_should_be_ignored_are_reported(self) -> None:
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude/settings.local.json").write_text("{}", encoding="utf-8")
        git(self.repo, "add", "-f", ".claude/settings.local.json")

        notes = run(self.repo, ROOT, write=True)

        self.assertIn("warning: git tracks .claude/settings.local.json", "\n".join(notes))

    def test_a_template_missing_a_guard_module_registers_nothing(self) -> None:
        template = self.tmp / "template"
        shutil.copytree(ROOT / ".claude", template / ".claude", ignore=shutil.ignore_patterns("__pycache__"))
        (template / ".claude/hooks/guard/decide.py").unlink()
        (self.repo / ".claude/hooks/guard").mkdir(parents=True)
        (self.repo / ".claude/hooks/guard/decide.py").write_text("# the repository's own file\n", encoding="utf-8")

        notes = run(self.repo, template, write=True)

        self.assertFalse(self.registered())
        self.assertTrue(any("the template's own hooks are incomplete" in n for n in notes))


if __name__ == "__main__":
    unittest.main()
