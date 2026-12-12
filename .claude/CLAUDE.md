# CLAUDE.md

<!--
Template: fill in the TODO cells, delete rows that do not apply, and keep this
file under 200 lines. Claude Code reads it from .claude/CLAUDE.md as well as
from a CLAUDE.md at the root; keep project facts in one of the two. Standards
(review, ML, evaluation, security, evidence) live in .claude/rules/, which Claude Code
loads like this file; personal preferences go in CLAUDE.local.md (not
committed) or ~/.claude/CLAUDE.md.
-->

## Project settings

| Item | Decision |
| --- | --- |
| Purpose and deliverable | TODO: what this is (library, CLI, API, service, model) and who uses it |
| Target environment | TODO: OS, architecture, runtime, GPU |
| Languages and versions | TODO: e.g. Python 3.12; the version is defined in `.python-version` |
| Tools and dependencies | TODO: e.g. tools pinned in `mise.toml`; Python packages locked in `uv.lock` |
| Formatting and static checks | TODO: e.g. `ruff format`, `ruff check`, `mypy`, configured in `pyproject.toml` |
| Verification commands | TODO: the exact commands, e.g. `uv run --frozen pytest -q` |
| Compatibility and resource limits | TODO: interfaces and formats to keep stable; memory and time limits |
| Public documentation | TODO: language, and where the README and specs live |
| Output language | TODO: language of reports, review results and notes that Claude writes for you, e.g. Japanese |
| What stays out of this repository | TODO: e.g. experiment logs and decision records kept in a private knowledge base |
| Distribution | TODO: where it is published, license, release process |
| Current scope and done criteria | TODO: what the current work must achieve |
| Git operations Claude may do | TODO: commit / rewrite history / push / tag / publish, each yes or no |

## Working here

- Before saying a change is done, run the verification commands above. Report which ran, which passed, and which did not run.
- If a decision you need is still TODO above, ask one question at a time with a recommendation; keep working on what does not depend on it.
- Write reports, review results and notes in the output language above; if it is TODO, follow your other instructions or the language of the request. Keep titles, quotes, code, commands and identifiers as in the source. Files that ship with the project, including notes committed to the repository, follow the public documentation language instead.

## Safety settings in this repository

`.claude/settings.json` denies reading secrets and credential files, asks before `git push` and before edits to Claude Code settings, hooks, skills, agents, rules, CI workflows and tool configuration, and runs `.claude/hooks/guard_bash.py` on every Bash command. The guard catches common destructive commands (deleting the home folder, force pushes, running downloaded code, shell writes to protected files) and asks before other risky ones. The sandbox and the deny rules do most of the containing (Claude Code does not call the sandbox a security boundary on its own); the guard is a second net, and the text in this file is only guidance. See `.claude/README.md` for the limits.

## Workflows

| Command | Use |
| --- | --- |
| `/design-review <doc>` | Five read-only critics review a design document or ADR |
| `/code-review` | Bundled general review; follows the rules below |
| `/ml-review [range]` | Read-only review of ML and IR correctness |
| `/paper-survey <question> [dir]` | Literature survey with verified references, one note per paper |
| `/evaluation-design <suite>` | Evaluation protocol written before results, locked by you, audited, then run comparison |

## Rules

The standards are in `.claude/rules/`: `review.md` (every review), `ml.md` (ML and IR code), `evaluation.md` (protocols, splits and claims), `security.md`, and `research.md` (papers and evidence). Claude Code loads them in every session, and the template's agents read them too. They are a starting point: trim and extend them for this project, and keep each file short, since every line is read in every session.
