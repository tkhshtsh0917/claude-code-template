"""Reference verification for the paper-survey skill: scoring, lookups and the completeness check."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Callable

from tests.support import PAPER_SCRIPTS, importable

importable(PAPER_SCRIPTS)

from refs_lookup import normalize_arxiv, normalize_doi, resolve  # noqa: E402
from refs_match import score, title_similarity  # noqa: E402
from refs_notes import check, front_matter, note_name, note_names, parse_front_matter, save_json  # noqa: E402

PAPER = {
    "title": "Steering Semantic Data Processing With DocWrangler",
    "authors": ["Shreya Shankar", "Bhavya Chopra", "Eugene Wu"],
    "year": 2025,
}
ATOM = f"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
<id>http://arxiv.org/abs/2504.14764v1</id><published>2025-04-20T00:00:00Z</published>
<title>{PAPER["title"]}</title>
<author><name>Shreya Shankar</name></author><author><name>Bhavya Chopra</name></author>
</entry></feed>""".encode()


def fake_get(routes: dict[str, bytes]) -> Callable[[str], bytes]:
    def get(url: str) -> bytes:
        for prefix, body in routes.items():
            if url.startswith(prefix):
                return body
        raise OSError(f"offline: {url}")

    return get


class MatchTest(unittest.TestCase):
    def test_same_paper_scores_as_confirmed(self) -> None:
        found = dict(PAPER, authors=["Shankar, Shreya", "Chopra, Bhavya"])
        self.assertGreaterEqual(score(PAPER, found), 80)

    def test_different_paper_scores_low(self) -> None:
        other = {"title": "Attention Is All You Need", "authors": ["Ashish Vaswani"], "year": 2017}
        self.assertLess(score(PAPER, other), 65)

    def test_titles_without_spaces_use_character_bigrams(self) -> None:
        self.assertEqual(title_similarity("日本語の文書検索", "日本語の文書検索"), 1.0)
        self.assertLess(title_similarity("日本語の文書検索", "英語の画像生成"), 0.5)

    def test_identifiers_are_normalized(self) -> None:
        self.assertEqual(normalize_arxiv("arXiv:2504.14764v2"), "2504.14764")
        self.assertEqual(normalize_arxiv("not an id"), "")
        self.assertEqual(normalize_doi("https://doi.org/10.1145/3746059.3747625"), "10.1145/3746059.3747625")


class ResolveTest(unittest.TestCase):
    def test_arxiv_id_is_confirmed_with_the_database_record(self) -> None:
        cited = dict(PAPER, arxiv_id="2504.14764v1", title="Steering semantic data processing with DocWrangler")
        result = resolve(cited, fake_get({"https://export.arxiv.org/": ATOM}))
        self.assertEqual(result["status"], "confirmed")
        self.assertEqual(result["found"]["title"], PAPER["title"])
        self.assertEqual(result["found"]["arxiv_id"], "2504.14764")

    def test_wrong_identifier_falls_back_to_title_search(self) -> None:
        crossref = {"message": {"items": [{"title": [PAPER["title"]], "DOI": "10.1145/3746059.3747625",
                                           "author": [{"family": "Shankar", "given": "Shreya"}],
                                           "issued": {"date-parts": [[2025, 9]]}}]}}  # fmt: skip
        routes = {"https://api.crossref.org/works?": json.dumps(crossref).encode()}
        result = resolve(dict(PAPER, doi="10.9999/made-up"), fake_get(routes))
        self.assertEqual(result["status"], "confirmed")
        self.assertEqual(result["found"]["doi"], "10.1145/3746059.3747625")
        self.assertTrue(any("crossref:" in error for error in result["errors"]))

    def test_missing_or_mistyped_fields_do_not_crash(self) -> None:
        cited = {"title": None, "authors": [None, "Shreya Shankar"], "year": "2025", "arxiv_id": "2504.14764"}
        result = resolve(cited, fake_get({"https://export.arxiv.org/": ATOM}))
        self.assertIn(result["status"], ("probable", "not_found"))
        self.assertEqual(score({"title": None}, {"title": None}), 20)  # only the neutral author and year parts

    def test_fabricated_reference_is_not_found(self) -> None:
        empty = {
            "https://api.crossref.org/": b'{"message": {"items": []}}',
            "https://api.openalex.org/": b'{"results": []}',
            "https://api.semanticscholar.org/": b'{"data": []}',
        }
        result = resolve({"title": "A Paper That Does Not Exist At All", "year": 2026}, fake_get(empty))
        self.assertEqual((result["status"], result["found"]), ("not_found", None))


class CheckTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.notes = Path(self.tmp.name)
        self.result = resolve(dict(PAPER, arxiv_id="2504.14764"), fake_get({"https://export.arxiv.org/": ATOM}))
        self.state = {"notes_dir": str(self.notes), "survey_note": "survey.md"}
        self.note = self.notes / note_name(self.result["found"])

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write_complete_survey(self) -> None:
        meta = front_matter(self.result).replace('"TODO: full, abstract or snippet"', '"full"')
        self.note.write_text(meta + "# Notes\nThe IDE has three features (Section 4).\n", encoding="utf-8")
        (self.notes / "survey.md").write_text(f"- [[{self.note.stem}]] arXiv 2504.14764\n", encoding="utf-8")

    def test_front_matter_round_trips(self) -> None:
        meta = parse_front_matter(front_matter(self.result))
        self.assertEqual((meta["title"], meta["arxiv_id"], meta["status"]), (PAPER["title"], "2504.14764", "confirmed"))

    def test_complete_survey_passes(self) -> None:
        self.write_complete_survey()
        self.assertEqual(check(self.state, [self.result]), [])

    def test_missing_note_and_survey_are_reported(self) -> None:
        problems = check(self.state, [self.result])
        self.assertTrue(any("missing note" in p for p in problems))
        self.assertTrue(any("missing survey note" in p for p in problems))

    def test_edited_title_todo_and_unverified_identifier_are_reported(self) -> None:
        self.write_complete_survey()
        text = self.note.read_text(encoding="utf-8").replace("DocWrangler", "DocWrangler 2")
        self.note.write_text(text + "TODO results\nSee arXiv 2401.00001.\n", encoding="utf-8")
        problems = " | ".join(check(self.state, [self.result]))
        for expected in ("title differs", "TODO left", "unverified identifier 2401.00001"):
            self.assertIn(expected, problems)

    def test_different_papers_with_the_same_base_name_get_distinct_notes(self) -> None:
        title = "Dense Retrieval for Japanese Search Systems at Scale"
        base: dict[str, Any] = {"title": title, "authors": ["Taro Sato"], "year": 2025, "doi": ""}
        first: dict[str, Any] = {"status": "confirmed", "found": dict(base, arxiv_id="2501.00001")}
        second: dict[str, Any] = {
            "status": "confirmed",
            "found": dict(base, title=title + " II", arxiv_id="2502.00002"),
        }
        again: dict[str, Any] = {"status": "probable", "found": dict(base, arxiv_id="2501.00001")}
        names = note_names([first, second, {"status": "not_found", "found": None}, again])
        self.assertEqual(names[2], None)
        self.assertEqual(names[0], names[3])
        self.assertNotEqual(names[0], names[1])
        self.assertTrue(str(names[1]).endswith("-2502-00002.md"))

    def test_survey_link_without_note_is_reported(self) -> None:
        self.write_complete_survey()
        (self.notes / "survey.md").write_text("[[2025-ghost-paper]]\n", encoding="utf-8")
        self.assertIn("has no note", " ".join(check(self.state, [self.result])))


class StopHookTest(unittest.TestCase):
    def run_hook(self, project: Path, session: str) -> str:
        command = [sys.executable, "-I", str(PAPER_SCRIPTS / "refs.py"), "stop-hook"]
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(project))
        event = json.dumps({"session_id": session, "cwd": str(project)})
        done = subprocess.run(command, input=event, capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_without_a_survey_the_hook_stays_silent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.run_hook(Path(tmp), "abc-123"), "")

    def test_open_incomplete_survey_blocks_and_abandoned_does_not(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / ".paper-survey" / "abc-123" / "state.json"
            save_json(state, {"notes_dir": tmp, "survey_note": "survey.md", "status": "open"})
            self.assertEqual(json.loads(self.run_hook(Path(tmp), "abc-123"))["decision"], "block")

            save_json(state, {"notes_dir": tmp, "survey_note": "survey.md", "status": "abandoned"})
            self.assertEqual(self.run_hook(Path(tmp), "abc-123"), "")


if __name__ == "__main__":
    unittest.main()
