# Target workspace setup and hygiene validation script for Windows PowerShell 7+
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

function Get-PathComparison {
    if ($IsWindows -or $env:OS -eq "Windows_NT") {
        return [System.StringComparison]::OrdinalIgnoreCase
    }
    return [System.StringComparison]::Ordinal
}

function Resolve-CanonicalPath {
    param([Parameter(Mandatory = $true)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) {
        return $null
    }
    try {
        $item = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
        $resolved = $item.FullName
        if ($item.LinkTarget) {
            $target = $item.ResolveLinkTarget($true)
            if ($null -ne $target) {
                $resolved = $target.FullName
            }
        }
        return [System.IO.Path]::GetFullPath($resolved).TrimEnd('\', '/')
    } catch {
        return $null
    }
}

function Test-IsStrictlyInsideDir {
    param(
        [Parameter(Mandatory = $true)][string]$CandidatePath,
        [Parameter(Mandatory = $true)][string]$ContainerDir
    )
    $cmp = Get-PathComparison
    $prefix = $ContainerDir.TrimEnd('\', '/') + [System.IO.Path]::DirectorySeparatorChar
    return $CandidatePath.StartsWith($prefix, $cmp) -and ($CandidatePath.Length -gt $prefix.Length)
}

function Write-Utf8NoBom {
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
    } catch {
        if (Test-Path -LiteralPath $tmp) {
            Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
        }
        throw
    } finally {
        if (Test-Path -LiteralPath $tmp) {
            Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
        }
    }
}

function Write-FreshWorkflowState {
    param(
        [Parameter(Mandatory = $true)][string]$StatePath,
        [Parameter(Mandatory = $true)][string]$IntegrationSha,
        [Parameter(Mandatory = $false)][string]$IntegrationBranchName = "workflow/candidate-fixes"
    )
    $stateSkeleton = [ordered]@{
        state_version        = "2.0.0"
        iteration_index      = 0
        active_git_head      = $IntegrationSha
        iteration_start_head = $IntegrationSha
        integration_branch   = $IntegrationBranchName
        semantic_memory      = [ordered]@{
            ast_cache_manifest  = ".agent_harness/ast_cache/manifest.json"
            global_symbol_count = 0
            indexed_languages   = @()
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
            active_phase        = "INITIALIZED"
            active_domain       = "global"
            token_spend         = [ordered]@{
                prompt_tokens       = 0
                completion_tokens   = 0
                tokens_consumed     = 0
                financial_spend_usd = 0.0
            }
            convergence_metrics = [ordered]@{
                iterations_completed        = 0
                total_resolved              = 0
                total_unverified_tombstones = 0
                total_exhausted             = 0
                oscillation_detected        = $false
            }
        }
    } | ConvertTo-Json -Depth 100
    Write-Utf8NoBom -Path $StatePath -Content ($stateSkeleton + "`n")
}

function Update-WorkflowStateHeads {
    param(
        [Parameter(Mandatory = $true)][string]$StatePath,
        [Parameter(Mandatory = $true)][string]$IntegrationSha,
        [Parameter(Mandatory = $false)][string]$IntegrationBranchName = "workflow/candidate-fixes"
    )
    try {
        $raw = Get-Content -LiteralPath $StatePath -Raw -Encoding utf8
        $state = $raw | ConvertFrom-Json
    } catch {
        Write-Stderr "ERROR: Existing '.workflow_state.json' is invalid JSON. Pass -Fresh to re-initialize it: $_"
        exit 1
    }

    if ($null -eq $state -or -not ($state -is [PSCustomObject])) {
        Write-Stderr "ERROR: Existing '.workflow_state.json' must be a JSON object. Pass -Fresh to re-initialize it."
        exit 1
    }

    if ($null -ne $state.PSObject.Properties['$schema']) {
        $state.PSObject.Properties.Remove('$schema')
    }

    if ($null -ne $state.PSObject.Properties['active_git_head']) {
        $state.active_git_head = $IntegrationSha
    } else {
        $state | Add-Member -NotePropertyName 'active_git_head' -NotePropertyValue $IntegrationSha
    }

    if ($null -ne $state.PSObject.Properties['iteration_start_head']) {
        $state.iteration_start_head = $IntegrationSha
    } else {
        $state | Add-Member -NotePropertyName 'iteration_start_head' -NotePropertyValue $IntegrationSha
    }

    if ($null -ne $state.PSObject.Properties['integration_branch']) {
        $state.integration_branch = $IntegrationBranchName
    } else {
        $state | Add-Member -NotePropertyName 'integration_branch' -NotePropertyValue $IntegrationBranchName
    }

    $updatedJson = $state | ConvertTo-Json -Depth 100
    Write-Utf8NoBom -Path $StatePath -Content ($updatedJson + "`n")
}

if ($Resume -and $Fresh) {
    Write-Stderr "ERROR: Cannot specify both -Resume and -Fresh."
    exit 1
}

Write-Host "==> Validating target workspace for automated defect workflow..."

# 1. Verify Git repository and anchor to repository root
try {
    $isGit = (git rev-parse --is-inside-work-tree 2>$null)
    if ($LASTEXITCODE -ne 0 -or -not $isGit -or $isGit.Trim() -ne "true") {
        Write-Stderr "ERROR: Current directory is not inside a valid Git repository."
        exit 1
    }
} catch {
    Write-Stderr "ERROR: Failed to execute git. Ensure Git is installed and available in PATH."
    exit 1
}

$repoRootRaw = (git rev-parse --show-toplevel 2>$null)
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($repoRootRaw)) {
    Write-Stderr "ERROR: Failed to resolve Git repository root via 'git rev-parse --show-toplevel'."
    exit 1
}
$repoRoot = Resolve-CanonicalPath -Path $repoRootRaw.Trim()
if (-not $repoRoot) {
    Write-Stderr "ERROR: Unable to canonicalize Git repository root: $repoRootRaw"
    exit 1
}

# 2. Check for initial commit (HEAD unborn check)
$headSha = (git -C $repoRoot rev-parse --verify HEAD 2>$null)
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($headSha)) {
    Write-Stderr "ERROR: Repository has no commits on the current branch. An initial commit is required before running the workflow."
    exit 1
}
$headSha = $headSha.Trim()

