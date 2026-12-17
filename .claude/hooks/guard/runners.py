"""Find the program that a project runner starts: ``uv run``, ``mise exec`` and the like.

``uv run x.py`` runs a script, ``uv run <URL>`` fetches one and runs it, and
``uv run git push -f`` or ``mise exec -- rm -rf ~`` run any program, so the
guard needs the command after the runner's own options: the first word that is
not an option or an option's value. Words after it belong to that program.
Options can also set the directory it starts in (``--directory``) or hand it a
shell script (``mise exec -c``). Where the program cannot be found, the guard asks.
"""

from __future__ import annotations

from dataclasses import dataclass

from guard.uv_options import read_uv

_MISE_VALUE = frozenset(["-C", "--cd", "-j", "--jobs", "-E", "--env"])
_MISE_DIRECTORY = ("-C", "--cd")
_MISE_SCRIPT = ("-c", "--command")
# Other runners whose ``run`` subcommand starts a program from the project's environment.
_RUN_SUBCOMMAND = frozenset(["poetry", "pipenv", "pdm", "hatch", "pixi"])


@dataclass(frozen=True)
class Started:
    """What a runner starts: a program (``argv``) or a shell ``script``, in ``directory`` if set."""

    argv: tuple[str, ...] = ()
    script: str = ""
    directory: str = ""
    unclear: str = ""  # why the program could not be found, when the runner surely starts one


def runner_command(name: str, args: tuple[str, ...]) -> Started:
    """What ``name args`` starts, for uv, mise and the runners above."""
    if name == "uv":
        return _uv(args)
    if name == "mise":
        return _mise(args)
    if name in _RUN_SUBCOMMAND and args[:1] == ("run",):
        rest = list(args[1:])
        while rest and rest[0].startswith("-"):
            rest.pop(0)
        return Started(argv=tuple(rest))
    return Started()


def _uv(args: tuple[str, ...]) -> Started:
    command = read_uv(args)
    if command.unclear:
        return Started(unclear=command.unclear)
    if command.subcommand != "run":
        return Started()
    return Started(argv=command.rest, directory=_last(list(command.options), ("--directory",)))


def _mise(args: tuple[str, ...]) -> Started:
    options, rest = _options(args, _MISE_VALUE)
    if rest[:1] not in (("exec",), ("x",)):
        return Started()
    if "--" in rest:
        before, program = rest[: rest.index("--")], rest[rest.index("--") + 1 :]
    else:
        before, program = rest, ()
    directory = _last(options + _pairs(before), _MISE_DIRECTORY)
    script = _last(_pairs(before), _MISE_SCRIPT)
    if not program and not script and any(arg.startswith(_MISE_SCRIPT) for arg in before):
        return Started(unclear="mise exec runs a command that could not be read")
    return Started(argv=program, script=script, directory=directory)


Pairs = list[tuple[str, str]]


def _options(args: tuple[str, ...], valued: frozenset[str]) -> tuple[Pairs, tuple[str, ...]]:
    """Split ``args`` into (option, value) pairs and the words from the first non-option on."""
    pairs: Pairs = []
    i = 0
    while i < len(args):
        arg = args[i]
        if not arg.startswith("-") or arg == "--":
            return pairs, args[i:]
        if "=" in arg and arg.startswith("--"):
            option, value = arg.split("=", 1)
            pairs.append((option, value))
            i += 1
        elif arg in valued and i + 1 < len(args):
            pairs.append((arg, args[i + 1]))
            i += 2
        else:
            pairs.append((arg, ""))
            i += 1
    return pairs, ()


def _pairs(args: tuple[str, ...]) -> Pairs:
    """(option, value) pairs anywhere in ``args`` for mise's ``-c``, ``-C`` and the like."""
    found: Pairs = []
    for i, arg in enumerate(args):
        if "=" in arg and arg.startswith("--"):
            option, value = arg.split("=", 1)
            found.append((option, value))
        elif arg in _MISE_VALUE or arg in _MISE_SCRIPT:
            found.append((arg, args[i + 1] if i + 1 < len(args) else ""))
    return found


def _last(pairs: Pairs, names: tuple[str, ...]) -> str:
    values = [value for option, value in pairs if option in names]
    return values[-1] if values else ""
