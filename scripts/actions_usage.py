#!/usr/bin/env python3
"""Show where GitHub Actions minutes go, and flag schedules that burn them.

Two reports:

``schedules``
    Reads every ``cron:`` line in a repo's workflow files (``.github/workflows``
    and, by default, ``examples``), works out how often each fires in a 30-day
    month, and flags any that run more than once a day. Offline; no token.

``billing``
    Reads the account's billing usage for a month from the GitHub API and
    lists Actions minutes and cost by repository, with a projection to month
    end for the current month. Public repos use standard runners for free, so
    they usually show no cost.

Usage::

    python scripts/actions_usage.py schedules --repo-root ../RuleSet
    python scripts/actions_usage.py billing --user my-user              # this month
    python scripts/actions_usage.py billing --user my-user --year 2026 --month 11
    python scripts/actions_usage.py billing --input usage.json          # saved API response

``billing`` reads a token from ``GH_TOKEN`` or ``GITHUB_TOKEN``, or from
``gh auth token``. A fine-grained token needs the account permission
"Plan: read" (classic token: ``user``). Exit code is 1 when ``schedules``
finds a schedule more frequent than ``--max-per-day`` (default 1).

Standard library only; Python 3.11+.
"""

from __future__ import annotations

import argparse
import calendar
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

API_URL = "https://api.github.com"
CRON_LINE_RE = re.compile(r"""^\s*-?\s*cron:\s*["']?([^"'#]+?)["']?\s*(?:#.*)?$""")
MONTH_DAYS = 30
YEAR = 2025  # any non-leap year
FIELD_RANGES = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 6)]  # minute hour dom month dow
NAMES = {
    3: {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m},
    4: {d.lower(): (i + 1) % 7 for i, d in enumerate(calendar.day_abbr)},  # mon=1 .. sun=0
}


# --- Cron schedules --------------------------------------------------------


def parse_field(text: str, index: int) -> set[int]:
    """Expand one cron field (``*``, ``*/n``, ``a-b``, ``a-b/n``, ``a,b``, names) to values."""
    low, high = FIELD_RANGES[index]
    values: set[int] = set()
    for part in text.lower().split(","):
        step = 1
        if "/" in part:
            part, step_text = part.split("/", 1)
            step = int(step_text)
            if step < 1:
                raise ValueError(f"bad step in {text!r}")
        if part == "*":
            start, end = low, high
        elif "-" in part:
            a, b = part.split("-", 1)
            start, end = _value(a, index), _value(b, index)
        else:
            start = _value(part, index)
            end = high if step > 1 else start
        if index == 4 and end == 7:  # 7 also means Sunday
            values.add(0)
            if start == 7:
                continue
            end = 6
        if not (low <= start <= high and low <= end <= high and start <= end):
            raise ValueError(f"value out of range in {text!r}")
        values.update(range(start, end + 1, step))
    return values


def _value(text: str, index: int) -> int:
    names = NAMES.get(index, {})
    if text in names:
        return names[text]
    return int(text)


def runs_per_month(expression: str) -> float:
    """Average runs of a 5-field cron expression per 30 days, counted over a whole year."""
    fields = expression.split()
    if len(fields) != 5:
        raise ValueError(f"expected 5 fields, got {expression!r}")
    minutes, hours, doms, months, dows = (parse_field(f, i) for i, f in enumerate(fields))
    dom_any, dow_any = fields[2].startswith("*"), fields[4].startswith("*")
    total = 0
    day = datetime.date(YEAR, 1, 1)
    while day.year == YEAR:
        if day.month in months:
            in_dom, in_dow = day.day in doms, day.isoweekday() % 7 in dows
            # Cron rule: when both day fields are restricted, either one matching is enough.
            if (in_dom and in_dow) if (dom_any or dow_any) else (in_dom or in_dow):
                total += len(hours) * len(minutes)
        day += datetime.timedelta(days=1)
    return total * MONTH_DAYS / 365


@dataclass
class Schedule:
    file: str
    line: int
    cron: str
    per_month: float

    @property
    def per_day(self) -> float:
        return self.per_month / MONTH_DAYS


def find_schedules(repo_root: Path, folders: list[str]) -> list[Schedule]:
    found: list[Schedule] = []
    for folder in folders:
        base = repo_root / folder
        if not base.is_dir():
            continue
        for path in sorted([*base.glob("*.yml"), *base.glob("*.yaml")]):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                m = CRON_LINE_RE.match(line)
                if not m:
                    continue
                expression = m[1].strip()
                rel = path.relative_to(repo_root).as_posix()
                try:
                    per_month = runs_per_month(expression)
                except ValueError as exc:
                    print(f"warning: {rel}:{number}: cannot read cron {expression!r}: {exc}", file=sys.stderr)
                    continue
                found.append(Schedule(rel, number, expression, per_month))
    return found


