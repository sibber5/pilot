---
name: audit-and-fix
description: >-
  Run an empirical multi-agent code audit and remediation workflow across a
  repository, subdirectory, or git diff range. Trigger strictly on requested rigor
  (explicit /audit-and-fix or deep pass needing Fail-to-Pass reproduction proofs,
  worktree isolation, deterministic gates, and clean-context adversarial review),
  not code size. Skip for routine edits, typos, quick fixes, or simple questions.
license: MIT
---

# Pilot: Empirical Code Audit & Remediation (`/audit-and-fix`)

Coordinate four specialized subagents (`auditor`, `verifier`, `implementer`, `reviewer`) with deterministic gates in `scripts/pilot_gate.py`. Use direct delegation from the active session.

## Progress Checklist
- [ ] Stage 0: Bootstrap workspace, exclude artifacts, capture baselines
- [ ] Stage 1: Parallel read-only discovery (`auditor`) & dedupe
- [ ] Stage 2: Deterministic F2P verification (`verifier`, K=3)
- [ ] Stage 3: Complexity routing (`tc`) & unit partitioning
- [ ] Stage 4: Isolated patching, Gates 1–3, Gate 4 review & commit
- [ ] Stage 5: Rebase/re-verify, oscillation check, finalize & report

## References (Load On Demand)
- Tool calls & subagent syntax per harness: [harness-tools.md](./references/harness-tools.md)
- Output & state JSON contracts: [schemas.md](./references/schemas.md)
- Optional Codex standalone profiles: [codex-agents.toml.example](./references/codex-agents.toml.example)

## Gotchas
- **F2P scripts:** Stage 4 runs copied `.agent_harness/reproduce_*` scripts from `<primary_repo>` with `cwd` set to `.worktrees/feature-<unit_id>`. Require `Path.cwd()`/`process.cwd()` (never `__file__`/`import.meta.url`).
- **New files in diffs:** Run `git add -N -- .` before `git diff workflow/candidate-fixes` so untracked files enter Gates 1, 3, and 4.
- **Commit timing:** `implementer` leaves edits uncommitted; the coordinator commits inside `.worktrees/feature-<unit_id>` **only after** Gate 4 `APPROVED`, prior to `git rebase`.
- **Retiring hooks:** Always run `clean-workspace` with `--finalize` / `-Finalize` on terminal exit so `.workflow_state.json` becomes `COMPLETED` and hooks deactivate.
- **Untrusted repos:** `PreToolUse` hooks are an honest-mistake guard; use container/microVM isolation when running untrusted code.

## Operational Lifecycle

### Stage 0 — Resolve Paths, Bootstrap Workspace & Baselines
1. Resolve `<PLUGIN_ROOT>` to this `skills/audit-and-fix` directory (from `${CLAUDE_PLUGIN_ROOT}/skills/audit-and-fix`, `PLUGIN_ROOT`, or parent of `SKILL.md`). Use `python3` if `python` is unavailable.
2. Identify scope (`scope_mode`: `full` | `path` | `diff`):
   - Full repo: `.` | Path subset: `<target_path>` | Diff range: `git diff --name-only --diff-filter=ACMR <base>..<head>`
3. Run bootstrap (Tier 1; fails if active `.workflow_state.json` exists unless `-Resume`/`--resume` or `-Fresh`/`--fresh` is passed):
   - Windows: `pwsh -NoProfile -NonInteractive -File "<PLUGIN_ROOT>/scripts/setup-workspace.ps1"`
   - POSIX: `bash "<PLUGIN_ROOT>/scripts/setup-workspace.sh"`
   - Add `-AllowDirty` / `--allow-dirty` only with user consent. Persist scope via:
     `python "<PLUGIN_ROOT>/scripts/pilot_gate.py" update-state --state-file .workflow_state.json --scope-mode <mode> --target-scope "<scope>" --phase STAGE_0_BOOTSTRAP`
4. Record Gate 2 baselines:
   ```bash
   python "<PLUGIN_ROOT>/scripts/pilot_gate.py" test-integrity --repo-dir . > .agent_harness/test_baseline_checksums.json
   ```
   If a test suite exists, record pre-existing failures (120s timeout):
   ```bash
   python "<PLUGIN_ROOT>/scripts/pilot_gate.py" delta-test-gate --repo-dir . --record-baseline .agent_harness/baseline_failures.json --cmd "<test_suite_cmd>" --timeout 120 --test-framework auto
   ```

### Stage 1 — Parallel Read-Only Discovery (`auditor`)
1. Size the pool (optional `--remaining-budget-ratio 0.0-1.0`):
   `python "<PLUGIN_ROOT>/scripts/pilot_gate.py" auditor-pool --files <F> --domains <D>`
2. Spawn `n_auditors` `auditor` subagents in parallel ([harness-tools.md](./references/harness-tools.md)). On `iteration > 1`, narrow scope by default to files changed since `iteration_start_head` plus direct callers (unless full re-scan is requested). Pass:
   - Assigned path, diff file list, or orthogonal lens from `lenses`.
   - Active `unverified_tombstones` and `exhausted_implementation_findings` from `.workflow_state.json`.
