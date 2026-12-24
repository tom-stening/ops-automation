# ops-automation

Shared GitHub Actions workflows and scripts for the day-to-day upkeep of every
repo in the business. Each repo calls these workflows instead of keeping its own
copy, so a fix here reaches all of them.

This repo is meant to be **public**. It holds tooling only: no business data,
customer data, credentials or internal documents. Repo-specific settings live in
each calling repo.

## Workflows

| Workflow | What it does | Suggested cadence | Caller permissions |
| --- | --- | --- | --- |
| [`triage-emails.yml`](.github/workflows/triage-emails.yml) | Files CI-failure emails (`emails/git_issues/unresolved/*.msg`) into `docs/KNOWN_ISSUES.md`, moves them to `in_progress/` and commits the result | Daily and on push | `contents: write` |
| [`python-ci.yml`](.github/workflows/python-ci.yml) | Standard Python CI: install, lint, format check, type check and tests across several Python versions | Every push and PR | `contents: read` |
| [`dependency-audit.yml`](.github/workflows/dependency-audit.yml) | Installs the Python project in a clean virtualenv, runs `pip-audit` on what was installed (task W-01), lists each dependency's licence (Q-03) and saves a CycloneDX SBOM | Weekly | `contents: read` |
| [`secret-scan.yml`](.github/workflows/secret-scan.yml) | Scans git history with gitleaks for committed credentials | Every push and PR, full history weekly | `contents: read` |
| [`maintenance-reminder.yml`](.github/workflows/maintenance-reminder.yml) | Opens the period's checklist issue from [`MAINTENANCE_CADENCE.md`](docs/MAINTENANCE_CADENCE.md) | Monthly and quarterly | `contents: read`, `issues: write` |
| [`polyglot-assessment.yml`](.github/workflows/polyglot-assessment.yml) | Profiles the language mix and CPU-heavy Python functions and opens the quarterly review issue | Quarterly | `contents: read`, `issues: write` |
| [`workflow-health.yml`](.github/workflows/workflow-health.yml) | Reports scheduled workflows GitHub disabled for inactivity, and public repos close to the 60-day cut-off, and workflows failing on the default branch; can re-enable disabled ones | Monthly, from an active repo | `contents: read`, `actions: read` (`actions: write` to re-enable) |
| [`fleet-adoption.yml`](.github/workflows/fleet-adoption.yml) | Lists which repos call the shared workflows and at what ref, `ops-ref` mismatches, and repos keeping their own copy | Monthly | `contents: read` |
| [`notify-failure.yml`](.github/workflows/notify-failure.yml) | Phone alert through ntfy when a job fails. **Off by default**; see [`docs/ALERTS.md`](docs/ALERTS.md) | Last job, `if: failure()` | `contents: read` |
| [`scorecard.yml`](.github/workflows/scorecard.yml) | Runs OpenSSF Scorecard on the repo's settings (branch protection, token permissions, pinned actions, reviews) and lists the lowest checks with how to fix each; can open one issue when the score is under a target | Quarterly (Q-01) | `contents: read`, `actions: read`, `issues: write` |

## Using them in a repo

1. Copy [`examples/ops.yml`](examples/ops.yml) to `.github/workflows/ops.yml`,
   set `hot-path-dir` to the repo's main package folder, and delete the jobs it
   doesn't need.
2. Copy [`examples/secret-scan.yml`](examples/secret-scan.yml) to
   `.github/workflows/secret-scan.yml`.
3. For a Python repo, copy [`examples/python-ci.yml`](examples/python-ci.yml) to
   `.github/workflows/ci.yml` and set its commands.
4. Optional: add `.github/polyglot-assessment.json` to describe the repo's
   performance profile (see [`examples/polyglot-assessment.json`](examples/polyglot-assessment.json)).
5. Optional: copy [`examples/pre-commit-config.yaml`](examples/pre-commit-config.yaml)
   to `.pre-commit-config.yaml` and run `pre-commit install`, so gitleaks, ruff
   and zizmor also run before each commit, with the same versions as CI. See
   [`docs/PRE_COMMIT.md`](docs/PRE_COMMIT.md).

Workflows that run scripts check this repo out into `.ops-automation/`, so it
must be readable by the calling repo's `GITHUB_TOKEN`. Keep it public, or, while
it is private, allow access under *Settings → Actions → General → Access*.

### Inputs

Every input is optional unless marked required.

**triage-emails.yml**: `ops-ref` (default `main`), `python-version` (`3.12`).
Output `changed` is `'true'` when it committed something. Runs one at a time per
branch and rebases and retries if the branch moved during the run.

