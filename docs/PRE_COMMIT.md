# Pre-commit hooks

The shared workflows run gitleaks, ruff and zizmor in Actions. The same checks
are published as [pre-commit](https://pre-commit.com/) hooks so they also run
on your machine before each commit:

- A committed secret has to be rotated even if CI blocks the merge, because the
  push already sent it to GitHub. The hook stops it before the commit exists.
- Lint and workflow mistakes are caught without spending Actions minutes.

## Set up a repo

1. Copy [`examples/pre-commit-config.yaml`](../examples/pre-commit-config.yaml)
   to `.pre-commit-config.yaml` at the repo root and delete the hooks it doesn't
   need.
2. Run `pip install pre-commit && pre-commit install` once per clone.
3. Optional: `pre-commit run --all-files` checks everything now, not just the
   next commit's files.

| Hook | Runs | Same as |
| --- | --- | --- |
| `ops-gitleaks` | `gitleaks git --pre-commit --staged --redact` on the staged changes | `secret-scan.yml` |
| `ops-ruff-check` | `ruff check` on staged Python files | `python-ci.yml` default lint |
| `ops-ruff-format` | `ruff format` on staged Python files (rewrites them; `git add` and commit again) | `format-command: ruff format --check .` |
| `ops-zizmor` | `zizmor --offline` on changed workflows, `dependabot.yml` and `action.yml` files | this repo's CI |

Each tool reads the repo's own settings: `.gitleaksignore` or `.gitleaks.toml`,
`[tool.ruff]` in `pyproject.toml` or `ruff.toml`, and `.github/zizmor.yml`.
Pass extra flags with `args:` on the hook, for example
`args: [--config, .gitleaks.toml]`.

## Where the tools come from

The hooks need `python3` 3.11 or newer on the PATH and nothing else.
On first use, `scripts/precommit_hook.py` installs:

- ruff and zizmor from the hash-locked
  [`requirements/ci-tools.txt`](../requirements/README.md)
  (`pip install --require-hashes --no-deps --only-binary=:all:`), into a
  virtualenv of their own;
- gitleaks, the release `secret-scan.yml` uses, from its GitHub release, after
  checking the download against that release's published sha256. Builds exist
  for Linux, macOS and Windows on x64 and arm64.

They are cached in `~/.cache/ops-automation-hooks` (`%LOCALAPPDATA%` on
Windows, or `$OPS_HOOKS_CACHE` if set) and reused until the hook release pins
new versions. Delete the folder to reinstall. Under WSL, install the hooks
inside WSL so the Linux builds are used.

## Skipping

To commit past one hook once, name it: `SKIP=ops-zizmor git commit ...`.
`git commit --no-verify` skips them all. CI still runs every check, so a
skipped hook delays a failure rather than hiding it. If a gitleaks finding is a
false positive, add its fingerprint (printed with the finding) to
`.gitleaksignore` rather than skipping.

## Changing the hooks

The hook definitions are in [`.pre-commit-hooks.yaml`](../.pre-commit-hooks.yaml),
and this repo runs the same hooks from its working tree through
[`.pre-commit-config.yaml`](../.pre-commit-config.yaml). Tests keep the two in
step, and keep the gitleaks version and Linux checksum equal to the
`secret-scan.yml` defaults: bump them together, with each platform's sha256
from the release's `gitleaks_<version>_checksums.txt`. Callers get a change
after the next release.