3. Optionally validate each JSON reply via `pilot_gate.py validate-report --kind auditor --file <path_or_dash>`. Deduplicate by file + overlapping symbol and drop exact tombstones.
4. If zero candidates remain, run `clean-workspace` with `--finalize` / `-Finalize` and report `STATUS_NO_FINDINGS_DISCOVERED` (iter 1) or `STATUS_CONVERGED` (iter > 1).

### Stage 2 — Deterministic F2P Verification (`verifier`)
1. Size pool (optional `--remaining-budget-ratio`):
   `python "<PLUGIN_ROOT>/scripts/pilot_gate.py" verifier-pool --candidates <M>`
2. For each candidate, create `git worktree add -B workflow/verify/<finding_id> .worktrees/verify-<finding_id> workflow/candidate-fixes`.
3. Spawn one `verifier` per finding targeting `.worktrees/verify-<finding_id>` (`K=3`, `exit 1` unpatched / `exit 0` fixed; script at `.agent_harness/reproduce_<finding_id>.<ext>` using `cwd`-relative paths).
4. Validate replies with `pilot_gate.py validate-report --kind verifier --file <path_or_dash>`. Copy new `.agent_harness/reproduce_*` from `CONFIRMED` worktrees into `<primary_repo>/.agent_harness/` before cleanup.
   - `CONFIRMED` -> Stage 3.
   - `UNVERIFIED` -> compute `pilot_gate.py tombstone-hash` and persist via `pilot_gate.py update-state --state-file .workflow_state.json --add-tombstone-json '<json>'` (never tombstone `BLOCKED`).
   - `BLOCKED` -> batch missing-prerequisite questions to user (in CI: `STATUS_BLOCKED_IN_CI`).
5. Run `clean-workspace`. If zero findings are `CONFIRMED`, re-run with `--finalize` / `-Finalize` and report `STATUS_ALL_CANDIDATES_UNVERIFIED`.

### Stage 3 — Complexity Routing (`tc`) & Partitioning
1. Score each confirmed finding (or cluster):
   `python "<PLUGIN_ROOT>/scripts/pilot_gate.py" tc --files <F> --symbols <S> --depth <D> --coupling <A>`
   - `--depth`: `0` internal to one function, `1` same-module callers, `2+` cross-module call hops.
   - `--coupling` (alias `--ambiguity`): `0.0` isolated, `0.5` shared helper/interface, `1.0` cross-cutting API/schema/env.
2. Route: `tc < 1.5` (`DIRECT_IMPLEMENTATION`) -> Stage 4 directly. `tc >= 1.5` (`PLANNER_DAG`) -> write units (1–3 files, 1–5 symbols) to `.agent_harness/work_units.json` and run `pilot_gate.py partition-units --units-file .agent_harness/work_units.json`.

### Stage 4 — Isolated Implementation & 4-Gate Verification
For each disjoint stage from `partition-units`:
1. Create `git worktree add -B workflow/feature/<unit_id> .worktrees/feature-<unit_id> workflow/candidate-fixes`.
2. Write exact repo-relative `target_files` JSON list to `<primary_repo>/.agent_harness/units/<unit_id>/allowed_files.json` (outside the feature worktree). Capture the pre-edit harness integrity digest and retain it in coordinator context:
   `python "<PLUGIN_ROOT>/scripts/pilot_gate.py" harness-integrity --harness-dir .agent_harness`
3. Spawn one ephemeral `implementer` per unit (`max 8` turns), rewriting `f2p_command` to reference `<primary_repo>/.agent_harness/reproduce_<finding_id>.<ext>`. Validate output via `validate-report --kind implementer`:
   - `PATCHED` -> Step 4.
   - `FAILED_CEILING_REACHED` -> `update-state --state-file .workflow_state.json --add-exhausted <finding_id>` and skip Steps 4–5.
   - `BLOCKED` -> escalate to user (or `STATUS_BLOCKED_IN_CI`).
4. Stage intent-to-add so new files appear in diffs, generate `<unit_id>.diff`, and run **Gates 1–3**:
   ```bash
   git -C .worktrees/feature-<unit_id> add -N -- .
   git -C .worktrees/feature-<unit_id> diff workflow/candidate-fixes > .agent_harness/<unit_id>.diff
   python "<PLUGIN_ROOT>/scripts/pilot_gate.py" check-boundary --diff-file .agent_harness/<unit_id>.diff --allowed-files <unit_target_files...>
   python "<PLUGIN_ROOT>/scripts/pilot_gate.py" harness-integrity --harness-dir .agent_harness --expected-digest <digest>
   python "<PLUGIN_ROOT>/scripts/pilot_gate.py" run-test-cmd --cmd "<f2p_cmd_using_primary_reproduce_script>" --repo-dir .worktrees/feature-<unit_id> --timeout 120 --save-log .agent_harness/<unit_id>_f2p.log
   python "<PLUGIN_ROOT>/scripts/pilot_gate.py" delta-test-gate --repo-dir .worktrees/feature-<unit_id> --baseline-failures .agent_harness/baseline_failures.json --cmd "<test_suite_cmd>" --timeout 120 --test-framework auto --save-log .agent_harness/<unit_id>_p2p.log
   python "<PLUGIN_ROOT>/scripts/pilot_gate.py" check-suppressions --diff-file .agent_harness/<unit_id>.diff
   python "<PLUGIN_ROOT>/scripts/pilot_gate.py" test-integrity --repo-dir .worktrees/feature-<unit_id> --baseline .agent_harness/test_baseline_checksums.json
   ```
   (Add `--allow-build-files` on `check-boundary` only for authorized Tier 2 edits. Skip `delta-test-gate` only when no suite exists; run smoke/build via `run-test-cmd`.)
