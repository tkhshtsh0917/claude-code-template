"""Read, merge and write Claude Code settings files for the installers.

The merge only adds: objects gain missing keys, lists gain missing items, and
a value already set is kept even when the template says otherwise (reported as
a conflict). A list entry that names a variable or a path (``{"name": ...}``,
``{"path": ...}``) counts as set when an entry with that name or path exists,
whatever its mode. Values that an earlier template set and this one dropped are
reported, not removed. A write keeps the previous file as a new backup, never
replacing an existing backup or writing through a link at its name.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

_IDENTITY = ("name", "path")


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
        return current + _missing_items(current, template, path, notes)

    if current != template:
        notes.append(f"keep {path} = {json.dumps(current)} (template: {json.dumps(template)})")
    return current


def _missing_items(current: list[Any], template: list[Any], path: str, notes: list[str]) -> list[Any]:
    """Template items that ``current`` lacks; an entry for the same name or path is kept and reported."""
    missing = []
    for item in template:
        if item in current:
            continue
        same = [old for old in current if _identity(old) is not None and _identity(old) == _identity(item)]
        if same:
            notes.append(f"keep {path}: {json.dumps(same[0])} (template: {json.dumps(item)})")
        else:
            missing.append(item)
            notes.append(f"add to {path}: {json.dumps(item, ensure_ascii=False)}")
    return missing


def _identity(item: Any) -> tuple[str, Any] | None:
    if not isinstance(item, dict):
        return None
    key = next((key for key in _IDENTITY if key in item), None)
    return (key, item[key]) if key else None


def disabled_protections(settings: Any, where: str) -> list[str]:
    """Warn about settings that turn the hooks or the sandbox off, which the merge keeps."""
    if not isinstance(settings, dict):
        return []
    found = ["disableAllHooks is true, so the guard does not run"] if settings.get("disableAllHooks") is True else []
    sandbox = settings.get("sandbox")
    if isinstance(sandbox, dict) and sandbox.get("enabled") is False:
        found.append("sandbox.enabled is false, which can turn the sandbox off for this scope")
    return [f"warning: {where}: {problem}" for problem in found]


def retired(settings: Any, entries: list[dict[str, Any]], where: str) -> list[str]:
    """Point out values that an earlier template version set and this one no longer does.

    The merge only adds, so it never takes them out. Each entry names a dotted ``path``,
    a ``value`` (an item of the list there, or the value itself) and ``removed_in``.
    """
    notes = []
    for entry in entries:
        found = _at(settings, entry["path"])
        value = entry["value"]
        if (isinstance(found, list) and value in found) or (found == value and not isinstance(found, list)):
            notes.append(
                f"note: {where}: {entry['path']} has {json.dumps(value)}, which the template no longer sets"
                f" (since {entry['removed_in']}); remove it unless you added it yourself"
            )
    return notes


def _at(settings: Any, path: str) -> Any:
    for key in path.split("."):
        if not isinstance(settings, dict) or key not in settings:
            return None
        settings = settings[key]
    return settings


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
        print(f"backup: {backup(path)}")

    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".settings-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(tmp, path)


def backup(path: Path) -> Path:
    """Copy ``path`` to a new ``<name>.bak-<time>`` file; an existing name, link or not, gets a number."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for number in range(100):
        target = path.with_name(f"{path.name}.bak-{stamp}" + (f"-{number}" if number else ""))
        try:
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # fails on any existing name
        except FileExistsError:
            continue
        with os.fdopen(fd, "wb") as handle:
            handle.write(path.read_bytes())
        shutil.copymode(path, target)
        return target
    raise FileExistsError(f"no free backup name next to {path}")
