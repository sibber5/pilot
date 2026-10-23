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

# 4. Check working tree cleanliness (excluding workflow artifacts and secondary worktrees)
UNCOMMITTED=$(git status --porcelain -- ":!.agent_harness" ":!.workflow_state.json" ":!.worktrees")
if [[ -n "$UNCOMMITTED" ]]; then
    if [[ "$ALLOW_DIRTY" != "true" ]]; then
        echo "ERROR: Target workspace contains uncommitted changes. Stash/commit changes or pass ALLOW_DIRTY=true to proceed:" >&2
        echo "$UNCOMMITTED" >&2
        exit 1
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

# 6. Ensure .agent_harness/ and .agent_harness/ast_cache/ directories exist
if [[ "$SKIP_HARNESS" != "true" ]]; then
    if [[ ! -d ".agent_harness" ]]; then
        echo "Creating target .agent_harness/ directory for zero-test reproduction scripts..."
        mkdir -p ".agent_harness"
    else
        echo "Target .agent_harness/ directory is present."
    fi
    if [[ ! -d ".agent_harness/ast_cache" ]]; then
        echo "Creating target .agent_harness/ast_cache/ directory for deterministic AST caching..."
        mkdir -p ".agent_harness/ast_cache"
    else
        echo "Target .agent_harness/ast_cache/ directory is present."
    fi
fi

# 7. Initialize .workflow_state.json if absent
if [[ ! -f ".workflow_state.json" ]]; then
    HEAD_SHA=$(git rev-parse HEAD 2>/dev/null || echo "HEAD")
    cat <<EOF > ".workflow_state.json"
{
  "\$schema": "http://json-schema.org/draft-07/schema#",
  "iteration_completed": 0,
  "active_git_head": "$HEAD_SHA",
  "cumulative_resolved_findings": [],
  "unverified_tombstones": [],
  "exhausted_implementation_findings": [],
  "active_regression_test_matrix": [],
  "cumulative_cost": {
    "tokens_consumed": 0,
    "financial_spend_usd": 0.0
  },
  "patch_history": []
}
EOF
    echo "Initialized target .workflow_state.json state machine."
else
    echo "Target .workflow_state.json is present."
fi

# 8. Clean stale worktree directories and prune worktrees
echo "Pruning stale worktrees..."
if [[ -d ".worktrees" ]]; then
    for wt in .worktrees/*; do
        if [[ -d "$wt" ]]; then
            echo "Cleaning stale worktree directory: $wt..."
            rm -rf "$wt" || true
        fi
    done
fi
git worktree prune

echo "==> Target workspace setup completed successfully."
exit 0
