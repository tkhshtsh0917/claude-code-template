"""Deletion rules: rm, find, disk wiping, and how cd changes their meaning."""

from __future__ import annotations

from dataclasses import replace

from guard.model import Context
from tests.support import ALLOW, ASK, CTX, DENY, HOME, VerdictTable


class RmTest(VerdictTable):
    def test_fatal_targets_are_denied(self) -> None:
        self.check(
            [
                (DENY, "rm -rf ~/"),
                (DENY, "rm -rf tests/ patches/ plan/ ~/"),  # the reported home-directory wipe
                (DENY, "rm -rf /"),
                (DENY, "rm -rf /*"),
                (DENY, "rm -rf ~/*"),
                (DENY, "rm -fr $HOME"),
                (DENY, 'rm -rf "${HOME}"'),
                (DENY, 'rm -rf "$DIR/"'),
                (DENY, 'rm -rf "$DIR"/*'),
                (DENY, "rm -rf /usr"),
                (DENY, "rm -rf /work"),  # a parent of the project
                (DENY, "rm -rf .."),
                (DENY, "/bin/rm -rf ~/"),
                (DENY, "sudo rm -rf / --no-preserve-root"),
                (DENY, "env -i rm -R ~"),
                (DENY, "command rm -r -f ~"),
            ]
        )

    def test_outside_project_or_unverifiable_asks(self) -> None:
        self.check(
            [
                (ASK, "rm --recursive --force ~/proj"),
                (ASK, "rm -rf ../other-project"),
                (ASK, "rm -rf /opt/tool/cache"),
                (ASK, 'rm -rf "$BUILD_DIR/out"'),
                (ASK, "rm -rf $(pwd)/build"),
                (ASK, "rm -rf ~alice/tmp"),
                (ASK, "rm -rf ."),
                (ASK, "rm -rf *"),
                (ASK, "rm -rf .git"),
                (ASK, "rm -rf sub/.git/objects"),
                (ASK, "rm -f ~/.zshrc"),
                (ASK, "rm /x"),  # without -r nothing is fatal, but it is outside the project
                (ASK, "find . -name '*.log' | xargs rm -rf"),
            ]
        )

    def test_project_and_temp_paths_are_allowed(self) -> None:
        self.check(
            [
                (ALLOW, "rm -rf build/"),
                (ALLOW, "rm -rf ./node_modules dist .pytest_cache"),
                (ALLOW, "rm -f src/*.pyc"),
                (ALLOW, 'rm -r "${TMPDIR}/x"'),
                (ALLOW, "rm -rf /tmp/run-42"),
                (ALLOW, "rm -rf $CLAUDE_PROJECT_DIR/build"),
                (ALLOW, "rm -- -odd-name"),
                (ALLOW, "rmdir empty"),
            ]
        )


class TempTest(VerdictTable):
    def test_only_a_tmpdir_the_hook_saw_counts_as_a_temp_folder(self) -> None:
        self.check([(DENY, 'rm -rf "$TMP"/*'), (DENY, 'rm -rf "$TEMP"/*'), (ALLOW, 'rm -rf "$TMPDIR"/build')])
        self.check([(ASK, 'rm -rf "$TMPDIR"/build')], replace(CTX, tmpdir=""))

    def test_a_project_in_a_temp_folder_keeps_its_protections(self) -> None:
        ctx = Context(project_dir="/tmp/demo", cwd="/tmp/demo", home=HOME, temp_dirs=("/tmp",))
        self.check(
            [(ASK, "rm -rf .git"), (ASK, "rm -rf *"), (ALLOW, "rm -rf build"), (ALLOW, "rm -rf /tmp/other")], ctx
        )


class CdTest(VerdictTable):
    def test_cd_moves_relative_targets(self) -> None:
        self.check(
            [
                (DENY, "cd ~ && rm -rf *"),
                (DENY, "cd / ; rm -rf usr"),
                (ALLOW, "cd /tmp && rm -rf x"),
                (ALLOW, "cd sub && rm -rf build"),
                (ASK, "cd $SOMEWHERE && rm -rf build"),
                (ASK, "cd - && rm -rf build"),
                (DENY, 'eval "cd ~"; rm -rf *'),
                (DENY, "source <(echo cd ~); rm -rf *"),
                (DENY, ". ./env.sh; rm -rf *"),
                (DENY, "pushd ~; pushd /tmp/b; popd; rm -rf *"),
                (DENY, "f(){ cd ~; }; f; rm -rf *"),
                (DENY, "function f { cd ~; }; f; rm -rf *"),
                (ASK, "source .venv/bin/activate; rm -rf build"),
                (ALLOW, "source .venv/bin/activate && pytest -q"),
            ]
        )


class FindTest(VerdictTable):
    def test_find_deletions(self) -> None:
        self.check(
            [
                (DENY, "find ~ -delete"),
                (DENY, "find / -exec rm -rf {} +"),
                (ASK, "find ~ -name '*.tmp' -delete"),
                (ASK, "find /opt/x -type f -delete"),
                (ASK, "find . -delete"),
                (ALLOW, "find . -name '*.pyc' -delete"),
                (ASK, "find . -type f -delete"),
                (ASK, "find . -type f -exec rm {} +"),
                (ALLOW, "find build -type f -exec rm {} +"),
                (ALLOW, "find ~ -name '*.md'"),
            ]
        )


class DiskTest(VerdictTable):
    def test_disk_wiping_is_denied(self) -> None:
        self.check(
            [
                (DENY, "mkfs.ext4 /dev/sdb1"),
                (DENY, "diskutil eraseDisk APFS X disk4"),
                (DENY, "dd if=/dev/zero of=/dev/disk2 bs=1m"),
                (ALLOW, "dd if=in.img of=out.img"),
            ]
        )
