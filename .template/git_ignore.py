"""Ask git which files it ignores or lists, for the installer's checks of a repository's .gitignore."""

from __future__ import annotations

import subprocess
from pathlib import Path


def git_names(repository: Path, args: list[str]) -> list[str]:
    """The NUL-separated names a git command prints; empty without git or outside a checkout."""
    try:
        listed = subprocess.run(["git", "-C", str(repository), *args], capture_output=True, text=True)
    except OSError:
        return []
    return [name for name in listed.stdout.split("\0") if name] if listed.returncode == 0 else []


def check_ignore(repository: Path, paths: list[str], index: bool = False) -> set[str] | None:
    """The ``paths`` that git's ignore rules match; None outside a git checkout.

    Without ``index`` tracked files count too; with it, git leaves out the files it tracks.
    """
    if not paths:
        return set()
    command = ["git", "-C", str(repository), "check-ignore", "--stdin", "-z"] + ([] if index else ["--no-index"])
    try:
        found = subprocess.run(command, input="\0".join(paths) + "\0", capture_output=True, text=True)
    except OSError:
        return None
    if found.returncode not in (0, 1):
        return None
    return {path for path in found.stdout.split("\0") if path}


def decided_by(repository: Path, paths: list[str], lines: dict[int, str]) -> list[str]:
    """The ``paths`` whose fate one of the root .gitignore's ``lines`` decides, as git reports it.

    ``lines`` maps line numbers to patterns. Git names the one line that decides each path (the
    last that matches), so the same pattern written again on another line does not count.
    """
    if not paths or not lines:
        return []
    command = ["git", "-C", str(repository), "check-ignore", "--no-index", "-v", "-z", "--stdin"]
    try:
        done = subprocess.run(command, input="\0".join(paths) + "\0", capture_output=True, text=True)
    except OSError:
        return []
    fields = done.stdout.split("\0")  # source, line number, pattern, path: four fields for each match
    rows = zip(fields[0::4], fields[1::4], fields[2::4], fields[3::4])
    return sorted(
        path
        for source, number, pattern, path in rows
        if source == ".gitignore" and number.isdigit() and lines.get(int(number)) == pattern
    )