# 3. Verify Git worktree support
try {
    git -C $repoRoot worktree list 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Stderr "ERROR: Git worktrees are not supported by this Git version or environment."
        exit 1
    }
} catch {
    Write-Stderr "ERROR: Git worktree command failed."
    exit 1
}

# 4. Check working tree cleanliness anchored to repo root (excluding root workflow artifacts)
$uncommitted = git -C $repoRoot status --porcelain -- ":!/.agent_harness" ":!/.workflow_state.json" ":!/.worktrees"
if ($uncommitted) {
    if (-not $AllowDirty) {
        Write-Stderr ("ERROR: Target workspace contains uncommitted changes. Stash or commit changes before running workflow, or pass -AllowDirty to proceed:`n" + ($uncommitted -join "`n"))
        exit 1
    } else {
        Write-Host "Target workspace has uncommitted changes, proceeding (-AllowDirty active)."
    }
} else {
    Write-Host "Working tree is clean."
}

# 5. Ensure local integration branch exists and handle stale/unmerged state safely
$branchRef = "refs/heads/$IntegrationBranch"
$existingBranchSha = (git -C $repoRoot rev-parse --verify --quiet $branchRef 2>$null)
$branchExists = ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($existingBranchSha))
$integrationSha = $headSha

if (-not $branchExists) {
    Write-Host "Creating local integration branch '$IntegrationBranch' from HEAD ($headSha)..."
    git -C $repoRoot branch -- $IntegrationBranch HEAD
    if ($LASTEXITCODE -ne 0) {
        Write-Stderr "ERROR: Failed to create integration branch '$IntegrationBranch'."
        exit 1
    }
    $integrationSha = (git -C $repoRoot rev-parse --verify $branchRef).Trim()
} else {
    $existingBranchSha = $existingBranchSha.Trim()
    if ($existingBranchSha -eq $headSha) {
        Write-Host "Local integration branch '$IntegrationBranch' is up to date with HEAD ($headSha)."
        $integrationSha = $existingBranchSha
    } else {
        git -C $repoRoot merge-base --is-ancestor $branchRef HEAD 2>$null
        $isStrictAncestor = ($LASTEXITCODE -eq 0)

        if ($isStrictAncestor) {
            Write-Host "Fast-forwarding stale integration branch '$IntegrationBranch' ($existingBranchSha -> $headSha)..."
            git -C $repoRoot branch -f -- $IntegrationBranch HEAD
            if ($LASTEXITCODE -ne 0) {
                Write-Stderr "ERROR: Failed to fast-forward '$IntegrationBranch' to HEAD."
                exit 1
            }
            $integrationSha = (git -C $repoRoot rev-parse --verify $branchRef).Trim()
        } else {
            $unmergedCount = (git -C $repoRoot rev-list --count "HEAD..$branchRef" 2>$null)
            if ($unmergedCount) { $unmergedCount = $unmergedCount.Trim() } else { $unmergedCount = "unknown" }

            if ($Resume) {
                Write-Host "Resuming existing integration branch '$IntegrationBranch' at $existingBranchSha ($unmergedCount unmerged commit(s))."
                $integrationSha = $existingBranchSha
            } elseif ($Fresh) {
                Write-Host "Resetting integration branch '$IntegrationBranch' ($existingBranchSha -> $headSha) due to -Fresh..."
                git -C $repoRoot branch -f -- $IntegrationBranch HEAD
                if ($LASTEXITCODE -ne 0) {
                    Write-Stderr "ERROR: Failed to reset integration branch '$IntegrationBranch' to HEAD."
                    exit 1
                }
                $integrationSha = (git -C $repoRoot rev-parse --verify $branchRef).Trim()
            } else {
                Write-Stderr "ERROR: Integration branch '$IntegrationBranch' ($existingBranchSha) has $unmergedCount unmerged commit(s) relative to HEAD ($headSha). Pass -Resume to continue the existing workflow session or -Fresh to reset '$IntegrationBranch' to HEAD and re-initialize .workflow_state.json."
                exit 1
            }
        }
    }
}

