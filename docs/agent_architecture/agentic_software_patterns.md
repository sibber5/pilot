# Modern Agentic Software Engineering Patterns & Agent Harness Architectures

This document details proven architectural patterns, specialized multi-agent topologies, Agent-Computer Interfaces (ACIs), and failure mitigation strategies for autonomous software engineering pipelines, grounded in empirical harness research (*Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents*, Claude Code, Codex CLI, Google Antigravity CLI, OpenHands, BOAD, SWE-agent, Agentless, and AutoCodeRover).

---

## 1. The Harness Paradigm: "Agent = Model + Harness"

Extensive empirical evaluations of autonomous coding agents (*Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents — A Source-Code Study of Eleven Systems*, Barbaste et al., [arXiv:2609.00006](https://arxiv.org/abs/2609.00006)) demonstrate that early generic multi-agent frameworks (LangChain, AutoGen, CrewAI) failed in real-world software engineering due to excessive abstraction layers, unconstrained message passing, and non-deterministic state drift. 

In contrast, modern agent harnesses co-design model capabilities with tightly integrated runtime environments:
1. **Model:** Generates hypotheses, reasoning tokens, and structured tool calls.
2. **Harness:** Enforces permission boundaries, deterministic file search, isolated Git worktrees, AST indexing, compiler execution, and verification gates.

### 1.1 Multi-Agent Organizational Hierarchy vs. Lifecycle Execution Pipeline

Modern systems decouple the **organizational management hierarchy** (who allocates budget and assigns partitions) from the **staged execution lifecycle** (how a defect transitions from discovery to verified merge):

#### Organizational Management Hierarchy (BOAD Architecture):
```
                    ┌──────────────────────────────────────────────┐
                    │       Strategic Tier: Lead Orchestrator      │
                    │   - Global AST Index & Rebase Merge Queue    │
                    │   - Budget Allocation & Dynamic Concurrency  │
                    └───────────────────────┬──────────────────────┘
                                            │ Task Ledger Dispatch
                                            ▼
                    ┌──────────────────────────────────────────────┐
                    │      Tactical Tier: Sub-Orchestrator         │
                    │   - Domain Scope & Symbol Reservation Locks  │
                    │   - Local Worktree Lifecycle Management      │
                    └───────────────────────┬──────────────────────┘
                                            │ Single-Unit Ephemeral Fork
                                            ▼
                    ┌──────────────────────────────────────────────┐
                    │    Operational Tier: Leaf Worker Subagents   │
                    │   - Implementer (Isolated Git Worktree)      │
                    │   - Adversarial Reviewer (Blank Context)     │
                    └──────────────────────────────────────────────┘
```

#### Staged Execution Lifecycle Pipeline:
```
                  ┌─────────────────────────────────────────┐
                  │        Orchestrator / Dispatcher        │
                  └────────────────────┬────────────────────┘
                                       │ Target Scope
                                       ▼
                  ┌─────────────────────────────────────────┐
                  │         Parallel Auditor Pool           │
                  │   [Auditor 1]   [Auditor 2]  ...        │
                  └────────────────────┬────────────────────┘
                                       │ Individual Reports
                                       ▼
                  ┌─────────────────────────────────────────┐
                  │        Auditor Synthesizer Agent        │
                  │      (Deduplication & Triage)           │
                  └────────────────────┬────────────────────┘
                                       │ Canonical Findings
                                       ▼
                  ┌─────────────────────────────────────────┐
                  │          Verifier Agent Pool            │
                  │    (Empirical F2P Reproduction)         │
                  └────────────────────┬────────────────────┘
                                       │ Verified Findings
                                       ▼
                  ┌─────────────────────────────────────────┐
                  │     Dynamic Complexity Gate (Tc)        │
                  │  Tc >= 1.5: Planner (DAG Generation)    │
                  │  Tc <  1.5: Direct Dispatch Manifest    │
                  └────────────────────┬────────────────────┘
                                       │ Work Units
                                       ▼
                        ┌─────────────────────────┐
                        │    Implementer Pool     │◄─────┐
                        │ (Git Worktree Isolated) │      │
                        └────────────┬────────────┘      │ Review
                                     │ Unified Diff      │ Feedback
                                     ▼                   │ Loop
                        ┌─────────────────────────┐      │ (Max R=2)
                        │     Reviewer Agent      │──────┘
                        │ (Blank-Context Gate)    │
                        └────────────┬────────────┘
                                     │ Approved
                                     ▼
                        ┌─────────────────────────┐
                        │  Two-Stage Integration  │
                        │ & Iteration Convergence │
                        └─────────────────────────┘
```

### 1.2 Comparative Analysis of Agent Topologies

| Topology | Mechanics & Information Flow | Strengths in Software Engineering | Critical Failure Modes |
| :--- | :--- | :--- | :--- |
| **Hierarchical Multi-Agent Harness** (e.g., BOAD, Current Workflow) | Lead orchestrator delegates domain partitions to Tactical Sub-Orchestrators; workers execute in ephemeral worktrees. | Isolates context windows; prevents quadratic message bloat ($O(N^2)$); enforces empirical progress ledgers. | Requires disciplined state serialization contracts between tiers. |
| **Linear Staged Pipeline** (e.g., Agentless, Xia et al., 2024, [arXiv:2407.01489](https://arxiv.org/abs/2407.01489)) | Fixed three-stage pipeline: Hierarchical Localization $\rightarrow$ Scoped Repair $\rightarrow$ Patch Selection & Validation. | Eliminates tool-call loops and infinite agent churn; low token cost; highly reproducible. | Inflexible on ambiguous bugs requiring interactive exploration across multiple distant subsystems. |
| **Supervisor-Evaluator Gate** (e.g., Opera Critic, Mei et al., 2026, [arXiv:2609.33987](https://arxiv.org/abs/2609.33987)) | Worker proposes solutions; independent adversarial reviewer in a blank context window audits diff against test oracles. | Robust quality control; eliminates confirmation bias; strictly verifies non-regression before integration. | Evaluator-worker debate loops if acceptance criteria are ambiguous or tests are flaky (mitigated via $R_{\text{max}} = 2$). |
| **Unconstrained Peer-to-Peer Debate** (Du et al., 2024, ICML, [arXiv:2305.14325](https://arxiv.org/abs/2305.14325)) | Multiple agent instances critique each other over open chat channels to reach consensus. | Discovers alternative architectural hypotheses. | **High failure in production:** Quadratic token burn; sycophantic consensus around shared subtle bugs; cyclic argumentation. |

---

## 2. Specialized Agent Roles in Software Evolution

Separating responsibilities across specialized agents is the single most effective way to eliminate hallucination, confirmation bias, and scope creep.

### 2.1 Auditor (Passive Scanner)
- **Role Objective:** Perform non-destructive syntactic and architectural analysis across a target codebase or feature branch to identify candidate bugs, security vulnerabilities, performance anti-patterns, and code smells.
- **Strict Invariants:**
  - **No Code Modification:** Read-only access to files and symbol trees. Forbidden from executing write operations or modifying repository state.
  - **No Speculative Planning:** Must not generate patch diffs or implementation plans.
  - **Senior Engineering Heuristics:** Evaluates high-impact, low-effort optimization candidates and architectural inconsistencies without diving into premature micro-optimizations.
- **Tool Access:** AST symbol search (`decision_engine.py ast-query`), file reading, `ripgrep`, static analysis linters (read-only). Max 15 tool turns ceiling.

### 2.2 Auditor Synthesizer (Fan-In Reduction Engine)
- **Role Objective:** Act as the consolidation and deduplication engine of the Audit phase. Ingests individual audit streams from parallel auditors, correlates candidate findings by file path and AST symbol intersection, merges overlapping issues, resolves cross-auditor contradictions, filters known false-positive tombstones, and compiles a canonical `RawAuditReport`.
- **Strict Invariants:**
  - **Exclusively Passive Synthesis:** No code modifications, patch generation, or speculative implementation authoring.
  - **Zero Loss of Unique Findings:** Preserves all distinct, non-overlapping candidate defects across reporting auditors.
  - **Structured JSON Schema Enforcement:** Outputs strictly valid Draft-07 JSON matching the `RawAuditReport` schema within `<output>` tags.

### 2.3 Verifier (Active Reproduction Tester)
- **Role Objective:** Validate whether each candidate issue identified by the Auditor is genuine, reproducible, and impactful before any planning or coding begins.
- **The Empirical Rationale for Separation:**
  Auditor models frequently hallucinate issues due to missing runtime context or dynamic evaluation behavior. Forcing a separate agent to reproduce the bug in an isolated runtime collapses false-positive rates to near zero.
- **Strict Invariants:**
  - Must produce a deterministic, isolated reproduction script or Fail-to-Pass (F2P) test (`.agent_harness/reproduce_<id>.<ext>`).
  - Must execute a micro-mutation sensitivity check to ensure the test is non-vacuous and sensitive to the bug.
  - If an issue cannot be triggered or demonstrated with concrete evidence (reproduction command, stack trace, failed assertion), it must be marked `UNVERIFIED` and blocked from downstream implementation.
  - Must evaluate candidate performance improvements to verify that the bottleneck is reproducible under benchmarking and that proposed optimizations yield measurable speedups or memory reductions. Max 10 tool turns per finding.

### 2.4 Planner (Dynamic Dependency Graph Generator)
- **Role Objective:** Translate verified audit findings into a Directed Acyclic Graph (DAG) of discrete implementation work units.
- **Dynamic Planning Decision ($T_C$ Metric):**
  As demonstrated by Agentless (Xia et al., 2024, [arXiv:2407.01489](https://arxiv.org/abs/2407.01489)), simple, localized bug fixes suffer when forced through heavy planning cycles. The Planner evaluates whether planning is beneficial or should be bypassed:
  - *Bypass Planning ($T_C < 1.5$):* Single-symbol fixes, isolated typos, self-contained unit test updates, localized bug fixes within a single function. Direct dispatch via `DirectImplementationManifest`.
  - *Enforce Planning ($T_C \ge 1.5$):* Multi-file refactors, cross-module API changes, schema alterations, or tasks involving intersecting dependencies.
- **Work Unit Sizing Cap:** Strictly bounded to $\le 3$ files and $\le 5$ symbols per work unit, formulating units so that each touches a disjoint set of files or AST symbols to enable clean parallel execution.

### 2.5 Implementer (Narrowly Scoped Patcher)
- **Role Objective:** Execute the exact code modifications defined by the plan or verified audit item.
- **Strict Invariants:**
  - **Blast Radius Containment:** Restricted strictly to the files and symbols assigned to the work unit ($\le 3$ files). Prohibited from performing unsolicited refactoring or "improving" adjacent code.
  - **Preservation of Existing Semantics:** Comments, docstrings, and unrelated formatting must remain intact.
  - **Test Verification:** Runs the specific reproduction test harness locally within the isolated Git worktree to confirm the fix before handing off to review. Max 8 edit-and-test turns per unit.

### 2.6 Reviewer (Adversarial Inspector)
- **Role Objective:** Act as an adversarial, independent code reviewer to detect synthetic regressions, test cheating, security flaws, and logic regressions.
- **The Confirmation Bias Barrier:**
  Implementer agents exhibit strong cognitive confirmation bias: when asked to review their own code, they overlook their own logical errors and justify flawed implementations. The Reviewer must be instantiated with a **fresh context window**, receiving only the task specification, the code diff, and the test execution logs.
- **Review Protocol (Opera Framework, [arXiv:2609.33987](https://arxiv.org/abs/2609.33987)):**
  1. Verifies that the patch resolves the original issue without regressions.
  2. Ensures that existing functionality remains intact across Pass-to-Pass (P2P) test suites.
  3. Scans for synthetic regressions (hardcoded outputs, disabled assertions, test tampering).
  4. Enforces anti-verbosity guidelines (targeted safeguard): evaluates solutions based on efficacy and blast radius rather than superficial verbosity.
  5. Returns a structured verdict: `APPROVED` or `CHANGES_REQUESTED` with line-level findings and executable reproduction hypotheses.

---

## 3. Agent-Computer Interfaces (ACI) vs. Raw Shell

Research by Yang et al. (SWE-agent, NeurIPS 2024, [arXiv:2405.15793](https://arxiv.org/abs/2405.15793)) and coding agent harness analyses (Claude Code, Codex CLI, Aider) demonstrate that providing language model agents with generic terminal access (raw bash) leads to severe failure modes.

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    Raw Shell vs. Modern Agent ACI                       │
├───────────────────────────────────┬─────────────────────────────────────┤
│             Raw Bash              │      Custom Harness ACI             │
├───────────────────────────────────┼─────────────────────────────────────┤
│ • Infinite scrolling output       │ • Windowed viewing (100 lines)      │
│ • Silent failures (exit code 0)   │ • Explicit 1-indexed line numbers   │
│ • Unstructured stderr clutter     │ • Contextual search (`ripgrep`)     │
│ • Token window overflow risk      │ • Strict token truncation limits    │
│ • Blind file overwrites           │ • Anchored search/replace editing   │
└───────────────────────────────────┴─────────────────────────────────────┘
```

### 3.1 Why Raw Shell Interfaces Fail
1. **Unbounded Output Swamping:** Running `cat large_file.py` or verbose test runs dumps tens of thousands of tokens into the agent's context, destroying prompt caching and triggering context rot.
2. **Silent Exit Trap:** Many terminal commands fail silently or output complex exit codes that the LLM misinterprets as success.
3. **Imprecise Edits:** Shell commands like `sed` or `awk` are error-prone for LLMs; whole-file redirection (`>`) frequently truncates files or drops critical logic.

### 3.2 Agent-Computer Interface (ACI) Principles
SWE-agent demonstrated state-of-the-art performance by replacing raw shell navigation with an optimized Agent-Computer Interface:
1. **Windowed Code Viewer:** Displays a fixed window (e.g., 100 lines) with explicit 1-indexed line numbers, allowing agents to scroll and inspect code incrementally:
   ```python
   142: def authenticate(user, token):
   143:     if not token:
   144:         return None
   ```
2. **Context-Aware Code Search:** Dedicated search primitives (e.g., `search_file`, `search_dir`, or `ripgrep`) return matching lines along with $N$ lines of surrounding context, minimizing round-trips.
3. **Anchored Search/Replace Blocks:** Enforces exact string matching for edits, requiring the model to specify the exact target lines to replace (`<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE`), preventing accidental destructive overwrites.

---

## 4. Codebase Representation & Scoped Editing

To navigate enterprise-scale repositories without blowing token budgets, modern agents employ structured code indexing and efficient diff representations.

### 4.1 Edit Representation Benchmarks

| Edit Format | Mechanics | Token Efficiency | Error Rate | Best Fit Models |
| :--- | :--- | :--- | :--- | :--- |
| **Whole File (`whole`)** | Model streams the complete updated file contents. | Extremely Low (wastes thousands of tokens per edit). | Low on syntax, High on dropped code. | Weaker models that struggle with diffs. |
| **Unified Diff (`diff`)** | Model generates standard `diff -u` patches with line counts (`@@ -14,6 +14,8 @@`). | High (only modified lines and context). | High on line numbering errors; models miscalculate chunk line counts. | Frontier models with specialized fine-tuning. |
| **Anchored Search/Replace (`editblock`)** | Model emits unique context blocks: `<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE`. | **Optimal Balance.** Emits only changes plus anchoring context. | **Very Low.** Exact string matching eliminates line-count hallucinations. | **Frontier coding models across modern harnesses.** |

### 4.2 Multi-Language AST Pre-Indexing & Graph Localization
As demonstrated by AutoCodeRover (Zhang et al., ISSTA 2024, [arXiv:2404.05427](https://arxiv.org/abs/2404.05427)) and modern coding agents, agents should not ingest raw files blindly. Modern harnesses pre-index codebases deterministically via Tree-sitter or compiled native binaries:
1. **Tree-Sitter Grammar Parsing:** Parses all source files across 10 major languages (Python, C#, Java, Go, C, C++, TypeScript, JavaScript, Rust, Kotlin) into concrete syntax trees (CSTs) and symbol graphs.
2. **Incremental Mtime Caching:** Extracted symbol tags and dependency edges are cached locally using file modification timestamps (`mtime`) for zero-overhead incremental invalidation.
3. **Personalized PageRank & Centrality Scoring:**
   - Constructs a directed graph where nodes represent source files/symbols and edges represent references/calls.
   - Computes **Personalized PageRank** seeded with task-relevant files or architectural hub importance via degree centrality.
4. **Token-Budget Packing:** Formats compact markdown subgraphs (`<partition_ast_subgraph>`) fitted strictly within budget (e.g., 1,024 tokens) and placed at the static prefix breakpoint (`cache_control: ephemeral`) for a 90% KV-cache read discount.

---

## 5. Mitigating Agent Churn & Infinite Agentic Loops (IALs)

Research by Hou et al. (arXiv:2607.01641, July 2026, *When Agents Do Not Stop: Uncovering Infinite Agentic Loops in LLM Agents*) identifies **Infinite Agentic Loops (IALs)** as a primary source of catastrophic failure in autonomous coding agents.

```
Tool Call Request
       │
       ▼
┌──────────────────────────────────────┐
│  Action Hash & Parameter History     │
└──────────────────┬───────────────────┘
                   │
       ┌───────────┴───────────┐
       ▼                       ▼
[Unique Action]         [Duplicate Hash]
       │                       │
       ▼                       ├─ Count < 2: Issue Warning
[Execute Tool]                 │
                               └─ Count ≥ 2: Force Exit / Escalate
```

### 5.1 Root Causes of Agent Churn
1. **The "Verify Again" Trap:** A tool returns an ambiguous or partial output (e.g., search returning no results, or a test failing with a confusing stack trace). The agent makes a minor, insignificant parameter variation and repeats the exact same call.
2. **Context Bloat Amnesia:** As trajectories exceed 20+ turns, the agent forgets earlier failed attempts and repeats previously attempted strategies.
3. **Stacked Retries:** Outer agent loops, SDK middleware, and tool wrappers all attempt independent retries, causing an exponential explosion of identical calls.

### 5.2 Deterministic Countermeasures & Loop Breakers

#### 1. Multi-Cycle Rolling Loop Detection (1, 2, and 3-cycle Action Hashing)
The agent harness computes a cryptographic hash of the tool name and serialized parameters for every action:
$$H_t = \text{SHA256}(\text{ToolName} \mathbin{\Vert} \text{CanonicalJSON}(\text{Args}))$$
The runtime monitors an 8-turn sliding history of action hashes. If $H_t$ repeats in a 1-cycle ($A \rightarrow A$), 2-cycle ($A \rightarrow B \rightarrow A \rightarrow B$), or 3-cycle pattern, the loop is intercepted, execution halts, and a synthetic intervention is injected:
`"Execution halted: Duplicate action sequence detected. You must change strategy or report unverified."`

#### 2. Progress Scoring & "No-New-Information" Checks
Track the delta of the environment state ($\Delta S$) after each tool execution:
- If a tool returns identical or empty data over $N=2$ sequential turns, the agent must be forcibly transitioned to an escalation or fallback state rather than repeating similar queries.

#### 3. Structured Failure Signals (`retryable: false`)
Tool error payloads must never be raw unstructured text. They must return an explicit machine-readable contract:
```json
{
  "status": "error",
  "error_code": "FILE_NOT_FOUND",
  "message": "File 'src/util/auth.py' does not exist.",
  "retryable": false,
  "suggested_action": "Check directory structure using list_directory"
}
```
This forces the agent to alter its execution strategy rather than blindly retrying identical parameters.

#### 4. Hard Trajectory Ceilings
Enforce non-negotiable step limits per role:
- **Auditor:** Max 15 tool turns ceiling.
- **Verifier:** Max 10 tool turns per finding.
- **Implementer:** Max 8 edit-and-test turns per work unit.
- If the ceiling is reached, the agent must halt and produce an unverified or incomplete status report rather than continuing to consume tokens.
