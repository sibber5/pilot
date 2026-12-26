#!/usr/bin/env bash
# Safe worktree and workflow-branch cleanup script for Pilot (POSIX)
set -euo pipefail

WORKTREE_PATH=""
RESET_ROOT=0
FINALIZE=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --reset-root)
      RESET_ROOT=1
      shift
      ;;
    --finalize)
      FINALIZE=1
      shift
      ;;
    -*)
      echo "ERROR: Unknown flag: $1" >&2
      exit 1
      ;;
    *)
      if [[ -n "$WORKTREE_PATH" ]]; then
        echo "ERROR: Unexpected extra argument: $1" >&2
        exit 1
      fi
      WORKTREE_PATH="$1"
      shift
      ;;
  esac
done

PYTHON_BIN=""
if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="python"
fi

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [[ -z "$REPO_ROOT" ]]; then
  echo "ERROR: Current directory is not inside a Git repository." >&2
  exit 1
fi

canon_path() {
  if [[ -n "$PYTHON_BIN" ]]; then
    "$PYTHON_BIN" -c 'import os,sys; print(os.path.realpath(sys.argv[1]).replace("\\", "/"))' "$1"
  else
    realpath -m "$1"
  fi
}

REPO_ROOT="$(canon_path "$REPO_ROOT")"
WORKTREES_ROOT="${REPO_ROOT}/.worktrees"

is_strictly_inside() {
  local cand="$1"
  local base="$2"
  [[ "$cand" == "${base}/"* && "$cand" != "$base" ]]
}

NON_PRIMARY=()
IDX=0
while IFS= read -r line; do
  if [[ "$line" == worktree\ * ]]; then
    WT="${line#worktree }"
    if [[ "$IDX" -gt 0 ]]; then
      NON_PRIMARY+=("$(canon_path "$WT")")
    fi
    IDX=$((IDX + 1))
  fi
done < <(git -C "$REPO_ROOT" worktree list --porcelain)

REMOVED_WORKTREES=()
REMOVED_BRANCHES=()

if [[ -n "$WORKTREE_PATH" ]]; then
  TARGET="$(canon_path "$WORKTREE_PATH")"
  if ! is_strictly_inside "$TARGET" "$WORKTREES_ROOT"; then
    echo "ERROR: Refusing to remove path outside '<repo_root>/.worktrees/': $WORKTREE_PATH" >&2
    exit 1
  fi
  FOUND=0
  if [[ ${#NON_PRIMARY[@]} -gt 0 ]]; then
    for wt in "${NON_PRIMARY[@]}"; do
      if [[ "$wt" == "$TARGET" ]]; then
        FOUND=1
        break
      fi
    done
  fi
  if [[ "$FOUND" -eq 0 ]]; then
    echo "ERROR: Refusing to remove unregistered or primary worktree path: $WORKTREE_PATH" >&2
    exit 1
  fi
  git -C "$REPO_ROOT" worktree remove --force -- "$TARGET"
  REMOVED_WORKTREES+=("$TARGET")
  git -C "$REPO_ROOT" worktree prune
else
  if [[ ${#NON_PRIMARY[@]} -gt 0 ]]; then
    for wt in "${NON_PRIMARY[@]}"; do
      if is_strictly_inside "$wt" "$WORKTREES_ROOT"; then
        if git -C "$REPO_ROOT" worktree remove --force -- "$wt"; then
          REMOVED_WORKTREES+=("$wt")
        fi
      fi
    done
  fi
  git -C "$REPO_ROOT" worktree prune

  while IFS= read -r br; do
    if [[ -n "$br" ]]; then
      if git -C "$REPO_ROOT" branch -D "$br" >/dev/null 2>&1; then
        REMOVED_BRANCHES+=("$br")
      fi
    fi
  done < <(git -C "$REPO_ROOT" for-each-ref --format="%(refname:short)" "refs/heads/workflow/verify/*" "refs/heads/workflow/feature/*")
fi

if [[ "$RESET_ROOT" -eq 1 ]]; then
  git -C "$REPO_ROOT" reset --hard HEAD
  git -C "$REPO_ROOT" clean -fd
fi

FINALIZED="false"
STATE_PATH="${REPO_ROOT}/.workflow_state.json"
if [[ "$FINALIZE" -eq 1 && -f "$STATE_PATH" ]]; then
  if [[ -n "$PYTHON_BIN" ]]; then
    "$PYTHON_BIN" -c '
import json, os, sys, tempfile
state_path = sys.argv[1]
with open(state_path, "r", encoding="utf-8") as fh:
    data = json.load(fh)
if not isinstance(data, dict):
    data = {}
ws = data.setdefault("working_state", {})
if not isinstance(ws, dict):
    ws = {}
    data["working_state"] = ws
ws["active_phase"] = "COMPLETED"
fd, tmp = tempfile.mkstemp(prefix=".workflow_state_tmp_", dir=os.path.dirname(state_path))
try:
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(data, indent=2) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, state_path)
except Exception:
    try:
        os.unlink(tmp)
    except OSError:
        pass
    raise
' "$STATE_PATH"
    FINALIZED="true"
  else
    echo "ERROR: Python 3.10+ is required for --finalize." >&2
    exit 1
  fi
fi

if [[ -n "$PYTHON_BIN" ]]; then
  "$PYTHON_BIN" -c '
import json, sys
reset_root = sys.argv[1] == "1"
finalized = sys.argv[2] == "true"
rest = sys.argv[3:]
sep = rest.index("--")
wts = rest[:sep]
brs = rest[sep+1:]
print(json.dumps({
    "status": "OK",
    "removed_worktrees": wts,
    "removed_branches": brs,
    "reset_root": reset_root,
    "finalized": finalized,
}))
' "$RESET_ROOT" "$FINALIZED" ${REMOVED_WORKTREES[@]+"${REMOVED_WORKTREES[@]}"} -- ${REMOVED_BRANCHES[@]+"${REMOVED_BRANCHES[@]}"}
else
  printf '{"status":"OK","removed_worktrees":[],"removed_branches":[],"reset_root":%s,"finalized":%s}\n' "$([[ "$RESET_ROOT" -eq 1 ]] && echo true || echo false)" "$FINALIZED"
fi
