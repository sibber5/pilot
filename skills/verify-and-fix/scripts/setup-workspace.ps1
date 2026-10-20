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

# 4. Check working tree cleanliness
$uncommitted = git status --porcelain
if ($uncommitted) {
    if (-not $AllowDirty) {
        Write-Warning "Target workspace contains uncommitted changes:`n$uncommitted"
        Write-Warning "It is strongly recommended to commit or stash changes before running the workflow."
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

# 6. Ensure .agent_harness/ directory exists
if (-not $SkipHarnessDir) {
    if (-not (Test-Path ".agent_harness")) {
        Write-Host "Creating target .agent_harness/ directory for zero-test reproduction scripts..."
        New-Item -ItemType Directory -Path ".agent_harness" -Force | Out-Null
    } else {
        Write-Host "Target .agent_harness/ directory is present."
    }
}

# 7. Initialize .workflow_state.json if absent
if (-not (Test-Path ".workflow_state.json")) {
    $headSha = (git rev-parse HEAD 2>$null)
    if ($headSha) { $headSha = $headSha.Trim() } else { $headSha = "HEAD" }
    $stateSkeleton = @{
        "`$schema" = "http://json-schema.org/draft-07/schema#"
        version = "1.0.0"
        iteration = 1
        max_iterations = 3
        status = "INITIALIZED"
        active_git_head = $headSha
        resolved_findings = @()
        unverified_tombstones = @()
        active_regression_suite = @()
        patch_history = @()
    } | ConvertTo-Json -Depth 5
    Set-Content -Path ".workflow_state.json" -Value $stateSkeleton -Encoding utf8
    Write-Host "Initialized target .workflow_state.json state machine."
} else {
    Write-Host "Target .workflow_state.json is present."
}

# 8. Prune any stale worktree metadata
Write-Host "Pruning stale worktrees..."
git worktree prune

Write-Host "==> Target workspace setup completed successfully."
exit 0
