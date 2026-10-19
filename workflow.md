# 1. Workflow Summary

The Automated Multi-Agent Software-Improvement Workflow is a fully autonomous, research-grounded, harness-agnostic system designed to discover, verify, plan, implement, review, resolve, and commit software quality and performance improvements. Grounded in empirical software engineering research and frontier LLM agent evaluations (including SWE-bench, AutoCodeRover, Agentless, SWE-agent, and Multiagent Debate), the workflow operates end-to-end without human intervention, eliminating manual review gates in favor of rigorous, automated multi-agent verification and adversarial review. A human is engaged exclusively if an agent encounters a decision that is not purely objective, requires subjective judgment, needs additional context, or otherwise requires user input.

### Universal Scope & Codebase Adaptability
The workflow operates reliably across any arbitrary codebase regardless of architecture, programming language, framework, or tooling differences, supporting three operational execution scopes:
1. **Full Codebase Mode:** Ingests the global repository AST symbol map and scans across all modules.
2. **Feature / Section Mode:** Bounds analysis and implementation strictly to a designated directory, module, or subsystem path.
3. **Commit / Diff Review Mode:** Executes on a specific commit or range of commits (`git diff <base>..<head>`), auditing and verifying the exact delta of code changes to detect regressions, edge cases, or incomplete implementations.

### Universal Test-Infrastructure Adaptability
- **Codebases with Existing Tests:** Uses the formal SWE-bench dual-suite protocol (Fail-to-Pass reproduction + Pass-to-Pass regression suite).
- **Codebases with ZERO Existing Tests:** The absence of a pre-existing test suite does not block execution. The Verifier autonomously synthesizes self-contained execution scripts (`reproduce_issue.<ext>`) to establish deterministic Fail-to-Pass proofs, and constructs an ephemeral baseline smoke/compilation suite to guarantee non-regression.

The architecture is organized modularly into specialized role specifications and operational protocols located in [`workflow/`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/):
- **Role Specifications:** [`orchestrator.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/orchestrator.md), [`auditor.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/auditor.md), [`verifier.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/verifier.md), [`planner.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/planner.md), [`implementer.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/implementer.md), [`reviewer.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/reviewer.md).
- **Protocol Specifications:** [`decision_logic.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/decision_logic.md), [`iteration_model.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/iteration_model.md), [`safeguards_and_gates.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/safeguards_and_gates.md), [`human_input_and_blockers.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/human_input_and_blockers.md).

The workflow is launchable in a single click via a standardized entrypoint (`workflow-run` or `/improve-codebase`), decoupled from specific IDEs or platforms through Model Context Protocol (MCP) tool interfaces, universal JSON agent contracts, and a durable state machine.

### Core Lifecycle Stages
1. **Audit (Passive Discovery):** Senior-engineer AST and static-analysis scanning across the target scope (codebase, feature, or commit diff) to identify candidate bugs, behavioral inconsistencies, and lightweight performance bottlenecks without performing code edits or proposing speculative diffs.
2. **Verification (Deterministic Reproduction):** Empirical reproduction in an isolated sandbox. Uses existing test suites when present or autonomously synthesizes standalone reproduction scripts when zero tests exist. Findings are strictly classified into tri-state outcomes: `CONFIRMED` (deterministic Fail-to-Pass proof), `UNVERIFIED` (reproduction failed or unproven; dropped from implementation), or `BLOCKED` (missing environmental context or dependencies; escalated for user input).
3. **Planning, When Needed (Dynamic Complexity Routing):** Evaluates the composite Task Complexity Metric ($T_C$). Localized fixes ($T_C < 1.5$) bypass planning entirely for direct implementation (eliminating planning churn as established by Agentless). Complex cross-module refactors ($T_C \ge 1.5$) trigger a Planner Agent to construct a Directed Acyclic Graph (DAG) with AST symbol reservations.
4. **Implementation (Scoped Patching):** Concurrent or serialized Implementer agents apply anchored search/replace edits within isolated Git worktrees, strictly bounded by blast-radius limits and AST symbol locks.
5. **Review and Resolution (Adversarial Quality Gate & Implementer Resolution):** An autonomous 4-gate verification defense: path boundary check, read-only test harness execution (with synthesized test fallback), automated static analysis/suppression scanning, and an independent adversarial Reviewer Agent operating in a fresh context window. The Implementer autonomously resolves each review finding by fixing verified issues or demonstrating invalidity with test traces. No human review gate is required.
6. **Commit Gating & Integration:** Approved candidate patches enter an automated single-lane rebase merge queue, undergo full regression validation on the rebased head, and produce atomic Git commits autonomously.
7. **Iteration Model:** Supports executing the complete lifecycle for $X$ repeated iterations autonomously, using durable state checkpointing, state delta compaction to prevent context rot, and deterministic termination gates ($\Delta I = 0$, patch oscillation detection, budget ceilings).

