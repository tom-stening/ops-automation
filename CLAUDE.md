## Merge permission (Tom, 16 Dec 2026)

Claude may merge pull requests in this repo that a Claude review marked ready, once local tests pass. Use a normal merge commit and never force-push. Merge a stack bottom up. Claude reviews count as reviewed, so no approving review from Tom is needed. Never merge to `main` in tom-stening/agent_coordinator, never touch `codex/*` branches, and never merge `claude/desktop-sync/*` do-not-merge mirrors. Closing PRs, releases, deploys, spending and anything outside the repo still need Tom. When a merge still needs Tom's say-so, ask him with a decision card that names each PR (repo and number) instead of a plain message.

## Shared GPU queue (Tom, 22 Dec 2026)

Before any GPU work on Tom's desktop, follow "Shared GPU queue" in [AGENTS.md](AGENTS.md): start it with `gpuq run`, never directly.

## GitHub billing (Tom, 29 Dec 2026)

Only GitHub's included allowance is used here. Never ask Tom to add money, raise a budget or spending limit, fix a payment method, buy minutes or upgrade the plan, and never use a GitHub feature that costs extra.

- **What the lock means:** if Actions jobs don't start and GitHub says "recent account payments have failed or your spending limit needs to be increased", treat the included minutes as used up until the monthly reset. It isn't a fault to fix or a decision for Tom.
- **Carry on without Actions:** run the same checks locally. Where this repo's rules already let you merge on local results, do so.
- **Don't raise it with Tom:** leave it out of messages, decision cards, his to-do page and "Needs Tom" lists. In a pull request or record, "Checks passed locally; GitHub's haven't run" is enough.
- **If `main` requires a check that can't run:** leave the pull request open, take other work, and merge after the reset once the check passes. Don't ask Tom to pay, and don't switch off, skip or fake the check.
- **Save minutes:** don't start or re-run Actions for anything you can check locally, and don't add scheduled workflows.
