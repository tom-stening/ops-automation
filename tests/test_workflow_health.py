from __future__ import annotations

import base64
import contextlib
import datetime
import io
import json
import unittest
import urllib.error
from unittest import mock

from tests.helpers import load_script

m = load_script("workflow_health")

NOW = datetime.datetime(2026, 12, 1, tzinfo=datetime.UTC)

SCHEDULED = """\
name: Ops
on:
  schedule:
    - cron: "0 21 * * 0"
  workflow_dispatch:
jobs:
  audit:
    runs-on: ubuntu-latest
"""

UNSCHEDULED = """\
name: CI
on:
  push:
  # schedule:
  #   - cron: "0 0 * * *"
  workflow_call:
    inputs:
      note:
        description: "runs on schedule: never"
jobs:
  schedule:
    runs-on: ubuntu-latest
"""


def days_ago(n: int) -> str:
    return (NOW - datetime.timedelta(days=n)).strftime("%Y-%m-%dT%H:%M:%SZ")


def repo_meta(name: str, pushed_days: int, private: bool = False, **extra: object) -> dict:
    return {
        "full_name": name,
        "owner": {"login": name.split("/")[0]},
        "private": private,
        "archived": False,
        "fork": False,
        "default_branch": "main",
        "pushed_at": days_ago(pushed_days),
        **extra,
    }


class FakeApi(m.Api):
    """Serves canned responses by path and records PUTs."""

    def __init__(self, routes: dict[str, object], token: str = "t") -> None:  # noqa: S107
        super().__init__("https://api.example.test", token)
        self.routes = routes
        self.puts: list[str] = []

    def request(self, method: str, url: str) -> tuple[object, str]:
        path = url.removeprefix(self.base)
        if method == "PUT":
            self.puts.append(path)
            return None, ""
        if "/actions/runs?" in path and path not in self.routes:
            return {"workflow_runs": []}, ""
        if path not in self.routes:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)  # type: ignore[arg-type]
        return self.routes[path], ""


def contents(text: str) -> dict:
    return {"encoding": "base64", "content": base64.b64encode(text.encode()).decode()}


def workflows(*items: tuple[int, str, str]) -> dict:
    return {
        "total_count": len(items),
        "workflows": [{"id": i, "name": p.rsplit("/", 1)[-1], "path": p, "state": s} for i, p, s in items],
    }


class ScheduleDetectionTests(unittest.TestCase):
    def test_block_schedule(self) -> None:
        self.assertTrue(m.has_schedule(SCHEDULED))

    def test_ignores_comments_jobs_and_descriptions(self) -> None:
        self.assertFalse(m.has_schedule(UNSCHEDULED))

    def test_flow_and_quoted_on(self) -> None:
        self.assertTrue(m.has_schedule("on: {schedule: [{cron: '0 0 * * *'}], push: {}}\n"))
        self.assertTrue(m.has_schedule('"on":\n  schedule:\n    - cron: "1 1 * * *"\n'))
        self.assertFalse(m.has_schedule("on: [push, pull_request]\n"))


class CheckRepoTests(unittest.TestCase):
    def test_disabled_workflow_reported_and_reenabled(self) -> None:
        api = FakeApi(
            {
                "/repos/u/quiet/actions/workflows?per_page=100": workflows(
                    (7, ".github/workflows/ops.yml", "disabled_inactivity"),
                    (8, ".github/workflows/ci.yml", "active"),
                )
            }
        )
        meta = repo_meta("u/quiet", pushed_days=10)
        h = m.check_repo(api, meta, NOW, 45, enable=False)
        self.assertEqual([w.id for w in h.disabled], [7])
        self.assertFalse(h.disabled[0].reenabled)
        self.assertEqual(api.puts, [])

        h = m.check_repo(api, meta, NOW, 45, enable=True)
        self.assertTrue(h.disabled[0].reenabled)
        self.assertEqual(api.puts, ["/repos/u/quiet/actions/workflows/7/enable"])

    def test_stale_public_repo_flags_only_scheduled_workflows(self) -> None:
        api = FakeApi(
            {
                "/repos/u/old/actions/workflows?per_page=100": workflows(
                    (1, ".github/workflows/ops.yml", "active"),
                    (2, ".github/workflows/ci.yml", "active"),
                    (3, "dynamic/github-code-scanning/codeql", "active"),
                    (4, ".github/workflows/manual.yml", "disabled_manually"),
                ),
                "/repos/u/old/contents/.github/workflows/ops.yml?ref=main": contents(SCHEDULED),
                "/repos/u/old/contents/.github/workflows/ci.yml?ref=main": contents(UNSCHEDULED),
            }
        )
        h = m.check_repo(api, repo_meta("u/old", pushed_days=50), NOW, 45, enable=False)
        self.assertEqual([w.path for w in h.at_risk], [".github/workflows/ops.yml"])
        self.assertEqual(h.days_left, 10)
        self.assertEqual(h.disabled, [])

    def test_private_and_recent_repos_not_at_risk(self) -> None:
        routes = {
            "/repos/u/p/actions/workflows?per_page=100": workflows(
                (1, ".github/workflows/ops.yml", "active")
            ),
            "/repos/u/r/actions/workflows?per_page=100": workflows(
                (1, ".github/workflows/ops.yml", "active")
            ),
        }
        api = FakeApi(routes)  # no contents routes: reading a file would raise a 404 error
        self.assertEqual(m.check_repo(api, repo_meta("u/p", 90, private=True), NOW, 45, False).at_risk, [])
        h = m.check_repo(api, repo_meta("u/r", 5), NOW, 45, False)
        self.assertEqual((h.at_risk, h.error), ([], ""))

    def test_archived_repo_skipped(self) -> None:
        api = FakeApi({})
        h = m.check_repo(api, repo_meta("u/a", 200, archived=True), NOW, 45, False)
        self.assertEqual((h.disabled, h.at_risk, h.error), ([], [], ""))

    def test_api_error_recorded_not_raised(self) -> None:
        h = m.check_repo(FakeApi({}), repo_meta("u/gone", 1), NOW, 45, False)
        self.assertEqual(h.error, "HTTP 404 Not Found")


