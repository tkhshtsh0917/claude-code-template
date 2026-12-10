"""Copy template files into place without overwriting anything.

A file is added when the destination lacks it, skipped when the destination
already has the same content, and reported as a conflict when it differs; the
existing file is always kept. Used by install_user.py and install_project.py.
"""

from __future__ import annotations

import filecmp
import shutil
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

_SKIP = {"__pycache__", ".mypy_cache", ".ruff_cache", ".DS_Store"}


@dataclass(frozen=True)
class Copy:
    """One file to copy, and what would happen to it."""

    source: Path
    target: Path
    action: str  # "add", "same", "conflict" or "link"


def plan(source_root: Path, target_root: Path, names: Iterable[str]) -> list[Copy]:
    """List the copies for the named files and folders under ``source_root``."""
    copies = []
    for name in names:
        base = source_root / name
        files = [base] if base.is_file() else sorted(p for p in base.rglob("*") if p.is_file())
        for source in files:
            relative = source.relative_to(source_root)
            if _SKIP & set(relative.parts):
                continue
            target = target_root / relative
            if _through_link(target_root, relative):
                action = "link"  # writing would follow the link out of the target folder
            elif not target.exists():
                action = "add"
            elif target.is_file() and filecmp.cmp(source, target, shallow=False):
                action = "same"
            else:
                action = "conflict"
            copies.append(Copy(source, target, action))
    return copies


def _through_link(root: Path, relative: Path) -> bool:
    """True if the target or a folder between ``root`` and it is a symbolic link."""
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            return True
    return False


def describe(copies: list[Copy]) -> list[str]:
    """One line per file that would be added or is kept as it is."""
    lines = [f"add {c.target}" for c in copies if c.action == "add"]
    lines += [f"keep {c.target} (differs from the template; compare by hand)" for c in copies if c.action == "conflict"]
    lines += [f"skip {c.target} (a symbolic link is in the way; copy it by hand)" for c in copies if c.action == "link"]
    return lines


def apply(copies: list[Copy]) -> None:
    """Copy the files marked ``add``, keeping their permission bits."""
    for copy in copies:
        if copy.action == "add":
            copy.target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(copy.source, copy.target)
