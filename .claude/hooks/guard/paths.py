"""Judge how dangerous it is to delete a path, reading the disk only to resolve links above the project.

A path is resolved against the ``Context`` (``~``, ``$HOME``, ``$PWD``,
``$CLAUDE_PROJECT_DIR`` and a ``$TMPDIR`` the hook saw set are understood). Deleting inside
the project or a temp directory is allowed; deleting the project itself, its
``.git`` or anything else outside it asks; deleting the filesystem root, the
home directory, a top-level directory, an ancestor of the project, or a path
that collapses to one of these when a variable is empty is denied.
"""

from __future__ import annotations

import os
import posixpath
import re

from guard.model import ALLOWED, Context, Verdict, ask, deny, strongest
from guard.scanner import PLACEHOLDER

# ${NAME}, ${NAME:-default} and other modifiers, or $NAME.
_LEADING_VAR = re.compile(r"^\$(?:\{([A-Za-z_][A-Za-z0-9_]*)[^}]*\}|([A-Za-z_][A-Za-z0-9_]*))")
_ANY_VAR = re.compile(r"\$\{[^}]*\}|\$[A-Za-z_][A-Za-z0-9_]*|\$'[^']*'|" + PLACEHOLDER)
GLOB = re.compile(r"[*?\[]")
_BRACE = re.compile(r"\{([^{}]*,[^{}]*)\}")  # an innermost {a,b} list
_RANGE = re.compile(r"\{[^{},]*\.\.[^{},]*\}")  # {1..9}
_MAX_BRACES = 8


def judge_delete(raw: str, ctx: Context) -> Verdict:
    """Classify deleting ``raw`` (a target as written on the command line)."""
    alternatives = brace_expand(raw)
    if alternatives is None:
        return ask(f"cannot verify what the brace expression {raw!r} expands to")
    if alternatives != [raw]:
        return strongest(judge_delete(alternative, ctx) for alternative in alternatives)

    path = expand(raw, ctx)
    if path is None:
        return _unknown_variable(raw)

    parts = path.split("/")
    first_glob = next((i for i, part in enumerate(parts) if GLOB.search(part)), None)
    if first_glob is None:
        return _judge_resolved(path, False, raw, ctx)
    # A glob anywhere in the path can match the whole directory above it.
    base = "/".join(parts[:first_glob]) or "/"
    return _judge_resolved(base, True, raw, ctx)


def brace_expand(raw: str) -> list[str] | None:
    """Expand ``{a,b}`` lists as the shell does; ``None`` for ranges or too many words.

    Quoting is already removed when this runs, so a quoted brace is expanded
    too; that can only make the verdict stricter.
    """
    words = [raw]
    for _ in range(_MAX_BRACES):
        expanded: list[str] = []
        for word in words:
            match = _BRACE.search(word)
            if not match:
                expanded.append(word)
                continue
            head, tail = word[: match.start()], word[match.end() :]
            expanded += [head + choice + tail for choice in match.group(1).split(",")]
        if expanded == words:
            return None if _RANGE.search(raw) else words
        words = expanded
    return None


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
    return in_project_spelling(posixpath.normpath(text), ctx)


def in_project_spelling(path: str, ctx: Context, whole: bool = False) -> str:
    """``path`` written from the project's path when it reaches the project by another one.

    A link above the project gives it two spellings (``/tmp`` and ``/private/tmp`` on macOS);
    the checks compare text, so a path in the other spelling would look outside the project.
    The last part is resolved only with ``whole`` (for a working directory): deleting a link
    removes the link, not what it points to. This is the one place that reads the disk.
    """
    if not ctx.project_real or _is_within(path, ctx.project_dir):
        return path
    head, tail = posixpath.split(path)
    real = os.path.realpath(path) if whole or not tail else posixpath.join(os.path.realpath(head), tail)
    if _is_within(real, ctx.project_real):
        return ctx.project_dir.rstrip("/") + real[len(ctx.project_real.rstrip("/")) :]
    return path


def _known_variable(name: str, ctx: Context) -> str | None:
    # Only TMPDIR, and only when the hook saw it set: TMP or TEMP may be unset in the
    # command's shell, where "$TMP"/* becomes /*.
    values = {"HOME": ctx.home, "PWD": ctx.cwd, "CLAUDE_PROJECT_DIR": ctx.project_dir, "TMPDIR": ctx.tmpdir}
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
    # The project's own checks come first: a project cloned into a temp folder is still the project.
    if base == project:
        what = "empties" if whole_contents else "deletes"
        return ask(f"{raw!r} {what} the whole project directory")
    if _is_within(base, project, strict=True) and ".git" in base[len(project) :].split("/"):
        return ask(f"{raw!r} deletes git history")
    if any(_is_within(base, tmp, strict=True) for tmp in ctx.temp_dirs):
        return ALLOWED
    if not _is_within(base, project, strict=True):
        return ask(f"{raw!r} is outside the project directory")
    return ALLOWED


def _is_within(path: str, root: str, strict: bool = False) -> bool:
    """True if ``path`` is ``root`` or below it (only below when ``strict``)."""
    if path == root:
        return not strict
    return path.startswith(root.rstrip("/") + "/")