# 6. Ensure .agent_harness/ and .agent_harness/ast_cache/ directories exist at repository root
if (-not $SkipHarnessDir) {
    $harnessDir = Join-Path $repoRoot ".agent_harness"
    $astCacheDir = Join-Path $harnessDir "ast_cache"

    if (-not (Test-Path -LiteralPath $harnessDir)) {
        Write-Host "Creating target .agent_harness/ directory for zero-test reproduction scripts..."
        New-Item -ItemType Directory -Path $harnessDir -Force | Out-Null
    } else {
        Write-Host "Target .agent_harness/ directory is present."
    }
    if (-not (Test-Path -LiteralPath $astCacheDir)) {
        Write-Host "Creating target .agent_harness/ast_cache/ directory for deterministic AST caching..."
        New-Item -ItemType Directory -Path $astCacheDir -Force | Out-Null
    } else {
        Write-Host "Target .agent_harness/ast_cache/ directory is present."
    }
}

# 7. Initialize or update .workflow_state.json at repository root
$statePath = Join-Path $repoRoot ".workflow_state.json"
if ($Fresh -or -not (Test-Path -LiteralPath $statePath)) {
    Write-FreshWorkflowState -StatePath $statePath -IntegrationSha $integrationSha -IntegrationBranchName $IntegrationBranch
    Write-Host "Initialized target .workflow_state.json state machine v2.0.0 (iteration_start_head=$integrationSha)."
} else {
    Update-WorkflowStateHeads -StatePath $statePath -IntegrationSha $integrationSha -IntegrationBranchName $IntegrationBranch
    Write-Host "Updated target .workflow_state.json heads (active_git_head=$integrationSha, iteration_start_head=$integrationSha, integration_branch=$IntegrationBranch)."
}

# 8. Safely prune registered stale worktrees strictly under <repo_root>/.worktrees/
Write-Host "Pruning stale workflow worktrees under .worktrees/..."
$worktreesRaw = Join-Path $repoRoot ".worktrees"
$worktreesRoot = if (Test-Path -LiteralPath $worktreesRaw) {
    Resolve-CanonicalPath -Path $worktreesRaw
} else {
    [System.IO.Path]::GetFullPath($worktreesRaw).TrimEnd('\', '/')
}

$wtLines = @(git -C $repoRoot worktree list --porcelain 2>$null)
$wtIndex = 0
foreach ($line in $wtLines) {
    if ($line -match "^worktree\s+(.+)$") {
        $rawPath = $Matches[1].Trim()
        if ($wtIndex -gt 0) {
            $canonPath = Resolve-CanonicalPath -Path $rawPath
            if ($canonPath -and (Test-IsStrictlyInsideDir -CandidatePath $canonPath -ContainerDir $worktreesRoot)) {
                Write-Host "Removing registered workflow worktree: $canonPath..."
                git -C $repoRoot worktree remove --force -- $canonPath 2>$null
                if ($LASTEXITCODE -ne 0) {
                    Write-Warning "Could not remove worktree '$canonPath' via 'git worktree remove --force' (may be locked or in use); skipping."
                }
            }
        }
        $wtIndex++
    }
}
git -C $repoRoot worktree prune

Write-Host "==> Target workspace setup completed successfully."
exit 0
