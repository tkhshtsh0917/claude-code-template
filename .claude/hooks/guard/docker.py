"""Rules for docker, which runs outside the sandbox with your access.

A container can mount any folder, publish a port or reach any host, so every docker
command asks except those that only list what is there. Commands that print a
container's or project's configuration (``inspect``, ``compose config``) ask too:
the environment they show can hold keys that the deny rules hide from Claude.
"""

from __future__ import annotations

from guard.model import ALLOWED, Verdict, ask

_READ_ONLY_COMMANDS = frozenset("ps images version info logs top stats port --version --help help".split())
_READ_ONLY: dict[str, frozenset[str]] = {
    "container": frozenset("ls list ps logs top stats port".split()),
    "image": frozenset("ls list".split()),
    "volume": frozenset("ls list".split()),
    "network": frozenset("ls list".split()),
    "system": frozenset({"df"}),
    "context": frozenset("ls list show".split()),
    "compose": frozenset("ps ls images logs top version".split()),
    "buildx": frozenset("ls version".split()),
}


def judge_docker(args: tuple[str, ...]) -> Verdict:
    """Let listing commands through; ask about everything else, global options included."""
    if _shows_environment(args):
        return ask("docker logs --details prints the environment variables chosen as log attributes")
    if not args or args[0] in _READ_ONLY_COMMANDS:
        return ALLOWED
    if args[:2] == ("image", "push") or (args[:2] == ("buildx", "build") and "--push" in args):
        return ask("docker pushes an image to a registry")
    if len(args) >= 2 and args[1] in _READ_ONLY.get(args[0], frozenset()):
        return ALLOWED
    return ask(f"{_name(args)} runs outside the sandbox with your access; only listing commands skip the prompt")


def _shows_environment(args: tuple[str, ...]) -> bool:
    logs = args[:1] == ("logs",) or args[:2] in (("container", "logs"), ("compose", "logs"))
    return logs and "--details" in args


def _name(args: tuple[str, ...]) -> str:
    """The command as a person names it, without its options: ``docker run``, ``docker compose up``."""
    if args[0].startswith("-"):
        return "docker with global options"
    grouped = args[0] in _READ_ONLY and len(args) > 1 and not args[1].startswith("-")
    return " ".join(("docker", *(args[:2] if grouped else args[:1])))
