#!/usr/bin/env bash
# Workspace rollback, hygiene, and worktree pruning script for POSIX/Linux/macOS
set -euo pipefail

WORKTREE_PATH=""
HAS_WORKTREE_ARG=false
RESET_ROOT=false

while [[ $# -gt 0 ]]; do
    case "$1" in
        --reset-root)
            RESET_ROOT=true
            shift
            ;;
        --worktree)
            if [[ $# -lt 2 ]]; then
                echo "ERROR: --worktree requires a path argument." >&2
                exit 1
            fi
            WORKTREE_PATH="$2"
            HAS_WORKTREE_ARG=true
            shift 2
            ;;
        --help|-h)
            echo "Usage: clean-workspace.sh [<worktree-path> | --worktree <path> | --reset-root]"
            exit 0
            ;;
        --)
            shift
            if [[ $# -gt 0 ]]; then
                WORKTREE_PATH="$1"
                HAS_WORKTREE_ARG=true
                shift
            fi
            if [[ $# -gt 0 ]]; then
                echo "ERROR: Unexpected extra arguments: $*" >&2
                exit 1
            fi
            ;;
        -*)
            echo "ERROR: Unknown option: $1" >&2
            exit 1
            ;;
        *)
            if [[ "$HAS_WORKTREE_ARG" == "true" ]]; then
                echo "ERROR: Unexpected extra positional argument: $1" >&2
                exit 1
            fi
            WORKTREE_PATH="$1"
            HAS_WORKTREE_ARG=true
            shift
            ;;
    esac
done

if [[ "$HAS_WORKTREE_ARG" == "true" && "$RESET_ROOT" == "true" ]]; then
    echo "ERROR: Cannot combine a worktree path with --reset-root. Invoke one mode at a time." >&2
    exit 1
fi

canonicalize_path() {
    local p="$1"
    if [[ -d "$p" ]]; then
        (cd "$p" 2>/dev/null && pwd -P)
    elif [[ -e "$p" ]]; then
        local dir base canon_dir
        dir="$(dirname "$p")"
        base="$(basename "$p")"
        canon_dir="$(cd "$dir" 2>/dev/null && pwd -P)" || return 1
        printf '%s/%s\n' "${canon_dir%/}" "$base"
    else
        return 1
    fi
}

is_strictly_inside_dir() {
    local candidate="$1"
    local container="${2%/}"
    [[ -n "$container" && "$candidate" == "$container/"* && "$candidate" != "$container" ]]
}

is_branch_busy() {
    local target="$1"
    local repo_root="$2"
    local idx=0
    while IFS= read -r line; do
        if [[ "$line" =~ ^worktree[[:space:]]+ ]]; then
            idx=$((idx + 1))
        elif [[ $idx -gt 1 && "$line" =~ ^branch[[:space:]]+refs/heads/(.+)$ ]]; then
            if [[ "${BASH_REMATCH[1]}" == "$target" ]]; then
                return 0
            fi
        fi
    done < <(git -C "$repo_root" worktree list --porcelain 2>/dev/null || true)
    return 1
}

is_usable_local_branch() {
    local repo_root="$1"
    local candidate="$2"
    [[ -n "$candidate" ]] || return 1
    git -C "$repo_root" show-ref --verify --quiet "refs/heads/$candidate" 2>/dev/null || return 1
    if is_branch_busy "$candidate" "$repo_root"; then
        return 1
    fi
    return 0
}

resolve_default_branch() {
    local repo_root="$1"
    local candidate=""

    if candidate="$(git -C "$repo_root" symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null)"; then
        candidate="${candidate#origin/}"
        if is_usable_local_branch "$repo_root" "$candidate"; then
            printf '%s\n' "$candidate"
            return 0
        fi
    fi

    if candidate="$(git -C "$repo_root" config --get init.defaultBranch 2>/dev/null)"; then
        if is_usable_local_branch "$repo_root" "$candidate"; then
            printf '%s\n' "$candidate"
            return 0
        fi
    fi

    for fallback in main master trunk develop; do
        if is_usable_local_branch "$repo_root" "$fallback"; then
            printf '%s\n' "$fallback"
            return 0
        fi
    done

    while IFS= read -r branch; do
        if [[ -n "$branch" && "$branch" != workflow/verify/* && "$branch" != workflow/feature/* ]]; then
            if ! is_branch_busy "$branch" "$repo_root"; then
                printf '%s\n' "$branch"
                return 0
            fi
        fi
    done < <(git -C "$repo_root" for-each-ref --format='%(refname:short)' refs/heads/ 2>/dev/null || true)

    return 1
}

# 1. Verify Git repository and anchor to repository root
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "ERROR: Current directory is not inside a valid Git repository." >&2
    exit 1
fi

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [[ -z "$REPO_ROOT" ]]; then
    echo "ERROR: Unable to resolve Git repository root via 'git rev-parse --show-toplevel'." >&2
    exit 1
fi

REPO_ROOT_CANON="$(canonicalize_path "$REPO_ROOT" || true)"
if [[ -z "$REPO_ROOT_CANON" ]]; then
    echo "ERROR: Failed to canonicalize Git repository root: $REPO_ROOT" >&2
    exit 1
fi
REPO_ROOT_CANON="${REPO_ROOT_CANON%/}"

if [[ -d "$REPO_ROOT/.worktrees" ]]; then
    WORKTREES_CANON="$(canonicalize_path "$REPO_ROOT/.worktrees" || true)"
else
    WORKTREES_CANON="$REPO_ROOT_CANON/.worktrees"
fi
WORKTREES_CANON="${WORKTREES_CANON%/}"

# Collect registered worktrees (index 0 is always the primary worktree)
WT_RAW_LIST=()
WT_CANON_LIST=()
WT_BRANCH_LIST=()
WT_PRIMARY_LIST=()

curr_idx=-1
while IFS= read -r line; do
    if [[ "$line" =~ ^worktree[[:space:]]+(.+)$ ]]; then
        raw="${BASH_REMATCH[1]}"
        canon="$(canonicalize_path "$raw" 2>/dev/null || true)"
        canon="${canon%/}"
        curr_idx=$((curr_idx + 1))
        WT_RAW_LIST+=("$raw")
        WT_CANON_LIST+=("$canon")
        WT_BRANCH_LIST+=("")
        if [[ $curr_idx -eq 0 ]]; then
            WT_PRIMARY_LIST+=("true")
        else
            WT_PRIMARY_LIST+=("false")
        fi
    elif [[ $curr_idx -ge 0 && "$line" =~ ^branch[[:space:]]+refs/heads/(.+)$ ]]; then
        WT_BRANCH_LIST[$curr_idx]="${BASH_REMATCH[1]}"
    fi
done < <(git -C "$REPO_ROOT" worktree list --porcelain 2>/dev/null || true)

if [[ "$HAS_WORKTREE_ARG" == "true" ]]; then
    if [[ -z "$WORKTREE_PATH" ]]; then
        echo "ERROR: Worktree path must not be empty." >&2
        exit 1
    fi

    if [[ ! -e "$WORKTREE_PATH" ]]; then
        echo "ERROR: Worktree path does not exist: $WORKTREE_PATH" >&2
        exit 1
    fi

    TARGET_CANON="$(canonicalize_path "$WORKTREE_PATH" || true)"
    TARGET_CANON="${TARGET_CANON%/}"
    if [[ -z "$TARGET_CANON" ]]; then
        echo "ERROR: Unable to resolve canonical path for worktree: $WORKTREE_PATH" >&2
        exit 1
    fi

    if ! is_strictly_inside_dir "$TARGET_CANON" "$WORKTREES_CANON"; then
        echo "ERROR: Refusing to remove '$WORKTREE_PATH' ($TARGET_CANON): path is not strictly inside '$WORKTREES_CANON'." >&2
        exit 1
    fi

    MATCHED_IDX=-1
    for i in "${!WT_RAW_LIST[@]}"; do
        if [[ "${WT_PRIMARY_LIST[$i]}" == "true" ]]; then
            continue
        fi
        if [[ -n "${WT_CANON_LIST[$i]}" && "${WT_CANON_LIST[$i]}" == "$TARGET_CANON" ]]; then
            MATCHED_IDX="$i"
            break
        fi
    done

    if [[ $MATCHED_IDX -lt 0 ]]; then
        echo "ERROR: Refusing to remove '$WORKTREE_PATH' ($TARGET_CANON): path is not a registered non-primary Git worktree." >&2
        exit 1
    fi

    TARGET_RAW="${WT_RAW_LIST[$MATCHED_IDX]}"
    TARGET_BRANCH="${WT_BRANCH_LIST[$MATCHED_IDX]}"

    echo "Removing validated workflow worktree: $TARGET_RAW..."
    git -C "$REPO_ROOT" worktree remove --force -- "$TARGET_RAW" 2>/dev/null || true
    if [[ -d "$TARGET_RAW" ]]; then
        rm -rf -- "$TARGET_RAW"
    fi
    git -C "$REPO_ROOT" worktree prune

    if [[ -n "$TARGET_BRANCH" && ("$TARGET_BRANCH" == workflow/verify/* || "$TARGET_BRANCH" == workflow/feature/*) ]]; then
        echo "Deleting workflow ephemeral branch: $TARGET_BRANCH..."
        git -C "$REPO_ROOT" branch -D -- "$TARGET_BRANCH" 2>/dev/null || true
    fi

    echo "Worktree removal completed for: $TARGET_RAW"
    exit 0
fi

# Bulk cleanup mode (safe no-arg default, or explicit --reset-root)
if [[ "$RESET_ROOT" == "true" ]]; then
    echo "Resetting tracked changes to HEAD (--reset-root enabled)..."
    git -C "$REPO_ROOT" reset --hard HEAD

    echo "Cleaning untracked non-ignored files (preserving gitignored files, .agent_harness, .workflow_state.json, and .worktrees)..."
    git -C "$REPO_ROOT" clean -fd --exclude=.agent_harness --exclude=.workflow_state.json --exclude=.worktrees
fi

echo "Enumerating and pruning registered workflow worktrees strictly under '$WORKTREES_CANON'..."
for i in "${!WT_RAW_LIST[@]}"; do
    if [[ "${WT_PRIMARY_LIST[$i]}" == "true" ]]; then
        continue
    fi
    wt_canon="${WT_CANON_LIST[$i]}"
    wt_raw="${WT_RAW_LIST[$i]}"
    if [[ -z "$wt_canon" ]]; then
        continue
    fi
    if ! is_strictly_inside_dir "$wt_canon" "$WORKTREES_CANON"; then
        continue
    fi
    if [[ -d "$wt_raw" ]]; then
        echo "Removing active workflow worktree: $wt_raw..."
        git -C "$REPO_ROOT" worktree remove --force -- "$wt_raw" 2>/dev/null || true
        if [[ -d "$wt_raw" ]]; then
            rm -rf -- "$wt_raw"
        fi
    fi
done

git -C "$REPO_ROOT" worktree prune

echo "Pruning leftover workflow ephemeral branches (workflow/verify/*, workflow/feature/*)..."
current_branch="$(git -C "$REPO_ROOT" branch --show-current 2>/dev/null || true)"
if [[ "$current_branch" == workflow/verify/* || "$current_branch" == workflow/feature/* ]]; then
    target_checkout=""
    if is_usable_local_branch "$REPO_ROOT" "workflow/candidate-fixes"; then
        target_checkout="workflow/candidate-fixes"
    else
        target_checkout="$(resolve_default_branch "$REPO_ROOT" || true)"
    fi
    if [[ -n "$target_checkout" ]]; then
        echo "Active workspace is on workflow ephemeral branch '$current_branch'; switching to '$target_checkout'..."
        git -C "$REPO_ROOT" checkout "$target_checkout" 2>/dev/null || true
    fi
fi

while IFS= read -r b; do
    if [[ -n "$b" ]]; then
        echo "Deleting workflow ephemeral branch: $b..."
        git -C "$REPO_ROOT" branch -D -- "$b" 2>/dev/null || true
    fi
done < <(git -C "$REPO_ROOT" for-each-ref --format='%(refname:short)' refs/heads/workflow/verify/ refs/heads/workflow/feature/ 2>/dev/null || true)

echo "Workspace clean completed successfully."
exit 0
