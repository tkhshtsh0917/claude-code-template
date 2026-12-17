"""Rules for acting on shared systems: GitHub, package and model registries,
Kubernetes, Terraform and cloud CLIs. These all ask, because the action is
visible to others or hard to undo, even when it is exactly what the user wants.
"""

from __future__ import annotations

from guard.docker import judge_docker
from guard.invocation import Invocation
from guard.model import ALLOWED, Verdict, ask
from guard.uv_options import read_uv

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
    first = read_uv(args).subcommand if inv.name == "uv" else first  # uv --directory . publish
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


_GH_FIELDS = ("--field", "--raw-field", "--input")
_GH_SHORT_FLAGS = frozenset("i")  # gh api's short options without a value (pflag lets them join: -iF k=v)
_GH_SHORT_VALUED = frozenset("FfHXpqt")


def _gh_api(args: tuple[str, ...]) -> Verdict:
    """GET unless a method is given or fields are sent (gh then defaults to POST); ask when unsure."""
    method, fields = "", False
    for i, arg in enumerate(args):
        if arg in ("--method",) and i + 1 < len(args):
            method = args[i + 1].upper()
        elif arg.startswith("--method="):
            method = arg.split("=", 1)[1].upper()
        elif arg in _GH_FIELDS or arg.startswith(tuple(f + "=" for f in _GH_FIELDS)):
            fields = True  # --field k=v, --raw-field=k=v
        elif arg == "--hostname" or arg.startswith("--hostname="):
            return ask("gh api --hostname sends your GitHub token to another host")
        elif arg.startswith("-") and not arg.startswith("--") and len(arg) > 1:
            letter, value = _gh_short(args, i)
            if letter == "?":
                return ask(f"gh api {arg} could not be read, so the method is not known")
            method = value.upper() if letter == "X" else method
            fields = fields or letter in ("f", "F")
    method = method or ("POST" if fields else "GET")
    return ALLOWED if method == "GET" else ask(f"gh api {method} changes data on GitHub")


def _gh_short(args: tuple[str, ...], i: int) -> tuple[str, str]:
    """The valued letter of a short-option cluster (``-iXPOST``, ``-iF k=v``) and its value; '?' if unknown."""
    letters = args[i][1:]
    for position, letter in enumerate(letters):
        if letter in _GH_SHORT_VALUED:
            attached = letters[position + 1 :]
            return letter, attached or (args[i + 1] if i + 1 < len(args) else "")
        if letter not in _GH_SHORT_FLAGS:
            return "?", ""
    return "", ""
