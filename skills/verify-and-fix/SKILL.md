---
name: verify-and-fix
description: >-
  Execute the autonomous multi-agent defect verification and resolution workflow across any scope
  (full codebase, specific feature/directory, or a commit/diff range). Triggering is governed strictly
  by the depth and rigor of the requested verification, NEVER by code size or scope width. Use ONLY when
  explicitly invoked via /verify-and-fix or when the user requests a deep, rigorous verification
  requiring empirical reproduction proofs, root-cause diagnosis, worktree isolation, and adversarial review.
  Do NOT use for shallow, routine, or quick in-turn edits (typos, quick fixes, syntax/lint errors, or simple questions).
---

# Automated Defect Verification & Resolution Skill (`/verify-and-fix`)

This skill equips the active AI agent to bootstrap and spawn the dedicated **Primary Orchestrator Subagent**, driving the end-to-end multi-agent defect verification and resolution lifecycle natively across supported harnesses (Antigravity CLI, OpenCode, Codex CLI, Cursor, Claude Code).

> [!IMPORTANT]
> **Activation Gate & Scope Invariants:**
> - **Scope Agnostic:** Operates over **any code subset**—an entire codebase, a specific feature or subsystem path, or just a commit/set of commits (`git diff`). Codebase-wide scope is **NOT** an activation requirement.
> - **Activation Decider is "Deepness" (Rigor of Analysis):** The sole criterion for activating this workflow is the **depth and rigor** of the verification requested:
>   - **Activate when:** Explicitly requested via `/verify-and-fix`, or when the user requests a **deep, empirical verification and resolution pass** on the targeted code subset (requiring standalone reproduction harnesses in `.agent_harness/`, deterministic `exit 1` -> `exit 0` proofs, root-cause defect elimination, worktree-isolated patching, and adversarial review).
>   - **Do NOT activate when (Bypass):** The task is **shallow, routine, or quick** (fixing a typo, simple syntax/lint correction, routine one-liner bug fix, quick explanation, standard small feature work). Address these directly and locally in-turn without spawning the multi-agent workflow.

Grounding specifications:
- [`workflow.md`](../../workflow.md): Complete architecture and lifecycle stages.
- [`AGENTS.md`](../../AGENTS.md): Workspace guidelines and action reversibility taxonomy.
- [`agents/`](../../agents/): Specialized agent role declarations.
- [`workflow/roles/`](../../workflow/roles/): System prompt templates and JSON schemas.
- [`workflow/protocols/`](../../workflow/protocols/): Decision logic, safeguards, iteration model, and HITL reversibility gates.
- Tool mappings: [Antigravity](./references/antigravity-tools.md) | [OpenCode](./references/opencode-tools.md) | [Codex](./references/codex-tools.md) | [Cursor](./references/cursor-tools.md) | [Claude](./references/claude-tools.md).

---

## Operational Execution Protocol

When activated by the user (or via `/verify-and-fix`), execution proceeds in two distinct layers:
1. **Bootstrap Dispatcher Layer (Root Agent Session):** Ingests scope, initializes workspace hygiene, and spawns the dedicated Primary Orchestrator in a clean, unpolluted context window.
2. **Orchestrator Execution Layer (Dedicated Spawned Subagent):** Operates under the dedicated system contract in [`agents/orchestrator.agent.md`](../../agents/orchestrator.agent.md) to govern worker subagents (Auditors, Verifiers, Planner, Implementers, Reviewer) across all 8 lifecycle steps.

---

### Layer 1: Bootstrap Dispatcher Protocol (Root Agent)

1. **Scope Parsing:** Identify the requested execution scope from the prompt or arguments:
   - **Full Codebase Mode:** Ingests global repository AST symbol tree.
   - **Feature / Section Mode:** Scoped strictly to designated directory or module (e.g., `src/auth/`).
   - **Commit / Diff Mode:** Scoped to a git diff range (e.g., `main..HEAD` or specific commit).
2. **Target Workspace Bootstrap:**
   Run the setup script to validate git hygiene, ensure the integration branch `workflow/candidate-fixes` exists, prepare `.agent_harness/`, and initialize `.workflow_state.json`:
   - Windows PowerShell: `pwsh -File skills/verify-and-fix/scripts/setup-workspace.ps1`
   - POSIX: `bash skills/verify-and-fix/scripts/setup-workspace.sh`
