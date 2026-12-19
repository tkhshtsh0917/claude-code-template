"""Install the template into an existing repository without overwriting anything.

Copies the hooks, rules, CLAUDE.md and README.md under .claude/; a file that already exists, or would be written through a
symbolic link, is kept and reported (that includes the two files below). Merges
.claude/settings.json the way install_user.py merges user settings (only
adds), and appends the template's .gitignore entries that are missing.
Nothing is written unless ``--write`` is given. With ``--update``, .claude/hooks/ is
made the template's (see update_hooks.py); the other files are kept as before.

Usage:
    python3 .template/install_project.py <repository>                     # show what would change
    python3 .template/install_project.py <repository> --write             # apply it
    python3 .template/install_project.py <repository> --update --write    # also replace .claude/hooks/
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import install_files  # noqa: E402
import update_hooks  # noqa: E402
from env_samples import broad_reincludes  # noqa: E402
from ignore_entries import append_ignores, missing_ignores, not_ignored, unshared  # noqa: E402
from settings_files import disabled_protections, load, merge, write_atomically  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FILES = [
    ".claude/hooks",
    ".claude/CLAUDE.md",
    ".claude/rules",
    ".claude/README.md",
]
NEXT_STEPS = """
Next steps in the repository:
- Fill in the TODO rows of .claude/CLAUDE.md, or move them into your existing CLAUDE.md
  (Claude Code reads both files, so keep each rule in only one). Rules in
  .claude/rules/ load on their own; add the project's standards there.
- Start Claude Code from the repository root; .claude/README.md explains the setup.
- Optionally copy mise.toml and .pre-commit-config.yaml from the template for the
  secret scan and the hook tests, then run `mise trust && mise install && mise run setup`.
- Check `/status` and `/hooks` in the first session."""


def run(repository: Path, root: Path, write: bool, update: bool = False) -> list[str]:
    """The notes of ``install``: what it does, keeps or warns about."""
    return install(repository, root, write, update)[0]


def install(repository: Path, root: Path, write: bool, update: bool = False) -> tuple[list[str], bool]:
    """Plan the installation of ``root`` into ``repository``; apply it when ``write``.

    Returns the notes, and whether a file is written (or would be, without ``write``): notes
    alone, such as a kept file or a warning, change nothing.
    """
    settings = repository / ".claude" / "settings.json"
    try:
        current = load(settings)
    except json.JSONDecodeError as exc:
        sys.exit(f"{settings} is not valid JSON ({exc}); fix it before installing")

    notes: list[str] = []
    copies, base = install_files.plan(root, repository, FILES), current
    extra: list[Path] = []
    if update:
        refused = update_hooks.problems(repository)
        if refused:
            sys.exit(f"cannot update: {refused[0]}")
        copies, extra = update_hooks.plan(copies, repository, root)
        clash = update_hooks.same_file_clash(copies, extra)
        if clash:
            sys.exit(f"cannot update: {clash}; rename the file by hand; nothing was changed")
        base = update_hooks.without_guard(current)
    template = _keep_existing_denials(_template_settings(root, repository, copies, notes), base, notes)
    if update and "hooks" not in template:  # the old entry would go and no new one come
        reason = next(note for note in notes if note.startswith("not registering the guard: "))
        sys.exit(f"cannot update: {reason.removeprefix('not registering the guard: ')}; nothing was changed")
    changes = ["replace the guard's entry in hooks.PreToolUse"] if base != current else []
    merged = merge(base, template, "", changes)
    if merged == current and base != current:  # the update puts the same entry back: report no change
        changes = []
        merge(current, template, "", changes)
    notes += changes
    ignores = missing_ignores(repository / ".gitignore", repository)
    notes += install_files.describe(copies) + update_hooks.describe(copies, extra)
    notes += [f"add to .gitignore: {line}" for line in ignores]
    notes += disabled_protections(merged, str(settings)) + _local_protections(repository)

    # A link in the repository could send these two writes to a file outside it; a hard
    # link would carry the .gitignore change into another file.
    linked = [name for name in (".claude/settings.json", ".gitignore") if _linked(repository, name)]
    notes += [f"skip {repository / name} (a link is in the way; merge it by hand)" for name in linked]
    new_settings = merged != current and ".claude/settings.json" not in linked
    new_ignores = bool(ignores) and ".gitignore" not in linked
    if write:
        notes += install_files.apply(copies)  # the files first, so settings never name a missing hook
        update_hooks.apply(copies, extra)
        if new_settings:
            write_atomically(settings, merged)
        if new_ignores:
            append_ignores(repository / ".gitignore", ignores)
    installed = [c.target.relative_to(repository) for c in copies if c.action in ("add", "same", "replace")]
    installed += [Path(".claude/settings.json")] if ".claude/settings.json" not in linked else []
    notes += not_ignored(repository, ignores if not write else []) + unshared(repository, installed)
    changed = new_settings or new_ignores or bool(extra) or any(c.action in ("add", "replace") for c in copies)
    return notes + broad_reincludes(repository), changed


def _template_settings(root: Path, repository: Path, copies: list[install_files.Copy], notes: list[str]) -> dict:
    """The template's settings, without its hooks when the guard could not run as shipped."""
    template = load(root / ".claude" / "settings.json")
    blocked = [
        c.target
        for c in copies
        if c.action in ("conflict", "link", "source link") and update_hooks.in_hooks(c.target, repository)
    ]
    broken = update_hooks.works(root, repository)
    if (blocked or broken) and isinstance(template, dict) and template.pop("hooks", None) is not None:
        reason = (
            f"the template's own hooks are incomplete ({broken})"
            if broken
            else f"{blocked[0]} is not the template's file; run again with --update to replace .claude/hooks/"
            " with this version's (needs a git checkout without changes there)"
        )
        notes.append(f"not registering the guard: {reason}")
    return template


