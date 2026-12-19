"""The .gitignore entries a project needs for the template: which are missing, adding them, checking them."""

from __future__ import annotations

import fnmatch
import re
import subprocess
from pathlib import Path

GITIGNORE = [
    ".claude/settings.local.json",
    ".claude/settings.json.bak-*",
    "CLAUDE.local.md",
    ".env",
    ".env.*",
    ".cache/",
    "__pycache__/",
]
# Samples meant to be committed. ".env.*" would hide them, so those git shows today are re-included,
# each by its own path: a pattern without a folder would also lift samples the repository ignores elsewhere.
SAMPLES = [".env.example", ".env.sample"]


def missing_ignores(path: Path, repository: Path) -> list[str]:
    """The template's .gitignore entries that ``path`` lacks, with ``!`` lines that keep today's samples visible.

    ".env.*" matches in every folder. A sample at the root is re-included unless the repository
    ignores it now; one in a subfolder only if it exists and git shows it as untracked (a tracked
    file stays tracked whatever the entries say). No other sample is re-included, so a rule such
    as ``service/.env.example`` keeps its effect. Without git, no sample is re-included.
    """
    present = {line.strip() for line in path.read_text(encoding="utf-8").splitlines()} if path.exists() else set()
    missing = [line for line in GITIGNORE if line not in present]
    if ".env.*" not in missing:
        return missing
    ignored_now = _check_ignore(repository, SAMPLES)
    if ignored_now is None:
        return missing
    visible = [name for name in SAMPLES if name not in ignored_now] + _untracked_samples(repository)
    keep = [f"!/{_escaped(name)}" for name in visible]
    return missing + [line for line in keep if line not in present]


def _untracked_samples(repository: Path) -> list[str]:
    """Sample files in subfolders that git lists as untracked and not ignored: ".env.*" would hide them."""
    listed = _git_names(repository, ["ls-files", "-z", "--others", "--exclude-standard"])
    names = (name for name in listed if "/" in name and name.rsplit("/", 1)[-1] in SAMPLES)
    return sorted(name for name in names if "\n" not in name)  # a line break cannot be written as a pattern


def _escaped(name: str) -> str:
    """``name`` as a .gitignore pattern that matches only that path."""
    return re.sub(r"([\\*?\[\]#! ])", r"\\\1", name)


def not_ignored(repository: Path, pending: list[str]) -> list[str]:
    """Warn about entries git would still track, asking git itself (a later ``!`` line wins).

    ``pending`` are entries not written yet; they are left out. Without git, nothing is checked.
    """
    samples = {entry: _sample(entry) for entry in GITIGNORE if entry not in pending}
    ignored = _check_ignore(repository, list(samples.values()))
    if ignored is None:  # not a git checkout
        return []
    found = [f"warning: git does not ignore {entry} here (a later '!' line, perhaps); it could be committed"
             for entry, sample in samples.items() if sample not in ignored]  # fmt: skip
    return found + _tracked_anyway(repository)


def unshared(repository: Path, installed: list[Path]) -> list[str]:
    """Warn about installed files that git would not commit: a clone would lack them.

    Files git already tracks are left out, since ignoring does not stop their commits.
    """
    ignored = sorted(_check_ignore(repository, [str(path) for path in installed], index=True) or ())
    if not ignored:
        return []
    others = f" and {len(ignored) - 1} more" if len(ignored) > 1 else ""
    return [f"warning: git ignores {ignored[0]}{others}, so a clone would lack them (the shared settings,"
            " or files those settings run); change the .gitignore or add them with 'git add -f'"]  # fmt: skip


def _tracked_anyway(repository: Path) -> list[str]:
    """Files git tracks although the template's entries ignore them: ignoring does not stop their commits."""
    tracked = _git_names(repository, ["ls-files", "-z", "--cached", "--ignored", "--exclude-standard"])
    ours = [
        name
        for name in tracked
        if name.rsplit("/", 1)[-1] not in SAMPLES and any(_matches(entry, name) for entry in GITIGNORE)
    ]
    return [f"warning: git tracks {name} although it should be ignored; 'git rm --cached {name}' stops that"
            for name in ours]  # fmt: skip


def _git_names(repository: Path, args: list[str]) -> list[str]:
    """The NUL-separated names a git command prints; empty without git or outside a checkout."""
    try:
        listed = subprocess.run(["git", "-C", str(repository), *args], capture_output=True, text=True)
    except OSError:
        return []
    return [name for name in listed.stdout.split("\0") if name] if listed.returncode == 0 else []


def _check_ignore(repository: Path, paths: list[str], index: bool = False) -> set[str] | None:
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
    block = [b"", b"# Claude Code (from claude-code-template)", *(line.encode() for line in lines), b""]
    with path.open("ab") as handle:  # append in place: no rewrite of what is there
        handle.write((end if old and not old.endswith(b"\n") else b"") + end.join(block))
