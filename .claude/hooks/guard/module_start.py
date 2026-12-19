"""Which files ``python -m`` runs by itself, for the tracking of downloads (see ``downloads.py``).

``python -m pkg.mod`` runs ``pkg/mod.py`` (or ``pkg/mod/__main__.py``) after the ``__init__.py``
of ``pkg`` and of every package below it. A downloaded file counts as one of these when the two
paths end in the same folders and name, whichever is longer: the folders a command runs in and
Python's search path are not followed here. Nothing a module imports beyond its own packages is.
"""

from __future__ import annotations

from guard.invocation import Invocation
from guard.uv_options import read_uv

_VALUE_OPTIONS = frozenset(["-W", "-X"])  # python options that take the next word as their value


def starts_downloaded(module: str, downloaded: set[str]) -> bool:
    """True if starting ``module`` (``pkg.mod``) runs a downloaded file: the module itself or a package's start-up file."""
    if not module:
        return False
    parts = module.split(".")
    files = {"/".join(parts) + ".py", "/".join(parts) + "/__main__.py"}
    files |= {"/".join(parts[:depth]) + "/__init__.py" for depth in range(1, len(parts) + 1)}
    return any(_same_tail(path, file) for path in downloaded for file in files)


def _same_tail(one: str, other: str) -> bool:
    """True if the shorter path is the end of the longer: ``src/pkg/a.py`` and ``pkg/a.py``, or ``a.py`` and ``pkg/a.py``."""
    left, right = one.split("/"), other.split("/")
    shared = min(len(left), len(right))
    return left[-shared:] == right[-shared:]


def python_module(inv: Invocation) -> str:
    """The module ``python -m`` starts, or ''."""
    if inv.name.rstrip("0123456789.") != "python":
        return ""
    args = list(inv.args)
    while args:
        arg = args.pop(0)
        flags, found, attached = arg[1:].partition("m") if arg.startswith("-") and arg[1:2] != "-" else ("", "", "")
        if found and not set(flags) & set("WXc"):  # -m demo, -mdemo, -Im demo
            return attached or (args[0] if args else "")
        if arg in _VALUE_OPTIONS and args:
            args.pop(0)
        elif arg == "-c" or not arg.startswith("-"):
            break  # inline code or a script: a later -m is the script's own argument
    return ""


def uv_runs_module(inv: Invocation) -> bool:
    """True for ``uv run -m module``, where the first word after the options is a module."""
    command = read_uv(inv.args)
    return command.subcommand == "run" and bool({"-m", "--module"} & {option for option, _ in command.options})
