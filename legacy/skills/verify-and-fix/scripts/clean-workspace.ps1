# Workspace rollback, hygiene, and worktree pruning script for Windows PowerShell 7+
[CmdletBinding()]
param(
    [Parameter(Mandatory = $false, Position = 0)]
    [string]$WorktreePath,

    [Parameter(Mandatory = $false)]
    [switch]$ResetRoot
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

function Get-RegisteredWorktrees {
    param([Parameter(Mandatory = $true)][string]$RepoRoot)
    $lines = @(git -C $RepoRoot worktree list --porcelain 2>$null)
    $entries = @()
    $current = $null
    $index = 0

    foreach ($line in $lines) {
        if ($line -match "^worktree\s+(.+)$") {
            if ($null -ne $current) {
                $entries += $current
            }
            $rawPath = $Matches[1].Trim()
            $current = [PSCustomObject]@{
                RawPath       = $rawPath
                CanonicalPath = Resolve-CanonicalPath -Path $rawPath
                Branch        = $null
                IsPrimary     = ($index -eq 0)
            }
            $index++
        } elseif ($null -ne $current -and $line -match "^branch\s+refs/heads/(.+)$") {
            $current.Branch = $Matches[1].Trim()
        }
    }

    if ($null -ne $current) {
        $entries += $current
    }
    return $entries
}

function Remove-ValidatedWorktree {
    param(
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $true)][string]$WorktreeCanonPath
    )
    git -C $RepoRoot worktree remove --force -- $WorktreeCanonPath 2>$null
    if (Test-Path -LiteralPath $WorktreeCanonPath) {
        for ($attempt = 1; $attempt -le 3; $attempt++) {
            Start-Sleep -Milliseconds (500 * $attempt)
            try {
                Remove-Item -LiteralPath $WorktreeCanonPath -Recurse -Force -ErrorAction Stop
                break
            } catch {
                Write-Warning "Attempt $attempt to remove validated worktree '$WorktreeCanonPath' failed (file lock): $_"
            }
        }
    }
}

function Resolve-DefaultBranch {
    param(
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $false)][string[]]$UnavailableBranches = @()
    )

    $unavailableSet = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::Ordinal)
    foreach ($ub in $UnavailableBranches) {
        if ($ub) { [void]$unavailableSet.Add($ub) }
    }

    function Test-UsableLocalBranch([string]$Candidate) {
        if ([string]::IsNullOrWhiteSpace($Candidate)) { return $false }
        if ($unavailableSet.Contains($Candidate)) { return $false }
        git -C $RepoRoot show-ref --verify --quiet "refs/heads/$Candidate" 2>$null
        return ($LASTEXITCODE -eq 0)
    }

    $originHead = (git -C $RepoRoot symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>$null)
    if ($LASTEXITCODE -eq 0 -and $originHead) {
        $candidate = $originHead.Trim() -replace "^origin/", ""
        if (Test-UsableLocalBranch $candidate) {
            return $candidate
        }
    }

    $initDefault = (git -C $RepoRoot config --get init.defaultBranch 2>$null)
    if ($LASTEXITCODE -eq 0 -and $initDefault) {
        $candidate = $initDefault.Trim()
        if (Test-UsableLocalBranch $candidate) {
            return $candidate
        }
    }

    foreach ($fallback in @("main", "master", "trunk", "develop")) {
        if (Test-UsableLocalBranch $fallback) {
            return $fallback
        }
    }

    $localBranches = @(git -C $RepoRoot for-each-ref --format="%(refname:short)" refs/heads/ 2>$null)
    foreach ($branch in $localBranches) {
        $b = $branch.Trim()
        if ($b -and -not ($b -like "workflow/verify/*" -or $b -like "workflow/feature/*") -and -not $unavailableSet.Contains($b)) {
            return $b
        }
    }

    return $null
}

# 1. Verify Git repository and anchor to repository root
$isGit = (git rev-parse --is-inside-work-tree 2>$null)
if ($LASTEXITCODE -ne 0 -or ($isGit -and $isGit.Trim() -ne "true") -or -not $isGit) {
    Write-Stderr "ERROR: Current directory is not inside a valid Git repository."
    exit 1
}

$repoRootRaw = (git rev-parse --show-toplevel 2>$null)
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($repoRootRaw)) {
    Write-Stderr "ERROR: Unable to resolve Git repository root via 'git rev-parse --show-toplevel'."
    exit 1
}
$repoRoot = Resolve-CanonicalPath -Path $repoRootRaw.Trim()
if (-not $repoRoot) {
    Write-Stderr "ERROR: Failed to canonicalize Git repository root: $repoRootRaw"
    exit 1
}

