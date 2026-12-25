# Pilot Operational Rules

These guidelines govern routing for Pilot's `/audit-and-fix` workflow only; they do not alter normal editing.

- **Activate `/audit-and-fix`** when explicitly requested, or when the user asks for a deep audit and verification pass requiring empirical Fail-to-Pass reproduction proofs, worktree isolation, deterministic gates, and clean-context adversarial review (regardless of repo size).
- **Skip `/audit-and-fix`** for routine typos, quick one-line fixes, straightforward feature edits, and explanations; handle those directly in-turn.
- **Safety hooks** (`PreToolUse` / OpenCode `permission.hook("evaluate")`) enforce Tier 3 confirmation/blocking and feature-worktree boundaries only while a Pilot workflow is active (retired via `clean-workspace --finalize` / `-Finalize`).