---

# 2. Agent Roles

Every agent role is defined with explicit operational boundaries, tool access constraints, context window policies, and strict invariants grounded in empirical literature. All inter-agent interactions, reviews, resolutions, and commits execute autonomously.

```
                  ┌──────────────────────────────────────────────┐
                  │          Primary Orchestrator Agent          │
                  │   - Environment & Scope Profiler             │
                  │   - Autonomous Global State Management       │
                  │   - Dynamic Sizing, Concurrency & Tc Gating  │
                  └───────────────────────┬──────────────────────┘
                                          │
                   ┌──────────────────────┴──────────────────────┐
                   ▼                                             ▼
        [Single Subsystem]                             [Multi-Subsystem Task]
                   │                                             │
                   │                                             ▼
                   │                              ┌──────────────────────────────┐
                   │                              │     Sub-Orchestrator(s)      │
                   │                              │  (Domain Partition Managers) │
                   │                              └──────────────┬───────────────┘
                   │                                             │
                   └──────────────────────┬──────────────────────┘
                                          │
       ┌──────────────────┬───────────────┴──┬──────────────────┬─────────────────┐
       ▼                  ▼                  ▼                  ▼                 ▼
┌──────────────┐   ┌──────────────┐   ┌──────────────┐   ┌──────────────┐  ┌──────────────┐
│Auditor Agent │   │Verifier Agent│   │Planner Agent │   │ Implementer  │  │Reviewer Agent│
│(Passive AST  │   │(Dual-Suite or│   │  (Task DAG   │   │  (Worktree   │  │ (Adversarial │
│ & Diff Scan) │   │ Synth Proof) │   │ Construction)│   │   Patcher)   │  │Fresh Context)│
└──────────────┘   └──────────────┘   └──────────────┘   └──────────────┘  └──────────────┘
```

### 2.1 Primary Orchestrator Agent ([`orchestrator.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/orchestrator.md))
- **Objective:** Coordinate end-to-end autonomous execution, profile codebase tools and scope, maintain durable workflow state, calculate task complexity, manage concurrency locks and the automated rebase merge queue, commit approved patches, and evaluate iteration convergence.
- **Universal Adaptation:** Detects project language, build system, compilers, linters, and test availability (flags `TEST_FRAMEWORK_ABSENT` when tests do not exist). Configures target scope: Full Codebase, Feature Path, or Commit Range (`git diff A..B`).
- **Strict Invariants:**
  - Operates autonomously through all stages without requiring human review approvals or commit gates.
  - Pauses execution to query the user only when an agent encounters a subjective decision, missing business context, or unresolvable blocker.
  - Never directly authors code patches or edits production source files; delegates to specialized agents.
  - Enforces hard loop limits ($X$ iterations) and token budget ceilings.

### 2.2 Sub-Orchestrator Agent(s) (Dynamic Spawning)
- **Objective:** Partition and oversee autonomous execution across distinct architectural subsystems (e.g., Frontend UI, Backend API, Database Migrations) when a task spans multiple decoupled domains or involves $\ge 6$ verified findings.
- **Tools:** Domain-scoped agent dispatching, local worktree management, progress tracking.
- **Strict Invariants:** Confined strictly to its assigned subsystem directory and symbol boundary; reports structured JSON progress rollups back to the Primary Orchestrator.

