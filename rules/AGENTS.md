# Pilot Operational Rules

These guidelines govern Pilot's empirical code audit and remediation workflow (`/audit-and-fix`). They do not alter normal non-workflow editing.

## When to Activate `/audit-and-fix`
Activate the workflow based on the **rigor of verification requested**, not repository size:
- Use `/audit-and-fix` when explicitly requested, or when the user asks for a deep audit and verification pass requiring empirical Fail-to-Pass reproduction proofs, worktree isolation, deterministic safety gates, and clean-context adversarial review (full repo, subdirectory, or commit diff range).
- Handle routine typos, quick one-line fixes, straightforward feature edits, and explanations directly in the active turn without launching the multi-agent workflow.

## Action Reversibility Boundaries
- **Tier 1 (proceed autonomously, no approval needed):** Reading and searching files, creating local worktrees under `.worktrees/` (`workflow/verify/*`, `workflow/feature/*`), running non-destructive tests and `pilot_gate.py`, and committing approved fixes to the local integration branch `workflow/candidate-fixes`.
- **Tier 2 (validate and authorize explicitly):** Installing dependencies from official registries or editing build/CI/lint configuration files. In feature worktrees, list authorized config paths explicitly in `.agent_harness/allowed_files.json`.
- **Tier 3 (ask for human approval first):** Merging into `main`/default branch, pushing to any remote, running `git reset --hard` outside `.worktrees/`, deleting files outside `.worktrees/`, mutating databases, or transmitting credentials. In CI or non-interactive runs, stop and report pending actions instead of executing them.

## Role & Isolation Boundaries
- `auditor`: Read-only discovery only; emit candidate findings with file and symbol evidence.
- `verifier`: Prove each candidate deterministically in `workflow/verify/<finding_id>` (`exit 1` unpatched, `exit 0` fixed) or author standalone proofs under `.agent_harness/reproduce_<finding_id>.<ext>`.
- `implementer`: Edit only assigned target files inside `workflow/feature/<unit_id>` using native structured edit tools; leave unrelated formatting and existing tests untouched.
- `reviewer`: Evaluate the raw unified diff and test logs in a clean context window with no implementer history. Ground objections in concrete failing inputs or testable contracts.

## Mechanical Enforcement
`PreToolUse` hooks (`scripts/guard_tool.py` and OpenCode's `permission.hook("evaluate")`) enforce Tier 3 confirmation/blocking and Gate 1 active-worktree boundaries whenever `.workflow_state.json`, a `workflow/*` branch, or a `.worktrees/{verify,feature}-*` directory is active. Use `clean-workspace` scripts for worktree cleanup rather than manual destructive deletes.
