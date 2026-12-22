## Merge permission (Tom, 16 Dec 2026)

Claude may merge pull requests in this repo that a Claude review marked ready, once local tests pass. Use a normal merge commit and never force-push. Merge a stack bottom up. Claude reviews count as reviewed, so no approving review from Tom is needed. Never merge to `main` in tom-stening/agent_coordinator, never touch `codex/*` branches, and never merge `claude/desktop-sync/*` do-not-merge mirrors. Closing PRs, releases, deploys, spending and anything outside the repo still need Tom. When a merge still needs Tom's say-so, ask him with a decision card that names each PR (repo and number) instead of a plain message.

## Shared GPU queue (Tom, 22 Dec 2026)

Before any GPU work on Tom's desktop, follow "Shared GPU queue" in [AGENTS.md](AGENTS.md): start it with `gpuq run`, never directly.