### 2.3 Auditor Agent ([`auditor.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/auditor.md))
- **Objective:** Perform non-destructive syntactic, architectural, and static analysis across the scoped target to identify candidate bugs, behavioral inconsistencies, and lightweight performance optimization opportunities.
- **Scope Adaptability:** In Full Codebase Mode, scans global AST symbol maps; in Feature Mode, restricts analysis to subsystem paths; in Commit / Diff Review Mode, inspects the exact unified diff (`git diff base..head`), auditing for bugs, regressions, or broken contracts introduced by the commits.
- **Strict Invariants:** Zero write permission; forbidden from authoring code diffs or implementation plans; hard ceiling of 15 tool turns per audit pass.

### 2.4 Verifier Agent ([`verifier.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/verifier.md))
- **Objective:** Deterministically validate whether each candidate issue from the Auditor is genuine, reproducible, and impactful prior to any planning or coding.
- **Test Infrastructure Adaptability:**
  - *When tests exist:* Executes targeted reproduction test and evaluates pre-existing test suite baseline.
  - *When ZERO tests exist:* Autonomously authors a standalone reproduction script (`reproduce_issue.<ext>`) returning exit code `1` on unpatched code and `0` when resolved; constructs an ephemeral baseline smoke/compilation check.
- **Strict Invariants:** Output strictly categorized into `CONFIRMED`, `UNVERIFIED`, or `BLOCKED`; workspace clean rollback before/after runs; hard ceiling of 10 tool turns per finding.

### 2.5 Planner Agent ([`planner.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/planner.md))
- **Objective:** Decompose verified audit findings into a Directed Acyclic Graph (DAG) of discrete, isolated work units with explicit AST symbol reservations.
- **Strict Invariants:** Only invoked when Task Complexity $T_C \ge 1.5$ (localized repairs bypass planning); generates work units bounded to mutually disjoint file and symbol sets; forbidden from planning items marked `UNVERIFIED` or `BLOCKED`.

### 2.6 Implementer Agent(s) ([`implementer.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/implementer.md))
- **Objective:** Apply targeted code modifications to resolve assigned verified findings or plan work units, and autonomously resolve all review findings from the Reviewer Agent.
- **Strict Invariants:** Blast radius containment (strictly restricted to assigned files and AST symbols); preserves existing comments, docstrings, formatting, and public APIs; emits anchored search/replace blocks; operates exclusively inside an isolated Git worktree; hard ceiling of 8 edit-and-test turns per work unit.

