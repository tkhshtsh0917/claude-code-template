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


def written_files(inv: Invocation, words: list[str]) -> set[str]:
    """Basenames of files a downloader invocation writes to."""
    if inv.name not in DOWNLOADERS:
        return set()

    names: set[str] = set()
    args = list(inv.args)
    remote_name = inv.name == "wget" or "--remote-name" in args or "--remote-name-all" in args
    for i, arg in enumerate(args):
        following = args[i + 1] if i + 1 < len(args) else ""
        if arg in ("--output", "--output-document"):
            names.add(following)
        elif arg.startswith(("--output=", "--output-document=")):
            names.add(arg.split("=", 1)[1])
        elif arg.startswith("-") and not arg.startswith("--"):
            # curl's -O takes no value and saves under the URL's name; elsewhere -O names the file.
            letter = "o" if inv.name == "curl" or "o" in arg else "O"
            before, found, attached = arg[1:].partition(letter)
            remote_name = remote_name or (inv.name == "curl" and "O" in before + ("" if found else attached))
            if found:
                names.add(attached or following)  # -o f, -ofile, or a cluster such as -fsSLo f
    urls = [arg.split("?", 1)[0].rstrip("/") for arg in args if "://" in arg]
    if remote_name:
        names.update(urls)  # saved under the URL's file name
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
