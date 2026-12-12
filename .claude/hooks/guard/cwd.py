"""Track the directories a command may run in as ``cd`` commands go by.

The shell skips a ``cd`` after a failed ``&&``, after a successful ``||`` and
in the untaken branch of an ``if`` or a loop. Its effect also ends with the
subshell, pipeline or background job it ran in. Where the guard cannot tell
whether a ``cd`` ran, it keeps both directories and judges later commands in
each of them, so the stricter verdict wins. A ``cd`` that the shell certainly
reaches is assumed to succeed. After ``popd``, ``eval``, ``source`` or ``.``,
or a function whose body changes directory, the directory is unknown.
"""

from __future__ import annotations

from guard.invocation import Invocation
from guard.model import Context
from guard.paths import expand
from guard.scanner import Command

_OPENERS = frozenset(["if", "while", "until", "for", "select", "case"])
_CLOSERS = frozenset(["fi", "done", "esac"])
_MAX_CANDIDATES = 4
_UNTRACKED = frozenset(["popd", "eval", "source", "."])  # may change directory in ways not followed here
_DIRECTORY_CHANGERS = frozenset(["cd", "pushd", "popd"])


class Directories:
    """The contexts (working directories) in which the next command may run."""

    def __init__(self, ctx: Context) -> None:
        self.current = [ctx]
        self._base = ctx
        self._outside = [ctx]  # candidates outside any ( ... ) group
        self._group = 0
        self._list_start = [ctx]  # candidates when the current && / || list began
        self._skipped: list[Context] = []  # directories that remain possible if a cd in this list did not run
        self._impure = False  # an || was seen in this list
        self._saved: tuple[list[Context], list[Context], bool] = ([ctx], [], False)  # outer list state
        self._depth = 0  # nesting of if / loop / case constructs

    def enter(self, command: Command) -> list[Context]:
        """Account for the operator before ``command``; return where it may run."""
        if self._group and command.subshell != self._group:  # leaving a ( ... ) group: its cd does not leak
            self.current, self._group = list(self._outside), 0
            self._list_start, self._skipped, self._impure = self._saved

        if command.link == "":
            self.current = _merge(self.current, self._skipped)
            self._begin_list()
        elif command.link == "||":
            self.current = _merge(self.current, self._list_start, self._skipped)
            self._impure = True

        if not self._group:
            self._outside = list(self.current)
        if command.subshell != self._group:  # entering a group: keep the outer list's state for later
            self._saved = (self._list_start, self._skipped, self._impure)
            self._group = command.subshell
            self._begin_list()

        first = command.words[0] if command.words else ""
        self._depth += first in _OPENERS
        return self.current

    def leave(self, command: Command, inv: Invocation | None, isolated: bool) -> None:
        """Apply the ``cd`` of ``inv``, unless it ran ``isolated`` (pipeline or background job)."""
        first = command.words[0] if command.words else ""
        if inv is not None and inv.name in ("cd", "pushd") and not isolated:
            moved = [_after_cd(inv, ctx) for ctx in self.current]
            if self._depth or self._impure:
                self.current = _merge(self.current, moved)  # it may not have run
            else:
                if command.link == "&&":
                    self._skipped = _merge(self._skipped, self.current)  # skipped if the list failed before it
                self.current = _merge(moved)
        if _untracked(command, inv, isolated):
            self.current = [self._base.with_cwd("")]
        if first in _CLOSERS:
            self._depth = max(0, self._depth - 1)

        if len(self.current) > _MAX_CANDIDATES:
            self.current = [self._base.with_cwd("")]  # too many to follow: treat the directory as unknown
        if not self._group:
            self._outside = list(self.current)

    def _begin_list(self) -> None:
        self._list_start, self._skipped, self._impure = list(self.current), [], False


def _untracked(command: Command, inv: Invocation | None, isolated: bool) -> bool:
    """True after a command that may change directory where this class cannot follow it.

    ``f() { cd ~; }`` arrives as ``f`` and ``{ cd ~`` in one pipeline, so the body looks
    isolated; ``function f { cd ~; }`` arrives as one command named ``function``.
    """
    if inv is not None and inv.name in _UNTRACKED and not isolated:
        return True
    first = command.words[0] if command.words else ""
    defines_function = first == "function" or (first == "{" and isolated)
    return defines_function and bool(_DIRECTORY_CHANGERS & set(command.words))


def _merge(*groups: list[Context]) -> list[Context]:
    """Join candidate lists, keeping one context per working directory."""
    seen: dict[str, Context] = {}
    for group in groups:
        for ctx in group:
            seen.setdefault(ctx.cwd, ctx)
    return list(seen.values())


def _after_cd(inv: Invocation, ctx: Context) -> Context:
    """Follow ``cd``/``pushd``; an unknowable destination makes ``cwd`` empty."""
    targets = [arg for arg in inv.args if not arg.startswith("-")]
    if "-" in inv.args:
        return ctx.with_cwd("")
    return ctx.with_cwd(expand(targets[0] if targets else "~", ctx) or "")
