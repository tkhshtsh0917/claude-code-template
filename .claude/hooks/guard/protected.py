"""The files and folders that control Claude Code, git hooks or CI (or run from them), and how a path is matched against them.

A path counts when it is one of them, lies inside one, or is a folder that holds one. They are
looked for under the project, under the checkout a command runs in when that is another one (a
worktree), and under the home folder.
"""

from __future__ import annotations

from fnmatch import fnmatchcase

from guard.model import Context
from guard.paths import brace_expand, expand

PROJECT_FILES = (
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".claude/hooks",
    ".claude/skills",
    ".claude/agents",
    ".claude/commands",
    ".claude/CLAUDE.md",
    ".claude/rules",
    "CLAUDE.md",
    "CLAUDE.local.md",
    ".mcp.json",
    ".github/workflows",
    ".pre-commit-config.yaml",
    ".template",
    "mise.toml",
    ".mise.toml",
    ".git/hooks",
    ".git/config",
)
HOME_FILES = (
    ".claude/settings.json",
    ".claude.json",
    ".claude/hooks",
    ".claude/skills",
    ".claude/agents",
    ".claude/commands",
    ".claude/CLAUDE.md",
    ".claude/rules",
    ".gitconfig",
    ".config/git",
    ".config/mise",
    ".ssh",
    ".zshrc",
    ".zprofile",
    ".bashrc",
    ".bash_profile",
    ".profile",
)

_WORKTREES = "/.claude/worktrees/"
_GLOB = frozenset("*?[")


def is_protected(raw: str, ctx: Context) -> bool:
    """True for a protected file, a path inside one, or a folder that holds one (``rm -rf .claude``)."""
    alternatives = brace_expand(raw)
    if alternatives is None or alternatives != [raw]:
        return any(is_protected(word, ctx) for word in alternatives or [raw.replace("{", "").replace("}", "")])

    path = expand(raw, ctx)
    if path is None:  # a variable or substitution: fall back to the text
        return any(name in raw for name in PROJECT_FILES + HOME_FILES)

    for root, names in [*((r, PROJECT_FILES) for r in _project_roots(ctx)), (ctx.home, HOME_FILES)]:
        root = root.rstrip("/")
        for name in names:
            protected = root + "/" + name
            if _GLOB & set(path) and _glob_reaches(path, protected):
                return True
            if path == protected or path.startswith(protected + "/"):
                return True
            if path.startswith(root + "/") and protected.startswith(path.rstrip("/") + "/"):
                return True  # the root itself is left to the rules on deleting folders
    return False


def _glob_reaches(pattern: str, protected: str) -> bool:
    """True if the shell pattern can name ``protected``, a folder holding it, or a path inside it.

    Components are matched one by one, as the shell does; a wildcard does not match a leading dot.
    """
    wanted, actual = pattern.rstrip("/").split("/"), protected.split("/")
    for want, have in zip(wanted, actual):
        if have.startswith(".") and not want.startswith(".") and _GLOB & set(want[:1]):
            return False
        if not fnmatchcase(have, want):
            return False
    return True


def _project_roots(ctx: Context) -> list[str]:
    """The project, and the checkout the command runs in when that is not the project.

    After a session enters a worktree, ``CLAUDE_PROJECT_DIR`` still names the main checkout,
    so a worktree under ``.claude/worktrees/`` and any working directory outside the project
    count as roots of their own.
    """
    roots = [ctx.project_dir]
    cwd = ctx.cwd
    if cwd.startswith(ctx.project_dir.rstrip("/") + _WORKTREES):
        name = cwd[len(ctx.project_dir.rstrip("/") + _WORKTREES) :].split("/", 1)[0]
        roots.append(ctx.project_dir.rstrip("/") + _WORKTREES + name)
    elif cwd and not cwd.startswith(ctx.project_dir.rstrip("/") + "/") and cwd != ctx.project_dir:
        roots.append(cwd)
    return roots
