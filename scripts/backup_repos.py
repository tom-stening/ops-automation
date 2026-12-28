#!/usr/bin/env python3
"""Back up Git repositories to storage outside GitHub, and prove they restore.

For each repository it:

1. keeps a ``git clone --mirror`` under ``<dest>/mirrors/`` and fetches into it,
   so later runs only download what changed;
2. writes a dated ``git bundle`` of every ref (branches, tags, pull-request refs);
3. restores the bundle into a scratch repository, runs ``git fsck`` on it, and
   confirms the default branch comes back at the same commit;
4. optionally saves issues, pull requests, comments and releases as JSON, since
   those live in GitHub rather than in git;
5. records everything in ``MANIFEST.json`` and ``SHA256SUMS`` for the set.

Old dated sets beyond ``--keep`` are deleted, except a set that holds the newest
good copy of some repository (one that has since failed, been deleted or gone out
of the token's sight). The mirrors are kept. A second run on the same day replaces
that day's set only once the new one is written, and carries over good copies of
repositories the second run didn't save.

Usage::

    # every repo owned by the signed-in account (needs a token, see below)
    python scripts/backup_repos.py --dest /Volumes/Backup/git --owner my-user

    # named repos only, without issue metadata
    python scripts/backup_repos.py --dest ~/backups/git --repo my-user/app --no-metadata

    # re-check a set later, for example the copy on a second drive
    python scripts/backup_repos.py --verify /Volumes/Backup2/git/2026-12-01

Authentication: a token is read from ``GH_TOKEN`` or ``GITHUB_TOKEN``, or from
``gh auth token`` when the GitHub CLI is signed in. It needs read access to the
repositories' contents (and issues/metadata for ``--metadata``). Git receives it
through environment-based config, so it never appears on the command line or in
the mirror's config. Without a token, only public repositories can be read.

The destination is not encrypted by this script: put it on an encrypted disk or
an encrypted cloud folder, and keep a second copy somewhere else.

Standard library only; Python 3.11+. Exits 1 if any repository failed.
"""

from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

import github_api
from github_api import Api, find_token

SET_NAME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LEFTOVER_RE = re.compile(r"^\.(partial|replaced)-(\d{4}-\d{2}-\d{2})$")
REMOTE_HEAD_RE = re.compile(r"^ref: (refs/heads/\S+)\tHEAD$", re.MULTILINE)
USER_AGENT = "ops-automation-backup"
DEFAULT_KEEP = 12


@dataclass
class RepoResult:
    repo: str
    ok: bool = False
    empty: bool = False
    bundle: str = ""
    bundle_sha256: str = ""
    bundle_bytes: int = 0
    refs: int = 0
    default_branch: str = ""
    head: str = ""
    restored_head: str = ""
    metadata: list[str] = field(default_factory=list)
    error: str = ""


# ── GitHub API ──────────────────────────────────────────────────────────────


def list_owner_repos(owner: str, api_url: str, token: str, include_forks: bool) -> list[str]:
    """Repos owned by ``owner``: private ones too when the token can see them."""
    repos = github_api.list_owner_repos(Api(api_url, token, USER_AGENT), owner)
    return sorted(r["full_name"] for r in repos if include_forks or not r.get("fork"))


def save_metadata(repo: str, out_dir: Path, api_url: str, token: str) -> list[str]:
    api = Api(api_url, token, USER_AGENT)
    stem = repo.replace("/", "__")
    saved = []
    for kind, path in (
        ("issues", f"/repos/{repo}/issues?state=all&per_page=100"),  # includes pull requests
        ("issue-comments", f"/repos/{repo}/issues/comments?per_page=100"),
        ("review-comments", f"/repos/{repo}/pulls/comments?per_page=100"),
        ("releases", f"/repos/{repo}/releases?per_page=100"),
    ):
        data = api.get_all(path)
        name = f"{stem}.{kind}.json"
        (out_dir / name).write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
        saved.append(name)
    return saved


# ── git ─────────────────────────────────────────────────────────────────────


