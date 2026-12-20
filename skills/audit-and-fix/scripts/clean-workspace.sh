#!/usr/bin/env bash
# Safe worktree and workflow-branch cleanup script for Pilot (POSIX)
set -euo pipefail

WORKTREE_PATH=""
RESET_ROOT=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --reset-root)
      RESET_ROOT=1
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

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [[ -z "$REPO_ROOT" ]]; then
  echo "ERROR: Current directory is not inside a Git repository." >&2
  exit 1
fi

REPO_ROOT="$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$REPO_ROOT" 2>/dev/null || realpath "$REPO_ROOT")"
WORKTREES_ROOT="${REPO_ROOT}/.worktrees"

is_strictly_inside() {
  local cand="$1"
  local base="$2"
  [[ "$cand" == "${base}/"* && "$cand" != "$base" ]]
}

canon_path() {
  python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$1" 2>/dev/null || realpath -m "$1"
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

if [[ -n "$WORKTREE_PATH" ]]; then
  TARGET="$(canon_path "$WORKTREE_PATH")"
  if ! is_strictly_inside "$TARGET" "$WORKTREES_ROOT"; then
    echo "ERROR: Refusing to remove path outside '<repo_root>/.worktrees/': $WORKTREE_PATH" >&2
    exit 1
  fi
  FOUND=0
  for wt in "${NON_PRIMARY[@]}"; do
    if [[ "$wt" == "$TARGET" ]]; then
      FOUND=1
      break
    fi
  done
  if [[ "$FOUND" -eq 0 ]]; then
    echo "ERROR: Refusing to remove unregistered or primary worktree path: $WORKTREE_PATH" >&2
    exit 1
  fi
  git -C "$REPO_ROOT" worktree remove --force -- "$TARGET"
  git -C "$REPO_ROOT" worktree prune
else
  for wt in "${NON_PRIMARY[@]}"; do
    if is_strictly_inside "$wt" "$WORKTREES_ROOT"; then
      git -C "$REPO_ROOT" worktree remove --force -- "$wt" || true
    fi
  done
  git -C "$REPO_ROOT" worktree prune

  while IFS= read -r br; do
    [[ -n "$br" ]] && git -C "$REPO_ROOT" branch -D "$br" >/dev/null 2>&1 || true
  done < <(git -C "$REPO_ROOT" for-each-ref --format="%(refname:short)" "refs/heads/workflow/verify/*" "refs/heads/workflow/feature/*")
fi

if [[ "$RESET_ROOT" -eq 1 ]]; then
  git -C "$REPO_ROOT" reset --hard HEAD
  git -C "$REPO_ROOT" clean -fd
fi

printf '{"status":"OK","reset_root":%s}\n' "$([[ "$RESET_ROOT" -eq 1 ]] && echo true || echo false)"
