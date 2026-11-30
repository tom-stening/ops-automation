#!/usr/bin/env bash
# Run this repo's CI (.github/workflows/ci.yml) on your own machine with act,
# for when GitHub Actions minutes have run out. Needs Docker and act
# (https://github.com/nektos/act). See docs/LOCAL_CI.md.
#
#   scripts/run_ci_locally.sh               # lint and unit tests (the default)
#   scripts/run_ci_locally.sh lint test     # chosen jobs
#   scripts/run_ci_locally.sh --all         # every job, including self-calls
#   scripts/run_ci_locally.sh --dry-run ... # print the act commands only
set -euo pipefail

cd "$(dirname "$0")/.."

# Jobs that test the local checkout as it is. The self-* jobs call the
# shared workflows, which check ops-automation out from GitHub at the commit
# under test, so they only work once that commit is pushed.
DEFAULT_JOBS=(lint test)
ALL_JOBS=(lint test self-secret-scan self-polyglot self-dependency-audit self-python-ci)

dry_run=false
jobs=()
for arg in "$@"; do
  case "$arg" in
    --dry-run) dry_run=true ;;
    --all) jobs+=("${ALL_JOBS[@]}") ;;
    -h|--help) sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*) echo "unknown option: $arg" >&2; exit 2 ;;
    *) jobs+=("$arg") ;;
  esac
done
[ ${#jobs[@]} -eq 0 ] && jobs=("${DEFAULT_JOBS[@]}")

for job in "${jobs[@]}"; do
  known=false
  for j in "${ALL_JOBS[@]}"; do [ "$j" = "$job" ] && known=true; done
  if ! $known; then
    echo "unknown job: $job (known: ${ALL_JOBS[*]})" >&2
    exit 2
  fi
done

cmd_prefix=(act pull_request -W .github/workflows/ci.yml)
# A token lets the self-* jobs check out this repo and download actions.
# It's passed through the environment, never on the command line.
if [ -z "${GITHUB_TOKEN:-}" ] && command -v gh >/dev/null 2>&1; then
  GITHUB_TOKEN=$(gh auth token 2>/dev/null || true)
fi
if [ -n "${GITHUB_TOKEN:-}" ]; then
  export GITHUB_TOKEN
  cmd_prefix+=(-s GITHUB_TOKEN)
fi

if $dry_run; then
  for job in "${jobs[@]}"; do echo "${cmd_prefix[*]} -j $job"; done
  exit 0
fi

for tool in act docker; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "$tool is not installed; see docs/LOCAL_CI.md" >&2
    exit 2
  fi
done

failed=()
for job in "${jobs[@]}"; do
  echo "== $job"
  if ! "${cmd_prefix[@]}" -j "$job"; then failed+=("$job"); fi
done
if [ ${#failed[@]} -gt 0 ]; then
  echo "Failed: ${failed[*]}" >&2
  exit 1
fi
echo "All passed: ${jobs[*]}"