def git_env(base_url: str, token: str) -> dict[str, str]:
    """Environment that hands git the token as an HTTP header for ``base_url`` only."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    if token and base_url.startswith("https://"):
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        n = int(env.get("GIT_CONFIG_COUNT", "0") or 0)  # keep any config already passed this way
        env[f"GIT_CONFIG_KEY_{n}"] = f"http.{base_url.rstrip('/')}/.extraheader"
        env[f"GIT_CONFIG_VALUE_{n}"] = f"AUTHORIZATION: basic {basic}"
        env["GIT_CONFIG_COUNT"] = str(n + 1)
    return env


def git(*args: str, env: dict[str, str] | None = None, cwd: Path | None = None) -> str:
    out = subprocess.run(["git", *args], capture_output=True, text=True, env=env, cwd=cwd)
    if out.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed: {out.stderr.strip() or out.stdout.strip()}")
    return out.stdout.strip()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def update_mirror(repo: str, mirrors: Path, base_url: str, env: dict[str, str]) -> Path:
    mirror = mirrors / f"{repo}.git"
    url = f"{base_url.rstrip('/')}/{repo}.git"
    if mirror.exists():
        git("-C", str(mirror), "remote", "set-url", "origin", url, env=env)
        git("-C", str(mirror), "fetch", "--prune", "--quiet", "origin", env=env)
        # fetch leaves HEAD alone, so a default branch renamed since the clone would go missing.
        remote_head = git("-C", str(mirror), "ls-remote", "--symref", "origin", "HEAD", env=env)
        if match := REMOTE_HEAD_RE.match(remote_head):
            git("-C", str(mirror), "symbolic-ref", "HEAD", match[1])
    else:
        mirror.parent.mkdir(parents=True, exist_ok=True)
        git("clone", "--mirror", "--quiet", url, str(mirror), env=env)
    return mirror


def default_branch(mirror: Path) -> str:
    try:
        ref = git("-C", str(mirror), "symbolic-ref", "HEAD")
    except RuntimeError:
        return ""
    return ref.removeprefix("refs/heads/")


def restore_bundle(bundle: Path) -> dict[str, str]:
    """Restore a bundle into a scratch repo, check every object, return its refs.

    ``git bundle verify`` alone only reads the header, so a truncated pack passes
    it; cloning and running ``git fsck`` proves the data is really there.
    """
    with tempfile.TemporaryDirectory(prefix="restore-") as tmp:
        target = Path(tmp) / "repo.git"
        git("clone", "--quiet", "--bare", str(bundle.resolve()), str(target))
        git("-C", str(target), "fsck", "--full", "--no-progress", "--no-dangling")
        lines = git("-C", str(target), "for-each-ref", "--format=%(objectname) %(refname)").splitlines()
    return {ref: sha for sha, ref in (line.split(" ", 1) for line in lines)}


def back_up_repo(
    repo: str,
    set_dir: Path,
    mirrors: Path,
    base_url: str,
    env: dict[str, str],
    metadata: bool,
    api_url: str,
    token: str,
) -> RepoResult:
    result = RepoResult(repo=repo)
    try:
        mirror = update_mirror(repo, mirrors, base_url, env)
        refs = git("-C", str(mirror), "for-each-ref", "--format=%(refname)").splitlines()
        result.refs = len(refs)
        if not refs:
            result.empty = result.ok = True
            return result
        result.default_branch = default_branch(mirror)
        bundle = set_dir / f"{repo.replace('/', '__')}.bundle"
        git("-C", str(mirror), "bundle", "create", "--quiet", str(bundle), "--all")
        restored = restore_bundle(bundle)
        result.bundle = bundle.name
        result.bundle_sha256 = sha256(bundle)
        result.bundle_bytes = bundle.stat().st_size
        if result.default_branch:
            result.head = git("-C", str(mirror), "rev-parse", f"refs/heads/{result.default_branch}")
            result.restored_head = restored.get(f"refs/heads/{result.default_branch}", "")
            if result.restored_head != result.head:
                raise RuntimeError(f"restored {result.restored_head}, expected {result.head}")
        if metadata:
            result.metadata = save_metadata(repo, set_dir, api_url, token)
        result.ok = True
    except (RuntimeError, OSError, ValueError, http.client.HTTPException) as exc:  # urllib errors are OSError
        result.error = str(exc) or type(exc).__name__
    return result


# ── sets: write, verify, prune ──────────────────────────────────────────────


def write_manifest(set_dir: Path, results: list[RepoResult], today: datetime.date) -> None:
    manifest = {
        "created": today.isoformat(),
        "tool": "ops-automation scripts/backup_repos.py",
        "repos": [asdict(r) for r in results],
    }
    (set_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    files = sorted(p for p in set_dir.iterdir() if p.is_file() and p.name != "SHA256SUMS")
    sums = "".join(f"{sha256(p)}  {p.name}\n" for p in files)
    (set_dir / "SHA256SUMS").write_text(sums, encoding="utf-8")


def verify_set(set_dir: Path) -> list[str]:
    """Return problems found in a backup set (empty list means it is sound)."""
    problems = []
    sums = set_dir / "SHA256SUMS"
    if not sums.exists():
        return [f"{sums} is missing"]
    for line in sums.read_text(encoding="utf-8").splitlines():
        digest, _, name = line.partition("  ")
        path = set_dir / name
        if not path.exists():
            problems.append(f"{name}: missing")
        elif sha256(path) != digest:
            problems.append(f"{name}: checksum mismatch")
        elif name.endswith(".bundle"):
            try:
                restore_bundle(path)
            except RuntimeError as exc:
                problems.append(f"{name}: {exc}")
    return problems


def good_copies(set_dir: Path) -> dict[str, RepoResult]:
    """Repositories a set holds a restorable copy of (none if its manifest can't be read)."""
    try:
        manifest = json.loads((set_dir / "MANIFEST.json").read_text(encoding="utf-8"))
        entries = [RepoResult(**entry) for entry in manifest["repos"]]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    return {e.repo: e for e in entries if e.ok and e.bundle and (set_dir / e.bundle).is_file()}


def carry_over(old_set: Path, new_set: Path, results: list[RepoResult]) -> list[RepoResult]:
    """Copy good copies from ``old_set`` for repos the new set lacks; return the entries to record."""
    saved = {r.repo for r in results if r.ok and r.bundle}  # an emptied repo has no bundle
    carried = {repo: entry for repo, entry in good_copies(old_set).items() if repo not in saved}
    for entry in carried.values():
        for name in (entry.bundle, *entry.metadata):
            shutil.copy2(old_set / name, new_set / name)
    entries = [r for r in results if r.repo not in carried] + list(carried.values())
    return sorted(entries, key=lambda r: r.repo)


def clear_leftovers(dest: Path) -> None:
    """Tidy up after runs, on any day, that died before their set was in place."""
    for path in sorted(dest.iterdir()):
        if not (match := LEFTOVER_RE.match(path.name)):
            continue
        set_dir = dest / match[2]
        if match[1] == "replaced" and not set_dir.exists():  # it died during the swap
            path.rename(set_dir)
        else:
            shutil.rmtree(path)


def prune_sets(dest: Path, keep: int) -> list[str]:
    """Delete sets beyond the newest ``keep``, but never the newest good copy of a repository."""
    sets = sorted((p for p in dest.iterdir() if p.is_dir() and SET_NAME_RE.match(p.name)), reverse=True)
    covered: set[str] = set()
    removed = []
    for position, path in enumerate(sets):
        repos = good_copies(path).keys()
        if position >= keep and repos <= covered:
            shutil.rmtree(path)
            removed.append(path.name)
        covered |= repos
    return sorted(removed)


def report(results: list[RepoResult], set_dir: Path, removed: list[str]) -> str:
    lines = [f"# Repository backup: {set_dir}", "", "| Repo | Result | Refs | Size | Restore check |"]
    lines.append("| --- | --- | --- | --- | --- |")
    for r in results:
        if not r.ok:
            lines.append(f"| {r.repo} | FAILED: {r.error} | | | |")
        elif r.empty:
            lines.append(f"| {r.repo} | empty repository, nothing to bundle | 0 | | |")
        else:
            check = f"{r.default_branch} at {r.head[:10]}" if r.head else "no default branch"
            size = f"{r.bundle_bytes / 1_048_576:.1f} MB"
            lines.append(f"| {r.repo} | ok | {r.refs} | {size} | {check} |")
    failed = sum(not r.ok for r in results)
    lines += ["", f"{len(results) - failed} of {len(results)} repositories backed up."]
    if removed:
        lines.append(f"Removed old sets: {', '.join(removed)}.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dest", type=Path, help="backup folder (mirrors and dated sets go here)")
    ap.add_argument("--owner", help="back up every repository this user or organisation owns")
    ap.add_argument("--repo", action="append", default=[], help="owner/name; repeatable")
    ap.add_argument("--include-forks", action="store_true")
    ap.add_argument(
        "--metadata",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="save issues, pull requests, comments and releases as JSON (default on)",
    )
    ap.add_argument("--keep", type=int, default=DEFAULT_KEEP, help="dated sets to keep (default 12)")
    ap.add_argument("--base-url", default="https://github.com", help="git host to clone from")
    ap.add_argument("--api-url", default="https://api.github.com")
    ap.add_argument("--date", type=datetime.date.fromisoformat, default=datetime.date.today())
    ap.add_argument("--verify", type=Path, metavar="SET_DIR", help="only verify an existing set")
    args = ap.parse_args(argv)

    if args.verify:
        problems = verify_set(args.verify)
        for p in problems:
            print(f"- {p}")
        print(f"{args.verify}: {'OK' if not problems else f'{len(problems)} problem(s)'}")
        return 1 if problems else 0

    if not args.dest or not (args.owner or args.repo):
        ap.error("--dest and at least one of --owner or --repo are required")
    if args.keep < 1:
        ap.error("--keep must be at least 1")

    token = find_token()
    repos = list(args.repo)
    if args.owner:
        repos += list_owner_repos(args.owner, args.api_url, token, args.include_forks)
    repos = sorted(set(repos))
    if not repos:
        print("No repositories found.", file=sys.stderr)
        return 1

    dest = args.dest.expanduser().resolve()
    set_dir = dest / args.date.isoformat()
    # Built beside the final folder, so a run that dies halfway leaves today's earlier set alone.
    partial = dest / f".partial-{args.date.isoformat()}"
    replaced = dest / f".replaced-{args.date.isoformat()}"
    dest.mkdir(parents=True, exist_ok=True)
    clear_leftovers(dest)
    partial.mkdir()
    env = git_env(args.base_url, token)
    results = [
        back_up_repo(r, partial, dest / "mirrors", args.base_url, env, args.metadata, args.api_url, token)
        for r in repos
    ]
    write_manifest(partial, carry_over(set_dir, partial, results), args.date)
    if set_dir.exists():
        set_dir.rename(replaced)
    partial.rename(set_dir)
    if replaced.exists():
        shutil.rmtree(replaced)
    removed = prune_sets(dest, args.keep)
    sys.stdout.write(report(results, set_dir, removed))
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
