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

sys.path.insert(0, str(Path(__file__).resolve().parent))

import install_files  # noqa: E402
import update_hooks  # noqa: E402
from settings_files import disabled_protections, load, merge, write_atomically  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FILES = [
    ".claude/hooks",
    ".claude/CLAUDE.md",
    ".claude/rules",
    ".claude/README.md",
]
GITIGNORE = [
    ".claude/settings.local.json",
    ".claude/settings.json.bak-*",
    "CLAUDE.local.md",
    ".cache/",
    "__pycache__/",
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


def missing_ignores(path: Path) -> list[str]:
    """The template's .gitignore entries that ``path`` lacks."""
    present = {line.strip() for line in path.read_text(encoding="utf-8").splitlines()} if path.exists() else set()
    return [line for line in GITIGNORE if line not in present]


def reincluded(path: Path) -> list[str]:
    """Warn about ``!entry`` lines, which make git track a file the template ignores."""
    lines = {line.strip() for line in path.read_text(encoding="utf-8").splitlines()} if path.exists() else set()
    return [f"warning: {path} re-includes {entry} with '!{entry}'" for entry in GITIGNORE if "!" + entry in lines]


def append_ignores(path: Path, lines: list[str]) -> None:
    """Append ``lines`` to a .gitignore under a comment, keeping its bytes and line endings."""
    old = path.read_bytes() if path.exists() else b""
    end = b"\r\n" if b"\r\n" in old else b"\n"
    block = [b"", b"# Claude Code (from claude-code-template)", *(line.encode() for line in lines), b""]
    with path.open("ab") as handle:  # append in place: no rewrite of what is there
        handle.write((end if old and not old.endswith(b"\n") else b"") + end.join(block))


def run(repository: Path, root: Path, write: bool, update: bool = False) -> list[str]:
    """Plan the installation of ``root`` into ``repository``; apply it when ``write``."""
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
        held = [c.target for c in copies if c.action in ("link", "source link") and "hooks" in c.target.parts]
        if held:
            sys.exit(f"cannot update: {held[0]} cannot be installed as shipped (a symbolic link); nothing was changed")
        base = update_hooks.without_guard(current)
        notes += ["replace the guard's entry in hooks.PreToolUse"] if base != current else []
    template = _template_settings(root, copies, notes)
    merged = merge(base, template, "", notes)
    ignores = missing_ignores(repository / ".gitignore")
    notes += install_files.describe(copies) + update_hooks.describe(copies, extra)
    notes += [f"add to .gitignore: {line}" for line in ignores]
    notes += disabled_protections(merged, str(settings)) + reincluded(repository / ".gitignore")

    # A link in the repository could send these two writes to a file outside it; a hard
    # link would carry the .gitignore change into another file.
    linked = [name for name in (".claude/settings.json", ".gitignore") if _linked(repository, name)]
    notes += [f"skip {repository / name} (a link is in the way; merge it by hand)" for name in linked]
    if write:
        notes += install_files.apply(copies)  # the files first, so settings never name a missing hook
        update_hooks.apply(copies, extra)
        if merged != current and ".claude/settings.json" not in linked:
            write_atomically(settings, merged)
        if ignores and ".gitignore" not in linked:
            append_ignores(repository / ".gitignore", ignores)
    return notes


def _template_settings(root: Path, copies: list[install_files.Copy], notes: list[str]) -> dict:
    """The template's settings, without its hooks when a hook file cannot be installed as shipped."""
    template = load(root / ".claude" / "settings.json")
    blocked = [
        c.target for c in copies if c.action in ("conflict", "link", "source link") and "hooks" in c.target.parts
    ]
    if blocked and isinstance(template, dict) and template.pop("hooks", None) is not None:
        notes.append(
            f"not registering the guard: {blocked[0]} is not the template's file; run again with --update"
            " to replace .claude/hooks/ with this version's (needs a git checkout without changes there)"
        )
    return template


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

    notes = run(repository, ROOT, args.write, args.update)
    print("\n".join(notes) if notes else "nothing to change")
    if args.write and notes:
        print(f"updated: {repository}{NEXT_STEPS}")
    elif notes:
        print("\nrun again with --write to apply")


if __name__ == "__main__":
    main()
