#!/usr/bin/env python3
"""Find scheduled workflows that GitHub has turned off, or is about to.

In a public repository GitHub disables scheduled workflows after 60 days
without repository activity. The weekly dependency audit, secret scan or
maintenance checklist then just stops: no run, so no failure email.

For each repository this script:

1. lists its workflows and reports any in the ``disabled_inactivity`` state;
2. for a public repository whose last push is older than ``--stale-days``
   (default 45), reads each active workflow file and reports the ones with a
   ``schedule:`` trigger as at risk, with the days left before the 60-day cut-off;
3. with ``--enable``, turns the inactivity-disabled workflows back on
   (``PUT /repos/{repo}/actions/workflows/{id}/enable``).

Re-enabling does not count as activity, so an at-risk repo still needs a commit
(or a re-enable after the cut-off) to keep its schedules running.

Usage::

    python scripts/workflow_health.py --owner my-user
    python scripts/workflow_health.py --repo my-user/app --repo my-user/site --format markdown
    python scripts/workflow_health.py --owner my-user --enable

Run it from somewhere that stays active, such as this repo's own CI or your
own machine: a monthly job in a quiet repo is itself switched off at day 60.

Authentication: a token from ``GH_TOKEN`` or ``GITHUB_TOKEN``, or ``gh auth
token``. Listing workflows needs "Actions: read" (and "Contents: read" for the
schedule check); ``--enable`` needs "Actions: write". Without a token only
public repositories can be read, and ``--enable`` is refused.

Standard library only; Python 3.11+. Exit codes: 0 when nothing is disabled
(at-risk repos are warnings unless ``--fail-on any``), 1 when a workflow is
still disabled, 2 on usage or API errors.
"""

from __future__ import annotations

import argparse
import base64
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field

DEFAULT_API = "https://api.github.com"
INACTIVITY_DAYS = 60
DEFAULT_STALE_DAYS = 45
LINK_NEXT_RE = re.compile(r'<([^>]+)>;\s*rel="next"')
ON_KEY_RE = re.compile(r"""^(?:on|"on"|'on'|true)\s*:(.*)$""")
TOP_KEY_RE = re.compile(r"^[^\s#-]")
INLINE_SCHEDULE_RE = re.compile(r"[\[{,\s]schedule\s*[,\]}:]")
NESTED_SCHEDULE_RE = re.compile(r"^\s+schedule\s*:")


@dataclass
class WorkflowStatus:
    name: str
    path: str
    state: str
    id: int
    scheduled: bool = False
    reenabled: bool = False


@dataclass
class RepoHealth:
    repo: str
    private: bool = False
    archived: bool = False
    pushed_at: str = ""
    days_since_push: int | None = None
    disabled: list[WorkflowStatus] = field(default_factory=list)
    at_risk: list[WorkflowStatus] = field(default_factory=list)
    error: str = ""

    @property
    def days_left(self) -> int | None:
        if self.days_since_push is None:
            return None
        return INACTIVITY_DAYS - self.days_since_push


# ── GitHub API ──────────────────────────────────────────────────────────────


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


class Api:
    def __init__(self, base: str, token: str) -> None:
        self.base = base.rstrip("/")
        self.token = token

    def request(self, method: str, url: str) -> tuple[object, str]:
        if not url.startswith("https://"):
            url = self.base + url
        if urllib.parse.urlsplit(url).scheme != "https":
            raise ValueError(f"refusing non-HTTPS API URL: {url}")
        req = urllib.request.Request(url, method=method)  # noqa: S310 - scheme checked above
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("User-Agent", "ops-automation-workflow-health")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
            raw = resp.read()
            link = resp.headers.get("Link", "") or ""
        return (json.loads(raw) if raw else None), link

    def get(self, url: str) -> object:
        return self.request("GET", url)[0]

    def get_all(self, url: str, key: str | None = None) -> list[dict]:
        """GET every page of a list. ``key`` names the list inside an object response."""
        items: list[dict] = []
        next_url: str | None = url
        while next_url:
            page, link = self.request("GET", next_url)
            if key is not None:
                page = page.get(key, []) if isinstance(page, dict) else None
            if not isinstance(page, list):
                raise ValueError(f"expected a list from {next_url}")
            items.extend(page)
            m = LINK_NEXT_RE.search(link)
            next_url = m.group(1) if m else None
        return items

    def put(self, url: str) -> None:
        self.request("PUT", url)


