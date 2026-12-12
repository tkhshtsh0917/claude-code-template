"""The user-settings merge must only add, never drop or overwrite."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from install_user import TEMPLATE, merge, platform_env  # noqa: E402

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


class PlatformEnvTest(unittest.TestCase):
    def test_macos_with_a_certificate_file_gets_the_tls_workarounds(self) -> None:
        with tempfile.NamedTemporaryFile() as cert:
            env = platform_env("Darwin", Path(cert.name))
        self.assertEqual(env, {"SSL_CERT_FILE": cert.name, "HF_HUB_DISABLE_XET": "1"})

    def test_other_systems_or_a_missing_file_get_nothing(self) -> None:
        with tempfile.NamedTemporaryFile() as cert:
            self.assertEqual(platform_env("Linux", Path(cert.name)), {})
        self.assertEqual(platform_env("Darwin", Path("/nonexistent/cert.pem")), {})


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
            self.assertFalse((Path(tmp) / ".cache").exists())

    def test_sandbox_cache_is_absolute_and_created(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            target = home / "settings.json"
            self.assertEqual(self.run_script(target, "--write").returncode, 0)

            cache = Path(json.loads(target.read_text())["env"]["UV_CACHE_DIR"])
            self.assertEqual(cache, home / ".cache" / "claude-sandbox" / "uv")
            self.assertTrue(cache.is_dir())
            self.assertEqual(cache.stat().st_mode & 0o777, 0o700)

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
            self.assertIn("existing hooks on PreToolUse, Stop are kept and run outside the sandbox", output)

    def test_invalid_json_is_not_touched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "settings.json"
            target.write_text("{broken")
            self.assertNotEqual(self.run_script(target, "--write").returncode, 0)
            self.assertEqual(target.read_text(), "{broken")


if __name__ == "__main__":
    unittest.main()
