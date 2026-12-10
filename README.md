# claude-code-template

A GitHub template that sets up [Claude Code](https://code.claude.com/docs) safely for machine learning, search and recommendation, NLP and backend work.

- **Safe defaults**: secrets and credentials are off limits, risky shell commands are blocked or need your confirmation, and the Bash sandbox keeps shell commands inside the project (`gh` and `docker` run outside it).
- **Workflows**: design review, ML-aware code review, literature surveys with verified references, and Obsidian knowledge base upkeep.
- **Little in your way**: the template's documents and code live under `.claude/` and `.template/`, so this README and `LICENSE` are yours to replace. Keep `mise.toml` and `.pre-commit-config.yaml`, which the setup uses; `.github/workflows/check.yml` tests the template itself and goes when you delete `.template/`.

## Use it

1. Click **Use this template** on GitHub, clone your new repository, and run `mise trust && mise install && mise run setup`.
2. Once per machine, run `python3 .template/install_user.py --write` to turn on the sandbox (run it without `--write` first to see the changes).
3. Fill in `.claude/CLAUDE.md`, replace this README with your project's own, and start Claude Code from the repository root.

To add the setup to an existing repository instead, run `python3 .template/install_project.py ../your-repo`.

Details, including what is enforced, its limits and every workflow, are in [`.claude/README.md`](.claude/README.md).

## License

[MIT No Attribution](LICENSE): copy, change and relicense any part without keeping the notice.