def list_owner_repos(api: Api, owner: str) -> list[dict]:
    if api.token:
        repos = api.get_all("/user/repos?per_page=100&affiliation=owner,organization_member")
        repos = [r for r in repos if r["owner"]["login"].lower() == owner.lower()]
        if repos:
            return repos
    return api.get_all(f"/users/{owner}/repos?per_page=100&type=owner")


# ── checks ──────────────────────────────────────────────────────────────────


def parse_time(value: str) -> datetime.datetime | None:
    if not value:
        return None
    return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))


def has_schedule(text: str) -> bool:
    """True when a workflow file's triggers include ``schedule``.

    Comments are dropped first, so a commented-out schedule doesn't count.
    """
    in_on = False
    child_indent: int | None = None
    for raw in text.splitlines():
        line = re.sub(r"(^|\s)#.*$", "", raw).rstrip()
        if not line:
            continue
        if TOP_KEY_RE.match(line):
            m = ON_KEY_RE.match(line)
            in_on, child_indent = bool(m), None
            if m and INLINE_SCHEDULE_RE.search(" " + m.group(1) + " "):
                return True
            continue
        if not in_on:
            continue
        indent = len(line) - len(line.lstrip())
        if child_indent is None:
            child_indent = indent
        if indent == child_indent and NESTED_SCHEDULE_RE.match(line):
            return True
    return False


def workflow_scheduled(api: Api, repo: str, path: str, ref: str) -> bool:
    quoted = urllib.parse.quote(path)
    data = api.get(f"/repos/{repo}/contents/{quoted}?ref={urllib.parse.quote(ref)}")
    if not isinstance(data, dict) or data.get("encoding") != "base64":
        return False
    return has_schedule(base64.b64decode(data.get("content", "")).decode("utf-8", "replace"))


def check_repo(api: Api, meta: dict, now: datetime.datetime, stale_days: int, enable: bool) -> RepoHealth:
    health = RepoHealth(
        repo=meta["full_name"],
        private=bool(meta.get("private")),
        archived=bool(meta.get("archived")),
        pushed_at=meta.get("pushed_at") or "",
    )
    pushed = parse_time(health.pushed_at)
    if pushed:
        health.days_since_push = (now - pushed).days
    if health.archived:
        return health
    try:
        workflows = api.get_all(f"/repos/{health.repo}/actions/workflows?per_page=100", key="workflows")
        stale = (
            not health.private and health.days_since_push is not None and health.days_since_push >= stale_days
        )
        for wf in workflows:
            status = WorkflowStatus(
                name=wf.get("name", ""), path=wf.get("path", ""), state=wf["state"], id=wf["id"]
            )
            if status.state == "disabled_inactivity":
                status.scheduled = True
                if enable:
                    api.put(f"/repos/{health.repo}/actions/workflows/{status.id}/enable")
                    status.reenabled = True
                health.disabled.append(status)
            elif status.state == "active" and stale and status.path.startswith(".github/workflows/"):
                ref = meta.get("default_branch") or "HEAD"
                if workflow_scheduled(api, health.repo, status.path, ref):
                    status.scheduled = True
                    health.at_risk.append(status)
    except (urllib.error.URLError, ValueError, KeyError) as exc:
        health.error = describe_error(exc)
    return health


def describe_error(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code} {exc.reason}"
    return f"{type(exc).__name__}: {exc}"


# ── reports ─────────────────────────────────────────────────────────────────


def still_disabled(results: list[RepoHealth]) -> int:
    return sum(1 for r in results for w in r.disabled if not w.reenabled)


