"""What git will run besides itself: config keys, environment variables and aliases.

A git option or alias can name a program (``alias.x=!cmd``, ``core.pager``,
``credential.helper``) or turn a harmless-looking subcommand into another one
(``alias.p='push --force'``). This module recognizes those, the built-in
subcommands (anything else is an alias or an external ``git-<name>``), and git's
unique-prefix abbreviations of long options (``--mirr`` means ``--mirror``).
"""

from __future__ import annotations

# Config keys (or key prefixes) whose value is run as a command or changes what runs.
EXEC_CONFIG = (
    "alias.",
    "core.hookspath",
    "core.fsmonitor",
    "core.sshcommand",
    "core.pager",
    "core.editor",
    "core.askpass",
    "core.gitproxy",
    "credential.",
    "diff.",
    "difftool.",
    "filter.",
    "gpg.",
    "include.",
    "includeif.",
    "merge.",
    "mergetool.",
    "pager.",
    "protocol.",
    "remote.",
    "sequence.editor",
    "ssh.",
    "uploadpack.",
    "url.",
)
# Environment variables that configure git or name a program for it to run.
EXEC_ENV = frozenset(
    "GIT_CONFIG_COUNT GIT_CONFIG_PARAMETERS GIT_CONFIG GIT_CONFIG_GLOBAL GIT_CONFIG_SYSTEM GIT_SSH GIT_SSH_COMMAND "
    "GIT_EXTERNAL_DIFF GIT_ASKPASS GIT_EDITOR GIT_SEQUENCE_EDITOR GIT_PAGER GIT_EXEC_PATH GIT_PROXY_COMMAND".split()
)
BUILTINS = frozenset(
    """add am annotate apply archive bisect blame branch bugreport bundle cat-file check-attr check-ignore
    check-mailmap check-ref-format checkout checkout-index cherry cherry-pick citool clean clone column commit
    commit-graph commit-tree config count-objects credential describe diagnose diff diff-files diff-index
    diff-tree difftool fast-export fast-import fetch fetch-pack filter-branch fmt-merge-msg for-each-ref
    for-each-repo format-patch fsck gc get-tar-commit-id grep gui hash-object help init instaweb
    interpret-trailers log ls-files ls-remote ls-tree mailinfo mailsplit maintenance merge merge-base
    merge-file merge-tree mergetool mktag mktree multi-pack-index mv name-rev notes pack-objects pack-refs
    patch-id prune prune-packed pull push range-diff read-tree rebase reflog remote repack replace
    rerere reset restore rev-list rev-parse revert rm scalar send-email shortlog show show-branch show-index
    show-ref sparse-checkout stash status stripspace submodule switch symbolic-ref tag unpack-file
    unpack-objects update-index update-ref var verify-commit verify-pack verify-tag version whatchanged
    worktree write-tree lfs filter-repo""".split()
)
PUSH_LONG = (
    "--all --branches --prune --mirror --dry-run --porcelain --delete --tags --follow-tags --signed --no-signed "
    "--atomic --no-atomic --push-option --receive-pack --exec --force-with-lease --no-force-with-lease --force "
    "--force-if-includes --no-force-if-includes --repo --set-upstream --thin --no-thin --quiet --verbose "
    "--progress --recurse-submodules --verify --no-verify --ipv4 --ipv6"
).split()


def runs_commands(key: str) -> bool:
    """True if setting config ``key`` can make git run another program."""
    return key.lower().startswith(EXEC_CONFIG)


def expand_long(option: str, known: list[str]) -> str:
    """Resolve a long option written as a unique prefix; ambiguous prefixes stay as written."""
    name = option.split("=", 1)[0]
    if not name.startswith("--") or name in known:
        return name
    matches = [candidate for candidate in known if candidate.startswith(name)]
    return matches[0] if len(matches) == 1 else name


def ambiguous(option: str, known: list[str], targets: frozenset[str]) -> bool:
    """True for a prefix that could mean one of ``targets`` but is not unique."""
    name = option.split("=", 1)[0]
    matches = [candidate for candidate in known if candidate.startswith(name)]
    return name.startswith("--") and len(matches) > 1 and bool(targets & set(matches))


def flags(args: tuple[str, ...]) -> set[str]:
    """Long options as written, short option clusters split into ``-x`` flags."""
    flags: set[str] = set()
    for arg in args:
        if arg.startswith("--"):
            flags.add(arg.split("=", 1)[0])
        elif arg.startswith("-") and len(arg) > 1:
            flags.update("-" + letter for letter in arg[1:])
    return flags