def cmd_schedules(repo_root: Path, folders: list[str], max_per_day: float, minutes_per_run: float) -> int:
    schedules = find_schedules(repo_root, folders)
    if not schedules:
        print("No cron schedules found.")
        return 0
    print("| Workflow | Cron | Runs / 30 days | Est. minutes | |")
    print("| --- | --- | ---: | ---: | --- |")
    too_often = []
    for s in sorted(schedules, key=lambda s: -s.per_month):
        flag = ""
        if s.per_day > max_per_day:
            flag = "more than daily"
            too_often.append(s)
        est = s.per_month * minutes_per_run
        print(f"| {s.file}:{s.line} | `{s.cron}` | {s.per_month:.3g} | {est:.3g} | {flag} |")
    total = sum(s.per_month for s in schedules) * minutes_per_run
    print(
        f"\nAbout {total:.0f} billed minutes a month from schedules alone, at {minutes_per_run:g} min a run."
    )
    if too_often:
        print(
            f"{len(too_often)} schedule(s) run more than {max_per_day:g}x a day. Each run on a private "
            "repo bills at least one minute, even when it has nothing to do; consider a push or "
            "workflow_dispatch trigger, or a daily schedule."
        )
        return 1
    return 0


# --- Billing usage ---------------------------------------------------------


def find_token() -> str:
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(name):
            return os.environ[name]
    if shutil.which("gh"):
        try:
            out = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        if out.returncode == 0:
            return out.stdout.strip()
    return ""


def fetch_usage(user: str, year: int, month: int, token: str, api_url: str = API_URL) -> dict:
    query = urllib.parse.urlencode({"year": year, "month": month})
    url = f"{api_url}/users/{urllib.parse.quote(user)}/settings/billing/usage?{query}"
    if urllib.parse.urlsplit(url).scheme != "https":
        raise ValueError("API URL must be https")
    req = urllib.request.Request(url)  # noqa: S310 - scheme checked above
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
        return json.load(resp)


@dataclass
class RepoUsage:
    minutes: float = 0.0
    gross: float = 0.0
    net: float = 0.0


def summarise_usage(data: dict) -> dict[str, RepoUsage]:
    """Actions minutes and cost per repository from a billing usage response."""
    totals: dict[str, RepoUsage] = defaultdict(RepoUsage)
    for item in data.get("usageItems", []):
        if str(item.get("product", "")).lower() != "actions":
            continue
        if str(item.get("unitType", "")).lower() != "minutes":
            continue  # storage (GigabyteHours) is billed separately
        repo = item.get("repositoryName") or "(no repository)"
        usage = totals[repo]
        usage.minutes += float(item.get("quantity") or 0)
        usage.gross += float(item.get("grossAmount") or 0)
        usage.net += float(item.get("netAmount") or 0)
    return dict(totals)


def projection_factor(year: int, month: int, today: datetime.date) -> float:
    """Multiplier from usage so far to a month-end estimate (1.0 for a finished month)."""
    if (today.year, today.month) != (year, month):
        return 1.0
    days = calendar.monthrange(year, month)[1]
    return days / max(today.day, 1)


def cmd_billing(data: dict, year: int, month: int, today: datetime.date) -> int:
    totals = summarise_usage(data)
    label = f"{year}-{month:02d}"
    if not totals:
        print(f"No Actions minutes billed in {label}.")
        return 0
    factor = projection_factor(year, month, today)
    print(f"### Actions minutes, {label}\n")
    print("| Repository | Minutes | Gross $ | Net $ |")
    print("| --- | ---: | ---: | ---: |")
    for repo, u in sorted(totals.items(), key=lambda kv: -kv[1].minutes):
        print(f"| {repo} | {u.minutes:,.0f} | {u.gross:,.2f} | {u.net:,.2f} |")
    minutes = sum(u.minutes for u in totals.values())
    net = sum(u.net for u in totals.values())
    print(f"| **Total** | **{minutes:,.0f}** | | **{net:,.2f}** |")
    if factor > 1.0:
        print(
            f"\nAt this rate the month ends near {minutes * factor:,.0f} minutes (${net * factor:,.2f} net)."
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_s = sub.add_parser("schedules", help="Flag cron schedules that run too often")
    p_s.add_argument("--repo-root", type=Path, default=Path(os.environ.get("OPS_REPO_ROOT", ".")))
    p_s.add_argument(
        "--folders", nargs="+", default=[".github/workflows", "examples"], help="Folders to scan"
    )
    p_s.add_argument("--max-per-day", type=float, default=1.0, help="Flag schedules above this (default 1)")
    p_s.add_argument("--minutes-per-run", type=float, default=1.0, help="For the estimate (default 1)")
    p_b = sub.add_parser("billing", help="Actions minutes by repository for a month")
    p_b.add_argument("--user", help="Account whose usage to read (needed without --input)")
    p_b.add_argument("--year", type=int)
    p_b.add_argument("--month", type=int)
    p_b.add_argument("--input", type=Path, help="Read a saved usage response instead of the API")
    p_b.add_argument("--api-url", default=API_URL)
    args = parser.parse_args(argv)

    if args.command == "schedules":
        return cmd_schedules(args.repo_root, args.folders, args.max_per_day, args.minutes_per_run)

    today = datetime.date.today()
    year, month = args.year or today.year, args.month or today.month
    if args.input:
        data = json.loads(args.input.read_text(encoding="utf-8"))
    elif not args.user:
        parser.error("billing needs --user (or --input)")
    else:
        try:
            data = fetch_usage(args.user, year, month, find_token(), args.api_url)
        except OSError as exc:  # urllib errors are OSError
            print(f"error: could not read billing usage: {exc}", file=sys.stderr)
            print("The token needs the 'Plan: read' account permission.", file=sys.stderr)
            return 2
    return cmd_billing(data, year, month, today)


if __name__ == "__main__":
    sys.exit(main())
