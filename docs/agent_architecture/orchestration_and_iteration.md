# Orchestration Decision Logic, Multi-Iteration Loops, & Agent Harness Execution

This document provides the mathematical formulations, decision algorithms, multi-iteration state management protocols, and decoupling specifications required to orchestrate an autonomous multi-agent software engineering workflow across modern agent harnesses (Google Antigravity, Anthropic Claude Code, OpenAI Codex, and OpenCode).

---

## 1. Orchestrator Decision Logic

The orchestrator serves as the strategic brain of the multi-agent system. Rather than executing a static, hardcoded workflow, it dynamically calculates whether planning is required, sizes work units, and determines agent concurrency based on code structure and token budgets.

### 1.1 The "Plan vs. No-Plan" Decision Algorithm

A core principle of agent engineering—articulated in Anthropic's [*Building Effective Agents*](https://www.anthropic.com/research/building-effective-agents) and echoed in OpenAI's [*Harness Engineering*](https://openai.com/index/harness-engineering/) (Feb 2026)—is to **start simple and escalate to planning or multi-agent complexity only when the task justifies it**. Forcing an LLM to generate, maintain, and update verbose plans for single-file or single-function fixes introduces planning churn, unnecessary latency and token overhead, and speculative over-engineering. Conversely, complex multi-file architectural improvements benefit from explicit planning—entering a **read-only planning mode** that separates exploration and dependency mapping from execution when scope or dependencies are non-trivial (see [Anthropic's *Building Effective Agents*](https://www.anthropic.com/research/building-effective-agents), [Claude Code Best Practices](https://code.claude.com/docs/en/best-practices), and [OpenAI's *Harness Engineering*](https://openai.com/index/harness-engineering/) as general best-practice references).

#### Complexity Score Formulation
The orchestrator computes a composite Task Complexity Metric ($T_C$):

$$T_C = w_f \cdot F_{\text{count}} + w_s \cdot S_{\text{count}} + w_d \cdot D_{\text{depth}} + w_a \cdot A_{\text{score}}$$

Where:
- $F_{\text{count}}$: Number of files implicated in the verified audit item.
- $S_{\text{count}}$: Number of distinct AST symbols (classes, functions, interfaces) requiring edits.
- $D_{\text{depth}}$: Maximum depth of call-graph dependencies between modified symbols and the rest of the codebase.
- $A_{\text{score}}$: Coupling / Ambiguity Score ($0.0 \le A \le 1.0$), measuring interface/cross-cutting coupling (`0.0` isolated, `0.5` shared helper/interface, `1.0` cross-cutting API/schema/env) and environmental prerequisites.
- Recommended Weights: $w_f = 0.35, w_s = 0.25, w_d = 0.25, w_a = 0.15$.

> **Pilot v2 implementation note:** The $T_C$ metric is reference architecture; Pilot v2 uses [`SKILL.md`](../../skills/audit-and-fix/SKILL.md)'s direct 1-unit synthesis rule (`1–3` files, `1–5` symbols) for single findings and `pilot_gate.py partition-units` for multi-finding or oversized scopes.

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
   Direct dispatch to            Coordinator DAG Phase (pilot_gate.py):
   Implementer Agent             - Construct Task DAG
                                 - Symbol Reservation Mapping
```

#### Decision Matrix
| Condition / Threshold | Execution Path | Rationale & Evidence |
| :--- | :--- | :--- |
| **$T_C < 1.5$** (Single file, $\le 2$ localized symbols, verified reproduction command exists) | **Bypass Planning** $\rightarrow$ Direct Implementation | Eliminates intermediate planning churn, latency, and token overhead when executing directly against a verified reproduction command (consistent with Anthropic's start-simple guidance). |
| **$T_C \ge 1.5$** (Multi-file, cross-module dependencies, interface/schema changes) | **Enforce Planning** $\rightarrow$ Coordinator DAG (`pilot_gate.py partition-units`) | Complex modifications require dependency sequencing to avoid breaking caller contracts. |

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
   Every concurrent Implementer agent operates in an isolated physical directory created via Git worktrees following the repository branch contract (`workflow/feature/<unit_id>` in [`../../skills/audit-and-fix/SKILL.md`](../../skills/audit-and-fix/SKILL.md)):
   ```powershell
   git worktree add -B workflow/feature/AUD-001 .worktrees/feature-AUD-001 workflow/candidate-fixes
   ```
   This aligns with native Git worktree isolation—running each parallel session or subagent inside its own disposable working-tree checkout—paired with harness-enforced execution bounds such as per-subagent turn ceilings or concurrency limits where supported (see general usage guidelines in Anthropic's [Best Practices](https://code.claude.com/docs/en/best-practices) and [Sub-Agents](https://code.claude.com/docs/en/sub-agents), and OpenAI's [Git Worktrees](https://learn.chatgpt.com/docs/environments/git-worktrees) guide).
2. **Symbol Reservation Lock & Explicit `depends_on` Edges:**
   A work unit claims exclusive write locks over its target files and direct AST callers, and may declare explicit `"depends_on"` edges for ordered multi-file sub-unit splits. `pilot_gate.py partition-units` topologically orders dependent units and strictly **serializes** units with overlapping locks into sequential disjoint stages.
3. **Per-Stage Single-Lane Rebase Merge Queue:**
   Concurrent agents never merge directly into the primary branch. At the end of **each disjoint stage** (before the next serialized stage creates its worktrees), approved work units enter a serialized rebase queue via `pilot_gate.py integrate-unit`:
   - Worktree branch is rebased onto `<TargetBranch>` (or local integration branch `workflow/candidate-fixes`).
   - Both Fail-to-Pass (F2P) and Pass-to-Pass (P2P) test suites are executed against the rebased branch.
   - If tests pass, the commit is fast-forwarded into the local integration branch (`workflow/candidate-fixes`). Merging into `main` or pushing to remote origin is enforced as a Tier 3 action requiring explicit human sign-off via modal.
   - If rebase or tests fail, the commit is rolled back and returned to the Implementer with the failure log (rebase conflict or test output).

---

## 3. Multi-Iteration Loop Design (`X` Iterations)

Real-world codebase improvement is iterative. A single audit-verify-implement pass rarely catches all subtle secondary defects or latent optimization opportunities. However, unbounded multi-iteration loops risk infinite churn, regression cycling, and escalating API costs.

### 3.1 State Management & Checkpointing (Deterministic File-Based Memory)

The orchestrator maintains a durable, append-only state store across iteration rounds in `.workflow_state.json` (conceptual reference model below; see [`skills/audit-and-fix/references/schemas.md`](../../skills/audit-and-fix/references/schemas.md) for Pilot v2's exact `.workflow_state.json` v2.0.0 schema):

```
Iteration N State (Conceptual / Reference Model)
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
- Current repository architectural map (refreshed via Tree-sitter in reference architectures; native search/LSP in Pilot v2).
- Active Unverified Tombstones to prevent "Verify Again" loops.

To prevent degradation across long-running loops, this workflow distinguishes between **cross-iteration clean context resets** and **intra-turn / mid-session compaction**:
- **Clean Context Resets (Cross-Iteration):** As documented in Anthropic's [*Effective Context Engineering for AI Agents*](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents), [*Effective Harnesses for Long-Running Agents*](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents), and [*Harness Design for Long-Running Apps*](https://www.anthropic.com/research/harness-design-long-running-apps), long-running sessions can degrade as context grows, and some models exhibit **Context Anxiety**—rushing toward premature completion as the window fills. Although newer frontier models largely mitigate context anxiety natively (making mandatory mid-task resets unnecessary when running those models with compaction; see [*Scaling Managed Agents*](https://www.anthropic.com/research/managed-agents)), across hard iteration boundaries this workflow still prefers a **clean context reset**—starting a fresh session seeded strictly with structured, durable file artifacts (`.workflow_state.json`, progress logs, and Git history) for deterministic, model-agnostic handoffs.
- **Server-Side Context Clearing & Compaction (Intra-Iteration):** Inside a single active iteration where discarding working state would interrupt execution, combine file checkpoints with harness- or API-provided **server-side context clearing and compaction**:
  - **Context clearing:** Automatically drop stale tool outputs and prune old reasoning/thinking blocks once they are no longer needed for active decisions (see Anthropic's [Context Editing](https://platform.claude.com/docs/en/build-with-claude/context-editing) and [Best Practices](https://code.claude.com/docs/en/best-practices) as general reference).
  - **Server-side compaction (threshold-triggered or on-demand):** Condense earlier conversation history automatically when context usage crosses a configured threshold or on explicit demand—via concise summary blocks (see Anthropic's [Compaction](https://platform.claude.com/docs/en/build-with-claude/compaction) guide) or opaque, encrypted compaction state items (see OpenAI's [Compaction](https://developers.openai.com/api/docs/guides/compaction) guide)—preserving task continuity without replaying raw transcripts.
  - **Prompt-cache prefix trade-off:** Both context clearing and compaction mutate earlier history and **invalidate the prompt cache prefix from the modified point onward**, incurring cache-write costs on the next turn (unlike append-only history). Batch clears and compactions above a meaningful token threshold so saved input tokens outweigh re-caching overhead, and keep cache-affecting prefix fields (tools, instructions, schemas, and reasoning/verbosity settings—unless a provider explicitly supports non-invalidating mid-conversation updates) stable across turns.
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
   An agent repeats a recent iteration diff across the last 3 iterations (`REPEAT_CYCLE`) or reverts a prior iteration's change (`A → B → A`, detected via canonicalized inverse-diff hashing as `REVERT_CYCLE` in `pilot_gate.py diff-hash`):
   $$\text{Hash}(\text{Patch}_{N}) \in H_{\text{last 3}} \;\lor\; \text{Hash}(-\text{Patch}_{N}) \in H_{\text{last 3}}$$
   If patch oscillation is detected, the loop immediately halts and escalates to human review with a `STATUS_OSCILLATION_DETECTED` warning.
3. **Hard Bounds:**
   - **Max Iterations ($X$):** Defaults to $X=1$ for narrow scopes (`diff` or single-file `path`) and $X=3$ for broad scopes (`full` or multi-file `path`), with diff-scoped re-audits on `iteration > 1`; hard ceiling at $X=5$ (user-overridable; Gate 4 adversarial review remains mandatory).
   - **Token / Financial Budget:** Hard execution cutoff *(reference architecture; Pilot v2 enforces iteration bounds `X=3`/`5`, per-agent turn caps, and optional `--remaining-budget-ratio` pool clamping)*.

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
│ CI Runner        │  │ Runner (AGY,     │  │ Runner           │
│ (GitHub Actions) │  │ Claude, Codex)   │  │ (OpenHands / VM) │
└──────────────────┘  └──────────────────┘  └──────────────────┘
```

In line with modern production agent architectures—see Anthropic's [*Scaling Managed Agents*](https://www.anthropic.com/research/managed-agents) (Apr 2026) and [*Harness Design for Long-Running Apps*](https://www.anthropic.com/research/harness-design-long-running-apps) alongside OpenAI's [Sandbox Agents](https://developers.openai.com/api/docs/guides/agents/sandboxes) guide as general references—the runtime cleanly decouples three planes:
- **Session:** Durable workflow state, append-only event logs, and checkpoints (`.workflow_state.json`, Git commits, progress artifacts).
- **Harness:** The execution loop, prompt/skill loader, hook enforcement, tool routing, and context-editing/compaction policy.
- **Sandbox:** An ephemeral, isolated execution boundary (Docker container, microVM, or remote VM) where edits, builds, and tests run without exposing host credentials or state. For local runs without a container/VM, a Git worktree isolates working-tree files and branches only (not host processes, network, or credentials), and built-in OS command sandboxing isolates **shell/terminal execution and child processes only**—leaving built-in file tools, hooks, and local MCP servers outside that shell boundary (see Anthropic's [Sandboxing](https://code.claude.com/docs/en/sandboxing) guide).

Decoupling these planes lets a sandbox be discarded and recreated on failure or context reset without corrupting session state, and lets the same workflow graph execute across headless CI, IDE runners, or cloud sandboxes.

### 4.2 Standardized Interfaces

1. **Tool Invocation via Model Context Protocol (MCP) & Efficient Tool Access:** *(Reference architecture — Pilot v2 ships zero MCP servers and executes via native harness tools plus the zero-dependency `pilot_gate.py` CLI.)*
   All filesystem, search, testing, and git operations are implemented as standard MCP tools aligned with the stable MCP specification ([`2026-07-28`](https://modelcontextprotocol.io/specification/2026-07-28)), which defines a stateless request/response protocol, direct server discovery, Streamable HTTP transport, and structured tool outputs. By exposing capabilities through stateless MCP servers, the workflow executes identically across Google Antigravity CLI, Claude Code, Codex CLI, or cloud CI containers without sticky session state.
   To keep large tool catalogs and intermediate payloads from bloating the context window, combine Anthropic's [*Code Execution with MCP*](https://www.anthropic.com/research/code-execution-with-mcp) pattern with on-demand tool discovery and scripted orchestration:
   - **Tool Search Tool:** Defer non-core schemas and discover/load only the tool definitions relevant to the current step instead of injecting every MCP schema up front (see Anthropic's [Tool Search Tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool) guide). Where providers support mid-conversation tool additions without mutating the initial tool list, on-demand loading also preserves the cached prompt prefix.
   - **Programmatic Tool Calling:** Execute composed scripts inside the sandbox to invoke tools, filter, and aggregate large outputs before returning a concise summary to the model context (see Anthropic's [Programmatic Tool Calling](https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling) guide).
2. **Lean File Contracts (`AGENTS.md`) & Deterministic Enforcement:**
   Modern harnesses rely on concise, version-controlled markdown entrypoints rather than runtime vector databases or monolithic prompt dumps (see OpenAI's [*Harness Engineering*](https://openai.com/index/harness-engineering/) and [Codex `AGENTS.md`](https://learn.chatgpt.com/docs/agent-configuration/agents-md), plus Anthropic's [Memory](https://code.claude.com/docs/en/memory) and [Hooks](https://code.claude.com/docs/en/hooks) guides as general best-practice references):
   - **Lean ~100-line root instruction map:** Keep `AGENTS.md` as a concise table of contents pointing to deeper documentation—**not** a 1,000-line encyclopedia—so core context remains focused and maintainable.
   - **Hierarchical inheritance & gitignored local overrides:** Resolve instructions hierarchically from global/user scope $\rightarrow$ repository root $\rightarrow$ nested subdirectories, keeping machine- or user-specific overrides in gitignored local instruction files (layered with or overriding the tracked file at that directory level, depending on the harness) rather than committing them to the shared contract.
   - **Bounded persistent session/auto-memory:** Keep automated cross-session memory concise and explicitly bounded—harnesses typically load only a capped leading slice of the memory index (for example, the first 200 lines or 25 KB), offloading detail into linked topic files—so stale or oversized notes cannot crowd out active task context.
   - **Deterministic Enforcement (Fail-Closed Lifecycle Hooks, Tool Policies, Sandboxes, Linters, Structural Tests):** Markdown contracts guide behavior but do not enforce security or invariants on their own. Hard rules—permissions (evaluated in strict `deny` > `ask` > `allow` precedence), blast-radius guards, protected paths, and architectural invariants—must be enforced deterministically via lifecycle hooks **explicitly configured to fail closed** (hooks default to *fail-open* on errors, timeouts, or malformed output unless configured otherwise, and only deterministic command, HTTP, or MCP-tool handlers—not LLM-evaluated prompt or agent handlers—can serve as strict fail-closed gates), tool policies, and custom linters / structural tests / CI sensors returning actionable `stderr`. Pair these with container/VM isolation when full boundary enforcement is needed, since built-in OS command sandboxing isolates **shell/terminal execution and child processes only** (not built-in file tools, hooks, or local MCP servers).
3. **Progressive-Disclosure Agent Skills (`SKILL.md`):**
   Reusable procedural workflows are packaged using portable, progressive-disclosure `SKILL.md` modules (see Anthropic's [Skills](https://code.claude.com/docs/en/skills) and OpenAI's [Build Skills](https://learn.chatgpt.com/docs/build-skills) guides as general best-practice references). Progressive disclosure keeps only lightweight skill metadata in baseline context and loads full instructions and bundled scripts on demand when a skill is activated.
4. **Decoupled State Machine:**
   The workflow engine is expressed as a pure state graph (`.workflow_state.json`), ensuring that pausing, serializing, and resuming does not depend on memory residency of any single background process.
