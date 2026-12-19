# Orchestration Decision Logic, Multi-Iteration Loops, & Agent Harness Execution

This document provides the mathematical formulations, decision algorithms, multi-iteration state management protocols, and decoupling specifications required to orchestrate an autonomous multi-agent software engineering workflow across modern agent harnesses (Google Antigravity CLI, Claude Code, Codex CLI, OpenHands, and Cursor).

---

## 1. Orchestrator Decision Logic

The orchestrator serves as the strategic brain of the multi-agent system. Rather than executing a static, hardcoded workflow, it dynamically calculates whether planning is required, sizes work units, and determines agent concurrency based on code structure and token budgets.

### 1.1 The "Plan vs. No-Plan" Decision Algorithm

A foundational principle of agent engineering—articulated in Anthropic's [*Building Effective Agents*](https://www.anthropic.com/engineering/building-effective-agents) and echoed in OpenAI's [*Harness Engineering*](https://openai.com/index/harness-engineering/) (Feb 2026)—is to **start simple and escalate to planning or multi-agent complexity only when the task justifies it**. Forcing an LLM to generate, maintain, and update verbose plans for single-file or single-function fixes introduces planning churn, unnecessary latency and token overhead, and speculative over-engineering. Conversely, complex multi-file architectural improvements benefit from explicit planning—entering a **read-only planning mode** that separates exploration and dependency mapping from execution when scope or dependencies are non-trivial (see [Anthropic's *Building Effective Agents*](https://www.anthropic.com/engineering/building-effective-agents), [Claude Code Best Practices](https://code.claude.com/docs/en/best-practices), and [OpenAI's *Harness Engineering*](https://openai.com/index/harness-engineering/) as general best-practice references).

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
| **$T_C < 1.5$** (Single file, $\le 2$ localized symbols, verified reproduction command exists) | **Bypass Planning** $\rightarrow$ Direct Implementation | Eliminates intermediate planning churn, latency, and token overhead when executing directly against a verified reproduction command (consistent with Anthropic's start-simple guidance). |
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
   Every concurrent Implementer agent operates in an isolated physical directory created via Git worktrees following the repository branch contract (`workflow/feature/<unit_id>` in `AGENTS.md`):
   ```powershell
   git worktree add -B workflow/feature/AUD-001 .worktrees/feature-aud-001 HEAD
   ```
   This aligns with native Git worktree isolation and harness-enforced per-subagent turn ceilings across CLI, IDE, and CI harnesses—running each parallel session or subagent inside its own disposable worktree with bounded step counts (see general usage guidelines in Anthropic's [Best Practices](https://code.claude.com/docs/en/best-practices) and [Sub-Agents](https://code.claude.com/docs/en/sub-agents), and OpenAI's [Git Worktrees](https://learn.chatgpt.com/docs/environments/git-worktrees) guide).
2. **Symbol Reservation Lock:**
   A work unit claims exclusive write locks over its target files and direct AST callers. If Work Unit 1 and Work Unit 2 have overlapping symbol reservations, the orchestrator strictly **serializes** their execution.
3. **Single-Lane Rebase Merge Queue:**
   Concurrent agents never merge directly into the primary branch. All completed work units enter a serialized rebase queue:
   - Worktree branch is rebased onto `<TargetBranch>` (or local integration branch `workflow/candidate-fixes`).
   - Both Fail-to-Pass (F2P) and Pass-to-Pass (P2P) test suites are executed against the rebased branch.
   - If tests pass, the commit is fast-forwarded into the local integration branch (`workflow/candidate-fixes`). Merging into `main` or pushing to remote origin is enforced as a Tier 3 action requiring explicit human sign-off via modal.
   - If tests fail, the commit is rolled back and returned to the Implementer with the rebase conflict log.

---

## 3. Multi-Iteration Loop Design (`X` Iterations)

Real-world codebase improvement is iterative. A single audit-verify-implement pass rarely catches all subtle secondary defects or latent optimization opportunities. However, unbounded multi-iteration loops risk infinite churn, regression cycling, and escalating API costs.

### 3.1 State Management & Checkpointing (Deterministic File-Based Memory)

The orchestrator maintains a durable, append-only state store across iteration rounds in `.workflow_state.json`:

```
Iteration N State
┌────────────────────────────────────────────────────────┐
│ - Global Repository Git Commit Hash (Snapshot)         │
│ - Verified Findings History (Resolved vs. Blocked)     │
│ - Cumulative Regression Test Matrix (All P2P Suites)   │
│ - Cumulative Token & Financial Cost Counter            │
│ - Convergence Metrics (Delta Issues, Oscillation Map)  │
│ - Unverified Tombstones (<suppressed_candidates>)      │
└────────────────────────────────────────────────────────┘
```

#### Compaction & Anti-Context-Rot Invariant
When passing context from Iteration $N$ to Iteration $N+1$, the orchestrator **must not** forward the raw conversational history of previous agent turns. Instead, it compiles an immutable **State Delta Summary**:
- Fixed issues and their associated commit hashes.
- Current active test assertions.
- Current repository architectural map (refreshed via Tree-sitter).
- Active Unverified Tombstones to prevent "Verify Again" loops.

To prevent degradation across long-running loops, this workflow distinguishes between **cross-iteration clean context resets** and **intra-turn / mid-session compaction**:
- **Clean Context Resets (Cross-Iteration):** As documented in Anthropic's [*Effective Context Engineering for AI Agents*](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents), [*Effective Harnesses for Long-Running Agents*](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents), and [*Harness Design for Long-Running Apps*](https://www.anthropic.com/engineering/harness-design-long-running-apps), long-lived sessions develop **Context Anxiety**—models degrade or rush toward premature completion as the window fills. Across iteration boundaries, prefer a **clean context reset**—starting a fresh session seeded strictly with structured, durable file artifacts (`.workflow_state.json`, progress logs, and Git history) rather than relying on lossy compaction alone.
- **Server-Side Context Clearing & Compaction (Intra-Iteration):** Inside a single active iteration where discarding working state would interrupt execution, combine file checkpoints with harness- or API-provided **server-side context clearing and compaction**:
  - **Context clearing:** Automatically drop stale tool outputs and prune old reasoning/thinking blocks once they are no longer needed for active decisions (see Anthropic's [Context Editing](https://platform.claude.com/docs/en/build-with-claude/context-editing) and [Best Practices](https://code.claude.com/docs/en/best-practices) as general reference).
  - **Threshold-triggered compaction:** Summarize or compress earlier conversation history automatically when context usage crosses a configured threshold, preserving task continuity without replaying raw transcripts (see OpenAI's [Compaction](https://developers.openai.com/api/docs/guides/compaction) guide as general reference).
- **Entropy Management / Garbage-Collection Passes:** Following OpenAI's [*Harness Engineering*](https://openai.com/index/harness-engineering/) (Feb 2026), iterative agent runs gradually introduce architectural drift, stale wrappers, and doc/code divergence. Schedule periodic entropy-management / garbage-collection agents to scan for invariant violations, dead code, or pattern drift and emit small, targeted refactoring units—paired with custom linters, structural tests, and CI sensors whose `stderr` provides actionable remediation messages directly to the agent.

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
   - **Token / Financial Budget:** Hard execution cutoff.

---

## 4. Harness Architecture & Runtime Decoupling

To ensure the multi-agent workflow is decoupled from specific IDEs, proprietary wrappers, or local CLI environments, the workflow architecture adheres to standardized, open protocols.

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
│ (GitHub Actions) │  │ AGY, Claude Code)│  │ (OpenHands / VM) │
└──────────────────┘  └──────────────────┘  └──────────────────┘
```

In line with modern production agent architectures—see Anthropic's [*Harness Design for Long-Running Apps*](https://www.anthropic.com/engineering/harness-design-long-running-apps) and [*Effective Harnesses for Long-Running Agents*](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents) alongside OpenAI's [Sandbox Agents](https://developers.openai.com/api/docs/guides/sandbox-agents) guide as general references—the runtime cleanly decouples three planes:
- **Session:** Durable workflow state, event logs, and checkpoints (`.workflow_state.json`, Git commits, progress artifacts).
- **Harness:** The execution loop, prompt/skill loader, hook enforcement, tool routing, and context-editing/compaction policy.
- **Sandbox:** An ephemeral, isolated filesystem/process boundary (local Git worktree, Docker container, or remote VM) where edits, builds, and tests run.

Decoupling these planes lets a sandbox be discarded and recreated on failure or context reset without corrupting session state, and lets the same workflow graph execute across headless CI, IDE runners, or cloud sandboxes.

### 4.2 Standardized Interfaces

1. **Tool Invocation via Model Context Protocol (MCP) & Efficient Tool Access:**
   All filesystem, search, testing, and git operations are implemented as standard MCP tools aligned with the stable MCP specification ([`2026-07-28`](https://modelcontextprotocol.io/specification/2026-07-28)), which defines a stateless request/response protocol (removing legacy session initialization handshakes), direct server discovery, Streamable HTTP transport (introduced `2025-03-26`), and structured tool outputs (introduced `2025-06-18`). By exposing capabilities through stateless MCP servers, the workflow executes identically across Google Antigravity CLI, Claude Code, Codex CLI, or cloud CI containers without sticky session state.
   To keep large tool catalogs and intermediate payloads from bloating the context window, adopt the patterns from Anthropic's [*Code Execution with MCP*](https://www.anthropic.com/engineering/code-execution-with-mcp):
   - **Tool Search Tool:** Discover and load only the tool schemas relevant to the current step instead of injecting every MCP schema up front.
   - **Programmatic Tool Calling:** Execute composed scripts inside the sandbox to invoke tools, filter, and aggregate large outputs before returning a concise summary to the model context.
2. **Lean File Contracts (`AGENTS.md`) & Deterministic Enforcement:**
   Modern harnesses rely on concise, version-controlled markdown entrypoints rather than runtime vector databases or monolithic prompt dumps (see OpenAI's [*Harness Engineering*](https://openai.com/index/harness-engineering/) and [Codex CLI `AGENTS.md`](https://learn.chatgpt.com/docs/agent-configuration/agents-md), plus Anthropic's [Memory](https://code.claude.com/docs/en/memory) and [Hooks](https://code.claude.com/docs/en/hooks) guides as general best-practice references):
   - **Lean ~100-line root instruction map:** Keep `AGENTS.md` as a concise table of contents pointing to deeper documentation—**not** a 1,000-line encyclopedia—so core context remains focused and maintainable.
   - **Hierarchical inheritance & gitignored local overrides:** Resolve instructions hierarchically from global/user scope $\rightarrow$ repository root $\rightarrow$ nested subdirectories, keeping machine- or user-specific overrides in gitignored local instruction files rather than committing them to the shared contract.
   - **Bounded persistent session/auto-memory:** Keep automated cross-session memory concise and explicitly bounded so stale or oversized notes cannot crowd out active task context.
   - **Deterministic Enforcement (Fail-Closed Lifecycle Hooks, Linters, Structural Tests):** Markdown contracts guide behavior but do not enforce security or invariants on their own. Hard rules—permissions, blast-radius guards, protected paths, and architectural invariants—must be enforced deterministically via fail-closed lifecycle hooks, sandboxes, tool policies, and custom linters / structural tests / CI sensors returning actionable `stderr`.
3. **Progressive-Disclosure Agent Skills (`SKILL.md`):**
   Reusable procedural workflows are packaged using portable, progressive-disclosure `SKILL.md` modules (see Anthropic's [Skills](https://code.claude.com/docs/en/skills) and OpenAI's [Build Skills](https://learn.chatgpt.com/docs/build-skills) guides as general best-practice references). Progressive disclosure keeps only lightweight skill metadata in baseline context and loads full instructions and bundled scripts on demand when a skill is activated.
4. **Decoupled State Machine:**
   The workflow engine is expressed as a pure state graph (`.workflow_state.json`), ensuring that pausing, serializing, and resuming does not depend on memory residency of any single background process.
