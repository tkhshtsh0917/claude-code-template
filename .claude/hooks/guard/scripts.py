"""Find command lines that a program runs from its arguments.

``bash -c '...'``, ``eval``, ``su -c``, ``script -c``, ``flock -c`` and
``env -S`` all take a whole command line as one argument. The guard parses
that line again so that the commands inside it are judged like any other.
"""

from __future__ import annotations

import re

SHELLS = frozenset("sh bash zsh dash ksh mksh fish csh tcsh".split())
# Programs that run their ``-c`` argument as a shell command line.
COMMAND_RUNNERS = frozenset(["su", "script", "flock"])
ENV_VALUE_OPTIONS = frozenset("-u -C --unset --chdir".split())
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def shell_script(name: str, args: tuple[str, ...], herestring: str = "") -> str | None:
    """The script a shell, ``eval`` or a ``-c`` runner will run from its arguments, if any."""
    if name == "eval":
        return " ".join(args)
    if name in COMMAND_RUNNERS:  # su -c '...' user, script -c '...' file
        return _option_value(list(args), ("-c", "--command"))
    if name not in SHELLS:
        return None
    if herestring:
        return herestring

    has_c = False
    rest = list(args)
    while rest and rest[0][:1] in "-+" and rest[0] != "-":
        option = rest.pop(0)
        if option == "--":
            break  # bash -c -- 'script'
        has_c = has_c or (not option.startswith("--") and "c" in option[1:])
        if option in ("-o", "+o", "--rcfile", "--init-file") and rest:
            rest.pop(0)
    return rest[0] if has_c and rest else None


def wrapped_script(name: str, rest: list[str]) -> str | None:
    """The command line that the wrappers ``env -S`` or ``flock -c`` run, if any."""
    if name == "flock":  # flock [options] file -c command; getopt also accepts -c elsewhere
        return _option_value(rest, ("-c", "--command"))
    if name != "env":
        return None

    i = 0
    while i < len(rest):
        word = rest[i]
        if word == "--" or not (word.startswith("-") or _ASSIGNMENT.match(word)):
            return None  # the program has started; later words are its own
        if word.startswith("--split-string="):
            return word.split("=", 1)[1]
        if word == "--split-string" or (word.startswith("-") and not word.startswith("--") and "S" in word):
            attached = "" if word.startswith("--") else word[word.index("S") + 1 :]  # -S'...' or -iS
            return attached or (rest[i + 1] if i + 1 < len(rest) else "")
        i += 2 if word in ENV_VALUE_OPTIONS else 1
    return None


def _option_value(args: list[str], names: tuple[str, str]) -> str | None:
    """The value of ``-x value``, ``--long value`` or ``--long=value``."""
    for i, arg in enumerate(args):
        if arg in names:
            return args[i + 1] if i + 1 < len(args) else ""
        if arg.startswith(names[1] + "="):
            return arg.split("=", 1)[1]
    return None
