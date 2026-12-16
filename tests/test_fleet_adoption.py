from __future__ import annotations

import base64
import contextlib
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from tests.helpers import load_script

m = load_script("fleet_adoption")

SRC = "tom-stening/ops-automation"
SHARED = {"triage-emails.yml": True, "secret-scan.yml": False, "maintenance-reminder.yml": True}
SHA = "0123456789abcdef0123456789abcdef01234567"

CALLER = f"""\
name: Ops
on: [push]
jobs:
  triage:
    uses: {SRC}/.github/workflows/triage-emails.yml@v1
    with:
      ops-ref: v1
  monthly:
    # uses: {SRC}/.github/workflows/old.yml@main
    uses: "{SRC}/.github/workflows/maintenance-reminder.yml@v1"
    with:
      cadence: monthly
  scan:
    uses: {SRC}/.github/workflows/secret-scan.yml@{SHA}
  other:
    uses: someone/else/.github/workflows/triage-emails.yml@main
"""

LOCAL_COPY = """\
name: Secret scan
on: [push]
jobs:
  scan:
    runs-on: ubuntu-latest
    steps:
      - run: gitleaks detect
"""


def b64(text: str) -> dict:
    return {"encoding": "base64", "content": base64.b64encode(text.encode()).decode()}


class FakeApi(m.Api):
    def __init__(self, routes: dict[str, object]) -> None:
        super().__init__("https://api.example.test", "")
        self.routes = routes

    def request(self, method: str, url: str) -> tuple[object, str]:
        path = url.removeprefix(self.base)
        if path not in self.routes:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)  # type: ignore[arg-type]
        value = self.routes[path]
        if isinstance(value, Exception):
            raise value
        return value, ""


def repo_routes(repo: str, files: dict[str, str]) -> dict[str, object]:
    listing = [{"name": n, "path": f".github/workflows/{n}", "type": "file"} for n in files]
    listing.append({"name": "templates", "path": ".github/workflows/templates", "type": "dir"})
    routes: dict[str, object] = {f"/repos/{repo}/contents/.github/workflows": listing}
    for n, text in files.items():
        routes[f"/repos/{repo}/contents/.github/workflows/{n}"] = b64(text)
    return routes


class ParseTests(unittest.TestCase):
    def test_calls_refs_and_mismatch(self) -> None:
        calls = {c.job: c for c in m.parse_calls(CALLER, "ops.yml", SRC, SHARED)}
        self.assertEqual(sorted(calls), ["monthly", "scan", "triage"])  # comment and other owner ignored
        self.assertEqual((calls["triage"].ref_kind, calls["triage"].mismatch), ("tag", False))
        # maintenance-reminder takes ops-ref, left at its default main while pinned to v1
        self.assertTrue(calls["monthly"].mismatch)
        # secret-scan has no ops-ref input, so a SHA pin alone is fine
        self.assertEqual((calls["scan"].ref_kind, calls["scan"].mismatch), ("sha", False))

    def test_ref_kinds(self) -> None:
        self.assertEqual(
            [m.ref_kind(r) for r in ("main", "v1", "v1.2.3", SHA, "release-x")],
            ["main", "tag", "tag", "sha", "branch"],
        )

    def test_main_ref_with_default_ops_ref_matches(self) -> None:
        text = f"jobs:\n  t:\n    uses: {SRC}/.github/workflows/triage-emails.yml@main\n"
        (call,) = m.parse_calls(text, "ops.yml", SRC, SHARED)
        self.assertFalse(call.mismatch)

    def test_shared_catalogue_reads_ops_ref_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "a.yml").write_text(
                "on:\n  workflow_call:\n    inputs:\n      ops-ref:\n        type: string\n"
            )
            (d / "b.yml").write_text("on:\n  workflow_call:\n    inputs:\n      x:\n        type: string\n")
            (d / "ci.yml").write_text("on: [push]\n")
            self.assertEqual(m.shared_workflows(d), {"a.yml": True, "b.yml": False})

    def test_this_repo_catalogue(self) -> None:
        shared = m.shared_workflows()
        self.assertTrue(shared["triage-emails.yml"])
        self.assertFalse(shared["secret-scan.yml"])
        self.assertNotIn("ci.yml", shared)