**python-ci.yml**: `python-versions` (JSON list, default
`["3.11", "3.12", "3.13"]`), `working-directory` (`.`), `install-command`
(`pip install -e ".[dev]"`), `lint-command` (`ruff check .`), `format-command`
(empty), `typecheck-command` (empty), `test-command` (`pytest`),
`timeout-minutes` (`20`). Pass an empty string to skip a step.

**dependency-audit.yml**: `install-command` (default `pip install -e .`, runs
inside the project virtualenv), `working-directory` (`.`), `python-version`,
`ignore-vulns` (space-separated IDs; record the reason in KNOWN_ISSUES),
`fail-on-vulnerability` (`true`), `licence-report` (`true`), `licence-fail-on`
(semicolon-separated licence names that fail the job, e.g. `GPL;AGPL`; empty
reports only), `ops-ref` (default `main`), `pip-audit-version` and
`pip-licenses-version` (empty by default: pip-audit and pip-licenses come from
the hash-locked [`requirements/audit-tools.txt`](requirements/audit-tools.txt);
naming a version installs it without hash checking and warns). Findings and the
licence table go to the job summary.

Its `sbom` input (default `true`) also saves the audited packages as a
CycloneDX JSON SBOM in the `sbom-cyclonedx` artifact (`sbom-cyclonedx-<folder>`
when `working-directory` isn't the repo root), kept for `sbom-retention-days`
(`30`).

**secret-scan.yml**: `full-history` (default `false`: only the commits in the
push or pull request), `gitleaks-version` and `gitleaks-sha256` (the download is
checksum-verified; change both together). False positives go in the calling
repo's `.gitleaksignore` (one fingerprint per line, shown in the job summary).

**maintenance-reminder.yml**: `cadence` (**required**: `weekly`, `monthly` or
`quarterly`), `cadence-file` (a cadence document in the calling repo; default is
the shared one here), `labels` (`maintenance`), `assignee`, `ops-ref`. It does
nothing if an issue with the same title already exists, open or closed.

**polyglot-assessment.yml**: `hot-path-dir` (`.`), `config-file` (default
`.github/polyglot-assessment.json` if present), `open-issue` (`true`; when false
the report only goes to the job summary), `ops-ref`, `python-version`.

**workflow-health.yml**: `owner` (check every repo of this account), `repos`
(space-separated `owner/name`; default the calling repo), `stale-days` (`45`),
`enable` (`false`), `fail-on` (`disabled`, `any` or `none`), `ops-ref`,
`python-version`, and an optional `token` secret that can read the other repos'
workflows. A quiet repo's own monthly job is disabled with everything else, so
call it from a repo that stays active, or run the script locally.

**fleet-adoption.yml**: `owner` (**required**), `strict` (`false`; fail on any
mismatch or local copy), `ops-ref`, `python-version`, and an optional `token`
secret with "Contents: read" on the account's repos (without it only public
repos are read).

**notify-failure.yml**: `enabled` (`false`; pass
`${{ vars.OPS_NOTIFY_ENABLED == 'true' }}`), `detail` (`auto`, `link` or
`minimal`), `server` (default ntfy.sh), `ops-ref`, `python-version`; secrets
`ntfy-topic` and optional `ntfy-token`. Copy the job from
[`examples/notify-failure.yml`](examples/notify-failure.yml).

**scorecard.yml**: `min-score` (default `0`: never open an issue; e.g. `7`
opens or updates one open issue while the score is under 7), `lowest` (`5`
checks listed), `labels` (`maintenance,security`), `ops-ref`, `python-version`.
Optional secret `repo-token`: a read-only token that can see branch protection;
with the default `GITHUB_TOKEN` the Branch-Protection check shows as not scored.
Results stay in the run; nothing is published to the Scorecard API. Output
`score`.

### Versions

Callers can use `@main` (always latest) or pin a release tag such as `v1`
for stability: change the ref after `@` in each `uses:` line **and** set
`ops-ref: v1`, so the scripts come from the same release as the workflow.
`v1` moves forward with backward-compatible changes; a breaking change to any
input gets `v2`.

Releases are cut by running the [`release.yml`](.github/workflows/release.yml)
workflow from `main` (*Actions → Release → Run workflow*). Leave the version
empty and it picks one from the changes since the last release: a minor
release (`1.1.0`) for a new workflow, input, output, secret or script, a patch
otherwise, and a new major for a breaking change. Tick *dry run* to see the
version and reasons without releasing. It creates the tag `v1.1.0`, moves `v1`
to the same commit and publishes a GitHub release with generated notes.
Until then, callers on `@v1` don't get what has merged to `main`; CI on
`main` posts a notice with the suggested version whenever that is the case. It refuses a version that is
not newer than the last release, and a `1.x` release whose workflow inputs,
outputs or secrets changed in a way that breaks callers (an input removed,
renamed, retyped or newly required). CI flags such changes on pull requests.
Check by hand with:

