# Workspace rollback, hygiene, and worktree pruning script for Windows PowerShell 7+
[CmdletBinding()]
param(
    [Parameter(Mandatory=$false)]
    [string]$WorktreePath
)

$ErrorActionPreference = "Stop"

if ($WorktreePath -and (Test-Path $WorktreePath)) {
    Write-Host "Removing isolated worktree: $WorktreePath..."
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
    Write-Host "Worktree removal completed for: $WorktreePath"
} else {
    Write-Host "Resetting tracked changes to HEAD..."
    git reset --hard HEAD

    Write-Host "Cleaning untracked files (preserving .agent_harness and .workflow_state.json)..."
    git clean -fdx --exclude=.agent_harness --exclude=.workflow_state.json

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

    Write-Host "Workspace clean completed successfully."
}
