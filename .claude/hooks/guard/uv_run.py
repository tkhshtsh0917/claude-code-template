"""Find the program that ``uv run`` starts, skipping uv's own options.

``uv run x.py`` runs a script and ``uv run <URL>`` fetches one and runs it, so
the guard needs the command after uv's options: the first word that is not an
option or an option's value. Words after it belong to that program.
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
