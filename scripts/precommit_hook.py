#!/usr/bin/env python3
"""Run the shared CI checks as pre-commit hooks, with the same tool versions.

``.pre-commit-hooks.yaml`` points each hook here, so a calling repo runs on the
laptop the checks the shared workflows run in Actions: a lint error or a
committed secret is caught before the push, without spending CI minutes, and a
secret never reaches GitHub (where it would need rotating even if CI blocked
the merge).

Usage (pre-commit adds the file names)::

    scripts/precommit_hook.py ruff check --force-exclude FILE...
    scripts/precommit_hook.py zizmor --offline FILE...
    scripts/precommit_hook.py gitleaks          # scans the staged changes

Tools are installed once into a cache folder and reused:

- ruff and zizmor come from ``requirements/ci-tools.txt`` with
  ``pip install --require-hashes --no-deps --only-binary=:all:``, the
  hash-locked file this repo's CI installs from. A new lock file gets a new
  virtualenv.
- gitleaks is the release ``secret-scan.yml`` uses, and each platform's
  download is checked against the sha256 from that release's checksums file.

The cache is ``$OPS_HOOKS_CACHE`` if set, otherwise ``ops-automation-hooks``
under ``$XDG_CACHE_HOME`` (``~/.cache``), or ``%LOCALAPPDATA%`` on Windows.
Concurrent installs (pre-commit runs hooks in parallel) build in a temporary
folder and rename it into place, so they never see a half-installed tool.

Standard library only; Python 3.11+.
"""

from __future__ import annotations

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import venv
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK_FILE = ROOT / "requirements" / "ci-tools.txt"
PYTHON_TOOLS = ("ruff", "zizmor")

# Keep in step with the gitleaks-version and gitleaks-sha256 defaults in
# .github/workflows/secret-scan.yml (a test checks the linux_x64 entry).
# Hashes from gitleaks_<version>_checksums.txt on the release page.
GITLEAKS_VERSION = "8.30.1"
GITLEAKS_SHA256 = {
    "darwin_arm64": "b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5",
    "darwin_x64": "dfe101a4db2255fc85120ac7f3d25e4342c3c20cf749f2c20a18081af1952709",
    "linux_arm64": "e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080",
    "linux_x64": "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb",
    "windows_arm64": "b95f5e4f5c425cedca7ee203d9afd29597e692c4924a12ed42f970537c72cc0f",
    "windows_x64": "d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e",
}
GITLEAKS_URL = "https://github.com/gitleaks/gitleaks/releases/download/v{version}/{asset}"
GITLEAKS_ARGS = ["git", "--pre-commit", "--staged", "--redact", "--no-banner", "--verbose"]

_ARCH = {"x86_64": "x64", "amd64": "x64", "arm64": "arm64", "aarch64": "arm64"}


class HookError(Exception):
    """A setup problem to report in one line, without a traceback."""


def cache_dir() -> Path:
    if os.environ.get("OPS_HOOKS_CACHE"):
        return Path(os.environ["OPS_HOOKS_CACHE"])
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        base = Path(os.environ["LOCALAPPDATA"])
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "ops-automation-hooks"


def platform_key(system: str | None = None, machine: str | None = None) -> str:
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    arch = _ARCH.get(machine)
    key = f"{system}_{arch}"
    if arch is None or key not in GITLEAKS_SHA256:
        raise HookError(
            f"no checksum-verified gitleaks build for {system}/{machine}; "
            "skip this hook with SKIP=ops-gitleaks and rely on secret-scan.yml in CI"
        )
    return key


def gitleaks_asset(key: str) -> str:
    ext = "zip" if key.startswith("windows") else "tar.gz"
    return f"gitleaks_{GITLEAKS_VERSION}_{key}.{ext}"