def _keep_existing_denials(template: dict, current: Any, notes: list[str]) -> dict:
    """Leave out the template's ``Read(!...)`` exceptions when the project already denies reads.

    A negation lifts a match from the deny rules before it in the same file, so merging it
    after the project's own rules could let Claude read files the project kept from it.
    """
    deny = current.get("permissions", {}).get("deny") if isinstance(current, dict) else None
    ours = template.get("permissions", {}).get("deny", [])
    exceptions = [rule for rule in ours if isinstance(rule, str) and rule.startswith("Read(!")]
    if not deny or not exceptions or all(rule in deny for rule in exceptions):
        return template
    kept = [rule for rule in ours if rule not in exceptions]
    notes.append(
        f"not adding {', '.join(exceptions)}: they would lift files out of the repository's own deny rules;"
        " add them by hand if those files hold no real values"
    )
    return {**template, "permissions": {**template["permissions"], "deny": kept}}


def _local_protections(repository: Path) -> list[str]:
    """Warnings for .claude/settings.local.json, which overrides the shared settings for whoever has it."""
    local = repository / ".claude" / "settings.local.json"
    if local.is_symlink() or not local.is_file():
        return []
    try:
        return disabled_protections(load(local), str(local))
    except (OSError, ValueError):
        return [f"warning: {local} cannot be read; check it does not turn the hooks or the sandbox off"]


def _linked(repository: Path, name: str) -> bool:
    path = repository / name
    return install_files.through_link(repository, Path(name)) or (path.is_file() and path.stat().st_nlink > 1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repository", type=Path)
    parser.add_argument("--write", action="store_true", help="apply the changes instead of only showing them")
    parser.add_argument("--update", action="store_true", help="replace .claude/hooks/ with the template's version")
    args = parser.parse_args()
    repository = args.repository.resolve()
    if not repository.is_dir() or repository == ROOT:
        sys.exit(f"{repository} is not a separate existing directory")

    notes, changed = install(repository, ROOT, args.write, args.update)
    print("\n".join(notes) if notes else "nothing to change")
    if changed and args.write:
        print(f"updated: {repository}{NEXT_STEPS}")
    elif changed:
        print("\nrun again with --write to apply")
    elif notes:  # kept files and warnings only: nothing was written, and nothing would be
        print("\nnothing to change")


if __name__ == "__main__":
    main()
