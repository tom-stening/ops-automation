from __future__ import annotations

import hashlib
import io
import os
import re
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from tests.helpers import load_script

hook = load_script("precommit_hook")

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / ".pre-commit-hooks.yaml"
LOCAL_CONFIG = ROOT / ".pre-commit-config.yaml"
EXAMPLE = ROOT / "examples" / "pre-commit-config.yaml"
SECRET_SCAN = ROOT / ".github" / "workflows" / "secret-scan.yml"


def hooks_in(path: Path) -> dict[str, dict[str, str]]:
    """Read the flat `key: value` lines of each hook, keyed by id.

    Enough for these hand-written files; the test suite stays stdlib-only.
    """
    hooks: dict[str, dict[str, str]] = {}
    current: dict[str, str] | None = None
    for line in path.read_text().splitlines():
        m = re.match(r"^\s*(-\s+)?([a-z_]+):\s*(.*?)\s*(#.*)?$", line)
        if not m or line.lstrip().startswith("#"):
            continue
        key, value = m.group(2), m.group(3)
        if key == "id" and m.group(1):
            current = hooks.setdefault(value, {})
        elif current is not None and value:
            current[key] = value
    return hooks


class ManifestTests(unittest.TestCase):
    def test_local_config_matches_published_hooks(self) -> None:
        published = hooks_in(MANIFEST)
        local = hooks_in(LOCAL_CONFIG)
        local.pop("repo", None)
        self.assertEqual(set(published), {"ops-gitleaks", "ops-ruff-check", "ops-ruff-format", "ops-zizmor"})
        self.assertEqual(set(local), set(published))
        for hook_id, spec in published.items():
            spec = {k: v for k, v in spec.items() if k != "description"}
            self.assertEqual(local[hook_id], spec, hook_id)

    def test_every_entry_runs_the_hook_script(self) -> None:
        for hook_id, spec in hooks_in(MANIFEST).items():
            self.assertTrue(spec["entry"].startswith("scripts/precommit_hook.py "), hook_id)
            self.assertEqual(spec["language"], "script", hook_id)
            tool = spec["entry"].split()[1]
            self.assertIn(tool, (*hook.PYTHON_TOOLS, "gitleaks"), hook_id)

    def test_example_uses_published_ids_and_a_full_release_tag(self) -> None:
        text = EXAMPLE.read_text()
        ids = set(re.findall(r"-\s+id:\s*(\S+)", text))
        self.assertTrue(ids)
        self.assertLessEqual(ids, set(hooks_in(MANIFEST)))
        self.assertRegex(text, r"(?m)^\s+rev: v\d+\.\d+\.\d+$")

    @unittest.skipIf(os.name == "nt", "POSIX file modes")
    def test_script_is_executable(self) -> None:
        self.assertTrue(os.access(ROOT / "scripts" / "precommit_hook.py", os.X_OK))

    def test_gitleaks_pin_matches_secret_scan(self) -> None:
        text = SECRET_SCAN.read_text()
        version = re.search(r'gitleaks-version:.*?default: "([^"]+)"', text, re.S)
        sha = re.search(r'gitleaks-sha256:.*?default: "([0-9a-f]{64})"', text, re.S)
        assert version and sha
        self.assertEqual(hook.GITLEAKS_VERSION, version.group(1))
        self.assertEqual(hook.GITLEAKS_SHA256["linux_x64"], sha.group(1))
        for key, digest in hook.GITLEAKS_SHA256.items():
            self.assertRegex(digest, r"^[0-9a-f]{64}$", key)


