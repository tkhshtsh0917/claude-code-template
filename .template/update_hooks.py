"""Bring a repository's .claude/hooks/ in line with the template's (install_project.py --update).

The hooks are the template's own code: projects are not expected to change them, and an
old copy keeps the gaps that later versions closed. So an update replaces the files that
differ, adds the missing ones and removes the ones the template no longer has, and the
guard's entry in the settings is registered afresh. It runs only in a git checkout that
tracks every hook file (none ignored) and has no uncommitted changes to them, so every
change shows in ``git diff`` and can be undone.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import install_files

HOOKS = Path(".claude") / "hooks"
GUARD = "guard_bash.py"


def problems(repository: Path) -> list[str]:
    """Reasons the hooks of ``repository`` cannot be updated safely; empty when they can."""
    if install_files.through_link(repository, HOOKS):
        return [f"{repository / HOOKS} is or lies under a symbolic link; update it by hand"]
    try:
        status = subprocess.run(
            ["git", "-C", str(repository), "status", "--porcelain", "--", str(HOOKS)],
            capture_output=True,
            text=True,
        )
    except OSError:
        return ["git is not available; --update needs it, so the changes can be reviewed and undone"]
    if status.returncode != 0:
        return [f"{repository} is not a git checkout; --update needs one, so the changes can be reviewed and undone"]
    if status.stdout.strip():
        return [f"{repository / HOOKS} has uncommitted or untracked changes; commit or discard them first"]
    return _ignored(repository)


def _ignored(repository: Path) -> list[str]:
    """Hook files git does not track, such as ignored ones: git status does not show them, and git could not restore them."""
    listed = subprocess.run(
        ["git", "-C", str(repository), "ls-files", "-z", "--", str(HOOKS)], capture_output=True, text=True
    )
    tracked = set(listed.stdout.split("\0"))
    present = (repository / HOOKS).rglob("*") if (repository / HOOKS).is_dir() else []
    for path in sorted(present):
        relative = str(path.relative_to(repository))
        if path.is_file() and not install_files.skipped(path) and relative not in tracked:
            return [f"{relative} is not tracked by git (ignored or never committed), so the change could not be undone"]
    return []


def plan(copies: list[install_files.Copy], repository: Path, root: Path) -> tuple[list[install_files.Copy], list[Path]]:
    """Mark the hook files that differ for replacement, and list the repository's hook files the template lacks."""
    marked = [
        _replace(copy) if copy.action == "conflict" and _in_hooks(copy.target, repository) else copy for copy in copies
    ]
    shipped = {copy.target for copy in copies}
    present = (repository / HOOKS).rglob("*") if (repository / HOOKS).is_dir() else []
    extra = sorted(p for p in present if p.is_file() and p not in shipped and not install_files.skipped(p))
    return marked, extra


def describe(copies: list[install_files.Copy], extra: list[Path]) -> list[str]:
    return [f"replace {c.target}" for c in copies if c.action == "replace"] + [f"remove {path}" for path in extra]


def apply(copies: list[install_files.Copy], extra: list[Path]) -> None:
    """Replace the marked files (never through a link) and remove the extra ones."""
    for copy in copies:
        if copy.action != "replace":
            continue
        if install_files.through_link(copy.root, copy.target.relative_to(copy.root)):
            raise RuntimeError(f"{copy.target} became a link; nothing more was changed")
        fd, tmp = tempfile.mkstemp(dir=str(copy.target.parent), prefix=".update-")
        with os.fdopen(fd, "wb") as handle:
            handle.write(copy.source.read_bytes())
        os.chmod(tmp, copy.source.stat().st_mode & 0o777)
        os.replace(tmp, copy.target)  # replaces the name itself, never a file a link points to
    for path in extra:
        path.unlink()


def without_guard(settings: Any) -> Any:
    """``settings`` without the PreToolUse entries that run the guard, so the template's entry replaces them."""
    if not isinstance(settings, dict) or not isinstance(settings.get("hooks"), dict):
        return settings
    entries = settings["hooks"].get("PreToolUse")
    if not isinstance(entries, list):
        return settings
    kept = [entry for entry in entries if not _runs_guard(entry)]
    return {**settings, "hooks": {**settings["hooks"], "PreToolUse": kept}}


def _runs_guard(entry: Any) -> bool:
    hooks = entry.get("hooks") if isinstance(entry, dict) else None
    return isinstance(hooks, list) and any(
        GUARD in str(hook.get("command", "")) for hook in hooks if isinstance(hook, dict)
    )


def _replace(copy: install_files.Copy) -> install_files.Copy:
    return install_files.Copy(copy.source, copy.target, "replace", copy.root)


def _in_hooks(target: Path, repository: Path) -> bool:
    return target.relative_to(repository).parts[:2] == HOOKS.parts