class RepoTests(unittest.TestCase):
    def test_check_repo_finds_calls_and_copies(self) -> None:
        api = FakeApi(repo_routes("u/app", {"ops.yml": CALLER, "secret-scan.yml": LOCAL_COPY, "x.txt": ""}))
        r = m.check_repo(api, "u/app", SRC, SHARED)
        self.assertEqual(r.error, "")
        self.assertEqual(len(r.calls), 3)
        self.assertEqual(r.copies, ["secret-scan.yml"])
        self.assertEqual(m.problems(r), 2)

    def test_repo_without_workflows(self) -> None:
        r = m.check_repo(FakeApi({}), "u/empty", SRC, SHARED)
        self.assertEqual((r.calls, r.copies, r.error), ([], [], ""))

    def test_api_error_recorded(self) -> None:
        err = urllib.error.HTTPError("x", 403, "Forbidden", {}, None)  # type: ignore[arg-type]
        r = m.check_repo(FakeApi({"/repos/u/x/contents/.github/workflows": err}), "u/x", SRC, SHARED)
        self.assertEqual(r.error, "HTTP 403 Forbidden")


class MainTests(unittest.TestCase):
    def run_main(self, routes: dict[str, object], *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with (
            mock.patch.object(m, "Api", return_value=FakeApi(routes)),
            mock.patch.object(m, "find_token", return_value=""),
            mock.patch.object(m, "shared_workflows", return_value=SHARED),
            contextlib.redirect_stdout(out),
        ):
            code = m.main(list(args))
        return code, out.getvalue()

    def routes(self) -> dict[str, object]:
        routes: dict[str, object] = {
            "/users/u/repos?per_page=100&type=owner": [
                {"full_name": "u/app", "owner": {"login": "u"}},
                {"full_name": "u/plain", "owner": {"login": "u"}},
                {"full_name": "u/old", "owner": {"login": "u"}, "archived": True},
                {"full_name": "u/forked", "owner": {"login": "u"}, "fork": True},
                {"full_name": SRC, "owner": {"login": "tom-stening"}},
            ]
        }
        routes |= repo_routes("u/app", {"ops.yml": CALLER, "secret-scan.yml": LOCAL_COPY})
        routes |= repo_routes("u/plain", {"ci.yml": "on: [push]\n"})
        return routes

    def test_text_report(self) -> None:
        code, out = self.run_main(self.routes(), "--owner", "u")
        self.assertEqual(code, 0)
        self.assertIn(f"u/app: maintenance-reminder.yml@v1, secret-scan.yml@{SHA}, triage-emails.yml@v1", out)
        self.assertIn("MISMATCH ops.yml job monthly: ops-ref main but @v1", out)
        self.assertIn("COPY     secret-scan.yml", out)
        self.assertIn("u/plain: no shared workflows", out)
        self.assertIn("1 of 2 repos use the shared workflows; 2 problems.", out)
        for skipped in ("u/old", "u/forked", SRC):
            self.assertNotIn(skipped + ":", out)

    def test_strict_and_markdown(self) -> None:
        code, md = self.run_main(self.routes(), "--owner", "u", "--strict", "--format", "markdown")
        self.assertEqual(code, 1)
        self.assertIn("1 of 2 repos call at least one shared workflow.", md)
        self.assertIn("own copy of `secret-scan.yml`", md)
        self.assertIn("| `triage-emails.yml` | 1 |", md)

    def test_json(self) -> None:
        _, js = self.run_main(self.routes(), "--repo", "u/app", "--format", "json")
        (data,) = json.loads(js)
        self.assertEqual(data["copies"], ["secret-scan.yml"])

    def test_api_error_exit_code(self) -> None:
        code, out = self.run_main({}, "--repo", "u/missing-perms")
        self.assertEqual(code, 0)  # 404 on the workflows folder means no workflows
        routes = {"/repos/u/x/contents/.github/workflows": urllib.error.URLError("down")}
        code, out = self.run_main(routes, "--repo", "u/x")
        self.assertEqual(code, 2)
        self.assertIn("ERROR", out)


if __name__ == "__main__":
    unittest.main()