3. **Spawn Dedicated Primary Orchestrator Subagent:**
   To guarantee a completely clean context window, zero conversational history bleed, and strict enforcement of the Delegation Invariant (preventing the root agent from eagerly writing code), launch the **Primary Orchestrator Subagent**:
   - **Antigravity CLI:** Call `invoke_subagent` with:
     - `TypeName`: `"orchestrator"` (or `"self"` passing `agents/orchestrator.agent.md` instructions if custom types are not pre-registered in the active session)
     - `Role`: `"Primary Orchestrator"`
     - `Workspace`: `"inherit"`
     - `Prompt`: Pass the target scope, scope mode, and instruction to orchestrate the lifecycle according to `agents/orchestrator.agent.md`. Include your conversation ID so the Orchestrator can deliver milestone updates and the final review report.
   - **OpenCode:** Dispatch `@orchestrator` with the target scope.
   - **Claude Code / Codex / Cursor:** Launch the orchestrator task/agent per harness tool mappings.
4. **Monitor & Deliver Final Report:**
   The active root agent monitors the background orchestrator task, surfaces any Tier 3 human escalation modals (`ask_question`) if needed, and delivers the final review report to the user upon convergence.

*(Emergency Inlining Fallback: If executing in a constrained runtime that strictly disallows multi-level subagent nesting, the active agent assumes the Orchestrator role directly and executes Layer 2 below).*

---

### Layer 2: Orchestrator Execution Lifecycle (Spawned Subagent)

The spawned **Primary Orchestrator Subagent** executes the following 8-step lifecycle within its dedicated, isolated context:

### Step 1: Ingest Scope & Profile Environment
1. Identify the requested execution scope:
   - **Full Codebase Mode:** Scans entire repository symbol tree.
   - **Feature / Section Mode:** Scoped to a specific directory or module (e.g. `src/auth/`).
   - **Commit / Diff Mode:** Scoped to a git diff range (e.g. `main..HEAD`).
