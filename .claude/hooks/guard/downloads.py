"""Track files that a command line downloads, to catch ``curl -o f && sh f``.

Only one command string is considered, so a download in one tool call and its
execution in a later call is not linked here; the sandbox's network allowlist
is what limits that case.
"""

from __future__ import annotations

import posixpath
from collections.abc import Iterable

from guard.invocation import Invocation
from guard.rules_exec import DOWNLOADERS, is_interpreter

_OUTPUT_OPTIONS = frozenset(["-o", "--output", "-O", "--output-document"])


def written_files(inv: Invocation, words: list[str]) -> set[str]:
    """Basenames of files a downloader invocation writes to."""
    if inv.name not in DOWNLOADERS:
        return set()

    names: set[str] = set()
    args = list(inv.args)
    for i, arg in enumerate(args[:-1]):
        if arg in _OUTPUT_OPTIONS:
            names.add(args[i + 1])
    for i, word in enumerate(words[:-1]):
        if word in (">", ">>", ">|"):
            names.add(words[i + 1])
    names.update(word.lstrip(">|") for word in words if word.startswith(">") and len(word.lstrip(">|")) > 0)
    return {posixpath.basename(name) for name in names if name and name != "-"}


def runs_downloaded(inv: Invocation, words: list[str], downloaded: Iterable[str]) -> bool:
    """True if ``inv`` executes or interprets one of the ``downloaded`` files."""
    downloaded = set(downloaded)
    if not downloaded:
        return False
    if "/" in words[0] and inv.name in downloaded:
        return True  # ./install.sh
    if not is_interpreter(inv.name):
        return False
    for arg in inv.args:  # only the script argument counts, not data files after it
        if arg in ("-c", "-m", "-e", "-E"):
            return False  # inline code or a module, not a file
        if not arg.startswith("-"):
            return posixpath.basename(arg) in downloaded
    return False
