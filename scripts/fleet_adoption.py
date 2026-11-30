#!/usr/bin/env python3
"""Show which repos use the shared workflows, at what ref, and which keep copies.

The point of ops-automation is that a fix here reaches every repo. This report
checks that it does. For each repository it reads the workflow files in
``.github/workflows`` and lists:

* every call to a shared workflow (``uses: <source>/.github/workflows/X.yml@REF``),
  with the kind of ref (``main``, a branch, a ``vN`` tag or a commit SHA);
* calls whose ``ops-ref`` input doesn't match that ref, so the workflow and its
  scripts come from different versions (only for shared workflows that take
  ``ops-ref``);
* workflow files named like a shared workflow that don't call it: a local copy
  that will miss fixes made here.

Usage::

    python scripts/fleet_adoption.py --owner my-user
    python scripts/fleet_adoption.py --repo my-user/app --format markdown

It reads files through the contents API rather than code search, so private
repos and recent pushes are covered. Authentication: a token from ``GH_TOKEN``
or ``GITHUB_TOKEN``, or ``gh auth token``, with "Contents: read". Without one,
only public repositories are read.

Standard library only; Python 3.11+. Exit codes: 0 normally, 1 with
``--strict`` when a mismatch or local copy is found, 2 on usage or API errors.
"""

from __future__ import annotations

import argparse
import base64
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
from pathlib import Path

DEFAULT_API = "https://api.github.com"
DEFAULT_SOURCE = "tom-stening/ops-automation"
SOURCE_WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
LINK_NEXT_RE = re.compile(r'<([^>]+)>;\s*rel="next"')
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
TAG_RE = re.compile(r"^v\d+(\.\d+){0,2}$")
JOB_KEY_RE = re.compile(r"^(\s+)([A-Za-z_][\w-]*)\s*:\s*$")
OPS_REF_RE = re.compile(r"""^\s+ops-ref\s*:\s*["']?([^"'\s#]+)""")


@dataclass
class Call:
    file: str
    job: str
    workflow: str
    ref: str
    ref_kind: str
    ops_ref: str = ""
    mismatch: bool = False


@dataclass
class RepoAdoption:
    repo: str
    calls: list[Call] = field(default_factory=list)
    copies: list[str] = field(default_factory=list)
    error: str = ""


# ── shared workflow catalogue ───────────────────────────────────────────────


