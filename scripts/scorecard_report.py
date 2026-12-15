#!/usr/bin/env python3
"""Turn an OpenSSF Scorecard JSON result into a short report.

Scorecard (https://github.com/ossf/scorecard) scores a repo from 0 to 10 on
branch protection, token permissions, pinned dependencies, code review and
more. This script reads the JSON that ``ossf/scorecard-action`` writes and
prints Markdown: the overall score, the lowest-scoring checks with the reason
Scorecard gives and a link to how to fix each, and the checks that could not
be scored.

    python scripts/scorecard_report.py results.json
    python scripts/scorecard_report.py results.json --lowest 3 --min-score 7 --json

With ``--json`` it prints ``{"score", "below", "title", "body"}`` instead, so
a workflow can decide whether to open an issue. ``below`` is true only when
``--min-score`` is above 0 and the overall score is under it.

Standard library only. Exit codes: 0 report printed, 2 the file is missing
or not a Scorecard result.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ISSUE_TITLE = "OpenSSF Scorecard below target"


class ResultError(ValueError):
    """The input is not a Scorecard JSON result."""


def load(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ResultError(f"{path}: not found") from exc
    except json.JSONDecodeError as exc:
        raise ResultError(f"{path}: not valid JSON ({exc.msg})") from exc
    if not isinstance(data, dict) or not isinstance(data.get("checks"), list):
        raise ResultError(f"{path}: no 'checks' list, so not a Scorecard JSON result")
    return data


def _check_score(check: dict[str, Any]) -> int | None:
    """A check's score, or None when Scorecard could not score it (-1)."""
    score = check.get("score")
    if isinstance(score, bool) or not isinstance(score, (int, float)) or score < 0:
        return None
    return int(score)


def _one_line(text: Any) -> str:
    return " ".join(str(text or "").split()).replace("|", "\\|")


def _doc_url(check: dict[str, Any]) -> str:
    doc = check.get("documentation")
    url = doc.get("url", "") if isinstance(doc, dict) else ""
    return url if isinstance(url, str) and url.startswith("https://") else ""


def overall_score(data: dict[str, Any]) -> float | None:
    score = data.get("score")
    if isinstance(score, bool) or not isinstance(score, (int, float)) or score < 0:
        return None
    return float(score)


def split_checks(
    data: dict[str, Any],
) -> tuple[list[tuple[int, dict[str, Any]]], list[dict[str, Any]]]:
    """Scored checks sorted lowest first (ties by name), and unscored checks."""
    scored: list[tuple[int, dict[str, Any]]] = []
    unscored: list[dict[str, Any]] = []
    for check in data["checks"]:
        if not isinstance(check, dict):
            continue
        score = _check_score(check)
        if score is None:
            unscored.append(check)
        else:
            scored.append((score, check))
    scored.sort(key=lambda item: (item[0], str(item[1].get("name", ""))))
    unscored.sort(key=lambda c: str(c.get("name", "")))
    return scored, unscored


def render(data: dict[str, Any], lowest: int = 5, min_score: float = 0.0) -> str:
    repo = data.get("repo", {}) if isinstance(data.get("repo"), dict) else {}
    name = _one_line(repo.get("name")) or "this repository"
    commit = _one_line(repo.get("commit"))[:12]
    score = overall_score(data)
    scored, unscored = split_checks(data)

    lines = ["## OpenSSF Scorecard", ""]
    score_text = f"**{score:.1f} / 10**" if score is not None else "**not scored**"
    where = f"`{name}`" + (f" at `{commit}`" if commit else "")
    lines.append(f"Overall score {score_text} for {where}.")
    if min_score > 0 and score is not None:
        verdict = "below" if score < min_score else "at or above"
        lines.append(f"That is {verdict} the target of {min_score:g}.")
    lines.append("")

    below_ten = [(s, c) for s, c in scored if s < 10]
    if below_ten and lowest > 0:
        lines += ["### Lowest checks", "", "| Check | Score | Why | How to fix |", "|---|---|---|---|"]
        for s, check in below_ten[:lowest]:
            url = _doc_url(check)
            link = f"[docs]({url})" if url else ""
            name, reason = _one_line(check.get("name")), _one_line(check.get("reason"))
            lines.append(f"| {name} | {s} | {reason} | {link} |")
        lines.append("")
    elif scored:
        lines += ["Every scored check is 10 / 10.", ""]

    if unscored:
        names = ", ".join(_one_line(c.get("name")) for c in unscored)
        lines += [
            f"Not scored ({len(unscored)}): {names}. Scorecard returns -1 when a check does not apply "
            "or its token cannot see the setting (Branch-Protection needs an admin token).",
            "",
        ]
    return "\n".join(lines)


def report(data: dict[str, Any], lowest: int = 5, min_score: float = 0.0) -> dict[str, Any]:
    score = overall_score(data)
    below = min_score > 0 and score is not None and score < min_score
    return {
        "score": score,
        "below": below,
        "title": ISSUE_TITLE,
        "body": render(data, lowest=lowest, min_score=min_score),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("results", type=Path, help="Scorecard JSON result file")
    parser.add_argument("--lowest", type=int, default=5, help="how many low checks to list (default 5)")
    parser.add_argument("--min-score", type=float, default=0.0, help="target score; 0 means no target")
    parser.add_argument("--json", action="store_true", help="print score, below, title and body as JSON")
    args = parser.parse_args(argv)
    try:
        data = load(args.results)
    except ResultError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report(data, args.lowest, args.min_score), indent=2))
    else:
        print(render(data, args.lowest, args.min_score))
    return 0


if __name__ == "__main__":
    sys.exit(main())
