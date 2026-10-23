# Target workspace setup and hygiene validation script for Windows PowerShell 7+
[CmdletBinding()]
param(
    [Parameter(Mandatory=$false)]
    [string]$IntegrationBranch = "workflow/candidate-fixes",

    [Parameter(Mandatory=$false)]
    [switch]$AllowDirty,

    [Parameter(Mandatory=$false)]
    [switch]$SkipHarnessDir
)

$ErrorActionPreference = "Stop"

Write-Host "==> Validating target workspace for automated defect workflow..."

# 1. Verify Git repository
try {
    $isGit = git rev-parse --is-inside-work-tree 2>$null
    if ($LASTEXITCODE -ne 0 -or $isGit -ne "true") {
        Write-Error "Current directory is not inside a valid Git repository."
        exit 1
    }
} catch {
    Write-Error "Failed to execute git. Ensure Git is installed and available in PATH."
    exit 1
}

# 2. Check for initial commit (HEAD unborn check)
$hasHead = git rev-parse --verify HEAD 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Error "Repository has no commits on the current branch. An initial commit is required before running the workflow."
    exit 1
}

# 3. Verify Git worktree support
try {
    git worktree list 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Git worktrees are not supported by this Git version or environment."
        exit 1
    }
} catch {
    Write-Error "Git worktree command failed."
    exit 1
}

# 4. Check working tree cleanliness (excluding workflow artifacts and secondary worktrees)
$uncommitted = git status --porcelain -- ":!.agent_harness" ":!.workflow_state.json" ":!.worktrees"
if ($uncommitted) {
    if (-not $AllowDirty) {
        Write-Error "Target workspace contains uncommitted changes. Stash or commit changes before running workflow, or pass -AllowDirty to proceed:`n$uncommitted"
        exit 1
    } else {
        Write-Host "Target workspace has uncommitted changes, proceeding (-AllowDirty active)."
    }
} else {
    Write-Host "Working tree is clean."
}

# 5. Ensure local integration branch exists
git rev-parse --verify --quiet "refs/heads/$IntegrationBranch" 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Creating local integration branch '$IntegrationBranch' from HEAD..."
    git branch $IntegrationBranch HEAD
} else {
    Write-Host "Local integration branch '$IntegrationBranch' is present."
}

# 6. Ensure .agent_harness/ and .agent_harness/ast_cache/ directories exist
if (-not $SkipHarnessDir) {
    if (-not (Test-Path ".agent_harness")) {
        Write-Host "Creating target .agent_harness/ directory for zero-test reproduction scripts..."
        New-Item -ItemType Directory -Path ".agent_harness" -Force | Out-Null
    } else {
        Write-Host "Target .agent_harness/ directory is present."
    }
    if (-not (Test-Path ".agent_harness/ast_cache")) {
        Write-Host "Creating target .agent_harness/ast_cache/ directory for deterministic AST caching..."
        New-Item -ItemType Directory -Path ".agent_harness/ast_cache" -Force | Out-Null
    } else {
        Write-Host "Target .agent_harness/ast_cache/ directory is present."
    }
}

# 7. Initialize .workflow_state.json if absent
if (-not (Test-Path ".workflow_state.json")) {
    $headSha = (git rev-parse HEAD 2>$null)
    if ($headSha) { $headSha = $headSha.Trim() } else { $headSha = "HEAD" }
    $stateSkeleton = @{
        "`$schema" = "http://json-schema.org/draft-07/schema#"
        iteration_completed = 0
        active_git_head = $headSha
        cumulative_resolved_findings = @()
        unverified_tombstones = @()
        exhausted_implementation_findings = @()
        active_regression_test_matrix = @()
        cumulative_cost = @{
            tokens_consumed = 0
            financial_spend_usd = 0.0
        }
        patch_history = @()
    } | ConvertTo-Json -Depth 5
    Set-Content -Path ".workflow_state.json" -Value $stateSkeleton -Encoding utf8
    Write-Host "Initialized target .workflow_state.json state machine."
} else {
    Write-Host "Target .workflow_state.json is present."
}

# 8. Clean stale worktree directories and prune worktree metadata
Write-Host "Pruning stale worktrees..."
if (Test-Path ".worktrees") {
    Get-ChildItem -Path ".worktrees" -Directory | ForEach-Object {
        Write-Host "Cleaning stale worktree directory: $($_.FullName)..."
        Remove-Item -Recurse -Force $_.FullName -ErrorAction SilentlyContinue
    }
}
git worktree prune

Write-Host "==> Target workspace setup completed successfully."
exit 0