def _install_atomically(target: Path, build) -> None:
    """Run ``build(tmp)`` in a temporary folder, then rename it to ``target``.

    If another process got there first, its copy is kept and ours discarded.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=target.name + ".", dir=target.parent))
    try:
        build(tmp)
        try:
            tmp.rename(target)
        except OSError:
            if not target.is_dir():
                raise
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)


def _venv_bin(env: Path, tool: str) -> Path:
    if os.name == "nt":
        return env / "Scripts" / f"{tool}.exe"
    return env / "bin" / tool


def python_tool(tool: str) -> Path:
    lock = LOCK_FILE.read_bytes()
    tag = hashlib.sha256(lock).hexdigest()[:16]
    py = f"py{sys.version_info.major}{sys.version_info.minor}"
    env = cache_dir() / f"ci-tools-{py}-{tag}"
    if not _venv_bin(env, tool).exists():
        print(f"ops-automation hooks: installing {', '.join(PYTHON_TOOLS)} into {env}", file=sys.stderr)

        def build(tmp: Path) -> None:
            venv.EnvBuilder(with_pip=True).create(tmp)
            pip = [str(_venv_bin(tmp, "python")), "-m", "pip", "install", "--quiet"]
            pip += ["--disable-pip-version-check", "--require-hashes", "--no-deps"]
            pip += ["--only-binary=:all:", "-r", str(LOCK_FILE)]
            if subprocess.run(pip, check=False).returncode != 0:
                raise HookError(f"installing from {LOCK_FILE.name} failed (see pip's output above)")

        _install_atomically(env, build)
    return _venv_bin(env, tool)


def verify_sha256(path: Path, expected: str) -> None:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != expected:
        raise HookError(f"checksum mismatch for {path.name}: got {digest}, expected {expected}")


def extract_gitleaks(archive: Path, dest: Path) -> Path:
    name = "gitleaks.exe" if archive.name.endswith(".zip") else "gitleaks"
    out = dest / name
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as zf:
            data = zf.read(name)
    else:
        with tarfile.open(archive) as tf:
            member = tf.extractfile(name)
            if member is None:
                raise HookError(f"{name} missing from {archive.name}")
            data = member.read()
    out.write_bytes(data)
    out.chmod(0o755)
    return out


def gitleaks() -> Path:
    key = platform_key()
    folder = cache_dir() / f"gitleaks-{GITLEAKS_VERSION}-{key}"
    exe = folder / ("gitleaks.exe" if key.startswith("windows") else "gitleaks")
    if not exe.exists():
        asset = gitleaks_asset(key)
        url = GITLEAKS_URL.format(version=GITLEAKS_VERSION, asset=asset)
        print(f"ops-automation hooks: downloading {asset}", file=sys.stderr)

        def build(tmp: Path) -> None:
            archive = tmp / asset
            with urllib.request.urlopen(url, timeout=60) as resp, archive.open("wb") as fh:  # noqa: S310
                shutil.copyfileobj(resp, fh)
            verify_sha256(archive, GITLEAKS_SHA256[key])
            extract_gitleaks(archive, tmp)
            archive.unlink()

        _install_atomically(folder, build)
    return exe


def command(argv: list[str]) -> list[str]:
    if not argv:
        raise HookError("usage: precommit_hook.py {ruff,zizmor,gitleaks} [ARGS...]")
    tool, rest = argv[0], argv[1:]
    if tool in PYTHON_TOOLS:
        return [str(python_tool(tool)), *rest]
    if tool == "gitleaks":
        # Scans the staged changes, so the hook passes no file names; any
        # args (such as --config) come from the caller's hook config.
        return [str(gitleaks()), *GITLEAKS_ARGS, *rest]
    raise HookError(f"unknown tool {tool!r}; expected one of: ruff, zizmor, gitleaks")


def main(argv: list[str] | None = None) -> int:
    try:
        cmd = command(sys.argv[1:] if argv is None else argv)
    except HookError as exc:
        print(f"ops-automation hooks: {exc}", file=sys.stderr)
        return 2
    return subprocess.run(cmd, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
