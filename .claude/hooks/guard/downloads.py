"""Track files that a command line downloads, to catch ``curl -o f && sh f``.

A file counts as downloaded when a downloader writes it, when a command fed a
download through a pipe writes it (``| tee f``, ``| cat > f``, ``| sed ... > f``),
or when it is a copy or a rename of such a file.
It counts as run when a program, a script interpreter or ``uv run`` gets it as
its script, an interpreter reads it on standard input (``bash < f``,
``uv run python < f``, ``cat f | bash``), or Python runs it as a module
(``python -m f`` after saving ``f.py``). Only one command string is considered, so a download in one
tool call and its execution in a later call is not linked here; the sandbox's
network allowlist is what limits that case.
"""

from __future__ import annotations

import posixpath
from collections.abc import Iterable

from guard.invocation import SHELLS, Invocation
from guard.rules_exec import DOWNLOADERS, is_interpreter
from guard.runners import runner_command

# Options of interpreters that take the next word as their value, not as the script.
_VALUE_OPTIONS = frozenset(["-o", "+o", "--rcfile", "--init-file", "-W", "-X"])
_COPIERS = frozenset(["cp", "mv", "install", "ln"])
# Options that make an interpreter run inline code or a module instead of a script file. bash -e
# means errexit and python -E ignores the environment; perl -E is code like -e.
_INLINE = {
    **{shell: ("-c",) for shell in SHELLS},
    "python": ("-c", "-m"),
    "perl": ("-e", "-E"),
    "ruby": ("-e",),
    "node": ("-e", "--eval", "-p", "--print"),
}


def written_files(inv: Invocation, words: list[str], downloaded: Iterable[str] = (), piped: bool = False) -> set[str]:
    """Basenames of files that now hold downloaded content.

    ``piped`` says that a downloader's output reaches this command through a pipe.
    """
    positional = [arg for arg in inv.args if not arg.startswith("-")]
    if piped:  # tee f, cat > f, sed ... > f: what reaches the file came from the download
        return {posixpath.basename(arg) for arg in (positional if inv.name == "tee" else []) + list(inv.redirects)}
    if (
        inv.name in _COPIERS
        and len(positional) > 1
        and {posixpath.basename(a) for a in positional[:-1]} & set(downloaded)
    ):
        return {posixpath.basename(positional[-1])}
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
    if inv.name == "uv" and (command := runner_command("uv", inv.args).argv):
        program = Invocation(posixpath.basename(command[0]), command[1:])
        stdin = is_interpreter(program.name) and script_argument(program) is None and input_files(words) & downloaded
        return (
            posixpath.basename(command[0]) in downloaded or _interprets(program, downloaded) or bool(stdin)
        )  # uv run python < install.py passes its input on
    if not is_interpreter(inv.name):
        return False
    if _module_files(inv) & downloaded:
        return True  # python -m install, after saving install.py
    script = script_argument(inv)
    if script is None:
        return bool(input_files(words) & downloaded)  # bash < install.sh
    return posixpath.basename(script) in downloaded


def _interprets(inv: Invocation, downloaded: set[str]) -> bool:
    script = script_argument(inv) if is_interpreter(inv.name) else ""
    return bool(_module_files(inv) & downloaded) or (bool(script) and posixpath.basename(script or "") in downloaded)


def _module_files(inv: Invocation) -> set[str]:
    """The file names ``python -m pkg.mod`` could run: ``mod.py``, or a package's ``__main__.py``.

    Files are tracked by name only, so a module of the same name elsewhere is treated alike.
    """
    if inv.name.rstrip("0123456789.") != "python":
        return set()
    args = list(inv.args)
    while args:
        arg = args.pop(0)
        flags, found, attached = arg[1:].partition("m") if arg.startswith("-") and arg[1:2] != "-" else ("", "", "")
        if found and not set(flags) & set("WXc"):  # -m demo, -mdemo, -Im demo
            module = attached or (args[0] if args else "")
            return {module.rsplit(".", 1)[-1] + ".py", "__main__.py"} if module else set()
        if arg in _VALUE_OPTIONS and args:
            args.pop(0)
        elif arg == "-c" or not arg.startswith("-"):
            break  # inline code or a script: a later -m is the script's own argument
    return set()


def script_argument(inv: Invocation) -> str | None:
    """The script file an interpreter runs: ``None`` when it reads standard input, ``""`` for inline code."""
    inline = _INLINE.get(inv.name.rstrip("0123456789."), ("-c", "-m", "-e"))
    args = list(inv.args)
    while args:
        arg = args.pop(0)
        if arg in inline:
            return ""  # inline code or a module, not a file
        if arg in _VALUE_OPTIONS and args:
            args.pop(0)
        elif not arg.startswith(("-", "+")):
            return arg  # only the script argument counts, not data files after it
    return None


def input_files(words: list[str]) -> set[str]:
    """Basenames of the files a command reads on standard input (``< file``)."""
    names = set()
    for i, word in enumerate(words):
        if word == "<" and i + 1 < len(words):
            names.add(words[i + 1])
        elif word.startswith("<") and not word.startswith(("<<", "<(", "<&", "<>")) and len(word) > 1:
            names.add(word[1:])
    return {posixpath.basename(name) for name in names}


def reads_downloaded(inv: Invocation, words: list[str], downloaded: Iterable[str]) -> bool:
    """True if ``inv`` passes a downloaded file's content down a pipe (``cat f |``, ``< f``)."""
    downloaded = set(downloaded)
    named = {posixpath.basename(arg) for arg in inv.args if not arg.startswith("-")}
    return bool(downloaded & (input_files(words) | (named if inv.name in ("cat", "tac", "head", "tail") else set())))
