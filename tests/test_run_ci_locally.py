from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "run_ci_locally.sh"
CI = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml"


@unittest.skipUnless(shutil.which("bash"), "needs bash")
class RunCiLocallyTests(unittest.TestCase):
    def run_script(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = {"PATH": "/usr/bin:/bin", "HOME": os.environ.get("HOME", "/tmp")}
        return subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, env=env)

    def test_dry_run_defaults(self) -> None:
        out = self.run_script("--dry-run")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(
            out.stdout.splitlines(),
            [
                "act pull_request -W .github/workflows/ci.yml -j lint",
                "act pull_request -W .github/workflows/ci.yml -j test",
            ],
        )

    def test_unknown_job_rejected(self) -> None:
        out = self.run_script("--dry-run", "deploy")
        self.assertEqual(out.returncode, 2)
        self.assertIn("unknown job: deploy", out.stderr)

    def test_every_listed_job_exists_in_ci(self) -> None:
        text = SCRIPT.read_text()
        listed = text.split("ALL_JOBS=(", 1)[1].split(")", 1)[0].split()
        ci = CI.read_text()
        for job in listed:
            self.assertIn(f"\n  {job}:\n", ci, job)

    def test_token_never_on_command_line(self) -> None:
        env = {"PATH": "/usr/bin:/bin", "GITHUB_TOKEN": "not-a-real-value"}
        out = subprocess.run(["bash", str(SCRIPT), "--dry-run"], capture_output=True, text=True, env=env)
        self.assertIn("-s GITHUB_TOKEN -j lint", out.stdout)
        self.assertNotIn("not-a-real-value", out.stdout)


if __name__ == "__main__":
    unittest.main()
