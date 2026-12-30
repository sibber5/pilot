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
    [switch]$Fresh,

    [Parameter(Mandatory = $false)]
    [switch]$ResetIntegrationBranch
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
$statePath = Join-Path $repoRoot ".workflow_state.json"
$effectiveAllowDirty = [bool]$AllowDirty
if (-not $effectiveAllowDirty -and $Resume -and -not $Fresh -and (Test-Path -LiteralPath $statePath)) {
    try {
        $resumeObj = Get-Content -LiteralPath $statePath -Raw -Encoding UTF8 | ConvertFrom-Json
        if (
            $null -ne $resumeObj -and
            $null -ne $resumeObj.semantic_memory -and
            $resumeObj.semantic_memory.allow_dirty -is [bool] -and
            $resumeObj.semantic_memory.allow_dirty -eq $true
        ) {
            $effectiveAllowDirty = $true
        }
    } catch {
        # Fail closed if existing state is unreadable or invalid
    }
}
if (-not $effectiveAllowDirty) {
    $dirty = @(git -C $repoRoot status --porcelain --untracked-files=normal 2>$null)
    if ($dirty.Count -gt 0) {
        Write-Stderr "ERROR: Working tree has uncommitted changes. Commit/stash them or pass -AllowDirty."
        exit 1
    }
}

# Detect repository default branch
$defaultBranch = ""
$originHead = git -C $repoRoot symbolic-ref --short refs/remotes/origin/HEAD 2>$null
if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($originHead)) {
    $defaultBranch = ($originHead.Trim() -replace '^origin/', '')
}
if ([string]::IsNullOrWhiteSpace($defaultBranch)) {
    $currentBr = git -C $repoRoot branch --show-current 2>$null
    if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($currentBr) -and -not $currentBr.Trim().StartsWith("workflow/")) {
        $defaultBranch = $currentBr.Trim()
    } else {
        $defaultBranch = "main"
    }
}

# Locally exclude Pilot runtime artifacts without modifying tracked .gitignore
$excludePathRaw = git -C $repoRoot rev-parse --git-path info/exclude 2>$null
if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($excludePathRaw)) {
    $excludeFile = $excludePathRaw.Trim()
    if (-not [System.IO.Path]::IsPathRooted($excludeFile)) {
        $excludeFile = Join-Path $repoRoot $excludeFile
    }
    $excludeDir = [System.IO.Path]::GetDirectoryName($excludeFile)
    if (-not (Test-Path -LiteralPath $excludeDir)) {
        New-Item -ItemType Directory -Path $excludeDir -Force | Out-Null
    }
    $existingLines = @()
    if (Test-Path -LiteralPath $excludeFile) {
        $existingLines = @(Get-Content -LiteralPath $excludeFile -Encoding UTF8)
    }
    $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
    $toAdd = @()
    foreach ($entry in @(".worktrees/", ".agent_harness/", ".workflow_state.json")) {
        if ($existingLines -notcontains $entry) {
            $toAdd += $entry
        }
    }
    if ($toAdd.Count -gt 0) {
        $newContent = ($existingLines + $toAdd) -join "`n"
        [System.IO.File]::WriteAllText($excludeFile, $newContent + "`n", $utf8NoBom)
    }
}

$shouldWriteFresh = $false
if ($Fresh -or -not (Test-Path -LiteralPath $statePath)) {
    $shouldWriteFresh = $true
} elseif (-not $Resume) {
    $existingPhase = ""
    try {
        $existingObj = Get-Content -LiteralPath $statePath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($null -ne $existingObj -and $null -ne $existingObj.working_state -and $null -ne $existingObj.working_state.active_phase) {
            $existingPhase = ([string]$existingObj.working_state.active_phase).Trim().ToUpperInvariant()
        }
    } catch {
        $existingPhase = "INVALID"
    }
    if ($existingPhase -in @("COMPLETED", "ABORTED")) {
        $shouldWriteFresh = $true
    } else {
        Write-Stderr "ERROR: Active .workflow_state.json already exists (phase: $(if ($existingPhase) { $existingPhase } else { 'UNKNOWN' })). Pass -Resume to continue or -Fresh to overwrite."
        exit 1
    }
}

