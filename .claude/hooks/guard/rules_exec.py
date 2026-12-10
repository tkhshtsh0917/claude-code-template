"""Rules for running code from elsewhere: agents with checks turned off,
network tools that can leak data through DNS, and dependency installs, where
a hallucinated or typo-squatted package name runs someone else's code.
"""

from __future__ import annotations

from guard.invocation import SHELLS, Invocation
from guard.model import ALLOWED, Verdict, ask, deny

BYPASS_FLAGS = frozenset(
    [
        "--dangerously-skip-permissions",
        "--allow-dangerously-skip-permissions",
        "--dangerously-bypass-approvals-and-sandbox",
        "--yolo",
    ]
)
NETWORK_TOOLS = frozenset("ping ping6 dig nslookup host drill nc ncat netcat socat telnet traceroute".split())
DOWNLOADERS = frozenset("curl wget fetch aria2c http https xh".split())
INTERPRETERS = frozenset("perl ruby node deno bun php osascript pwsh source . eval".split())

# (program, verb) pairs whose remaining arguments name packages to add.
_INSTALLERS = frozenset(
    [
        ("uv", "add"),
        ("poetry", "add"),
        ("npm", "install"),
        ("npm", "i"),
        ("npm", "add"),
        ("pnpm", "add"),
        ("yarn", "add"),
        ("bun", "add"),
        ("cargo", "add"),
        ("cargo", "install"),
        ("go", "get"),
        ("go", "install"),
        ("gem", "install"),
        ("brew", "install"),
        ("pipx", "install"),
        ("conda", "install"),
        ("mamba", "install"),
    ]
)
# Options that take a separate value which is not a package name.
_VALUE_OPTIONS = frozenset(
    "-r -c -e -t -i --requirement --constraint --editable --target --index-url --path --group".split()
)
_LOCAL_SUFFIXES = (".whl", ".tar.gz", ".tgz", ".zip")


def is_interpreter(name: str) -> bool:
    """True for shells and script interpreters that run code they are given."""
    return name in SHELLS or name in INTERPRETERS or name.startswith("python")


def check_exec(inv: Invocation) -> Verdict:
    """Judge agent bypass flags, network probes and dependency installs."""
    if BYPASS_FLAGS & set(inv.args) or _bypass_mode(inv.args):
        return deny("starting an agent with its permission checks turned off is not allowed")
    if inv.name in NETWORK_TOOLS:
        return ask(f"{inv.name} can send data out through DNS or raw sockets")

    rest = _install_arguments(inv)
    names = _package_names(rest) if rest is not None else []
    if not names:
        return ALLOWED  # not an install, or one from a lockfile, requirements or local path
    return ask(f"installing {', '.join(names[:3])} runs third-party code; check the package names")


def _bypass_mode(args: tuple[str, ...]) -> bool:
    for i, arg in enumerate(args):
        value = arg.split("=", 1)[1] if arg.startswith("--permission-mode=") else ""
        if arg == "--permission-mode" and i + 1 < len(args):
            value = args[i + 1]
        if value == "bypassPermissions":
            return True
    return False


def _install_arguments(inv: Invocation) -> tuple[str, ...] | None:
    """The arguments after the install verb, or ``None`` if this is no install."""
    args = inv.args
    if inv.name.startswith("pip") and args[:1] == ("install",):
        return args[1:]
    if inv.name == "uv" and args[:2] in (("pip", "install"), ("tool", "install")):
        return args[2:]
    if inv.name.startswith("python") and args[:3] == ("-m", "pip", "install"):
        return args[3:]
    if args and (inv.name, args[0]) in _INSTALLERS:
        return args[1:]
    return None


def _package_names(args: tuple[str, ...]) -> list[str]:
    names: list[str] = []
    skip = False
    for arg in args:
        if skip:
            skip = False
        elif arg in _VALUE_OPTIONS:
            skip = True
        elif not arg.startswith(("-", ".", "/")) and not arg.endswith(_LOCAL_SUFFIXES):
            names.append(arg)
    return names
