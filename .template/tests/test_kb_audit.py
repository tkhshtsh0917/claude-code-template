"""The vault audit must find broken links, orphans and front matter problems without reading hidden folders."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.support import KB_SCRIPTS, importable

importable(KB_SCRIPTS)

from kb_audit import audit, split_front_matter  # noqa: E402

NOTES = {
    "index.md": "---\ntags: [home]\n---\nSee [[Alpha]], [[projects/beta|Beta]], ![[diagram.png]] and [[#Top]].\n",
    "Alpha.md": "---\ntags: [a]\n---\nBack to [[index]]. Broken: [[Gamma]]. Code `[[NotALink]]`.\n",
    "projects/beta.md": "No front matter, links to [[alpha#Section]].\n",
    "lonely.md": "---\ntags: [x]\n---\nNobody links here.\n",
    "empty.md": "---\ntags: [x]\n---\n\n",
    "broken-meta.md": "---\ntags: [x]\nNo closing line.\n",
    "archive/Alpha.md": "---\ntags: [old]\n---\nAn older alpha.\n",
    ".obsidian/plugins/x/data.json": '{"token": "must not be read"}',
    "diagram.png": "",
}


class AuditTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = Path(self.tmp.name)
        for name, text in NOTES.items():
            path = self.vault / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.report = audit(self.vault, ["tags"])

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_only_missing_targets_are_broken(self) -> None:
        self.assertEqual([b["target"] for b in self.report["broken_links"]], ["Gamma"])

    def test_orphans_ambiguous_and_empty(self) -> None:
        self.assertIn("lonely.md", self.report["orphans"])
        self.assertNotIn("Alpha.md", self.report["orphans"])
        self.assertEqual(sorted(self.report["ambiguous_names"]["alpha"]), ["Alpha.md", "archive/Alpha.md"])
        self.assertIn("empty.md", self.report["empty"])

    def test_front_matter_problems(self) -> None:
        problems = {(f["note"], f["problem"]) for f in self.report["front_matter"]}
        self.assertIn(("broken-meta.md", "unterminated front matter"), problems)
        self.assertIn(("broken-meta.md", "missing tags"), problems)
        self.assertIn(("projects/beta.md", "missing tags"), problems)
        self.assertEqual(len(problems), 3)

    def test_unterminated_front_matter_is_detected(self) -> None:
        self.assertEqual(split_front_matter("---\nkey: 1\nbody")[0], "")
        self.assertIsNone(split_front_matter("plain text")[0])

    def test_hidden_folders_are_not_counted(self) -> None:
        self.assertEqual(self.report["notes"], 7)

    def test_refuses_a_folder_that_is_not_a_vault(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            command = [sys.executable, "-I", str(KB_SCRIPTS / "kb_audit.py"), tmp]
            done = subprocess.run(command, capture_output=True, text=True, timeout=30)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("no .obsidian folder", done.stderr)


if __name__ == "__main__":
    unittest.main()
