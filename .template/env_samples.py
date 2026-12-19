"""Sample env files (``.env.example``) and the ".env.*" entry the installer adds to a .gitignore.

".env.*" matches in every folder and would hide the samples, which are meant to be committed.
The installer therefore re-includes the samples git shows today, each by its own path: a
pattern without a folder would also lift samples that the repository ignores elsewhere, as
the lines of version 0.4.0 did.
"""

from __future__ import annotations

import re
from pathlib import Path

from git_ignore import check_ignore, decided_by, git_names

SAMPLES = [".env.example", ".env.sample"]
MARKER = "# Claude Code (from claude-code-template)"  # the comment above the entries the installer appends


def sample_lines(repository: Path) -> list[str]:
    """The ``!`` lines to write after ".env.*", so that no sample git shows today disappears.

    A sample at the root is re-included unless the repository ignores it now; one in a
    subfolder only if it exists and git shows it as untracked (a tracked file stays tracked
    whatever the entries say). No other sample is re-included, so a rule such as
    ``service/.env.example`` keeps its effect. Without git, no sample is re-included.
    """
    ignored_now = check_ignore(repository, SAMPLES)
    if ignored_now is None:
        return []
    visible = [name for name in SAMPLES if name not in ignored_now] + untracked_samples(repository)
    return [f"!/{_escaped(name)}" for name in visible]


def untracked_samples(repository: Path) -> list[str]:
    """Sample files in subfolders that git lists as untracked and not ignored: ".env.*" would hide them."""
    listed = git_names(repository, ["ls-files", "-z", "--others", "--exclude-standard"])
    names = (name for name in listed if "/" in name and name.rsplit("/", 1)[-1] in SAMPLES)
    return sorted(name for name in names if "\n" not in name)  # a line break cannot be written as a pattern


def _escaped(name: str) -> str:
    """``name`` as a .gitignore pattern that matches only that path."""
    return re.sub(r"([\\*?\[\]#! ])", r"\\\1", name)


def broad_reincludes(repository: Path) -> list[str]:
    """Warn about ``!.env.example`` lines that version 0.4.0 of the template wrote: they match in every folder.

    Such a line also lifts samples that an earlier rule of the repository ignores. It is not
    changed here (the file is only ever appended to, and the line may be relied on by now);
    the warning names the samples in subfolders that git shows because of that very line, and
    says how to find the files git already tracks, which no change of the .gitignore affects.
    """
    path = repository / ".gitignore"
    own = _own_lines(path.read_bytes()) if path.is_file() else {}
    broad = [f"!{name}" for name in SAMPLES if f"!{name}" in own.values()]
    if not broad:
        return []
    shown = decided_by(repository, untracked_samples(repository), {n: p for n, p in own.items() if p in broad})
    listed = f" Git now shows {', '.join(shown)} because of it." if shown else ""
    anchored = " and ".join(f"'!/{line[1:]}'" for line in broad)
    return [
        f"warning: .gitignore has {' and '.join(map(repr, broad))} from version 0.4.0 of this template, which"
        f" re-includes the name in every folder, also where a rule of yours ignores it.{listed} Change it to"
        f" {anchored}, and add a '!/folder/name' line for each sample in a subfolder that is meant to be committed."
        " Files git already tracks stay tracked whatever the .gitignore says: after the change,"
        " 'git ls-files -ci --exclude-standard' lists the tracked files the .gitignore ignores (not only samples);"
        " keep each one that is meant to be shared, and stop tracking the others with 'git rm --cached'"
    ]


def _own_lines(text: bytes) -> dict[int, str]:
    """The lines the template appended, by line number as git counts them.

    A block runs from the template's comment to the next empty line; every such block counts.
    Lines are split at line feeds only, as git splits them, so that the numbers agree.
    """
    found: dict[int, str] = {}
    inside = False
    for number, raw in enumerate(text.split(b"\n"), start=1):
        line = raw.decode("utf-8", "replace").strip()
        inside = line == MARKER or (inside and bool(line))
        found |= {number: line} if inside else {}
    return found
