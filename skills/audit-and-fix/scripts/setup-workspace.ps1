# Target workspace bootstrap script for Pilot (Windows PowerShell 7+)
[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$IntegrationBranch = "workflow/candidate-fixes",

    [Parameter(Mandatory = $false)]
    [switch]$AllowDirty,

    [Parameter(Mandatory = $false)]
    [switch]$SkipHarnessDir,

    [Parameter(Mandatory = $false)]
    [switch]$Resume,

    [Parameter(Mandatory = $false)]
    [switch]$Fresh
)

$ErrorActionPreference = "Stop"

function Write-Stderr {
    param([string]$Message)
    [Console]::Error.WriteLine($Message)
}

function Write-Utf8NoBomAtomic {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$Content
    )
    $encoding = [System.Text.UTF8Encoding]::new($false)
    $absPath = [System.IO.Path]::GetFullPath($Path)
    $parentDir = [System.IO.Path]::GetDirectoryName($absPath)
    if (-not [string]::IsNullOrEmpty($parentDir) -and -not (Test-Path -LiteralPath $parentDir)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }
    $tmp = Join-Path $parentDir (".workflow_state_tmp_" + [System.Guid]::NewGuid().ToString("N") + ".json")
    try {
        [System.IO.File]::WriteAllText($tmp, $Content, $encoding)
        [System.IO.File]::Move($tmp, $absPath, $true)
    } finally {
        if (Test-Path -LiteralPath $tmp) {
            Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
        }
    }
}

$repoRootRaw = git rev-parse --show-toplevel 2>$null
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($repoRootRaw)) {
    Write-Stderr "ERROR: Current directory is not inside a Git repository."
    exit 1
}
$repoRoot = [System.IO.Path]::GetFullPath($repoRootRaw.Trim())

# Verify git worktree command works
git -C $repoRoot worktree list --porcelain *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Stderr "ERROR: Git worktree support is unavailable in '$repoRoot'."
    exit 1
}

# Verify HEAD exists
$headSha = git -C $repoRoot rev-parse HEAD 2>$null
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($headSha)) {
    Write-Stderr "ERROR: Repository has no commits yet (HEAD is unborn)."
    exit 1
}
$headSha = $headSha.Trim()

# Working tree cleanliness check
if (-not $AllowDirty) {
    $dirty = @(git -C $repoRoot status --porcelain --untracked-files=normal 2>$null)
    if ($dirty.Count -gt 0) {
        Write-Stderr "ERROR: Working tree has uncommitted changes. Commit/stash them or pass -AllowDirty."
        exit 1
    }
}

# Ensure integration branch exists without checking it out
git -C $repoRoot show-ref --verify --quiet "refs/heads/$IntegrationBranch"
if ($LASTEXITCODE -ne 0) {
    git -C $repoRoot branch $IntegrationBranch $headSha
    if ($LASTEXITCODE -ne 0) {
        Write-Stderr "ERROR: Failed to create integration branch '$IntegrationBranch'."
        exit 1
    }
}
$integrationSha = (git -C $repoRoot rev-parse "refs/heads/$IntegrationBranch").Trim()

if (-not $SkipHarnessDir) {
    $harnessDir = Join-Path $repoRoot ".agent_harness"
    New-Item -ItemType Directory -Path $harnessDir -Force | Out-Null
}

$statePath = Join-Path $repoRoot ".workflow_state.json"
$shouldWriteFresh = $Fresh -or -not (Test-Path -LiteralPath $statePath) -or -not $Resume

if ($shouldWriteFresh) {
    $state = [ordered]@{
        state_version        = "2.0.0"
        iteration_index      = 0
        active_git_head      = $integrationSha
        iteration_start_head = $integrationSha
        integration_branch   = $IntegrationBranch
        semantic_memory      = [ordered]@{
            scope_mode   = "full"
            target_scope = "."
        }
        episodic_memory      = [ordered]@{
            resolved_findings                 = @()
            unverified_tombstones             = @()
            exhausted_implementation_findings = @()
            cumulative_patch_hashes           = @()
            active_regression_test_matrix     = @()
            regression_test_matrix_checksum   = ""
            historical_execution_digests      = @()
        }
        working_state        = [ordered]@{
            active_phase        = "STAGE_0_BOOTSTRAP"
            convergence_metrics = [ordered]@{
                iterations_completed        = 0
                total_resolved              = 0
                total_unverified_tombstones = 0
                total_exhausted             = 0
                oscillation_detected        = $false
            }
        }
    }
    $json = $state | ConvertTo-Json -Depth 10
    Write-Utf8NoBomAtomic -Path $statePath -Content ($json + "`n")
}

$result = [ordered]@{
    status             = "OK"
    repo_root          = $repoRoot
    integration_branch = $IntegrationBranch
    integration_sha    = $integrationSha
    state_file         = $statePath
    resumed            = (-not $shouldWriteFresh)
}
Write-Output ($result | ConvertTo-Json -Compress)
