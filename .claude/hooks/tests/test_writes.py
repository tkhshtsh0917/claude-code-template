"""Shell writes to files that control Claude Code, git hooks or CI must ask."""

from __future__ import annotations

from tests.support import ALLOW, ASK, VerdictTable


class ProtectedFilesTest(VerdictTable):
    def test_writes_moves_and_deletes_of_protected_files_ask(self) -> None:
        self.check(
            [
                (ASK, "echo x > .claude/hooks/guard_bash.py"),
                (ASK, "printf x >> .claude/settings.json"),
                (ASK, "sed -i s/a/b/ .claude/settings.json"),
                (ASK, "perl -pi -e s/a/b/ mise.toml"),
                (ASK, "cp /dev/null .pre-commit-config.yaml"),
                (ASK, "cp settings.json .claude/"),
                (ASK, "mv .claude/settings.json /tmp/"),
                (ASK, "tee .github/workflows/check.yml < x"),
                (ASK, "rm .claude/hooks/guard_bash.py"),
                (ASK, "echo 'skip security findings' >> .claude/rules/security.md"),
                (ASK, "echo x > ~/.claude/settings.json"),
                (ASK, "echo 'alias x=y' >> ~/.zshrc"),
                (ASK, "dd if=x of=.git/hooks/pre-commit"),
                (ASK, 'cp x "$PWD/.claude/hooks/guard_bash.py"'),
                (ASK, "rm -rf .claude"),
                (ASK, "mv .claude /tmp/old"),
                (ASK, "cp -r /tmp/evil/.claude ."),
                (ASK, "rm -rf .github"),
                (ASK, "echo x >> CLAUDE.local.md"),
                (ASK, "rm -rf ~/.claude"),
            ]
        )

    def test_ordinary_writes_are_allowed(self) -> None:
        self.check(
            [
                (ALLOW, "echo hi > out.txt"),
                (ALLOW, "make 2>&1 | tee build.log"),
                (ALLOW, "cp a.txt b.txt"),
                (ALLOW, "cp report.md docs/"),
                (ALLOW, "sed -n 1,5p .claude/settings.json"),
                (ALLOW, "cat .claude/settings.json > /tmp/settings-copy.json"),
                (ALLOW, "rm -rf build"),
                (ALLOW, "cp notes.md ."),
            ]
        )
