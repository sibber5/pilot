# Pilot Recovery, Edge Cases & Exception Playbooks

Load this reference on demand when encountering `--resume`, Stage 4 gate failures, `counter_proof` re-reviews, rebase conflicts, ordered multi-file sub-unit splits, or unsupported test runners.

## Contents
- [Interrupted-Run `--resume` Protocol](#interrupted-run---resume-protocol)
- [Unsupported Test Runners & Zero-Test Repos](#unsupported-test-runners--zero-test-repos)
- [Stage 2 Dirty Verify-Worktree Recovery](#stage-2-dirty-verify-worktree-recovery)
- [Stage 3 Ordered Sub-Unit Splits (`depends_on`) & Tier 2 Gate](#stage-3-ordered-sub-unit-splits-depends_on--tier-2-gate)
- [Stage 4 `verify-unit` Failure Recovery (Bounded `R_max = 2`)](#stage-4-verify-unit-failure-recovery-bounded-r_max--2)
- [Stage 4 Command-Only `counter_proof` Re-Review](#stage-4-command-only-counter_proof-re-review)
- [Stage 4 Per-Stage `integrate-unit` Conflict / Failure Retry](#stage-4-per-stage-integrate-unit-conflict--failure-retry)
- [Command Inspection Red Flags (`reproduction_command` / `counter_proof`)](#command-inspection-red-flags-reproduction_command--counter_proof)

---

## Interrupted-Run `--resume` Protocol

When `setup-workspace` reports an active `.workflow_state.json` and the user asks to resume:
1. Run `setup-workspace --resume` / `-Resume` (never run `update-state --phase STAGE_0_BOOTSTRAP` afterward, which would overwrite the saved phase).
2. Read `.workflow_state.json` (`working_state.active_phase`, `semantic_memory`, `episodic_memory`, `integration_branch`).
3. Prune orphaned temporary worktrees from the interrupted session via `clean-workspace` (without `--finalize`).
4. Check Gate 2 baselines in `<primary_repo>/.agent_harness/`:
   - If both `test_baseline_checksums.json` and `baseline_failures.json` (when a test suite exists) are already present, reuse them (reuse `cmd`—and `framework` if non-`"unknown"`—recorded in `.agent_harness/baseline_failures.json` for Stage 4 `--p2p-cmd` / `--test-framework`).
   - If missing and `workflow/candidate-fixes != HEAD`, create a temporary detached worktree at `workflow/candidate-fixes`, record baselines from `<primary_repo>` using `--out` (no shell `>` redirection, which is blocked during `STAGE_1_AUDIT`), and remove that worktree via `clean-workspace <path>`:
     ```bash
     git worktree add --detach .worktrees/resume-base workflow/candidate-fixes
     <GATE> test-integrity --repo-dir .worktrees/resume-base --out .agent_harness/test_baseline_checksums.json
     <GATE> delta-test-gate --repo-dir .worktrees/resume-base --record-baseline .agent_harness/baseline_failures.json --cmd "<test_suite_cmd>" --timeout 120 --test-framework auto
     ```
     *(If `active_phase` is `STAGE_1_AUDIT` and `baseline_failures.json` was deleted externally, record `test-integrity --out` first and advance to `STAGE_2_VERIFY` before running `delta-test-gate`, or restart with `--fresh`.)*
5. **Resume point:** Because `.workflow_state.json` persists iteration-level anchors and `episodic_memory` (`resolved_findings` recorded immediately after each Stage 4 Step 6 integration, `unverified_tombstones`, and `exhausted_implementation_findings`) rather than transient Stage 1–3 conversation transcripts, resume cleanly at **Stage 1** targeting `workflow/candidate-fixes`. If Stage 1 discovers 0 remaining candidates and `resolved_findings` is non-empty, report `STATUS_CONVERGED` and proceed to Final Delivery.

---

## Unsupported Test Runners & Zero-Test Repos

- **Zero-test repositories:** Skip `delta-test-gate --record-baseline` in Stage 0 and omit `--p2p-cmd` / `--baseline-failures` in `verify-unit` and `integrate-unit`. Gate 2 still enforces `test-integrity` and Stage 4 F2P execution.
- **Custom / unsupported test runner with `0` pre-existing failures (`exit 0` at baseline):** `delta-test-gate --record-baseline` succeeds cleanly (`failed_tests: []`). During Stage 4, any non-zero exit fails closed as a regression (`TEST_HARNESS_ERROR` or `NEW_REGRESSIONS_DETECTED`).
- **Unsupported test runner with pre-existing failures (`TEST_HARNESS_ERROR` at Stage 0 baseline):** Do **not** fall back to `run-test-cmd` exit-code gating (pre-existing failures guarantee a non-zero exit on every run). Instead, escalate to the user (`BLOCKED` in CI) and ask for either a clean scoped test command targeting the affected subsystem or an explicit supported `--test-framework` flag (`pytest|unittest|jest|vitest|node|dotnet|cargo|go`).

---

## Stage 2 Dirty Verify-Worktree Recovery

`check-verify-worktree` ignores `.agent_harness/` and standard cache artifacts (`__pycache__`, `.pytest_cache`, `.coverage`, `*.pyc`, `TestResults`), failing only on tracked file edits or unexpected untracked files outside `.agent_harness/`.
- If `VERIFY_WORKTREE_DIRTY` is returned: do **not** accept `CONFIRMED`. Discard the contaminated worktree via `clean-workspace .worktrees/verify-<finding_id>`, recreate it from `workflow/candidate-fixes`, and either re-run `verifier` once (strictly reminding it not to edit source/test files) or classify the candidate as `UNVERIFIED` with a tombstone if it repeats.
- If `confirm-finding` fails with `NON_DETERMINISTIC_OR_PASSED`: downgrade the candidate to `UNVERIFIED` with a tombstone (`confirm-finding` leaves `.agent_harness/` clean on failure).
- If `confirm-finding` fails with `REPRO_SCRIPT_RED_FLAG`, `COMMAND_RED_FLAG_BLOCKED`, or `TEST_TIMEOUT_EXCEEDED`: allow 1 clean retry reminding `verifier` of the single-command/`cwd` rules, or tombstone as `UNVERIFIED` if it repeats.

---

## Stage 3 Ordered Sub-Unit Splits (`depends_on`) & Tier 2 Gate

When a single confirmed finding requires `> 3` files or `> 5` symbols, choose one path:
1. **Ordered sub-unit split:** Decompose into smaller units (`<= 3` files, `<= 5` symbols each) and declare `"depends_on": ["<prior_unit_id>"]` in `.agent_harness/work_units.json`. `partition-units` places dependent units strictly in later stages so earlier units integrate onto `workflow/candidate-fixes` before dependent units branch. Earlier units use scoped intermediate checks (prefer Tier 2 scope expansion below if no natural intermediate check exists); the final dependent unit runs the full finding F2P proof. Only persist `--add-resolved-json` when the **final** unit of the chain integrates (intermediate units update `--active-git-head` only); if a later dependent unit fails or exhausts, note the partial intermediate commit(s) on `workflow/candidate-fixes` in Final Delivery.
2. **Tier 2 scope expansion:** Ask the user for explicit approval before raising caps via `partition-units --max-files <F> --max-symbols <S>` (CI: fail closed / `BLOCKED`).

**Tier 2 approval required (interactive ask; CI fail-closed `BLOCKED`) for:**
- Listing any `build_config_patterns` file (`scripts/policy.json`) in `allowed_files.json` with `{"allowed_files":[...],"allow_build_files":true}` and passing `--allow-build-files`.
- Raising `--max-files` / `--max-symbols`.
- Running package installs (`npm install`, `pip install`, etc.).

---

## Stage 4 `verify-unit` Failure Recovery (Bounded `R_max = 2`)

Every unit shares a hard cap of **`R_max = 2` total attempts (initial Attempt 1 + at most 1 revision Attempt 2)** across Stage 4 Step 4 (`verify-unit`) and Step 5 (Gate 4 `reviewer`). Route `verify-unit` / `commit-unit` failures deterministically by `failed_gate`:

| `failed_gate` | Required Action |
| :--- | :--- |
| `primary-repo-clean` or `harness-integrity` | **Halt unit immediately and escalate to user** (integrity breach; do not auto-retry). |
| `check-boundary`, `test-integrity`, or `counter-proof-mutated-worktree` | **Reset worktree cleanly** (`clean-workspace .worktrees/feature-<unit_id>` + recreate via `git worktree add -B workflow/feature/<unit_id> .worktrees/feature-<unit_id> workflow/candidate-fixes`) before spawning a fresh `implementer` with the violation JSON so Gate 1 hooks do not trap the retry on dirty test/out-of-scope files. Counts against `R_max = 2`. |
| `f2p`, `delta-test-gate`, `check-suppressions`, or `counter-proof` | Spawn a fresh `implementer` in the same worktree with the exact failure JSON (`output_tail`, `new_regressions`, or suppression findings) and re-run `verify-unit`. Counts against `R_max = 2`. |
| `verify-receipt` or `review-receipt` | Re-run `verify-unit` (if diff changed since last pass) and validate an `APPROVED` `ReviewerReport` with `--record-receipt-dir .agent_harness` before retrying `commit-unit`. |
| Exhausted (`> 2` attempts) | Compute `tombstone-hash` and record `<GATE> update-state --state-file .workflow_state.json --add-exhausted-json '<json_with_finding_id>'` and move on (`FAILED_VERIFICATION` / `FAILED_REVIEW`). |

---

## Stage 4 Command-Only `counter_proof` Re-Review

When an Attempt 2 `implementer` returns `status: "PATCHED"` with no code edits and an executable command in `counter_proof`:
1. Inspect `counter_proof` against the red flags below (also checked deterministically by `pilot_gate.py`'s strict command preflight).
2. Run `verify-unit` with `--counter-proof-cmd "<counter_proof>"` (same flags as Step 4):
   ```bash
   <GATE> verify-unit --unit-id <unit_id> --finding-id <finding_id> --worktree .worktrees/feature-<unit_id> --allowed-files <files...> --expected-digest <digest> --f2p-cmd "<f2p_cmd>" --p2p-cmd "<test_suite_cmd>" --baseline-failures .agent_harness/baseline_failures.json --test-baseline .agent_harness/test_baseline_checksums.json --criteria-file .agent_harness/<unit_id>_criteria.txt --counter-proof-cmd "<counter_proof>"
   ```
   `verify-unit` executes `counter_proof` inside `.worktrees/feature-<unit_id>`, saves `.agent_harness/<unit_id>_cp.log`, verifies the worktree diff, primary checkout, harness digest, and test checksums remained unchanged (re-running F2P/P2P automatically if `diff_sha256` changed since Attempt 1), and rebuilds `.agent_harness/<unit_id>_review.xml` with `<counter_proof_log>`.
3. Pass the rebuilt `.agent_harness/<unit_id>_review.xml` file path to a fresh `reviewer` to read directly (inline verbatim only when `reviewer` lacks file-read access, e.g., Codex `features.shell_tool = false`), plus affected caller paths when public signatures changed.

---

## Stage 4 Per-Stage `integrate-unit` Conflict / Failure Retry

If `integrate-unit` returns `REBASE_CONFLICT` (rebase is auto-aborted) or `POST_REBASE_TEST_FAILURE`:
1. Allow **1 retry**:
   - Remove the stale worktree: `clean-workspace .worktrees/feature-<unit_id>`
   - Recreate from updated base: `git worktree add -B workflow/feature/<unit_id> .worktrees/feature-<unit_id> workflow/candidate-fixes`
   - Re-run `implementer` with the conflict/failure context, re-run Gates 1–4 (`verify-unit` + `reviewer` with `--record-receipt-dir` + `commit-unit`), and re-run `integrate-unit`.
2. If the retry fails (`CONFLICT_ABORT`), compute `tombstone-hash` and record `<GATE> update-state --state-file .workflow_state.json --add-exhausted-json '<json_with_finding_id>'` and continue with remaining units.

---

## Command Inspection Red Flags (`reproduction_command` / `counter_proof`)

**Deterministic `pilot_gate.py` preflight** (automatically enforced on `confirm-finding`, `--f2p-cmd`, `--counter-proof-cmd`, `run-test-cmd --expect-fail`, and referenced `reproduce_*` scripts):
- Tier 3 git/destructive commands (`guard_tool.py` rules) and Tier 2 package installation commands (`pip install`, `npm install`, `cargo add`, etc.).
- Unquoted shell metacharacters, redirections, chaining, or subshells (`;`, `&&`, `|`, `<`, `>`, `` ` ``, `$(...)`).
- CLI network tools (`curl`, `wget`, `Invoke-WebRequest`, `Invoke-RestMethod`, `iwr`, `irm`, `nc`/`ncat`), sensitive host paths (`~/.ssh`, `~/.aws`, `/etc/passwd`, `.workflow_state.json`), and `--no-verify`.
- Inside `reproduce_*` scripts: non-cwd path resolution (`__file__`, `import.meta.url`, `__dirname`), HTTP/socket client calls (`urllib.request`, `http.client`, `requests.*`, `httpx`, `aiohttp`, `socket.create_connection`, `fetch(`), and sensitive paths.

**Manual coordinator inspection before execution** (not regex-blocked to avoid false positives on valid test commands):
- Reads or writes escaping the worktree/tempdir (e.g., `../`, `.env`, `<primary_repo>/.agent_harness/`).
- Inline network or filesystem mutations hidden inside `python -c` / `node -e` one-liners.
- Runner-specific error-suppression flags (e.g., `--ignore-errors`) or non-Tier-3 git mutations.