### 2.7 Reviewer Agent ([`reviewer.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/reviewer.md))
- **Objective:** Act as an autonomous, adversarial quality gate to detect logic regressions, synthetic bugs, test tampering, hardcoded constants, and static analysis violations without requiring human review.
- **Diff / Commit Review:** When executing in Commit Review Mode, audits the changes against base commits to ensure new logic does not break surrounding callers.
- **Strict Invariants:** Blank context window (zero exposure to Implementer's trajectory); prohibited from modifying code; returns structured line-level findings with a binary verdict: `APPROVED` or `CHANGES_REQUESTED`.

---

# 3. End-to-End Flow

The lifecycle executes autonomously through six sequential stages across any arbitrary codebase or commit scope without human review gates.

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│                             AUTONOMOUS END-TO-END WORKFLOW STAGES                                │
├──────────────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                                  │
│   ┌──────────────┐      ┌──────────────┐      ┌──────────────┐      ┌──────────────┐             │
│   │   Stage 1:   │ ───► │   Stage 2:   │ ───► │   Stage 3:   │ ───► │   Stage 4:   │ ──┐          │
│   │Audit & Scope │      │ Verification │      │   Planning   │      │Implementation│   │          │
│   └──────────────┘      └──────────────┘      └──────────────┘      └──────────────┘   │          │
│                                                       ▲                                │          │
│                                                       │ Tc < 1.5 Bypass                │          │
│                                                       └────────────────┐               │          │
│                                                                        │               │          │
│   ┌──────────────┐      ┌──────────────┐                               │               ▼          │
│   │   Stage 6:   │ ◄─── │   Stage 5:   │ ◄─────────────────────────────┴──────────────────┘          │
│   │Commit & Merge│      │Review & Resol│                                                          │
│   └──────┬───────┘      └──────────────┘                                                          │
│          │                                                                                        │
│          └──────────────► Next Iteration (Round N+1) or Terminate (Convergence / Cap)             │
│                                                                                                  │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘
```

### Stage 1: Discovery & Audit (Passive & Scope-Aware)
- **Input:** Target codebase, feature directory, or commit range (`git diff A..B`).
- **Execution:**
  1. The Orchestrator profiles the environment (language, build tools, linters, test presence).
  2. In Full/Feature Mode, the Orchestrator constructs an AST repository map (Tree-sitter PageRank). In Commit Review Mode, the scope is centered on modified AST symbols and direct callers.
  3. The Auditor scans candidate files/diffs using windowed inspection and static linters.
  4. Candidate findings are cataloged into bugs, behavioral inconsistencies, unhandled edge cases, and lightweight performance bottlenecks.
- **Output Artifact:** `RawAuditReport` (JSON Schema) containing candidate IDs, target files, suspected symbols, symptom descriptions, and commit context.
- **Transition Contract:** Non-prescriptive entries only (no diffs). Validated for schema compliance. Transitions immediately to Stage 2.

### Stage 2: Deterministic Verification (Active Reproduction)
- **Input:** `RawAuditReport`, sandboxed execution environment.
- **Execution:**
  1. For each candidate finding, the Verifier Agent initializes an isolated sandbox.
  2. **Test Adaptation:**
     - *If tests exist:* Verifier generates a targeted test or reproduction script utilizing project runners.
     - *If ZERO tests exist:* Verifier authors an autonomous standalone execution harness (`reproduce_issue.<ext>`) asserting failure pre-patch, and records a baseline compilation/smoke check.
  3. The script is executed on unpatched code:
     - Deterministic failure with expected symptom $\implies$ marked `CONFIRMED`.
     - Fails to trigger or non-deterministic $\implies$ marked `UNVERIFIED` and dropped.
     - Missing external dependencies, credentials, or proprietary runtime $\implies$ marked `BLOCKED`.
  4. Mandatory clean git rollback is performed.
- **Output Artifact:** `VerifiedAuditReport` (`confirmed_items`, `unverified_items`, `blocked_items`).
- **Transition Contract:** Only `CONFIRMED` items advance. If empty, transitions directly to Iteration Convergence.

### Stage 3: Planning, When Needed (Dynamic Complexity Routing)
- **Input:** `VerifiedAuditReport` (`confirmed_items`).
- **Execution:**
  1. Orchestrator calculates Task Complexity Metric ($T_C$):
     - **If $T_C < 1.5$ (Localized):** Bypasses planning entirely. Emits direct `ImplementationManifest` to Stage 4.
     - **If $T_C \ge 1.5$ (Architectural):** Dispatches Planner Agent to construct an acyclic DAG with AST symbol reservation locks.
- **Output Artifact:** `ImplementationPlanDAG` or `DirectImplementationManifest`.
- **Transition Contract:** DAG acyclic; all symbols locked. Advances to Stage 4.

### Stage 4: Implementation (Scoped Patching)
- **Input:** Implementation DAG or Manifest, target codebase.
- **Execution:**
  1. Orchestrator evaluates symbol locks: disjoint sets run in parallel across isolated Git worktrees; overlapping sets run sequentially.
  2. Implementer applies targeted anchored search/replace blocks.
  3. Implementer executes the designated F2P reproduction command locally to confirm fix.
  4. Implementer verifies syntax/linter clean status.
- **Output Artifact:** Candidate patch branch, reproduction pass log, clean static analysis.
- **Transition Contract:** F2P passes (`exit 0`), blast radius intact. Advances to Stage 5.

### Stage 5: Review and Resolution (Adversarial Gating & Implementer Resolution)
- **Input:** Candidate patch branch, verified finding specification, base branch/commit.
- **Execution:**
  - **Step 5A: Multi-Gate Automated Review Pipeline**
    - *Gate 1 (Boundary Check):* Rejects unauthorized edits to existing tests, build configs, or dependency files.
    - *Gate 2 (Harness Execution):* F2P test and P2P regression suite (or synthesized baseline smoke check if zero tests exist) run in an isolated read-only (`:ro`) container. Both must achieve 100% pass rate.
    - *Gate 3 (Static Analysis):* Automated scan for syntax errors, typecheck failures, and inline suppression comments (`# noqa`, `@ts-ignore`).
    - *Gate 4 (Adversarial Review):* Independent Reviewer in fresh context audits diff for logic regressions, hardcoded constants, and unhandled edge cases (auditing against base commits in Commit Review Mode).
  - **Step 5B: Implementer Review Resolution Cycle**
    - The Implementer autonomously resolves every finding: updating code and re-verifying, or providing a deterministic technical counter-proof.
    - Loop completes autonomously without human review gates.
- **Output Artifact:** Verified and Approved Patch Diff.
- **Transition Contract:** 100% gate pass + Reviewer approval. Advances to Stage 6.

### Stage 6: Commit Gating & Integration
- **Input:** Approved Patch Diff, clean worktree branch.
- **Execution:**
  1. Candidate branch enters the serialized single-lane rebase queue.
  2. Branch is rebased onto the target branch tip (`git rebase main` or target feature branch).
  3. Full regression suite / synthesized smoke check re-executed on the rebased tree.
  4. Upon clean pass, the Orchestrator fast-forward commits the changes autonomously. In Commit Review Mode, creates fixup or review commits as specified.
  5. Worktrees and temporary feature branches are pruned cleanly.
- **Output Artifact:** Committed repository state with clean Git tree.
- **Transition Contract:** Advances autonomously to the Iteration Controller for convergence evaluation.

---

# 4. Orchestrator Decision Logic

The Orchestrator governs workflow adaptability autonomously using mathematical formulations, algorithmic decision trees, and LLM optimization principles (detailed in [`decision_logic.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/decision_logic.md)).

### 4.1 Environment & Scope Profiling Formulation
At initialization, the Orchestrator executes dynamic profiling:
1. **Scope Classification:**
   $$\text{Scope} \in \{\text{FULL\_CODEBASE}, \text{FEATURE\_PATH}(\text{path}), \text{COMMIT\_RANGE}(\text{base}, \text{head})\}$$
   - Adjusts Auditor file traversal and Reviewer diff boundaries accordingly.
2. **Test Infrastructure Classification:**
   - Probes repository for standard testing tools (`pytest`, `jest`, `cargo test`, `dotnet test`, `go test`, `mvn test`).
   - If present: Sets `TEST_MODE = EXISTING_SUITE`.
   - If absent: Sets `TEST_MODE = SYNTHESIZED_HARNESS`, instructing Verifier to author self-contained scripts and baseline smoke checks.

### 4.2 "Plan vs. No-Plan" Task Complexity Metric ($T_C$)
To prevent the planning churn documented in Agentless while maintaining rigor on complex refactors, the Orchestrator calculates $T_C$:

$$T_C = w_f \cdot F_{\text{count}} + w_s \cdot S_{\text{count}} + w_d \cdot D_{\text{depth}} + w_a \cdot A_{\text{score}}$$

- In Commit Review Mode, $F_{\text{count}}$ and $S_{\text{count}}$ are computed over modified files and modified AST symbols in the commit diff.
- **Threshold Rules:**
  - $T_C < 1.5 \implies$ **Bypass Planning** $\rightarrow$ Direct dispatch to Implementer.
  - $T_C \ge 1.5 \implies$ **Enforce Planning** $\rightarrow$ Planner Agent constructs DAG.

### 4.3 Concurrency Sizing & Symbol Reservation Logic
- **AST Symbol Reservation Lock:** Reserves write locks on target symbols and read locks on immediate callers.
- **Partitioning:** Disjoint sets run concurrently in isolated Git worktrees ($N_{\text{agents}} = \min(M_{\text{disjoint}}, 4)$); intersecting sets execute sequentially in a single lane.
- **Sub-Orchestrator Spawning:** Spawned if verified findings span $\ge 2$ decoupled domains or total findings $M \ge 6$.

### 4.4 LLM Optimization & Prompt Engineering Principles
1. **Model Tier Routing:** Frontier reasoning models (o1/o3, DeepSeek-R1) with zero-shot constraint directives for Verifier/Planner; frontier coding models (Claude 3.5/3.7 Sonnet) with XML delimiters and anchored search/replace for Implementer/Reviewer.
2. **Prompt Caching Layout:** Static tool schemas $\rightarrow$ System Contract $\rightarrow$ Repo AST Map (breakpoint) $\rightarrow$ Task Spec $\rightarrow$ Dynamic Turns.
3. **Anti-Context-Rot Compaction:** Trajectories exceeding 15 turns are compacted into an immutable state delta.
4. **Infinite Agentic Loop Breakers:** Action hashing $H_t = \text{SHA256}(\text{Tool} \mathbin{\Vert} \text{Args})$ halts on duplicate count $\ge 2$; non-retryable structured tool error payloads.

---

# 5. Iteration Model

Codebase improvement is an iterative process where resolving primary defects may reveal secondary optimizations or latent regressions. The workflow formalizes full multi-iteration execution for $X$ cycles autonomously (detailed in [`iteration_model.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/iteration_model.md)).

```
Iteration N
┌────────────────────────────────────────────────────────────────────────┐
│ State Snapshot: Commit Hash, Verified Items Registry, P2P Test Matrix  │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ Execute Full Lifecycle: Audit ──► Verify ──► Plan ──► Impl ──► Review  │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ Convergence Evaluation:                                                │
│ 1. Any confirmed issues? (ΔI == 0 ──► CONVERGED)                       │
│ 2. Patch oscillation detected? (Hash(Patch_N) == Hash(Patch_N-2))      │
│ 3. Iteration count >= X or cost ceiling exceeded?                      │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                    ┌───────────────┴───────────────┐
                    ▼                               ▼
               [TERMINATE]                     [CONTINUE]
        Emit Final Audit Report        Compact State Delta to N+1
```

### 5.1 Multi-Iteration Configuration & State Management
- **Iteration Parameter ($X$):** Configurable by the user at launch (default $X=3$, recommended bounds $1 \le X \le 5$). Executes completely autonomously.
- **Durable State Store:** Checkpointed in SQLite/JSON across iterations, tracking active Git commit hashes, resolved findings registry, regression test matrix (including synthesized harnesses from earlier rounds), token consumption, and patch hashes.
- **State Delta Compaction:** Purges conversational memory and raw tool outputs between rounds. Passes forward strictly: re-indexed AST map, resolved finding IDs/commits, and active regression test assertions.

### 5.2 Convergence Criteria & Stopping Rules
1. **True Convergence ($\Delta I = 0$):** Zero candidate findings confirmed in Stage 2. Workflow exits cleanly with `STATUS_CONVERGED`.
2. **Patch Oscillation Detection:** Flip-flop edits detected ($\text{Hash}(\text{Patch}_N) == \text{Hash}(\text{Patch}_{N-2})$). Halts with `STATUS_OSCILLATION_DETECTED`, rolls back oscillating patch, and alerts user.
3. **Iteration Cap:** Reaches user-specified ceiling $X$. Exits with `STATUS_MAX_ITERATIONS_REACHED`.
4. **Budget Ceiling:** Exceeds token or financial cost ceiling. Halts with `STATUS_BUDGET_EXCEEDED`.

---

# 6. Failure, Blocker, and User-Input Handling

The workflow is architected for autonomous operation without human review checkpoints (detailed in [`human_input_and_blockers.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/human_input_and_blockers.md)). Human interaction is strictly scoped to handling situations where automated resolution is impossible due to subjective ambiguity, missing external context, or explicit requests for user direction.

### 6.1 Tri-State Verification Outcomes
Every finding evaluated during Stage 2 is strictly classified into one of three deterministic states:
- **`CONFIRMED`:** Deterministic reproduction proof established (via existing test suite or synthesized standalone script). Advances autonomously to planning/implementation.
- **`UNVERIFIED`:** Reproduction fails to trigger the issue, symptoms are non-deterministic, or proposed performance gains cannot be measured. The item is permanently dropped from implementation without human intervention, and documented in the final report.
- **`BLOCKED`:** Reproduction cannot execute due to missing external dependencies, inaccessible private networks, missing API credentials, or unresolvable environment constraints. Execution on this specific item pauses to query the user for the missing context.

### 6.2 Strict Human-Input Gating Criteria
A human is engaged **only** under these explicit conditions:
1. **Non-Objective Decisions / Subjective Judgment:** When code improvement encounters multiple conflicting architectural styles, user-facing behavior changes, or product tradeoffs where no objective, testable standard defines correctness.
2. **Missing Required Context:** When crucial specifications, configuration values, external API keys, or business logic invariants are absent from the codebase and documentation. Agents must not guess or speculate; they pause and ask the user for clarification.
3. **Explicit User-Input Requests:** When the user explicitly requests confirmation for specific out-of-scope actions.

### 6.3 Autonomous vs. Escalated Operational Boundary

| Operational Category | Workflow Action | Protocol |
| :--- | :--- | :--- |
| **Objective Code Improvements** | Bug fixing, performance tuning, refactoring within confirmed findings across any codebase or commit scope. | **100% Autonomous.** Dispatched, verified, implemented, reviewed, and committed without human interruption. |
| **Zero-Test Codebase Adaptation** | Synthesizing reproduction scripts, baseline smoke checks, and compiling without existing suites. | **100% Autonomous.** Managed dynamically by Verifier; no human blocker or setup required. |
| **Workspace & Git Operations** | Reading files, editing code in worktrees, compiling, running test suites, rebasing, committing to local branch. | **100% Autonomous.** Governed by automated gates; no human review or approval gates required. |
| **Subjective / Ambiguous Logic** | Tradeoffs between alternative user-facing behaviors or unstated domain requirements. | **Pause & Query User.** Interactive structured modal (`ask_question`). Execution pauses until user inputs preference. |
| **Missing Environment Context** | Missing credentials, private packages, or inaccessible external databases. | **Pause & Query User.** Escalates specific missing resource to user, receives input, and resumes. |

### 6.4 State-Managed Pause-and-Resume Protocol
When subjective judgment or missing context requires user intervention:
1. **Execution Interception:** Active agent pauses; complete execution snapshot (state memory, AST map, active finding ID, step index) is serialized to durable storage (SQLite/JSON).
2. **Context Delivery Payload:** A structured question modal (`ask_question`) is presented to the user with the exact decision point, context, and actionable options.
3. **Resumption:** Upon user input, Orchestrator injects the user's decision into the serialized checkpoint and resumes the agent loop without losing prior progress.

---

# 7. Review and Commit Safeguards

Review and commit safeguards are 100% automated (detailed in [`safeguards_and_gates.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/safeguards_and_gates.md)). Manual human review gates are eliminated in favor of an adversarial multi-agent defense pipeline that deterministically prevents test cheating, reward hacking, synthetic regressions, and merge conflicts across any codebase or commit set.

```
                           Candidate Patch Diff
                                     │
                                     ▼
        ┌─────────────────────────────────────────────────────────┐
        │ Gate 1: Diff AST & Path Boundary Validation             │
        │ - Rejects unauthorized test file or config edits        │
        └────────────────────────────┬────────────────────────────┘
                                     │ PASS
                                     ▼
        ┌─────────────────────────────────────────────────────────┐
        │ Gate 2: External Test Runner Execution (:ro Sandbox)    │
        │ - Existing Suite: F2P == 100% PASS ∧ P2P == 100% PASS   │
        │ - Zero Tests: Synthesized F2P == PASS ∧ Smoke == PASS   │
        └────────────────────────────┬────────────────────────────┘
                                     │ PASS
                                     ▼
        ┌─────────────────────────────────────────────────────────┐
        │ Gate 3: Automated Static Analysis & Suppression Scan    │
        │ - Linters & compiler checks clean                       │
        │ - Zero inline suppressions (# noqa, @ts-ignore)         │
        └────────────────────────────┬────────────────────────────┘
                                     │ PASS
                                     ▼
        ┌─────────────────────────────────────────────────────────┐
        │ Gate 4: Adversarial Reviewer Agent                      │
        │ - Blank context window (diff + issue spec + test logs)  │
        │ - Audits for logic bugs, hardcoded constants, security  │
        └────────────────────────────┬────────────────────────────┘
                                     │ PASS
                                     ▼
        ┌─────────────────────────────────────────────────────────┐
        │ Implementer Review Resolution Protocol                  │
        │ - All findings fixed & verified, or proven invalid      │
        └────────────────────────────┬────────────────────────────┘
                                     │ PASS
                                     ▼
        ┌─────────────────────────────────────────────────────────┐
        │ Single-Lane Rebase Merge Queue                          │
        │ - Rebase on target branch + rerun full regression/smoke │
        └────────────────────────────┬────────────────────────────┘
                                     │ PASS
                                     ▼
                      Autonomous Atomic Git Commit
```

### 7.1 Gate 1: Diff AST & Path Boundary Validation
- Programmatic diff analyzer inspects modified paths before test execution.
- **Strict Boundary Rule:** If a patch modifies files matching test directories (`tests/**`, `*_test.py`, `*.spec.ts`) or build configurations (`package.json`, `pyproject.toml`, `Makefile`, `conftest.py`) during a bug-fix task, the patch is **immediately rejected** unless the task explicitly authorized test updates.
- **AST Literal Check:** Verifies that production functions are not replaced with trivial stubs, constant returns, or bypassed logic.

### 7.2 Gate 2: External Test Runner Isolation (Read-Only Mount & Zero-Test Adaptation)
- **Codebases with Existing Tests:** Test execution runs in an isolated container where repository test directories are mounted as **read-only volumes** (`:ro`), preventing test tampering. Dual-suite verification enforces 100% pass on Fail-to-Pass and 100% pass on existing Pass-to-Pass suites.
- **Codebases with ZERO Tests:** The isolated container executes the Verifier's synthesized standalone reproduction script (`reproduce_issue.<ext>`) and the baseline compilation/smoke check. Both must succeed with exit code `0`.

### 7.3 Gate 3: Automated Static Analysis & Suppression Comment Scanning
- Linters (Ruff, ESLint, Semgrep, language-specific typecheckers) or native compiler syntax checks execute automatically over modified files.
- **Zero-Tolerance Suppression Invariant:** If the diff introduces any inline linter or type suppression annotations (e.g., `# noqa`, `# type: ignore`, `// @ts-ignore`, `/* eslint-disable */`), the patch is **automatically rejected**. Fixes must resolve root causes rather than silencing analyzers.

### 7.4 Gate 4: Adversarial Reviewer Agent (Clean Context Window)
- An independent Reviewer Agent is instantiated with a **completely blank context window**, containing strictly:
  1. The verified finding description and acceptance criteria.
  2. The unified git diff (`git diff`).
  3. The static analysis report and test execution logs.
- In **Commit / Diff Review Mode**, the Reviewer specifically audits the changes against base commits, verifying that no regressions or incomplete logic were introduced.
- Audits for logic regressions, hardcoded constants, security vulnerabilities, and unhandled edge cases.

### 7.5 Implementer Review Resolution Protocol
- If the Reviewer issues a `CHANGES_REQUESTED` verdict with line-level findings:
  1. The Implementer Agent receives the structured findings report.
  2. For each finding, the Implementer must autonomously resolve it by either:
     - **Verify and Fix:** Update the code in the worktree, re-run F2P and regression tests (or synthesized checks), and submit an updated patch back through Gates 1–4.
     - **Demonstrate Invalidity:** Provide a concrete, reproducible test assertion or formal call-stack trace demonstrating that the Reviewer's concern does not apply.
  3. No human review is needed; resolution is handled entirely by the agent loop through testable verification.

### 7.6 Automated Commit Gating & Rebase Integration
- Once all four gates are satisfied and review findings are resolved, the patch is submitted to the automated single-lane rebase merge queue:
  1. The feature worktree branch is rebased onto the tip of the primary branch (`git rebase main` or target feature branch).
  2. The full regression suite or synthesized smoke check is executed on the rebased head to guarantee that concurrent merges did not introduce semantic drift.
  3. Upon verification, the rebased branch is fast-forward merged into the target branch autonomously.
  4. An atomic Git commit is recorded automatically, formatted with finding IDs, verified benchmarks, and reviewer signatures. In Commit Review Mode, fixup/amend commits or review patches are produced as configured. No human sign-off is required.
  5. Worktrees and temporary feature branches are pruned cleanly.
