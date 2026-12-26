# Pilot Operational Rules

These runtime rules apply only while Pilot's `/audit-and-fix` workflow is active; they do not alter normal editing.

- **Active safety hooks:** `PreToolUse` / OpenCode `permission.hook("evaluate")` enforce Tier 3 confirmation/blocking and worktree boundaries only while `.workflow_state.json` is active (phase not `COMPLETED`/`ABORTED`), plus Tier 3 protection on `setup-workspace --reset-integration-branch`.
- **Stale state recovery:** If hooks block a normal non-Pilot session after an interrupted run, run `clean-workspace.sh --finalize` / `clean-workspace.ps1 -Finalize` from the installed Pilot plugin directory (or manually set `working_state.active_phase` to `"COMPLETED"` in `.workflow_state.json` outside the agent).