def render_text(results: list[RepoHealth], stale_days: int) -> str:
    out: list[str] = []
    for r in results:
        if r.error:
            out.append(f"ERROR      {r.repo}: {r.error}")
        for w in r.disabled:
            what = "RE-ENABLED" if w.reenabled else "DISABLED"
            out.append(f"{what:<11}{r.repo}: {w.path} ({w.name}), off for inactivity")
        for w in r.at_risk:
            out.append(
                f"AT RISK    {r.repo}: {w.path} ({w.name}), last push {r.days_since_push} days ago, "
                f"{max(r.days_left or 0, 0)} days left"
            )
    checked = sum(1 for r in results if not r.archived)
    out.append(
        f"Checked {checked} repos: {still_disabled(results)} workflows disabled, "
        f"{sum(len(r.at_risk) for r in results)} scheduled workflows at risk "
        f"(public, no push for {stale_days}+ days), {sum(1 for r in results if r.error)} errors."
    )
    return "\n".join(out) + "\n"


def render_markdown(results: list[RepoHealth], stale_days: int) -> str:
    rows: list[str] = []
    for r in results:
        for w in r.disabled:
            state = "re-enabled" if w.reenabled else "**disabled**"
            rows.append(f"| {r.repo} | `{w.path}` | {state} | {r.days_since_push} | – |")
        for w in r.at_risk:
            rows.append(
                f"| {r.repo} | `{w.path}` | at risk | {r.days_since_push} | {max(r.days_left or 0, 0)} |"
            )
        if r.error:
            rows.append(f"| {r.repo} | – | error: {r.error} | {r.days_since_push} | – |")
    head = "## Scheduled workflow health\n\n"
    if not rows:
        return head + "No scheduled workflow is disabled or at risk.\n"
    table = "| Repo | Workflow | State | Days since push | Days left |\n|---|---|---|---|---|\n"
    note = (
        f"\nAt risk: public repo with no push for {stale_days}+ days; GitHub turns its schedules off "
        f"at {INACTIVITY_DAYS}. A commit resets the clock; re-enabling alone does not.\n"
    )
    return head + table + "\n".join(rows) + "\n" + note


def main(argv: list[str] | None = None, now: datetime.datetime | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--owner", help="check every repo owned by this user or organization")
    p.add_argument("--repo", action="append", default=[], help="owner/name; repeatable")
    p.add_argument("--stale-days", type=int, default=DEFAULT_STALE_DAYS)
    p.add_argument("--enable", action="store_true", help="re-enable workflows disabled for inactivity")
    p.add_argument("--include-forks", action="store_true")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--fail-on", choices=["disabled", "any", "none"], default="disabled")
    p.add_argument("--api-url", default=os.environ.get("GITHUB_API_URL", DEFAULT_API))
    args = p.parse_args(argv)

    if not args.owner and not args.repo:
        p.error("give --owner or at least one --repo")
    token = find_token()
    if args.enable and not token:
        print("--enable needs a token with Actions: write", file=sys.stderr)
        return 2
    api = Api(args.api_url, token)
    now = now or datetime.datetime.now(datetime.UTC)

    try:
        metas = list_owner_repos(api, args.owner) if args.owner else []
        seen = {m["full_name"].lower() for m in metas}
        for name in args.repo:
            if name.lower() not in seen:
                metas.append(api.get(f"/repos/{name}"))  # type: ignore[arg-type]
    except (urllib.error.URLError, ValueError, KeyError) as exc:
        print(f"could not list repositories: {describe_error(exc)}", file=sys.stderr)
        return 2
    if not args.include_forks:
        metas = [m for m in metas if not m.get("fork") or m["full_name"] in args.repo]
    metas.sort(key=lambda m: m["full_name"].lower())

    results = [check_repo(api, m, now, args.stale_days, args.enable) for m in metas]

    if args.format == "json":
        print(json.dumps([asdict(r) | {"days_left": r.days_left} for r in results], indent=2))
    elif args.format == "markdown":
        sys.stdout.write(render_markdown(results, args.stale_days))
    else:
        sys.stdout.write(render_text(results, args.stale_days))

    if args.fail_on == "none":
        return 0
    if still_disabled(results):
        return 1
    if args.fail_on == "any" and any(r.at_risk for r in results):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
