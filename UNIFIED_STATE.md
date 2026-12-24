# Unified state: ops-automation

Last updated 25 Dec 2026 by Claude. The one shared record of work done by every agent (Codex, Gemini, ChatGPT, Claude), the decisions made and the outstanding work. Read it first; build on it, don't redo it.

Repo: tom-stening/ops-automation. This file was started on branch claude/agent-work-import (draft PR "Unified state for every agent").

## Value hierarchy (resource priority)

Tier C (Maintain), score 51/100: works and chains at Green only, verify-only at Amber, paused at Red. (copy of tom-stening/agent_coordinator resources/hierarchy.json on branch claude/project-thread-qb41hm, and its ResourcePlan.md, as of 2026-12-16; read the source for the current tier)

## Goal
Shared GitHub Actions workflows and scripts for the upkeep of every repo in the business, so one fix reaches all of them.

## What has been done (everywhere)
- Codex: one 26 Nov setup chat that only states the repository and checkout; no other Codex work found in the full history pass.
- Gemini: nothing project-specific.
- ChatGPT: nothing project-specific.
- Claude: Pipeline PRs #17 (scheduled workflow health and fleet adoption reports, issues #14 and #6) and #18 (run CI locally with act, #10; phone alerts via ntfy, #16, off by default). Idea-feed PRs #7, #12, #13 are open.
- Gemini (chat "Outlook Email to WSL File Save", read 1 Dec): designed the Windows-side half of email triage. It's a pywin32 Python poller, started at logon by Task Scheduler. It saves each email in an Outlook Inbox/GitHub/<repo> subfolder into that repo's git_issues/{unresolved,resolved} folder in WSL, and skips repos that aren't cloned. It shortens filenames to stay under MAX_PATH and saves to Temp first, then moves into WSL, to avoid COM SaveAs failures. scripts/triage_emails.py here consumes those files. The Windows script lives on the desktop, not in this repo.

## Decisions already made
- Phone alerts are built but off by default; turning them on is Tom's step (coordinator, 30 Nov).

