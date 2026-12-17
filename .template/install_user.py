"""Install the template's user layer into ~/.claude/settings.json (or $CLAUDE_CONFIG_DIR/settings.json).

The settings merge only adds (see settings_files.py): lists gain the
template's missing items, objects gain missing keys, and a value you already
set is kept even when the template says otherwise (it is reported as a
conflict); values that an earlier version set and this one dropped are pointed
out for you to remove. Nothing is written
unless ``--write`` is given; then the old settings file is kept as a timestamped backup.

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
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from settings_files import disabled_protections, load, merge, retired, write_atomically  # noqa: E402

TEMPLATE = Path(__file__).resolve().parent / "user" / "settings.json"
RETIRED = Path(__file__).resolve().parent / "user" / "retired.json"
MACOS_CERT_FILE = Path("/etc/ssl/cert.pem")


def default_target(environ: dict[str, str]) -> Path:
    """The user settings file Claude Code reads: under ``CLAUDE_CONFIG_DIR`` when that is set."""
    config_dir = environ.get("CLAUDE_CONFIG_DIR")
    return (Path(config_dir).expanduser() if config_dir else Path.home() / ".claude") / "settings.json"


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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target", type=Path, default=default_target(dict(os.environ)), help="settings file to update")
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
    notes += cache_warning(merged) + outside_sandbox_warning(current) + disabled_protections(current, str(args.target))
    notes += retired(current, load(RETIRED), str(args.target))
    real = args.target.resolve()
    if real != args.target.absolute() and merged != current:  # the file or a folder on its way is a link
        notes.append(f"{args.target} leads through a link: the change goes to {real}, with its backup beside it")
    print("\n".join(notes) if notes else "nothing to change")

    if args.write and merged != current:
        write_atomically(args.target, merged)
        print(f"updated: {args.target}")
    elif merged != current:
        print("\nrun again with --write to apply")


if __name__ == "__main__":
    main()
