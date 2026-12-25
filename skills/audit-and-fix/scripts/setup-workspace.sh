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

PYTHON_BIN=""
if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="python"
else
  echo "ERROR: Python 3.10+ is required (neither python3 nor python found on PATH)." >&2
  exit 1
fi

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

DEFAULT_BRANCH="$(git -C "$REPO_ROOT" symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null || true)"
DEFAULT_BRANCH="${DEFAULT_BRANCH#origin/}"
if [[ -z "$DEFAULT_BRANCH" ]]; then
  CURRENT_BR="$(git -C "$REPO_ROOT" branch --show-current 2>/dev/null || true)"
  if [[ -n "$CURRENT_BR" && "$CURRENT_BR" != workflow/* ]]; then
    DEFAULT_BRANCH="$CURRENT_BR"
  else
    DEFAULT_BRANCH="main"
  fi
fi

EXCLUDE_FILE="$(git -C "$REPO_ROOT" rev-parse --git-path info/exclude)"
if [[ "$EXCLUDE_FILE" != /* ]]; then
  EXCLUDE_FILE="${REPO_ROOT}/${EXCLUDE_FILE}"
fi
mkdir -p "$(dirname "$EXCLUDE_FILE")"
touch "$EXCLUDE_FILE"
for entry in ".worktrees/" ".agent_harness/" ".workflow_state.json"; do
  if ! grep -Fxq "$entry" "$EXCLUDE_FILE"; then
    printf '%s\n' "$entry" >> "$EXCLUDE_FILE"
  fi
done

if ! git -C "$REPO_ROOT" show-ref --verify --quiet "refs/heads/${INTEGRATION_BRANCH}"; then
  git -C "$REPO_ROOT" branch "$INTEGRATION_BRANCH" "$HEAD_SHA"
fi
INTEGRATION_SHA="$(git -C "$REPO_ROOT" rev-parse "refs/heads/${INTEGRATION_BRANCH}")"

if [[ "$SKIP_HARNESS_DIR" -eq 0 ]]; then
  mkdir -p "${REPO_ROOT}/.agent_harness"
fi

STATE_PATH="${REPO_ROOT}/.workflow_state.json"
RESUMED="false"
SHOULD_WRITE_FRESH=0
if [[ "$FRESH" -eq 1 || ! -f "$STATE_PATH" ]]; then
  SHOULD_WRITE_FRESH=1
elif [[ "$RESUME" -eq 1 ]]; then
  RESUMED="true"
else
  EXISTING_PHASE="$("$PYTHON_BIN" -c '
import json, sys
try:
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    print(str((data.get("working_state") or {}).get("active_phase") or "").strip().upper())
except Exception:
    print("INVALID")
' "$STATE_PATH")"
  if [[ "$EXISTING_PHASE" == "COMPLETED" || "$EXISTING_PHASE" == "ABORTED" ]]; then
    SHOULD_WRITE_FRESH=1
  else
    echo "ERROR: Active .workflow_state.json already exists (phase: ${EXISTING_PHASE:-UNKNOWN}). Pass --resume to continue or --fresh to overwrite." >&2
    exit 1
  fi
fi

if [[ "$SHOULD_WRITE_FRESH" -eq 1 ]]; then
  TMP_FILE="$(mktemp "${REPO_ROOT}/.workflow_state_tmp_XXXXXX.json")"
  trap 'rm -f "$TMP_FILE"' EXIT
  "$PYTHON_BIN" -c '
import json, sys
integration_sha, integration_branch, default_branch, out_path = sys.argv[1:5]
state = {
    "state_version": "2.0.0",
    "iteration_index": 0,
    "active_git_head": integration_sha,
    "iteration_start_head": integration_sha,
    "integration_branch": integration_branch,
    "default_branch": default_branch,
    "semantic_memory": {
        "scope_mode": "full",
        "target_scope": ".",
    },
    "episodic_memory": {
        "resolved_findings": [],
        "unverified_tombstones": [],
        "exhausted_implementation_findings": [],
        "cumulative_patch_hashes": [],
        "active_regression_test_matrix": [],
        "regression_test_matrix_checksum": "",
        "historical_execution_digests": [],
    },
    "working_state": {
        "active_phase": "STAGE_0_BOOTSTRAP",
        "convergence_metrics": {
            "iterations_completed": 0,
            "total_resolved": 0,
            "total_unverified_tombstones": 0,
            "total_exhausted": 0,
            "oscillation_detected": False,
        },
    },
}
with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(json.dumps(state, indent=2) + "\n")
' "$INTEGRATION_SHA" "$INTEGRATION_BRANCH" "$DEFAULT_BRANCH" "$TMP_FILE"
  mv -f "$TMP_FILE" "$STATE_PATH"
  trap - EXIT
fi

"$PYTHON_BIN" -c '
import json, sys
repo_root, integration_branch, integration_sha, state_file, resumed = sys.argv[1:6]
print(json.dumps({
    "status": "OK",
    "repo_root": repo_root,
    "integration_branch": integration_branch,
    "integration_sha": integration_sha,
    "state_file": state_file,
    "resumed": resumed == "true",
}))
' "$REPO_ROOT" "$INTEGRATION_BRANCH" "$INTEGRATION_SHA" "$STATE_PATH" "$RESUMED"
