# Safe worktree and workflow-branch cleanup script for Pilot (Windows PowerShell 7+)
[CmdletBinding()]
param(
    [Parameter(Mandatory = $false, Position = 0)]
    [string]$WorktreePath,

    [Parameter(Mandatory = $false)]
    [switch]$ResetRoot,

    [Parameter(Mandatory = $false)]
    [switch]$Finalize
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
    try {
        if (Test-Path -LiteralPath $Path) {
            $item = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
            $resolved = $item.FullName
            if ($item.LinkTarget) {
                $target = $item.ResolveLinkTarget($true)
                if ($null -ne $target) {
                    $resolved = $target.FullName
                }
            }
            return [System.IO.Path]::GetFullPath($resolved).TrimEnd('\', '/')
        }
        return [System.IO.Path]::GetFullPath($Path).TrimEnd('\', '/')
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
            $raw = $Matches[1].Trim()
            $current = [PSCustomObject]@{
                RawPath       = $raw
                CanonicalPath = Resolve-CanonicalPath -Path $raw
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
        [Parameter(Mandatory = $true)][string]$TargetCanonPath
    )
    git -C $RepoRoot worktree remove --force -- $TargetCanonPath 2>$null
    if (Test-Path -LiteralPath $TargetCanonPath) {
        for ($attempt = 1; $attempt -le 3; $attempt++) {
            Start-Sleep -Milliseconds (300 * $attempt)
            try {
                Remove-Item -LiteralPath $TargetCanonPath -Recurse -Force -ErrorAction Stop
                break
            } catch {
                if ($attempt -eq 3) {
                    Write-Stderr "ERROR: Failed to remove worktree '$TargetCanonPath': $_"
                    exit 1
                }
            }
        }
    }
}

$repoRootRaw = git rev-parse --show-toplevel 2>$null
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($repoRootRaw)) {
    Write-Stderr "ERROR: Current directory is not inside a Git repository."
    exit 1
}
$repoRoot = Resolve-CanonicalPath -Path $repoRootRaw.Trim()
$worktreesRoot = Resolve-CanonicalPath -Path (Join-Path $repoRoot ".worktrees")
$cmp = Get-PathComparison
$registered = @(Get-RegisteredWorktrees -RepoRoot $repoRoot)

$removedWorktrees = @()
$removedBranches = @()

if (-not [string]::IsNullOrWhiteSpace($WorktreePath)) {
    $resolvedTarget = Resolve-CanonicalPath -Path $WorktreePath
    if ($null -eq $resolvedTarget -or -not (Test-IsStrictlyInsideDir -CandidatePath $resolvedTarget -ContainerDir $worktreesRoot)) {
        Write-Stderr "ERROR: Refusing to remove path outside '<repo_root>/.worktrees/': $WorktreePath"
        exit 1
    }
    $match = $registered | Where-Object {
        -not $_.IsPrimary -and $null -ne $_.CanonicalPath -and $_.CanonicalPath.Equals($resolvedTarget, $cmp)
    } | Select-Object -First 1
    if ($null -eq $match) {
        Write-Stderr "ERROR: Refusing to remove unregistered or primary worktree path: $WorktreePath"
        exit 1
    }
    Remove-ValidatedWorktree -RepoRoot $repoRoot -TargetCanonPath $match.CanonicalPath
    $removedWorktrees += $match.CanonicalPath
    git -C $repoRoot worktree prune
} else {
    foreach ($entry in $registered) {
        if ($entry.IsPrimary -or $null -eq $entry.CanonicalPath) {
            continue
        }
        if (Test-IsStrictlyInsideDir -CandidatePath $entry.CanonicalPath -ContainerDir $worktreesRoot) {
            Remove-ValidatedWorktree -RepoRoot $repoRoot -TargetCanonPath $entry.CanonicalPath
            $removedWorktrees += $entry.CanonicalPath
        }
    }
    git -C $repoRoot worktree prune

    $branches = @(git -C $repoRoot for-each-ref --format="%(refname:short)" "refs/heads/workflow/verify/*" "refs/heads/workflow/feature/*" 2>$null)
    foreach ($b in $branches) {
        $name = $b.Trim()
        if ([string]::IsNullOrWhiteSpace($name)) {
            continue
        }
        git -C $repoRoot branch -D $name *> $null
        if ($LASTEXITCODE -eq 0) {
            $removedBranches += $name
        }
    }
}

if ($ResetRoot) {
    git -C $repoRoot reset --hard HEAD
    if ($LASTEXITCODE -ne 0) {
        Write-Stderr "ERROR: git reset --hard HEAD failed."
        exit 1
    }
    git -C $repoRoot clean -fd
    if ($LASTEXITCODE -ne 0) {
        Write-Stderr "ERROR: git clean -fd failed."
        exit 1
    }
}

$finalized = $false
$statePath = Join-Path $repoRoot ".workflow_state.json"
if ($Finalize -and (Test-Path -LiteralPath $statePath)) {
    $encoding = [System.Text.UTF8Encoding]::new($false)
    $rawState = Get-Content -LiteralPath $statePath -Raw -Encoding UTF8 | ConvertFrom-Json -AsHashtable
    if ($null -eq $rawState) {
        $rawState = @{}
    }
    if (-not $rawState.ContainsKey("working_state") -or $null -eq $rawState["working_state"]) {
        $rawState["working_state"] = @{}
    }
    $rawState["working_state"]["active_phase"] = "COMPLETED"
    $tmp = Join-Path $repoRoot (".workflow_state_tmp_" + [System.Guid]::NewGuid().ToString("N") + ".json")
    try {
        [System.IO.File]::WriteAllText($tmp, (($rawState | ConvertTo-Json -Depth 15) + "`n"), $encoding)
        [System.IO.File]::Move($tmp, $statePath, $true)
    } finally {
        if (Test-Path -LiteralPath $tmp) {
            Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
        }
    }
    $finalized = $true
}

$summary = [ordered]@{
    status            = "OK"
    removed_worktrees = $removedWorktrees
    removed_branches  = $removedBranches
    reset_root        = [bool]$ResetRoot
    finalized         = $finalized
}
Write-Output ($summary | ConvertTo-Json -Compress)
