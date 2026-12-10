"""Session state, note front matter and the completeness check for a paper survey.

State lives in ``<project>/.paper-survey/<session>/``: ``state.json`` (notes
directory, question, status), ``candidates.json`` written by the survey and
``resolved.json`` written by ``refs.py resolve``. Notes may live anywhere,
e.g. in an Obsidian vault, and are written by Claude with the front matter
that ``refs.py resolve`` prints; ``check`` compares them with resolved.json.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

ACCEPTED = ("confirmed", "probable")
READ_DEPTHS = ("full", "abstract", "snippet")
FIELDS = ("title", "authors", "year", "venue", "doi", "arxiv_id", "url", "verified_by", "match_score", "status")

_WIKILINK = re.compile(r"\[\[([^\]|#]+)")
_ARXIV = re.compile(r"\b(\d{4}\.\d{4,5})(?:v\d+)?\b")
_DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\]\)>\"']+)", re.IGNORECASE)


def state_dir(project: Path, session: str) -> Path:
    """Return the working directory of one survey session."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", session):
        raise ValueError(f"unexpected session id: {session!r}")
    return project / ".paper-survey" / session


def load_json(path: Path) -> Any:
    """Read a JSON file."""
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data: Any) -> None:
    """Write a JSON file, creating its directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def slug(text: str, words: int = 6) -> str:
    """Lower-case ASCII slug of the first few words, or "" if none survive."""
    parts = re.findall(r"[a-z0-9]+", text.lower())
    return "-".join(parts[:words])


def note_name(found: dict[str, Any]) -> str:
    """Base file name for a paper note: <year>-<first author>-<title words>.md."""
    authors = [a for a in found.get("authors") or [] if isinstance(a, str) and a.strip()]
    first = slug((authors[0].split(",")[0].split() or [""])[-1], 1) if authors else ""
    title = slug(found.get("title") or "") or slug(found.get("arxiv_id") or found.get("doi") or "untitled", 4)
    return f"{found.get('year') or 'nd'}-{first or 'anon'}-{title}.md"


def note_names(resolved: list[dict[str, Any]]) -> list[str | None]:
    """The note file name of each accepted result (None for the others), unique per paper.

    Two different papers can share year, first author and the first title
    words; the later one then gets its identifier appended. The same paper
    found twice keeps one note.
    """
    names: list[str | None] = []
    owners: dict[str, tuple[str, str, str]] = {}
    for result in resolved:
        found = result.get("found")
        if result.get("status") not in ACCEPTED or not found:
            names.append(None)
            continue
        identity = (found.get("doi") or "", found.get("arxiv_id") or "", found.get("title") or "")
        name = note_name(found)
        if owners.setdefault(name, identity) != identity:
            suffix = slug(found.get("arxiv_id") or found.get("doi") or "", 4) or str(len(names))
            name = name[: -len(".md")] + f"-{suffix}.md"
            owners.setdefault(name, identity)
        names.append(name)
    return names


def front_matter(result: dict[str, Any]) -> str:
    """YAML front matter for an accepted reference (JSON scalars are valid YAML)."""
    found = result["found"]
    values = dict(found, verified_by=found["source"], match_score=result["score"], status=result["status"])
    lines = [f"{key}: {json.dumps(values.get(key, ''), ensure_ascii=False)}" for key in FIELDS]
    return "---\n" + "\n".join(lines) + '\nread_depth: "TODO: full, abstract or snippet"\n---\n'


def parse_front_matter(text: str) -> dict[str, Any]:
    """Read the simple ``key: <JSON value>`` front matter written by ``front_matter``."""
    if not text.startswith("---\n") or "\n---\n" not in text[4:]:
        return {}
    block = text[4 : text.index("\n---\n", 4)]
    values: dict[str, Any] = {}
    for line in block.splitlines():
        key, sep, raw = line.partition(":")
        if sep and key.strip():
            try:
                values[key.strip()] = json.loads(raw.strip())
            except ValueError:
                values[key.strip()] = raw.strip()
    return values


def _identifiers(text: str) -> set[str]:
    return {m.lower() for m in _ARXIV.findall(text)} | {m.lower().rstrip(".,;") for m in _DOI.findall(text)}


def check(state: dict[str, Any], resolved: list[dict[str, Any]]) -> list[str]:
    """Return every problem that keeps the survey from being complete."""
    notes_dir = Path(state["notes_dir"])
    accepted = [(r, name) for r, name in zip(resolved, note_names(resolved)) if name]
    known = set().union(*(_identifiers(json.dumps(r["found"])) for r, _ in accepted)) if accepted else set()
    problems: list[str] = []
    for result, name in accepted:
        problems += _check_note(notes_dir / name, result, known)

    survey = notes_dir / state["survey_note"]
    if not survey.exists():
        return problems + [f"missing survey note {survey}"]
    text = survey.read_text(encoding="utf-8")
    names = {path.stem for path in notes_dir.glob("*.md")}
    problems += [f"{survey.name}: link [[{link}]] has no note" for link in _WIKILINK.findall(text) if link not in names]
    problems += [f"{survey.name}: unverified identifier {i}" for i in sorted(_identifiers(text) - known)]
    return problems


def _check_note(path: Path, result: dict[str, Any], known: set[str]) -> list[str]:
    if not path.exists():
        return [f"missing note {path.name} for {result['found']['title']!r}"]
    text = path.read_text(encoding="utf-8")
    meta = parse_front_matter(text)
    found = result["found"]
    problems = [
        f"{path.name}: {key} differs from the database record"
        for key in ("title", "doi", "arxiv_id")
        if meta.get(key) != found.get(key)
    ]
    if meta.get("read_depth") not in READ_DEPTHS:
        problems.append(f"{path.name}: read_depth must be one of {', '.join(READ_DEPTHS)}")
    if "TODO" in text:
        problems.append(f"{path.name}: TODO left in the note")
    problems += [f"{path.name}: unverified identifier {i}" for i in sorted(_identifiers(text) - known)]
    return problems
