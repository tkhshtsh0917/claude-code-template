"""find with -delete or -exec rm: what it can reach, including protected files inside the folders it walks.

Only the tests before the first deleting action narrow what it deletes (``find . -delete -name x``
deletes everything). A ``-name`` pattern counts as narrow only when no protected name matches it
and, for the protected files that exist on disk under the folders searched, no file or folder name
matches it either: a folder's name says nothing about the names of the files inside it. Caches
(``__pycache__``) inside protected folders are not counted, so ``find . -name '*.pyc' -delete`` stays
allowed.
"""

from __future__ import annotations

import os
from fnmatch import fnmatchcase

from guard.model import ALLOWED, Context, Level, Verdict, ask, capped, strongest
from guard.paths import expand, judge_delete
from guard.protected import PROJECT_FILES, project_roots

_GLOBAL = frozenset(["-H", "-L", "-P"])
_EXEC = frozenset(["-exec", "-execdir", "-ok", "-okdir"])
_FILTERS = frozenset("-name -iname -path -ipath -regex -iregex -type -newer -mtime -mmin -size -user -empty".split())
_WIDE_NAME_FILTERS = frozenset("-path -ipath -regex -iregex".split())  # they can match whole folders
_REVERSERS = frozenset(["-o", "-or", "!", "-not", ","])
_CACHES = frozenset(["__pycache__"])
_MAX_ENTRIES = 5000  # a protected folder bigger than this is not searched; the deletion asks instead


def check_find(args: tuple[str, ...], ctx: Context) -> Verdict:
    """Judge a find command; ALLOWED when it deletes nothing."""
    follows, roots, expression = _split(args)
    action = _first_delete(expression)
    if action is None:
        return ALLOWED

    tests = expression[:action]
    patterns = _narrow_patterns(tests)
    filtered = any(word in _FILTERS for word in tests)
    verdicts = []
    for root in roots or ["."]:
        reached = _protected_reached(root, patterns, follows, ctx)
        if reached:
            verdicts.append(ask(f"find {root!r} can delete {reached!r}, which controls Claude Code, git hooks or CI"))
        if reached or not (patterns and expand(root, ctx) == ctx.project_dir):  # find . -name '*.pyc' -delete
            verdict = judge_delete(root, ctx)
            verdicts.append(capped(verdict, Level.ASK) if filtered else verdict)
    return strongest(verdicts)


def _first_delete(expression: list[str]) -> int | None:
    for i, word in enumerate(expression):
        if word == "-delete":
            return i
        if word in _EXEC and i + 1 < len(expression) and expression[i + 1].rsplit("/", 1)[-1] == "rm":
            return i
    return None


def _narrow_patterns(tests: list[str]) -> list[str]:
    """The ``-name`` patterns that limit the deletion, or [] when nothing provably does.

    ``-name '*'``, a pattern matching a protected name, ``-path`` or ``-regex``, and an ``-o`` or ``!``
    that could reverse the condition leave the deletion as wide as the folder.
    """
    if _REVERSERS & set(tests) or _WIDE_NAME_FILTERS & set(tests):
        return []
    patterns = [tests[i + 1].lower() for i, word in enumerate(tests[:-1]) if word in ("-name", "-iname")]
    names = {part.lower() for path in PROJECT_FILES for part in path.split("/")}
    return [] if any(fnmatchcase(name, pattern) for pattern in patterns for name in names) else patterns


def _protected_reached(root: str, patterns: list[str], follows: bool, ctx: Context) -> str:
    """A protected path under (or holding) ``root`` that the deletion could remove, or ''."""
    path = expand(root, ctx)
    if path is None:
        return ""  # a variable: judge_delete asks
    for project in project_roots(ctx):
        for name in PROJECT_FILES:
            protected = project.rstrip("/") + "/" + name
            if _within(path, protected):
                return protected  # as rm asks for any file in a protected folder
            if _within(protected, path) and (not patterns or _matching_entry(protected, patterns, follows)):
                return protected
    return ""


def _matching_entry(start: str, patterns: list[str], follows: bool) -> bool:
    """True if a file or folder at or below ``start`` matches a pattern, or the search cannot finish."""
    if not os.path.lexists(start):
        return False
    if not os.path.isdir(start) or os.path.islink(start):
        return _matches(os.path.basename(start), patterns) or (follows and os.path.islink(start))
    seen = 0
    for folder, folders, files in os.walk(start, followlinks=False):
        folders[:] = [name for name in folders if name not in _CACHES]
        for name in folders + files:
            seen += 1
            linked = follows and os.path.islink(os.path.join(folder, name))
            if seen > _MAX_ENTRIES or linked or _matches(name, patterns):
                return True
    return False


def _matches(name: str, patterns: list[str]) -> bool:
    return any(fnmatchcase(name.lower(), pattern) for pattern in patterns)


def _within(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def _split(args: tuple[str, ...]) -> tuple[bool, list[str], list[str]]:
    words, follows = list(args), False
    while words and (words[0] in _GLOBAL or words[0].startswith("-O")):
        follows = follows or words[0] == "-L"
        words.pop(0)

    roots: list[str] = []
    while words and words[0][:1] not in ("-", "(", "!"):
        roots.append(words.pop(0))
    return follows, roots, words
