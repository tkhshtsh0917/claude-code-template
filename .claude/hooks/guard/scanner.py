"""Split a shell command string into simple commands for the policy rules.

This is a conservative scanner, not a full shell parser. It follows quoting,
escapes, command separators, pipelines, command and process substitution,
subshell parentheses, comments and here-documents. Anything it cannot follow
raises ``ParseError`` so that the caller can fail closed.
"""

from __future__ import annotations

import shlex
from dataclasses import dataclass, field

from guard.lexing import find_close, is_redirect_amp, read_bodies, read_marker

PLACEHOLDER = "__SUBST__"
PIPES = ("|&", "|")
# Longest first, so that "||" is not read as a pipe.
OPERATORS = ("&&", "||", "|&", ";;", "|", ";", "&", "(", ")")
MAX_DEPTH = 8


class ParseError(ValueError):
    """Raised when the command cannot be scanned reliably."""


@dataclass
class Command:
    """A simple command plus the context the policy rules need."""

    words: list[str]
    pipeline: int
    inner: list[Command] = field(default_factory=list)
    heredoc: str = ""
    heredoc_expands: bool = False  # unquoted delimiter: $(...) in the body runs
    subshell: int = 0  # id of the outermost ( ... ) group it is in, 0 if none
    background: bool = False  # ended by &, so it runs in a subshell
    link: str = ""  # "&&" or "||" if the command only runs depending on the one before it


def parse(text: str, depth: int = 0) -> list[Command]:
    """Return the simple commands in ``text``, nested ones under ``inner``."""
    if depth > MAX_DEPTH:
        raise ParseError("command nesting is too deep")
    return _Scanner(text, depth).run()


def substitutions(body: str, depth: int) -> list[Command]:
    """The commands in ``$(...)`` and backquotes of an expanded here-document body.

    In such a body quotes are ordinary characters; only a backslash escapes.
    """
    found: list[Command] = []
    i = 0
    while i < len(body):
        if body[i] == "\\":
            i += 2
        elif body.startswith("$(", i):
            close = find_close(body, i + 2)
            found += parse(body[i + 2 : close], depth + 1)
            i = close + 1
        elif body[i] == "`":
            end = body.find("`", i + 1)
            if end < 0:
                raise ParseError("unterminated backquote in a here-document")
            found += parse(body[i + 1 : end], depth + 1)
            i = end + 1
        else:
            i += 1
    return found


