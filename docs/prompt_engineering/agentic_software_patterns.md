# State-of-the-Art Agentic Software Engineering Patterns

This document details proven architectural patterns, specialized multi-agent topologies, Agent-Computer Interfaces (ACIs), and failure mitigation strategies for autonomous software engineering pipelines.

---

## 1. Multi-Agent Topologies & Architectural Paradigms

Building autonomous coding systems requires moving beyond single monolithic agent loops. Multi-agent topologies decompose complex software engineering tasks into bounded, verifiable execution stages.

```
                  ┌─────────────────────────────────┐
                  │    Orchestrator / Dispatcher    │
                  └───────────────┬─────────────────┘
                                  │
         ┌────────────────────────┼────────────────────────┐
         ▼                        ▼                        ▼
┌──────────────────┐    ┌──────────────────┐    ┌──────────────────┐
│  Auditor Agent   │    │  Verifier Agent  │    │  Planner Agent   │
│ (Passive Search) │    │ (Fail-to-Pass)   │    │ (DAG Generation) │
└──────────────────┘    └──────────────────┘    └──────────────────┘
                                  │
                                  ▼
                        ┌──────────────────┐
                        │Implementer Agent │◄─────┐
                        │ (Scoped Patcher) │      │ Iteration
                        └─────────┬────────┘      │ Feedback
                                  ▼               │ Loop
                        ┌──────────────────┐      │
                        │  Reviewer Agent  │──────┘
                        │  (Adversarial)   │
                        └──────────────────┘
```

### 1.1 Comparative Analysis of Agent Topologies

