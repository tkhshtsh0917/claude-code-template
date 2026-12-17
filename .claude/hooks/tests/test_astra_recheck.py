"""Cases from the Astra re-check of 2026-12-17 (M4 to M9): each once slipped through; the controls must stay allowed."""

from __future__ import annotations

import tempfile
from pathlib import Path

from guard.model import Context
from tests.support import ALLOW, ASK, HOME, VerdictTable


class FindOnDiskTest(VerdictTable):
    """find's narrow names are checked against the protected files that exist."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        project = Path(tmp.name) / "proj"
        for name in (".claude/hooks/guard_bash.py", ".claude/hooks/guard/__pycache__/m.cpython-312.pyc",
                     ".claude/skills/x/SKILL.md", ".claude/settings.json", "src/a.py", "src/a.pyc"):  # fmt: skip
            (project / name).parent.mkdir(parents=True, exist_ok=True)
            (project / name).write_text("", encoding="utf-8")
        self.ctx = Context(
            project_dir=str(project), cwd=str(project), home=HOME, temp_dirs=("/tmp/u",), tmpdir="/tmp/u"
        )

    def test_names_that_reach_protected_files_ask(self) -> None:
        self.check(
            [
                (ASK, "find . -name '*.py' -delete"),
                (ASK, "find . -name 'guard_bash.py' -delete"),
                (ASK, "find . -iname 'skill.md' -delete"),
                (ASK, "find .claude -name 'guard_bash.py' -delete"),
                (ASK, "find .claude/hooks -name '*.py' -delete"),
                (ASK, "find . -delete -name '*.pyc'"),
                (ASK, "find .claude -type f -exec rm {} +"),
            ],
            self.ctx,
        )

    def test_caches_and_other_folders_stay_allowed(self) -> None:
        self.check(
            [
                (ALLOW, "find . -name '*.pyc' -delete"),
                (ALLOW, "find . -type d -name __pycache__ -prune -exec rm -rf {} +"),
                (ALLOW, "find src -name '*.py' -delete"),
                (ALLOW, "find . -name '*.log' -delete"),
                (ALLOW, "find . -name '*.py' -print"),
            ],
            self.ctx,
        )
