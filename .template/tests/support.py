"""Shared paths for the tests of the template's scripts.

The scripts live in the template's ``.claude`` directory, which projects copy.
``TEMPLATE_CLAUDE_DIR`` points the tests at another copy of that directory
(useful when checking a change before it is put in place).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLAUDE_DIR = Path(os.environ.get("TEMPLATE_CLAUDE_DIR") or ROOT / ".claude")
PAPER_SCRIPTS = CLAUDE_DIR / "skills" / "paper-survey" / "scripts"
EVALUATION_SCRIPTS = CLAUDE_DIR / "skills" / "evaluation-design" / "scripts"
USER_DIR = ROOT / ".template" / "user"
KNOWLEDGE_SCRIPTS = USER_DIR / "skills" / "knowledge-maintenance" / "scripts"


def importable(directory: Path) -> None:
    """Let the tests import modules from ``directory``."""
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
