"""Character-level helpers for the scanner: here-documents and brackets.

Bodies are cut out of the command text so they are never mistaken for
commands. The policy decides later whether a body is executed: it is when the
same pipeline contains a shell, as in ``bash <<EOF`` or ``cat <<EOF | sh``.
"""

from __future__ import annotations

from collections.abc import Sequence

_STOP = " \t\n;&|<>()"


def read_marker(text: str, pos: int) -> tuple[str, bool, int]:
    """Read ``<<WORD`` or ``<<-WORD`` at ``pos``.

    Returns:
        The delimiter with quotes removed, whether leading tabs are stripped,
        and the position after the marker.
    """
    pos += 2
    strip_tabs = text.startswith("-", pos)
    pos += 1 if strip_tabs else 0
    while pos < len(text) and text[pos] in " \t":
        pos += 1

    start = pos
    while pos < len(text) and text[pos] not in _STOP:
        pos += 1
        if text[pos - 1] in "'\"":
            end = text.find(text[pos - 1], pos)
            pos = len(text) if end < 0 else end + 1

    delimiter = text[start:pos].replace("'", "").replace('"', "").replace("\\", "")
    return delimiter, strip_tabs, pos


def read_bodies(text: str, pos: int, pending: Sequence[tuple[str, bool, int]]) -> tuple[list[tuple[int, str]], int]:
    """Read one body per pending marker, in order, starting at ``pos``.

    Returns:
        ``(owner index, body)`` pairs and the position after the last body.

    Raises:
        ValueError: if a delimiter line is missing.
    """
    bodies: list[tuple[int, str]] = []
    for delimiter, strip_tabs, owner in pending:
        lines: list[str] = []
        while True:
            if pos >= len(text):
                raise ValueError(f"here-document {delimiter!r} is not terminated")
            end = text.find("\n", pos)
            end = len(text) if end < 0 else end
            line = text[pos:end]
            pos = end + 1
            if (line.lstrip("\t") if strip_tabs else line) == delimiter:
                break
            lines.append(line)
        bodies.append((owner, "\n".join(lines) + "\n"))

    return bodies, pos


def is_redirect_amp(text: str, pos: int) -> bool:
    """True for the ``&`` in ``&>file`` or ``2>&1``, which is not a separator."""
    return text[pos] == "&" and text.startswith(">", pos + 1)


def find_close(text: str, start: int) -> int:
    """Index of the parenthesis that closes a substitution opened before ``start``."""
    depth, i, quote = 1, start, ""
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\" and quote != "'":
                i += 1
            elif ch == quote:
                quote = ""
        elif ch == "\\":
            i += 1
        elif ch in "'\"`":
            quote = ch
        elif ch in "()":
            depth += 1 if ch == "(" else -1
            if depth == 0:
                return i
        i += 1
    raise ValueError("unbalanced parenthesis")
