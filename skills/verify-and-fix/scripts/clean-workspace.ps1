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
        Start-Sleep -Milliseconds 500
        Remove-Item -Recurse -Force $WorktreePath -ErrorAction SilentlyContinue
    }
    git worktree prune
    Write-Host "Worktree removal completed for: $WorktreePath"
} else {
    Write-Host "Resetting tracked changes to HEAD..."
    git reset --hard HEAD

    Write-Host "Cleaning untracked files (preserving .agent_harness)..."
    git clean -fdx --exclude=.agent_harness

    Write-Host "Pruning stale worktrees..."
    git worktree prune

    Write-Host "Workspace clean completed successfully."
}