def shared_workflows(directory: Path = SOURCE_WORKFLOWS) -> dict[str, bool]:
    """Reusable workflows in this repo, mapped to whether they take ``ops-ref``."""
    found: dict[str, bool] = {}
    for path in sorted(directory.glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        if "workflow_call:" not in text:
            continue
        found[path.name] = bool(re.search(r"^\s+ops-ref\s*:\s*$", text, re.MULTILINE))
    return found


def ref_kind(ref: str) -> str:
    if SHA_RE.match(ref):
        return "sha"
    if TAG_RE.match(ref):
        return "tag"
    if ref == "main":
        return "main"
    return "branch"


# ── parsing a caller's workflow file ────────────────────────────────────────


def parse_calls(text: str, file: str, source: str, shared: dict[str, bool]) -> list[Call]:
    """Find calls to ``source``'s reusable workflows, grouped by job.

    A light line-based reading of the usual layout (``jobs:`` then one key per
    job); it doesn't need a YAML parser and ignores comments.
    """
    uses_re = re.compile(
        rf"""^\s+uses\s*:\s*["']?{re.escape(source)}/\.github/workflows/([\w.-]+\.ya?ml)@([^"'\s#]+)""",
        re.IGNORECASE,
    )
    calls: list[Call] = []
    in_jobs = False
    job_indent: int | None = None
    job = ""
    job_calls: list[Call] = []
    job_ops_ref = ""

    def close_job() -> None:
        for c in job_calls:
            c.ops_ref = job_ops_ref
            if shared.get(c.workflow, False):
                c.mismatch = (job_ops_ref or "main") != c.ref
        calls.extend(job_calls)

    for raw in text.splitlines():
        line = re.sub(r"(^|\s)#.*$", "", raw).rstrip()
        if not line:
            continue
        if not line[0].isspace():
            if in_jobs:
                close_job()
                job_calls, job_ops_ref = [], ""
            in_jobs = line.startswith("jobs:")
            job_indent = None
            continue
        if not in_jobs:
            continue
        indent = len(line) - len(line.lstrip())
        if job_indent is None:
            job_indent = indent
        key = JOB_KEY_RE.match(line)
        if key and indent == job_indent:
            close_job()
            job, job_calls, job_ops_ref = key.group(2), [], ""
            continue
        m = uses_re.match(line)
        if m:
            job_calls.append(Call(file, job, m.group(1), m.group(2), ref_kind(m.group(2))))
            continue
        o = OPS_REF_RE.match(line)
        if o:
            job_ops_ref = o.group(1)
    if in_jobs:
        close_job()
    return calls


def mentions_source(text: str, source: str) -> bool:
    return source.lower() in text.lower()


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

    def request(self, url: str) -> tuple[object, str]:
        if not url.startswith("https://"):
            url = self.base + url
        if urllib.parse.urlsplit(url).scheme != "https":
            raise ValueError(f"refusing non-HTTPS API URL: {url}")
        req = urllib.request.Request(url)  # noqa: S310 - scheme checked above
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("User-Agent", "ops-automation-fleet-adoption")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
            return json.load(resp), resp.headers.get("Link", "") or ""

    def get(self, url: str) -> object:
        return self.request(url)[0]

    def get_all(self, url: str) -> list[dict]:
        items: list[dict] = []
        next_url: str | None = url
        while next_url:
            page, link = self.request(next_url)
            if not isinstance(page, list):
                raise ValueError(f"expected a list from {next_url}")
            items.extend(page)
            m = LINK_NEXT_RE.search(link)
            next_url = m.group(1) if m else None
        return items


def list_owner_repos(api: Api, owner: str) -> list[dict]:
    if api.token:
        repos = api.get_all("/user/repos?per_page=100&affiliation=owner,organization_member")
        repos = [r for r in repos if r["owner"]["login"].lower() == owner.lower()]
        if repos:
            return repos
    return api.get_all(f"/users/{owner}/repos?per_page=100&type=owner")


def check_repo(api: Api, repo: str, source: str, shared: dict[str, bool]) -> RepoAdoption:
    result = RepoAdoption(repo)
    try:
        try:
            listing = api.get(f"/repos/{repo}/contents/.github/workflows")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:  # no workflows directory
                return result
            raise
        if not isinstance(listing, list):
            return result
        for entry in sorted(listing, key=lambda e: e.get("name", "")):
            name = entry.get("name", "")
            if entry.get("type") != "file" or not name.endswith((".yml", ".yaml")):
                continue
            data = api.get(f"/repos/{repo}/contents/{urllib.parse.quote(entry['path'])}")
            if not isinstance(data, dict) or data.get("encoding") != "base64":
                continue
            text = base64.b64decode(data.get("content", "")).decode("utf-8", "replace")
            result.calls.extend(parse_calls(text, name, source, shared))
            if name in shared and not mentions_source(text, source):
                result.copies.append(name)
    except (urllib.error.URLError, ValueError, KeyError) as exc:
        result.error = (
            f"HTTP {exc.code} {exc.reason}" if isinstance(exc, urllib.error.HTTPError) else str(exc)
        )
    return result


# ── reports ─────────────────────────────────────────────────────────────────


def problems(r: RepoAdoption) -> int:
    return sum(c.mismatch for c in r.calls) + len(r.copies)


def render_markdown(results: list[RepoAdoption], shared: dict[str, bool]) -> str:
    out = ["## Shared workflow adoption", ""]
    using = [r for r in results if r.calls]
    out.append(f"{len(using)} of {len(results)} repos call at least one shared workflow.")
    out.append("")
    out.append("| Repo | Shared workflows called (ref) | Problems |")
    out.append("|---|---|---|")
    for r in results:
        if r.error:
            out.append(f"| {r.repo} | – | error: {r.error} |")
            continue
        called = (
            ", ".join(sorted({f"`{c.workflow.removesuffix('.yml')}`@{c.ref}" for c in r.calls})) or "none"
        )
        notes = [
            f"`{c.file}` job `{c.job}`: ops-ref {c.ops_ref or 'main'} ≠ @{c.ref}"
            for c in r.calls
            if c.mismatch
        ]
        notes += [f"own copy of `{name}`" for name in r.copies]
        out.append(f"| {r.repo} | {called} | {'; '.join(notes) or '–'} |")
    out.append("")
    counts = {name: sum(any(c.workflow == name for c in r.calls) for r in results) for name in shared}
    out.append("| Shared workflow | Repos calling it |")
    out.append("|---|---|")
    out += [f"| `{name}` | {n} |" for name, n in counts.items()]
    return "\n".join(out) + "\n"


def render_text(results: list[RepoAdoption]) -> str:
    out = []
    for r in results:
        if r.error:
            out.append(f"{r.repo}: ERROR {r.error}")
            continue
        refs = sorted({f"{c.workflow}@{c.ref}" for c in r.calls})
        out.append(f"{r.repo}: {', '.join(refs) if refs else 'no shared workflows'}")
        for c in r.calls:
            if c.mismatch:
                out.append(f"  MISMATCH {c.file} job {c.job}: ops-ref {c.ops_ref or 'main'} but @{c.ref}")
        for name in r.copies:
            out.append(f"  COPY     {name} doesn't call the shared workflow")
    using = sum(1 for r in results if r.calls)
    out.append(
        f"{using} of {len(results)} repos use the shared workflows; {sum(map(problems, results))} problems."
    )
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--owner", help="check every repo owned by this user or organization")
    p.add_argument("--repo", action="append", default=[], help="owner/name; repeatable")
    p.add_argument(
        "--source", default=DEFAULT_SOURCE, help=f"repo holding the shared workflows ({DEFAULT_SOURCE})"
    )
    p.add_argument("--include-forks", action="store_true")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--strict", action="store_true", help="exit 1 on any mismatch or local copy")
    p.add_argument("--api-url", default=os.environ.get("GITHUB_API_URL", DEFAULT_API))
    args = p.parse_args(argv)
    if not args.owner and not args.repo:
        p.error("give --owner or at least one --repo")

    shared = shared_workflows()
    api = Api(args.api_url, find_token())
    names = list(args.repo)
    if args.owner:
        try:
            metas = list_owner_repos(api, args.owner)
        except (urllib.error.URLError, ValueError, KeyError) as exc:
            print(f"could not list repositories: {exc}", file=sys.stderr)
            return 2
        names += [
            m["full_name"]
            for m in metas
            if not m.get("archived") and (args.include_forks or not m.get("fork"))
        ]
    seen: set[str] = set()
    unique = []
    for n in sorted(names, key=str.lower):
        if n.lower() not in seen and n.lower() != args.source.lower():
            seen.add(n.lower())
            unique.append(n)

    results = [check_repo(api, n, args.source, shared) for n in unique]

    if args.format == "json":
        print(json.dumps([asdict(r) for r in results], indent=2))
    elif args.format == "markdown":
        sys.stdout.write(render_markdown(results, shared))
    else:
        sys.stdout.write(render_text(results))

    if any(r.error for r in results):
        return 2
    if args.strict and any(problems(r) for r in results):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
