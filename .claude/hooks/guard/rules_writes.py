"""Ask before a command writes to files that control Claude Code, git hooks or CI.

Permission rules such as ``Edit(.claude/hooks/**)`` cover only the file
editing tools; a shell redirection or ``sed -i`` changes the same file without
them, and a changed settings file takes effect at once. This rule sees the
usual ways a command writes, moves or deletes a file (output redirections,
tee, sed -i, perl -i, cp, mv, install, ln, rsync, truncate, rm, dd of=) and
asks when the target is protected or is a folder that holds a protected file
(``rm -rf .claude``, ``mv .github x``). Code run by an interpreter is not visible.
"""

from __future__ import annotations

import posixpath

from guard.invocation import Invocation
from guard.model import ALLOWED, Context, Verdict, ask
from guard.protected import is_protected

_COPIERS = frozenset(["cp", "mv", "install", "ln", "rsync"])  # the last argument is the destination
_DOWNLOAD_OUTPUT = frozenset(["-o", "--output", "--output-document"])  # curl -o, wget -O is handled below
_ALL_ARGUMENTS = frozenset(["tee", "truncate", "rm", "unlink", "shred"])


def check_writes(inv: Invocation, ctx: Context) -> Verdict:
    """Ask when ``inv`` writes, moves or deletes a protected file."""
    for target in _targets(inv):
        if is_protected(target, ctx):
            return ask(f"{inv.name} would change {target!r}, which controls Claude Code, git hooks or CI")
    return ALLOWED


def _targets(inv: Invocation) -> list[str]:
    """Files the command may write, move away or delete."""
    positional = _positional(inv.args)
    targets = list(inv.redirects)
    if inv.name in _ALL_ARGUMENTS or (inv.name in ("sed", "perl") and _in_place(inv.args, "i")):
        targets += positional
    elif inv.name in _COPIERS and positional:
        destination = _option_value(inv.args, ("-t", "--target-directory"))
        sources = positional if destination else positional[:-1]
        destination = destination or positional[-1]
        # The destination may be a folder: the file then lands at <folder>/<name of the source>.
        targets += [destination] + [destination.rstrip("/") + "/" + posixpath.basename(s) for s in sources]
        targets += sources if inv.name == "mv" else []  # mv also removes its sources
    elif inv.name == "dd":
        targets += [arg[3:] for arg in inv.args if arg.startswith("of=")]
    return targets + _attached_redirects(inv.args) + _download_outputs(inv)


def _attached_redirects(args: tuple[str, ...]) -> list[str]:
    """Targets of redirections written without a space (``echo hi>file``), which stay inside a word."""
    return [arg.rsplit(">", 1)[1].lstrip("|&") for arg in args if ">" in arg[1:] and arg.rsplit(">", 1)[1]]


def _download_outputs(inv: Invocation) -> list[str]:
    """Files a downloader writes its output to (``curl -o f``, ``wget -O f``)."""
    if inv.name not in ("curl", "wget"):
        return []
    names = set(_DOWNLOAD_OUTPUT) | ({"-O"} if inv.name == "wget" else set())
    args = inv.args
    found = [args[i + 1] for i, arg in enumerate(args[:-1]) if arg in names]
    letter = "o" if inv.name == "curl" else "O"
    for i, arg in enumerate(args):  # -o.claude/x, or a cluster such as -fsSLo f or -fsSLofile
        if arg.startswith("-") and not arg.startswith("--") and letter in arg[1:] and arg not in names:
            attached = arg[1:].partition(letter)[2]
            found += [attached] if attached else args[i + 1 : i + 2]
    return found + [arg.split("=", 1)[1] for arg in args if arg.startswith(("--output=", "--output-document="))]


def _positional(args: tuple[str, ...]) -> list[str]:
    words, options_done = [], False
    for arg in args:
        if options_done or not arg.startswith("-") or arg == "-":
            words.append(arg)
        elif arg == "--":
            options_done = True
    return words


def _in_place(args: tuple[str, ...], letter: str) -> bool:
    """True for -i, -i.bak, clusters such as -pi, and --in-place."""
    return any(
        arg.startswith("--in-place") or (arg.startswith("-") and not arg.startswith("--") and letter in arg[1:3])
        for arg in args
    )


def _option_value(args: tuple[str, ...], names: tuple[str, ...]) -> str:
    for i, arg in enumerate(args):
        if arg in names and i + 1 < len(args):
            return args[i + 1]
        if arg.startswith(names[-1] + "="):
            return arg.split("=", 1)[1]
    return ""
