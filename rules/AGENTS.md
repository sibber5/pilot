# Pilot Operational Rules

These runtime rules apply only while Pilot's `/audit-and-fix` workflow is active; they do not alter normal editing.

- **Active safety hooks:** `PreToolUse` / OpenCode `permission.hook("evaluate")` enforce Tier 3 confirmation/blocking and feature-worktree boundaries only while `.workflow_state.json` is active (phase not `COMPLETED`/`ABORTED`).
- **Stale state recovery:** If hooks block a normal non-Pilot session after an interrupted run, finalize via `skills/audit-and-fix/scripts/clean-workspace.sh --finalize` (POSIX) or `clean-workspace.ps1 -Finalize` (PowerShell), or set `working_state.active_phase` to `"COMPLETED"` in `.workflow_state.json`.