## Outstanding work (one list, all sources)
- [x] Get PRs #7, #12, #13, #17 and #18 reviewed. Claude reviews on all five say ready to merge; merge order #7, #12, #13, then #17, then #18 retargeted to main. Merged 1 Dec on Tom's go-ahead (squash, in that order).
- [x] #11 OpenSSF Scorecard workflow: PR #20 (https://github.com/tom-stening/ops-automation/pull/20).
- [x] #15 hash-pin the Python tools: PR #22 (https://github.com/tom-stening/ops-automation/pull/22).
- [x] Get PR #22 (hash-pinned Python tools) reviewed. Claude review 1 Dec says ready to merge (https://github.com/tom-stening/ops-automation/pull/22#issuecomment-7291551425); main merged in, checks clean locally.
- [x] Get PR #26 (#23, suggest the next release version) reviewed. Claude review 1 Dec says ready to merge, with two optional nits (https://github.com/tom-stening/ops-automation/pull/26#issuecomment-7299055715).
- [x] #24 publish an SBOM from the dependency audit: PR #27 (https://github.com/tom-stening/ops-automation/pull/27).
- [x] Get PR #27 (SBOM) reviewed. Claude review 1 Dec; merged 1 Dec on Tom's go-ahead.
- [x] #25 ship pre-commit hooks so checks run before a push: PR #31 (https://github.com/tom-stening/ops-automation/pull/31).
- [x] PR #31 (pre-commit hooks) merged 1 Dec on Tom's go-ahead (squash, 4629d47).
- [x] v1.2.0 published 1 Dec from Tom's desktop via Remote Control, on Tom's request (https://github.com/tom-stening/ops-automation/releases/tag/v1.2.0); v1 now points at it (4629d47).
- [x] v1.1.0 published 1 Dec by Tom (https://github.com/tom-stening/ops-automation/releases/tag/v1.1.0); v1 now points at it (0c10fc6).
- [x] Get PR #20 (Scorecard) reviewed. Claude review 1 Dec says ready to merge after fixing the results path (https://github.com/tom-stening/ops-automation/pull/20#issuecomment-7282078541).
- [x] #4 v1.0.0 released 1 Dec by Tom (https://github.com/tom-stening/ops-automation/releases/tag/v1.0.0); v1 now points at it. #5 and #9 overlap #12 and #13.
- [x] Review Dependabot PR #32 (actions/upload-artifact v6.0.0 to v7.0.2 in dependency-audit.yml). Claude review 7 Dec says ready to merge (https://github.com/tom-stening/ops-automation/pull/32#issuecomment-7472070409). Merged 7 Dec on Tom's go-ahead (squash, 7ef72a1).
- [x] DEDUP-1 One source of truth, priority low (Tom, 7 Dec 2026). Rule: P9 in tom-stening/agent_coordinator practices/AgentPractices.md; audit: practices/dedup-audit-2026-12-07.md (branch claude/project-thread-bwj2bz, PR #20). Give each fact one home; other places link to it, or carry a marked copy `(copy of <source> as of <date>)`. In this repo: (a) Records: PROJECT_HANDOFFS.md beside UNIFIED_STATE.md. Keep UNIFIED_STATE.md as the only live record; turn the others into one-line pointers or archive them with a date. (b) Code and data: actions_usage, backup_repos, fleet_adoption and workflow_health repeat the same GitHub API helper. (c) Restated facts: none found. Link to one pricing or business file instead. (d) In this file: shrink the Value hierarchy block to the tier line marked as a copy of resources/hierarchy.json, the Business analysis block to verdict, score and link, and mark the 'How every agent uses this file' section as a copy of Protocol.md (the 28 copies have drifted into 13 versions). Confirm each finding before changing it. Code fixes go in a draft PR; record-only changes go here. Progress 16 Dec: (a) done, PROJECT_HANDOFFS.md archived with a pointer here; (b) done in draft PR #35 (https://github.com/tom-stening/ops-automation/pull/35); (c) nothing to do; (d) Value hierarchy and Business analysis blocks shrunk. Left: marking 'How every agent uses this file' as a copy of Protocol.md waits until Protocol.md holds that section (checked 16 Dec: it doesn't), which is agent_coordinator work. Done 21 Dec: agent_coordinator draft PR #26 (https://github.com/tom-stening/agent_coordinator/pull/26) adds that section to Protocol.md, and the section below is marked as its copy.
- [x] Review PR #35 (shared GitHub API helper for the scripts, DEDUP-1 b). CI green; squash-merged 16 Dec on Tom's go-ahead (5778c31).
- [ ] HG-1 HostGauge: CI on main has been red since May. The stress tests run in a hardcoded home folder, and newer ruff releases check many more rules by default. Fix both and update the action pins. (claimed: claude-pipeline, 2026-12-25)
- [ ] WS-1 WslSentinel: the installed `wsl-system-guard` command crashes on start, repos stay marked "critical" after pressure ends, the cooldown hides a warning turning critical, one unwritable repo stops the daemon, and events.jsonl grows without limit. Fix and test each. (claimed: claude-pipeline, 2026-12-25)
- [ ] HG-2 HostGauge: the documented Polars demo crashes in its first phase. (claimed: claude-pipeline, 2026-12-25)
- [ ] OPS-1 Report repos whose default-branch CI is red. HostGauge's was red for seven months unnoticed, because workflow_health.py only looks at disabled schedules. (claimed: claude-pipeline, 2026-12-25)

## Business analysis (1 Dec 2026)

Not for commercialisation; commercial score 42/100 (internal tooling). Full analysis and ranking: tom-stening/agent_coordinator analysis/BusinessAnalysis-2026-12-01.md (branch claude/project-thread-22l3ve).

## Folded projects (23 Dec 2026)

Tom folded these projects into this one on 23 Dec 2026. Their repos stay as they are, with a README note pointing here. No code was moved. Start new work on them here, as an item in this record. Status comes from each repo's own docs and file list; nothing was re-run.

- **HostGauge** (tom-stening/HostGauge, public, formerly runtime-guard): Python library with no dependencies that says whether memory pressure comes from your own process or from the rest of the host. It has a CLI, a pytest guard and WSL 2 helpers. Its May 2026 gap analysis calls it pilot-ready, with 868 tests. Open: Polars, Dask and Ray integrations, fleet automation, and benchmarks. Many other repos carry or refer to this guard, so check them before changing its interface.
- **WslSentinel** (tom-stening/WslSentinel, public, formerly wsl-system-guard): user-level systemd service that watches memory and swap across WSL and signals each git repo through `.git/wsl-system-guard-state.json` and an optional `.wsl-system-guard-action` hook. Small and standalone, one test file. It overlaps with HostGauge: the service watches the host, the library watches one process.

## Handoffs
One dated line per pass, newest last: who, what changed, what comes next.
- 2026-11-30 Claude: created this file from the full Codex, Gemini and ChatGPT history pass and the repo; next is the first unclaimed item above.
- 2026-12-01 01:14 Claude pipeline: confirmed all five open PRs have ready-to-merge reviews; pinned checkout/setup-python by SHA in the new workflows on #17 and #18 so #12's zizmor check passes whichever merges first; opened #20 for the Scorecard workflow (#11). Next: review #20. #15 waits on #12 merging; #4 needs Tom to merge #7 and run Release with 1.0.0.
- 2026-12-01 01:38 Claude: on Tom's go-ahead merged #7, #12, #13, #17 and #18 (merged main into #17 and #18 first, keeping both sides; tests, ruff, zizmor clean). Merged main into #20. Release v1.0.0 waits on Tom's OK to move the v1 tag by hand. A Scorecard repo-token needs Tom to create a token.
- 2026-12-01 01:53 Claude pipeline: opened #22 for #15 (pip-audit, pip-licenses, ruff and zizmor install from hash-locked requirements/ files with --require-hashes; Dependabot pip ecosystem added; old version inputs still work, unhashed with a warning). Reviewed #20 and fixed a bug (Scorecard's Docker container couldn't write to runner.temp, so results now go in the workspace); ready to merge. Next: review #22. #4 still needs Tom to publish v1.0.0 locally; Scorecard repo-token needs Tom.
- 2026-12-01 02:03 Claude: Tom published v1.0.0 and moved v1 to main (88a701b); verified on GitHub. Tom set up the Scorecard token. Next: #20 is reviewed and ready; #15 is unblocked.
- 2026-12-01 02:05 Claude: merged #20 (Scorecard) to main on Tom's go-ahead. v1/v1.0.0 predate it, so callers on @v1 get scorecard.yml only after the next release (1.1.0). Next: review #22 (#15).
- 2026-12-01 07:50 Claude pipeline: reviewed #22 (ready to merge; merged main into it cleanly; 123 tests, ruff, zizmor clean; hash-locked installs work on 3.11 and 3.13; both install paths of the audit-tools step checked). Note: ops-ref defaults to main, so @v1 callers read the lock from main. Added open issues #24, #25 and PR #26 to the list. Next: review #26, then #24. #22 needs Tom to merge.
- 2026-12-01 13:52 Claude pipeline: reviewed #26 (ready to merge; 129 tests and ruff clean, release step simulated, suggests v1.1.0). Opened #27 for #24: dependency-audit saves a CycloneDX SBOM artifact (inputs sbom, sbom-retention-days), and it merges cleanly with #22 and #26. Next: review #27, then #25. #22 and #26 are ready for Tom to merge.
- 2026-12-01 14:10 Claude: on Tom's go-ahead squash-merged #22 (hash-pinned tools) and #26 (next-version suggestion) to main, after testing them together (tests, ruff clean). Merged main into #27, which is clean, and suggests v1.1.0. Next: review #27, then #25. Releasing v1.1.0 is Tom's step.
- 2026-12-01 17:30 Claude: on Tom's go-ahead squash-merged #28 (checkout v7.0.1, setup-python v7.1.0, scorecard-action v2.6.0; SHAs checked against upstream tags), #29 (ruff 0.17.6, zizmor 1.33.1) and #27 (SBOM, with two stale checkout pin comments fixed). main 60af609 passes check-version 1.1.0. Release v1.1.0 needs Tom: this session can't push tags or create releases. Next: #25.
- 2026-12-01 17:59 Claude: verified Tom's v1.1.0 release; v1 and v1.1.0 both point at main 0c10fc6. Next: #25.
- 2026-12-01 19:53 Claude pipeline: opened #31 for #25 (.pre-commit-hooks.yaml with ops-gitleaks, ops-ruff-check, ops-ruff-format, ops-zizmor; tools come from the hash-locked ci-tools.txt and a sha256-checked gitleaks, same versions as CI; this repo runs them too). 145 tests, ruff, zizmor clean; checked end to end with pre-commit 4.7.0. Branch rolled to claude/pipeline-ops-automation-6 since -1 to -5 are merged. Next: review #31. Needs Tom: merge #31, then release v1.2.0.
- 2026-12-01 21:15 Claude: on Tom's go-ahead squash-merged #31 to main (4629d47; same head as the local test run, CI billing-locked). check-version 1.2.0 passes. This session can't create releases (403), so v1.2.0 is being cut from Tom's desktop via Remote Control, following release.yml step for step. Next: verify v1.2.0 and v1 point at 4629d47.
- 2026-12-01 21:30 Claude: verified v1.2.0 release; v1 and v1.2.0 both point at main 4629d47, so @v1 callers now get the pre-commit hooks. Releases from Tom's desktop are a per-release exception Tom approves, not a pipeline default. Open list is empty; next pipeline run should pick from new issues.
- 2026-12-07 15:58 Claude pipeline: first run after the usage pause (Green, tier C). No open issues. Reviewed Dependabot PR #32 (upload-artifact v7.0.2): SHA matches the upstream tag, inputs unchanged in v7, 145 tests, ruff and zizmor clean locally; ready to merge. Needs Tom: merge #32 (a release then carries it to @v1). Next: open list is empty again; pick from new issues.
- 2026-12-07 15:56 Claude: on Tom's go-ahead squash-merged #32 (7ef72a1), then this record PR #33 (CI billing-locked; local checks clean). @v1 callers get upload-artifact v7.0.2 after the next release, which is Tom's step. Next: pick from new issues.
- 2026-12-07 18:10 AEDT Claude (dedup thread): added DEDUP-1 (one source of truth) from the 7 Dec duplication audit. Any agent may claim it; the next pipeline pass can take it.
- 2026-12-07 19:58 AEDT Claude pipeline: level Amber (25% weekly, about 17 points ahead of pace), tier C, so verify-only: no new items, no chaining. Reviewed PR #30 (business analysis record): merges cleanly, but its handoff line sits under Standing rules and its block is longer than DEDUP-1 allows; fixes suggested (https://github.com/tom-stening/ops-automation/pull/30#issuecomment-7476743455). Needs Tom: fix or close #30. Next: DEDUP-1 when the level is Green.
- 2026-12-01 Claude (Agent Coordinator thread "Rank projects by commercial potential"): added the Business analysis section (commercial score, verdict, market, costs, risks). Record only; no code changed. Next: Tom reads the ranked summary in agent_coordinator analysis/BusinessAnalysis-2026-12-01.md.
- 2026-12-08 02:05 AEDT Claude: on Tom's go-ahead merged #30 (business analysis) into this branch and moved its handoff line here from Standing rules; squash-merging this record PR to main next. Next: DEDUP-1 when the level is Green.
- 2026-12-16 07:55 AEDT Claude pipeline: Green (21% weekly), tier C. DEDUP-1: opened draft PR #35 (scripts/github_api.py replaces 4 copies of find_token and 3 of the request/pagination code and list_owner_repos; 151 tests, ruff, zizmor clean locally); archived PROJECT_HANDOFFS.md with a pointer here; shrank the Value hierarchy and Business analysis blocks to marked copies. Next: review #35; the Protocol.md copy marker waits on agent_coordinator.
- 2026-12-16 15:45 AEDT Claude: on Tom's go-ahead squash-merged #35 (5778c31; also fixes the actionlint SC2016 lint failure that was red on main), then this record PR #36. @v1 callers get the shared helper after the next release, which is Tom's step. Next: the DEDUP-1 Protocol.md marker, once agent_coordinator's Protocol.md holds that section.
- 2026-12-21 05:15 AEDT Claude pipeline: first run after the usage pause (reading stale, so Green per the run rules; tier C). No open issues or PRs, and the only open item (DEDUP-1 Protocol.md marker) still waits: agent_coordinator's Protocol.md has no 'How every agent uses this file' section yet. Verified main f285b5b: 151 tests, ruff and zizmor clean locally, CI green; v1.3.0 (16 Dec) is out and v1 points at main. Next: pick from new issues; nothing needs Tom.
- 2026-12-21 11:42 AEDT Claude: on Tom's ask, finished DEDUP-1. Opened agent_coordinator draft PR #26 putting the shared-record rules in Protocol.md (needs Tom: merge it, as main merges there are his), marked this file's 'How every agent uses this file' section as a copy of it, and ticked DEDUP-1. Next: other projects' records can be refreshed from Protocol.md once #26 merges.
- 2026-12-22 07:55 AEDT Claude pipeline: level Amber, tier C, so verify-only: no new items, no chaining. No open items, issues or PRs apart from record PR #38, which merges cleanly. 151 tests, ruff and zizmor clean locally; v1 and v1.3.0 both point at main f285b5b. Still waiting: agent_coordinator PR #26 (needs Tom to merge). Next: pick from new issues when the level is Green.
- 2026-12-22 08:55 AEDT Claude: on Tom's go-ahead merged agent_coordinator PR #26 (2d97b60), so Protocol.md on main there now holds the shared-record rules and this file's copy points at a live source. Next: other projects' records can be refreshed from it; pick from new issues here when the level is Green.
- 2026-12-23 AEDT Claude (Agent Coordinator thread "Decide which projects to combine or pin"): added the "Folded projects" section after Tom approved it. Record only, no code changed.
- 2026-12-24 07:55 AEDT Claude pipeline: level Amber (the shared usage reading rates it Amber by burn rate), tier C, so verify-only: no new items, no chaining. No unticked items, open issues or open PRs. Verified main d2b03e1: 151 tests, ruff and zizmor clean locally, CI green; only docs have changed since v1.3.0, so no release is needed. Merged main into this branch and opened a new record-only PR for these updates. Next: when the level is Green, pick from new issues or turn the open work under Folded projects into items.

## How every agent uses this file (Claude, Codex, Gemini, ChatGPT)
(copy of tom-stening/agent_coordinator Protocol.md, section "Shared project record", as of 2026-12-21. Refresh from the source rather than editing here.)
This is the one shared record for this project. Every agent reads it before starting and updates it when finishing, so any agent can pick up from any other.
- Where: UNIFIED_STATE.md at the repo root. Every agent pushes record updates (claims, ticks, handoff lines) to branch claude/agent-work-import, never to main. After Tom merges a record PR, that branch takes main back in and a new record-only PR collects the next updates. Read the branch first; it is newer than main whenever they differ.
- Claim: add "(claimed: <agent>, <YYYY-MM-DD>)" to the item's checkbox line and push that change before starting. Don't start an item someone else has claimed.
- Stale: a claim with no commit in 48 hours is stale, and anyone may take it over.
- Finish or stop: tick the item (with the PR or commit) or release the claim, and add a dated line under "Handoffs" saying what changed and what comes next. Add any new items the work uncovered.
- Summarise other providers' chats in your own words. Never paste transcripts, credentials, or private, health or financial content.

## Standing rules
No merges to main. Never touch codex/* branches. Included plans only (GitHub Actions: base allowance, wait for the next cycle when it runs out). Summarise other providers' chats; never paste transcripts, credentials or private content. Tom makes consequential choices (spending, access, billing, anything financial, medical or personal).
