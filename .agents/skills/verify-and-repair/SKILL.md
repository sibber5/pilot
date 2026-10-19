---
name: verify-and-repair
description: >-
  Execute the autonomous multi-agent software verification and repair workflow across any scope
  (full codebase, specific feature/directory, or a commit/diff range). Triggering is governed strictly
  by the depth and rigor of the requested verification, NEVER by code size or scope width. Use ONLY when
  explicitly invoked via /verify-and-repair or when the user requests a deep, rigorous verification
  requiring empirical reproduction proofs, root-cause diagnosis, worktree isolation, and adversarial review.
  Do NOT use for shallow, routine, or quick in-turn edits (typos, quick fixes, syntax/lint errors, or simple questions).
---

# Autonomous Multi-Agent Software Verification & Repair Skill (`/verify-and-repair`)

This skill teaches the agent how to act as the **Primary Orchestrator** and drive the end-to-end multi-agent software verification and repair lifecycle natively, without external shell wrappers.

> [!IMPORTANT]
> **Activation Gate & Scope Invariants:**
> - **Scope Agnostic:** Operates over **any code subset**—an entire codebase, a specific feature or subsystem path, or just a commit/set of commits (`git diff`). Codebase-wide scope is **NOT** an activation requirement.
> - **Activation Decider is "Deepness" (Rigor of Analysis):** The sole criterion for activating this workflow is the **depth and rigor** of the verification requested:
>   - **Activate when:** Explicitly requested via `/verify-and-repair`, or when the user requests a **deep, empirical verification and repair pass** on the targeted code subset (requiring standalone reproduction harnesses in `.agent_harness/`, deterministic `exit 1` -> `exit 0` proofs, root-cause defect elimination, worktree-isolated patching, and adversarial review).
>   - **Do NOT activate when (Bypass):** The task is **shallow, routine, or quick** (fixing a typo, simple syntax/lint correction, routine one-liner bug fix, quick explanation, standard small feature work). Address these directly and locally in-turn without spawning the multi-agent workflow.

Grounding specifications:
- [`workflow.md`](../../workflow.md): Complete architecture and lifecycle stages.
- [`workflow/roles/`](../../workflow/roles/): Specialized system prompt templates and schemas.
- [`workflow/protocols/`](../../workflow/protocols/): Decision logic, safeguards, iteration model, and HITL reversibility gates.

---

## Operational Execution Protocol

When activated by the user (or via `/verify-and-repair`), the agent assumes the role of **Primary Orchestrator** and executes the following protocol:

### Step 1: Ingest Scope & Profile Environment
1. Identify the requested execution scope:
   - **Full Codebase Mode:** Scans entire repository symbol tree.
   - **Feature / Section Mode:** Scoped to a specific directory or module (e.g. `src/auth/`).
   - **Commit / Diff Mode:** Scoped to a git diff range (e.g. `main..HEAD`).
2. Detect directory-scoped toolchains (`pyproject.toml`, `package.json`, `Cargo.toml`, `*.sln`, `go.mod`).
3. Check for existing test suites. If absent, set `TEST_MODE = SYNTHESIZED_HARNESS`.
4. Initialize or update [`.workflow_state.json`](../../.workflow_state.json) and verify [`.agent_harness/`](../../.agent_harness/).

### Step 2: Stage 1 — Passive Audit & Fan-In Synthesis
1. Calculate parallel Auditor pool size $N_{\text{auditors}} = \text{clamp}(1, \max(D_{\text{domains}}, \lceil F_{\text{files}} / 25 \rceil), K_{\text{max\_auditors}})$.
2. If $N_{\text{auditors}} > 1$, partition scope by architectural domains or orthogonal analysis lenses (Correctness, Performance, Concurrency, Security).
3. Spawn $N_{\text{auditors}}$ **Auditor Subagents** in parallel (`invoke_subagent` with Role: `Auditor Agent`) using [`workflow/roles/auditor.md`](../../workflow/roles/auditor.md). Pass active tombstone registry to `<suppressed_candidates>`.
4. Enforce passive read-only operations (zero write tools, no diffs). Max 15 turns per auditor.
5. If $N_{\text{auditors}} > 1$: Spawn **Auditor Synthesizer Subagent** (`invoke_subagent` with Role: `Auditor Synthesizer Agent`) using [`workflow/roles/auditor_synthesizer.md`](../../workflow/roles/auditor_synthesizer.md) to perform AST symbol intersection matching, corroboration score boosting, contradiction handling, and schema validation into a canonical `RawAuditReport`.
6. If zero findings are discovered: terminate with `STATUS_NO_FINDINGS_DISCOVERED` (Iteration 1) or `STATUS_CONVERGED` (Iteration > 1).

