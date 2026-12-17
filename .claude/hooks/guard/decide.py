"""Combine the rules into one verdict for a Bash command string.

Every simple command is checked, including the ones inside command
substitutions, ``bash -c`` scripts, ``eval`` and here-documents fed to a
shell. ``cd`` is followed so that relative paths are judged where they will
actually be resolved; where a ``cd`` may have been skipped, both directories
are judged. Anything that cannot be analysed asks.
"""

from __future__ import annotations

import shlex
from collections import Counter
from collections.abc import Iterator
from itertools import groupby

from guard.cwd import Directories
from guard.downloads import reads_downloaded, runs_downloaded, script_argument, written_files
from guard.invocation import SHELLS, Invocation, resolve
from guard.model import Context, Verdict, ask, deny, strongest
from guard.paths import expand
from guard.rules_exec import DOWNLOADERS, check_exec, is_interpreter
from guard.rules_files import check_files
from guard.rules_git import check_git
from guard.rules_publish import check_publish
from guard.rules_writes import check_writes
from guard.runners import runner_command
from guard.scanner import MAX_DEPTH, PLACEHOLDER, Command, parse, substitutions
from guard.scripts import shell_script


def decide(command: str, ctx: Context) -> Verdict:
    """The verdict for ``command`` run in ``ctx``."""
    try:
        return _evaluate(parse(command), ctx, depth=0)
    except ValueError as exc:
        return ask(f"the command could not be analysed safely ({exc})")


def _evaluate(commands: list[Command], ctx: Context, depth: int, downloaded: set[str] | None = None) -> Verdict:
    """Judge ``commands``; ``downloaded`` collects files fetched anywhere in the whole command string."""
    if depth > MAX_DEPTH:
        return ask("nested shell commands are too deep to analyse")

    downloaded = set() if downloaded is None else downloaded
    verdicts = [_pipelines(commands, ctx, depth, downloaded)]
    sizes = Counter(command.pipeline for command in commands)
    directories = Directories(ctx)
    fed: set[int] = set()  # pipelines in which an earlier stage passes on downloaded content
    for command in commands:
        contexts = directories.enter(command)
        inv = resolve(command.words)
        piped = command.pipeline in fed
        contexts += [_moved(where, inv.directory) for where in contexts] if inv and inv.directory else []
        verdicts += [_judge(command, inv, where, depth, downloaded, piped) for where in contexts]
        if inv is not None:
            verdicts.append(_downloaded_code(inv, command, downloaded, command.pipeline in fed))
            downloaded |= written_files(inv, command.words, downloaded, piped=command.pipeline in fed)
            if inv.name in DOWNLOADERS or reads_downloaded(inv, command.words, downloaded):
                fed.add(command.pipeline)

        subshell = command.background or sizes[command.pipeline] > 1  # a cd there does not last
        directories.leave(command, inv, isolated=subshell)
    return strongest(verdicts)


def _moved(ctx: Context, directory: str) -> Context:
    """``ctx`` in the directory a wrapper starts the program in (``env -C``); unknown when that is unknown.

    The command is judged in both places, since its redirections still apply where the shell is.
    """
    if not ctx.cwd and not directory.startswith(("/", "~")):
        return ctx
    return ctx.with_cwd(expand(directory, ctx) or "")


def _downloaded_code(inv: Invocation, command: Command, downloaded: set[str], piped: bool) -> Verdict:
    """Deny running a file downloaded earlier in this command, or downloaded content piped to an interpreter."""
    if runs_downloaded(inv, command.words, downloaded):
        return deny(f"{inv.name} would run a file downloaded earlier in this command")
    if piped and is_interpreter(inv.name) and script_argument(inv) is None:
        return deny(f"{inv.name} would run downloaded content piped to it")
    return strongest([])


def _judge(
    command: Command, inv: Invocation | None, ctx: Context, depth: int, downloaded: set[str], piped: bool = False
) -> Verdict:
    """The checks on one command that depend on the directory it runs in."""
    verdicts = []
    if command.inner:
        verdicts.append(_evaluate(command.inner, ctx, depth + 1, downloaded))
    if command.heredoc and command.heredoc_expands:
        verdicts.append(_evaluate(substitutions(command.heredoc, depth), ctx, depth + 1, downloaded))
    if inv is None:
        return strongest(verdicts)

    verdicts += [check_files(inv, ctx), check_git(inv), check_publish(inv), check_exec(inv), check_writes(inv, ctx)]
    verdicts += [
        _nested_script(inv, ctx, depth, downloaded),
        _program_name(inv),
        _runner(inv, ctx, depth, downloaded, piped),
    ]
    if is_interpreter(inv.name) and _downloads(command.inner):
        verdicts.append(deny(f"{inv.name} would run code downloaded in a substitution"))
    return strongest(verdicts)


def _program_name(inv: Invocation) -> Verdict:
    if inv.name.startswith("$") or PLACEHOLDER in inv.name:
        return ask(f"the program to run comes from a variable ({inv.name})")
    return strongest([])


def _pipelines(commands: list[Command], ctx: Context, depth: int, downloaded: set[str]) -> Verdict:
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
                verdicts.append(_evaluate(parse(body, depth + 1), ctx, depth + 1, downloaded))
    return strongest(verdicts)


def _nested_script(inv: Invocation, ctx: Context, depth: int, downloaded: set[str]) -> Verdict:
    script = shell_script(inv.name, inv.args, inv.herestring)
    if not script:
        return strongest([])
    return _evaluate(parse(script, depth + 1), ctx, depth + 1, downloaded)


def _runner(inv: Invocation, ctx: Context, depth: int, downloaded: set[str], piped: bool) -> Verdict:
    """Judge what ``uv run``, ``mise exec`` and similar runners start, as if run directly, where it starts."""
    started = runner_command(inv.name, inv.args)
    if started.unclear:
        return ask(f"{started.unclear}; the guard cannot tell what it starts")
    if not started.argv and not started.script:
        return strongest([])
    where = ctx.with_cwd(expand(started.directory, ctx) or "") if started.directory else ctx
    commands = parse(started.script or shlex.join(started.argv), depth + 1)
    verdicts = [_evaluate(commands, where, depth + 1, downloaded)]
    first = resolve(commands[0].words) if piped and commands else None
    if first is not None:  # the runner passes its standard input on to the program
        verdicts.append(_downloaded_code(first, commands[0], downloaded, piped=True))
    return strongest(verdicts)


def _downloads(commands: list[Command]) -> bool:
    return any(inv is not None and inv.name in DOWNLOADERS for inv in map(_resolve, _walk(commands)))


def _walk(commands: list[Command]) -> Iterator[Command]:
    for command in commands:
        yield command
        yield from _walk(command.inner)


def _resolve(command: Command) -> Invocation | None:
    return resolve(command.words)
