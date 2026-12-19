"""Bring a repository's .claude/hooks/ in line with the template's (install_project.py --update).

The hooks are the template's own code: projects are not expected to change them, and an
old copy keeps the gaps that later versions closed. So an update replaces the files that
differ, adds the missing ones and removes the ones the template no longer has, and the
guard's entry in the settings is registered afresh. It runs only in a git checkout that
tracks every hook file (none ignored) and has no uncommitted changes to them, so every
change shows in ``git diff`` and can be undone.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import install_files

HOOKS = Path(".claude") / "hooks"
# Every command the template has registered for the guard. Only these hook items are
# replaced; other hooks, including others in the same matcher group, are kept.
GUARD_COMMANDS = frozenset({'python3 -I "${CLAUDE_PROJECT_DIR}"/.claude/hooks/guard_bash.py'})


def problems(repository: Path) -> list[str]:
    """Reasons the hooks of ``repository`` cannot be updated safely; empty when they can."""
    if install_files.through_link(repository, HOOKS):
        return [f"{repository / HOOKS} is or lies under a symbolic link; update it by hand"]
    present = sorted((repository / HOOKS).rglob("*")) if (repository / HOOKS).is_dir() else []
    linked = [path for path in present if path.is_symlink()]
    if linked:
        return [f"{linked[0]} is a symbolic link; update the hooks by hand"]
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
        ["git", "-C", str(repository), "ls-files", "-v", "-z", "--", str(HOOKS)], capture_output=True, text=True
    )
    entries = [entry for entry in listed.stdout.split("\0") if entry]
    hidden = [entry[2:] for entry in entries if entry[:1].islower() or entry[:1] == "S"]
    if hidden:
        # assume-unchanged (lower-case tag) or skip-worktree (S): git would not show local edits.
        return [f"{hidden[0]} is marked assume-unchanged or skip-worktree, so git cannot show its local edits"]
    tracked = {entry[2:] for entry in entries}
    present = (repository / HOOKS).rglob("*") if (repository / HOOKS).is_dir() else []
    for path in sorted(present):
        relative = str(path.relative_to(repository))
        if path.is_file() and not install_files.skipped(path) and relative not in tracked:
            return [f"{relative} is not tracked by git (ignored or never committed), so the change could not be undone"]
    return []


def plan(copies: list[install_files.Copy], repository: Path, root: Path) -> tuple[list[install_files.Copy], list[Path]]:
    """Mark the hook files that differ for replacement, and list the repository's hook files the template lacks."""
    marked = [
        _replace(copy) if copy.action == "conflict" and in_hooks(copy.target, repository) else copy for copy in copies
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
        os.chmod(tmp, _mode(copy))
        os.replace(tmp, copy.target)  # replaces the name itself, never a file a link points to
    for path in extra:
        path.unlink()


def _mode(copy: install_files.Copy) -> int:
    """The template's execute bits on the existing file's read and write bits, which are never widened."""
    current = copy.target.stat().st_mode & 0o666 if copy.target.exists() else 0o644
    return current | (copy.source.stat().st_mode & 0o111 & (current & 0o444) >> 2)  # execute only where readable


def without_guard(settings: Any) -> Any:
    """``settings`` without the hook items that run the template's guard, so its current item replaces them.

    Other hook items stay, with their matcher; a group left empty is dropped.
    """
    if not isinstance(settings, dict) or not isinstance(settings.get("hooks"), dict):
        return settings
    entries = settings["hooks"].get("PreToolUse")
    if not isinstance(entries, list):
        return settings
    kept = []
    for entry in entries:
        hooks = entry.get("hooks") if isinstance(entry, dict) else None
        if not isinstance(hooks, list):
            kept.append(entry)
            continue
        others = [hook for hook in hooks if not _is_guard(hook)]
        if others:
            kept.append({**entry, "hooks": others} if len(others) < len(hooks) else entry)
    return {**settings, "hooks": {**settings["hooks"], "PreToolUse": kept}}


def _is_guard(hook: Any) -> bool:
    return isinstance(hook, dict) and hook.get("command") in GUARD_COMMANDS


def _replace(copy: install_files.Copy) -> install_files.Copy:
    return install_files.Copy(copy.source, copy.target, "replace", copy.root)


def in_hooks(target: Path, repository: Path) -> bool:
    """True if ``target`` lies in the repository's .claude/hooks/ (not merely under some folder named hooks)."""
    return target.relative_to(repository).parts[:2] == HOOKS.parts


def same_file_clash(copies: list[install_files.Copy], extra: list[Path]) -> str:
    """An extra file that is the same file as a shipped one, as on a case-insensitive file system; else ''.

    Removing it would remove the hook itself.
    """
    targets = [copy.target for copy in copies if copy.target.exists()]
    for path in extra:
        for target in targets:
            if os.path.samefile(path, target):
                return f"{path.name} and {target.name} are the same file here (as on a file system that ignores case)"
    return ""


def _first_link(hooks: Path) -> Path | None:
    """A symbolic link at ``hooks``, above it up to the template's root, or anywhere inside it."""
    for path in (hooks.parent, hooks):
        if path.is_symlink():
            return path
    for folder, folders, files in os.walk(hooks):  # does not walk into linked folders
        for name in sorted(folders + files):
            if os.path.islink(os.path.join(folder, name)):
                return Path(folder, name)
    return None


def works(root: Path, repository: Path) -> str:
    """Why the template's guard cannot start, or '' when it answers a harmless command.

    A partial copy of the template could lack a module; registering the guard then would
    run whatever file the repository has under that name, or nothing. The guard is started
    even for a plan without ``--write``, so it is not started when a link is among its files.
    """
    event = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "true"},
             "cwd": str(repository)}  # fmt: skip
    guard = root / HOOKS / "guard_bash.py"
    linked = _first_link(root / HOOKS)
    if linked:  # never started: a link could lead to code that is not the template's
        return f"{linked} is a symbolic link"
    if not guard.is_file():
        return f"{guard} is missing"
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-B", str(guard)], input=json.dumps(event), capture_output=True, text=True, timeout=30,
            env={**os.environ, "CLAUDE_PROJECT_DIR": str(repository)},
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"{guard} did not run ({type(exc).__name__})"
    return "" if done.returncode == 0 else f"{guard} failed: {done.stderr.strip().splitlines()[-1:] or done.returncode}"
