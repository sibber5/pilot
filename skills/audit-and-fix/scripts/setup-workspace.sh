#!/usr/bin/env bash
# Target workspace bootstrap script for Pilot (POSIX)
set -euo pipefail

INTEGRATION_BRANCH="workflow/candidate-fixes"
ALLOW_DIRTY=0
SKIP_HARNESS_DIR=0
RESUME=0
FRESH=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --integration-branch)
      INTEGRATION_BRANCH="${2:?missing value for --integration-branch}"
      shift 2
      ;;
    --allow-dirty)
      ALLOW_DIRTY=1
      shift
      ;;
    --skip-harness-dir)
      SKIP_HARNESS_DIR=1
      shift
      ;;
    --resume)
      RESUME=1
      shift
      ;;
    --fresh)
      FRESH=1
      shift
      ;;
    *)
      echo "ERROR: Unknown argument: $1" >&2
      exit 1
      ;;
  esac
done

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [[ -z "$REPO_ROOT" ]]; then
  echo "ERROR: Current directory is not inside a Git repository." >&2
  exit 1
fi

if ! git -C "$REPO_ROOT" worktree list --porcelain >/dev/null 2>&1; then
  echo "ERROR: Git worktree support is unavailable in '$REPO_ROOT'." >&2
  exit 1
fi

HEAD_SHA="$(git -C "$REPO_ROOT" rev-parse HEAD 2>/dev/null || true)"
if [[ -z "$HEAD_SHA" ]]; then
  echo "ERROR: Repository has no commits yet (HEAD is unborn)." >&2
  exit 1
fi

if [[ "$ALLOW_DIRTY" -eq 0 ]]; then
  DIRTY="$(git -C "$REPO_ROOT" status --porcelain --untracked-files=normal)"
  if [[ -n "$DIRTY" ]]; then
    echo "ERROR: Working tree has uncommitted changes. Commit/stash them or pass --allow-dirty." >&2
    exit 1
  fi
fi

if ! git -C "$REPO_ROOT" show-ref --verify --quiet "refs/heads/${INTEGRATION_BRANCH}"; then
  git -C "$REPO_ROOT" branch "$INTEGRATION_BRANCH" "$HEAD_SHA"
fi
INTEGRATION_SHA="$(git -C "$REPO_ROOT" rev-parse "refs/heads/${INTEGRATION_BRANCH}")"

if [[ "$SKIP_HARNESS_DIR" -eq 0 ]]; then
  mkdir -p "${REPO_ROOT}/.agent_harness"
fi

STATE_PATH="${REPO_ROOT}/.workflow_state.json"
RESUMED="false"
if [[ "$FRESH" -eq 1 || ! -f "$STATE_PATH" || "$RESUME" -eq 0 ]]; then
  TMP_FILE="$(mktemp "${REPO_ROOT}/.workflow_state_tmp_XXXXXX.json")"
  trap 'rm -f "$TMP_FILE"' EXIT
  cat >"$TMP_FILE" <<EOF
{
  "state_version": "2.0.0",
  "iteration_index": 0,
  "active_git_head": "${INTEGRATION_SHA}",
  "iteration_start_head": "${INTEGRATION_SHA}",
  "integration_branch": "${INTEGRATION_BRANCH}",
  "semantic_memory": {
    "scope_mode": "full",
    "target_scope": "."
  },
  "episodic_memory": {
    "resolved_findings": [],
    "unverified_tombstones": [],
    "exhausted_implementation_findings": [],
    "cumulative_patch_hashes": [],
    "active_regression_test_matrix": [],
    "regression_test_matrix_checksum": "",
    "historical_execution_digests": []
  },
  "working_state": {
    "active_phase": "STAGE_0_BOOTSTRAP",
    "convergence_metrics": {
      "iterations_completed": 0,
      "total_resolved": 0,
      "total_unverified_tombstones": 0,
      "total_exhausted": 0,
      "oscillation_detected": false
    }
  }
}
EOF
  mv -f "$TMP_FILE" "$STATE_PATH"
  trap - EXIT
else
  RESUMED="true"
fi

printf '{"status":"OK","repo_root":"%s","integration_branch":"%s","integration_sha":"%s","state_file":"%s","resumed":%s}\n' \
  "$REPO_ROOT" "$INTEGRATION_BRANCH" "$INTEGRATION_SHA" "$STATE_PATH" "$RESUMED"
