"""Rules for git commands that discard local work: checkout and restore of paths,
reset --hard, clean -f, switch with force, rm, and dropping stashes.
"""

from __future__ import annotations

from typing import Callable

from guard.git_options import flags as _flags
from guard.model import ALLOWED, Verdict, ask


def _reset(args: tuple[str, ...]) -> Verdict:
    return ask("git reset --hard discards uncommitted work") if "--hard" in args else ALLOWED


def _clean(args: tuple[str, ...]) -> Verdict:
    flags = _flags(args)
    if flags & {"-n", "--dry-run"} or not flags & {"-f", "--force"}:
        return ALLOWED
    return ask("git clean -f deletes untracked files for good")


def _checkout(args: tuple[str, ...]) -> Verdict:
    if "--" in args or "." in args or _flags(args) & {"-f", "--force"}:
        return ask("git checkout of paths or with --force discards local changes")
    values = {i + 1 for i, arg in enumerate(args) if arg in ("-b", "-B", "--orphan")}  # new branch names
    names = [arg for i, arg in enumerate(args) if not arg.startswith("-") and i not in values]
    # A branch takes one name; more names, or a name that looks like a file, are paths to overwrite.
    if len(names) > 1 or any(_looks_like_file(name) for name in names):
        return ask("git checkout of paths discards local changes to them")
    return ALLOWED


def _looks_like_file(name: str) -> bool:
    """A name that cannot be a branch (no ref starts with a dot) or reads like a file."""
    base = name.rsplit("/", 1)[-1]
    return name.startswith(".") or ("." in base.strip(".") and not base[:1].isdigit())


def _restore(args: tuple[str, ...]) -> Verdict:
    flags = _flags(args)
    if flags & {"-S", "--staged"} and not flags & {"-W", "--worktree"}:
        return ALLOWED
    return ask("git restore discards changes in the working tree")


def _switch(args: tuple[str, ...]) -> Verdict:
    if _flags(args) & {"-f", "--force", "--discard-changes", "-C", "--force-create"}:
        return ask("git switch with force discards local changes or resets a branch")
    return ALLOWED


def _rm(args: tuple[str, ...]) -> Verdict:
    flags = _flags(args)
    paths = [arg for arg in args if not arg.startswith("-")]
    if flags & {"-r"} and any(path in (".", "./", "*", ":/") for path in paths):
        return ask("git rm -r on the whole tree deletes every tracked file")
    if flags & {"-f", "--force"} and not flags & {"--cached"}:
        return ask("git rm -f deletes files together with their uncommitted changes")
    return ALLOWED


def _stash(args: tuple[str, ...]) -> Verdict:
    return ask("git stash drop/clear loses stashed work") if args[:1] in (("drop",), ("clear",)) else ALLOWED


LOCAL_RULES: dict[str, Callable[[tuple[str, ...]], Verdict]] = {
    "reset": _reset,
    "clean": _clean,
    "checkout": _checkout,
    "restore": _restore,
    "switch": _switch,
    "rm": _rm,
    "stash": _stash,
}
