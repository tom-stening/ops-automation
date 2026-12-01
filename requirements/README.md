# Hash-locked Python tools

The shared workflows install their Python tools from these files with
`pip install --require-hashes --no-deps --only-binary=:all:`. Every wheel,
including each tool's own dependencies, must match a sha256 recorded here, so a
re-uploaded or tampered file on PyPI fails the install instead of running in
every calling repo. This is the PyPI side of the checksum checks already done
for the gitleaks and actionlint downloads.

| File | Used by | Tools |
| --- | --- | --- |
| `audit-tools.txt` | `dependency-audit.yml` (every calling repo) | pip-audit, pip-licenses |
| `ci-tools.txt` | this repo's `ci.yml` | ruff, zizmor |

Edit the `.in` file, never the `.txt`. To change a version, edit the `.in`
file and recompile with [uv](https://docs.astral.sh/uv/):

```sh
uv pip compile --universal --python-version 3.11 --generate-hashes --no-header \
  --exclude-newer "$(date -u -d '7 days ago' +%F)" \
  --output-file requirements/audit-tools.txt requirements/audit-tools.in
```

`--universal` keeps the dependencies every supported Python (3.11 and newer)
needs, and `--exclude-newer` applies the same 7-day cooldown Dependabot uses,
so a release pulled within days of publishing never gets locked in. Then check
the install on the oldest and newest Python you support:

```sh
python -m venv /tmp/t && /tmp/t/bin/pip install --require-hashes --no-deps \
  --only-binary=:all: -r requirements/audit-tools.txt && /tmp/t/bin/pip check
```

Dependabot (`pip` ecosystem, monthly, 7-day cooldown) proposes updates to these
files. If one of its PRs leaves a dependency without a hash, recompile with the
command above on that branch.
