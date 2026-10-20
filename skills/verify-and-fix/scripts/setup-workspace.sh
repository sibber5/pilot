#!/usr/bin/env bash
# Target workspace setup and hygiene validation script for POSIX/Linux/macOS
set -euo pipefail

INTEGRATION_BRANCH="${1:-workflow/candidate-fixes}"
ALLOW_DIRTY="${2:-false}"
SKIP_HARNESS="${3:-false}"

echo "==> Validating target workspace for automated defect workflow..."

# 1. Verify Git repository
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "ERROR: Current directory is not inside a valid Git repository." >&2
    exit 1
fi

# 2. Check for initial commit (HEAD unborn check)
if ! git rev-parse --verify HEAD >/dev/null 2>&1; then
    echo "ERROR: Repository has no commits on the current branch. An initial commit is required before running the workflow." >&2
    exit 1
fi

# 3. Verify Git worktree support
if ! git worktree list >/dev/null 2>&1; then
    echo "ERROR: Git worktrees are not supported by this Git version or environment." >&2
    exit 1
fi

# 4. Check working tree cleanliness
UNCOMMITTED=$(git status --porcelain)
if [[ -n "$UNCOMMITTED" ]]; then
    if [[ "$ALLOW_DIRTY" != "true" ]]; then
        echo "WARNING: Target workspace contains uncommitted changes:" >&2
        echo "$UNCOMMITTED" >&2
        echo "WARNING: It is strongly recommended to commit or stash changes before running the workflow." >&2
    else
        echo "Target workspace has uncommitted changes, proceeding (ALLOW_DIRTY=true)."
    fi
else
    echo "Working tree is clean."
fi

# 5. Ensure local integration branch exists
if ! git rev-parse --verify --quiet "refs/heads/$INTEGRATION_BRANCH" >/dev/null 2>&1; then
    echo "Creating local integration branch '$INTEGRATION_BRANCH' from HEAD..."
    git branch "$INTEGRATION_BRANCH" HEAD
else
    echo "Local integration branch '$INTEGRATION_BRANCH' is present."
fi

# 6. Ensure .agent_harness/ directory exists
if [[ "$SKIP_HARNESS" != "true" ]]; then
    if [[ ! -d ".agent_harness" ]]; then
        echo "Creating target .agent_harness/ directory for zero-test reproduction scripts..."
        mkdir -p ".agent_harness"
    else
        echo "Target .agent_harness/ directory is present."
    fi
fi

# 7. Initialize .workflow_state.json if absent
if [[ ! -f ".workflow_state.json" ]]; then
    HEAD_SHA=$(git rev-parse HEAD 2>/dev/null || echo "HEAD")
    cat <<EOF > ".workflow_state.json"
{
  "\$schema": "http://json-schema.org/draft-07/schema#",
  "version": "1.0.0",
  "iteration": 1,
  "max_iterations": 3,
  "status": "INITIALIZED",
  "active_git_head": "$HEAD_SHA",
  "resolved_findings": [],
  "unverified_tombstones": [],
  "active_regression_suite": [],
  "patch_history": []
}
EOF
    echo "Initialized target .workflow_state.json state machine."
else
    echo "Target .workflow_state.json is present."
fi

# 8. Prune stale worktrees
echo "Pruning stale worktrees..."
git worktree prune

echo "==> Target workspace setup completed successfully."
exit 0