RUNS = "/repos/u/app/actions/runs?branch=main&status=completed&per_page=100"


def run(workflow_id: int, conclusion: str, days: int, event: str = "push") -> dict:
    return {
        "workflow_id": workflow_id,
        "conclusion": conclusion,
        "created_at": days_ago(days),
        "event": event,
        "html_url": f"https://example.test/{workflow_id}/{days}",
    }


class FailingTests(unittest.TestCase):
    def check(self, *runs: dict, state: str = "active") -> list[tuple[str, str, str]]:
        api = FakeApi(
            {
                "/repos/u/app/actions/workflows?per_page=100": workflows(
                    (1, ".github/workflows/ci.yml", state), (2, ".github/workflows/lint.yml", "active")
                ),
                RUNS: {"workflow_runs": list(runs)},
            }
        )
        health = m.check_repo(api, repo_meta("u/app", 1), NOW, 45, enable=False)
        self.assertEqual(health.error, "")
        return [(w.path.rsplit("/", 1)[-1], w.failing_since, w.run_url) for w in health.failing]

    def test_reports_start_of_the_current_failures_and_latest_run(self) -> None:
        found = self.check(
            run(1, "failure", 2),
            run(2, "success", 2),
            run(1, "timed_out", 5),
            run(1, "success", 7),
            run(1, "failure", 9),
        )
        self.assertEqual(found, [("ci.yml", days_ago(5), "https://example.test/1/2")])

    def test_fixed_workflow_is_not_failing(self) -> None:
        self.assertEqual(self.check(run(1, "success", 1), run(1, "failure", 2)), [])

    def test_cancelled_runs_are_passed_over(self) -> None:
        self.assertEqual(self.check(run(1, "cancelled", 1), run(1, "success", 2)), [])
        self.assertEqual(len(self.check(run(1, "cancelled", 1), run(1, "failure", 2))), 1)

    def test_rare_workflow_pushed_off_the_first_page_is_looked_up(self) -> None:
        runs_path = "/repos/u/app/actions/runs?branch=main&status=completed&per_page=100"
        weekly_path = runs_path.replace("/actions/runs", "/actions/workflows/2/runs")
        routes: dict[str, object] = {
            "/repos/u/app/actions/workflows?per_page=100": workflows(
                (1, ".github/workflows/ci.yml", "active"), (2, ".github/workflows/weekly.yml", "active")
            ),
            runs_path: {"workflow_runs": [run(1, "success", 1)] * 100},
            weekly_path: {"workflow_runs": [run(2, "failure", 6, event="schedule")]},
        }
        health = m.check_repo(FakeApi(routes), repo_meta("u/app", 1), NOW, 45, enable=False)
        self.assertEqual(health.error, "")
        self.assertEqual(
            [(w.path, w.failing_since) for w in health.failing],
            [(".github/workflows/weekly.yml", days_ago(6))],
        )

    def test_pull_requests_and_disabled_workflows_do_not_count(self) -> None:
        self.assertEqual(self.check(run(1, "failure", 1, event="pull_request")), [])
        self.assertEqual(self.check(run(1, "failure", 1), state="disabled_manually"), [])