```bash
python scripts/release_check.py breaking          # changes since the latest release
python scripts/release_check.py check-version 1.1.0
python scripts/release_check.py next              # suggested next version and why
```

## Scripts

All scripts use the Python standard library only (3.11 or newer) and can be run
locally against any repo. Run them from a checkout of this repo: the scripts that
call the GitHub API share `scripts/github_api.py` (token lookup, https-only
requests, pagination), so copying one script on its own won't work.

```bash
OPS_REPO_ROOT=../RuleSet python scripts/triage_emails.py --dry-run
python scripts/triage_emails.py --repo-root ../RuleSet resolve KI-011 --note "Fixed in #42"
python scripts/polyglot_assess.py --repo-root ../RuleSet --hot-path-dir ruleset
python scripts/maintenance_issue.py quarterly --format markdown
python scripts/release_check.py breaking --base v1.0.0
python scripts/scorecard_report.py scorecard.json --lowest 5 --min-score 7
python scripts/backup_repos.py --dest /path/to/encrypted/backup --owner my-user
python scripts/workflow_health.py --owner my-user            # add --enable to switch them back on
python scripts/fleet_adoption.py --owner my-user --format markdown
python scripts/actions_usage.py schedules --repo-root ../RuleSet
python scripts/actions_usage.py billing --user my-user
```

`actions_usage.py` shows where Actions minutes go. `schedules` lists every
`cron:` in a repo's workflows with its runs per month and flags any that run
more than once a day (each run on a private repo bills at least a minute, even
with nothing to do). `billing` reads the month's billing usage and lists
minutes and cost by repository, with a month-end projection; its token needs
the "Plan: read" account permission.

`backup_repos.py` keeps a copy of every repository (all refs, plus issues,
pull requests and releases as JSON) outside GitHub and proves each copy restores.
It runs on your own machine rather than in Actions; see
[`docs/BACKUP.md`](docs/BACKUP.md).

## Developing

```bash
pip install --require-hashes --no-deps -r requirements/ci-tools.txt  # ruff and zizmor
python -m unittest discover -s tests -t .   # unit tests, no dependencies
ruff check . && ruff format --check .        # lint (ruff 0.17)
scripts/run_ci_locally.sh                    # ci.yml in Docker with act
zizmor --offline .                           # workflow security audit
```

`pre-commit install` runs gitleaks, ruff and zizmor on each commit, from this
working tree ([`.pre-commit-config.yaml`](.pre-commit-config.yaml)); see
[`docs/PRE_COMMIT.md`](docs/PRE_COMMIT.md).

When Actions minutes run out, run CI locally before merging: see
[`docs/LOCAL_CI.md`](docs/LOCAL_CI.md).

CI ([`ci.yml`](.github/workflows/ci.yml)) runs the tests on Python 3.11 to 3.13,
ruff, actionlint, [zizmor](https://docs.zizmor.sh/) and calls the shared python-ci,
secret-scan, polyglot and dependency-audit workflows on this repo the way a
calling repo would.

Every repo runs these workflows, so the actions they use are pinned to a full
commit SHA with the version in a comment (`actions/checkout@<sha> # v5.1.0`).
A moved or hijacked tag upstream then can't change what runs. Dependabot
updates the SHA and the comment together, after a 7-day cooldown. zizmor fails
CI on an unpinned action, template injection, over-broad permissions and
similar mistakes; deliberate exceptions carry a `# zizmor: ignore[...]` comment
saying why, and repo-wide settings live in [`.github/zizmor.yml`](.github/zizmor.yml).

The Python tools the workflows install from PyPI (pip-audit, pip-licenses,
ruff, zizmor) come from hash-locked files in [`requirements/`](requirements/README.md),
installed with `pip install --require-hashes`, so a re-uploaded or tampered
package file fails the install instead of running in every repo.

## Related repos

- **RuleSet**: the governance engine, and the origin of these scripts.
- **company-records**: the business's own policies and registers, checked by RuleSet.

See [`docs/MAINTENANCE_CADENCE.md`](docs/MAINTENANCE_CADENCE.md) for the weekly,
monthly and quarterly routine, and [`SECURITY.md`](SECURITY.md) to report a problem.

## Licence

[MIT](LICENSE).
