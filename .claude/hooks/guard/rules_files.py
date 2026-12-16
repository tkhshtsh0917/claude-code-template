"""Rules for commands that delete files or wipe disks: rm, find, mkfs, dd."""

from __future__ import annotations

from fnmatch import fnmatchcase

from guard.invocation import Invocation
from guard.model import ALLOWED, Context, Level, Verdict, ask, capped, deny, strongest
from guard.paths import expand, judge_delete
from guard.protected import PROJECT_FILES

_FIND_GLOBAL = frozenset(["-H", "-L", "-P"])
_FIND_EXEC = frozenset(["-exec", "-execdir", "-ok", "-okdir"])
_FIND_FILTERS = frozenset(
    "-name -iname -path -ipath -regex -iregex -type -newer -mtime -mmin -size -user -empty".split()
)
# Filters that pick files by name; the others (-type f, -user me) can still match the whole tree.
_FIND_NAME_FILTERS = frozenset("-name -iname -path -ipath -regex -iregex".split())
_FIND_REVERSERS = frozenset(["-o", "-or", "!", "-not", ","])
_DISKUTIL_WIPE = ("erase", "zerodisk", "securerase", "partitiondisk", "reformat")


def check_files(inv: Invocation, ctx: Context) -> Verdict:
    """Judge deletions and disk wiping."""
    if inv.name == "rm":
        return _rm(inv, ctx)
    if inv.name == "find":
        return _find(inv, ctx)
    if inv.name == "mv":  # moving a path away removes it from where it was
        sources = [a for a in inv.args if not a.startswith("-")][:-1]
        return strongest(judge_delete(source, ctx) for source in sources)
    if inv.name == "rsync" and any(a.startswith(("--delete", "--del", "--remove-source-files")) for a in inv.args):
        return _rsync_delete(inv, ctx)
    if inv.name.startswith("mkfs") or inv.name == "wipefs":
        return deny(f"{inv.name} formats a disk")
    if inv.name == "diskutil" and any(a.lower().startswith(_DISKUTIL_WIPE) for a in inv.args):
        return deny("diskutil would erase a disk")
    if inv.name == "dd" and any(a.startswith("of=/dev/") for a in inv.args):
        return deny("dd would write to a raw device")
    return ALLOWED


def _rm(inv: Invocation, ctx: Context) -> Verdict:
    recursive, targets = _rm_arguments(inv.args)
    if inv.via_xargs:
        return ask("rm through xargs deletes paths that cannot be checked in advance")

    verdict = strongest(judge_delete(target, ctx) for target in targets)
    # Without -r, rm cannot remove a directory tree, so nothing is fatal.
    return verdict if recursive else capped(verdict, Level.ASK)


def _rm_arguments(args: tuple[str, ...]) -> tuple[bool, list[str]]:
    recursive, targets, options_done = False, [], False
    for arg in args:
        if options_done or arg == "-" or not arg.startswith("-"):
            targets.append(arg)
        elif arg == "--":
            options_done = True
        elif arg.startswith("--"):
            recursive = recursive or arg == "--recursive"
        else:
            recursive = recursive or bool(set(arg[1:]) & {"r", "R"})
    return recursive, targets


def _rsync_delete(inv: Invocation, ctx: Context) -> Verdict:
    """rsync --delete removes files under the destination; --remove-source-files under the sources."""
    paths = [a for a in inv.args if not a.startswith("-")]
    if len(paths) < 2:
        return ask("rsync with deletion and no clear source and destination")
    remote = [p for p in paths if ":" in p.split("/", 1)[0]]
    if remote:
        return ask(f"rsync deletes files on {remote[0]!r}")
    checked = paths if "--remove-source-files" in inv.args else paths[-1:]
    return strongest(judge_delete(path, ctx) for path in checked)


def _find(inv: Invocation, ctx: Context) -> Verdict:
    roots, expression = _find_split(inv.args)
    deletes = "-delete" in expression or any(
        expression[i] in _FIND_EXEC and expression[i + 1].rsplit("/", 1)[-1] == "rm" for i in range(len(expression) - 1)
    )
    if not deletes:
        return ALLOWED

    filtered = any(word in _FIND_FILTERS for word in expression)
    verdicts = []
    for root in roots or ["."]:
        if _narrow_names(expression) and expand(root, ctx) == ctx.project_dir:
            continue  # e.g. find . -name '*.pyc' -delete
        verdict = judge_delete(root, ctx)
        verdicts.append(capped(verdict, Level.ASK) if filtered else verdict)
    return strongest(verdicts)


def _narrow_names(expression: list[str]) -> bool:
    """True if ``-name`` patterns limit the deletion to files that are not protected.

    ``-name '*'``, a pattern matching a protected name, ``-path``, ``-regex`` or an ``-o`` or ``!``
    that could reverse the condition all leave the deletion as wide as the folder.
    """
    if _FIND_REVERSERS & set(expression):
        return False
    patterns = [expression[i + 1] for i, word in enumerate(expression[:-1]) if word in ("-name", "-iname")]
    if not patterns or (_FIND_NAME_FILTERS - {"-name", "-iname"}) & set(expression):
        return False
    names = {part for path in PROJECT_FILES for part in path.split("/")}
    return not any(fnmatchcase(name.lower(), pattern.lower()) for pattern in patterns for name in names)


def _find_split(args: tuple[str, ...]) -> tuple[list[str], list[str]]:
    words = list(args)
    while words and (words[0] in _FIND_GLOBAL or words[0].startswith("-O")):
        words.pop(0)

    roots: list[str] = []
    while words and words[0][:1] not in ("-", "(", "!"):
        roots.append(words.pop(0))
    return roots, words
