# Running CI locally

When the GitHub Actions minutes run out, CI doesn't run on pull requests, so
workflow changes would merge untested. [act](https://github.com/nektos/act) runs
the same workflows in local Docker containers, including the self-calls of the
shared workflows in `ci.yml`.

## Setup

1. Install Docker and act (`brew install act`, `winget install nektos.act`, or a
   release binary from the act repository).
2. The repo's [`.actrc`](../.actrc) picks the medium runner image
   (`catthehacker/ubuntu:act-latest`), forces `linux/amd64` (so the checksum-checked
   actionlint and gitleaks downloads match on Apple silicon), and reuses actions
   already downloaded.
3. Optional: sign in with `gh auth login`. The script hands that token to act
   through the environment so the self-call jobs can check this repo out.

## Running

```bash
scripts/run_ci_locally.sh               # lint and unit tests
scripts/run_ci_locally.sh --all         # every job in ci.yml
scripts/run_ci_locally.sh self-polyglot # one job
scripts/run_ci_locally.sh --dry-run     # show the act commands
```

It exits 1 if any job fails and lists which.

## What runs where

| Job | Locally | Notes |
| --- | --- | --- |
| `lint` | yes | Downloads ruff and actionlint, so it needs a network connection. |
| `test` | yes | The matrix runs Python 3.11, 3.12 and 3.13. |
| `self-secret-scan` | after pushing | Checks out ops-automation from GitHub at the commit under test. |
| `self-polyglot` | after pushing | Same; `open-issue: false`, so it needs no `issues: write`. |
| `self-dependency-audit` | after pushing | Same; queries the PyPI advisory database. |
| `self-python-ci` | after pushing | Same. |

The self-call jobs fetch this repo by ref, so they test what is on GitHub, not
uncommitted edits: push the branch first, then run them. A workflow that would
write to GitHub (open an issue, push a commit) should be run with its dry-run
input, such as `open-issue: false`, rather than against a real repo.

Without `--all`, only `lint` and `test` run, which cover the scripts and the
workflow syntax.
