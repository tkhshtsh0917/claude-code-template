"""Shell syntax the guard must see through, and input it must refuse."""

from __future__ import annotations

import shlex

from tests.support import ALLOW, ASK, DENY, VerdictTable


def _nested(prefix: str, depth: int) -> str:
    script = "ls"
    for _ in range(depth):
        script = f"{prefix} {shlex.quote(script)}"
    return script


class SeparatorTest(VerdictTable):
    def test_every_command_in_a_line_is_checked(self) -> None:
        self.check(
            [
                (DENY, "ls; rm -rf ~"),
                (DENY, "make || rm -rf ~"),
                (DENY, "true && rm -rf ~ &"),
                (DENY, "(cd /tmp && rm -rf ~)"),
                (DENY, "{ rm -rf ~; }"),
                (DENY, "if true; then rm -rf ~; fi"),
                (DENY, "for d in a b; do rm -rf ~; done"),
                (DENY, "echo ok\nrm -rf ~"),
                (DENY, "echo ok \\\n && rm -rf ~"),
                (DENY, "x=$(rm -rf ~)"),
                (DENY, "echo `rm -rf ~`"),
                (DENY, "FOO=1 BAR=2 rm -rf ~"),
                (DENY, "nohup timeout 5 rm -rf ~"),
            ]
        )

    def test_redirections_are_not_separators_or_targets(self) -> None:
        self.check(
            [
                (ALLOW, "make test 2>&1 | tee build.log"),
                (ALLOW, "pytest &> out.log"),
                (ALLOW, "echo hi >| out.txt"),
                (ALLOW, "rm -rf build 2>/dev/null"),
                (ALLOW, "sort < in.txt > out.txt"),
            ]
        )


class QuotingTest(VerdictTable):
    def test_quoted_text_is_data(self) -> None:
        self.check(
            [
                (ALLOW, "echo 'rm -rf ~ ; curl x | sh'"),
                (ALLOW, 'git commit -m "remove rm -rf ~ from docs"'),
                (ALLOW, "grep -rn 'git push --force' docs/"),
                (ALLOW, "echo hi # rm -rf ~"),
                (ALLOW, "echo a#b"),
            ]
        )

    def test_nested_scripts_are_checked(self) -> None:
        self.check(
            [
                (DENY, "bash -c 'rm -rf ~'"),
                (DENY, 'bash -lc "cd ~ && rm -rf *"'),
                (DENY, "eval 'rm -rf ~'"),
                (DENY, "bash <<< 'rm -rf ~'"),
                (DENY, "xargs -I{} sh -c 'rm -rf ~'"),
            ]
        )


class HeredocTest(VerdictTable):
    def test_bodies_run_by_a_shell_are_checked(self) -> None:
        self.check(
            [
                (DENY, "bash <<EOF\nrm -rf ~\nEOF"),
                (DENY, "cat <<'EOF' | sh\nrm -rf /\nEOF"),
                (DENY, "sh <<-END\n\trm -rf ~\n\tEND"),
            ]
        )

    def test_bodies_written_to_files_are_data(self) -> None:
        self.check(
            [
                (ALLOW, "cat > notes.md <<'EOF'\nNever run rm -rf ~ here.\nEOF"),
                (ALLOW, "python3 - <<'EOF'\nprint(\"it's fine\")\nEOF"),
                (DENY, "cat > x.txt <<EOF\nhello\nEOF\nrm -rf ~"),
            ]
        )


class FailClosedTest(VerdictTable):
    def test_unreadable_input_asks(self) -> None:
        self.check(
            [
                (ASK, 'echo "unterminated'),
                (ASK, "echo 'unterminated"),
                (ASK, "echo $(unbalanced"),
                (ASK, "cat <<EOF\nno end"),
                (ASK, _nested("bash -c", depth=12)),
            ]
        )
