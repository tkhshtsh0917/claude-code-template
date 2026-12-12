"""Find the program that a project runner starts: ``uv run``, ``mise exec`` and the like.

``uv run x.py`` runs a script, ``uv run <URL>`` fetches one and runs it, and
``uv run git push -f`` or ``mise exec -- rm -rf ~`` run any program, so the
guard needs the command after the runner's own options: the first word that is
not an option or an option's value. Words after it belong to that program.
"""

from __future__ import annotations

# uv run options that take a value as the next word (``--index URL``, ``-p 3.12``).
_VALUE_OPTIONS = frozenset(
    """--with --with-editable --with-requirements --index --default-index --index-url --extra-index-url
    --find-links -f --python -p --directory --project --package --extra --group --only-group --no-group
    --env-file --cache-dir --config-file""".split()
)


def run_command(args: tuple[str, ...]) -> tuple[str, ...]:
    """The program and its arguments for ``uv <args>``; empty unless it is ``uv run`` with a program."""
    if args[:1] != ("run",):
        return ()

    i = 1
    while i < len(args):
        arg = args[i]
        if arg == "--":
            return args[i + 1 :]
        if not arg.startswith("-"):
            return args[i:]
        i += 2 if arg in _VALUE_OPTIONS else 1
    return ()


# Other runners whose ``run`` subcommand starts a program from the project's environment.
_RUN_SUBCOMMAND = frozenset(["poetry", "pipenv", "pdm", "hatch", "pixi"])


def runner_command(name: str, args: tuple[str, ...]) -> tuple[str, ...]:
    """The program and arguments that ``name args`` runs, for uv, mise and the runners above."""
    if name == "uv":
        return run_command(args)
    if name == "mise" and args[:1] in (("exec",), ("x",)):
        return args[args.index("--") + 1 :] if "--" in args else ()  # mise exec node@22 -- node x.js
    if name in _RUN_SUBCOMMAND and args[:1] == ("run",):
        rest = list(args[1:])
        while rest and rest[0].startswith("-"):
            rest.pop(0)
        return tuple(rest)
    return ()
