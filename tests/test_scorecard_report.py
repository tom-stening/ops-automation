from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from tests.helpers import load_script

m = load_script("scorecard_report")


def check(name: str, score: int, reason: str = "", url: str = "") -> dict:
    c = {"name": name, "score": score, "reason": reason, "details": None}
    if url:
        c["documentation"] = {"short": "", "url": url}
    return c


SAMPLE = {
    "date": "2026-12-01T00:00:00Z",
    "repo": {"name": "github.com/example/repo", "commit": "0123456789abcdef0123"},
    "scorecard": {"version": "v5"},
    "score": 6.4,
    "checks": [
        check("Pinned-Dependencies", 3, "dependency not pinned by hash", "https://example.org/pinned"),
        check("Code-Review", 0, "found 0/10 approved changesets", "https://example.org/review"),
        check("Binary-Artifacts", 10, "no binaries found"),
        check("Branch-Protection", -1, "internal error: token lacks admin"),
        check("Token-Permissions", 3, "detected top level write | permissions"),
        check("Signed-Releases", -1, "no releases found"),
    ],
}


class RenderTests(unittest.TestCase):
    def test_lowest_first_with_ties_by_name(self) -> None:
        body = m.render(SAMPLE, lowest=3)
        rows = [line for line in body.splitlines() if line.startswith("| ") and "---" not in line][1:]
        names = [r.split("|")[1].strip() for r in rows]
        self.assertEqual(names, ["Code-Review", "Pinned-Dependencies", "Token-Permissions"])

    def test_lowest_limits_rows_and_skips_perfect_checks(self) -> None:
        body = m.render(SAMPLE, lowest=10)
        self.assertNotIn("Binary-Artifacts |", body)
        self.assertIn("[docs](https://example.org/review)", body)

    def test_unscored_checks_listed_separately(self) -> None:
        body = m.render(SAMPLE)
        self.assertIn("Not scored (2): Branch-Protection, Signed-Releases.", body)
        self.assertNotIn("| Branch-Protection |", body)

    def test_pipe_in_reason_is_escaped(self) -> None:
        self.assertIn("write \\| permissions", m.render(SAMPLE))

    def test_header_has_score_repo_and_short_commit(self) -> None:
        body = m.render(SAMPLE)
        self.assertIn("**6.4 / 10** for `github.com/example/repo` at `0123456789ab`", body)

    def test_all_perfect(self) -> None:
        data = {"score": 10, "checks": [check("A", 10), check("B", 10)]}
        self.assertIn("Every scored check is 10 / 10.", m.render(data))

    def test_non_https_doc_link_dropped(self) -> None:
        data = {"score": 1, "checks": [check("A", 1, url="javascript:alert(1)")]}
        self.assertNotIn("javascript", m.render(data))


class ReportTests(unittest.TestCase):
    def test_below_target(self) -> None:
        r = m.report(SAMPLE, min_score=7)
        self.assertTrue(r["below"])
        self.assertEqual(r["score"], 6.4)
        self.assertEqual(r["title"], m.ISSUE_TITLE)
        self.assertIn("below the target of 7", r["body"])

    def test_at_or_above_target(self) -> None:
        r = m.report(SAMPLE, min_score=6.4)
        self.assertFalse(r["below"])
        self.assertIn("at or above the target", r["body"])

    def test_zero_target_never_below(self) -> None:
        self.assertFalse(m.report(SAMPLE, min_score=0)["below"])

    def test_unscored_repo_never_below(self) -> None:
        data = {"score": -1, "checks": []}
        r = m.report(data, min_score=9)
        self.assertFalse(r["below"])
        self.assertIsNone(r["score"])
        self.assertIn("**not scored**", r["body"])


class MainTests(unittest.TestCase):
    def run_main(self, args: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = m.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.json"
            path.write_text(json.dumps(SAMPLE), encoding="utf-8")
            code, out, _ = self.run_main([str(path), "--min-score", "8", "--json"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["below"])

    def test_missing_file(self) -> None:
        code, _, err = self.run_main(["/nonexistent/scorecard.json"])
        self.assertEqual(code, 2)
        self.assertIn("not found", err)

    def test_not_a_scorecard_result(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.json"
            path.write_text('{"hello": 1}', encoding="utf-8")
            code, _, err = self.run_main([str(path)])
        self.assertEqual(code, 2)
        self.assertIn("not a Scorecard JSON result", err)


if __name__ == "__main__":
    unittest.main()
