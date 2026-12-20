#!/usr/bin/env bash
# Target workspace setup and hygiene validation script for POSIX/Linux/macOS
set -euo pipefail

INTEGRATION_BRANCH=""
ALLOW_DIRTY_FLAG=""
SKIP_HARNESS_FLAG=""
RESUME=false
FRESH=false
POSITIONAL=()

while [[ $# -gt 0 ]]; do
    case "$1" in
        --integration-branch)
            if [[ $# -lt 2 ]]; then
                echo "ERROR: --integration-branch requires a branch name." >&2
                exit 1
            fi
            INTEGRATION_BRANCH="$2"
            shift 2
            ;;
        --allow-dirty)
            ALLOW_DIRTY_FLAG="true"
            shift
            ;;
        --skip-harness-dir)
            SKIP_HARNESS_FLAG="true"
            shift
            ;;
        --resume)
            RESUME=true
            shift
            ;;
        --fresh)
            FRESH=true
            shift
            ;;
        --help|-h)
            echo "Usage: setup-workspace.sh [integration-branch] [allow-dirty] [skip-harness] [--allow-dirty] [--skip-harness-dir] [--resume | --fresh]"
            exit 0
            ;;
        --)
            shift
            while [[ $# -gt 0 ]]; do
                POSITIONAL+=("$1")
                shift
            done
            ;;
        -*)
            echo "ERROR: Unknown option: $1" >&2
            exit 1
            ;;
        *)
            POSITIONAL+=("$1")
            shift
            ;;
    esac
done

if [[ "$RESUME" == "true" && "$FRESH" == "true" ]]; then
    echo "ERROR: Cannot specify both --resume and --fresh." >&2
    exit 1
fi

POS_1="${POSITIONAL[0]:-}"
POS_2="${POSITIONAL[1]:-}"
POS_3="${POSITIONAL[2]:-}"

if [[ -z "$INTEGRATION_BRANCH" ]]; then
    INTEGRATION_BRANCH="${POS_1:-workflow/candidate-fixes}"
fi

if [[ -n "$ALLOW_DIRTY_FLAG" ]]; then
    ALLOW_DIRTY="$ALLOW_DIRTY_FLAG"
else
    ALLOW_DIRTY="${ALLOW_DIRTY:-${POS_2:-false}}"
fi

if [[ -n "$SKIP_HARNESS_FLAG" ]]; then
    SKIP_HARNESS="$SKIP_HARNESS_FLAG"
else
    SKIP_HARNESS="${SKIP_HARNESS:-${POS_3:-false}}"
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