# Ensure integration branch exists without checking it out; handle stale branches on fresh runs
git -C $repoRoot show-ref --verify --quiet "refs/heads/$IntegrationBranch"
if ($LASTEXITCODE -ne 0) {
    git -C $repoRoot branch $IntegrationBranch $headSha
    if ($LASTEXITCODE -ne 0) {
        Write-Stderr "ERROR: Failed to create integration branch '$IntegrationBranch'."
        exit 1
    }
} elseif ($shouldWriteFresh) {
    $existingIntSha = (git -C $repoRoot rev-parse "refs/heads/$IntegrationBranch").Trim()
    if ($existingIntSha -ne $headSha) {
        $canFastForward = $false
        if ($ResetIntegrationBranch) {
            $canFastForward = $true
        } else {
            git -C $repoRoot merge-base --is-ancestor $existingIntSha $headSha *> $null
            if ($LASTEXITCODE -eq 0) {
                $canFastForward = $true
            }
        }
        if ($canFastForward) {
            git -C $repoRoot branch -f $IntegrationBranch $headSha
            if ($LASTEXITCODE -ne 0) {
                Write-Stderr "ERROR: Failed to update integration branch '$IntegrationBranch' to HEAD."
                exit 1
            }
        } else {
            $shortInt = $existingIntSha.Substring(0, [Math]::Min(7, $existingIntSha.Length))
            $shortHead = $headSha.Substring(0, [Math]::Min(7, $headSha.Length))
            Write-Stderr "ERROR: Integration branch '$IntegrationBranch' ($shortInt) has unmerged commits not in HEAD ($shortHead). Merge or delete it, pass -Resume, use -IntegrationBranch <name>, or pass -ResetIntegrationBranch to reset it to HEAD."
            exit 1
        }
    }
}
$integrationSha = (git -C $repoRoot rev-parse "refs/heads/$IntegrationBranch").Trim()

if (-not $SkipHarnessDir) {
    $harnessDir = Join-Path $repoRoot ".agent_harness"
    New-Item -ItemType Directory -Path $harnessDir -Force | Out-Null
    if ($shouldWriteFresh) {
        $unitsDir = Join-Path $harnessDir "units"
        if (Test-Path -LiteralPath $unitsDir) {
            Remove-Item -LiteralPath $unitsDir -Recurse -Force
        }
        foreach ($item in @(Get-ChildItem -LiteralPath $harnessDir -File -ErrorAction SilentlyContinue)) {
            $n = $item.Name
            if (
                $n.StartsWith("reproduce_") -or
                $n.StartsWith("audit_") -or
                $n.StartsWith("verify_") -or
                $n -in @("work_units.json", "baseline_failures.json", "test_baseline_checksums.json") -or
                $n.EndsWith(".diff") -or
                $n.EndsWith("_review.xml") -or
                $n.EndsWith("_criteria.txt") -or
                $n.EndsWith("_msg.txt") -or
                $n.EndsWith("_f2p.log") -or
                $n.EndsWith("_p2p.log") -or
                $n.EndsWith("_cp.log")
            ) {
                Remove-Item -LiteralPath $item.FullName -Force
            }
        }
    }
}

if ($shouldWriteFresh) {
    $state = [ordered]@{
        state_version           = "2.0.0"
        iterations_completed    = 0
        run_baseline_head       = $integrationSha
        previous_iteration_head = ""
        active_git_head         = $integrationSha
        iteration_start_head    = $integrationSha
        integration_branch      = $IntegrationBranch
        default_branch          = $defaultBranch
        semantic_memory         = [ordered]@{
            scope_mode   = "full"
            target_scope = "."
            allow_dirty  = [bool]$AllowDirty
        }
        episodic_memory         = [ordered]@{
            resolved_findings                 = @()
            unverified_tombstones             = @()
            exhausted_implementation_findings = @()
            cumulative_patch_hashes           = @()
        }
        working_state           = [ordered]@{
            active_phase        = "STAGE_0_BOOTSTRAP"
            convergence_metrics = [ordered]@{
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
