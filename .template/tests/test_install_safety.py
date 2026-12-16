"""The installers must not register a guard they did not install, lose a backup or a
setting, write through links that appear later, or carry linked files into a project."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import install_files  # noqa: E402
import settings_files  # noqa: E402
from install_project import ROOT, run  # noqa: E402
from settings_files import backup, merge  # noqa: E402


class InstallProjectSafetyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        (self.repo / ".claude" / "hooks").mkdir(parents=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def settings(self) -> dict:
        return json.loads((self.repo / ".claude" / "settings.json").read_text(encoding="utf-8"))

    def test_the_real_template_installs_the_guard_and_the_rules(self) -> None:
        run(self.repo, ROOT, write=True)
        command = self.settings()["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        self.assertEqual(command, 'python3 -I "${CLAUDE_PROJECT_DIR}"/.claude/hooks/guard_bash.py')
        self.assertTrue((self.repo / ".claude/hooks/guard_bash.py").is_file())
        self.assertTrue((self.repo / ".claude/rules/security.md").is_file())

    def test_a_different_guard_file_is_not_registered(self) -> None:
        (self.repo / ".claude/hooks/guard_bash.py").write_text("# someone else's hook\n", encoding="utf-8")
        notes = run(self.repo, ROOT, write=True)
        self.assertNotIn("hooks", self.settings())
        self.assertTrue(any("not registering the guard" in note for note in notes))

    def test_existing_denials_are_not_loosened(self) -> None:
        (self.repo / ".claude/settings.json").write_text('{"permissions": {"deny": ["Read(.env.*)"]}}')
        notes = run(self.repo, ROOT, write=True)
        deny = self.settings()["permissions"]["deny"]
        self.assertFalse([rule for rule in deny if rule.startswith("Read(!")])
        self.assertIn("Read(.env)", deny)
        self.assertTrue(any(note.startswith("not adding Read(!.env.example)") for note in notes))

    def test_a_fresh_project_gets_the_sample_exceptions(self) -> None:
        run(self.repo, ROOT, write=True)
        self.assertIn("Read(!.env.example)", self.settings()["permissions"]["deny"])

    def test_settings_that_turn_protections_off_are_reported(self) -> None:
        off = {"disableAllHooks": True, "sandbox": {"enabled": False}}
        (self.repo / ".claude/settings.json").write_text(json.dumps(off), encoding="utf-8")
        notes = run(self.repo, ROOT, write=False)
        self.assertEqual(sum(note.startswith("warning:") for note in notes), 2)

    def test_a_later_anchored_reinclude_is_found(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        (self.repo / ".gitignore").write_text(".claude/settings.local.json\n!/.claude/settings.local.json\n")
        notes = run(self.repo, ROOT, write=False)
        self.assertTrue(any("does not ignore .claude/settings.local.json" in note for note in notes))
        self.assertFalse(any("does not ignore CLAUDE.local.md" in note for note in notes))

    def test_gitignore_keeps_its_bytes_and_hard_links_are_left_alone(self) -> None:
        ignore = self.repo / ".gitignore"
        ignore.write_bytes(b"node_modules/\r\n!.claude/settings.local.json\r\n")
        run(self.repo, ROOT, write=True)
        self.assertTrue(
            ignore.read_bytes().startswith(b"node_modules/\r\n!.claude/settings.local.json\r\n\r\n# Claude")
        )

        shared = Path(self.tmp.name) / "shared"
        shared.write_bytes(b"x\n")
        other = Path(self.tmp.name) / "other"
        other.mkdir()
        os.link(shared, other / ".gitignore")
        run(other, ROOT, write=True)
        self.assertEqual(shared.read_bytes(), b"x\n")


class CopySafetyTest(unittest.TestCase):
    def test_a_file_that_appears_after_the_plan_is_kept(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / "s", Path(tmp) / "t"
            source.mkdir()
            target.mkdir()
            (source / "x").write_text("template", encoding="utf-8")
            plan = install_files.plan(source, target, ["x"])
            (target / "x").write_text("mine", encoding="utf-8")
            notes = install_files.apply(plan)
            self.assertEqual((target / "x").read_text(encoding="utf-8"), "mine")
            self.assertEqual(len(notes), 1)

    def test_links_in_the_template_are_not_copied(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / "s", Path(tmp) / "t"
            (source / "rules").mkdir(parents=True)
            (Path(tmp) / "private.md").write_text("private", encoding="utf-8")
            (source / "rules" / "extra.md").symlink_to(Path(tmp) / "private.md")
            plan = install_files.plan(source, target, ["rules"])
            install_files.apply(plan)
            self.assertEqual([c.action for c in plan], ["source link"])
            self.assertFalse((target / "rules" / "extra.md").exists())


class SettingsFilesTest(unittest.TestCase):
    def test_an_entry_for_the_same_variable_is_kept(self) -> None:
        notes: list[str] = []
        current = {"envVars": [{"name": "GITHUB_TOKEN", "mode": "mask"}]}
        merged = merge(
            current, {"envVars": [{"name": "GITHUB_TOKEN", "mode": "deny"}, {"name": "X", "mode": "deny"}]}, "", notes
        )
        self.assertEqual([item["mode"] for item in merged["envVars"]], ["mask", "deny"])
        self.assertTrue(notes[0].startswith("keep envVars"))

    def test_a_backup_never_replaces_an_existing_file_or_link(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(settings_files.time, "strftime", return_value="T"):
            settings = Path(tmp) / "settings.json"
            settings.write_text("{}", encoding="utf-8")
            outside = Path(tmp) / "outside"
            outside.write_text("keep", encoding="utf-8")
            (Path(tmp) / "settings.json.bak-T").symlink_to(outside)
            made = backup(settings)
            self.assertEqual((made.name, outside.read_text(encoding="utf-8")), ("settings.json.bak-T-1", "keep"))


if __name__ == "__main__":
    unittest.main()
