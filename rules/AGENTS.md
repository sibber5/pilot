# Pilot Operational Rules

These runtime rules apply only while Pilot's `/audit-and-fix` workflow is active; they do not alter normal editing.

- **Active safety hooks:** `PreToolUse` / OpenCode `permission.hook("evaluate")` enforce workflow gates (Tier 2 package installs, Tier 3 confirmation/blocking, and worktree boundaries) while `.workflow_state.json` is active (phase not `COMPLETED`/`ABORTED`), plus Pilot-specific safeguards (`setup-workspace --reset-integration-branch`, `.worktrees/*` boundaries, and `workflow/candidate-fixes` merges/rebases/pushes) even when inactive—leaving normal non-Pilot work untouched.
- **Stale state recovery:** If hooks block a normal non-Pilot session after an interrupted run, run `clean-workspace.sh --finalize` / `clean-workspace.ps1 -Finalize` from the installed Pilot plugin directory (or manually set `working_state.active_phase` to `"COMPLETED"` in `.workflow_state.json` outside the agent).
