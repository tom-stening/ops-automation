# Maintenance cadence (all repos)

_Document type: Recurring maintenance cadence_
_Status: Active_
_Last updated: 2026-12-01_

## Purpose

Define the repeating maintenance tasks that keep every repo secure, accurate,
and operationally reliable.

The shared workflows in this repo automate the routine:

- `dependency-audit.yml` runs W-01 every week and lists dependency licences for Q-03.
- `secret-scan.yml` checks every push and pull request for committed credentials.
- `scorecard.yml` scores each repo's security settings for Q-01 (OpenSSF Scorecard).
- `maintenance-reminder.yml` opens a checklist issue each month and quarter, built
  from the **Weekly**, **Monthly** and **Quarterly Tasks** sections below. Keep
  those headings, and write each task as a `- ` bullet so it becomes a checkbox.

A repo can use its own copy of this file by passing `cadence-file` to
`maintenance-reminder.yml`.

---

## Cadence Overview

| Trigger | Scope | Est. effort | Owner |
|---|---|---|---|
| **Weekly** | Dependency vulnerability scan | 30 min | Maintainer |
| **Monthly** | Dependency and accuracy review | 2 hours | Maintainer |
| **Quarterly** | Architecture review, AI output audit, compliance check | half day | Maintainer |

---

## Weekly Tasks

### W-01 — Dependency Vulnerability Scan

Automated by `dependency-audit.yml`. To run it by hand in the project's virtualenv:

```bash
pip freeze --exclude-editable > /tmp/frozen.txt
pip-audit --requirement /tmp/frozen.txt --no-deps --disable-pip
```

- Patch any finding with CVSS ≥ 7.0 within 72 hours.
- Log lower-severity findings in `docs/KNOWN_ISSUES.md` or `KNOWN_ISSUES.md`.

---

## Monthly Tasks

### M-01 — Dependency and Accuracy Review

- Update unpinned dev dependencies where safe.
- Review any domain-specific data sources (APIs, databases, reference data) for
  freshness and correctness.
- File issues for any outdated data sources before the next release.
- If `python scripts/release_check.py next` suggests a version, run *Actions → Release*
  so repos pinned to `@v1` get what has merged since the last release.

### M-02 — Off-GitHub Backup

- Run `scripts/backup_repos.py` and copy the new set to the second location (see `docs/BACKUP.md`).

### M-03 — Actions Minutes Review

- Run `python scripts/actions_usage.py billing --user <account>` and check the
  month-end projection against the plan's included minutes.
- Run `python scripts/actions_usage.py schedules` in each repo with the highest
  usage, and move any schedule that runs more than daily to a push or daily trigger.

### M-04 — Scheduled Workflow Health and Adoption

- Run `scripts/workflow_health.py --owner <account>` (or the shared `workflow-health.yml` from an active repo).
- Re-enable any workflow GitHub disabled for inactivity (`--enable`), and push to any public repo the report lists as at risk.
- Fix, or turn off, any workflow the report lists as failing on the default branch. Runs blocked by a billing lock also count as failed; those clear with the next billing cycle.
- Run `scripts/fleet_adoption.py --owner <account>` and fix any `ops-ref` mismatch or local copy of a shared workflow.

---

## Quarterly Tasks

### Q-01 — Architecture and Compliance Review

- Review the main architecture and foundation documentation for accuracy.
- Confirm open issues are triaged.
- Read the OpenSSF Scorecard summary from `scorecard.yml` and fix, or record why
  not, each check scoring under 5 (token permissions, pinned actions, branch protection).
- Download the latest `sbom-cyclonedx` artifact from `dependency-audit.yml` on the
  default branch and keep it with the review as the record of what ran in production.

### Q-02 — AI Output Verification Audit

Review all agent-assisted or agent-generated code and documentation merged in the
quarter.

- Run static type checking on the full codebase; confirm zero new errors.
- Run the test suite and confirm coverage did not regress; flag AI-generated
  modules with insufficient coverage.
- Spot-check domain-specific claims in generated code and documentation: verify
  at least three constants, formulas, or citations against their authoritative source.
- Review generated code in high-risk categories (see `.github/copilot-instructions.md`)
  for the specific verification requirements.
- Log findings in `docs/archive/AI_AUDIT_<YYYY-MM>.md` and move unresolved
  issues to the backlog.

**Reference**: `.github/copilot-instructions.md` for the full AI verification policy.

### Q-03 — Dependency and Licence Audit

- Full dependency vulnerability scan.
- Review all dependency licences for compatibility.

### Q-04 — Release Hardening Review

- Confirm all P1 and P2 issues are resolved or have accepted-risk justification.
- Update `KNOWN_ISSUES.md` or `docs/KNOWN_ISSUES.md`.
- Tag the quarterly release candidate and run the full CI suite.
- Rotate any credential that is due, and confirm the secret scan is green.

### Q-05 — Backup Restore Check

- Run `scripts/backup_repos.py --verify` on the newest set in the second backup location, and restore one repo from its bundle (see `docs/BACKUP.md`).
