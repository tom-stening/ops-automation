# Project handoffs (archived 16 Dec 2026)

> Archived: no longer updated. The one live record for this repo is [UNIFIED_STATE.md](UNIFIED_STATE.md) (on branch `claude/agent-work-import` until its record PR merges, then `main`). The log below is kept as history only; its "Open work" list is out of date.

Running log of agent work on this repo: what was done, the evidence, and what is
next. Newest entry first. Public repo: no private details, hostnames or account
identifiers here.

## Open work (30 Nov 2026)

- Draft PRs waiting for review: #7 (release workflow and v1 tags), #12 (SHA pins and
  zizmor), #13 (Actions minutes report). Pipeline PRs: `claude/pipeline-ops-automation` (at its size cap) and
  `claude/pipeline-ops-automation-2`, stacked on it.
- Ready idea-feed items not yet taken: #11 OpenSSF Scorecard, #15 hash-pinned Python tools (touches the same lines
  as #12, so best after it merges).
- CI waiting for next billing cycle: tests and ruff are run locally in each session.

## Human decision pending

- None open. #16 alerts were built off by default (30 Nov); turning them on is
  Tom's step (install the ntfy app, set the topic secret and repo variable).

## Log

### 2026-11-30 22:22 AEDT: phone alerts on failure, off by default (#16)

- Decided 30 Nov: ntfy.sh with a private topic, behind a switch that is off by
  default; no private data in alerts.
- Added `scripts/notify_failure.py` (stdlib POST; sends nothing unless enabled and a
  topic is set; topic never printed; text cleaned, https only), reusable
  `notify-failure.yml`, `examples/notify-failure.yml`, `docs/ALERTS.md` with the
  steps to turn it on. Alerts name only repo, workflow and run link, and only for a
  repo known to be public; otherwise "A workflow run failed. Check GitHub Actions."
- Evidence: unit tests 84 pass (9 new); ruff clean; YAML parses. Nothing was sent to
  ntfy from this session.
- Next: #11 Scorecard (needs a verified scorecard-action release), #15 after #12.

### 2026-11-30 22:20 AEDT: run CI locally with act (#10)

- Added `scripts/run_ci_locally.sh` (runs `ci.yml` jobs with act; lint and test by
  default, `--all`, named jobs, `--dry-run`; token passed through the environment),
  `.actrc` (runner image, amd64, offline action cache) and `docs/LOCAL_CI.md` with
  which jobs work locally and why the self-call jobs need the commit pushed first.
- Evidence: unit tests 75 pass (4 new, including a check that every job the script
  knows exists in `ci.yml`); `bash -n` and ruff clean. act itself not run here (no
  Docker in this session).
- Next: #11 OpenSSF Scorecard (needs a pinned scorecard-action release checked
  against its repo), #15 after #12 merges.

### 2026-11-30 22:18 AEDT: fleet adoption report (#6)

- Added `scripts/fleet_adoption.py` (stdlib): reads each repo's `.github/workflows`
  through the contents API (not code search, so private repos and fresh pushes count),
  lists calls to the shared workflows with the pinned ref (main, branch, tag, SHA),
  flags jobs whose `ops-ref` doesn't match the pin (only for workflows that take
  `ops-ref`), and flags files named like a shared workflow that don't call it.
- Added reusable `fleet-adoption.yml`, README entries, M-04 bullet, CI smoke run.
- Evidence: unit tests 71 pass (12 new); ruff clean; live run against one public
  repo of the account returned "no shared workflows" as expected.
- Next: #11 OpenSSF Scorecard, or #10 local runs with act.

### 2026-11-30 22:16 AEDT: scheduled workflow health (#14)

- Added `scripts/workflow_health.py` (stdlib): lists each repo's workflows, reports
  any in `disabled_inactivity`, flags scheduled workflows in public repos with no
  push for 45+ days (days left before GitHub's 60-day cut-off), and re-enables with
  `--enable`. Text, Markdown and JSON output.
- Added reusable `workflow-health.yml`, README entries, monthly task M-04 (M-03 is
  taken by #13), and a CI smoke run.
- Evidence: `python -m unittest discover -s tests -t .` 59 pass (15 new);
  `ruff check` and `ruff format --check` clean; live run against this repo
  without a token returned no findings. actionlint not run in this session.
- Next: #6 fleet adoption report.
