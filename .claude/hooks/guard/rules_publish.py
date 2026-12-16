"""Rules for acting on shared systems: GitHub, package and model registries,
Kubernetes, Terraform and cloud CLIs. These all ask, because the action is
visible to others or hard to undo, even when it is exactly what the user wants.
"""

from __future__ import annotations

from guard.docker import judge_docker
from guard.invocation import Invocation
from guard.model import ALLOWED, Verdict, ask

# gh runs outside the sandbox with the user's GitHub token, so only commands that
# read are let through; everything else, including subcommands gh adds later, asks.
_GH_READ_ONLY: dict[str, frozenset[str]] = {
    "pr": frozenset("view list diff checks status".split()),
    "issue": frozenset("view list status".split()),
    "run": frozenset("view list watch".split()),
    "repo": frozenset("view list".split()),
    "release": frozenset("view list".split()),
    "workflow": frozenset("view list".split()),
    "search": frozenset("repos issues prs code commits".split()),
    "label": frozenset({"list"}),
    "gist": frozenset("view list".split()),
    "cache": frozenset({"list"}),
    "ruleset": frozenset("list view check".split()),
    "secret": frozenset({"list"}),
    "variable": frozenset({"list"}),
}
_GH_READ_ONLY_COMMANDS = frozenset({"status", "version", "--version", "help", "--help"})
_GH_SHOW_TOKEN = frozenset({"-t", "--show-token"})

# (program, first argument) pairs that publish an artifact.
_PUBLISH = frozenset(
    [
        ("npm", "publish"),
        ("pnpm", "publish"),
        ("yarn", "publish"),
        ("cargo", "publish"),
        ("uv", "publish"),
        ("poetry", "publish"),
        ("twine", "upload"),
        ("hf", "upload"),
        ("huggingface-cli", "upload"),
        ("gem", "push"),
    ]
)
_KUBE_MUTATING = frozenset("apply create delete replace patch scale drain cordon rollout edit".split())
_TF_MUTATING = frozenset("apply destroy import taint".split())
_CLOUD = frozenset(["aws", "gcloud", "gsutil", "az", "bq"])
_CLOUD_WORDS = ("delete", "remove", "destroy", "rm", "rb", "terminate")


def check_publish(inv: Invocation) -> Verdict:
    """Judge commands that change shared or remote systems."""
    args, first = inv.args, inv.args[0] if inv.args else ""
    if inv.name == "gh":
        return _gh(args)
    if inv.name == "docker":
        return judge_docker(args)
    if (inv.name, first) in _PUBLISH or (inv.name == "hf" and args[:2] == ("repo", "create")):
        return ask(f"{inv.name} {first} publishes to a public registry")
    if inv.name in ("kubectl", "helm") and set(args) & (_KUBE_MUTATING | {"install", "upgrade", "uninstall"}):
        return ask(f"{inv.name} changes a cluster")
    if inv.name in ("terraform", "tofu") and first in _TF_MUTATING:
        return ask(f"{inv.name} {first} changes real infrastructure")
    if inv.name in _CLOUD and any(arg.lower().startswith(_CLOUD_WORDS) for arg in args):
        return ask(f"{inv.name} deletes cloud resources")
    return ALLOWED


def _gh(args: tuple[str, ...]) -> Verdict:
    if not args or args[0] in _GH_READ_ONLY_COMMANDS:
        return ALLOWED
    if args[0] == "api":
        return _gh_api(args[1:])
    if args[:2] == ("auth", "status") and not _GH_SHOW_TOKEN & set(args):
        return ALLOWED
    if len(args) >= 2 and args[1] in _GH_READ_ONLY.get(args[0], frozenset()):
        return ALLOWED
    return ask(
        f"gh {' '.join(args[:2])} runs outside the sandbox with your GitHub token; only read-only gh commands skip the prompt"
    )


_GH_FIELDS = ("-f", "-F", "--field", "--raw-field", "--input")


def _gh_api(args: tuple[str, ...]) -> Verdict:
    """GET unless a method is given or fields are sent (gh then defaults to POST)."""
    method, fields = "", False
    for i, arg in enumerate(args):
        if arg in ("-X", "--method") and i + 1 < len(args):
            method = args[i + 1].upper()
        elif arg.startswith("-X") and len(arg) > 2:
            method = arg[2:].upper()  # -XPOST
        elif arg.startswith("--method="):
            method = arg.split("=", 1)[1].upper()
        elif arg in _GH_FIELDS or arg.startswith(("--field=", "--raw-field=", "--input=", "-f", "-F")):
            fields = True  # -f k=v, --field=k=v, -fk=v
        elif arg == "--hostname" or arg.startswith("--hostname="):
            return ask("gh api --hostname sends your GitHub token to another host")
    method = method or ("POST" if fields else "GET")
    return ALLOWED if method == "GET" else ask(f"gh api {method} changes data on GitHub")