| Topology | Mechanics & Information Flow | Strengths in Software Engineering | Critical Failure Modes |
| :--- | :--- | :--- | :--- |
| **Hierarchical Orchestrator-Worker** (e.g., OpenHands, Devin) | Central orchestrator maintains global task state, breaks tasks into sub-tasks, dispatches workers, and collects results. | High architectural control; isolates workers to narrow context windows, mitigating context rot. | Orchestrator bottleneck; single point of failure if orchestrator misjudges task dependencies. |
| **Linear Staged Pipeline** (e.g., Agentless) | Structured three-stage pipeline: Hierarchical Localization $\rightarrow$ Scoped Repair $\rightarrow$ Patch Selection & Validation. | Eliminates tool-call loops and infinite agent churn; cuts token costs by an order of magnitude; highly reproducible. | Inflexible on ambiguous bugs requiring interactive exploration across multiple distant subsystems. |
| **Supervisor-Evaluator** (e.g., LangGraph Supervisor) | Worker proposes solutions; an independent supervisor/evaluator evaluates state against deterministic tests and approval gates. | Robust quality control; prevents confirmation bias; enforces strict verification before merging. | Evaluator-worker debate loops if acceptance criteria are ambiguous or tests are flaky. |
| **Peer-to-Peer Multi-Agent Debate** (Du et al., 2024, ICML, [arXiv:2305.14325](https://arxiv.org/abs/2305.14325)) | Multiple agent instances critique each other's code analysis or diffs over fixed debate rounds to reach consensus. | Dramatically reduces hallucinations in complex algorithmic reasoning and edge-case detection. | High token consumption; risk of consensus around subtle shared misconceptions. |

---

## 2. Specialized Agent Roles in Software Evolution

Separating responsibilities across specialized agents is the single most effective way to eliminate hallucination, confirmation bias, and scope creep.

### 2.1 Auditor (Passive Scanner)
- **Role Objective:** Perform non-destructive syntactic and architectural analysis across a target codebase or feature branch to identify candidate bugs, security vulnerabilities, performance anti-patterns, and code smells.
- **Strict Invariants:**
  - **No Code Modification:** Read-only access to files and symbol trees. Forbidden from executing write operations or modifying repository state.
  - **No Speculative Planning:** Must not generate patch diffs or implementation plans.
  - **Senior Engineering Heuristics:** Evaluates high-impact, low-effort optimization candidates and architectural inconsistencies without diving into premature micro-optimizations.
- **Tool Access:** AST symbol search, file reading, grep/ripgrep, static analysis linters (read-only).

### 2.2 Verifier (Active Reproduction Tester)
- **Role Objective:** Validate whether each candidate issue identified by the Auditor is genuine, reproducible, and impactful before any planning or coding begins.
- **The Empirical Rationale for Separation:**
  Auditor models frequently hallucinate issues due to missing context or misunderstandings of runtime dynamic behavior. Forcing a separate agent to reproduce the bug in an isolated runtime collapses false-positive rates to near zero.
- **Strict Invariants:**
  - Must produce a deterministic, isolated reproduction script or fail-to-pass test.
  - If an issue cannot be triggered or demonstrated with concrete evidence (e.g., reproduction command, stack trace, failed assertion), it must be marked `UNVERIFIED` and blocked from downstream implementation.
  - Must check candidate performance improvements to verify that the bottleneck is real and that proposed changes offer genuine benefit.

### 2.3 Planner (Dynamic Dependency Graph Generator)
- **Role Objective:** Translate verified audit findings into a Directed Acyclic Graph (DAG) of discrete implementation work units.
- **Dynamic Planning Decision:**
  As demonstrated by Agentless (Xia et al., 2024, [arXiv:2407.01489](https://arxiv.org/abs/2407.01489)), simple, localized bug fixes suffer when forced through heavy planning cycles. The Planner evaluates whether planning is beneficial or should be bypassed:
  - *Bypass Planning:* Single-symbol fixes, isolated typos, self-contained unit test updates, localized bug repairs within a single function.
  - *Enforce Planning:* Multi-file refactors, cross-module API changes, schema alterations, or tasks involving intersecting dependencies.
- **Work Unit Sizing:** Formulates work units so that each unit touches a disjoint set of files or AST symbols, enabling clean parallel or serialized execution without merge conflicts.

### 2.4 Implementer (Narrowly Scoped Patcher)
- **Role Objective:** Execute the exact code modifications defined by the plan or verified audit item.
- **Strict Invariants:**
  - **Blast Radius Containment:** Restricted strictly to the files and symbols assigned to the work unit. Prohibited from performing unsolicited refactoring or "improving" adjacent code.
  - **Preservation of Existing Semantics:** Comments, docstrings, and unrelated formatting must remain intact.
  - **Test Verification:** Runs the specific reproduction test harness to confirm the fix before handing off to review.

### 2.5 Reviewer (Adversarial Inspector)
- **Role Objective:** Act as an adversarial, independent code reviewer to detect synthetic regressions, test cheating, security flaws, and logic regressions.
- **The Confirmation Bias Barrier:**
  Implementer agents exhibit strong cognitive confirmation bias: when asked to review their own code, they overlook their own logical errors and justify flawed implementations. The Reviewer must be instantiated with a **fresh context window**, receiving only the task specification, the code diff, and the test execution logs.
- **Review Protocol:**
  1. Verifies that the patch resolves the original issue.
  2. Ensures that existing functionality remains intact (Pass-to-Pass test suites).
  3. Scans for synthetic regressions (hardcoded outputs, disabled assertions, test modifications).
  4. Returns a structured verdict: `APPROVED` or `CHANGES_REQUESTED` with line-level findings.

---

## 3. Agent-Computer Interfaces (ACI) vs. Raw Shell

Research by Yang et al. (SWE-agent, NeurIPS 2024, [arXiv:2405.15793](https://arxiv.org/abs/2405.15793)) demonstrates that providing language model agents with generic terminal access (raw bash) leads to severe performance degradation.

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    Raw Shell vs. Agent-Computer Interface               │
├───────────────────────────────────┬─────────────────────────────────────┤
│             Raw Bash              │      Custom ACI (SWE-agent / Aider)  │
├───────────────────────────────────┼─────────────────────────────────────┤
│ • Infinite scrolling output       │ • Windowed viewing (100 lines)      │
│ • Silent failures (exit code 0)   │ • Explicit line numbering           │
│ • Unstructured stderr clutter     │ • Search with surrounding context   │
│ • Token window overflow risk      │ • Strict token truncation limits    │
│ • Blind file overwrites           │ • Anchored search/replace editing   │
└───────────────────────────────────┴─────────────────────────────────────┘
```

### 3.1 Why Raw Shell Interfaces Fail
1. **Unbounded Output Swamping:** Running `cat large_file.py` or `pytest` can dump 50,000 tokens into the agent's context, instantly destroying prompt caching and triggering context rot.
2. **Silent Exit Trap:** Many terminal commands fail silently or output complex exit codes that the LLM misinterprets as success.
3. **Imprecise Edits:** Shell commands like `sed` or `awk` are error-prone for LLMs; whole-file redirection (`>`) frequently truncates files or drops critical logic.

### 3.2 ACI Design Principles
SWE-agent demonstrated state-of-the-art performance on SWE-bench by replacing raw shell navigation with an optimized Agent-Computer Interface:
1. **Windowed Code Viewer:** The `view_file` command displays a fixed window (e.g., 100 lines) with explicit 1-indexed line numbers, allowing agents to scroll incrementally:
   ```
   142: def authenticate(user, token):
   143:     if not token:
   144:         return None
   ```
2. **Context-Aware Code Search:** Commands like `search_file` and `search_dir` return matching lines along with $N$ lines of surrounding context, minimizing round-trips.
3. **Anchored Replacement Tools:** Enforces exact string matching for edits, requiring the model to specify the exact target lines to replace, preventing accidental destructive overwrites.

---

## 4. Codebase Representation & Scoped Editing

To navigate enterprise-scale repositories without blowing token budgets, modern agents employ structured code indexing and efficient diff representations.

### 4.1 Aider's Edit Format Benchmarks

Empirical evaluations across open-source coding benchmarks reveal dramatic trade-offs between edit representation formats:

| Edit Format | Mechanics | Token Efficiency | Error Rate | Best Fit Models |
| :--- | :--- | :--- | :--- | :--- |
| **Whole File (`whole`)** | Model streams the complete updated file contents. | Extremely Low (wastes thousands of tokens per edit). | Low on syntax, High on dropped code. | Weaker models that struggle with diffs. |
| **Unified Diff (`diff`)** | Model generates standard `diff -u` patches with line counts (`@@ -14,6 +14,8 @@`). | High (only modified lines and context). | High on line numbering errors; models miscalculate chunk line counts. | Frontier models with specialized fine-tuning. |
| **Anchored Search/Replace (`editblock`)** | Model emits unique context blocks: `<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE`. | **Optimal Balance.** Emits only changes plus anchoring context. | **Very Low.** Exact string matching eliminates line-count hallucinations. | Frontier coding models (Claude 3.5 Sonnet, GPT-4o). |

### 4.2 Repository Indexing: Tree-Sitter & PageRank

As implemented in Aider and AutoCodeRover (ISSTA 2024, [arXiv:2404.05427](https://arxiv.org/abs/2404.05427)), agents should not ingest raw files blindly. Instead, they construct an AST-aware repository map:
1. **Tree-Sitter Parsing:** Parses all source files across 100+ programming languages into concrete syntax trees (CSTs). Extracts symbol definitions (classes, functions, methods, interfaces) and external references.
2. **Caching Layer:** Extracted symbol tags are cached locally in SQLite, using file modification timestamps (`mtime`) for zero-overhead incremental invalidation.
3. **Directed Symbol Graph & Personalized PageRank:**
   - Constructs a directed graph where nodes are source files and edges represent symbol references/calls.
   - Computes **Personalized PageRank** seeded with the files currently active in the task.
   - Selects the highest-ranked symbol signatures to assemble a compact architectural map fitted to a strict token budget (e.g., 1,024 tokens).

---

## 5. Mitigating Agent Churn & Infinite Agentic Loops (IALs)

Research by Hou et al. (arXiv:2607.01641, July 2026, *When Agents Do Not Stop: Uncovering Infinite Agentic Loops in LLM Agents*) identifies **Infinite Agentic Loops (IALs)** as a primary source of catastrophic failure in production coding agents.

### 5.1 Root Causes of Agent Churn
1. **The "Verify Again" Trap:** A tool returns an ambiguous or partial output (e.g., search returning no results, or a test failing with a confusing stack trace). The agent makes a minor, insignificant parameter variation and repeats the exact same call.
2. **Context Bloat Amnesia:** As trajectories exceed 20+ turns, the agent forgets earlier failed attempts and repeats previously attempted strategies.
3. **Stacked Retries:** Outer agent loops, SDK middleware, and tool wrappers all attempt independent retries, causing an exponential explosion of identical calls.

### 5.2 Deterministic Countermeasures & Loop Breakers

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

#### 1. Fingerprint-Based Action Hashing
The agent harness computes a cryptographic hash of the tool name and serialized parameters for every action:
$$H_t = \text{SHA256}(\text{ToolName} \mathbin{\Vert} \text{CanonicalJSON}(\text{Args}))$$
- If $H_t == H_{t-1} == H_{t-2}$, the runtime automatically intercepts execution, halts the loop, and injects a synthetic error:
  `"Execution halted: Identical tool call repeated 3 times. You must change strategy or report unverified."`

#### 2. Progress Scoring & "No-New-Information" Checks
Track the delta of the environment state ($\Delta S$) after each tool execution:
- If a tool returns identical or empty data over $N=2$ sequential turns, the agent must be forcibly transitioned to an escalation or fallback state.

#### 3. Structured Failure Signals (`retryable: false`)
Tool error payloads must never be raw unstructured text. They must return an explicit contract:
```json
{
  "status": "error",
  "error_code": "FILE_NOT_FOUND",
  "message": "File 'src/util/auth.py' does not exist.",
  "retryable": false,
  "suggested_action": "Check directory structure using list_directory"
}
```

#### 4. Hard Trajectory Ceilings
Enforce non-negotiable step limits per role:
- **Auditor:** Max 15 tool turns.
- **Verifier:** Max 10 tool turns per finding.
- **Implementer:** Max 8 edit-and-test turns per work unit.
- If the ceiling is reached, the agent must halt and produce an unverified or incomplete status report rather than continuing to consume tokens.
