"""Recognize commands that install a package or fetch one from a registry and run it.

A hallucinated or typo-squatted package name runs someone else's code, so
the rules ask before these. Installs from a lockfile, a requirements file or
a local path name no package and are not reported.
"""

from __future__ import annotations

from guard.invocation import Invocation

# (program, verb) pairs whose remaining arguments name packages to add or run.
_INSTALLERS = frozenset(
    [
        ("uv", "add"),
        ("poetry", "add"),
        ("npm", "install"),
        ("npm", "i"),
        ("npm", "add"),
        ("npm", "exec"),
        ("pnpm", "add"),
        ("pnpm", "dlx"),
        ("yarn", "add"),
        ("yarn", "dlx"),
        ("bun", "add"),
        ("bun", "x"),
        ("cargo", "add"),
        ("cargo", "install"),
        ("go", "get"),
        ("go", "install"),
        ("gem", "install"),
        ("brew", "install"),
        ("pipx", "install"),
        ("pipx", "run"),
        ("conda", "install"),
        ("mamba", "install"),
        ("deno", "install"),
    ]
)
# Programs that fetch a package from a registry and run it.
_RUNNERS = frozenset(["uvx", "npx", "bunx", "pnpx"])
_RUNNER_VALUE_OPTIONS = frozenset("--python --index --index-url --cache-dir --registry --node-options".split())
# Options that take a separate value which is not a package name.
_VALUE_OPTIONS = frozenset(
    "-r -c -e -t -i --requirement --constraint --editable --target --index-url --path --group".split()
)
_LOCAL_SUFFIXES = (".whl", ".tar.gz", ".tgz", ".zip")


def installed_packages(inv: Invocation) -> list[str]:
    """Package names that ``inv`` installs or fetches and runs; empty for anything else."""
    rest = _install_arguments(inv)
    return _package_names(rest) if rest is not None else []


def _install_arguments(inv: Invocation) -> tuple[str, ...] | None:
    """The arguments naming packages, or ``None`` if this is no install."""
    args = inv.args
    if inv.name in _RUNNERS:
        return _run_target(args)
    if inv.name.startswith("pip") and args[:1] == ("install",):
        return args[1:]
    if inv.name == "uv" and args[:2] == ("tool", "run"):
        return _run_target(args[2:])
    if inv.name == "uv" and args[:2] in (("pip", "install"), ("tool", "install")):
        return args[2:]
    if inv.name == "uv" and args[:1] == ("run",) and any(a == "--with" or a.startswith("--with=") for a in args):
        return tuple(_with_values(args))
    if inv.name.startswith("python"):
        module = _python_module(args)
        return module[2:] if module[:2] == ("pip", "install") else None
    if args and (inv.name, args[0]) in _INSTALLERS:
        return args[1:]
    return None


def _python_module(args: tuple[str, ...]) -> tuple[str, ...]:
    """``(module, *args)`` for ``python [options] -m module ...``, else ``()``."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] == "-m":
            return args[i + 1 :]
        if args[i].startswith("-m") and len(args[i]) > 2:
            return (args[i][2:],) + args[i + 1 :]
        i += 2 if args[i] in ("-X", "-W", "--check-hash-based-pycs") else 1
    return ()


def _run_target(args: tuple[str, ...]) -> tuple[str, ...]:
    """The package a runner fetches: its first argument, plus --from and --with values.

    Only those count; the remaining words are the package's own arguments.
    """
    packages: list[str] = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ("--from", "--with", "-p", "--package") and i + 1 < len(args):
            packages.append(args[i + 1])
            i += 2
        elif arg.startswith(("--from=", "--with=", "--package=")):
            packages.append(arg.split("=", 1)[1])
            i += 1
        elif arg.startswith("-"):
            i += 2 if arg in _RUNNER_VALUE_OPTIONS else 1
        else:
            return tuple(packages + [arg])
    return tuple(packages)


def _with_values(args: tuple[str, ...]) -> list[str]:
    values = [args[i + 1] for i, a in enumerate(args[:-1]) if a == "--with"]
    return values + [a.split("=", 1)[1] for a in args if a.startswith("--with=")]


def _package_names(args: tuple[str, ...]) -> list[str]:
    names: list[str] = []
    skip = False
    for arg in args:
        if skip:
            skip = False
        elif arg in _VALUE_OPTIONS:
            skip = True
        elif "://" in arg or (not arg.startswith(("-", ".", "/")) and not arg.endswith(_LOCAL_SUFFIXES)):
            names.append(arg)  # a URL is fetched even when it ends in .tar.gz or .whl
    return names