class _Scanner:
    def __init__(self, text: str, depth: int) -> None:
        self.text = text
        self.depth = depth
        self.pos = 0
        self.buf: list[str] = []
        self.inner: list[Command] = []
        self.commands: list[Command] = []
        self.pipeline = 0
        self.pending: list[tuple[str, bool, int]] = []
        self.pending_expands: list[bool] = []
        self.paren_depth = 0
        self.groups = 0  # ( ... ) groups opened at depth 0 so far
        self.link = ""  # the && or || that joins the next command to the previous one
        self.continued = False  # the last token was |, && or ||, so a newline does not end the list

    def run(self) -> list[Command]:
        while self.pos < len(self.text):
            self._step()

        self._flush(pipe=False)
        if self.pending:
            raise ParseError("unterminated here-document")
        return self.commands

    def _step(self) -> None:
        text, pos = self.text, self.pos
        ch = text[pos]
        if ch == "'":
            self._single_quote()
        elif ch == '"':
            self._double_quote()
        elif ch == "\\":
            self._escape()
        elif ch == "#" and (pos == 0 or text[pos - 1] in " \t\n;&|()"):
            self.pos = text.find("\n", pos) if "\n" in text[pos:] else len(text)
        elif text.startswith(("$(", "<(", ">("), pos):
            self._substitution()
        elif ch == "`":
            self._backtick()
        elif text.startswith("<<<", pos):
            self.buf.append(" <<< ")  # a here-string; the word after it is data
            self.pos += 3
        elif text.startswith("<<", pos):
            self._heredoc_marker()
        elif ch == "\n":
            self._newline()
        else:
            self._operator_or_char()

    def _single_quote(self) -> None:
        end = self.text.find("'", self.pos + 1)
        if end < 0:
            raise ParseError("unterminated single quote")
        self.buf.append(self.text[self.pos : end + 1])
        self.pos = end + 1

    def _double_quote(self) -> None:
        self.buf.append('"')
        self.pos += 1
        while self.pos < len(self.text) and self.text[self.pos] != '"':
            if self.text[self.pos] == "\\":
                self._escape()
            elif self.text.startswith("$(", self.pos):
                self._substitution()
            elif self.text[self.pos] == "`":
                self._backtick()
            else:
                self.buf.append(self.text[self.pos])
                self.pos += 1

        if self.pos >= len(self.text):
            raise ParseError("unterminated double quote")
        self.buf.append('"')
        self.pos += 1

    def _escape(self) -> None:
        pair = self.text[self.pos : self.pos + 2]
        if pair != "\\\n":  # a backslash-newline only continues the line
            self.buf.append(pair)
        self.pos += 2

    def _substitution(self) -> None:
        close = find_close(self.text, self.pos + 2)
        self.inner.extend(parse(self.text[self.pos + 2 : close], self.depth + 1))
        self.buf.append(PLACEHOLDER)
        self.pos = close + 1

    def _backtick(self) -> None:
        end = self.pos + 1
        while end < len(self.text) and self.text[end] != "`":
            end += 2 if self.text[end] == "\\" else 1
        if end >= len(self.text):
            raise ParseError("unterminated backquote")

        self.inner.extend(parse(self.text[self.pos + 1 : end], self.depth + 1))
        self.buf.append(PLACEHOLDER)
        self.pos = end + 1

    def _heredoc_marker(self) -> None:
        start = self.pos
        delimiter, strip_tabs, self.pos = read_marker(self.text, self.pos)
        if not delimiter:
            raise ParseError("here-document without a delimiter")
        self.pending.append((delimiter, strip_tabs, len(self.commands)))
        self.pending_expands.append(not any(c in self.text[start : self.pos] for c in "'\"\\"))
        self.buf.append(" ")

    def _newline(self) -> None:
        if self.continued and not "".join(self.buf).strip():
            self.pos += 1  # `curl x |` + newline + `sh` is still one pipeline
            return
        self._flush(pipe=False)
        self.link = ""
        self.pos += 1
        if self.pending:
            bodies, self.pos = read_bodies(self.text, self.pos, self.pending)
            for (owner, body), expands in zip(bodies, self.pending_expands):
                if owner >= len(self.commands):
                    raise ParseError("here-document without a command")
                self.commands[owner].heredoc += body
                self.commands[owner].heredoc_expands |= expands
            self.pending, self.pending_expands = [], []

    def _operator_or_char(self) -> None:
        text, pos = self.text, self.pos
        redirect = pos > 0 and text[pos - 1] in "<>"
        for op in OPERATORS:
            if text.startswith(op, pos) and not (redirect or is_redirect_amp(text, pos)):
                self._operator(op)
                self.pos += len(op)
                return

        if text[pos] in "<>" and _ends_word("".join(self.buf)):
            self.buf.append(" ")  # `curl x>f` is `curl x` writing to `f`, as the shell reads it
        self.buf.append(text[pos])
        self.pos += 1

    def _operator(self, op: str) -> None:
        # Parentheses do not end a pipeline: in `curl x | (bash)` the shell still reads the download.
        before = len(self.commands)
        self._flush(pipe=op in PIPES or op in "()")
        self.continued = op in PIPES or op in ("&&", "||")
        if op in ("&&", "||"):
            self.link = op
        elif op in (";", ";;", "&"):
            self.link = ""
        if op == "(":
            self.groups += self.paren_depth == 0
            self.paren_depth += 1
        elif op == ")":
            self.paren_depth = max(0, self.paren_depth - 1)
        elif op == "&" and len(self.commands) > before:
            self.commands[-1].background = True

    def _flush(self, pipe: bool) -> None:
        raw = "".join(self.buf).strip()
        if raw:
            try:
                words = shlex.split(raw, posix=True)
            except ValueError as exc:
                raise ParseError(str(exc)) from exc
            group = self.groups if self.paren_depth else 0
            self.commands.append(Command(words, self.pipeline, self.inner, subshell=group, link=self.link))
            self.continued = False

        self.buf, self.inner = [], []
        if not pipe:
            self.pipeline += 1


def _ends_word(before: str) -> bool:
    """True if a ``<`` or ``>`` after ``before`` ends a word rather than continuing a redirect.

    ``2>``, ``>>`` and ``<>`` keep their prefix: a file descriptor number or the operator itself.
    """
    if not before or before[-1].isspace():
        return False
    last = before.split()[-1]
    return not (last.isdigit() or last[-1] in "<>&")