5. **Gate 4 (clean-context `reviewer`):** Build a CDATA-escaped review packet (raw diff verbatim) and pass it to a fresh `reviewer` with zero implementer history:
   ```bash
   python "<PLUGIN_ROOT>/scripts/pilot_gate.py" build-review-packet --unit-id <unit_id> --finding-id <finding_id> --criteria "<criteria>" --diff-file .agent_harness/<unit_id>.diff --f2p-log .agent_harness/<unit_id>_f2p.log --p2p-log .agent_harness/<unit_id>_p2p.log --out .agent_harness/<unit_id>_review.xml
   ```
   Validate `ReviewerReport` via `validate-report --kind reviewer`.
   - `APPROVED`: commit inside the feature worktree before Stage 5:
     `git -C .worktrees/feature-<unit_id> add -A && git -C .worktrees/feature-<unit_id> commit -m "fix(<unit_id>): <summary>"`
   - `CHANGES_REQUESTED` (`R_max = 2` rounds): spawn fresh `implementer` in the same worktree with `ReviewerReport`. If code changed, **re-run Step 4** before spawning a fresh `reviewer`. If returning a `counter_proof` without edits, execute it via `run-test-cmd --save-log .agent_harness/<unit_id>_cp.log` and pass `--counter-proof-log` to `build-review-packet`. After 2 unresolved rounds, record `update-state --add-exhausted <finding_id>` (`FAILED_REVIEW`).

### Stage 5 — Integrate, Check Convergence & Finalize
1. Rebase each committed approved branch onto `workflow/candidate-fixes` one at a time:
   ```bash
   git -C .worktrees/feature-<unit_id> rebase workflow/candidate-fixes
   ```
   - On conflict or post-rebase failure: `git -C .worktrees/feature-<unit_id> rebase --abort` (allow 1 realignment retry through Gates 1–4, else `CONFLICT_ABORT`).
   - Re-verify rebased tree with `run-test-cmd` + `delta-test-gate`, then fast-forward the non-checked-out integration branch:
     `git merge-base --is-ancestor workflow/candidate-fixes workflow/feature/<unit_id> && git branch -f workflow/candidate-fixes workflow/feature/<unit_id>`
2. Clean ephemeral worktrees and `workflow/verify/*` / `workflow/feature/*` branches via `clean-workspace.ps1` / `clean-workspace.sh`.
3. Check oscillation against `iteration_start_head`:
   ```bash
   git diff <iteration_start_head>..workflow/candidate-fixes > .agent_harness/iteration_delta.diff
   python "<PLUGIN_ROOT>/scripts/pilot_gate.py" diff-hash --diff-file .agent_harness/iteration_delta.diff --history-file .workflow_state.json --compact
   ```
   - `NO_CHANGES`: halt with `STATUS_NO_PROGRESS` (run `clean-workspace --finalize`).
   - `is_oscillating: true`: update state with `--oscillation-detected`, run `clean-workspace --finalize`, halt with `STATUS_OSCILLATION_DETECTED`.
4. Atomically advance state (never hand-edit `.workflow_state.json`):
   ```bash
   python "<PLUGIN_ROOT>/scripts/pilot_gate.py" update-state --state-file .workflow_state.json --phase STAGE_5_ITERATION_DONE --increment-iteration --add-patch-hash <current_hash> --add-resolved <finding_id>:<commit_sha> --active-git-head <new_head> --iteration-start-head <new_head>
   ```
5. Loop to Stage 1 (diff-scoped re-audit on `iteration > 1`) until `delta_issues == 0` (`STATUS_CONVERGED`): default **X = 1** for narrow scopes (`diff` or single-file `path`), **X = 3** for broad scopes (`full` or multi-file `path`), hard cap **5** (user-overridable; Gate 4 stays mandatory). On any terminal exit, run `clean-workspace` with `--finalize` / `-Finalize`.

## Final Delivery & Tier 3 Gate
Summarize verified fixes, commit SHAs on `workflow/candidate-fixes`, F2P/P2P outcomes, unverified/blocked/exhausted items, and any oscillation or timeout events. **Ask the user for explicit approval** before merging `workflow/candidate-fixes` into the default branch or pushing externally (in CI, report the branch as ready for manual merge).
