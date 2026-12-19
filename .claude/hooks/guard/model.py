"""Shared types for the Bash guard: decision levels, verdicts and context.

The guard never touches the filesystem while deciding. Everything it needs to
know about the machine (project root, working directory, home, temp dirs) is
passed in through ``Context`` so the policy can be tested deterministically.
"""

from __future__ import annotations

import enum
from collections.abc import Iterable
from dataclasses import dataclass, replace


class Level(enum.IntEnum):
    """How the hook answers. Higher values win when findings are combined."""

    ALLOW = 0
    ASK = 1
    DENY = 2


@dataclass(frozen=True)
class Verdict:
    """A decision together with the reason shown to Claude and the user."""

    level: Level
    reason: str = ""


ALLOWED = Verdict(Level.ALLOW)


def ask(reason: str) -> Verdict:
    """Build a verdict that sends the call to the permission prompt."""
    return Verdict(Level.ASK, reason)


def deny(reason: str) -> Verdict:
    """Build a verdict that blocks the call."""
    return Verdict(Level.DENY, reason)


def strongest(verdicts: Iterable[Verdict]) -> Verdict:
    """The most restrictive verdict; the first one wins a tie."""
    return max(verdicts, key=lambda verdict: verdict.level, default=ALLOWED)


def capped(verdict: Verdict, limit: Level) -> Verdict:
    """Lower ``verdict`` to ``limit`` when it is stricter than that."""
    return Verdict(limit, verdict.reason) if verdict.level > limit else verdict


@dataclass(frozen=True)
class Context:
    """Where the command runs. An empty ``cwd`` means it cannot be known."""

    project_dir: str
    cwd: str
    home: str
    temp_dirs: tuple[str, ...] = ()
    tmpdir: str = ""  # the value of TMPDIR, when it is set
    project_real: str = ""  # the project's path with links resolved (/private/tmp/x for /tmp/x on macOS)

    def with_cwd(self, cwd: str) -> Context:
        """Return a copy after a ``cd`` to ``cwd`` (empty when unknown)."""
        return replace(self, cwd=cwd)
