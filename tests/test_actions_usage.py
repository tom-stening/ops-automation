from __future__ import annotations

import contextlib
import datetime
import io
import json
import tempfile
import unittest
from pathlib import Path

from tests.helpers import load_script

u = load_script("actions_usage")


class CronTests(unittest.TestCase):
    def test_fields(self):
        self.assertEqual(u.parse_field("*/15", 0), {0, 15, 30, 45})
        self.assertEqual(u.parse_field("1-5", 4), {1, 2, 3, 4, 5})
        self.assertEqual(u.parse_field("mon,fri", 4), {1, 5})
        self.assertEqual(u.parse_field("sun", 4), {0})
        self.assertEqual(u.parse_field("7", 4), {0})
        self.assertEqual(u.parse_field("5-7", 4), {0, 5, 6})
        self.assertEqual(u.parse_field("jan,jul", 3), {1, 7})
        self.assertEqual(u.parse_field("10/20", 0), {10, 30, 50})
        for bad in ("60", "*/0", "5-2"):
            with self.assertRaises(ValueError):
                u.parse_field(bad, 0)

    def test_runs_per_month(self):
        self.assertAlmostEqual(u.runs_per_month("0 * * * *"), 720)
        self.assertAlmostEqual(u.runs_per_month("*/5 * * * *"), 8640)
        self.assertAlmostEqual(u.runs_per_month("0 20 * * *"), 30)
        self.assertAlmostEqual(u.runs_per_month("0 21 * * 0"), 52 * 30 / 365, places=2)
        self.assertAlmostEqual(u.runs_per_month("0 22 1 * *"), 12 * 30 / 365)
        self.assertAlmostEqual(u.runs_per_month("0 9 1 1,4,7,10 *"), 4 * 30 / 365)
        # Both day fields restricted: the 1st OR any Monday (2025 has 52 Mondays, 2 of them on the 1st).
        self.assertAlmostEqual(u.runs_per_month("0 0 1 * 1"), (12 + 52 - 2) * 30 / 365)
        with self.assertRaises(ValueError):
            u.runs_per_month("0 * * *")

    def test_schedules_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wf = root / ".github" / "workflows"
            wf.mkdir(parents=True)
            (wf / "a.yml").write_text(
                "on:\n  schedule:\n    - cron: \"0 * * * *\"   # hourly\n    - cron: '0 3 * * 1'\n",
                encoding="utf-8",
            )
            (wf / "b.yml").write_text("on:\n  schedule:\n    - cron: not a cron\n", encoding="utf-8")
            found = u.find_schedules(root, [".github/workflows", "examples"])
            self.assertEqual(
                [(s.file, s.line, s.cron) for s in found][:2],
                [(".github/workflows/a.yml", 3, "0 * * * *"), (".github/workflows/a.yml", 4, "0 3 * * 1")],
            )
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                rc = u.cmd_schedules(root, [".github/workflows"], 1.0, 1.0)
            self.assertEqual(rc, 1)
            self.assertIn("more than daily", out.getvalue())
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(u.cmd_schedules(root, [".github/workflows"], 24.0, 1.0), 0)

    def test_this_repo_has_no_frequent_schedules(self):
        root = Path(__file__).resolve().parent.parent
        frequent = [s for s in u.find_schedules(root, [".github/workflows", "examples"]) if s.per_day > 1]
        self.assertEqual(frequent, [])


SAMPLE = {
    "usageItems": [
        {
            "product": "actions",
            "sku": "Actions Linux",
            "unitType": "Minutes",
            "quantity": 1200,
            "grossAmount": 9.6,
            "netAmount": 1.6,
            "repositoryName": "RuleSet",
        },
        {
            "product": "actions",
            "sku": "Actions Linux",
            "unitType": "Minutes",
            "quantity": 300,
            "grossAmount": 2.4,
            "netAmount": 0,
            "repositoryName": "RuleSet",
        },
        {
            "product": "actions",
            "sku": "Actions storage",
            "unitType": "GigabyteHours",
            "quantity": 50,
            "grossAmount": 0.1,
            "netAmount": 0.1,
            "repositoryName": "RuleSet",
        },
        {
            "product": "actions",
            "sku": "Actions Linux",
            "unitType": "Minutes",
            "quantity": 90,
            "grossAmount": 0,
            "netAmount": 0,
            "repositoryName": "ops-automation",
        },
        {"product": "packages", "unitType": "GigabyteHours", "quantity": 5, "repositoryName": "x"},
    ]
}


class BillingTests(unittest.TestCase):
    def test_summarise(self):
        totals = u.summarise_usage(SAMPLE)
        self.assertEqual(set(totals), {"RuleSet", "ops-automation"})
        self.assertEqual(totals["RuleSet"].minutes, 1500)
        self.assertAlmostEqual(totals["RuleSet"].net, 1.6)

    def test_projection(self):
        self.assertEqual(u.projection_factor(2026, 11, datetime.date(2026, 11, 15)), 2.0)
        self.assertEqual(u.projection_factor(2026, 10, datetime.date(2026, 11, 15)), 1.0)

    def test_report_from_input_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "usage.json"
            path.write_text(json.dumps(SAMPLE), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = u.main(["billing", "--input", str(path), "--year", "2026", "--month", "10"])
        self.assertEqual(rc, 0)
        text = out.getvalue()
        self.assertIn("| RuleSet | 1,500 | 12.00 | 1.60 |", text)
        self.assertIn("**1,590**", text)
        self.assertNotIn("At this rate", text)

    def test_empty(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(u.cmd_billing({}, 2026, 10, datetime.date(2026, 11, 1)), 0)
        self.assertIn("No Actions minutes", out.getvalue())


if __name__ == "__main__":
    unittest.main()