write_fresh_workflow_state() {
    local state_path="$1"
    local integration_sha="$2"
    local integration_branch="${3:-workflow/candidate-fixes}"
    local bs='\'
    local escaped_branch
    escaped_branch="${integration_branch//"$bs"/"$bs$bs"}"
    escaped_branch="${escaped_branch//\"/\\\"}"
    local tmp_path="${state_path}.tmp.$$"
    if ! cat <<EOF > "$tmp_path"
{
  "state_version": "2.0.0",
  "iteration_index": 0,
  "active_git_head": "$integration_sha",
  "iteration_start_head": "$integration_sha",
  "integration_branch": "$escaped_branch",
  "semantic_memory": {
    "ast_cache_manifest": ".agent_harness/ast_cache/manifest.json",
    "global_symbol_count": 0,
    "indexed_languages": []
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
    "active_phase": "INITIALIZED",
    "active_domain": "global",
    "token_spend": {
      "prompt_tokens": 0,
      "completion_tokens": 0,
      "tokens_consumed": 0,
      "financial_spend_usd": 0.0
    },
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
    then
        rm -f "$tmp_path"
        return 1
    fi
    mv -f "$tmp_path" "$state_path"
}

update_workflow_state_heads() {
    local state_path="$1"
    local integration_sha="$2"
    local integration_branch="${3:-workflow/candidate-fixes}"
    local py_cmd=""

    if command -v python3 >/dev/null 2>&1 && python3 -c "import json" >/dev/null 2>&1; then
        py_cmd="python3"
    elif command -v python >/dev/null 2>&1 && python -c "import json" >/dev/null 2>&1; then
        py_cmd="python"
    fi

    if [[ -n "$py_cmd" ]]; then
        if ! "$py_cmd" - "$state_path" "$integration_sha" "$integration_branch" <<'PYEOF'
import json
import os
import sys
import tempfile

state_path, integration_sha, integration_branch = sys.argv[1], sys.argv[2], sys.argv[3]
try:
    with open(state_path, "r", encoding="utf-8-sig") as f:
        data = json.load(f)
except Exception as exc:
    sys.stderr.write(f"ERROR: Existing '.workflow_state.json' is invalid JSON. Pass --fresh to re-initialize it: {exc}\n")
    sys.exit(1)

if not isinstance(data, dict):
    sys.stderr.write("ERROR: Existing '.workflow_state.json' must be a JSON object. Pass --fresh to re-initialize it.\n")
    sys.exit(1)

data.pop("$schema", None)
data["active_git_head"] = integration_sha
data["iteration_start_head"] = integration_sha
data["integration_branch"] = integration_branch

abs_path = os.path.abspath(state_path)
parent_dir = os.path.dirname(abs_path) or "."
tmp_path = None
try:
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="\n",
        dir=parent_dir,
        prefix=".workflow_state_tmp_",
        suffix=".json",
        delete=False,
    ) as tmp_f:
        tmp_path = tmp_f.name
        json.dump(data, tmp_f, indent=2, ensure_ascii=False)
        tmp_f.write("\n")
        tmp_f.flush()
    os.replace(tmp_path, abs_path)
    tmp_path = None
finally:
    if tmp_path and os.path.exists(tmp_path):
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
PYEOF
        then
            exit 1
        fi
        return 0
    fi

    if command -v jq >/dev/null 2>&1; then
        local tmp_path="${state_path}.tmp.$$"
        if ! jq --arg sha "$integration_sha" --arg branch "$integration_branch" \
            'if type != "object" then error("expected JSON object") else del(."$schema") | .active_git_head = $sha | .iteration_start_head = $sha | .integration_branch = $branch end' \
            "$state_path" > "$tmp_path"; then
            rm -f "$tmp_path"
            echo "ERROR: Existing '.workflow_state.json' is invalid JSON or not a JSON object. Pass --fresh to re-initialize it." >&2
            exit 1
        fi
        mv -f "$tmp_path" "$state_path"
        return 0
    fi

    if command -v node >/dev/null 2>&1; then
        if ! node -e '
const fs = require("fs");
const path = require("path");
const [statePath, sha, branch] = process.argv.slice(1);
let data;
try {
  data = JSON.parse(fs.readFileSync(statePath, "utf8").replace(/^\uFEFF/, ""));
} catch (err) {
  console.error("ERROR: Existing .workflow_state.json is invalid JSON. Pass --fresh to re-initialize it: " + err.message);
  process.exit(1);
}
if (!data || typeof data !== "object" || Array.isArray(data)) {
  console.error("ERROR: Existing .workflow_state.json must be a JSON object. Pass --fresh to re-initialize it.");
  process.exit(1);
}
delete data["$schema"];
data.active_git_head = sha;
data.iteration_start_head = sha;
data.integration_branch = branch;
const absPath = path.resolve(statePath);
const tmp = path.join(path.dirname(absPath), `.workflow_state_tmp_${process.pid}_${Date.now()}.json`);
try {
  fs.writeFileSync(tmp, JSON.stringify(data, null, 2) + "\n", "utf8");
  fs.renameSync(tmp, absPath);
} finally {
  if (fs.existsSync(tmp)) {
    try { fs.unlinkSync(tmp); } catch (_) {}
  }
}
' "$state_path" "$integration_sha" "$integration_branch"; then
            exit 1
        fi
        return 0
    fi

    echo "ERROR: Unable to update existing '.workflow_state.json' (python3, python, jq, or node required). Pass --fresh to re-initialize." >&2
    exit 1
}

echo "==> Validating target workspace for automated defect workflow..."

# 1. Verify Git repository and anchor to repository root
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "ERROR: Current directory is not inside a valid Git repository." >&2
    exit 1
fi

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [[ -z "$REPO_ROOT" ]]; then
    echo "ERROR: Failed to resolve Git repository root via 'git rev-parse --show-toplevel'." >&2
    exit 1
fi

REPO_ROOT_CANON="$(canonicalize_path "$REPO_ROOT" || true)"
REPO_ROOT_CANON="${REPO_ROOT_CANON%/}"
if [[ -z "$REPO_ROOT_CANON" ]]; then
    echo "ERROR: Failed to canonicalize Git repository root: $REPO_ROOT" >&2
    exit 1
fi

# 2. Check for initial commit (HEAD unborn check)
HEAD_SHA="$(git -C "$REPO_ROOT" rev-parse --verify HEAD 2>/dev/null || true)"
if [[ -z "$HEAD_SHA" ]]; then
    echo "ERROR: Repository has no commits on the current branch. An initial commit is required before running the workflow." >&2
    exit 1
fi

# 3. Verify Git worktree support
if ! git -C "$REPO_ROOT" worktree list >/dev/null 2>&1; then
    echo "ERROR: Git worktrees are not supported by this Git version or environment." >&2
    exit 1
fi

# 4. Check working tree cleanliness anchored to repo root (excluding root workflow artifacts)
UNCOMMITTED="$(git -C "$REPO_ROOT" status --porcelain -- ":!/.agent_harness" ":!/.workflow_state.json" ":!/.worktrees")"
if [[ -n "$UNCOMMITTED" ]]; then
    if [[ "$ALLOW_DIRTY" != "true" ]]; then
        echo "ERROR: Target workspace contains uncommitted changes. Stash/commit changes or pass ALLOW_DIRTY=true / --allow-dirty to proceed:" >&2
        echo "$UNCOMMITTED" >&2
        exit 1
    else
        echo "Target workspace has uncommitted changes, proceeding (ALLOW_DIRTY=true)."
    fi
else
    echo "Working tree is clean."
fi

# 5. Ensure local integration branch exists and handle stale/unmerged state safely
BRANCH_REF="refs/heads/$INTEGRATION_BRANCH"
EXISTING_BRANCH_SHA="$(git -C "$REPO_ROOT" rev-parse --verify --quiet "$BRANCH_REF" 2>/dev/null || true)"
INTEGRATION_SHA="$HEAD_SHA"

if [[ -z "$EXISTING_BRANCH_SHA" ]]; then
    echo "Creating local integration branch '$INTEGRATION_BRANCH' from HEAD ($HEAD_SHA)..."
    git -C "$REPO_ROOT" branch -- "$INTEGRATION_BRANCH" HEAD
    INTEGRATION_SHA="$(git -C "$REPO_ROOT" rev-parse --verify "$BRANCH_REF")"
else
    if [[ "$EXISTING_BRANCH_SHA" == "$HEAD_SHA" ]]; then
        echo "Local integration branch '$INTEGRATION_BRANCH' is up to date with HEAD ($HEAD_SHA)."
        INTEGRATION_SHA="$EXISTING_BRANCH_SHA"
    elif git -C "$REPO_ROOT" merge-base --is-ancestor "$BRANCH_REF" HEAD 2>/dev/null; then
        echo "Fast-forwarding stale integration branch '$INTEGRATION_BRANCH' ($EXISTING_BRANCH_SHA -> $HEAD_SHA)..."
        git -C "$REPO_ROOT" branch -f -- "$INTEGRATION_BRANCH" HEAD
        INTEGRATION_SHA="$(git -C "$REPO_ROOT" rev-parse --verify "$BRANCH_REF")"
    else
        UNMERGED_COUNT="$(git -C "$REPO_ROOT" rev-list --count "HEAD..$BRANCH_REF" 2>/dev/null || echo "unknown")"
        if [[ "$RESUME" == "true" ]]; then
            echo "Resuming existing integration branch '$INTEGRATION_BRANCH' at $EXISTING_BRANCH_SHA ($UNMERGED_COUNT unmerged commit(s))."
            INTEGRATION_SHA="$EXISTING_BRANCH_SHA"
        elif [[ "$FRESH" == "true" ]]; then
            echo "Resetting integration branch '$INTEGRATION_BRANCH' ($EXISTING_BRANCH_SHA -> $HEAD_SHA) due to --fresh..."
            git -C "$REPO_ROOT" branch -f -- "$INTEGRATION_BRANCH" HEAD
            INTEGRATION_SHA="$(git -C "$REPO_ROOT" rev-parse --verify "$BRANCH_REF")"
        else
            echo "ERROR: Integration branch '$INTEGRATION_BRANCH' ($EXISTING_BRANCH_SHA) has $UNMERGED_COUNT unmerged commit(s) relative to HEAD ($HEAD_SHA). Pass --resume to continue the existing workflow session or --fresh to reset '$INTEGRATION_BRANCH' to HEAD and re-initialize .workflow_state.json." >&2
            exit 1
        fi
    fi
fi

# 6. Ensure .agent_harness/ and .agent_harness/ast_cache/ directories exist at repository root
if [[ "$SKIP_HARNESS" != "true" ]]; then
    HARNESS_DIR="$REPO_ROOT/.agent_harness"
    AST_CACHE_DIR="$HARNESS_DIR/ast_cache"
    if [[ ! -d "$HARNESS_DIR" ]]; then
        echo "Creating target .agent_harness/ directory for zero-test reproduction scripts..."
        mkdir -p "$HARNESS_DIR"
    else
        echo "Target .agent_harness/ directory is present."
    fi
    if [[ ! -d "$AST_CACHE_DIR" ]]; then
        echo "Creating target .agent_harness/ast_cache/ directory for deterministic AST caching..."
        mkdir -p "$AST_CACHE_DIR"
    else
        echo "Target .agent_harness/ast_cache/ directory is present."
    fi
fi

# 7. Initialize or update .workflow_state.json at repository root
STATE_PATH="$REPO_ROOT/.workflow_state.json"
if [[ "$FRESH" == "true" || ! -f "$STATE_PATH" ]]; then
    write_fresh_workflow_state "$STATE_PATH" "$INTEGRATION_SHA" "$INTEGRATION_BRANCH"
    echo "Initialized target .workflow_state.json state machine v2.0.0 (iteration_start_head=$INTEGRATION_SHA)."
else
    update_workflow_state_heads "$STATE_PATH" "$INTEGRATION_SHA" "$INTEGRATION_BRANCH"
    echo "Updated target .workflow_state.json heads (active_git_head=$INTEGRATION_SHA, iteration_start_head=$INTEGRATION_SHA, integration_branch=$INTEGRATION_BRANCH)."
fi

# 8. Safely prune registered stale worktrees strictly under <repo_root>/.worktrees/
echo "Pruning stale workflow worktrees under .worktrees/..."
if [[ -d "$REPO_ROOT/.worktrees" ]]; then
    WORKTREES_CANON="$(canonicalize_path "$REPO_ROOT/.worktrees" || true)"
else
    WORKTREES_CANON="$REPO_ROOT_CANON/.worktrees"
fi
WORKTREES_CANON="${WORKTREES_CANON%/}"

wt_idx=0
while IFS= read -r line; do
    if [[ "$line" =~ ^worktree[[:space:]]+(.+)$ ]]; then
        wt_raw="${BASH_REMATCH[1]}"
        if [[ $wt_idx -gt 0 ]]; then
            wt_canon="$(canonicalize_path "$wt_raw" 2>/dev/null || true)"
            wt_canon="${wt_canon%/}"
            if [[ -n "$wt_canon" ]] && is_strictly_inside_dir "$wt_canon" "$WORKTREES_CANON"; then
                echo "Removing registered workflow worktree: $wt_raw..."
                if ! git -C "$REPO_ROOT" worktree remove --force -- "$wt_raw" 2>/dev/null; then
                    echo "WARNING: Could not remove worktree '$wt_raw' via 'git worktree remove --force' (may be locked or in use); skipping." >&2
                fi
            fi
        fi
        wt_idx=$((wt_idx + 1))
    fi
done < <(git -C "$REPO_ROOT" worktree list --porcelain 2>/dev/null || true)

git -C "$REPO_ROOT" worktree prune

echo "==> Target workspace setup completed successfully."
exit 0
