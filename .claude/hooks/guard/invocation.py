"""Turn a command's words into the program that actually runs.

Leading keywords, variable assignments, redirections and wrapper programs
such as ``sudo``, ``env``, ``timeout`` and ``xargs`` are removed, and the
program name is reduced to its basename, so ``sudo /bin/rm -rf x`` and
``rm -rf x`` look the same to the rules. Output redirection targets are kept
so that writes to protected files can be checked.
"""

from __future__ import annotations

import os
import posixpath
import re
from dataclasses import dataclass

from guard.scripts import ENV_VALUE_OPTIONS, SHELLS, wrapped_script

__all__ = ["SHELLS", "WRAPPERS", "Invocation", "resolve"]

# ``time`` is a wrapper below, not a keyword, so that ``time -p`` is skipped too.
KEYWORDS = frozenset("! { } then do else elif if while until fi done esac".split())

# Wrapper programs and the options of each that take a separate argument.
WRAPPERS: dict[str, frozenset[str]] = {
    "sudo": frozenset("-u -g -h -p -C -U -r -t -D -R -T".split()),
    "doas": frozenset("-u -C".split()),
    "env": ENV_VALUE_OPTIONS,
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
    "parallel": frozenset("-j -S --jobs --sshlogin --delay --timeout".split()),
    "busybox": frozenset(),
    "toybox": frozenset(),
    "setsid": frozenset(),
    "watch": frozenset("-n --interval".split()),
    "flock": frozenset("-w -E --timeout --conflict-exit-code".split()),
}
# Wrappers that start the program in another directory (env -C dir, sudo -D dir).
_CHDIR = {"env": ("-C", "--chdir"), "sudo": ("-D", "--chdir")}
# Wrappers whose first argument after the options is not the program (a duration, a lock file).
_LEADING_VALUE = frozenset(["timeout", "flock"])
# Wrappers that build command lines from their input, which cannot be checked in advance.
_FROM_INPUT = frozenset(["xargs", "parallel"])

_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_REDIRECT = re.compile(r"^(?:\d*|&)(>>|>\||>&|<&|<>|&>>|&>|>|<)(.*)$")
_WRITING = frozenset([">>", ">|", ">&", "<>", "&>>", "&>", ">"])


@dataclass(frozen=True)
class Invocation:
    """The program a simple command runs and its remaining arguments."""

    name: str
    args: tuple[str, ...]
    via_xargs: bool = False
    herestring: str = ""
    env_names: tuple[str, ...] = ()  # variables assigned for this command, e.g. SKIP=...
    redirects: tuple[str, ...] = ()  # files the command's output redirections write to
    directory: str = ""  # where a wrapper starts the program (env -C), relative to the shell's directory


def resolve(words: list[str]) -> Invocation | None:
    """Return the effective invocation, or ``None`` for a non-command."""
    original, herestring, redirects = _strip_redirections(words)
    words, via_xargs, directory = original, False, ""
    while words:
        head = os.path.basename(words[0])
        if words[0] in KEYWORDS or _ASSIGNMENT.match(words[0]):
            words = words[1:]
        elif head in WRAPPERS and (script := wrapped_script(head, words[1:])) is not None:
            env = _env_names(original, words)  # env -S '...' or flock -c '...'
            directory = _chdir(head, words[1:], directory)
            return Invocation("sh", ("-c", script), via_xargs, herestring, env, redirects, directory)
        elif head in WRAPPERS:
            via_xargs = via_xargs or head in _FROM_INPUT
            directory = _chdir(head, words[1:], directory)
            words = _skip_wrapper(head, words[1:])
        else:
            env = _env_names(original, words)
            return Invocation(head, tuple(words[1:]), via_xargs, herestring, env, redirects, directory)
    if redirects:  # `> file` alone still creates or empties the file
        return Invocation("", (), via_xargs, herestring, _env_names(original, []), redirects)
    return None


def _env_names(original: list[str], words: list[str]) -> tuple[str, ...]:
    prefix = original[: len(original) - len(words)]
    return tuple(word.split("=", 1)[0] for word in prefix if _ASSIGNMENT.match(word))


def _chdir(name: str, rest: list[str], directory: str) -> str:
    """``directory`` after a wrapper's own change of directory (``env -C dir``, ``--chdir=dir``, ``-Cdir``)."""
    short, long = _CHDIR.get(name, ("", ""))
    for i, word in enumerate(rest):
        if not word.startswith("-") or word == "--":
            break
        found = rest[i + 1] if word in (short, long) and i + 1 < len(rest) else ""
        found = word.split("=", 1)[1] if word.startswith(long + "=") and long else found
        found = word[2:] if short and word.startswith(short) and len(word) > 2 else found
        if found:
            directory = posixpath.join(directory, found) if directory else found
    return directory


def _skip_wrapper(name: str, rest: list[str]) -> list[str]:
    takes_arg = WRAPPERS[name]
    i = 0
    while i < len(rest) and (rest[i].startswith("-") or _ASSIGNMENT.match(rest[i])):
        if rest[i] == "--":
            i += 1
            break
        i += 2 if rest[i] in takes_arg else 1

    if name in _LEADING_VALUE and i < len(rest):
        i += 1  # the duration of timeout, the lock file of flock
    return rest[i:]


def _strip_redirections(words: list[str]) -> tuple[list[str], str, tuple[str, ...]]:
    """Return the words without redirections, the here-string, and the files written to."""
    kept: list[str] = []
    herestring = ""
    writes: list[str] = []
    skip_next = False
    for i, word in enumerate(words):
        redirect = _REDIRECT.match(word)
        if skip_next:
            skip_next = False
        elif word.startswith("<<<"):
            herestring = word[3:] or (words[i + 1] if i + 1 < len(words) else "")
            skip_next = word == "<<<"
        elif redirect:
            operator, target = redirect.group(1), redirect.group(2)
            skip_next = target == ""  # the target is the next word
            target = target or (words[i + 1] if i + 1 < len(words) else "")
            if operator in _WRITING and target and not (target.isdigit() or target == "-"):
                writes.append(target)  # 2>&1 and >&- duplicate or close descriptors
        else:
            kept.append(word)
    return kept, herestring, tuple(writes)
