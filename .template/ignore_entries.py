"""The .gitignore entries a project needs for the template: which are missing, adding them, checking them."""

from __future__ import annotations

import subprocess
from pathlib import Path

GITIGNORE = [
    ".claude/settings.local.json",
    ".claude/settings.json.bak-*",
    "CLAUDE.local.md",
    ".cache/",
    "__pycache__/",
]


def missing_ignores(path: Path) -> list[str]:
    """The template's .gitignore entries that ``path`` lacks."""
    present = {line.strip() for line in path.read_text(encoding="utf-8").splitlines()} if path.exists() else set()
    return [line for line in GITIGNORE if line not in present]


def not_ignored(repository: Path, pending: list[str]) -> list[str]:
    """Warn about entries git would still track, asking git itself (a later ``!`` line wins).

    ``pending`` are entries not written yet; they are left out. Without git, nothing is checked.
    """
    samples = {entry: _sample(entry) for entry in GITIGNORE if entry not in pending}
    try:
        found = subprocess.run(
            ["git", "-C", str(repository), "check-ignore", "--no-index", "--stdin", "-z"],
            input="\0".join(samples.values()) + "\0", capture_output=True, text=True,
        )  # fmt: skip
    except OSError:
        return []
    if found.returncode not in (0, 1):  # not a git checkout
        return []
    ignored = set(found.stdout.split("\0"))
    return [f"warning: git does not ignore {entry} here (a later '!' line, perhaps); it could be committed"
            for entry, sample in samples.items() if sample not in ignored]  # fmt: skip


def _sample(entry: str) -> str:
    """A path the entry should match: a file in a folder entry, a name for a ``*`` pattern."""
    return entry.replace("*", "sample") + ("sample" if entry.endswith("/") else "")


def append_ignores(path: Path, lines: list[str]) -> None:
    """Append ``lines`` to a .gitignore under a comment, keeping its bytes and line endings."""
    old = path.read_bytes() if path.exists() else b""
    end = b"\r\n" if b"\r\n" in old else b"\n"
    block = [b"", b"# Claude Code (from claude-code-template)", *(line.encode() for line in lines), b""]
    with path.open("ab") as handle:  # append in place: no rewrite of what is there
        handle.write((end if old and not old.endswith(b"\n") else b"") + end.join(block))
