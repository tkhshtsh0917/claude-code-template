"""Turn a command's words into the program that actually runs.

Leading keywords, variable assignments, redirections and wrapper programs
such as ``sudo``, ``env``, ``timeout`` and ``xargs`` are removed, and the
program name is reduced to its basename, so ``sudo /bin/rm -rf x`` and
``rm -rf x`` look the same to the rules.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

KEYWORDS = frozenset("! { } then do else elif if while until time fi done esac".split())
SHELLS = frozenset("sh bash zsh dash ksh mksh fish".split())

# Wrapper programs and the options of each that take a separate argument.
WRAPPERS: dict[str, frozenset[str]] = {
    "sudo": frozenset("-u -g -h -p -C -U -r -t -D -R -T".split()),
    "doas": frozenset("-u -C".split()),
    "env": frozenset("-u -C --unset --chdir".split()),
    "command": frozenset(),
    "builtin": frozenset(),
    "exec": frozenset(["-a"]),
    "nohup": frozenset(),
    "time": frozenset(),
    "nice": frozenset(["-n"]),
    "ionice": frozenset("-c -n -p".split()),
    "timeout": frozenset("-s -k --signal --kill-after".split()),
    "stdbuf": frozenset("-i -o -e".split()),
    "caffeinate": frozenset("-t -w".split()),
    "xargs": frozenset("-I -L -n -P -s -d -E -a".split()),
    "busybox": frozenset(),
    "toybox": frozenset(),
}

_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_REDIRECT = re.compile(r"^(?:\d*|&)(?:>>|>\||>&|<&|<>|&>>|&>|>|<)(.*)$")


@dataclass(frozen=True)
class Invocation:
    """The program a simple command runs and its remaining arguments."""

    name: str
    args: tuple[str, ...]
    via_xargs: bool = False
    herestring: str = ""
    env_names: tuple[str, ...] = ()  # variables assigned for this command, e.g. SKIP=...


def resolve(words: list[str]) -> Invocation | None:
    """Return the effective invocation, or ``None`` for a non-command."""
    original, herestring = _strip_redirections(words)
    words, via_xargs = original, False
    while words:
        head = os.path.basename(words[0])
        if words[0] in KEYWORDS or _ASSIGNMENT.match(words[0]):
            words = words[1:]
        elif head in WRAPPERS:
            via_xargs = via_xargs or head == "xargs"
            words = _skip_wrapper(head, words[1:])
        else:
            prefix = original[: len(original) - len(words)]
            env_names = tuple(word.split("=", 1)[0] for word in prefix if _ASSIGNMENT.match(word))
            return Invocation(head, tuple(words[1:]), via_xargs, herestring, env_names)
    return None


def _skip_wrapper(name: str, rest: list[str]) -> list[str]:
    takes_arg = WRAPPERS[name]
    i = 0
    while i < len(rest) and (rest[i].startswith("-") or _ASSIGNMENT.match(rest[i])):
        if rest[i] == "--":
            i += 1
            break
        i += 2 if rest[i] in takes_arg else 1

    if name == "timeout" and i < len(rest):
        i += 1  # the duration
    return rest[i:]


def _strip_redirections(words: list[str]) -> tuple[list[str], str]:
    kept: list[str] = []
    herestring = ""
    skip_next = False
    for i, word in enumerate(words):
        redirect = _REDIRECT.match(word)
        if skip_next:
            skip_next = False
        elif word.startswith("<<<"):
            herestring = word[3:] or (words[i + 1] if i + 1 < len(words) else "")
            skip_next = word == "<<<"
        elif redirect:
            skip_next = redirect.group(1) == ""  # the target is the next word
        else:
            kept.append(word)
    return kept, herestring


def shell_script(inv: Invocation) -> str | None:
    """The script a shell or ``eval`` will run from its arguments, if any."""
    if inv.name == "eval":
        return " ".join(inv.args)
    if inv.name not in SHELLS:
        return None
    if inv.herestring:
        return inv.herestring

    has_c = False
    args = list(inv.args)
    while args and args[0][:1] in "-+" and args[0] not in ("-", "--"):
        option = args.pop(0)
        has_c = has_c or (not option.startswith("--") and "c" in option[1:])
        if option in ("-o", "+o", "--rcfile", "--init-file") and args:
            args.pop(0)
    return args[0] if has_c and args else None
