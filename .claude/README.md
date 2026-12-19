# Claude Code setup in this repository

This folder holds a security-first [Claude Code](https://code.claude.com/docs) setup for machine learning, search and recommendation, NLP and backend projects, from [claude-code-template](https://github.com/tkhshtsh0917/claude-code-template). It lives under `.claude/` so that the project's own README and files stay free for the project.

Requires Claude Code 2.1.341 or later, Python 3.9 or later, and [mise](https://mise.jdx.dev/) for the pinned tools. Start Claude Code from the repository root: Claude Code reads `.claude/settings.json` only from the folder it starts in, so a session started in a subfolder runs without these rules and without the guard. `/cd` to another folder likewise switches to that folder's settings and hooks. Check with `/status` and `/hooks`.

## What is enforced and what is not

Claude Code applies permission rules, hooks and the sandbox whatever the model decides; text in `CLAUDE.md` and in skills is only guidance. The layers below work together. Most of the containment comes from the sandbox and the deny rules, and the Bash guard catches common mistakes on top of them. Claude Code's documentation says the Bash sandbox is not a security boundary on its own: it limits what commands can reach, but a command can still send anything it reads to a host you allow. Treat the setup as damage limitation and keep the allowlist short.

| Layer | Where | What it does |
| --- | --- | --- |
| Project settings | `.claude/settings.json` | Denies reading `.env` files (except `.env.example` and `.env.sample`, which must hold no real values), keys, credential stores and `~/.claude.json` (where Claude Code can keep an API key and MCP server settings); asks before `git push` and before edits to Claude Code settings (the project's and `~/.claude/settings.json`; `~/.claude.json` is denied outright), hooks, skills, agents, commands, rules, `.mcp.json`, CI workflows, `mise.toml`, `.pre-commit-config.yaml`, the template's own checks in `.template/`, your shell startup files and `~/.gitconfig`; turns off bypass mode. Claude Code itself keeps sandboxed commands from writing its settings files, `.mcp.json` and the git hooks and config; `sandbox.filesystem.denyWrite` adds the other project files above and the `CLAUDE.md` files. The file is the complete list |
| Bash guard | `.claude/hooks/guard_bash.py` | Reads each Bash command before it runs, including the programs started through `uv run`, `mise exec` and similar runners (PowerShell commands, if you turn that tool on, always ask). Blocks deleting `/`, the home folder or the project's parents, force pushes (`--force`, `--mirror`, deleting remote branches), and code downloaded in the same command line that is then run (piped into an interpreter, saved and run as a script or started with `python -m` (the module's own file or the `__init__.py` of its packages; what it imports beyond those is not followed), fed to one on standard input, or run with `uv run`, including `uv run <URL>`); asks before `git push --force-with-lease` and other destructive git commands, git aliases and command-running git options, publishing, `gh` commands other than read-only ones (`gh pr view`, `gh run list`, `gh api` GETs and the like), `docker` commands other than those that only list (`docker ps`, `docker images`, `docker logs` and the like; `docker inspect`, `docker compose config` and `docker logs --details` ask, since they print environments that can hold keys), package installs and runs (`uvx`, `npx`), network probes (`ping`, `dig`, `nc` and the like), and shell writes to protected files or the folders that hold them (`rm -rf .claude`, a `find -delete` whose names match protected files present on disk), also in a worktree the session moved into or a directory a wrapper moves to (`env -C`). An option of `uv` the guard does not know also asks, since it hides which program runs. If the hook itself fails, the command is blocked |
| User settings | `.template/user/settings.json` → `~/.claude/settings.json` | Turns on the Bash sandbox: writes are limited to the project and temp folders, and the network to the listed hosts (the Python package indexes; not GitHub or Hugging Face, see below); with `strictAllowlist`, a connection to any other host is refused in every permission mode. Hides credential files and tokens from sandboxed commands. `gh` and `docker` commands run outside the sandbox, after the normal permission checks |
| Git hooks | `.pre-commit-config.yaml` | Scans staged changes for secrets with betterleaks and refuses personal settings, `.env` files and keys |

Limits you should know:

- The guard reads command text, so it cannot be complete. It cannot see what code passed to an interpreter (`python -c`, `perl -e`) does, follow an operation split across several tool calls, resolve symbolic links, or know whether a `cd` succeeded (where the shell may skip a `cd`, it judges both directories; after `popd`, `eval`, `source` or a function that changes directory, it treats the directory as unknown). Rules are in `hooks/guard/`, with the cases they cover in `hooks/tests/`.
- Permission rules such as `Edit(.claude/hooks/**)` are enforced on the file editing tools; Claude Code may also apply them to shell commands it can parse (simple redirects, some file commands), but do not count on that. For shell commands, the guard asks before the usual writes to those files (code run by an interpreter is not seen), and `sandbox.filesystem.denyWrite` stops sandboxed commands from writing them at all. That matters most for the hooks: they run outside the sandbox on every command, so a sandboxed command that could rewrite them could escape it. Commands that run outside the sandbox (excluded commands, `!` commands, and retries outside the sandbox where `allowUnsandboxedCommands` is on; the user layer turns it off) are not covered. A side effect: a sandboxed `git checkout`, `git pull` or `git stash` that would change these files fails, so run it in your terminal.
- Code that sandboxed commands can change runs with your access when something runs it outside the sandbox. The hooks, the git hook configuration and the template's checks in `.template/` (which the git hook runs on commit) are kept from sandboxed writes for that reason. The project's own code, tests (`conftest.py` included), build scripts and `.venv` are not: changing them is Claude's work. So `pytest`, `make`, or a git hook of your own that runs project code, started in your terminal, runs whatever Claude last wrote there with your keys and network. Read the diff before you run such things in your terminal; `.venv` does not show in a diff, and `uv sync --reinstall` replaces packages but leaves other files in it (a `.pth` file there runs on every start of Python). Before a run with real keys, move the old `.venv` aside and create a new one from the reviewed lockfile (`mv .venv .venv.old && uv sync --locked`), then delete the old one.
- Hooks start `python3` from your `PATH`. If you start Claude Code from a shell where a project's virtual environment is active, the guard runs with that environment's Python, which sandboxed commands can change. Start Claude Code from a shell without an active environment.
- A repository you do not trust can change project settings and turn hooks off. Open unknown repositories in a container or VM, not on your machine.
- Cloud sessions never get your user settings. A cloud session with one repository reads this `settings.json`, so the deny rules and the guard apply there; cloud threads in a project and sessions with several repositories do not apply a repository's permission rules or hooks.
- `gh` and `docker` are excluded from the sandbox because they do not work inside it on macOS. An approved `gh` or `docker` command therefore runs with your full access (the guard lets read-only `gh` commands and listing `docker` commands through and asks about the rest); remove them from `sandbox.excludedCommands` if you do not need them.
- On Linux and WSL2 the sandbox honours wildcards in fewer places than on macOS. Rules such as `Read(*.pem)` or `Read(//**/.obsidian/**)` (Obsidian keeps plugin settings, API keys included, in a vault's `.obsidian` folder) still stop Claude's file tools everywhere, but there they do not stop a sandboxed shell command; list concrete paths (for example your vault's `.obsidian` folder) in `sandbox.filesystem.denyRead` and `denyWrite` for that.
- If your organization's managed settings set `allowManagedHooksOnly`, or lock hooks with `strictPluginOnlyCustomization`, the hooks here do not run.

## Start a new project from the template

1. Click **Use this template** on GitHub and clone the new repository.
2. Run `mise trust && mise install && mise run setup` to install the pinned tools and the git hook.
3. Fill in the TODO rows of `.claude/CLAUDE.md`, add the project's standards to `.claude/rules/`, and replace the root `README.md` with your project's own.
4. `.template/` holds the template's own checks and installers. Keep it to install the user layer from this copy; otherwise delete it together with `.github/workflows/check.yml`.

## Add it to an existing repository

```sh
python3 .template/install_project.py ../your-repo            # show what would change
python3 .template/install_project.py ../your-repo --write    # apply it
```

It copies `.claude/` (hooks, rules, `CLAUDE.md`, this README), merges `.claude/settings.json` by only adding rules, and appends missing `.gitignore` entries. Existing files are kept and listed, nothing is written through a link (or into a `.gitignore` that is a hard link), links inside the template are not copied, and the guard is registered in the settings only when its files were installed as shipped and the template's own guard starts and answers a harmless command (this start also happens without `--write`; it is skipped, and the guard not registered, when a link is among the template's hook files). When the repository already has deny rules, the `Read(!.env.example)` and `Read(!.env.sample)` exceptions are left out, since they would lift those files out of the repository's own rules. The `.gitignore` entries include `.env` and `.env.*`, which match in every folder. So that no sample disappears from `git status`, `/.env.example` and `/.env.sample` at the root are re-included unless the repository already ignores them, and so is each such file in a subfolder that exists and is untracked but not ignored; a sample added to a subfolder later needs its own `!` line or `git add -f`. These lines are written after `.env.*` even where the file already has them further up, since git goes by the last line that matches. Version 0.4.0 of the template wrote `!.env.example` and `!.env.sample` instead, which re-include the name in every folder, also where a rule of yours ignores it. The installer does not change lines that are already there: it warns about these two and names the untracked samples in subfolders that git shows because of those very lines. To move on, change them to `!/.env.example` and `!/.env.sample`, look at `git status`, and add a `!/folder/.env.example` line for each sample in a subfolder that is meant to be committed. Files git already tracks stay tracked whatever the `.gitignore` says, so a sample added while those lines were there is not affected by the change: afterwards, `git ls-files -ci --exclude-standard` lists the tracked files the `.gitignore` ignores. It can list other files too; keep each one that is meant to be shared, and stop tracking the others with `git rm --cached`. It warns when the repository's settings or `.claude/settings.local.json` turn hooks or the sandbox off; when git, asked with `git check-ignore`, would still track a file the template ignores (a later `!` line re-including it, for example); when git already tracks such a file (`git rm --cached` stops that); and when git ignores an installed file or the shared `.claude/settings.json`, which a clone would then lack.

To update a repository that has an earlier version, run the new template's installer with `--update` (`--update --write` to apply). It makes `.claude/hooks/` the new version's (files that differ are replaced, new ones added, ones the template dropped removed) and registers the guard afresh, since an old guard keeps the gaps later versions closed. A replaced file keeps its read and write permissions. It stops before changing anything when the new guard could not be registered, or when a file it would remove is another name for one it installs (as on a file system that ignores case). It runs only in a git checkout whose `.claude/hooks/` has no uncommitted changes, so review the result with `git diff` and commit it, naming the template version in the message. Everything else is kept as before; compare the files it lists with the template by hand.

## Install the user layer (once per machine)

```sh
python3 .template/install_user.py            # show what would change
python3 .template/install_user.py --write    # apply it; the old settings are backed up
```

This merges the sandbox and credential settings into `~/.claude/settings.json` (your existing values win and are reported). To undo it, copy the backup it printed (`settings.json.bak-<time>`) back over `settings.json`. If `settings.json` is a symbolic link (dotfiles), it writes the file the link points to, and the dry run names it. If you set `CLAUDE_CONFIG_DIR`, it writes `settings.json` there instead, as Claude Code reads it; the rules that name `~/.claude` (the ask rules on your settings and the guard's protected files) do not follow the variable. Know the side effects before you apply it:

- `sandbox.failIfUnavailable: true` makes Claude Code exit at startup where the sandbox cannot run: native Windows, and Linux without bubblewrap and socat.
- On Ubuntu, AppArmor can stop the Linux sandbox even with bubblewrap and socat installed. Claude Code still starts, and every sandboxed command then fails before it runs (`apply-seccomp: ... nested userns is capability-restricted`); nothing runs outside the sandbox. Add the AppArmor profile from [Troubleshoot Bash sandboxing](https://code.claude.com/docs/en/sandbox-troubleshooting#add-an-apparmor-profile-for-bubblewrap). Where Ubuntu ships its own `bwrap-userns-restrict` profile (seen on 26.10), that file defines a profile with the same name, `bwrap`, and can replace yours when AppArmor reloads, so disable it too, then restart Claude Code:

  ```sh
  sudo ln -s /etc/apparmor.d/bwrap-userns-restrict /etc/apparmor.d/disable/
  sudo apparmor_parser -R /etc/apparmor.d/bwrap-userns-restrict
  sudo apparmor_parser -r /etc/apparmor.d/bwrap
  ```

  `sudo grep bwrap /sys/kernel/security/apparmor/profiles` should then list `bwrap (unconfined)` and no `unpriv_bwrap`. This relaxes AppArmor for every program that uses bubblewrap, not only Claude Code. The sandbox and the installers were checked on macOS and on Ubuntu 26.10 (arm64); WSL2 has not been checked.
- `sandbox.network.strictAllowlist: true` makes sandboxed commands fail to reach any host that is not on the allowlist, with no prompt to allow it once. The allowlist is `sandbox.network.allowedDomains` plus `WebFetch(domain:...)` allow rules in your own settings; Claude Code ignores the hosts a repository lists in `.claude/settings.json` or `.claude/settings.local.json` while this is on, so a project cannot widen it. Every allowed host is also a way out for data (a command can upload what it reads to any of them), so keep the list short. For hosts that only one project needs, put them in a file outside the repository and start Claude Code there with `claude --settings <file>`; check on the Config tab of `/sandbox` that they are listed. The installer only adds: values that an earlier version of the template set and this one dropped (the GitHub and paper database hosts, `cleanupPeriodDays`) stay in your settings, and the installer lists them for you to remove.
- By default, sandboxed commands can write to the project, the temp folder and a few other folders, but not to caches in your home folder such as `~/.cache/uv`. `UV_CACHE_DIR=.cache/uv` is a relative path, resolved in the folder where uv runs: normally the project root, so each project gets its own uv cache inside it (running uv from a subfolder makes another cache there). A sandboxed command could tamper with that cache, but it can already change the project's `.venv` the same way, and the tampering stays in that project instead of reaching every project and the tools that run outside the sandbox. uv writes a `.gitignore` into the cache, so git ignores it. Each project downloads its packages once.
- GitHub is not allowed by default: a sandboxed command could push what it reads to any repository there, with a token it brings along. Sandboxed `git clone`, `git fetch` and `git pull` over HTTPS, and packages installed from GitHub, therefore fail; run them in your terminal, or allow the hosts as described above when a project needs them:

  ```json
  { "sandbox": { "network": { "allowedDomains": ["github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"] } } }
  ```

  `gh` is not affected: it runs outside the sandbox (see `excludedCommands`), and the guard asks before any `gh` command that is not read-only.
- Hugging Face is not allowed by default either. To use it in a project, allow its hosts as described above:

  ```json
  { "sandbox": { "network": { "allowedDomains": ["huggingface.co", "*.huggingface.co", "hf.co", "*.hf.co"] } } }
  ```

  and keep its cache in the project with `{ "env": { "HF_HOME": ".cache/huggingface" } }` in the project's `.claude/settings.local.json` (the template's `.gitignore` already ignores `.cache/`; add it if your project's does not).

  `*.hf.co` also covers the download hosts below it, such as `cas-server.xethub.hf.co`. With `HF_HOME` in the project, sandboxed commands do not see the token you saved with `hf auth login`; gated or private models need that token, so download those in your terminal. Do not run `hf auth login` inside Claude Code: with `HF_HOME` in the project the token would be saved under `.cache/huggingface/`, which the project settings deny reading but sandboxed commands could still open. The hosts accept uploads too, so leave them out of projects that do not need them.
- On macOS the sandbox blocks the system's certificate service, which `huggingface_hub` uses to check servers, and Hugging Face's Xet download client fails there as well. The installer therefore sets `SSL_CERT_FILE=/etc/ssl/cert.pem` (unless your shell already sets it) and `HF_HUB_DISABLE_XET=1` there: Python clients check servers against that file, and Hugging Face downloads use plain HTTPS instead of Xet. A certificate that exists only in your Keychain (for example a company proxy's) is not in that file; point `SSL_CERT_FILE` at a file that includes it. Both settings reach everything Claude Code starts, not only sandboxed commands, and the Xet failure is not understood yet; treat them as workarounds to remove once it is. Go tools such as `gh` hit the same block inside the sandbox; `gh` runs outside it (see `excludedCommands`).
- Claude Code keeps session transcripts for 30 days by default (`cleanupPeriodDays`). The template leaves that alone; if you set a shorter period, Claude Code deletes older transcripts at its next start, the ones you already have included.
- `DISABLE_TELEMETRY` also turns off the features that need Claude Code's feature flags; `/status` lists them (for example `/advisor`, `/import` and `/skill-doctor`). Remove the variable from `env` if you need one of them.
- Hooks already in your settings stay, and hooks run outside the sandbox. The installer lists the events they are on; check what each one runs with `/hooks` (tools such as agent dashboards add hooks that receive every prompt and tool result).
- `DISABLE_AUTOUPDATER` turns off the built-in updater. Install Claude Code with mise instead (`mise use -g claude@latest`) and update with `mise upgrade`; mise's `minimum_release_age` delays new releases of every tool until they have been public for a while.

## API keys for the applications you build

When you build an application that calls an LLM or another paid API, the settings here keep its keys away from Claude, within these limits:

- Claude's file tools cannot read `.env` files, and, with the user layer installed, sandboxed commands run without `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `HF_TOKEN` and the other variables listed in `sandbox.credentials.envVars`. With the strict allowlist, sandboxed commands cannot reach the API hosts either, unless your own settings allow those hosts.
- Variables not in that list still reach sandboxed commands, and commands outside the sandbox (`gh`, `docker`, `!` commands) get your whole environment.
- None of this affects Claude Code's own connection to Anthropic, or anything you run in your own terminal.

A workable split:

1. **Develop and test without keys.** Make the LLM client replaceable and use a fake client or recorded responses in tests. Claude can run these freely in the sandbox, and they cover most of an agent's loop, parsing and error handling.
2. **Run tests against the real API yourself.** Mark them (for example `@pytest.mark.live`, run with `pytest -m live`) and run them in your terminal, with the key from `.env` or injected per run by a secret manager (for example `op run --env-file=.env.tpl -- uv run pytest -m live`). Run them only on code you have reviewed, after rebuilding `.venv`: the tests and `conftest.py` are files Claude can change (see the limits above).
3. **Keep production keys in the deployment platform's secret store.**

If you want Claude to call a real API in a project, open it on purpose and narrowly: allow the API's hosts only for that project, with a `--settings` file as described under the user layer, and give it a separate key for that project with a low spending limit, under a variable name that is not in the deny list (for example `MYAPP_LLM_KEY`). Do not take your everyday keys out of the deny list.

## Skills and agents

The template ships no skills or agents: it is the setup they run in. Add the ones a project needs under `.claude/skills/` and `.claude/agents/`.

- The project settings ask before Claude edits files there, and the guard asks before shell writes to them, so a change to what Claude may do shows up as a prompt.
- Read a skill or agent from elsewhere before you add it. Its hooks run outside the sandbox with your access, and the commands it pre-approves with `allowed-tools` run without asking.
- `.template/check_frontmatter.py` checks the front matter of skills, agents and rules: `python3 -I .template/check_frontmatter.py .claude`. Claude Code ignores unknown keys silently, so a misspelled key quietly changes what a skill or agent may do.
- `/code-review` is bundled with Claude Code and set to run only when you ask (`skillOverrides` in the project settings). It follows `CLAUDE.md` and `.claude/rules/` (it cited rule files by name on a Mac with Claude Code 2.1.341), and keeps its own report format (`important` / `nit`).

## Maintaining the template

`mise run check` runs everything CI runs: a secret scan of the history, a check that no tracked file is a personal settings file, backup, token or key, formatting, lint, a check of the front matter of skills, agents and rules, types, and the tests on Python 3.9 and the default `python3`.
