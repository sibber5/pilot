# 1. Workflow Summary

The Automated Defect Verification & Resolution Workflow is a fully autonomous, research-grounded, harness-agnostic system designed to discover, verify, plan, implement, review, resolve, and integrate software defect resolutions and performance optimizations. Grounded in empirical software engineering research and frontier LLM agent evaluations (including SWE-bench-Live, Terminal-Bench 2.0, Harness Engineering, BOAD, Opera, and Generator-Evaluator separation), the workflow operates end-to-end autonomously for all reversible, non-destructive actions, eliminating manual review bottlenecks in favor of rigorous, automated multi-agent verification and adversarial inspection.

Human engagement is governed by a formal Human-in-the-Loop (HITL) Action Reversibility Taxonomy: a human is engaged strictly when an agent encounters an irreversible Tier 3 action (e.g., merging into the default branch, pushing to a remote origin, destructive deletions), a subjective architectural decision lacking objective standards, or missing environmental credentials.

### Universal Scope & Dynamic Fan-Out / Fan-In Parallelism
To prevent context saturation, shallow AST recall, and sequential verification bottlenecks, the workflow incorporates **Dynamic Fan-Out / Fan-In (MapReduce)** architecture across both the Audit and Verification stages:
1. **Dynamic Audit Fan-Out ($N_{\text{auditors}} \in [1, 4]$):** Codebases are partitioned across architectural subsystems or orthogonal analysis lenses (Correctness, Performance, Concurrency, Security). Discrete audit streams are merged and deduplicated by a specialized **Auditor Synthesizer Agent**.
2. **Parallel Verification Pool ($N_{\text{verifiers}} \in [1, 4]$):** Candidate findings are dispatched concurrently into dedicated isolated Git worktrees (`workflow/verify/<finding_id>`), collapsing verification latency by up to ~70%.

### Universal Scope & Codebase Adaptability
The workflow operates reliably across any arbitrary codebase regardless of architecture, programming language, framework, or tooling differences, supporting three operational execution scopes:
1. **Full Codebase Mode:** Ingests the global repository AST symbol map and scans across all modules.
2. **Feature / Section Mode:** Bounds analysis and implementation strictly to a designated directory, module, or subsystem path.
3. **Commit / Diff Review Mode:** Executes on a specific commit or range of commits (`git diff <base>..<head>`), auditing and verifying the exact delta of code changes to detect regressions, edge cases, or incomplete implementations.

### Universal Test-Infrastructure Adaptability
- **Codebases with Existing Tests:** Employs the formal SWE-bench-Live dual-suite protocol (Fail-to-Pass reproduction + delta Pass-to-Pass regression suite).
- **Codebases with ZERO Existing Tests:** The absence of a pre-existing test suite does not block execution. The Verifier autonomously synthesizes self-contained execution scripts in `.agent_harness/reproduce_<finding_id>.<ext>` to establish deterministic Fail-to-Pass proofs, and constructs an ephemeral baseline smoke/compilation suite to guarantee non-regression.

The architecture is organized modularly into specialized role specifications and operational protocols located in [`workflow/`](./workflow/):
- **Role Specifications:** [`orchestrator.md`](./workflow/roles/orchestrator.md), [`sub_orchestrator.md`](./workflow/roles/sub_orchestrator.md), [`auditor.md`](./workflow/roles/auditor.md), [`auditor_synthesizer.md`](./workflow/roles/auditor_synthesizer.md), [`verifier.md`](./workflow/roles/verifier.md), [`planner.md`](./workflow/roles/planner.md), [`implementer.md`](./workflow/roles/implementer.md), [`reviewer.md`](./workflow/roles/reviewer.md).
- **Protocol Specifications:** [`decision_logic.md`](./workflow/protocols/decision_logic.md), [`iteration_model.md`](./workflow/protocols/iteration_model.md), [`safeguards_and_gates.md`](./workflow/protocols/safeguards_and_gates.md), [`human_input_and_blockers.md`](./workflow/protocols/human_input_and_blockers.md).

The workflow is launchable natively via the [`skills/verify-and-fix/SKILL.md`](./skills/verify-and-fix/SKILL.md) skill (invoked via `/verify-and-fix` in conversational sessions or `--prompt "/verify-and-fix"` in CI) and powered by specialized harness subagents in [`agents/`](./agents/), decoupled from specific IDEs through Model Context Protocol (MCP) tool interfaces, universal JSON agent contracts, and a durable state machine.

