"""The .gitignore entries a project needs for the template: which are missing, adding them, checking them."""

from __future__ import annotations

import fnmatch
from pathlib import Path

from env_samples import MARKER, SAMPLES, sample_lines
from git_ignore import check_ignore, git_names

GITIGNORE = [
    ".claude/settings.local.json",
    ".claude/settings.json.bak-*",
    "CLAUDE.local.md",
    ".env",
    ".env.*",
    ".cache/",
    "__pycache__/",
]


def missing_ignores(path: Path, repository: Path) -> list[str]:
    """The template's .gitignore entries that ``path`` lacks, with the lines that keep today's samples visible.

    Those lines always follow ".env.*", also where the file has the same line further up:
    git goes by the last line that matches.
    """
    present = {line.strip() for line in path.read_text(encoding="utf-8").splitlines()} if path.exists() else set()
    missing = [line for line in GITIGNORE if line not in present]
    return missing + (sample_lines(repository) if ".env.*" in missing else [])


def not_ignored(repository: Path, pending: list[str]) -> list[str]:
    """Warn about entries git would still track, asking git itself (a later ``!`` line wins).

    ``pending`` are entries not written yet; they are left out. Without git, nothing is checked.
    """
    samples = {entry: _sample(entry) for entry in GITIGNORE if entry not in pending}
    ignored = check_ignore(repository, list(samples.values()))
    if ignored is None:  # not a git checkout
        return []
    found = [f"warning: git does not ignore {entry} here (a later '!' line, perhaps); it could be committed"
             for entry, sample in samples.items() if sample not in ignored]  # fmt: skip
    return found + _tracked_anyway(repository)


def unshared(repository: Path, installed: list[Path]) -> list[str]:
    """Warn about installed files that git would not commit: a clone would lack them.

    Files git already tracks are left out, since ignoring does not stop their commits.
    """
    ignored = sorted(check_ignore(repository, [str(path) for path in installed], index=True) or ())
    if not ignored:
        return []
    others = f" and {len(ignored) - 1} more" if len(ignored) > 1 else ""
    return [f"warning: git ignores {ignored[0]}{others}, so a clone would lack them (the shared settings,"
            " or files those settings run); change the .gitignore or add them with 'git add -f'"]  # fmt: skip


def _tracked_anyway(repository: Path) -> list[str]:
    """Files git tracks although the template's entries ignore them: ignoring does not stop their commits."""
    tracked = git_names(repository, ["ls-files", "-z", "--cached", "--ignored", "--exclude-standard"])
    ours = [
        name
        for name in tracked
        if name.rsplit("/", 1)[-1] not in SAMPLES and any(_matches(entry, name) for entry in GITIGNORE)
    ]
    return [f"warning: git tracks {name} although it should be ignored; 'git rm --cached {name}' stops that"
            for name in ours]  # fmt: skip


def _matches(entry: str, path: str) -> bool:
    """A plain reading of the template's entries (no ``!`` lines), enough to name the tracked files they cover."""
    if entry.endswith("/"):
        return f"/{entry}" in f"/{path}"
    if "/" in entry:
        return fnmatch.fnmatchcase(path, entry)
    return fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], entry)


def _sample(entry: str) -> str:
    """A path the entry should match: a file in a folder entry, a name for a ``*`` pattern."""
    return entry.replace("*", "local") + ("sample" if entry.endswith("/") else "")


def append_ignores(path: Path, lines: list[str]) -> None:
    """Append ``lines`` to a .gitignore under a comment, keeping its bytes and line endings."""
    old = path.read_bytes() if path.exists() else b""
    end = b"\r\n" if b"\r\n" in old else b"\n"
    block = [b"", MARKER.encode(), *(line.encode() for line in lines), b""]
    with path.open("ab") as handle:  # append in place: no rewrite of what is there
        handle.write((end if old and not old.endswith(b"\n") else b"") + end.join(block))
