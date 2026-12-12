# claude-code-template

A GitHub template that sets up [Claude Code](https://code.claude.com/docs) safely for machine learning, search and recommendation, NLP and backend work.

- **Safe defaults**: secrets and credentials are off limits, risky shell commands are blocked or need your confirmation, and the Bash sandbox keeps shell commands inside the project (`gh` and `docker` run outside it).
- **A base to build on**: no skills or agents of its own. Add the ones each project needs; the settings ask before Claude changes them.
- **Little in your way**: the template's documents and code live under `.claude/` and `.template/`, so this README and `LICENSE` are yours to replace. Keep `mise.toml` and `.pre-commit-config.yaml`, which the setup uses; `.github/workflows/check.yml` tests the template itself and goes when you delete `.template/`.

## Use it

1. Click **Use this template** on GitHub, clone your new repository, and run `mise trust && mise install && mise run setup`.
2. Once per machine, run `python3 .template/install_user.py --write` to turn on the sandbox (run it without `--write` first to see the changes).
3. Fill in `.claude/CLAUDE.md`, replace this README with your project's own, and start Claude Code from the repository root.

To add the setup to an existing repository instead, run `python3 .template/install_project.py ../your-repo` to see what it changes, then again with `--write` to apply it.

Details, including what is enforced and its limits, are in [`.claude/README.md`](.claude/README.md).

## License

[MIT No Attribution](LICENSE): copy, change and relicense any part without keeping the notice.
