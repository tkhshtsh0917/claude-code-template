"""Shared fixtures: a fixed machine layout and a table-driven assertion."""

from __future__ import annotations

import unittest
from collections.abc import Sequence

from guard.decide import decide
from guard.model import Context, Level

PROJECT = "/work/proj"
HOME = "/home/u"
CTX = Context(
    project_dir=PROJECT, cwd=PROJECT, home=HOME, temp_dirs=("/tmp/u", "/tmp", "/private/tmp"), tmpdir="/tmp/u"
)

ALLOW, ASK, DENY = Level.ALLOW, Level.ASK, Level.DENY
Case = tuple[Level, str]


class VerdictTable(unittest.TestCase):
    """Check each ``(expected level, command)`` pair under ``CTX``."""

    def check(self, cases: Sequence[Case], ctx: Context = CTX) -> None:
        for expected, command in cases:
            with self.subTest(command=command):
                verdict = decide(command, ctx)
                self.assertEqual(verdict.level, expected, verdict.reason)
                if expected != ALLOW:
                    self.assertTrue(verdict.reason, "a blocking verdict must explain itself")
