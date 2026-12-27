"""Small GitHub REST API client shared by the scripts in this folder.

Standard library only. The scripts import it as a sibling module, so run them
from a full checkout of this repo (``python scripts/<name>.py``), as the
reusable workflows do; copying one script on its own no longer works.

- ``find_token()``: ``GH_TOKEN``, then ``GITHUB_TOKEN``, then ``gh auth token``;
  empty when none is found (public data only).
- ``Api``: https-only requests with the GitHub JSON headers; ``get``, ``get_all``
  (follows ``Link: rel="next"``) and ``put``. Any network failure is a
  ``urllib.error.URLError``, so one lost connection can't end a whole report.
- ``list_owner_repos()``: every repo an account owns, private ones too when the
  token can see them.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request

API_URL = "https://api.github.com"
API_VERSION = "2022-11-28"
LINK_NEXT_RE = re.compile(r'<([^>]+)>;\s*rel="next"')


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
    """GitHub REST client. Paths starting with ``/`` are joined to ``base``."""

    def __init__(self, base: str, token: str, user_agent: str = "ops-automation") -> None:
        self.base = base.rstrip("/")
        self.token = token
        self.user_agent = user_agent

    def request(self, method: str, url: str) -> tuple[object, str]:
        """Send one request; return the decoded JSON body (None if empty) and the Link header."""
        if not url.startswith("https://"):
            url = self.base + url
        if urllib.parse.urlsplit(url).scheme != "https":
            raise ValueError(f"refusing non-HTTPS API URL: {url}")
        req = urllib.request.Request(url, method=method)  # noqa: S310 - scheme checked above
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", API_VERSION)
        req.add_header("User-Agent", self.user_agent)
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
                raw = resp.read()
                link = resp.headers.get("Link", "") or ""
        except urllib.error.URLError:
            raise
        except (OSError, http.client.HTTPException) as exc:
            # urllib wraps only errors while connecting; a connection lost after that comes through raw.
            raise urllib.error.URLError(str(exc) or type(exc).__name__) from exc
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
    """Repos owned by ``owner``. With a token this includes private repos the token
    can see; if the token sees none (it belongs to someone else), the public list is used."""
    if api.token:
        repos = api.get_all("/user/repos?per_page=100&affiliation=owner,organization_member")
        repos = [r for r in repos if r["owner"]["login"].lower() == owner.lower()]
        if repos:
            return repos
    return api.get_all(f"/users/{owner}/repos?per_page=100&type=owner")
