# Agent instructions

Shared record: read UNIFIED_STATE.md at the repo root first. It is the one record Claude, Codex, Gemini and ChatGPT all work from. Claim, release and hand off items as its 'How every agent uses this file' section says.

## Shared GPU queue (Tom, 22 Dec 2026)

Every project shares the GPUs on Tom's desktop through one queue, `gpuq`. Start any job there that uses a GPU (model training, local models in Ollama or llama-server, CUDA rendering or transcription) with `gpuq run --name <job> --repo <repo> --commit-gb <GB> -- <command>`. Never start GPU work directly, and never stop another project's job. Run `gpuq status` first to see who holds the GPUs and who is waiting. The rules and options live in `ops/gpu-queue/README.md` in tom-stening/localAgent. Cloud sessions have no GPU, so this applies only to work on the desktop.

## Project delivery standard

Apply these defaults to each new or continuing project. Keep stricter project rules, review gates, data boundaries and existing approvals intact. Scale the work to the risk. For a small change, use a short check in the existing thread.

1. **Locate the current work.** Read project instructions, current source, decisions and open work before asking for context. Check the base revision, environment and uncommitted changes. Search within the project using exact terms and relevant concepts. Use approved indexes only. Keep private material in its original scope. Confirm ambiguous names, numbers or destructive commands in dictated briefs against the evidence.
2. **Define success before editing.** Record the outcome, assumptions, owner, affected files or resources, dependencies, acceptance checks and stop conditions in the existing task record. For non-code work, identify the authoritative source and how a reviewer can check the result.
3. **Reproduce defects first.** Capture failing inputs, expected and actual results and environment. Add a regression check where practical. If reproduction fails, isolate differences or add safe diagnostics and report the uncertainty. Avoid speculative fixes.
4. **Isolate concurrent work.** When parallel work is authorised, assign one owner per deliverable on the shared board. Use separate worktrees, build outputs, ports and test data. Share only concurrency-safe content-addressed caches. Coordinate shared files and integration order. Avoid competing rewrites.
5. **Bound automation.** For unattended work, specify a low-risk scope, time, attempt and cost limits, logs and an independent completion check. Default to zero new spend. Stop on success, repeated failure, exhausted limits or an approval boundary. Preserve a checkpoint. Prevent recursive tickets and retries. This standard grants no authority to delegate, transfer data, spend, deploy or change production.
6. **Verify actual behaviour.** Run targeted checks and the relevant wider suite. Check a negative case and compare with the original failure. For UI changes, capture and inspect representative states and viewport sizes against the brief, run available contrast, spacing and design-token checks, fix and recapture. Check interactions too. Never weaken a check, bless unexplained snapshots or hardcode a demo to pass.
7. **Review and hand back.** Inspect the final diff, assumptions and CI against the current base. Verify setup and recovery instructions in a clean environment where feasible. Require human review before merging and for changes to standing instructions. Propose recurring feedback as a reusable rule or test for review. Report the outcome, changed artefacts, reproducible evidence, skipped checks, residual risk and next owner. Measure verified outcomes over activity counts.