$worktreesRaw = Join-Path $repoRoot ".worktrees"
$worktreesRoot = if (Test-Path -LiteralPath $worktreesRaw) {
    Resolve-CanonicalPath -Path $worktreesRaw
} else {
    [System.IO.Path]::GetFullPath($worktreesRaw).TrimEnd('\', '/')
}

$hasWorktreeArg = $PSBoundParameters.ContainsKey("WorktreePath")
if ($hasWorktreeArg -and $ResetRoot) {
    Write-Stderr "ERROR: Cannot combine -WorktreePath with -ResetRoot. Invoke one mode at a time."
    exit 1
}

$cmp = Get-PathComparison
$registeredWorktrees = Get-RegisteredWorktrees -RepoRoot $repoRoot

if ($hasWorktreeArg) {
    if ([string]::IsNullOrWhiteSpace($WorktreePath)) {
        Write-Stderr "ERROR: -WorktreePath must not be empty."
        exit 1
    }

    if (-not (Test-Path -LiteralPath $WorktreePath)) {
        Write-Stderr "ERROR: Worktree path does not exist: $WorktreePath"
        exit 1
    }

    $targetCanon = Resolve-CanonicalPath -Path $WorktreePath
    if (-not $targetCanon) {
        Write-Stderr "ERROR: Unable to resolve canonical path for worktree: $WorktreePath"
        exit 1
    }

    if (-not (Test-IsStrictlyInsideDir -CandidatePath $targetCanon -ContainerDir $worktreesRoot)) {
        Write-Stderr "ERROR: Refusing to remove '$WorktreePath' ($targetCanon): path is not strictly inside '$worktreesRoot'."
        exit 1
    }

    $matchedEntry = $null
    foreach ($entry in $registeredWorktrees) {
        if ($entry.IsPrimary) {
            continue
        }
        if ($entry.CanonicalPath -and $entry.CanonicalPath.Equals($targetCanon, $cmp)) {
            $matchedEntry = $entry
            break
        }
    }

    if ($null -eq $matchedEntry) {
        Write-Stderr "ERROR: Refusing to remove '$WorktreePath' ($targetCanon): path is not a registered non-primary Git worktree."
        exit 1
    }

    Write-Host "Removing validated workflow worktree: $targetCanon..."
    Remove-ValidatedWorktree -RepoRoot $repoRoot -WorktreeCanonPath $targetCanon
    git -C $repoRoot worktree prune

    $targetBranch = $matchedEntry.Branch
    if ($targetBranch -and ($targetBranch -like "workflow/verify/*" -or $targetBranch -like "workflow/feature/*")) {
        Write-Host "Deleting workflow ephemeral branch: $targetBranch..."
        git -C $repoRoot branch -D -- $targetBranch 2>$null
    }

    Write-Host "Worktree removal completed for: $targetCanon"
    exit 0
}

# Bulk cleanup mode (safe no-arg default, or explicit -ResetRoot)
if ($ResetRoot) {
    Write-Host "Resetting tracked changes to HEAD (-ResetRoot enabled)..."
    git -C $repoRoot reset --hard HEAD
    if ($LASTEXITCODE -ne 0) {
        Write-Stderr "ERROR: 'git reset --hard HEAD' failed."
        exit 1
    }

    Write-Host "Cleaning untracked non-ignored files (preserving gitignored files, .agent_harness, .workflow_state.json, and .worktrees)..."
    git -C $repoRoot clean -fd --exclude=.agent_harness --exclude=.workflow_state.json --exclude=.worktrees
    if ($LASTEXITCODE -ne 0) {
        Write-Stderr "ERROR: 'git clean -fd' failed."
        exit 1
    }
}

Write-Host "Enumerating and pruning registered workflow worktrees strictly under '$worktreesRoot'..."
foreach ($entry in $registeredWorktrees) {
    if ($entry.IsPrimary) {
        continue
    }
    if (-not $entry.CanonicalPath) {
        continue
    }
    if (-not (Test-IsStrictlyInsideDir -CandidatePath $entry.CanonicalPath -ContainerDir $worktreesRoot)) {
        continue
    }
    if (Test-Path -LiteralPath $entry.CanonicalPath) {
        Write-Host "Removing active workflow worktree: $($entry.CanonicalPath)..."
        Remove-ValidatedWorktree -RepoRoot $repoRoot -WorktreeCanonPath $entry.CanonicalPath
    }
}

git -C $repoRoot worktree prune

Write-Host "Pruning leftover workflow ephemeral branches (workflow/verify/*, workflow/feature/*)..."
$currentBranch = (git -C $repoRoot branch --show-current 2>$null)
if ($currentBranch) {
    $currentBranch = $currentBranch.Trim()
    if ($currentBranch -like "workflow/verify/*" -or $currentBranch -like "workflow/feature/*") {
        $remainingWorktrees = Get-RegisteredWorktrees -RepoRoot $repoRoot
        $busyBranches = @($remainingWorktrees | Where-Object { -not $_.IsPrimary -and $_.Branch } | ForEach-Object { $_.Branch })
        $targetCheckout = $null
        git -C $repoRoot show-ref --verify --quiet "refs/heads/workflow/candidate-fixes" 2>$null
        if ($LASTEXITCODE -eq 0 -and ($busyBranches -notcontains "workflow/candidate-fixes")) {
            $targetCheckout = "workflow/candidate-fixes"
        } else {
            $targetCheckout = Resolve-DefaultBranch -RepoRoot $repoRoot -UnavailableBranches $busyBranches
        }
        if ($targetCheckout) {
            Write-Host "Active workspace is on workflow ephemeral branch '$currentBranch'; switching to '$targetCheckout'..."
            git -C $repoRoot checkout $targetCheckout 2>$null
        }
    }
}

$ephemeralBranches = @(git -C $repoRoot for-each-ref --format="%(refname:short)" refs/heads/workflow/verify/ refs/heads/workflow/feature/ 2>$null)
foreach ($branch in $ephemeralBranches) {
    $bName = $branch.Trim()
    if ($bName) {
        Write-Host "Deleting workflow ephemeral branch: $bName..."
        git -C $repoRoot branch -D -- $bName 2>$null
    }
}

Write-Host "Workspace clean completed successfully."
exit 0
