"""Install the template into an existing repository without overwriting anything.

Copies the hooks, agents, skills, CLAUDE.md, review-rules.md and README.md
under .claude/; a file that already exists, or would be written through a
symbolic link, is kept and reported (that includes the two files below). Merges
.claude/settings.json the way install_user.py merges user settings (only
adds), and appends the template's .gitignore entries that are missing.
Nothing is written unless ``--write`` is given.

Usage:
    python3 .template/install_project.py <repository>            # show what would change
    python3 .template/install_project.py <repository> --write    # apply it
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import install_files  # noqa: E402
from install_user import load, merge, write_atomically  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FILES = [
    ".claude/hooks",
    ".claude/agents",
    ".claude/skills",
    ".claude/CLAUDE.md",
    ".claude/review-rules.md",
    ".claude/README.md",
]
GITIGNORE = [
    ".claude/settings.local.json",
    ".claude/settings.json.bak-*",
    "CLAUDE.local.md",
    ".paper-survey/",
    ".cache/",
    "__pycache__/",
]
NEXT_STEPS = """
Next steps in the repository:
- Fill in the TODO rows of .claude/CLAUDE.md, or move them into your existing CLAUDE.md
  (Claude Code reads both files, so keep each rule in only one). If you keep your
  own CLAUDE.md, add a line `@review-rules.md` (in .claude/CLAUDE.md) or
  `@.claude/review-rules.md` (in a root CLAUDE.md) so reviews follow the rules.
- Start Claude Code from the repository root; .claude/README.md explains the setup.
- Optionally copy mise.toml and .pre-commit-config.yaml from the template for the
  secret scan and the hook tests, then run `mise trust && mise install && mise run setup`.
- Check `/status` and `/hooks` in the first session."""


def missing_ignores(path: Path) -> list[str]:
    """The template's .gitignore entries that ``path`` lacks."""
    present = set(path.read_text(encoding="utf-8").splitlines()) if path.exists() else set()
    return [line for line in GITIGNORE if line not in present]


def append_ignores(path: Path, lines: list[str]) -> None:
    """Append ``lines`` to a .gitignore under a comment."""
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    prefix = "" if not text or text.endswith("\n") else "\n"
    path.write_text(
        text + prefix + "\n# Claude Code (from claude-code-template)\n" + "\n".join(lines) + "\n", encoding="utf-8"
    )


def run(repository: Path, root: Path, write: bool) -> list[str]:
    """Plan the installation of ``root`` into ``repository``; apply it when ``write``."""
    settings = repository / ".claude" / "settings.json"
    try:
        current = load(settings)
    except json.JSONDecodeError as exc:
        sys.exit(f"{settings} is not valid JSON ({exc}); fix it before installing")

    notes: list[str] = []
    merged = merge(current, load(root / ".claude" / "settings.json"), "", notes)
    copies = install_files.plan(root, repository, FILES)
    ignores = missing_ignores(repository / ".gitignore")
    notes += install_files.describe(copies) + [f"add to .gitignore: {line}" for line in ignores]

    # A link in the repository could send these two writes to a file outside it.
    linked = [
        name for name in (".claude/settings.json", ".gitignore") if install_files.through_link(repository, Path(name))
    ]
    notes += [f"skip {repository / name} (a symbolic link is in the way; merge it by hand)" for name in linked]
    if write:
        if merged != current and ".claude/settings.json" not in linked:
            write_atomically(settings, merged)
        install_files.apply(copies)
        if ignores and ".gitignore" not in linked:
            append_ignores(repository / ".gitignore", ignores)
    return notes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repository", type=Path)
    parser.add_argument("--write", action="store_true", help="apply the changes instead of only showing them")
    args = parser.parse_args()
    repository = args.repository.resolve()
    if not repository.is_dir() or repository == ROOT:
        sys.exit(f"{repository} is not a separate existing directory")

    notes = run(repository, ROOT, args.write)
    print("\n".join(notes) if notes else "nothing to change")
    if args.write and notes:
        print(f"updated: {repository}{NEXT_STEPS}")
    elif notes:
        print("\nrun again with --write to apply")


if __name__ == "__main__":
    main()
