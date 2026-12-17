"""The user-settings merge must only add, never drop or overwrite."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import install_user  # noqa: E402
from install_user import RETIRED, TEMPLATE, default_target, merge, platform_env  # noqa: E402
from settings_files import load, retired  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[1] / "install_user.py"


class MergeTest(unittest.TestCase):
    def test_adds_missing_keys_and_list_items(self) -> None:
        notes: list[str] = []
        current = {"permissions": {"deny": ["Read(a)"]}, "model": "opus"}
        template = {"permissions": {"deny": ["Read(a)", "Read(b)"], "ask": ["Bash(x)"]}}
        merged = merge(current, template, "", notes)

        self.assertEqual(merged["permissions"]["deny"], ["Read(a)", "Read(b)"])
        self.assertEqual(merged["permissions"]["ask"], ["Bash(x)"])
        self.assertEqual(merged["model"], "opus")
        self.assertEqual(len(notes), 2)

    def test_existing_values_win_and_are_reported(self) -> None:
        notes: list[str] = []
        merged = merge({"cleanupPeriodDays": 60}, {"cleanupPeriodDays": 14}, "", notes)
        self.assertEqual(merged, {"cleanupPeriodDays": 60})
        self.assertIn("keep cleanupPeriodDays = 60", notes[0])

    def test_merge_is_idempotent(self) -> None:
        template = json.loads(TEMPLATE.read_text(encoding="utf-8"))
        once = merge({}, template, "", [])
        notes: list[str] = []
        self.assertEqual(merge(once, template, "", notes), once)
        self.assertEqual(notes, [])


class RetiredTest(unittest.TestCase):
    def test_values_an_earlier_version_set_are_pointed_out(self) -> None:
        settings = {"cleanupPeriodDays": 14, "sandbox": {"network": {"allowedDomains": ["pypi.org", "github.com"]}}}

        notes = "\n".join(retired(settings, load(RETIRED), "settings.json"))

        self.assertIn('"github.com"', notes)
        self.assertIn("cleanupPeriodDays has 14", notes)
        self.assertNotIn("pypi.org", notes)

    def test_other_values_and_shapes_are_left_alone(self) -> None:
        settings = {"cleanupPeriodDays": 30, "sandbox": {"network": "off"}}

        self.assertEqual(retired(settings, load(RETIRED), "settings.json"), [])
        self.assertEqual(retired({}, load(RETIRED), "settings.json"), [])

    def test_nothing_retired_is_still_in_the_template(self) -> None:
        self.assertEqual(retired(load(TEMPLATE), load(RETIRED), "template"), [])


class PlatformEnvTest(unittest.TestCase):
    def test_macos_gets_the_tls_workarounds(self) -> None:
        with tempfile.NamedTemporaryFile() as cert:
            env = platform_env("Darwin", {}, Path(cert.name))
        self.assertEqual(env, {"SSL_CERT_FILE": cert.name, "HF_HUB_DISABLE_XET": "1"})

    def test_a_certificate_file_set_in_the_shell_is_left_alone(self) -> None:
        with tempfile.NamedTemporaryFile() as cert:
            env = platform_env("Darwin", {"SSL_CERT_FILE": "/corp/ca.pem"}, Path(cert.name))
        self.assertEqual(env, {"HF_HUB_DISABLE_XET": "1"})

    def test_other_systems_get_nothing(self) -> None:
        with tempfile.NamedTemporaryFile() as cert:
            self.assertEqual(platform_env("Linux", {}, Path(cert.name)), {})
        self.assertNotIn("SSL_CERT_FILE", platform_env("Darwin", {}, Path("/nonexistent/cert.pem")))


class TargetTest(unittest.TestCase):
    def test_claude_config_dir_moves_the_settings_file(self) -> None:
        self.assertEqual(default_target({"CLAUDE_CONFIG_DIR": "/cfg"}), Path("/cfg/settings.json"))
        self.assertEqual(default_target({}), Path.home() / ".claude" / "settings.json")


class ScriptTest(unittest.TestCase):
    def run_script(self, target: Path, *extra: str) -> subprocess.CompletedProcess:
        # The temporary folder stands in for the home folder, so no test writes to the real one.
        command = [sys.executable, "-I", str(SCRIPT), "--target", str(target), *extra]
        env = {**os.environ, "HOME": str(target.parent)}
        return subprocess.run(command, capture_output=True, text=True, timeout=30, env=env)

    def test_dry_run_does_not_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "settings.json"
            self.assertEqual(self.run_script(target).returncode, 0)
            self.assertFalse(target.exists())

    def test_write_keeps_a_backup_and_user_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "settings.json"
            target.write_text(json.dumps({"cleanupPeriodDays": 60, "theme": "dark"}))
            self.assertEqual(self.run_script(target, "--write").returncode, 0)

            merged = json.loads(target.read_text())
            self.assertEqual((merged["cleanupPeriodDays"], merged["theme"]), (60, "dark"))
            self.assertTrue(merged["sandbox"]["enabled"])
            self.assertEqual(len(list(Path(tmp).glob("settings.json.bak-*"))), 1)

    def test_existing_hooks_are_pointed_out(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "settings.json"
            hook = {"hooks": [{"type": "command", "command": "true"}]}
            target.write_text(json.dumps({"hooks": {"Stop": [hook], "PreToolUse": [hook], "SessionEnd": []}}))
            output = self.run_script(target).stdout
            self.assertIn("keep hooks on PreToolUse, Stop, which run outside the sandbox", output)

            target.write_text(json.dumps({"hooks": [], "statusLine": {"type": "command", "command": "x"}}))
            result = self.run_script(target)
            self.assertEqual(result.returncode, 0)
            self.assertIn("keep statusLine, which run outside the sandbox", result.stdout)

    def test_a_kept_absolute_uv_cache_is_pointed_out(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "settings.json"
            target.write_text(json.dumps({"env": {"UV_CACHE_DIR": "/Volumes/ssd/uv"}}))
            output = self.run_script(target).stdout
            self.assertIn("UV_CACHE_DIR stays /Volumes/ssd/uv", output)
            self.assertNotIn("UV_CACHE_DIR stays", self.run_script(Path(tmp) / "fresh.json").stdout)

    def test_main_adds_the_macos_settings_on_macos(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            tempfile.NamedTemporaryFile() as cert,
            contextlib.ExitStack() as stack,
        ):
            target = Path(tmp) / "settings.json"
            stack.enter_context(mock.patch.object(install_user.platform, "system", return_value="Darwin"))
            stack.enter_context(mock.patch.object(install_user, "MACOS_CERT_FILE", Path(cert.name)))
            stack.enter_context(mock.patch.object(sys, "argv", ["install_user.py", "--target", str(target), "--write"]))
            stack.enter_context(mock.patch.dict(os.environ))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            os.environ.pop("SSL_CERT_FILE", None)
            install_user.main()

            env = json.loads(target.read_text())["env"]
            self.assertEqual(env["SSL_CERT_FILE"], cert.name)
            self.assertEqual(env["HF_HUB_DISABLE_XET"], "1")

    def test_a_linked_parent_folder_is_named_before_writing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            shared = Path(tmp) / "shared"
            shared.mkdir()
            (shared / "settings.json").write_text('{"custom": "kept"}')
            (Path(tmp) / "user").symlink_to(shared)

            output = self.run_script(Path(tmp) / "user" / "settings.json").stdout

            self.assertIn(f"the change goes to {(shared / 'settings.json').resolve()}", output)

    def test_invalid_json_is_not_touched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "settings.json"
            target.write_text("{broken")
            self.assertNotEqual(self.run_script(target, "--write").returncode, 0)
            self.assertEqual(target.read_text(), "{broken")


if __name__ == "__main__":
    unittest.main()
