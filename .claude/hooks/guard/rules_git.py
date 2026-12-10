"""Rules for git: rewriting remote history, discarding work, risky config.

Global options such as ``-C path`` are skipped before the subcommand is read,
which is exactly what a plain ``Bash(git push *)`` permission rule misses.
"""

from __future__ import annotations

from typing import Callable

from guard.invocation import Invocation
from guard.model import ALLOWED, Verdict, ask, deny

_GLOBAL_WITH_ARG = frozenset("-C -c --git-dir --work-tree --namespace --super-prefix --config-env".split())
_EXEC_CONFIG = ("core.hookspath", "core.fsmonitor", "core.sshcommand", "core.pager", "core.editor")
_PUSH_DESTRUCTIVE = frozenset("--force -f --mirror --delete -d --prune".split())
# Environment variables that make pre-commit skip or ignore its hooks.
_HOOK_SKIP_ENV = frozenset(["SKIP", "PRE_COMMIT_ALLOW_NO_CONFIG"])


def check_git(inv: Invocation) -> Verdict:
    """Judge one git invocation."""
    if inv.name != "git":
        return ALLOWED
    config, sub, args = _split(inv.args)
    if any(key.lower().startswith(_EXEC_CONFIG) for key in config):
        return ask("git -c sets an option that runs arbitrary commands")
    if sub in ("commit", "push", "merge") and _skips_hooks(sub, args, inv.env_names):
        return ask(f"git {sub} would skip the repository's pre-commit checks")

    rule = _RULES.get(sub)
    return rule(args) if rule else ALLOWED


def _split(args: tuple[str, ...]) -> tuple[set[str], str, tuple[str, ...]]:
    """Return the ``-c`` keys, the subcommand and its arguments."""
    config: set[str] = set()
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] in ("-c", "--config-env") and i + 1 < len(args):
            config.add(args[i + 1].split("=", 1)[0])
        i += 2 if args[i] in _GLOBAL_WITH_ARG else 1
    if i >= len(args):
        return config, "", ()
    return config, args[i], args[i + 1 :]


def _flags(args: tuple[str, ...]) -> set[str]:
    """Long options as written, short option clusters split into ``-x`` flags."""
    flags: set[str] = set()
    for arg in args:
        if arg.startswith("--"):
            flags.add(arg.split("=", 1)[0])
        elif arg.startswith("-") and len(arg) > 1:
            flags.update("-" + letter for letter in arg[1:])
    return flags


def _skips_hooks(sub: str, args: tuple[str, ...], env_names: tuple[str, ...]) -> bool:
    flags = _flags(args) if sub == "commit" else {arg for arg in args if arg.startswith("--")}
    return "--no-verify" in flags or (sub == "commit" and "-n" in flags) or bool(_HOOK_SKIP_ENV & set(env_names))


def _push(args: tuple[str, ...]) -> Verdict:
    flags = _flags(args)
    refspecs = [arg for arg in args if not arg.startswith("-")][1:]
    if flags & _PUSH_DESTRUCTIVE or any(ref.startswith(("+", ":")) for ref in refspecs):
        return deny("force push, mirror push or remote branch deletion rewrites shared history")
    if flags & {"--force-with-lease", "--force-if-includes"}:
        return ask("git push --force-with-lease still rewrites remote history")
    return ask("git push publishes commits; confirm the remote and branch")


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
    return ALLOWED


def _restore(args: tuple[str, ...]) -> Verdict:
    flags = _flags(args)
    if flags & {"-S", "--staged"} and not flags & {"-W", "--worktree"}:
        return ALLOWED
    return ask("git restore discards changes in the working tree")


def _switch(args: tuple[str, ...]) -> Verdict:
    if _flags(args) & {"-f", "--force", "--discard-changes", "-C", "--force-create"}:
        return ask("git switch with force discards local changes or resets a branch")
    return ALLOWED


def _branch(args: tuple[str, ...]) -> Verdict:
    flags = _flags(args)
    if "-D" in flags or (flags & {"-d", "--delete"} and flags & {"-f", "--force"}):
        return ask("git branch -D deletes a branch that may not be merged")
    return ALLOWED


def _config(args: tuple[str, ...]) -> Verdict:
    flags = _flags(args)
    reads = {"--get", "--get-all", "--get-regexp", "--list", "-l", "--show-origin"}
    if flags & reads or not [arg for arg in args if not arg.startswith("-")][1:]:
        return ALLOWED
    if flags & {"--global", "--system"}:
        return ask("git config --global/--system changes settings outside this repository")
    keys = [arg.lower() for arg in args if not arg.startswith("-")]
    return ask("git config sets an option that runs commands") if keys[0].startswith(_EXEC_CONFIG) else ALLOWED


def _stash(args: tuple[str, ...]) -> Verdict:
    return ask("git stash drop/clear loses stashed work") if args[:1] in (("drop",), ("clear",)) else ALLOWED


def _update_ref(args: tuple[str, ...]) -> Verdict:
    return ask("git update-ref -d deletes a ref") if "-d" in args else ALLOWED


def _reflog(args: tuple[str, ...]) -> Verdict:
    return ask("git reflog expire drops recovery points") if args[:1] == ("expire",) else ALLOWED


def _rewrite_history(_args: tuple[str, ...]) -> Verdict:
    return ask("rewriting history is irreversible in practice")


_RULES: dict[str, Callable[[tuple[str, ...]], Verdict]] = {
    "push": _push,
    "reset": _reset,
    "clean": _clean,
    "checkout": _checkout,
    "restore": _restore,
    "switch": _switch,
    "branch": _branch,
    "config": _config,
    "stash": _stash,
    "filter-branch": _rewrite_history,
    "filter-repo": _rewrite_history,
    "update-ref": _update_ref,
    "reflog": _reflog,
}
