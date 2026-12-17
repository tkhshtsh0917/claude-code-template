"""Read uv's own options, so the guard finds uv's subcommand and the program ``uv run`` starts.

An option the guard does not know could take the next word as its value or leave it as the
program, so it makes the command unclear (the guard then asks) instead of being guessed. The
lists follow ``uv --help`` and ``uv run --help`` (uv 0.11); global options may also come after
the subcommand. Long options may carry their value after ``=``; short ones may be joined
(``-qp3.12``, ``-wrich``).
"""

from __future__ import annotations

from dataclasses import dataclass

_GLOBAL_VALUED = frozenset(
    """--cache-dir --color --allow-insecure-host --directory --project --config-file
    --python-preference --preview-features""".split()
)
_GLOBAL_FLAGS = frozenset(
    """-n --no-cache --managed-python --no-managed-python --no-python-downloads -q --quiet -v --verbose
    --system-certs --native-tls --offline --no-progress --no-config --preview --no-preview
    -h --help -V --version""".split()
)
_RUN_VALUED = _GLOBAL_VALUED | frozenset(
    """--extra --no-extra --group --no-group --only-group --no-editable-package --env-file -w --with
    --with-editable --with-requirements --package --python-platform --index --default-index -i --index-url
    --extra-index-url -f --find-links --index-strategy --keyring-provider -P --upgrade-package --upgrade-group
    --resolution --prerelease --fork-strategy --exclude-newer --exclude-newer-package --no-sources-package
    --reinstall-package --link-mode -C --config-setting --config-settings-package --no-build-isolation-package
    --no-build-package --no-binary-package --refresh-package -p --python""".split()
)
_RUN_FLAGS = _GLOBAL_FLAGS | frozenset(
    """--all-extras --no-dev --no-default-groups --all-groups -m --module --only-dev --no-editable --exact
    --no-env-file --isolated --active --no-sync --locked --frozen -s --script --gui-script --all-packages
    --no-project --no-index -U --upgrade --no-sources --reinstall --compile-bytecode --no-build-isolation
    --no-build --no-binary --refresh""".split()
)
_ALIASES = {"-w": "--with", "-p": "--python"}

Pairs = list[tuple[str, str]]


@dataclass(frozen=True)
class UvCommand:
    """uv's subcommand, its options as (long name, value) pairs, and the words after them."""

    subcommand: str = ""
    options: tuple[tuple[str, str], ...] = ()
    rest: tuple[str, ...] = ()
    unclear: str = ""


def read_uv(args: tuple[str, ...]) -> UvCommand:
    """Split ``uv args``; for ``uv run``, ``rest`` is the program and its arguments."""
    pairs, words, unclear = read_options(args, _GLOBAL_VALUED, _GLOBAL_FLAGS)
    if unclear or not words:
        return UvCommand(unclear=unclear)
    if words[0] != "run":
        return UvCommand(words[0], tuple(pairs), words[1:])
    more, program, unclear = read_options(words[1:], _RUN_VALUED, _RUN_FLAGS)
    return UvCommand("run", tuple(pairs + more), program, unclear)


def read_options(
    args: tuple[str, ...], valued: frozenset[str], flags: frozenset[str]
) -> tuple[Pairs, tuple[str, ...], str]:
    """(option, value) pairs, the words from the first non-option on, and why that is unclear, if it is."""
    pairs: Pairs = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            return pairs, args[i + 1 :], ""
        if not arg.startswith("-") or arg == "-":
            return pairs, args[i:], ""
        if arg.startswith("--"):
            name, has_value, value = arg.partition("=")
            if name not in valued | flags:
                return pairs, (), f"uv option {name} is not one the guard knows"
            taken = name in valued and not has_value
            pairs.append((name, value if has_value else args[i + 1] if taken and i + 1 < len(args) else ""))
            i += 2 if taken else 1
            continue
        found, step = _short(args, i, valued, flags)
        if found is None:
            return pairs, (), f"uv option {arg} is not one the guard knows"
        pairs += found
        i += step
    return pairs, (), ""


def _short(args: tuple[str, ...], i: int, valued: frozenset[str], flags: frozenset[str]) -> tuple[Pairs | None, int]:
    """Pairs for a cluster of short options such as ``-qv`` or ``-wrich``, and the words it used."""
    pairs: Pairs = []
    letters = args[i][1:]
    for position, letter in enumerate(letters):
        option = "-" + letter
        if option in valued:
            attached = letters[position + 1 :]
            value = attached or (args[i + 1] if i + 1 < len(args) else "")
            return pairs + [(_ALIASES.get(option, option), value)], 1 if attached else 2
        if option not in flags:
            return None, 1
        pairs.append((option, ""))
    return pairs, 1
