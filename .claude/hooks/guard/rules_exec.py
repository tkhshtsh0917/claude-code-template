"""Rules for running code from elsewhere: agents with checks turned off,
network tools that can leak data through DNS, and dependency installs, where
a hallucinated or typo-squatted package name runs someone else's code.
"""

from __future__ import annotations

from guard.installs import installed_packages
from guard.invocation import SHELLS, Invocation
from guard.model import ALLOWED, Verdict, ask, deny
from guard.runners import runner_command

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


def is_interpreter(name: str) -> bool:
    """True for shells and script interpreters that run code they are given."""
    return name in SHELLS or name in INTERPRETERS or name.startswith("python")


def check_exec(inv: Invocation) -> Verdict:
    """Judge agent bypass flags, network probes and dependency installs."""
    if BYPASS_FLAGS & set(inv.args) or _bypass_mode(inv.args):
        return deny("starting an agent with its permission checks turned off is not allowed")
    if inv.name in NETWORK_TOOLS:
        return ask(f"{inv.name} can send data out through DNS or raw sockets")
    if inv.name == "uv" and "://" in (runner_command("uv", inv.args).argv or ("",))[0]:
        return deny("uv run would fetch code from a URL and run it")

    names = installed_packages(inv)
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
