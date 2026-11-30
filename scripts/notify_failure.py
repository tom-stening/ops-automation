#!/usr/bin/env python3
"""Send a phone alert through ntfy when a workflow run fails.

Off unless switched on: it sends nothing unless ``--enabled true`` (or
``OPS_NOTIFY_ENABLED=true``) is given *and* a topic is set in ``NTFY_TOPIC``.
The topic acts as the password for the alert channel, so keep it in a secret
and never print it; this script doesn't.

What the alert says depends on ``--detail``:

* ``minimal``: "A workflow run failed. Check GitHub Actions." and nothing else;
* ``link``: the repository, workflow name and a link to the run, except for a
  repository known to be private or internal, which still gets ``minimal``;
* ``auto`` (default): ``link`` only for a repository known to be public.

With the default, a private repo's name never reaches the ntfy server.

It never sends logs, commit messages, branch names or author details.

Usage (normally from ``.github/workflows/notify-failure.yml``)::

    NTFY_TOPIC=... python scripts/notify_failure.py --enabled true \\
        --repo my-user/app --workflow Ops --run-url https://github.com/... --visibility public

Standard library only; Python 3.11+. Exit 0 when sent or switched off, 1 when
the send failed, 2 on bad arguments.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_SERVER = "https://ntfy.sh"
TOPIC_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
RUN_URL_RE = re.compile(r"^https://[\w.-]+/[\w.-]+/[\w.-]+/actions/runs/\d+(/attempts/\d+)?$")
SAFE_TEXT_RE = re.compile(r"[^\w .:/()#@+-]")
MINIMAL = "A workflow run failed. Check GitHub Actions."


def truthy(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def clean(text: str, limit: int = 100) -> str:
    """Single line, plain characters, bounded length: nothing that could break headers."""
    return SAFE_TEXT_RE.sub("", " ".join(text.split()))[:limit]


def build_message(detail: str, repo: str, workflow: str, run_url: str, visibility: str) -> dict[str, str]:
    visibility = visibility.strip().lower()
    if detail == "auto":
        detail = "link" if visibility == "public" else "minimal"
    if detail == "minimal" or not repo or visibility in {"private", "internal"}:
        return {"title": "Workflow failed", "body": MINIMAL, "click": ""}
    body = f"{clean(workflow) or 'A workflow'} failed in {clean(repo)}."
    click = run_url if RUN_URL_RE.match(run_url) else ""
    return {"title": f"Failed: {clean(repo, 60)}", "body": body, "click": click}


def send(server: str, topic: str, message: dict[str, str]) -> None:
    if urllib.parse.urlsplit(server).scheme != "https":
        raise ValueError("the ntfy server must be an https:// URL")
    url = f"{server.rstrip('/')}/{topic}"
    req = urllib.request.Request(url, data=message["body"].encode(), method="POST")  # noqa: S310 - https only
    req.add_header("Title", message["title"])
    req.add_header("Priority", "high")
    req.add_header("Tags", "warning")
    if message["click"]:
        req.add_header("Click", message["click"])
    token = os.environ.get("NTFY_TOKEN", "")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
        resp.read()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--enabled", default=os.environ.get("OPS_NOTIFY_ENABLED", "false"))
    p.add_argument("--server", default=os.environ.get("NTFY_SERVER", "") or DEFAULT_SERVER)
    p.add_argument("--detail", choices=["auto", "link", "minimal"], default="auto")
    p.add_argument("--repo", default="")
    p.add_argument("--workflow", default="")
    p.add_argument("--run-url", default="")
    p.add_argument("--visibility", default="", help="public, private or internal; empty when unknown")
    args = p.parse_args(argv)

    if not truthy(args.enabled):
        print("Alerts are switched off; nothing sent.")
        return 0
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        print("Alerts are on but NTFY_TOPIC is empty; nothing sent.")
        return 0
    if not TOPIC_RE.match(topic):
        print("NTFY_TOPIC must be 1-64 letters, digits, '-' or '_'.", file=sys.stderr)
        return 2

    message = build_message(args.detail, args.repo, args.workflow, args.run_url, args.visibility)
    try:
        send(args.server, topic, message)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (urllib.error.URLError, TimeoutError) as exc:
        reason = f"HTTP {exc.code}" if isinstance(exc, urllib.error.HTTPError) else type(exc).__name__
        print(f"Alert not sent: {reason}", file=sys.stderr)
        return 1
    print(f"Alert sent ({'minimal' if message['body'] == MINIMAL else 'with run link'}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