### Step 3: Stage 2 — Deterministic Parallel Verification
1. Size the Verifier worker pool: $N_{\text{verifiers}} = \min(M_{\text{candidates}}, K_{\text{max\_verifiers}})$.
2. For each candidate finding in `RawAuditReport`, spawn a **Verifier Subagent** (`invoke_subagent` with Role: `Verifier Agent`) executing in an isolated Git worktree (`../worktree-verify-<finding_id>`) using [`workflow/roles/verifier.md`](../../workflow/roles/verifier.md).
3. If no tests exist: write standalone script in `.agent_harness/reproduce_<finding_id>.<ext>` (`exit 1` unpatched, `exit 0` fixed) and establish baseline compilation check.
4. Execute reproduction $K=3$ times to confirm determinism. Max 10 turns per candidate.
5. Receive output conforming to `VerifierHandoffPayload` (`CONFIRMED`, `UNVERIFIED`, `BLOCKED`).
6. Aggregate results:
   - Union of `verified_findings` $\rightarrow$ proceed to Stage 3 ($T_C$ Calculation).
   - Union of `unverified_findings` $\rightarrow$ append to Unverified Tombstone Registry.
   - Union of `blocked_findings` $\rightarrow$ consolidate into a single Human Escalation modal (`ask_question`).
   - If all candidates are `UNVERIFIED`: Terminate with `STATUS_ALL_CANDIDATES_UNVERIFIED`.

### Step 4: Stage 3 — Dynamic Planning ($T_C$ Routing)
1. Calculate Task Complexity:
   $$T_C = 0.35 \cdot F_{\text{count}} + 0.25 \cdot S_{\text{count}} + 0.25 \cdot D_{\text{depth}} + 0.15 \cdot A_{\text{score}}$$
2. If $T_C < 1.5$: Bypass planning. Emit `DirectImplementationManifest` directly to Stage 4.
3. If $T_C \ge 1.5$: Spawn a **Planner Subagent** (`invoke_subagent` with Role: `Planner Agent`) using [`workflow/roles/planner.md`](../../workflow/roles/planner.md) to generate `ImplementationPlanDAG` with AST symbol locks. Sizing cap: $\le 3$ files and $\le 5$ symbols per work unit.

### Step 5: Stage 4 — Scoped Implementation
1. For each work unit, create an isolated Git worktree:
   ```powershell
   git worktree add -b feature/<id> ../worktree-<id> HEAD
   ```
2. Spawn an **Implementer Subagent** (`invoke_subagent` with Role: `Implementer Agent`) using [`workflow/roles/implementer.md`](../../workflow/roles/implementer.md).
3. Enforce blast-radius containment and anchored search/replace syntax (`<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE`).
4. Implementer verifies fix locally with reproduction command. Max 8 turns per unit.
5. Receive `ImplementerOutputContract`.

### Step 6: Stage 5 — Adversarial Review & Resolution
1. Run automated Gates 1–3:
   - **Gate 1:** Diff path validation (reject test edits; whitelist `.agent_harness/`).
   - **Gate 2:** Isolated test runner execution (100% F2P pass, zero P2P delta regressions). On bare metal, verify test file SHA256 checksums match pre-test snapshot.
   - **Gate 3:** Static analysis clean; zero inline suppressions (`# noqa`, `@ts-ignore`).
2. **Gate 4:** Spawn an independent **Reviewer Subagent** (`invoke_subagent` with Role: `Reviewer Agent`) in a clean context window using [`workflow/roles/reviewer.md`](../../workflow/roles/reviewer.md).
3. If Reviewer issues `CHANGES_REQUESTED`: Implementer resolves findings (fix vs counter-proof) within a strict ceiling of 2 rounds.

### Step 7: Stage 6 — Two-Stage Integration & Action Reversibility
1. Candidate branch enters single-lane rebase queue (`git rebase <TargetBranch>`). On conflict, execute `git rebase --abort`.
2. **Tier 1 (Autonomous):** Fast-forward commit patch to local integration branch `workflow/candidate-fixes`.
3. **Tier 3 (Mandatory Human Escalation):** Fast-forward merging into `main` or pushing remote requires interactive human confirmation via `ask_question`, unless the user explicitly requested autonomous merging.
4. Prune worktrees using safe handle-release retries.

### Step 8: Multi-Iteration Evaluation
1. Check stopping criteria:
   - True convergence ($\Delta I = 0$).
   - Normalized patch oscillation ($\text{SHA256}(\text{Canonicalize}(\text{Diff}_N)) == \text{SHA256}(\text{Canonicalize}(\text{Diff}_{N-2}))$).
   - Iteration cap ($X=3$) or budget ceiling.
2. If continuing to Iteration $N+1$: Compact state delta, add unverified findings to the Unverified Tombstone Registry (`<suppressed_candidates>`), and loop back to Step 2.
