# Orchestration Decision Logic, Multi-Iteration Loops, & Harness-Agnostic Execution

This document provides the mathematical formulations, decision algorithms, multi-iteration state management protocols, and decoupling specifications required to orchestrate an autonomous multi-agent software engineering workflow.

---

## 1. Orchestrator Decision Logic

The orchestrator serves as the central brain of the multi-agent system. Rather than executing a static, hardcoded workflow, it dynamically calculates whether planning is required, sizes work units, and determines agent concurrency based on code structure.

### 1.1 The "Plan vs. No-Plan" Decision Algorithm

A foundational finding of modern software engineering research (Agentless, Xia et al., 2024, [arXiv:2407.01489](https://arxiv.org/abs/2407.01489)) is that **over-planning harms performance on localized tasks**. Forcing an LLM to generate, maintain, and update verbose plans for single-file or single-function fixes introduces planning churn, increases token costs by $5\times\text{--}10\times$, and leads to speculative over-engineering. Conversely, complex multi-file architectural improvements fail without a formal dependency plan.

#### Complexity Score Formulation
The orchestrator computes a composite Task Complexity Metric ($T_C$):

$$T_C = w_f \cdot F_{\text{count}} + w_s \cdot S_{\text{count}} + w_d \cdot D_{\text{depth}} + w_a \cdot A_{\text{score}}$$

Where:
- $F_{\text{count}}$: Number of files implicated in the verified audit item.
- $S_{\text{count}}$: Number of distinct AST symbols (classes, functions, interfaces) requiring edits.
- $D_{\text{depth}}$: Maximum depth of call-graph dependencies between modified symbols and the rest of the codebase.
- $A_{\text{score}}$: Ambiguity Score ($0.0 \le A \le 1.0$), measuring whether reproduction requires multiple environmental prerequisites.
- Recommended Weights: $w_f = 0.35, w_s = 0.25, w_d = 0.25, w_a = 0.15$.

```
               Verified Audit Item Received
                           │
                           ▼
             Compute Complexity Metric (Tc)
                           │
             ┌─────────────┴─────────────┐
             ▼                           ▼
        Tc < 1.5                    Tc ≥ 1.5
    (Localized Task)           (Architectural Task)
             │                           │
             ▼                           ▼
   [BYPASS PLANNING]             [ENFORCE PLANNING]
   Direct dispatch to            Dispatch to Planner Agent:
   Implementer Agent             - Construct Task DAG
                                 - Symbol Reservation Mapping
```

#### Decision Matrix
| Condition / Threshold | Execution Path | Rationale & Evidence |
| :--- | :--- | :--- |
| **$T_C < 1.5$** (Single file, $\le 2$ localized symbols, verified reproduction command exists) | **Bypass Planning** $\rightarrow$ Direct Implementation | Direct prompt-to-patch execution (as in Agentless) achieves higher SWE-bench pass rates and lower latency by eliminating intermediate planning errors. |
| **$T_C \ge 1.5$** (Multi-file, cross-module dependencies, interface/schema changes) | **Enforce Planning** $\rightarrow$ Planner Agent DAG | Complex modifications require dependency sequencing to avoid breaking caller contracts. |

---

## 2. Dynamic Concurrency & Work Unit Sizing

When scaling multi-agent coding pipelines, parallel agents quickly collide against the **"Integration Wall"**—the point where merge conflicts, semantic regressions, and resource contention destroy any speedup from concurrency.

### 2.1 The Two Types of Concurrency Collisions
1. **Textual Merge Conflicts:** Two agents concurrently modifying the same file or overlapping line ranges.
2. **Semantic Drift Conflicts:** Two agents making changes that merge cleanly via Git, but break the build at runtime because Agent A updated a function signature while Agent B called the deprecated signature.

### 2.2 AST-Driven Symbol Reservation Protocol

To achieve safe parallel implementation, the orchestrator constructs a **Directed Acyclic Graph (DAG)** of work units and applies pessimistic resource reservations before dispatching implementers.

```
                  Verified Audit Findings
                             │
                             ▼
              AST Dependency Graph Analysis
                             │
            ┌────────────────┴────────────────┐
            ▼                                 ▼
   Disjoint Symbol Sets?             Intersecting Symbols?
            │                                 │
            ▼                                 ▼
   [PARALLEL EXECUTION]             [SERIALIZED EXECUTION]
   - Isolate in Git Worktrees       - Order by DAG dependency
   - Dispatch Workers 1..N          - Worker 1 finishes & commits
   - Merge via Rebase Queue         - Worker 2 pulls updated base
```

#### Operational Rules for Concurrency:
1. **Disjoint Workspaces (Git Worktrees):**
   Every concurrent Implementer agent operates in an isolated physical directory created via Git worktrees:
   ```powershell
   git worktree add -B feature/AUD-001 .worktrees/feature-aud-001 HEAD
   ```
2. **Symbol Reservation Lock:**
   A work unit claims exclusive write locks over its target files and direct AST callers. If Work Unit 1 and Work Unit 2 have overlapping symbol reservations, the orchestrator strictly **serializes** their execution.
3. **Single-Lane Rebase Merge Queue:**
   Concurrent agents never merge directly into the primary branch. All completed work units enter a serialized rebase queue:
   - Worktree branch is rebased onto `main`.
   - Both Fail-to-Pass (F2P) and Pass-to-Pass (P2P) test suites are executed against the rebased branch.
   - If tests pass, the commit is fast-forwarded into `main`.
   - If tests fail, the commit is rolled back and returned to the Implementer with the rebase conflict log.

---

## 3. Multi-Iteration Loop Design (`X` Iterations)

Real-world codebase improvement is iterative. A single audit-verify-implement pass rarely catches all subtle secondary defects or latent optimization opportunities. However, unbounded multi-iteration loops risk infinite churn, regression cycling, and escalating API costs.

### 3.1 State Management & Checkpointing

The orchestrator maintains a durable, append-only state store across iteration rounds:

```
Iteration N State
┌────────────────────────────────────────────────────────┐
│ - Global Repository Git Commit Hash (Snapshot)         │
│ - Verified Findings History (Resolved vs. Blocked)     │
│ - Cumulative Regression Test Matrix (All P2P Suites)   │
│ - Cumulative Token & Financial Cost Counter            │
│ - Convergence Metrics (Delta Issues, Oscillation Map)  │
└────────────────────────────────────────────────────────┘
```

#### Compaction & Anti-Context-Rot Invariant
When passing context from Iteration $N$ to Iteration $N+1$, the orchestrator **must not** forward the raw conversational history of previous agent turns. Instead, it compiles an immutable **State Delta Summary**:
- Fixed issues and their associated commit hashes.
- Current active test assertions.
- Current repository architectural map (refreshed via Tree-sitter).

### 3.2 Convergence Detection & Stopping Criteria

An iteration loop must terminate deterministically based on formal stopping criteria rather than running until an arbitrary timeout.

```
                      Start Iteration Round N
                                 │
                                 ▼
                        Audit & Verification
                                 │
                                 ▼
              Did Verifier Confirm Any New Issues?
                                 │
                 ┌───────────────┴───────────────┐
                 ▼                               ▼
               NO                               YES
                 │                               │
                 ▼                               ▼
       [STOP: Convergence]           Check Stopping Criteria:
       Delta Issues = 0              1. Iteration Limit Reached?
                                     2. Cost Ceiling Exceeded?
                                     3. Patch Oscillation Detected?
                                                 │
                                 ┌───────────────┴───────────────┐
                                 ▼                               ▼
                                YES                              NO
                                 │                               │
                                 ▼                               ▼
                       [STOP: Budget / Guard]           [Execute Pipeline]
```

#### Formal Termination Conditions:
1. **Convergence ($\Delta I = 0$):**
   The Verifier confirms zero new bugs, unexpected behaviors, or valid performance improvements during the audit round. The workflow exits with `STATUS_CONVERGED`.
2. **Patch Oscillation (Flip-Flop Trap):**
   An agent reverts a change made in a previous iteration or toggles between two alternative implementations across rounds:
   $$\text{Hash}(\text{Patch}_{N}) == \text{Hash}(\text{Patch}_{N-2})$$
   If patch oscillation is detected, the loop immediately halts and escalates to human review with an `OSCILLATION_DETECTED` warning.
3. **Hard Bounds:**
   - **Max Iterations ($X$):** Defaults to $X=3$; hard ceiling at $X=5$.
   - **Token / Financial Budget:** Hard execution cutoff (e.g., \$15.00 or 2,000,000 total tokens per run).

---

## 4. Harness-Agnostic Execution Architecture

To ensure the multi-agent workflow is decoupled from specific IDEs, proprietary wrappers, or local CLI environments, the workflow architecture must adhere to standardized, open protocols.

### 4.1 Separation of Orchestration from Execution

```
┌─────────────────────────────────────────────────────────────┐
│                 Core Workflow Logic (Brain)                 │
│   (State Machine, Decision Logic, DAG Scheduling, HITL)     │
└──────────────────────────────┬──────────────────────────────┘
                               │
            Standardized Protocols (MCP / Agent IR)
                               │
         ┌─────────────────────┼─────────────────────┐
         ▼                     ▼                     ▼
┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐
│ Headless CLI /   │  │ IDE-Integrated   │  │ Sandboxed Docker │
│ CI Runner        │  │ Runner (Cursor,  │  │ Runner           │
│ (GitHub Actions) │  │ VS Code, AGY)    │  │ (OpenHands / VM) │
└──────────────────┘  └──────────────────┘  └──────────────────┘
```

### 4.2 Standardized Interfaces

1. **Tool Invocation via Model Context Protocol (MCP):**
   All filesystem, search, testing, and git operations must be implemented as standard MCP tools. By exposing capabilities through MCP servers, the workflow can execute identically whether running locally inside Antigravity CLI, in a cloud container, or in an IDE plugin.
2. **Universal Agent Execution Contract:**
   Every specialized agent runner must accept a standardized input payload and return an immutable structured result:
   ```json
   {
     "task_id": "TASK-2026-091",
     "agent_role": "Implementer",
     "target_work_unit": {
       "finding_id": "AUD-001",
       "files": ["src/cache/lru.py"],
       "reproduction_command": "pytest tests/test_lru.py -k test_eviction"
     },
     "execution_budget": {
       "max_tool_turns": 8,
       "max_output_tokens": 4096
     }
   }
   ```
   **Standardized Output Contract:**
   ```json
   {
     "status": "COMPLETED",
     "commit_hash": "a1b2c3d4e5f",
     "unified_diff": "diff --git a/src/cache/lru.py b/src/cache/lru.py...",
     "test_execution": {
       "fail_to_pass_passed": true,
       "pass_to_pass_passed": true,
       "exit_code": 0
     },
     "tokens_consumed": 18450
   }
   ```

3. **Decoupled State Machine:**
   The workflow engine should be expressed as a pure state graph (e.g., LangGraph-compatible state dict or lightweight Python state controller), ensuring that pausing, serializing, and resuming does not depend on memory residency of any single background process.
