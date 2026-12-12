"""Shared paths for the tests of the template's own code.

``TEMPLATE_CLAUDE_DIR`` points the tests at another copy of the template's
``.claude`` folder (useful when checking a change before it is put in place).
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLAUDE_DIR = Path(os.environ.get("TEMPLATE_CLAUDE_DIR") or ROOT / ".claude")
USER_DIR = ROOT / ".template" / "user"