class PlatformTests(unittest.TestCase):
    def test_platform_keys(self) -> None:
        self.assertEqual(hook.platform_key("Linux", "x86_64"), "linux_x64")
        self.assertEqual(hook.platform_key("Linux", "aarch64"), "linux_arm64")
        self.assertEqual(hook.platform_key("Darwin", "arm64"), "darwin_arm64")
        self.assertEqual(hook.platform_key("Windows", "AMD64"), "windows_x64")

    def test_unsupported_platform_says_how_to_skip(self) -> None:
        with self.assertRaises(hook.HookError) as ctx:
            hook.platform_key("Linux", "armv7l")
        self.assertIn("SKIP=ops-gitleaks", str(ctx.exception))
        with self.assertRaises(hook.HookError):
            hook.platform_key("FreeBSD", "x86_64")

    def test_asset_names(self) -> None:
        v = hook.GITLEAKS_VERSION
        self.assertEqual(hook.gitleaks_asset("linux_x64"), f"gitleaks_{v}_linux_x64.tar.gz")
        self.assertEqual(hook.gitleaks_asset("windows_arm64"), f"gitleaks_{v}_windows_arm64.zip")

    def test_cache_dir_override(self) -> None:
        with mock.patch.dict(os.environ, {"OPS_HOOKS_CACHE": "/x/y"}):
            self.assertEqual(hook.cache_dir(), Path("/x/y"))


class InstallTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))

    def test_checksum_mismatch_fails(self) -> None:
        f = self.tmp / "a.tar.gz"
        f.write_bytes(b"tampered")
        with self.assertRaises(hook.HookError):
            hook.verify_sha256(f, "0" * 64)
        hook.verify_sha256(f, hashlib.sha256(b"tampered").hexdigest())

    def test_extracts_binary_from_tar_and_zip(self) -> None:
        tar_path = self.tmp / "gitleaks_x_linux_x64.tar.gz"
        with tarfile.open(tar_path, "w:gz") as tf:
            info = tarfile.TarInfo("gitleaks")
            info.size = 3
            tf.addfile(info, io.BytesIO(b"bin"))
        out = hook.extract_gitleaks(tar_path, self.tmp)
        self.assertEqual(out.read_bytes(), b"bin")

        zip_path = self.tmp / "gitleaks_x_windows_x64.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("gitleaks.exe", b"exe")
        self.assertEqual(hook.extract_gitleaks(zip_path, self.tmp).name, "gitleaks.exe")

    def test_install_keeps_the_copy_that_got_there_first(self) -> None:
        target = self.tmp / "tool"
        target.mkdir()
        (target / "marker").write_text("first")
        hook._install_atomically(target, lambda tmp: (tmp / "marker").write_text("second"))
        self.assertEqual((target / "marker").read_text(), "first")
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["tool"])

    def test_failed_build_leaves_nothing_behind(self) -> None:
        def build(tmp: Path) -> None:
            raise hook.HookError("boom")

        with self.assertRaises(hook.HookError):
            hook._install_atomically(self.tmp / "tool", build)
        self.assertEqual(list(self.tmp.iterdir()), [])


class CommandTests(unittest.TestCase):
    def test_gitleaks_scans_staged_changes_with_caller_args(self) -> None:
        with mock.patch.object(hook, "gitleaks", return_value=Path("/c/gitleaks")):
            cmd = hook.command(["gitleaks", "--config", ".gitleaks.toml"])
        self.assertEqual(cmd[0], str(Path("/c/gitleaks")))
        self.assertEqual(cmd[1:4], ["git", "--pre-commit", "--staged"])
        self.assertIn("--redact", cmd)
        self.assertEqual(cmd[-2:], ["--config", ".gitleaks.toml"])

    def test_python_tool_gets_args_and_files(self) -> None:
        with mock.patch.object(hook, "python_tool", return_value=Path("/v/bin/ruff")):
            cmd = hook.command(["ruff", "check", "--force-exclude", "a.py"])
        self.assertEqual(cmd, [str(Path("/v/bin/ruff")), "check", "--force-exclude", "a.py"])

    def test_bad_usage_exits_2(self) -> None:
        with mock.patch("sys.stderr", new=io.StringIO()) as err:
            self.assertEqual(hook.main([]), 2)
            self.assertEqual(hook.main(["eslint"]), 2)
        self.assertIn("unknown tool", err.getvalue())


if __name__ == "__main__":
    unittest.main()
