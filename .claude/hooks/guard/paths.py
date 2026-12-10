"""Judge how dangerous it is to delete a path, without touching the disk.

A path is resolved against the ``Context`` (``~``, ``$HOME``, ``$PWD``,
``$CLAUDE_PROJECT_DIR`` and temp variables are understood). Deleting inside
the project or a temp directory is allowed; deleting the project itself, its
``.git`` or anything else outside it asks; deleting the filesystem root, the
home directory, a top-level directory, an ancestor of the project, or a path
that collapses to one of these when a variable is empty is denied.
"""

from __future__ import annotations

import posixpath
import re

from guard.model import ALLOWED, Context, Verdict, ask, deny
from guard.scanner import PLACEHOLDER

# ${NAME}, ${NAME:-default} and other modifiers, or $NAME.
_LEADING_VAR = re.compile(r"^\$(?:\{([A-Za-z_][A-Za-z0-9_]*)[^}]*\}|([A-Za-z_][A-Za-z0-9_]*))")
_ANY_VAR = re.compile(r"\$\{[^}]*\}|\$[A-Za-z_][A-Za-z0-9_]*|\$'[^']*'|" + PLACEHOLDER)
TEMP_VARS = frozenset(["TMPDIR", "TMP", "TEMP"])
GLOB = re.compile(r"[*?\[]")


def judge_delete(raw: str, ctx: Context) -> Verdict:
    """Classify deleting ``raw`` (a target as written on the command line)."""
    path = expand(raw, ctx)
    if path is None:
        return _unknown_variable(raw)

    base, whole_contents = path, False
    if GLOB.search(posixpath.basename(path)):
        base, whole_contents = posixpath.dirname(path) or "/", True
    return _judge_resolved(base, whole_contents, raw, ctx)


def expand(raw: str, ctx: Context) -> str | None:
    """Resolve ``raw`` to a normalized absolute path, or ``None`` if unknown."""
    text = raw
    if text == "~" or text.startswith("~/"):
        text = ctx.home + text[1:]
    elif text.startswith("~"):
        return None  # ~otheruser

    match = _LEADING_VAR.match(text)
    if match:
        known = _known_variable(match.group(1) or match.group(2), ctx)
        if known is None:
            return None
        text = known + text[match.end() :]

    if "$" in text or PLACEHOLDER in text:
        return None  # another variable, $'...' quoting or a substitution
    if not text.startswith("/"):
        if not ctx.cwd:
            return None
        text = posixpath.join(ctx.cwd, text)
    return posixpath.normpath(text)


def _known_variable(name: str, ctx: Context) -> str | None:
    values = {"HOME": ctx.home, "PWD": ctx.cwd, "CLAUDE_PROJECT_DIR": ctx.project_dir}
    if name in TEMP_VARS and ctx.temp_dirs:
        return ctx.temp_dirs[0]
    return values.get(name) or None


def _unknown_variable(raw: str) -> Verdict:
    rest = _ANY_VAR.sub("", raw)
    if rest.strip("/*. ") == "":
        return deny(f"deleting {raw!r} could reach / or the home directory if a variable is empty")
    return ask(f"cannot verify what {raw!r} points to")


def _judge_resolved(base: str, whole_contents: bool, raw: str, ctx: Context) -> Verdict:
    project, home = ctx.project_dir, ctx.home
    if base.count("/") <= 1 or _is_within(home, base) or _is_within(project, base, strict=True):
        return deny(f"deleting {raw!r} would remove / , the home directory or a parent of the project")
    if any(_is_within(base, tmp, strict=True) for tmp in ctx.temp_dirs):
        return ALLOWED
    if base == project:
        what = "empties" if whole_contents else "deletes"
        return ask(f"{raw!r} {what} the whole project directory")
    if not _is_within(base, project, strict=True):
        return ask(f"{raw!r} is outside the project directory")
    if ".git" in base[len(project) :].split("/"):
        return ask(f"{raw!r} deletes git history")
    return ALLOWED


def _is_within(path: str, root: str, strict: bool = False) -> bool:
    """True if ``path`` is ``root`` or below it (only below when ``strict``)."""
    if path == root:
        return not strict
    return path.startswith(root.rstrip("/") + "/")
