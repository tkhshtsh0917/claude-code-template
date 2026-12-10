"""Merge the template's user-level settings into ~/.claude/settings.json.

The merge only adds: lists gain the template's missing items, objects gain
missing keys, and a value you already set is kept even when the template
says otherwise (it is reported as a conflict). Nothing is written unless
``--write`` is given; then the old file is kept as a timestamped backup.

Usage:
    python3 .template/install_user.py            # show what would change
    python3 .template/install_user.py --write    # apply it
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

TEMPLATE = Path(__file__).resolve().parent / "user" / "settings.json"
DEFAULT_TARGET = Path.home() / ".claude" / "settings.json"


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


def load(path: Path) -> Any:
    """Read a JSON file; a missing file counts as an empty object."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def write_atomically(path: Path, data: Any) -> None:
    """Write ``data`` as JSON, keeping the previous file as a backup."""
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
    parser.add_argument("--write", action="store_true", help="apply the merge instead of only showing it")
    args = parser.parse_args()

    try:
        current = load(args.target)
    except json.JSONDecodeError as exc:
        sys.exit(f"{args.target} is not valid JSON ({exc}); fix it before merging")

    notes: list[str] = []
    merged = merge(current, load(TEMPLATE), "", notes)
    print("\n".join(notes) if notes else "nothing to change")
    if args.write and merged != current:
        write_atomically(args.target, merged)
        print(f"updated: {args.target}")
    elif not args.write and merged != current:
        print("\nrun again with --write to apply")


if __name__ == "__main__":
    main()
