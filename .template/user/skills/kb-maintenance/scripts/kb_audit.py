#!/usr/bin/env python3
"""Audit an Obsidian vault without changing anything.

Reports links to notes or files that do not exist, notes nothing links to,
note names shared by several notes (their links are ambiguous), empty notes,
and front matter that is unterminated or lacks required keys. Hidden folders
(.obsidian, .git, .trash and others) are skipped and never read.

Usage (Python 3.9+, standard library only):
    python3 -I kb_audit.py <vault> [--require key,key] [--json]
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable

_LINK = re.compile(r"(!?)\[\[([^\]\n]+?)\]\]")
_CODE = re.compile(r"```.*?```|`[^`\n]*`", re.DOTALL)
_KEY = re.compile(r"^([A-Za-z0-9_-]+):", re.MULTILINE)
_LIMIT = 50  # entries per section in the text report


def vault_files(vault: Path) -> list[Path]:
    """All files under the vault, relative to it, outside hidden folders."""
    files = []
    for path in sorted(vault.rglob("*")):
        relative = path.relative_to(vault)
        if path.is_file() and not any(part.startswith(".") for part in relative.parts):
            files.append(relative)
    return files


def split_front_matter(text: str) -> tuple[str | None, str]:
    """Return (front matter or None, body). An unterminated block returns ("", text)."""
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---", 4)
    if end == -1:
        return "", text
    return text[4:end], text[end + 4 :].lstrip("-\n")


def link_target(raw: str) -> str:
    """The note or file part of a wikilink: no alias, heading or block reference."""
    return re.split(r"[|#^]", raw, maxsplit=1)[0].strip()


def resolver(files: list[Path]) -> Callable[[str], bool]:
    """Return a function that tells whether a link target exists, as Obsidian resolves it."""
    names = {path.with_suffix("").as_posix().lower() for path in files if path.suffix == ".md"}
    names |= {path.as_posix().lower() for path in files if path.suffix != ".md"}

    def exists(target: str) -> bool:
        key = target.lower().removesuffix(".md")
        return any(name == key or name.endswith("/" + key) for name in names)

    return exists


def audit(vault: Path, required: list[str]) -> dict[str, Any]:
    """Collect every finding for the vault."""
    files = vault_files(vault)
    notes = [path for path in files if path.suffix == ".md"]
    exists = resolver(files)
    inbound: dict[str, set[str]] = defaultdict(set)
    report: dict[str, Any] = {"notes": len(notes), "broken_links": [], "empty": [], "front_matter": []}

    for note in notes:
        text = (vault / note).read_text(encoding="utf-8", errors="replace")
        meta, body = split_front_matter(text)
        if meta == "":
            report["front_matter"].append({"note": note.as_posix(), "problem": "unterminated front matter"})
        missing = [key for key in required if key not in set(_KEY.findall(meta or ""))]
        if missing:
            report["front_matter"].append({"note": note.as_posix(), "problem": "missing " + ", ".join(missing)})
        if not body.strip():
            report["empty"].append(note.as_posix())

        for embed, raw in _LINK.findall(_CODE.sub("", body)):
            target = link_target(raw)
            if not target:
                continue  # a link to a heading in the same note
            if exists(target):
                inbound[Path(target).name.lower().removesuffix(".md")].add(note.stem.lower())
            else:
                report["broken_links"].append({"note": note.as_posix(), "target": target, "embed": bool(embed)})

    by_stem: dict[str, list[str]] = defaultdict(list)
    for note in notes:
        by_stem[note.stem.lower()].append(note.as_posix())
    report["orphans"] = [n.as_posix() for n in notes if not (inbound[n.stem.lower()] - {n.stem.lower()})]
    report["ambiguous_names"] = {stem: paths for stem, paths in by_stem.items() if len(paths) > 1}
    return report


def render(report: dict[str, Any]) -> str:
    """Plain-text report with counts and the first entries of each section."""
    lines = [f"notes: {report['notes']}"]
    sections = [
        ("broken links", [f"{b['note']} -> [[{b['target']}]]" for b in report["broken_links"]]),
        ("orphans (no other note links here)", report["orphans"]),
        ("ambiguous names", [f"{s}: {', '.join(p)}" for s, p in report["ambiguous_names"].items()]),
        ("empty notes", report["empty"]),
        ("front matter", [f"{f['note']}: {f['problem']}" for f in report["front_matter"]]),
    ]
    for title, entries in sections:
        lines.append(f"\n## {title}: {len(entries)}")
        lines += [f"- {entry}" for entry in entries[:_LIMIT]]
        if len(entries) > _LIMIT:
            lines.append(f"- ... {len(entries) - _LIMIT} more (use --json for all)")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("vault", type=Path)
    parser.add_argument("--require", default="", help="comma-separated front matter keys every note must have")
    parser.add_argument("--json", action="store_true", help="print the full report as JSON")
    args = parser.parse_args()
    if not (args.vault / ".obsidian").is_dir():
        raise SystemExit(f"{args.vault} has no .obsidian folder; run this on an Obsidian vault")

    required = [key.strip() for key in args.require.split(",") if key.strip()]
    report = audit(args.vault, required)
    print(json.dumps(report, indent=2, ensure_ascii=False) if args.json else render(report))


if __name__ == "__main__":
    main()
