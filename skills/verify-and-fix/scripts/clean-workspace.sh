#!/usr/bin/env bash
# Workspace rollback, hygiene, and worktree pruning script preserving .agent_harness
set -euo pipefail

WORKTREE_PATH="${1:-}"

if [[ -n "$WORKTREE_PATH" && -d "$WORKTREE_PATH" ]]; then
    echo "Removing isolated worktree: $WORKTREE_PATH..."
    git worktree remove --force "$WORKTREE_PATH" 2>/dev/null || rm -rf "$WORKTREE_PATH"
    git worktree prune
    echo "Worktree removal completed for: $WORKTREE_PATH"
else
    echo "Resetting tracked changes to HEAD..."
    git reset --hard HEAD

    echo "Cleaning untracked files (preserving .agent_harness and .workflow_state.json)..."
    git clean -fdx --exclude=.agent_harness --exclude=.workflow_state.json

    echo "Pruning stale worktrees..."
    git worktree prune

    echo "Workspace clean completed successfully."
fi
