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
from guard.paths import expand

PROJECT_FILES = (
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".claude/hooks",
    ".claude/skills",
    ".claude/agents",
    ".claude/commands",
    ".claude/CLAUDE.md",
    ".claude/rules",
    "CLAUDE.md",
    "CLAUDE.local.md",
    ".mcp.json",
    ".github/workflows",
    ".pre-commit-config.yaml",
    "mise.toml",
    ".mise.toml",
    ".git/hooks",
    ".git/config",
)
HOME_FILES = (
    ".claude/settings.json",
    ".claude.json",
    ".claude/hooks",
    ".claude/skills",
    ".claude/agents",
    ".claude/commands",
    ".claude/CLAUDE.md",
    ".claude/rules",
    ".gitconfig",
    ".config/git",
    ".config/mise",
    ".ssh",
    ".zshrc",
    ".zprofile",
    ".bashrc",
    ".bash_profile",
    ".profile",
)
_COPIERS = frozenset(["cp", "mv", "install", "ln", "rsync"])  # the last argument is the destination
_ALL_ARGUMENTS = frozenset(["tee", "truncate", "rm", "unlink", "shred"])


def check_writes(inv: Invocation, ctx: Context) -> Verdict:
    """Ask when ``inv`` writes, moves or deletes a protected file."""
    for target in _targets(inv):
        if _protected(target, ctx):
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
    return targets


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


def _protected(raw: str, ctx: Context) -> bool:
    """True for a protected file, a path inside one, or a folder that holds one (``rm -rf .claude``)."""
    path = expand(raw, ctx)
    if path is None:  # a variable or substitution: fall back to the text
        return any(name in raw for name in PROJECT_FILES + HOME_FILES)

    for root, names in ((ctx.project_dir, PROJECT_FILES), (ctx.home, HOME_FILES)):
        root = root.rstrip("/")
        for name in names:
            protected = root + "/" + name
            if path == protected or path.startswith(protected + "/"):
                return True
            if path.startswith(root + "/") and protected.startswith(path.rstrip("/") + "/"):
                return True  # the root itself is left to the rules on deleting folders
    return False