### Core Lifecycle Stages
1. **Stage 1: Deterministic Multi-Language AST Pre-Indexing, Audit Fan-Out & Deduplication Synthesis:** Deterministically pre-indexes target partitions across 10 major languages (Python, C#, Java, Go, C, C++, TypeScript, JavaScript, Rust, Kotlin) into `.agent_harness/ast_cache/` in $<50\text{ms}$ with zero LLM generation tokens. Dynamically partitions the codebase and spawns up to 4 parallel Auditor agents with cached `<partition_ast_subgraph>` prefixes. An Auditor Synthesizer correlates AST symbol intersections, boosts confidence on corroborated issues, suppresses known false-positive tombstones, and outputs a canonical `RawAuditReport`.
2. **Stage 2: Parallel Empirical Verification Pool:** Spawns up to 4 concurrent Verifier agents in dedicated isolated worktrees. Uses existing test runners or autonomously authors standalone scripts in `.agent_harness/`. Results are unified: `CONFIRMED` advance to Stage 3; `UNVERIFIED` are permanently dropped and added to the Unverified Tombstone Registry; `BLOCKED` findings trigger human escalation.
3. **Stage 3: Planning & Sub-Orchestration (Dynamic Complexity Routing):** Evaluates the composite Task Complexity Metric ($T_C$). Localized fixes ($T_C < 1.5$) bypass planning entirely for direct implementation via `DirectImplementationManifest`. Complex cross-module refactors ($T_C \ge 1.5$) trigger a Planner Agent to construct an acyclic DAG with AST symbol reservations. When confirmed findings span $\ge 2$ decoupled architectural domains or workload volume $M \ge 6$, the Primary Orchestrator dynamically instantiates Sub-Orchestrator agents to oversee worker dispatch and review across domain partitions.
4. **Stage 4: Implementation (Scoped Patching):** Concurrent or serialized Implementer agents apply anchored search/replace edits within isolated Git worktrees, strictly bounded by blast-radius limits ($\le 3$ files, $\le 5$ symbols) and AST symbol locks.
5. **Stage 5: Review and Resolution (Adversarial Quality Gate & Implementer Resolution):** An autonomous 4-gate verification defense: path boundary check, read-only test harness execution (with bare-metal checksum fallback), automated static analysis/suppression scanning, and an independent adversarial Reviewer Agent operating in a fresh context window. The Implementer autonomously resolves review findings within a 2-cycle ceiling by fixing verified issues or demonstrating invalidity with test traces.
6. **Stage 6: Commit Gating & Two-Stage Integration:** Approved candidate patches enter an automated single-lane rebase merge queue with automatic conflict abort. Patches are fast-forward committed autonomously to a local integration branch (Tier 1: `workflow/candidate-fixes`). Merging into `main` or pushing to remote origin is enforced as a Tier 3 action requiring human sign-off via modal (or explicit `--autonomous-main-merge` override).
7. **Stage 7: Iteration Model:** Supports executing the complete lifecycle for $X$ repeated iterations autonomously, using durable state checkpointing, state delta compaction with an Unverified Tombstone Registry to prevent context rot and "Verify Again" loops, normalized patch oscillation detection, and deterministic convergence criteria.

---

## 2. Agent Roles

Every agent role is defined with explicit operational boundaries, tool access constraints, context window policies, deployable prompt templates, and strict invariants grounded in empirical literature.

```
                    ┌──────────────────────────────────────────────┐
                    │          Primary Orchestrator Agent          │
                    │   - Heuristic Partitioning & Sizing Engine   │
                    │   - Autonomous Global State Management       │
                    │   - Dynamic Sizing, Concurrency & Tc Gating  │
                    └───────────────────────┬──────────────────────┘
                                            │
           =================== STAGE 1: AUDIT FAN-OUT ===================
                                            │
               ┌────────────────────────────┼────────────────────────────┐
               ▼                            ▼                            ▼
      ┌──────────────────┐         ┌──────────────────┐         ┌──────────────────┐
      │ Auditor Agent 1  │         │ Auditor Agent 2  │         │ Auditor Agent N  │
      │ (Subsystem A)    │         │ (Subsystem B)    │         │ (Analysis Lens)  │
      └────────┬─────────┘         └────────┬─────────┘         └────────┬─────────┘
               │                            │                            │
               └────────────────────────────┼────────────────────────────┘
                                            ▼
                               ┌─────────────────────────┐
                               │   Auditor Synthesizer   │
                               │  (Dedup & Intersection) │
                               └────────────┬────────────┘
                                            │ Canonical RawAuditReport
                                            ▼
         ================ STAGE 2: VERIFICATION FAN-OUT ================
                                            │
               ┌────────────────────────────┼────────────────────────────┐
               ▼                            ▼                            ▼
      ┌──────────────────┐         ┌──────────────────┐         ┌──────────────────┐
      │ Verifier Agent 1 │         │ Verifier Agent 2 │         │ Verifier Agent M │
      │ (Finding AUD-001)│         │ (Finding AUD-002)│         │ (Finding AUD-00M)│
      │ [Worktree/Sandbox│         │ [Worktree/Sandbox│         │ [Worktree/Sandbox│
      └────────┬─────────┘         └────────┬─────────┘         └────────┬─────────┘
               │                            │                            │
               └────────────────────────────┼────────────────────────────┘
                                            ▼
                               ┌─────────────────────────┐
                               │ Orchestrator Stage 2 Agg│
                               │ (Tri-State Unification) │
                               └────────────┬────────────┘
                                            │ VerifiedAuditReport
                                            ▼
                               ┌─────────────────────────┐
                               │ Stage 3: Planning (Tc)  │
                               │ (Direct vs DAG Routing) │
                               └────────────┬────────────┘
                                            │
                                            ▼
                               ┌─────────────────────────┐
                               │ Stage 4: Implementation │
                               │ (Worktree Patching)     │
                               └────────────┬────────────┘
                                            │
                                            ▼
                               ┌─────────────────────────┐
                               │ Stage 5: Review & Resol │
                               │ (4 Gates & Clean Context)│
                               └────────────┬────────────┘
                                            │
                                            ▼
                               ┌─────────────────────────┐
                               │ Stage 6: Two-Stage Integ│
                               │ (Tier 1 Local / Tier 3) │
                               └─────────────────────────┘
```

### 2.1 Primary Orchestrator Agent ([`orchestrator.md`](./workflow/roles/orchestrator.md))
- **Objective:** Coordinate end-to-end execution, calculate dynamic pool sizing for Auditors and Verifiers, profile codebase toolchains and scope, maintain durable workflow state, calculate task complexity ($T_C$), manage concurrency locks and the automated rebase merge queue, enforce the Two-Stage Integration boundary, and evaluate iteration convergence.
- **Strict Invariants:**
  - Delegates all source code editing, test modification, and patch authoring strictly to specialized worker agents.
  - Enforces Tier 1 autonomy for local integration branch commits; enforces Tier 3 human approval modals before merging into `main` or pushing to remote origin.
  - Pauses execution to query the user strictly for Tier 3 actions, subjective design decisions, missing business context, or `BLOCKED` findings.
  - Enforces hard loop limits ($X$ iterations) and financial/token budget ceilings.

### 2.2 Auditor Agent(s) ([`auditor.md`](./workflow/roles/auditor.md))
- **Objective:** Perform non-destructive syntactic, architectural, and static analysis across an assigned partition or analysis lens to identify candidate bugs, behavioral inconsistencies, and lightweight performance optimization opportunities.
- **Dynamic Sizing:** Sized dynamically as $N_{\text{auditors}} = \min(\max(N_{\text{min}}, D_{\text{domains}}, \lceil F_{\text{files}} / 25 \rceil), 4)$, where $N_{\text{min}} = 2$ if $F_{\text{files}} \ge 10$ else $1$.
- **Strict Invariants:** Maintain an exclusively passive, read-only analysis workflow (prompt-enforced: direct write/edit tools are disabled while shell execution is retained strictly for `decision_engine.py ast-query`); forbidden from authoring code diffs or implementation plans; hard ceiling of 15 tool turns per audit pass; respects `<suppressed_candidates>` Unverified Tombstone list.

### 2.3 Auditor Synthesizer Agent ([`auditor_synthesizer.md`](./workflow/roles/auditor_synthesizer.md))
- **Objective:** Fan-in reduction engine of Stage 1. Correlates AST symbol intersections across discrete auditor streams, deduplicates overlapping issues, boosts corroboration scores, filters known false-positive tombstones, and emits a canonical `RawAuditReport`.
- **Strict Invariants:** Passive synthesis posture; zero code editing; outputs strictly valid Draft-07 JSON Schema.

### 2.4 Verifier Agent(s) ([`verifier.md`](./workflow/roles/verifier.md))
- **Objective:** Deterministically validate assigned candidate findings through empirical reproduction prior to any planning or coding.
- **Parallel Pool Execution:** Sized dynamically as $N_{\text{verifiers}} = \min(M_{\text{candidates}}, 4)$. Dispatched concurrently into dedicated isolated Git worktrees (`workflow/verify/<finding_id>`).
- **Test Infrastructure Adaptability:**
  - *When tests exist:* Executes targeted reproduction test ($K=3$ consecutive runs to verify determinism) and records existing Pass-to-Pass baseline.
  - *When ZERO tests exist:* Autonomously authors standalone reproduction script in `.agent_harness/reproduce_<finding_id>.<ext>` (`exit 1` on unpatched code, `exit 0` when fixed) and records an ephemeral baseline compilation/smoke check.
- **Performance Verification:** Enforces microbenchmarks requiring $\ge 15\%$ gain with noise variance $\sigma \le 10\%$; unproven claims marked `UNVERIFIED`.
- **Strict Invariants:** Output strictly categorized into `CONFIRMED`, `UNVERIFIED`, or `BLOCKED` conforming to `VerifierHandoffPayload` JSON Schema; workspace clean rollback (`git reset --hard HEAD && git clean -fdx --exclude=.agent_harness --exclude=.workflow_state.json --exclude=.worktrees && git worktree prune`) before and after runs; hard ceiling of 10 tool turns per finding.

### 2.5 Planner Agent ([`planner.md`](./workflow/roles/planner.md))
- **Objective:** Decompose verified audit findings into a Directed Acyclic Graph (DAG) of discrete, isolated work units with explicit AST symbol reservations.
- **Strict Invariants:** Only invoked when Task Complexity $T_C \ge 1.5$ (localized fixes bypass planning via `DirectImplementationManifest`); bounds work units to $\le 3$ files and $\le 5$ symbols; claims mutually disjoint symbol sets; forbidden from planning items marked `UNVERIFIED` or `BLOCKED`.

### 2.6 Implementer Agent(s) ([`implementer.md`](./workflow/roles/implementer.md))
- **Objective:** Apply targeted code modifications to resolve assigned verified findings or plan work units, and autonomously resolve review findings from the Reviewer Agent.
- **Strict Invariants:** Dispatched with strictly ONE work unit per context; blast radius containment (strictly restricted to assigned files and AST symbols); preserves existing comments, docstrings, formatting, and public APIs; emits anchored search/replace blocks; operates exclusively inside an isolated Git worktree; hard ceiling of 8 edit-and-test turns per work unit; handles turn exhaustion by rolling back worktree and reporting `FAILED_CEILING_REACHED`.

### 2.7 Reviewer Agent ([`reviewer.md`](./workflow/roles/reviewer.md))
- **Objective:** Act as an autonomous, adversarial quality gate to detect logic regressions, trivial stubs, synthetic bugs, test tampering, hardcoded constants, and static analysis violations.
- **Strict Invariants:** Blank context window (zero exposure to Implementer's trajectory); prohibited from modifying code; audits raw unified diffs against base commits in Commit Review Mode; returns structured line-level findings with a binary verdict adhering to `ReviewerReport` JSON Schema: `APPROVED` or `CHANGES_REQUESTED`.

### 2.8 Sub-Orchestrator Agent ([`sub_orchestrator.md`](./workflow/roles/sub_orchestrator.md))
- **Objective:** Dynamically instantiated by the Primary Orchestrator at Stage 3 when verified findings span $\ge 2$ decoupled architectural domains or when workload volume ($M \ge 6$) warrants decentralized worker coordination, preventing context and tool saturation in the primary orchestrator.
- **Operational Scope:** Evaluates Task Complexity ($T_C$) via `decision_engine.py tc` (routing to `DirectImplementationManifest` or a Planner subagent), schedules conflict-free stages via `decision_engine.py partition-units`, provisions isolated Implementer worktrees (`workflow/feature/<unit_id>` at `.worktrees/feature-<unit_id>`, branched from `workflow/candidate-fixes`, copying only `.agent_harness/reproduce_*` scripts), runs automated Gates 1–3 (`check-boundary`, `test-integrity --repo-dir`, `check-suppressions`), and dispatches clean-context Gate 4 Reviewers with CDATA-wrapped raw unified diffs.
- **Strict Invariants:** Never edits source code directly or merges into `main`; emits structured `DomainRollupReport` JSON containing empirical `execution_receipt` attestations (`diff_sha256`, `gate1_passed`, `gate2_passed`, `gate3_passed`, `reviewer_verdict`, `test_exit_code`) for every resolved unit before handing approved candidate branches to the Primary Orchestrator's serialized rebase queue.

---

## 3. End-to-End Flow

### Stage 1: Deterministic Multi-Language AST Pre-Indexing, Audit Fan-Out & Deduplication Synthesis
- **Input:** Target codebase, feature directory, or commit range (`git diff A..B`).
- **Execution:**
  1. The Orchestrator pre-indexes the target scope via `decision_engine.py ast-index`, building the symbol graph, computing centrality, and generating ephemeral cached symbol subgraphs across 10 major languages (Python, C#, Java, Go, C, C++, TypeScript, JavaScript, Rust, Kotlin) into `.agent_harness/ast_cache/`.
  2. The Orchestrator calculates $N_{\text{auditors}} = \min(\max(N_{\text{min}}, D_{\text{domains}}, \lceil F_{\text{files}} / 25 \rceil), 4)$ (where $N_{\text{min}} = 2$ if $F_{\text{files}} \ge 10$ else $1$) and selects partitioning strategy (Subsystems vs. Analysis Lenses).
  3. Dispatches $N_{\text{auditors}}$ concurrent Auditor agents with localized `<partition_ast_subgraph>` blocks (placed in the static prompt prefix for provider- and tier-dependent 75%–95% prompt-caching read discounts via automatic caching or explicit `cache_control: {"type": "ephemeral"}` breakpoints) and the `<suppressed_candidates>` tombstone list. Auditors utilize `decision_engine.py ast-query` for targeted symbol/caller lookups.
  4. When all auditors complete, the **Auditor Synthesizer Agent** correlates AST symbol intersections, merges duplicate findings, boosts corroborated confidence scores, and emits a single canonical `RawAuditReport`.
- **Transition Contract:**
  - If `len(RawAuditReport.findings) == 0`:
    - In Iteration 1: Immediately terminates with `STATUS_NO_FINDINGS_DISCOVERED`.
    - In Iteration $N > 1$: Immediately terminates with `STATUS_CONVERGED`.
  - If `len(RawAuditReport.findings) > 0`: Advances directly to Stage 2.

### Stage 2: Parallel Empirical Verification Pool
- **Input:** Synthesized `RawAuditReport`, sandboxed execution environment.
- **Execution:**
  1. The Orchestrator sizes the Verifier pool: $N_{\text{verifiers}} = \min(M_{\text{candidates}}, 4)$.
  2. Spawns $N_{\text{verifiers}}$ parallel Verifier agents in dedicated isolated worktrees (`workflow/verify/<finding_id>`).
  3. Each Verifier executes reproduction command $K=3$ consecutive times to confirm determinism; in Zero-Test mode, writes `.agent_harness/reproduce_<finding_id>.<ext>`.
  4. Findings are classified into `CONFIRMED`, `UNVERIFIED`, or `BLOCKED`.
  5. The Orchestrator combines completed payloads into an aggregated `VerifierHandoffPayload`.
- **Transition Contract:**
  - If `len(verified_findings) > 0`: Advances confirmed findings to Stage 3.
  - If `len(verified_findings) == 0` AND `len(blocked_findings) > 0`: Pauses execution and triggers Human-Input Escalation. Does not trigger convergence.
  - If `len(verified_findings) == 0` AND `len(blocked_findings) == 0` AND `len(unverified_findings) > 0`: Terminates execution with `STATUS_ALL_CANDIDATES_UNVERIFIED`.
  - If `len(verified_findings) == 0` AND total candidates == 0: Terminates with `STATUS_CONVERGED`.

### Stage 3: Planning, When Needed (Dynamic Complexity Routing)
- **Input:** Aggregated `VerifierHandoffPayload` (`verified_findings`).
- **Execution:**
  1. Orchestrator calculates Task Complexity Metric ($T_C$):
     - **If $T_C < 1.5$ (Localized):** Bypasses planning entirely. Emits `DirectImplementationManifest` to Stage 4.
     - **If $T_C \ge 1.5$ (Architectural):** Dispatches Planner Agent to construct `ImplementationPlanDAG` with AST symbol locks.
- **Output Artifact:** `ImplementationPlanDAG` or `DirectImplementationManifest`.
- **Transition Contract:** Work units capped at $\le 3$ files and $\le 5$ symbols; DAG acyclic; all symbols locked. Advances to Stage 4.

### Stage 4: Implementation (Scoped Patching)
- **Input:** Implementation DAG or Manifest, target codebase.
- **Execution:**
  1. Disjoint work units execute concurrently across isolated Git worktrees; intersecting units execute sequentially.
  2. Implementer applies anchored search/replace blocks.
  3. Implementer executes designated reproduction command locally.
  4. If turn count reaches 8 and tests fail, rolls back worktree and emits `FAILED_CEILING_REACHED`.
- **Output Artifact:** Candidate patch branch, reproduction pass log, clean static analysis.
- **Transition Contract:** Reproduction passes (`exit 0`), blast radius intact. Advances to Stage 5.

### Stage 5: Review and Resolution (Adversarial Gating & Implementer Resolution)
- **Input:** Candidate patch branch, verified finding specification, base branch/commit.
- **Execution:**
  - **4-Gate Automated Defense Pipeline:**
    - *Gate 1 (Boundary Check):* Rejects edits to existing tests or build configs; whitelists additions inside `.agent_harness/`.
    - *Gate 2 (Harness Execution):* F2P test passes 100% under a 120-second process-tree timeout guard (`decision_engine.py run-test-cmd --timeout 120`); P2P tests pass automated delta regression gating (`decision_engine.py delta-test-gate`, $\Delta \mathcal{F}_{\text{regressions}} = \mathcal{F}_{\text{post-patch}} \setminus \mathcal{F}_{\text{baseline}} = \emptyset$, failing closed on build/collection crashes or timeouts). Executed in `:ro` container or verified via pre/post cryptographic SHA256 checksum snapshot on bare metal.
    - *Gate 3 (Static Analysis):* Zero compiler/linter errors; zero inline suppressions (`# noqa`, `@ts-ignore`).
    - *Gate 4 (Adversarial Review):* Independent Reviewer in fresh context audits diff for logic regressions, hardcoded constants, and unhandled edge cases. Emits `ReviewerReport`.
  - **Implementer Review Resolution Cycle:**
    - If `CHANGES_REQUESTED`, Implementer autonomously fixes issues or provides technical counter-proof.
    - Strictly capped at $R_{\text{max}} = 2$ rounds. If unresolved after 2 rounds, technical issues are marked `FAILED_REVIEW` and discarded.
- **Output Artifact:** Approved Patch Diff.
- **Transition Contract:** 100% gate pass + Reviewer approval. Advances to Stage 6.

### Stage 6: Commit Gating & Two-Stage Integration
- **Input:** Approved Patch Diff, clean worktree branch.
- **Execution:**
  1. Candidate branch enters the serialized single-lane rebase queue.
  2. Branch is rebased onto the target branch tip (`git rebase <TargetBranch>`).
     - If rebase conflict occurs: executes `git rebase --abort`, records `CONFLICT_ABORT`, and reschedules work unit for Implementer re-alignment.
  3. Full regression suite / synthesized smoke check re-executed on rebased tree.
  4. **Two-Stage Integration:**
     - **Tier 1 (Autonomous):** Patch is fast-forward committed autonomously onto the local integration branch (`workflow/candidate-fixes`).
     - **Tier 3 (Mandatory Human Sign-off):** Merging into `main` or pushing to remote origin pauses and prompts the user with the cumulative commit log, diff, and verification proofs (unless launched with `--autonomous-main-merge`).
  5. Worktrees are pruned using Windows-safe handle release handlers.
- **Output Artifact:** Committed repository state on integration branch.
- **Transition Contract:** Advances autonomously to the Iteration Controller for convergence evaluation.

---

## 4. Orchestrator Decision Logic

The Orchestrator governs workflow execution autonomously using mathematical formulations and algorithmic decision trees (detailed in [`decision_logic.md`](./workflow/protocols/decision_logic.md)).

### 4.1 Dynamic Pool Sizing Formulations
- **Auditor Pool Sizing:**
  $$N_{\text{min}} = \begin{cases} 2 & \text{if } F_{\text{files}} \ge 10 \\ 1 & \text{otherwise} \end{cases}$$
  $$N_{\text{auditors}} = \min\left(\max\left(N_{\text{min}}, \; D_{\text{domains}}, \; \left\lceil \frac{F_{\text{files}}}{25} \right\rceil \right), \; 4\right)$$
- **Verifier Pool Sizing:**
  $$N_{\text{verifiers}} = \min(M_{\text{candidates}}, \; 4)$$

### 4.2 "Plan vs. No-Plan" Task Complexity Metric ($T_C$)
$$T_C = 0.35 \cdot F_{\text{count}} + 0.25 \cdot S_{\text{count}} + 0.25 \cdot D_{\text{depth}} + 0.15 \cdot A_{\text{score}}$$
- **$T_C < 1.5 \implies$ Bypass Planning:** Single-file fixes, $\le 2$ localized symbols. Direct dispatch via `DirectImplementationManifest`.
- **$T_C \ge 1.5 \implies$ Enforce Planning:** Multi-file edits, cross-module dependencies. Dispatches Planner Agent for DAG.

### 4.3 Concurrency Sizing & Symbol Reservation Logic
- **AST Symbol Reservation Lock:** Reserves write locks on target symbols and read locks on immediate callers.
- **Work Unit Sizing Cap:** Strictly capped at $\le 3$ files and $\le 5$ AST symbols per unit.
- **Partitioning:** Disjoint sets run concurrently in isolated Git worktrees ($N_{\text{agents}} = \min(M_{\text{disjoint}}, 4)$); intersecting sets execute sequentially in a single lane.

### 4.4 LLM Optimization & Prompt Engineering Principles
1. **Capability-Based Conditioning:** Steer native reasoning / adaptive thinking models via runtime effort controls and native Structured Outputs where supported (reserving `<scratchpad>` / `<output>` tags as a fallback for legacy non-thinking modes), pairing native structured patch/string-replacement editing tools with the portable anchored search/replace (`editblock`) contract.
2. **Prompt Caching Layout:** Static tool schemas $\rightarrow$ System Contract $\rightarrow$ Repo AST Map (automatic prefix caching or explicit `cache_control` breakpoint where supported) $\rightarrow$ Task Spec $\rightarrow$ Dynamic Turns. Context clearing or compaction invalidates cached prefixes from the modified point onward.
3. **Multi-Cycle Loop Breaker:** Rolling-window cycle detection checking 1-cycle, 2-cycle, and 3-cycle oscillations over an 8-turn sliding history; non-retryable structured tool error payloads.

---

## 5. Iteration Model

Codebase improvement is an iterative process where resolving primary defects may reveal secondary optimizations or latent regressions. The workflow formalizes full multi-iteration execution for $X$ cycles autonomously (detailed in [`iteration_model.md`](./workflow/protocols/iteration_model.md)).

### 5.1 Multi-Iteration Configuration & State Management
- **Iteration Parameter ($X$):** Configurable at launch (default $X=3$, recommended bounds $1 \le X \le 5$). Executes completely autonomously.
- **Durable State Store (Tripartite Memory Tiering v2):** Checkpointed in `.workflow_state.json` (`state_version: "2.0.0"`) across three deterministic tiers: `semantic_memory` (AST cache manifest, symbol counts, languages), `episodic_memory` (resolved finding IDs/commits, `--ast-kind`-disambiguated Unverified Tombstones registry, exhausted findings, `cumulative_patch_hashes`, regression test matrix checksum, and SHA-256 execution digests), and `working_state` (active phase/domain, token spend, convergence metrics).
- **Automated 256 KB State Compaction:** Purges conversational memory and raw tool outputs between rounds via `<PLUGIN_ROOT>/scripts/decision_engine.py compact-state`. Whenever `.workflow_state.json` exceeds 256 KB, compaction deterministically migrates legacy v1 payloads, hashes verbose historical logs into SHA-256 digests, retains only the last 3 patch oscillation hashes, prunes resolved diffs to commit SHAs, and keeps the serialized state strictly $\le 100\text{ KB}$ while preserving 100% of active tombstones and convergence metrics.

### 5.2 Convergence Criteria & Stopping Rules
1. **True Convergence ($\Delta I = 0$):** Zero candidate findings discovered in Iteration 1 ($\implies \text{STATUS\_NO\_FINDINGS\_DISCOVERED}$) or zero confirmed findings in Iteration $N > 1$ ($\implies \text{STATUS\_CONVERGED}$).
2. **All Candidates Unverified Guard:** If all candidate findings fail reproduction, halts with `STATUS_ALL_CANDIDATES_UNVERIFIED`.
3. **Blocked Findings Guard:** If confirmed == 0 and blocked > 0, pauses and triggers Human Escalation modal.
4. **Normalized Patch Oscillation Detection:** Flip-flop edits detected across rounds:
   $$\text{SHA256}(\text{Canonicalize}(\text{Diff}_N)) == \text{SHA256}(\text{Canonicalize}(\text{Diff}_{N-2}))$$
   Halts immediately with `STATUS_OSCILLATION_DETECTED`, rolls back oscillating patch, and alerts user.
5. **Iteration Cap:** Reaches user ceiling $X \implies \text{STATUS\_MAX\_ITERATIONS\_REACHED}$.
6. **Budget Ceiling:** Exceeds token or cost ceiling $\implies \text{STATUS\_BUDGET\_EXCEEDED}$.

---

## 6. Failure, Blocker, and User-Input Handling

The workflow is architected for autonomous operation across all reversible actions (detailed in [`human_input_and_blockers.md`](./workflow/protocols/human_input_and_blockers.md)). Human interaction is strictly scoped to operations defined by the Action Reversibility Taxonomy.

### 6.1 Action Reversibility Taxonomy
| Operational Tier | Scope & Blast Radius | Approval Policy | Operations |
| :--- | :--- | :--- | :--- |
| **Tier 1: Autonomous** | Zero blast radius outside workspace; trivial rollback via Git worktree discard. | **100% Autonomous.** Execute without human interruption. | File reading, AST search, local worktrees, non-destructive test execution, local integration branch commits (`workflow/candidate-fixes`). |
| **Tier 2: Conditional Gate** | Actions consuming significant compute, installing dependencies, or modifying build files. | **Automated Validation & Non-Blocking Notification.** | Installing official package dependencies (`npm install`, `pip install`), editing `package.json` / `pom.xml`. |
| **Tier 3: Mandatory Escalation** | External side effects, destructive filesystem operations, production baseline shift. | **Hard Pause & Mandatory Human Approval.** | Merging into `main`/default branch, pushing to remote origin, deleting files outside worktree (`rm -rf`), mutating databases, transmitting API keys. |

### 6.2 State-Managed Pause-and-Resume Protocol
When subjective judgment, missing credentials, or Tier 3 actions require human intervention:
1. **Execution Interception:** Active agent pauses; complete execution snapshot (state memory, AST map, active finding ID, step index) is serialized to durable storage.
2. **Context Delivery Payload:** A structured question modal (`ask_question`) is presented to the user conforming to `HumanEscalationPayload`.
3. **Resumption:**
   - **Approved:** Orchestrator injects the user's decision into the serialized checkpoint and resumes the agent loop.
   - **Rejected / Cancelled:** Finding state transitions to `REJECTED_BY_USER`, the item is dropped from the queue, rationale is logged, and remaining tasks resume.

---

## 7. Review and Commit Safeguards

Review and commit safeguards are 100% automated up to local integration (detailed in [`safeguards_and_gates.md`](./workflow/protocols/safeguards_and_gates.md)).

### 7.1 Gate 1: Diff Path & Boundary Validation
- Enforces `--allowed-files` blast-radius containment and rejects any patch modifying existing test directories/files or build/lint/CI configurations during a bug-fix task (authorized Tier 2 build edits require explicit `--allow-build-files` paired with `--allowed-files`).
- Explicitly whitelists additions inside the reserved harness directory `.agent_harness/**` for Zero-Test Codebases.
- Enforces deterministic path and boundary integrity only; semantic inspection for trivial stubs, constant returns, or bypassed production logic is performed by the Adversarial Reviewer Agent in **Gate 4**.

### 7.2 Gate 2: External Test Runner Isolation (Dual-Environment Execution)
- **Containerized Environments:** Mounts test directories as read-only volumes (`:ro`).
- **Bare-Metal Environments:** Computes SHA256 checksums of test files before execution; re-verifies checksums post-execution via `<PLUGIN_ROOT>/scripts/decision_engine.py test-integrity --repo-dir <worktree_path> --baseline .agent_harness/test_baseline_checksums.json` (verifying file byte contents, not filesystem `mtime` timestamps).
- **120-Second Process-Tree Timeout Guard:** Executes F2P and P2P commands under `<PLUGIN_ROOT>/scripts/decision_engine.py run-test-cmd --timeout 120` / `delta-test-gate --cmd ... --timeout 120`, forcefully terminating hung child process trees on Windows (`taskkill /F /T /PID`) and POSIX (`os.killpg`) and failing closed with `TEST_TIMEOUT_EXCEEDED` (`exit 2`).
- **Verification Rule (Automated Delta Regression Gating):** 100% pass on Fail-to-Pass; Pass-to-Pass evaluated via `<PLUGIN_ROOT>/scripts/decision_engine.py delta-test-gate` ($\Delta \mathcal{F}_{\text{regressions}} = \mathcal{F}_{\text{post-patch}} \setminus \mathcal{F}_{\text{baseline}} = \emptyset \implies$ `STATUS_DELTA_REGRESSION_PASS`, `exit 0`; new regressions $\implies$ `NEW_REGRESSIONS_DETECTED`, `exit 1`; build/collection crashes or non-zero exit with `0` parsed failures $\implies$ fail-closed `TEST_HARNESS_ERROR`, `exit 2`).

### 7.3 Gate 3: Automated Static Analysis & Suppression Detection
- Linters or native compiler checks execute automatically over modified files.
- Zero-tolerance invariant: any inline suppression comments (`# noqa`, `@ts-ignore`, `# type: ignore`) cause immediate rejection.

### 7.4 Gate 4: Adversarial Reviewer Agent (Clean Context Window)
- Independent Reviewer in blank context window audits the raw unified diff semantically for logic regressions, trivial stubs, hardcoded constants, bypassed production logic, and unhandled edge cases. Emits structured `ReviewerReport`.

### 7.5 Implementer Review Resolution Protocol
- Implementer autonomously fixes issues or provides deterministic technical counter-proofs.
- Capped at $R_{\text{max}} = 2$ rounds to eliminate infinite agent debate churn.

### 7.6 Two-Stage Integration & Windows Safe Pruning
- Patches pass through the serialized single-lane rebase queue with automated conflict abort (`git rebase --abort`).
- Tier 1: Fast-forward committed autonomously to local integration branch `workflow/candidate-fixes`.
- Tier 3: Merging to `main` or remote push triggers human approval modal (unless `--autonomous-main-merge` is passed).
- Worktrees are pruned using handle-release retry logic to prevent Windows 11 file locking crashes.