2. Detect directory-scoped toolchains (`pyproject.toml`, `package.json`, `Cargo.toml`, `*.sln`, `go.mod`).
3. Check for existing test suites. If absent, set `TEST_MODE = SYNTHESIZED_HARNESS`.
4. Initialize target workspace using [setup-workspace script](skills/verify-and-fix/scripts/setup-workspace.ps1) (or [`setup-workspace.sh`](skills/verify-and-fix/scripts/setup-workspace.sh) on POSIX) to validate git hygiene, verify worktree support, establish integration branch `workflow/candidate-fixes`, ensure `.agent_harness/` and `.agent_harness/ast_cache/` are prepared, and initialize or update `.workflow_state.json`.
5. **Deterministic Multi-Language AST Pre-Indexing (Zero LLM Tokens):**
   Execute the decision engine to parse and index the target scope across all supported major languages (Python, C#, Java, Go, C, C++, TypeScript, JavaScript, Rust, Kotlin):
   ```bash
   python skills/verify-and-fix/scripts/decision_engine.py ast-index --path <target_scope> --max-tokens 1024
   ```
   This constructs the symbol graph, computes PageRank centrality, and caches the ephemeral symbol map in `.agent_harness/ast_cache/` at $<50\text{ms}$ latency.
6. **Capture Baseline Test Checksums:**
   Capture pre-execution test suite SHA256 checksums to enforce Gate 2 test-tampering detection:
   ```bash
   python skills/verify-and-fix/scripts/decision_engine.py test-integrity > .agent_harness/test_baseline_checksums.json
   ```

### Step 2: Stage 1 — Passive Audit & Fan-In Synthesis
1. Execute the decision engine to determine the parallel Auditor pool size and partitioning strategy:
   ```bash
   python skills/verify-and-fix/scripts/decision_engine.py auditor-pool --files <F> --domains <D>
   ```
   Parse the returned `n_auditors` ($N_{\text{auditors}} = \text{clamp}(1, \max(D_{\text{domains}}, \lceil F_{\text{files}} / 25 \rceil), 4)$) and `strategy`.
2. Partition scope according to the returned `strategy` (`DOMAIN_PARTITIONING` vs `ORTHOGONAL_LENSES` vs `SINGLE_AUDITOR`).
3. For each partition, extract its compact AST subgraph:
   ```bash
   python skills/verify-and-fix/scripts/decision_engine.py ast-index --path <assigned_partition_scope> --format markdown --max-tokens 1024
   ```
   Inject the rendered `<partition_ast_subgraph>` into the Auditor's `<codebase_context>` with `cache_control={"type": "ephemeral"}` prefix breakpoint (unlocking 90% prompt caching discounts).
4. Spawn $N_{\text{auditors}}$ **Auditor Subagents** in parallel (`invoke_subagent` with Role: `Auditor Agent`, TypeName: `auditor`, Workspace: `"inherit"`) using [`agents/auditor.agent.md`](../../agents/auditor.agent.md). Pass active tombstone registry to `<suppressed_candidates>`. Auditors use `decision_engine.py ast-query` for targeted symbol and caller lookup.
5. Enforce passive read-only operations (zero write tools, no diffs). Max 15 turns per auditor.
6. When all auditors complete:
   - If $N_{\text{auditors}} = 1$: Promote/wrap the returned `IndividualAuditReport` directly into `RawAuditReport` format without invoking the synthesizer: set `"raw_findings"` to the auditor's findings and `"synthesis_metadata"` with `"total_raw_findings": len(findings)`, `"deduplicated_findings_count": len(findings)`, and `"cross_auditor_agreement_ratio": 1.0`.
   - If $N_{\text{auditors}} > 1$: Spawn **Auditor Synthesizer Subagent** (`invoke_subagent` with Role: `Auditor Synthesizer Agent`, TypeName: `auditor-synthesizer`) using [`agents/auditor-synthesizer.agent.md`](../../agents/auditor-synthesizer.agent.md) to perform AST symbol intersection matching, corroboration score boosting, contradiction handling, and schema validation into a canonical `RawAuditReport`.
7. If zero findings are discovered: terminate with `STATUS_NO_FINDINGS_DISCOVERED` (Iteration 1) or `STATUS_CONVERGED` (Iteration > 1).

### Step 3: Stage 2 — Deterministic Parallel Verification
1. Execute the decision engine to determine the Verifier worker pool size:
   ```bash
   python skills/verify-and-fix/scripts/decision_engine.py verifier-pool --candidates <M>
   ```
   Parse the returned `n_verifiers` ($N_{\text{verifiers}} = \min(M_{\text{candidates}}, 4)$).
2. For each candidate finding in `RawAuditReport`, create an isolated ephemeral worktree:
   ```powershell
   git worktree add -B verify/<finding_id> .worktrees/verify-<finding_id> HEAD
   ```
   Then spawn a **Verifier Subagent** (`invoke_subagent` with Role: `Verifier Agent`, TypeName: `verifier`, Workspace: `"inherit"`) executing in `.worktrees/verify-<finding_id>` using [`agents/verifier.agent.md`](../../agents/verifier.agent.md).
3. If no tests exist: write standalone script in `.agent_harness/reproduce_<finding_id>.<ext>` (`exit 1` unpatched, `exit 0` fixed) and establish baseline compilation check.
4. Execute reproduction $K=3$ times to confirm determinism. Max 10 turns per candidate.
5. Receive output conforming to `VerifierHandoffPayload` (`CONFIRMED`, `UNVERIFIED`, `BLOCKED`).
6. Aggregate results:
   - For confirmed findings with synthesized harnesses, copy `.agent_harness/` scripts from `.worktrees/verify-<finding_id>/.agent_harness/` to the root workspace `.agent_harness/` before removing or pruning verification worktrees.
   - Union of `verified_findings` $\rightarrow$ proceed to Stage 3 ($T_C$ Calculation).
   - Union of `unverified_findings` $\rightarrow$ append to Unverified Tombstone Registry.
   - Union of `blocked_findings` $\rightarrow$ consolidate into a single Human Escalation modal (`ask_question`).
   - If all candidates are `UNVERIFIED`: Terminate with `STATUS_ALL_CANDIDATES_UNVERIFIED`.

### Step 4: Stage 3 — Dynamic Planning ($T_C$ Routing) & Sub-Orchestration
1. **Sub-Orchestrator Trigger:** If verified findings span $\ge 2$ decoupled architectural domains OR total verified findings $M \ge 6$, dynamically spawn **Sub-Orchestrator Subagents** (`invoke_subagent` with TypeName: `sub-orchestrator`, Role: `Sub-Orchestrator Agent`) using [`agents/sub-orchestrator.agent.md`](../../agents/sub-orchestrator.agent.md) for each domain partition.
2. Execute the decision engine to calculate Task Complexity ($T_C$) and determine planning routing:
   ```bash
   python skills/verify-and-fix/scripts/decision_engine.py tc --files <F> --symbols <S> --depth <D> --coupling <A>
   ```
   Parse the returned `tc` ($T_C = 0.35 F + 0.25 S + 0.25 D + 0.15 A$) and `route`.
3. Follow the returned `route`:
   - If `DIRECT_IMPLEMENTATION` ($T_C < 1.5$): Bypass planning. Emit `DirectImplementationManifest` directly to Stage 4.
   - If `PLANNER_DAG` ($T_C \ge 1.5$): Spawn a **Planner Subagent** (`invoke_subagent` with Role: `Planner Agent`, TypeName: `planner`) using [`agents/planner.agent.md`](../../agents/planner.agent.md) to generate `ImplementationPlanDAG` with AST symbol locks. Sizing cap: $\le 3$ files and $\le 5$ symbols per work unit.

### Step 5: Stage 4 — Scoped Implementation
1. If multiple work units exist, execute the decision engine to partition units into conflict-free concurrent stages:
   ```bash
   python skills/verify-and-fix/scripts/decision_engine.py partition-units --units-file <path_to_units.json>
   ```
2. For each work unit in the active stage, create an isolated Git worktree:
   ```powershell
   git worktree add -B feature/<id> .worktrees/feature-<id> HEAD
   ```
   If `.agent_harness/` exists in the root workspace, copy `.agent_harness/reproduce_*` scripts into `.worktrees/feature-<id>/.agent_harness/` (omitting `.agent_harness/ast_cache/`) to ensure reproduction scripts are available within the worktree.
3. Spawn an **Implementer Subagent** (`invoke_subagent` with Role: `Implementer Agent`, TypeName: `implementer`, Workspace: `"inherit"`) using [`agents/implementer.agent.md`](../../agents/implementer.agent.md).
   - **Isolation Invariant:** Target the worktree directory path (`.worktrees/feature-<id>`). Instruct the Implementer that all edits and tests must run strictly within the worktree.
4. Enforce blast-radius containment and anchored search/replace syntax (`<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE`).
5. Implementer verifies fix locally inside the worktree with reproduction command. Max 8 turns per unit.
6. Receive `ImplementerOutputContract`.

### Step 6: Stage 5 — Adversarial Review & Resolution
1. Run automated Gates 1–3:
   - **Gate 1:** Diff path validation (reject test edits and build/config edits including `*.csproj`, `Directory.Packages.props`, `Cargo.toml`, etc.; whitelist `.agent_harness/`):
     ```bash
     python skills/verify-and-fix/scripts/decision_engine.py check-boundary --diff-file <candidate_diff>
     ```
   - **Gate 2:** Isolated test runner execution (100% F2P pass, zero P2P delta regressions). Verify test file SHA256 checksums match pre-test snapshot:
     ```bash
     python skills/verify-and-fix/scripts/decision_engine.py test-integrity --baseline .agent_harness/test_baseline_checksums.json
     ```
   - **Gate 3:** Static analysis clean; zero inline suppressions (`# noqa`, `@ts-ignore`, `#pragma warning disable`, `[SuppressMessage]`, etc.):
     ```bash
     python skills/verify-and-fix/scripts/decision_engine.py check-suppressions --diff-file <candidate_diff>
     ```
2. **Gate 4:** Spawn an independent **Reviewer Subagent** (`invoke_subagent` with Role: `Reviewer Agent`, TypeName: `reviewer`, Workspace: `"inherit"`) in a clean context window using [`agents/reviewer.agent.md`](../../agents/reviewer.agent.md).
   - In the dispatch prompt, format review inputs with explicit CDATA wrappers for all diff and log content to avoid token tree corruption:
     ```xml
     <task_definition>
     Target Finding ID: {{finding_id}}
     Acceptance Criteria:
     <![CDATA[
     {{acceptance_criteria}}
     ]]>
     </task_definition>

     <review_inputs>
     <git_diff>
     <![CDATA[
     {{unified_diff}}
     ]]>
     </git_diff>

     <static_analysis_report>
     <![CDATA[
     {{static_analysis_output}}
     ]]>
     </static_analysis_report>

     <test_execution_logs>
     <![CDATA[
     {{test_logs}}
     ]]>
     </test_execution_logs>
     </review_inputs>
     ```
     Zero implementer conversation history is passed, guaranteeing an adversarial inspection.
3. If Reviewer issues `CHANGES_REQUESTED`:
   - If based on subjective architectural tradeoffs or ambiguities, pause and escalate to user via `ask_question`.
   - Otherwise, Implementer resolves findings (fix vs counter-proof) within a strict ceiling of 2 rounds. If permanently rejected after 2 rounds, mark as `FAILED_REVIEW`.

### Step 7: Stage 6 — Two-Stage Integration & Action Reversibility
1. Candidate branch enters single-lane rebase queue (`git rebase <TargetBranch>`). On conflict, execute `git rebase --abort`. Reschedule unit at most once ($R_{\text{rebase\_max}} = 1$) for implementer realignment; if it fails again, mark unit as `CONFLICT_ABORT`.
2. **Tier 1 (Autonomous):** Fast-forward commit patch to local integration branch `workflow/candidate-fixes`.
3. **Tier 3 (Mandatory Human Escalation):** Fast-forward merging into `main` or pushing remote requires interactive human confirmation via `ask_question`, unless the user explicitly requested autonomous merging.
4. Prune worktrees using [clean-workspace script](skills/verify-and-fix/scripts/clean-workspace.ps1) (or [`clean-workspace.sh`](skills/verify-and-fix/scripts/clean-workspace.sh) on POSIX).

### Step 8: Multi-Iteration Evaluation
1. Capture active diff & check stopping criteria:
   ```bash
   git diff $iteration_start_head HEAD > .agent_harness/iteration_delta.diff
   ```
   - True convergence: $\Delta I = 0$.
   - Patch oscillation: execute the decision engine:
     ```bash
     python skills/verify-and-fix/scripts/decision_engine.py diff-hash --diff-file .agent_harness/iteration_delta.diff --history-file .workflow_state.json
     ```
     If `is_oscillating == true`, halt immediately with `STATUS_OSCILLATION_DETECTED`.
   - Iteration cap: $X = 3$.
2. State update & tracking:
   - Capture `current_hash` from `diff-hash` and append it to `"patch_history"` in `.workflow_state.json`.
3. If continuing to Iteration $N+1$:
   - Compact state delta into `.workflow_state.json`.
   - For all non-actionable findings (including `UNVERIFIED`, `BLOCKED`, `FAILED_CEILING_REACHED`, `FAILED_REVIEW`, and `CONFLICT_ABORT`), compute deterministic tombstone signatures:
     ```bash
     python skills/verify-and-fix/scripts/decision_engine.py tombstone-hash --file <f> --symbol <s> --category <c>
     ```
     Append all resulting objects `{"canonical_key": "<key>", "file_path": "<f>", "symbol_name": "<s>", "category": "<c>", "signature_hash": "<hash>"}` to `unverified_tombstones` in `.workflow_state.json` so downstream auditors suppress them.
   - Loop back to Step 2.

---

### Multi-Harness Subagent Invocation Reference
When delegating to subagents across different agentic runtime environments, map orchestration commands according to the active harness:
- **Google Antigravity CLI (AGY):** Use `invoke_subagent` with `TypeName` (`auditor`, `auditor-synthesizer`, `verifier`, `planner`, `implementer`, `reviewer`, `sub-orchestrator`), `Role`, and `Workspace: "branch"` (or `"inherit"` for auditors). Communicate results back using `send_message(Recipient: <orchestrator_conversation_id>)`. In environments where custom agent types are not pre-registered, declare them via `define_subagent` or invoke with `TypeName: "self"` passing specialized instructions.
- **Claude Code:** Use the `Task` tool to spawn subagents in an isolated context window with the corresponding system instructions.
- **OpenCode:** Use the `subagent` tool with the designated agent name (`agent: "auditor"`, `agent: "implementer"`, etc.).
- **Codex CLI:** Use the `task` tool to spawn background subagents.
