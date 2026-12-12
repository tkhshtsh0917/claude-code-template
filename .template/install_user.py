"""Install the template's user layer into ~/.claude: settings, skills and agents.

The settings merge only adds: lists gain the template's missing items,
objects gain missing keys, and a value you already set is kept even when the
template says otherwise (it is reported as a conflict). Skills and agents are
copied only where no file of that name exists. Nothing is written unless
``--write`` is given; then the old settings file is kept as a timestamped backup.

On macOS the sandbox blocks the system's certificate service, so Python HTTP
clients that use it (``truststore``, e.g. ``huggingface_hub``) cannot verify
servers, and the client of Hugging Face's Xet storage fails there as well.
There the installer also points ``SSL_CERT_FILE`` at the system's certificate
file (unless your shell already sets it) and turns Xet downloads off, so
downloads fall back to plain HTTPS.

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


def cache_warning(merged: Any) -> list[str]:
    """Point out a kept uv cache that sandboxed commands may be unable to write."""
    cache = merged.get("env", {}).get("UV_CACHE_DIR") if isinstance(merged, dict) else None
    if not isinstance(cache, str) or not Path(cache).expanduser().is_absolute():
        return []
    return [
        f"note: UV_CACHE_DIR stays {cache}; sandboxed commands can write there only if the sandbox allows that path"
    ]


def outside_sandbox_warning(current: Any) -> list[str]:
    """Point out settings that run commands outside the sandbox: hooks, the status line, apiKeyHelper."""
    if not isinstance(current, dict):
        return []
    hooks = current.get("hooks")
    events = sorted(event for event, entries in hooks.items() if entries) if isinstance(hooks, dict) else []
    found = [f"hooks on {', '.join(events)}"] if events else []
    found += [key for key in ("statusLine", "apiKeyHelper") if current.get(key)]
    if not found:
        return []
    return [f"note: your settings keep {'; '.join(found)}, which run outside the sandbox; review what they run"]


def platform_env(system: str, environ: dict[str, str], cert_file: Path | None = None) -> dict[str, str]:
    """Return the environment that TLS in the macOS sandbox needs; nothing elsewhere.

    A ``SSL_CERT_FILE`` that the shell already sets (a company proxy's CA bundle,
    say) is left alone, because a value in the settings would replace it.
    """
    if system != "Darwin":
        return {}
    cert_file = cert_file or MACOS_CERT_FILE
    env = {"HF_HUB_DISABLE_XET": "1"}
    if cert_file.is_file() and "SSL_CERT_FILE" not in environ:
        env["SSL_CERT_FILE"] = str(cert_file)
    return env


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
    template = load(TEMPLATE)
    template["env"].update(platform_env(platform.system(), dict(os.environ)))
    merged = merge(current, template, "", notes)
    notes += cache_warning(merged) + outside_sandbox_warning(current)
    copies = install_files.plan(USER_DIR, args.target.parent, ["skills", "agents"])
    notes += install_files.describe(copies)
    print("\n".join(notes) if notes else "nothing to change")

    changes = merged != current or any(c.action == "add" for c in copies)
    if args.write and changes:
        if merged != current:
            write_atomically(args.target, merged)
        install_files.apply(copies)
        print(f"updated: {args.target.parent}")
    elif changes:
        print("\nrun again with --write to apply")


if __name__ == "__main__":
    main()
