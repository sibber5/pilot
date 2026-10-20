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

    echo "Enumerating and pruning secondary worktrees..."
    FIRST_WT=true
    while IFS= read -r line; do
        if [[ "$line" =~ ^worktree[[:space:]]+(.+) ]]; then
            WT_DIR="${BASH_REMATCH[1]}"
            if [[ "$FIRST_WT" == "true" ]]; then
                FIRST_WT=false
            else
                if [[ -d "$WT_DIR" ]]; then
                    echo "Removing active secondary worktree: $WT_DIR..."
                    git worktree remove --force "$WT_DIR" 2>/dev/null || rm -rf "$WT_DIR"
                fi
            fi
        fi
    done < <(git worktree list --porcelain 2>/dev/null || true)

    git worktree prune

    echo "Workspace clean completed successfully."
fi
