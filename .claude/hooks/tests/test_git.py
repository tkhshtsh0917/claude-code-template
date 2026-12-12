"""Git rules, including forms that plain permission rules do not match."""

from __future__ import annotations

from tests.support import ALLOW, ASK, DENY, VerdictTable


class PushTest(VerdictTable):
    def test_history_rewriting_push_is_denied(self) -> None:
        self.check(
            [
                (DENY, "git push --force origin main"),
                (DENY, "git push -f"),
                (DENY, "git push -fu origin feat"),
                (DENY, "git -C . push -f"),
                (DENY, "git -c color.ui=never push --force"),
                (DENY, "git push origin +main"),
                (DENY, "git push origin :old-branch"),
                (DENY, "git push --delete origin feat"),
                (DENY, "git push --mirror backup"),
                (DENY, "sh -c 'git push --force'"),
            ]
        )

    def test_other_pushes_ask(self) -> None:
        self.check(
            [
                (ASK, "git push"),
                (ASK, "git push origin feat"),
                (ASK, "git push --force-with-lease origin feat"),
                (ASK, "git --no-pager push -u origin feat"),
            ]
        )


class LocalGitTest(VerdictTable):
    def test_discarding_work_asks(self) -> None:
        self.check(
            [
                (ASK, "git reset --hard HEAD~1"),
                (ASK, "git clean -fdx"),
                (ASK, "git checkout -- src/app.py"),
                (ASK, "git checkout ."),
                (ASK, "git restore src/app.py"),
                (ASK, "git switch -f main"),
                (ASK, "git branch -D old"),
                (ASK, "git branch -d -f old"),
                (ASK, "git stash drop"),
                (ASK, "git filter-repo --path secrets --invert-paths"),
                (ASK, "git reflog expire --expire=now --all"),
            ]
        )

    def test_everyday_git_is_allowed(self) -> None:
        self.check(
            [
                (ALLOW, "git status"),
                (ALLOW, "git log --oneline -5"),
                (ALLOW, "git commit -m 'fix: handle empty input'"),
                (ASK, "git checkout .claude"),
                (ASK, "git rm -rf ."),
                (ASK, "git rm -r ."),
                (ASK, "git rm -f notes.md"),
                (ALLOW, "git rm --cached secrets.env"),
                (ALLOW, "git rm old.py"),
                (ALLOW, "git checkout feature/x"),
                (ALLOW, "git switch -c feature/y"),
                (ALLOW, "git restore --staged src/app.py"),
                (ALLOW, "git reset HEAD~1"),
                (ALLOW, "git clean -n"),
                (ALLOW, "git branch -d merged"),
                (ALLOW, "git stash"),
                (ALLOW, "git config user.name"),
                (ALLOW, "git config user.email me@example.com"),
            ]
        )


class GitConfigTest(VerdictTable):
    def test_command_running_options_ask(self) -> None:
        self.check(
            [
                (ASK, "git -c core.hooksPath=/tmp/h commit -m x"),
                (ASK, "git -c core.sshCommand='sh -c id' fetch"),
                (ASK, "git config core.fsmonitor ./run.sh"),
                (ASK, "git config --global user.name me"),
                (ALLOW, "git config --global --get user.name"),
            ]
        )


class HookBypassTest(VerdictTable):
    def test_skipping_pre_commit_asks(self) -> None:
        self.check(
            [
                (ASK, "git commit --no-verify -m 'wip'"),
                (ASK, "git commit -nm 'wip'"),
                (ASK, "git -C . commit -n -m wip"),
                (ASK, "SKIP=secrets git commit -m wip"),
                (ASK, "env PRE_COMMIT_ALLOW_NO_CONFIG=1 git commit -m wip"),
                (ASK, "git merge --no-verify feature"),
                (ASK, "git commit -m x --no-veri"),
                (ASK, "git merge --no-verif feature"),
                (ASK, "git push --no-verify origin feat"),
                (DENY, "git push --force --no-verify origin main"),
                (DENY, "git push --mirror --no-verify origin"),
                (DENY, "git -c core.hooksPath=/dev/null push -f origin main"),
                (ALLOW, "git commit -m 'fix: handle -n flag in parser'"),
                (ALLOW, "git commit -am 'docs: update'"),
                (ALLOW, "GIT_AUTHOR_DATE=now git commit -m x"),
            ]
        )
