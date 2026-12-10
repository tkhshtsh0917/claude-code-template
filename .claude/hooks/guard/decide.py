"""Combine the rules into one verdict for a Bash command string.

Every simple command is checked, including the ones inside command
substitutions, ``bash -c`` scripts, ``eval`` and here-documents fed to a
shell. ``cd`` is followed so that relative paths are judged where they will
actually be resolved. Anything that cannot be analysed asks.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from itertools import groupby

from guard.downloads import runs_downloaded, written_files
from guard.invocation import SHELLS, Invocation, resolve
from guard.model import Context, Verdict, ask, deny, strongest
from guard.paths import expand
from guard.rules_exec import DOWNLOADERS, check_exec, is_interpreter
from guard.rules_files import check_files
from guard.rules_git import check_git
from guard.rules_publish import check_publish
from guard.rules_writes import check_writes
from guard.scanner import MAX_DEPTH, PLACEHOLDER, Command, parse, substitutions
from guard.scripts import shell_script


def decide(command: str, ctx: Context) -> Verdict:
    """The verdict for ``command`` run in ``ctx``."""
    try:
        return _evaluate(parse(command), ctx, depth=0)
    except ValueError as exc:
        return ask(f"the command could not be analysed safely ({exc})")


def _evaluate(commands: list[Command], ctx: Context, depth: int) -> Verdict:
    if depth > MAX_DEPTH:
        return ask("nested shell commands are too deep to analyse")

    verdicts = [_pipelines(commands, ctx, depth)]
    downloaded: set[str] = set()
    sizes = Counter(command.pipeline for command in commands)
    outer, group = ctx, 0
    for command in commands:
        if command.subshell != group:  # entering or leaving a ( ... ) group: its cd does not leak
            ctx, group = outer, command.subshell
        if command.inner:
            verdicts.append(_evaluate(command.inner, ctx, depth + 1))
        if command.heredoc and command.heredoc_expands:
            verdicts.append(_evaluate(substitutions(command.heredoc, depth), ctx, depth + 1))
        inv = resolve(command.words)
        if inv is None:
            continue

        if not (command.background or sizes[command.pipeline] > 1):  # those run in a subshell
            ctx = _after_cd(inv, ctx)
            outer = outer if group else ctx
        verdicts += [check_files(inv, ctx), check_git(inv), check_publish(inv), check_exec(inv)]
        verdicts += [check_writes(inv, ctx)]
        verdicts += [_nested_script(inv, ctx, depth), _program_name(inv)]
        if is_interpreter(inv.name) and _downloads(command.inner):
            verdicts.append(deny(f"{inv.name} would run code downloaded in a substitution"))
        if runs_downloaded(inv, command.words, downloaded):
            verdicts.append(deny(f"{inv.name} would run a file downloaded earlier in this command"))
        downloaded |= written_files(inv, command.words)
    return strongest(verdicts)


def _program_name(inv: Invocation) -> Verdict:
    if inv.name.startswith("$") or PLACEHOLDER in inv.name:
        return ask(f"the program to run comes from a variable ({inv.name})")
    return strongest([])


def _pipelines(commands: list[Command], ctx: Context, depth: int) -> Verdict:
    """Downloads piped into an interpreter, and here-documents fed to a shell."""
    verdicts = []
    for _, group in groupby(commands, key=lambda command: command.pipeline):
        members = list(group)
        names = [inv.name if inv else "" for inv in (resolve(c.words) for c in members)]
        for i, name in enumerate(names):
            if name in DOWNLOADERS and any(is_interpreter(later) for later in names[i + 1 :]):
                verdicts.append(deny(f"piping {name} output into an interpreter runs unreviewed code"))

        if any(name in SHELLS for name in names):
            for body in (c.heredoc for c in members if c.heredoc):
                verdicts.append(_evaluate(parse(body, depth + 1), ctx, depth + 1))
    return strongest(verdicts)


def _nested_script(inv: Invocation, ctx: Context, depth: int) -> Verdict:
    script = shell_script(inv.name, inv.args, inv.herestring)
    if not script:
        return strongest([])
    return _evaluate(parse(script, depth + 1), ctx, depth + 1)


def _downloads(commands: list[Command]) -> bool:
    return any(inv is not None and inv.name in DOWNLOADERS for inv in map(_resolve, _walk(commands)))


def _walk(commands: list[Command]) -> Iterator[Command]:
    for command in commands:
        yield command
        yield from _walk(command.inner)


def _resolve(command: Command) -> Invocation | None:
    return resolve(command.words)


def _after_cd(inv: Invocation, ctx: Context) -> Context:
    """Follow ``cd``/``pushd``; an unknowable destination makes ``cwd`` empty."""
    if inv.name not in ("cd", "pushd"):
        return ctx
    targets = [arg for arg in inv.args if not arg.startswith("-")]
    if "-" in inv.args:
        return ctx.with_cwd("")
    return ctx.with_cwd(expand(targets[0] if targets else "~", ctx) or "")
