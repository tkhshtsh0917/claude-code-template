"""Install the template's user layer into ~/.claude: settings, skills and agents.

The settings merge only adds: lists gain the template's missing items,
objects gain missing keys, and a value you already set is kept even when the
template says otherwise (it is reported as a conflict). Skills and agents are
copied only where no file of that name exists. Nothing is written unless
``--write`` is given; then the old settings file is kept as a timestamped backup.

Environment values that start with ``~/`` are written as absolute paths,
because Claude Code does not expand ``~`` in ``env``. Those under the sandbox
cache folder (``~/.cache/claude-sandbox``, the one home folder sandboxed
commands may write to) are created with ``--write``, since the Linux sandbox
ignores an ``allowWrite`` entry for a path that does not exist yet.

On macOS the sandbox blocks the system's certificate service, so Python HTTP
clients that use it (``truststore``, e.g. ``huggingface_hub``) cannot verify
servers, and the client of Hugging Face's Xet storage fails there as well.
There the installer also points ``SSL_CERT_FILE`` at the system's certificate
file and turns Xet downloads off, so downloads fall back to plain HTTPS.

Usage:
    python3 .template/install_user.py            # show what would change
    python3 .template/install_user.py --write    # apply it
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import install_files  # noqa: E402

USER_DIR = Path(__file__).resolve().parent / "user"
TEMPLATE = USER_DIR / "settings.json"
DEFAULT_TARGET = Path.home() / ".claude" / "settings.json"
SANDBOX_CACHE = "~/.cache/claude-sandbox"
MACOS_CERT_FILE = Path("/etc/ssl/cert.pem")


def merge(current: Any, template: Any, path: str, notes: list[str]) -> Any:
    """Return ``current`` with what ``template`` adds; record changes in ``notes``."""
    if isinstance(current, dict) and isinstance(template, dict):
        merged = dict(current)
        for key, value in template.items():
            child = f"{path}.{key}" if path else key
            if key in current:
                merged[key] = merge(current[key], value, child, notes)
            else:
                merged[key] = value
                notes.append(f"add {child}")
        return merged

    if isinstance(current, list) and isinstance(template, list):
        missing = [item for item in template if item not in current]
        notes.extend(f"add to {path}: {json.dumps(item, ensure_ascii=False)}" for item in missing)
        return current + missing

    if current != template:
        notes.append(f"keep {path} = {json.dumps(current)} (template: {json.dumps(template)})")
    return current


def expand_env_paths(template: dict[str, Any]) -> tuple[dict[str, Any], list[Path]]:
    """Make ``~/`` values in ``env`` absolute; return them with the cache folders to create."""
    env = dict(template.get("env", {}))
    folders = []
    for key, value in env.items():
        if isinstance(value, str) and value.startswith("~/"):
            env[key] = str(Path(value).expanduser())
            if value.startswith(SANDBOX_CACHE + "/"):
                folders.append(Path(env[key]))

    return {**template, "env": env}, folders


def hook_warning(current: dict[str, Any]) -> list[str]:
    """Point out hooks already in the settings: they run outside the sandbox."""
    events = sorted(event for event, entries in current.get("hooks", {}).items() if entries)
    if not events:
        return []
    listed = ", ".join(events)
    return [f"note: existing hooks on {listed} are kept and run outside the sandbox; review them with /hooks"]


def platform_env(system: str, cert_file: Path = MACOS_CERT_FILE) -> dict[str, str]:
    """Return the environment that TLS in the macOS sandbox needs; nothing elsewhere."""
    if system != "Darwin" or not cert_file.is_file():
        return {}
    return {"SSL_CERT_FILE": str(cert_file), "HF_HUB_DISABLE_XET": "1"}


def load(path: Path) -> Any:
    """Read a JSON file; a missing file counts as an empty object."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def write_atomically(path: Path, data: Any) -> None:
    """Write ``data`` as JSON, keeping the previous file as a backup.

    A settings file that is a symbolic link (e.g. into a dotfiles repository)
    is updated where it points, so the link stays in place.
    """
    path = path.resolve() if path.is_symlink() else path
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backup = path.with_name(f"{path.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(path, backup)
        print(f"backup: {backup}")

    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".settings-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(tmp, path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target", type=Path, default=DEFAULT_TARGET, help="settings file to update")
    parser.add_argument("--write", action="store_true", help="apply the changes instead of only showing them")
    args = parser.parse_args()

    try:
        current = load(args.target)
    except json.JSONDecodeError as exc:
        sys.exit(f"{args.target} is not valid JSON ({exc}); fix it before merging")

    notes: list[str] = []
    template, folders = expand_env_paths(load(TEMPLATE))
    template["env"].update(platform_env(platform.system()))
    merged = merge(current, template, "", notes)
    missing = [folder for folder in folders if not folder.is_dir()]
    notes += [f"create {folder}" for folder in missing]
    notes += hook_warning(current)
    copies = install_files.plan(USER_DIR, args.target.parent, ["skills", "agents"])
    notes += install_files.describe(copies)
    print("\n".join(notes) if notes else "nothing to change")

    changes = merged != current or bool(missing) or any(c.action == "add" for c in copies)
    if args.write and changes:
        if merged != current:
            write_atomically(args.target, merged)
        for folder in missing:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        install_files.apply(copies)
        print(f"updated: {args.target.parent}")
    elif changes:
        print("\nrun again with --write to apply")


if __name__ == "__main__":
    main()