class MainTests(unittest.TestCase):
    def run_main(self, routes: dict[str, object], *args: str, token: str = "t") -> tuple[int, str]:  # noqa: S107
        api = FakeApi(routes, token)
        out = io.StringIO()
        with (
            mock.patch.object(m, "Api", return_value=api),
            mock.patch.object(m, "find_token", return_value=token),
            contextlib.redirect_stdout(out),
        ):
            code = m.main(list(args), now=NOW)
        self.api = api
        return code, out.getvalue()

    def routes(self) -> dict[str, object]:
        return {
            "/user/repos?per_page=100&affiliation=owner,organization_member": [
                repo_meta("u/quiet", 70),
                repo_meta("u/old", 50),
                repo_meta("u/fork", 90, fork=True),
                repo_meta("other/x", 1),
            ],
            "/repos/u/quiet/actions/workflows?per_page=100": workflows(
                (7, ".github/workflows/ops.yml", "disabled_inactivity")
            ),
            "/repos/u/old/actions/workflows?per_page=100": workflows(
                (1, ".github/workflows/ops.yml", "active")
            ),
            "/repos/u/old/contents/.github/workflows/ops.yml?ref=main": contents(SCHEDULED),
        }

    def test_disabled_fails_and_text_report(self) -> None:
        code, out = self.run_main(self.routes(), "--owner", "u")
        self.assertEqual(code, 1)
        self.assertIn("DISABLED   u/quiet: .github/workflows/ops.yml", out)
        self.assertIn("AT RISK    u/old: .github/workflows/ops.yml", out)
        self.assertIn("10 days left", out)
        self.assertIn("Checked 2 repos", out)  # fork and other owner left out
        self.assertNotIn("u/fork", out)

    def test_enable_clears_failure(self) -> None:
        code, out = self.run_main(self.routes(), "--owner", "u", "--enable")
        self.assertEqual(code, 0)
        self.assertIn("RE-ENABLED u/quiet", out)
        self.assertEqual(self.api.puts, ["/repos/u/quiet/actions/workflows/7/enable"])

    def test_fail_on_any_and_none(self) -> None:
        self.assertEqual(self.run_main(self.routes(), "--owner", "u", "--enable", "--fail-on", "any")[0], 1)
        self.assertEqual(self.run_main(self.routes(), "--owner", "u", "--fail-on", "none")[0], 0)

    def test_failing_is_a_warning_unless_fail_on_any(self) -> None:
        routes = {
            "/repos/u/app": repo_meta("u/app", 3),
            "/repos/u/app/actions/workflows?per_page=100": workflows(
                (1, ".github/workflows/ci.yml", "active")
            ),
            RUNS: {"workflow_runs": [run(1, "failure", 3)]},
        }
        code, out = self.run_main(routes, "--repo", "u/app")
        self.assertEqual(code, 0)
        self.assertIn("FAILING    u/app: .github/workflows/ci.yml (ci.yml), since 2026-11-28", out)
        self.assertIn("1 failing on the default branch", out)
        code, md = self.run_main(routes, "--repo", "u/app", "--fail-on", "any", "--format", "markdown")
        self.assertEqual(code, 1)
        self.assertIn("[failing](https://example.test/1/3) since 2026-11-28", md)

    def test_enable_needs_token(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code, _ = self.run_main({}, "--repo", "u/x", "--enable", token="")
        self.assertEqual(code, 2)
        self.assertIn("needs a token", err.getvalue())

    def test_markdown_and_json(self) -> None:
        _, md = self.run_main(self.routes(), "--owner", "u", "--format", "markdown")
        self.assertIn("| u/quiet | `.github/workflows/ops.yml` | **disabled** | 70 | – |", md)
        self.assertIn("| u/old | `.github/workflows/ops.yml` | at risk | 50 | 10 |", md)
        _, js = self.run_main(self.routes(), "--owner", "u", "--format", "json")
        data = {r["repo"]: r for r in json.loads(js)}
        self.assertEqual(data["u/old"]["days_left"], 10)
        self.assertEqual(data["u/quiet"]["disabled"][0]["id"], 7)

    def test_clean_markdown(self) -> None:
        routes = {
            "/repos/u/ok": repo_meta("u/ok", 3),
            "/repos/u/ok/actions/workflows?per_page=100": workflows(
                (1, ".github/workflows/ci.yml", "active")
            ),
        }
        code, md = self.run_main(routes, "--repo", "u/ok", "--format", "markdown")
        self.assertEqual(code, 0)
        self.assertIn("No workflow is disabled, at risk or failing.", md)

    def test_pagination_reads_object_lists(self) -> None:
        api = m.Api("https://api.example.test", "")
        pages = {
            "https://api.example.test/w?p=1": (
                {"workflows": [{"id": 1}]},
                '<https://api.example.test/w?p=2>; rel="next"',
            ),
            "https://api.example.test/w?p=2": ({"workflows": [{"id": 2}]}, ""),
        }
        with mock.patch.object(api, "request", side_effect=lambda _meth, url: pages[url]):
            self.assertEqual(
                api.get_all("https://api.example.test/w?p=1", key="workflows"), [{"id": 1}, {"id": 2}]
            )

    def test_refuses_plain_http(self) -> None:
        with self.assertRaises(ValueError):
            m.Api("http://api.example.test", "").request("GET", "/x")


if __name__ == "__main__":
    unittest.main()
