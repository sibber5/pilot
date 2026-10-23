# Workspace rollback, hygiene, and worktree pruning script for Windows PowerShell 7+
[CmdletBinding()]
param(
    [Parameter(Mandatory=$false)]
    [string]$WorktreePath
)

$ErrorActionPreference = "Stop"

if ($WorktreePath -and (Test-Path $WorktreePath)) {
    Write-Host "Removing isolated worktree: $WorktreePath..."
    # Identify associated branch before removal
    $wtList = git worktree list --porcelain 2>$null
    $targetBranch = $null
    $matchedPath = $false
    foreach ($line in ($wtList -split "`r?`n")) {
        if ($line -match "^worktree\s+(.+)$") {
            $currPath = $Matches[1].Trim()
            try {
                if ((Resolve-Path $currPath -ErrorAction SilentlyContinue).Path -eq (Resolve-Path $WorktreePath -ErrorAction SilentlyContinue).Path) {
                    $matchedPath = $true
                } else {
                    $matchedPath = $false
                }
            } catch {
                $matchedPath = ($currPath -eq $WorktreePath)
            }
        } elseif ($matchedPath -and $line -match "^branch\s+refs/heads/(.+)$") {
            $targetBranch = $Matches[1].Trim()
        }
    }

    git worktree remove --force $WorktreePath 2>$null
    if (Test-Path $WorktreePath) {
        $removed = $false
        for ($attempt = 1; $attempt -le 3; $attempt++) {
            Start-Sleep -Milliseconds (500 * $attempt)
            try {
                Remove-Item -Recurse -Force $WorktreePath -ErrorAction Stop
                $removed = $true
                break
            } catch {
                Write-Warning "Attempt $attempt to remove worktree path failed (file lock): $_"
            }
        }
    }
    git worktree prune

    if ($targetBranch -and ($targetBranch -like "verify/*" -or $targetBranch -like "feature/*")) {
        Write-Host "Deleting ephemeral branch: $targetBranch..."
        git branch -D $targetBranch 2>$null
    }
    Write-Host "Worktree removal completed for: $WorktreePath"
} else {
    Write-Host "Resetting tracked changes to HEAD..."
    git reset --hard HEAD

    Write-Host "Cleaning untracked files (preserving .agent_harness, .workflow_state.json, and .worktrees)..."
    git clean -fdx --exclude=.agent_harness --exclude=.workflow_state.json --exclude=.worktrees

    Write-Host "Enumerating and pruning secondary worktrees..."
    $wtList = git worktree list --porcelain 2>$null
    $wtPaths = @()
    $isFirst = $true
    foreach ($line in ($wtList -split "`r?`n")) {
        if ($line -match "^worktree\s+(.+)$") {
            if ($isFirst) {
                $isFirst = $false
            } else {
                $wtPaths += $Matches[1].Trim()
            }
        }
    }

    foreach ($wt in $wtPaths) {
        if (Test-Path $wt) {
            Write-Host "Removing active secondary worktree: $wt..."
            git worktree remove --force $wt 2>$null
            if (Test-Path $wt) {
                for ($attempt = 1; $attempt -le 3; $attempt++) {
                    Start-Sleep -Milliseconds (500 * $attempt)
                    try {
                        Remove-Item -Recurse -Force $wt -ErrorAction Stop
                        break
                    } catch {
                        Write-Warning "Attempt $attempt to remove $wt failed (file lock): $_"
                    }
                }
            }
        }
    }

    git worktree prune

    Write-Host "Pruning leftover ephemeral branches (verify/*, feature/*)..."
    $currentBranch = (git branch --show-current 2>$null)
    if ($currentBranch) {
        $currentBranch = $currentBranch.Trim()
        if ($currentBranch -like "verify/*" -or $currentBranch -like "feature/*") {
            Write-Host "Active workspace is on ephemeral branch '$currentBranch'; switching to main or workflow/candidate-fixes..."
            git checkout workflow/candidate-fixes 2>$null
            if ($LASTEXITCODE -ne 0) {
                git checkout main 2>$null
            }
        }
    }
    $ephemeralBranches = git branch --list "verify/*" "feature/*" 2>$null
    foreach ($b in ($ephemeralBranches -split "`r?`n")) {
        $bName = $b.Trim().TrimStart("*").Trim()
        if ($bName) {
            Write-Host "Deleting ephemeral branch: $bName..."
            git branch -D $bName 2>$null
        }
    }

    Write-Host "Workspace clean completed successfully."
}
