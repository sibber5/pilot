#!/usr/bin/env bash
# Workspace rollback, hygiene, and worktree pruning script preserving .agent_harness
set -euo pipefail

WORKTREE_PATH="${1:-}"

if [[ -n "$WORKTREE_PATH" && -d "$WORKTREE_PATH" ]]; then
    echo "Removing isolated worktree: $WORKTREE_PATH..."
    TARGET_BRANCH=""
    MATCHED=false
    while IFS= read -r line; do
        if [[ "$line" =~ ^worktree[[:space:]]+(.+) ]]; then
            WT_LINE="${BASH_REMATCH[1]}"
            WT_RP="$(realpath "$WT_LINE" 2>/dev/null || true)"
            ARG_RP="$(realpath "$WORKTREE_PATH" 2>/dev/null || true)"
            if [[ "$WT_LINE" == "$WORKTREE_PATH" || ( -n "$WT_RP" && "$WT_RP" == "$ARG_RP" ) ]]; then
                MATCHED=true
            else
                MATCHED=false
            fi
        elif [[ "$MATCHED" == "true" && "$line" =~ ^branch[[:space:]]+refs/heads/(.+) ]]; then
            TARGET_BRANCH="${BASH_REMATCH[1]}"
        fi
    done < <(git worktree list --porcelain 2>/dev/null || true)

    git worktree remove --force "$WORKTREE_PATH" 2>/dev/null || rm -rf "$WORKTREE_PATH"
    git worktree prune

    if [[ -n "$TARGET_BRANCH" && ("$TARGET_BRANCH" == verify/* || "$TARGET_BRANCH" == feature/*) ]]; then
        echo "Deleting ephemeral branch: $TARGET_BRANCH..."
        git branch -D "$TARGET_BRANCH" 2>/dev/null || true
    fi
    echo "Worktree removal completed for: $WORKTREE_PATH"
else
    echo "Resetting tracked changes to HEAD..."
    git reset --hard HEAD

    echo "Cleaning untracked files (preserving .agent_harness, .workflow_state.json, and .worktrees)..."
    git clean -fdx --exclude=.agent_harness --exclude=.workflow_state.json --exclude=.worktrees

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

    echo "Pruning leftover ephemeral branches (verify/*, feature/*)..."
    current_branch=$(git branch --show-current 2>/dev/null || true)
    if [[ "$current_branch" == verify/* ]] || [[ "$current_branch" == feature/* ]]; then
        echo "Active workspace is on ephemeral branch '$current_branch'; switching to workflow/candidate-fixes or main..."
        git checkout workflow/candidate-fixes 2>/dev/null || git checkout main 2>/dev/null || true
    fi

    for b in $(git for-each-ref --format='%(refname:short)' refs/heads/verify/ refs/heads/feature/ 2>/dev/null || true); do
        echo "Deleting ephemeral branch: $b..."
        git branch -D "$b" 2>/dev/null || true
    done

    echo "Workspace clean completed successfully."
fi
