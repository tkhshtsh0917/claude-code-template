# claude-code-template

A security-first starting point for [Claude Code](https://code.claude.com/docs) in machine learning, search and recommendation, NLP and backend projects. It contains permission rules, a Bash guard hook, a user-level sandbox configuration, review and research workflows, and installers that never overwrite your files.

Requires Claude Code 2.1.341 or later, Python 3.9 or later, and [mise](https://mise.jdx.dev/) for the pinned tools.

## What is enforced and what is not

Claude Code applies permission rules, hooks and the sandbox no matter what the model decides. Text in `CLAUDE.md` and in skills is only guidance. This template puts every rule that must hold into the enforced layer.

| Layer | Where | What it does |
| --- | --- | --- |
| Project settings | `.claude/settings.json` | Denies reading `.env` files, keys and credential stores; asks before `git push` and before edits to Claude Code settings, hooks, skills, agents, CI workflows, `mise.toml` and `.pre-commit-config.yaml`; turns off bypass mode |
| Bash guard | `.claude/hooks/guard_bash.py` | Blocks deletes of the home folder, the project's parents and similar targets, force pushes, and downloads piped into a shell; asks before other destructive git commands, publishing, package installs and network tools. If the hook fails, the command is blocked |
| User settings | `.template/user/settings.json` → `~/.claude/settings.json` | Turns on the Bash sandbox (writes limited to the project and temp folders, network limited to package indexes, GitHub and the paper databases), hides credential files and tokens from sandboxed commands |
| Git hooks | `.pre-commit-config.yaml` | Scans staged changes for secrets with betterleaks and refuses personal settings, `.env` files and keys |

Limits you should know:

- A repository you do not trust can override project settings and turn hooks off. Open unknown repositories in a container or VM, not on your machine.
- The guard reads command text. It cannot see what code passed to an interpreter (`python -c`, `perl -e`) does, or follow an operation split across several tool calls. See `.claude/hooks/guard/` for the rules.
- Cloud sessions (Claude Code on the web) start from a fresh clone and do not get your user settings; the project settings and the guard still apply.
- If your organization's managed settings use `allowManagedHooksOnly` or `strictPluginOnlyCustomization`, the hooks in this template do not run. Check `/status` and `/hooks`.

## Start a new project

1. Click **Use this template** on GitHub and clone the new repository.
2. Run `mise trust && mise install && mise run setup` to install the pinned tools and the git hook.
3. Fill in the TODO rows of `CLAUDE.md`.
4. `.template/` holds the template's own checks and installers. Keep it if you want to install the user layer from this copy; otherwise delete it together with `.github/workflows/check.yml`.

## Add it to an existing repository

```sh
python3 .template/install_project.py ../your-repo            # show what would change
python3 .template/install_project.py ../your-repo --write    # apply it
```

It copies `.claude/` (hooks, skills, agents), `REVIEW.md` and `CLAUDE.md`, merges `.claude/settings.json` by only adding rules, and appends missing `.gitignore` entries. Existing files are kept and listed so you can compare them by hand.

## Install the user layer (once per machine)

```sh
python3 .template/install_user.py            # show what would change
python3 .template/install_user.py --write    # apply it; the old settings are backed up
```

This merges the sandbox and credential settings into `~/.claude/settings.json` (your existing values win and are reported) and copies the `kb-maintenance` skill to `~/.claude/skills/`.

Install Claude Code itself through mise as well (`mise use -g claude@latest`), turn off the built-in updater (`DISABLE_AUTOUPDATER`, set by the user settings), and update with `mise upgrade`. Setting mise's `minimum_release_age` delays new releases of every tool until they have been public for a while.

## Workflows

| Command | What it does |
| --- | --- |
| `/design-review <doc>` | Five read-only critics (operability, ML and data validity, API contract, security and privacy, red team) review a design document or ADR. Findings must quote the document; quotes are checked before reporting |
| `/code-review` | Claude Code's bundled review, set to run only when you ask. It follows `REVIEW.md`, which holds the review rules for ML, IR and security |
| `/ml-review [range]` | A read-only reviewer that has not seen your conversation checks numerics, leakage, metrics, sampling and evaluation claims |
| `/paper-survey <question> [dir]` | Literature survey with one note per paper. Every reference is matched to a record in arXiv, Crossref, OpenAlex or Semantic Scholar, and a Stop hook keeps the session from finishing while a note disagrees with its record |
| `/kb-maintenance` | User layer. Audits an Obsidian vault (broken links, orphans, ambiguous names, empty notes, front matter) with a read-only script and applies only approved fixes. Never deletes notes |

All workflows start only when you type the command. Reviewers and paper scouts run as subagents with read-only or web-only tools.

`/paper-survey` contacts the paper databases from the sandbox; their hosts are in the user settings. Set `REFS_MAILTO` to an address of your choice to use the polite pools of Crossref and OpenAlex. The match thresholds (80 confirmed, 65 probable) follow Naser (2026, arXiv 2603.03299) but are not calibrated for this implementation.

## Maintaining the template

`mise run check` runs everything CI runs: a secret scan of the history, formatting, lint, a check of skill and agent front matter (Claude Code ignores unknown keys silently), types, and the tests on Python 3.9 and the default `python3`.

## License

[MIT No Attribution](LICENSE). You may copy, change and relicense any part without keeping the notice.
