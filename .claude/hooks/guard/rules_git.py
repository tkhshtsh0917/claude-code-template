"""Rules for git: rewriting remote history, discarding work, risky config.

Global options such as ``-C path`` are skipped before the subcommand is read,
which is exactly what a plain ``Bash(git push *)`` permission rule misses.
"""

from __future__ import annotations

from typing import Callable

from guard.git_options import BUILTINS, PUSH_LONG, ambiguous, expand_long, runs_commands
from guard.git_options import EXEC_ENV as _EXEC_ENV
from guard.invocation import Invocation
from guard.model import ALLOWED, Verdict, ask, deny, strongest

_GLOBAL_WITH_ARG = frozenset("-C -c --git-dir --work-tree --namespace --super-prefix --config-env".split())
_PUSH_DESTRUCTIVE = frozenset("--force -f --mirror --delete -d --prune".split())
# Environment variables that make pre-commit skip or ignore its hooks.
_HOOK_SKIP_ENV = frozenset(["SKIP", "PRE_COMMIT_ALLOW_NO_CONFIG"])


def check_git(inv: Invocation) -> Verdict:
    """Judge one git invocation: the strictest of its general checks and its subcommand's rule."""
    if inv.name != "git":
        return ALLOWED
    config, sub, args = _split(inv.args)
    verdicts = []
    if any(runs_commands(key) for key in config):
        verdicts.append(ask("git -c sets an option that can run other programs or redefine commands"))
    if set(inv.env_names) & _EXEC_ENV or any(name.startswith("GIT_CONFIG_") for name in inv.env_names):
        verdicts.append(ask("environment variables configure git to run other programs"))
    if sub in ("commit", "push", "merge") and _skips_hooks(sub, args, inv.env_names):
        verdicts.append(ask(f"git {sub} would skip the repository's pre-commit checks"))
    if sub and sub not in BUILTINS:
        verdicts.append(ask(f"git {sub} is an alias or an external command, so what it runs cannot be checked"))

    rule = _RULES.get(sub)
    return strongest([*verdicts, rule(args) if rule else ALLOWED])  # a deny from the rule is never lowered to ask


def _split(args: tuple[str, ...]) -> tuple[set[str], str, tuple[str, ...]]:
    """Return the ``-c`` keys, the subcommand and its arguments."""
    config: set[str] = set()
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] in ("-c", "--config-env") and i + 1 < len(args):
            config.add(args[i + 1].split("=", 1)[0])
        elif args[i].startswith(("--config-env=", "-c")) and args[i] != "-c":
            config.add(args[i].split("=", 2)[1] if args[i].startswith("--") else args[i][2:].split("=", 1)[0])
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
    flags = _flags(args) if sub == "commit" else {arg.split("=", 1)[0] for arg in args if arg.startswith("--")}
    # git accepts a unique prefix of a long option, so --no-veri means --no-verify.
    no_verify = any(flag.startswith("--no-v") and "--no-verify".startswith(flag) for flag in flags)
    return no_verify or (sub == "commit" and "-n" in flags) or bool(_HOOK_SKIP_ENV & set(env_names))


def _push(args: tuple[str, ...]) -> Verdict:
    flags = {expand_long(flag, PUSH_LONG) for flag in _flags(args)}  # --mirr means --mirror
    refspecs = [arg for arg in args if not arg.startswith("-")][1:]
    if flags & _PUSH_DESTRUCTIVE or any(ref.startswith(("+", ":")) for ref in refspecs):
        return deny("force push, mirror push or remote branch deletion rewrites shared history")
    if any(ambiguous(flag, PUSH_LONG, _PUSH_DESTRUCTIVE) for flag in flags):
        return ask("an abbreviated git push option could mean --force, --mirror, --delete or --prune")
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
    values = {i + 1 for i, arg in enumerate(args) if arg in ("-b", "-B", "--orphan")}  # new branch names
    names = [arg for i, arg in enumerate(args) if not arg.startswith("-") and i not in values]
    # A branch takes one name; more names, or a name that looks like a file, are paths to overwrite.
    if len(names) > 1 or any(_looks_like_file(name) for name in names):
        return ask("git checkout of paths discards local changes to them")
    return ALLOWED


def _looks_like_file(name: str) -> bool:
    base = name.rsplit("/", 1)[-1]
    return name.startswith(("./", "../")) or ("." in base.strip(".") and not base[:1].isdigit())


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
    keys = [arg for arg in args if not arg.startswith("-")]
    if keys[:1] == ["set"]:  # git config set <key> <value> (git 2.46+)
        keys = keys[1:]
    return ask("git config sets an option that can run other programs") if runs_commands(keys[0]) else ALLOWED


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
