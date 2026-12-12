# Claude Code setup in this repository

This folder holds a security-first [Claude Code](https://code.claude.com/docs) setup for machine learning, search and recommendation, NLP and backend projects, from [claude-code-template](https://github.com/tkhshtsh0917/claude-code-template). It lives under `.claude/` so that the project's own README and files stay free for the project.

Requires Claude Code 2.1.341 or later, Python 3.9 or later, and [mise](https://mise.jdx.dev/) for the pinned tools. Start Claude Code from the repository root: Claude Code reads `.claude/settings.json` only from the folder it starts in, so a session started in a subfolder runs without these rules and without the guard. Check with `/status` and `/hooks`.

## What is enforced and what is not

Claude Code applies permission rules, hooks and the sandbox whatever the model decides; text in `CLAUDE.md` and in skills is only guidance. The layers below work together. Most of the containment comes from the sandbox and the deny rules, and the Bash guard catches common mistakes on top of them. Claude Code's documentation says the Bash sandbox is not a security boundary on its own: it limits what commands can reach, but a command can still send anything it reads to a host you allow. Treat the setup as damage limitation and keep the allowlist short.

| Layer | Where | What it does |
| --- | --- | --- |
| Project settings | `.claude/settings.json` | Denies reading `.env` files, keys and credential stores; asks before `git push` and before edits to Claude Code settings, hooks, skills, agents, rules, CI workflows, `mise.toml` and `.pre-commit-config.yaml`; turns off bypass mode; keeps sandboxed commands from writing `mise.toml`, `.pre-commit-config.yaml` and `.github/workflows` |
| Bash guard | `.claude/hooks/guard_bash.py` | Reads each Bash command before it runs. Blocks deleting `/`, the home folder or the project's parents, force pushes (`--force`, `--mirror`, deleting remote branches), and downloads that are piped into or later run by a shell; asks before `git push --force-with-lease` and other destructive git commands, git aliases and command-running git options, publishing, package installs and runs (`uvx`, `npx`), network probes (`ping`, `dig`, `nc` and the like), and shell writes to protected files. If the hook itself fails, the command is blocked |
| User settings | `.template/user/settings.json` → `~/.claude/settings.json` | Turns on the Bash sandbox: writes are limited to the project and temp folders, and the network to the listed hosts (package indexes, GitHub and the paper databases; not Hugging Face, see below); with `strictAllowlist`, a connection to any other host is refused in every permission mode. Hides credential files and tokens from sandboxed commands. `gh` and `docker` commands run outside the sandbox, after the normal permission checks |
| Git hooks | `.pre-commit-config.yaml` | Scans staged changes for secrets with betterleaks and refuses personal settings, `.env` files and keys |

Limits you should know:

- The guard reads command text, so it cannot be complete. It cannot see what code passed to an interpreter (`python -c`, `perl -e`) does, follow an operation split across several tool calls, resolve symbolic links, or know whether a `cd` succeeded (where the shell may skip a `cd`, it judges both directories). Rules are in `hooks/guard/`, with the cases they cover in `hooks/tests/`.
- Permission rules such as `Edit(.claude/hooks/**)` cover only the file editing tools. The guard asks before the usual shell writes to those files, and the sandbox refuses them, but code run by an interpreter is not seen.
- A repository you do not trust can change project settings and turn hooks off. Open unknown repositories in a container or VM, not on your machine.
- Cloud sessions never get your user settings. A cloud session with one repository reads this `settings.json`, so the deny rules and the guard apply there; cloud threads in a project and sessions with several repositories do not apply a repository's permission rules or hooks.
- `gh` and `docker` are excluded from the sandbox because they do not work inside it on macOS. An approved `gh` or `docker` command therefore runs with your full access; remove them from `sandbox.excludedCommands` if you do not need them.
- On Linux and WSL2 the sandbox honours wildcards in fewer places than on macOS. Rules such as `Read(*.pem)` or `Read(//**/.obsidian/**)` still stop Claude's file tools everywhere, but there they do not stop a sandboxed shell command; list concrete paths (for example your vault's `.obsidian` folder) in `sandbox.filesystem.denyRead` and `denyWrite` for that.
- If your organization's managed settings set `allowManagedHooksOnly`, or lock hooks with `strictPluginOnlyCustomization`, the hooks here do not run.

## Start a new project from the template

1. Click **Use this template** on GitHub and clone the new repository.
2. Run `mise trust && mise install && mise run setup` to install the pinned tools and the git hook.
3. Fill in the TODO rows of `.claude/CLAUDE.md`, trim the standards in `.claude/rules/` to the project, and replace the root `README.md` with your project's own.
4. `.template/` holds the template's own checks and installers. Keep it to install the user layer from this copy; otherwise delete it together with `.github/workflows/check.yml`.

## Add it to an existing repository

```sh
python3 .template/install_project.py ../your-repo            # show what would change
python3 .template/install_project.py ../your-repo --write    # apply it
```

It copies `.claude/` (hooks, skills, agents, rules, `CLAUDE.md`, this README), merges `.claude/settings.json` by only adding rules, and appends missing `.gitignore` entries. Existing files are kept and listed, and nothing is written through a symbolic link.

## Install the user layer (once per machine)

```sh
python3 .template/install_user.py            # show what would change
python3 .template/install_user.py --write    # apply it; the old settings are backed up
```

This merges the sandbox and credential settings into `~/.claude/settings.json` (your existing values win and are reported) and copies the `knowledge-maintenance` skill to `~/.claude/skills/`. Know the side effects before you apply it:

- `cleanupPeriodDays: 14` makes Claude Code delete session transcripts older than 14 days, including the ones you already have.
- `sandbox.failIfUnavailable: true` makes Claude Code exit at startup where the sandbox cannot run: native Windows, and Linux without bubblewrap and socat.
- `sandbox.network.strictAllowlist: true` makes sandboxed commands fail to reach any host that is not in `sandbox.network.allowedDomains`; there is no prompt to allow it once. Every allowed host is also a way out for data (a command can upload what it reads to any of them), so add hosts per project, in `.claude/settings.local.json`, rather than to `~/.claude/settings.json`.
- By default, sandboxed commands can write to the project, the temp folder and a few other folders, but not to caches in your home folder such as `~/.cache/uv`. `UV_CACHE_DIR=.cache/uv` is a relative path, resolved in the folder where uv runs: normally the project root, so each project gets its own uv cache inside it (running uv from a subfolder makes another cache there). A sandboxed command could tamper with that cache, but it can already change the project's `.venv` the same way, and the tampering stays in that project instead of reaching every project and the tools that run outside the sandbox. uv writes a `.gitignore` into the cache, so git ignores it. Each project downloads its packages once.
- Hugging Face is not allowed by default. To use it in a project, add this to that project's `.claude/settings.local.json` (the template's `.gitignore` already ignores `.cache/`; add it if your project's does not):

  ```json
  {
    "sandbox": { "network": { "allowedDomains": ["huggingface.co", "*.huggingface.co", "hf.co", "*.hf.co"] } },
    "env": { "HF_HOME": ".cache/huggingface" }
  }
  ```

  `*.hf.co` also covers the download hosts below it, such as `cas-server.xethub.hf.co`. With `HF_HOME` in the project, sandboxed commands do not see the token you saved with `hf auth login`; gated or private models need that token, so download those in your terminal. Do not run `hf auth login` inside Claude Code: with `HF_HOME` in the project the token would be saved under `.cache/huggingface/`, which the project settings deny reading but sandboxed commands could still open. The hosts accept uploads too, so leave them out of projects that do not need them.
- On macOS the sandbox blocks the system's certificate service, which `huggingface_hub` uses to check servers, and Hugging Face's Xet download client fails there as well. The installer therefore sets `SSL_CERT_FILE=/etc/ssl/cert.pem` (unless your shell already sets it) and `HF_HUB_DISABLE_XET=1` there: Python clients check servers against that file, and Hugging Face downloads use plain HTTPS instead of Xet. A certificate that exists only in your Keychain (for example a company proxy's) is not in that file; point `SSL_CERT_FILE` at a file that includes it. Both settings reach everything Claude Code starts, not only sandboxed commands, and the Xet failure is not understood yet; treat them as workarounds to remove once it is. Go tools such as `gh` hit the same block inside the sandbox; `gh` runs outside it (see `excludedCommands`).
- `DISABLE_TELEMETRY` also turns off the features that need Claude Code's feature flags; `/status` lists them (for example `/advisor`, `/import` and `/skill-doctor`). Remove the variable from `env` if you need one of them.
- Hooks already in your settings stay, and hooks run outside the sandbox. The installer lists the events they are on; check what each one runs with `/hooks` (tools such as agent dashboards add hooks that receive every prompt and tool result).
- `DISABLE_AUTOUPDATER` turns off the built-in updater. Install Claude Code with mise instead (`mise use -g claude@latest`) and update with `mise upgrade`; mise's `minimum_release_age` delays new releases of every tool until they have been public for a while.

## API keys for the applications you build

When you build an application that calls an LLM or another paid API, its keys never pass through Claude:

- Claude's file tools cannot read `.env` files, and sandboxed commands run without `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `HF_TOKEN` and the other variables listed in `sandbox.credentials.envVars`. With the strict allowlist, sandboxed commands cannot reach the API hosts either.
- None of this affects Claude Code's own connection to Anthropic, or anything you run in your own terminal.

A workable split:

1. **Develop and test without keys.** Make the LLM client replaceable and use a fake client or recorded responses in tests. Claude can run these freely in the sandbox, and they cover most of an agent's loop, parsing and error handling.
2. **Run tests against the real API yourself.** Mark them (for example `@pytest.mark.live`, run with `pytest -m live`) and run them in your terminal, with the key from `.env` or injected per run by a secret manager (for example `op run --env-file=.env.tpl -- uv run pytest -m live`).
3. **Keep production keys in the deployment platform's secret store.**

If you want Claude to call a real API in a project, open it on purpose and narrowly: add the API's hosts to `sandbox.network.allowedDomains` in that project's `.claude/settings.local.json` (not committed), and give it a separate key for that project with a low spending limit, under a variable name that is not in the deny list (for example `MYAPP_LLM_KEY`). Do not take your everyday keys out of the deny list.

## Workflows

| Command | What it does |
| --- | --- |
| `/design-review <doc>` | Five read-only critics (operability, ML and data validity, API contract, security and privacy, red team) review a design document or ADR. Findings must quote the document; quotes are checked before reporting |
| `/code-review` | Claude Code's bundled review, set to run only when you ask. It follows `CLAUDE.md` and the standards in `.claude/rules/` (review, ML and IR, security; a starting set meant to be trimmed per project), which it cited by file name on a Mac with Claude Code 2.1.341. It keeps its own report format (`important` / `nit`) rather than the blocker / major / minor of `rules/review.md` |
| `/ml-review [range]` | A read-only reviewer that has not seen your conversation checks numerics, leakage, metrics, sampling and evaluation claims, under the same review rules |
| `/paper-survey <question> [dir]` | Literature survey with one note per paper. Every reference is matched to a record in arXiv, Crossref, OpenAlex or Semantic Scholar, and a Stop hook keeps the session from finishing while a note disagrees with its record |
| `/evaluation-design <suite>` | Designs an offline evaluation before results are seen: question, splits, measures, baseline and decision rule, written as a protocol that you lock. A read-only auditor that has not seen your conversation checks the design for leakage, a rule fitted to results, unvalidated judges and criteria that tell nothing. See [Evaluation](#evaluation) |
| `/knowledge-maintenance` | User layer. Audits an Obsidian vault (broken links, orphans, ambiguous names, empty notes, front matter) with a read-only script and applies only approved fixes. Never deletes notes |

All workflows start only when you type the command. Reviewers, the evaluation auditor and paper scouts run as subagents with read-only or web-only tools.

`/paper-survey` contacts the paper databases from the sandbox; their hosts are in the user settings. Set `REFS_MAILTO` to an address of your choice to use the polite pools of Crossref and OpenAlex. The match thresholds (80 confirmed, 65 probable) follow Naser (2026, arXiv 2603.03299) but are not calibrated for this implementation.

## Evaluation

`.claude/rules/evaluation.md` sets the standards for offline evaluation, `/evaluation-design` is the procedure, and two scripts in `.claude/skills/evaluation-design/scripts/` do the parts that should not be left to a model. They cover ranking evaluation with TREC-format qrels and runs.

A suite is a folder, for example `evals/search/`, with `protocol.md` (the question, and why these measures and splits) and `protocol.json`:

```json
{
  "primary": "nDCG@10",
  "measures": ["nDCG@10", "R@100"],
  "baseline": "bm25",
  "alpha": 0.05,
  "min_effect": 0.01,
  "test": "randomization",
  "dev": {"qrels": "dev.qrels"},
  "confirm": {"qrels": "~/evaluation-holdout/search/confirm.qrels"},
  "frozen": ["queries.dev.tsv"]
}
```

`baseline` is the file name of the baseline run without its extension, `test` is `randomization` or `t`, `confirm` and `frozen` are optional, and a relative path starts at the suite folder.

The script paths are shortened in the table.

| Command | What it does |
| --- | --- |
| `python3 -I protocol.py lock <suite>` | Records the SHA-256 of the protocol files, the qrels and the frozen files in `protocol.lock`. A second lock needs `--revise` and is counted |
| `python3 -I protocol.py status <suite>` | Says whether the suite is locked and which files changed since. The confirm qrels are read only with `--confirm` |
| `uv run python compare_runs.py <suite> <run>...` | Scores the runs on the dev qrels and compares each with the baseline on the primary measure: bootstrap interval, paired test, Holm's adjustment over the systems, and "better", "worse" or "no decision" by the protocol's rule. The report is marked exploratory while the protocol is unlocked or changed |
| `uv run python compare_runs.py <suite> <run>... --confirm` | The same on the confirm qrels. Needs an intact lock, appends every such run to `confirm-runs.jsonl` next to those qrels, and prints no per-query detail |

`compare_runs.py` needs `ir-measures` and `scipy` in the project's environment (`uv add --dev ir-measures scipy`); `protocol.py` needs only Python 3.9 or later. Queries that a run does not answer score zero, and queries without a relevant document count in every mean.

What holds the line, and what does not:

- `lock` and `--confirm` refuse to run in a process that Claude Code started, where `CLAUDECODE` is set. That stops a slip, not a process that removes the variable. Claude Code's IDE extensions set the variable in their integrated terminal too, so run the two commands in a separate terminal.
- The auditor is told not to open the confirm qrels, and the skill tells Claude the same; both are guidance.
- Nothing in this template keeps Claude from reading the confirm qrels: the rule is guidance, and the template adds no permission or sandbox rule for them. Keep them outside the repository.
- The lock shows that a file changed; it cannot tell why. A revision is counted, not prevented.
- The interval is a bootstrap over queries and the test treats queries as the unit, so neither covers variation between training runs or seeds.

## Maintaining the template

`mise run check` runs everything CI runs: a secret scan of the history, formatting, lint, a check of skill and agent front matter (Claude Code ignores unknown keys silently), types, and the tests on Python 3.9 and the default `python3`. The run comparison is tested only in the tool environment (Python 3.13), where `ir-measures` and `scipy` are installed.
