# Modern Agentic Software Engineering Patterns & Agent Harness Architectures

This document details proven architectural patterns, specialized multi-agent topologies, Agent-Computer Interfaces (ACIs), tool/sandbox design, and failure mitigation strategies for autonomous software engineering pipelines. It is grounded in first-party Anthropic and OpenAI engineering guidance (verified `2026-12-20`) — including Anthropic's [*Building Effective Agents*](https://www.anthropic.com/research/building-effective-agents), [*Effective Harnesses for Long-Running Agents*](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents), [*Harness Design for Long-Running Apps*](https://www.anthropic.com/research/harness-design-long-running-apps), [*Effective Context Engineering for AI Agents*](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents), [*Writing Effective Tools for Agents*](https://www.anthropic.com/research/writing-tools-for-agents), [*Code Execution with MCP*](https://www.anthropic.com/research/code-execution-with-mcp), [*How We Built Our Multi-Agent Research System*](https://www.anthropic.com/research/multi-agent-research-system), [*Scaling Managed Agents*](https://www.anthropic.com/research/managed-agents) (Apr 2026), and [subagent design guidance](https://code.claude.com/docs/en/sub-agents), alongside OpenAI's [*Harness Engineering*](https://openai.com/index/harness-engineering/) (Feb 2026) and [structured patch / tool-use guides](https://developers.openai.com/api/docs/guides/tools-apply-patch) — as well as empirical harness research (*Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents*, Google Antigravity CLI, OpenHands, and BOAD).

---

## 1. The Harness Paradigm: "Agent = Model + Harness"

Modern production coding agents converge on co-designing model capabilities with tightly scoped runtime harnesses. As Anthropic's [*Building Effective Agents*](https://www.anthropic.com/research/building-effective-agents) notes, agent frameworks can accelerate prototyping and reduce boilerplate, though direct API loops often provide greater clarity, transparency, and control over prompts, tool execution, and state transitions. Equally important is distinguishing **deterministic workflows** (code-orchestrated pipelines) from **autonomous agents** (model-directed loops), and starting with the simplest composable pattern (prompt chaining, routing, evaluator-optimizer) before introducing multi-agent complexity.

Empirical harness studies (*Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents — A Source-Code Study of Eleven Systems*, Barbaste et al., [arXiv:2609.00006](https://arxiv.org/abs/2609.00006)), Anthropic's [*Harness Design for Long-Running Apps*](https://www.anthropic.com/research/harness-design-long-running-apps) and [*Scaling Managed Agents*](https://www.anthropic.com/research/managed-agents) architecture, and OpenAI's [*Harness Engineering*](https://openai.com/index/harness-engineering/) (Feb 2026) organize modern systems around five core principles:
1. **Model:** Generates hypotheses, reasoning tokens, and structured tool calls.
2. **Harness:** Enforces permission boundaries, deterministic file search, isolated Git worktrees, optional AST indexing, compiler/test execution, hooks, and verification gates.
3. **"Lean on the Model, Strip the Harness":** Scaffolding encodes assumptions about what current models cannot do reliably on their own. Periodically test and prune obsolete guardrails, hand-rolled planners, and redundant prompts as model capabilities advance (*Harness Design for Long-Running Apps*).
4. **"Humans Steer, Agents Execute" & Mechanical Feedback:** Treat the repository itself as the system of record with a lean `AGENTS.md` (~100-line navigation map pointing to deeper specs). Replace prose reminders with custom linters, structural tests, and CI sensors that return concise, actionable `stderr`, paired with recurring **garbage-collection agents** to continuously detect drift and clean up "AI slop" (OpenAI *Harness Engineering*, Feb 2026).
5. **Session / Harness / Sandbox Decoupling:** Decouple durable **session state** (append-only event log, artifacts, handoff files), the **harness loop** (model calls, tool routing, hooks, compaction), and the **execution sandbox** (OS-isolated or containerized shell/filesystem, keeping sensitive credentials outside the sandbox where supported) so each layer can restart, reset, or scale independently without losing progress (Anthropic [*Scaling Managed Agents*](https://www.anthropic.com/research/managed-agents); OpenAI [sandboxed agents](https://developers.openai.com/api/docs/guides/agents/sandboxes)).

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
                    │   Tactical Tier (BOAD ref.): Partition Mgr.  │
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
                  │        Auditor Synthesizer Phase        │
                  │  (Deduplication; coordinator in v2)   │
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
                  │  Tc >= 1.5: Planner Phase (DAG sizing)  │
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
| **Single-Agent Loop with Compaction / Resets** (Baseline — Anthropic [*Building Effective Agents*](https://www.anthropic.com/research/building-effective-agents), [*Effective Context Engineering*](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents); OpenAI [*Harness Engineering*](https://openai.com/index/harness-engineering/)) | One agent iteratively calls tools, runs tests/linters, compacts older context, and executes clean context resets via file-based handoff artifacts for long tasks. | Simplest, lowest-overhead architecture; recommended starting point before adding multi-agent complexity. | Context degradation, **context anxiety**, or role-blending confirmation bias on large, multi-domain refactors. |
| **Orchestrator-Worker Subagents** (general guidance: Anthropic [*Multi-Agent Research System*](https://www.anthropic.com/research/multi-agent-research-system), [Anthropic subagents guide](https://code.claude.com/docs/en/sub-agents), [OpenAI subagents guide](https://learn.chatgpt.com/docs/agent-configuration/subagents)) | Lead agent delegates bounded subtasks to specialized subagents running in isolated context windows — configured with scoped tool allowlists, model selection, explicit permission boundaries, harness-enforced turn ceilings, isolated Git worktrees, and optional lifecycle hooks — and returning distilled summaries. | Compresses broad exploration across parallel streams without polluting the lead context; minimizes coordination overhead. | Weak delegation prompts cause duplicated effort or loss of critical detail in summaries. |
| **Hierarchical Multi-Agent Harness** (e.g., BOAD literature) | Lead orchestrator delegates domain partitions to tactical partition managers; workers execute in ephemeral Git worktrees. | Isolates context windows; prevents quadratic message bloat ($O(N^2)$); enforces empirical progress ledgers and symbol locks. | Extra hop overhead on frontier models; Pilot v2 collapses tactical wrappers into the `/audit-and-fix` skill coordinator while keeping 4 isolated worker roles. |
| **Linear Staged Pipeline** | Fixed three-stage pipeline: Hierarchical Localization $\rightarrow$ Scoped Repair $\rightarrow$ Patch Selection & Validation. | Eliminates tool-call loops and infinite agent churn; low token cost; highly reproducible. | Inflexible on ambiguous bugs requiring interactive exploration across multiple distant subsystems. |
| **Generator-Evaluator / Supervisor-Evaluator Gate** (GAN-inspired — Anthropic [*Harness Design for Long-Running Apps*](https://www.anthropic.com/research/harness-design-long-running-apps); Opera Critic, Mei et al., 2026, [arXiv:2609.33987](https://arxiv.org/abs/2609.33987)) | Generator/worker builds or patches; an independent evaluator/reviewer in a blank context window grades artifacts and diffs against explicit criteria and test oracles. | Robust quality control; eliminates confirmation bias; strictly verifies non-regression and rubric adherence before integration. | Evaluator-worker debate loops if acceptance criteria are ambiguous or tests are flaky (mitigated via $R_{\text{max}} = 2$). |
| **Coordinated Agent Teams** (Experimental — general reference: [agent teams design guide](https://code.claude.com/docs/en/agent-teams)) | A team lead coordinates independent teammate sessions equipped with a **shared task list** and **direct peer messaging** for collaborative cross-cutting work. | Useful when teammates must negotiate interfaces, share discoveries mid-flight, or challenge competing hypotheses directly. | Higher token cost and coordination complexity than subagents; experimental and unnecessary for independent, bounded tasks. |
| **Unconstrained Peer-to-Peer Debate** (Tian et al., March 2026, [arXiv:2603.20215](https://arxiv.org/abs/2603.20215); Kasprova et al., SIGDIAL / April 2026, [arXiv:2604.02668](https://arxiv.org/abs/2604.02668)) | Multiple agent instances critique each other over open, unstructured chat channels without a shared task list or lead arbiter. | Discovers alternative architectural hypotheses in research benchmarks. | **High failure in production:** Quadratic token burn; inter-agent sycophancy propagation and disagreement collapse (error cascades where agents abandon correct reasoning); historical fallacy contamination; cyclic argumentation. |

---

## 2. Specialized Agent Roles in Software Evolution

Separating responsibilities across specialized agents is the single most effective way to eliminate hallucination, confirmation bias, and scope creep.

### 2.1 Auditor (Passive Scanner)
- **Role Objective:** Perform non-destructive syntactic and architectural analysis across a target codebase or feature branch to identify candidate bugs, security vulnerabilities, performance anti-patterns, and code smells.
- **Strict Invariants:**
  - **No Code Modification:** Read-only access to files and symbol trees. Forbidden from executing write operations or modifying repository state.
  - **No Speculative Planning:** Must not generate patch diffs or implementation plans.
  - **Senior Engineering Heuristics:** Evaluates high-impact, low-effort optimization candidates and architectural inconsistencies without diving into premature micro-optimizations.
- **Tool Access:** Just-in-time retrieval (`glob`, `ripgrep`, targeted file reads, native LSP) and read-only static analysis linters. Enforced via read-only tool allowlists/sandboxing, explicit permission boundaries, and harness-enforced turn ceilings where supported. Max 15 tool turns ceiling.

### 2.2 Auditor Synthesizer (Fan-In Reduction Engine — Coordinator Phase in Pilot v2)
- **Role Objective:** Act as the consolidation and deduplication engine of the Audit phase. Ingests individual audit streams from parallel auditors, correlates candidate findings by file path and AST symbol intersection, merges overlapping issues, resolves cross-auditor contradictions, filters known false-positive tombstones, and compiles a canonical `RawAuditReport` *(conceptual name; Pilot v2 emits `AuditorReport` JSON per [`../../skills/audit-and-fix/references/schemas.md`](../../skills/audit-and-fix/references/schemas.md))*.
- **Strict Invariants:**
  - **Exclusively Passive Synthesis:** No code modifications, patch generation, or speculative implementation authoring.
  - **Zero Loss of Unique Findings:** Preserves all distinct, non-overlapping candidate defects across reporting auditors.
  - **Structured JSON Schema Enforcement:** Outputs strictly valid Draft-07 JSON matching the `RawAuditReport` schema—either via native schema-enforced structured outputs (supported across major model providers; see Anthropic's [structured outputs guide](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) and OpenAI's [structured outputs guide](https://developers.openai.com/api/docs/guides/structured-outputs), verified `2026-12-20`) or within `<output>` XML tags on prompt-delimited harnesses. Strict constrained decoding guarantees syntactic schema adherence, not semantic accuracy—hallucinated or factually wrong values can still pass schema validation, so semantic accuracy remains prompt- and verification-dependent. Because strict engines require `additionalProperties: false` on objects and reject unsupported validation keywords on raw API calls (e.g., `minimum`/`maximum`, `minLength`/`maxLength`, `maxItems`, and `minItems` beyond vendor limits such as `0`/`1` on Anthropic or none on OpenAI strict mode; some SDK helpers strip them into descriptions automatically), enforce numeric, string-length, and array-length bounds in client-side validation.

### 2.3 Verifier (Active Reproduction Tester)
- **Role Objective:** Validate whether each candidate issue identified by the Auditor is genuine, reproducible, and impactful before any planning or coding begins.
- **The Empirical Rationale for Separation:**
  Auditor models frequently hallucinate issues due to missing runtime context or dynamic evaluation behavior. Forcing a separate agent to reproduce the bug in an isolated runtime collapses false-positive rates to near zero.
- **Strict Invariants:**
  - Must produce a deterministic, isolated reproduction script or Fail-to-Pass (F2P) test (`.agent_harness/reproduce_<id>.<ext>`).
  - Enforces non-vacuous behavioral assertion invariants in synthesized scripts; automated post-patch micro-mutation sensitivity checks remain optional/deferred pending AST-capable language rewriters at Gate 2.
  - If an issue cannot be triggered or demonstrated with concrete evidence (reproduction command, stack trace, failed assertion), it must be marked `UNVERIFIED` and blocked from downstream implementation.
  - Must evaluate candidate performance improvements to verify that the bottleneck is reproducible under benchmarking and that proposed optimizations yield measurable speedups or memory reductions. Max 10 tool turns per finding.

### 2.4 Planner (Dynamic Dependency Graph Generator — Coordinator Phase in Pilot v2)
- **Role Objective:** Translate verified audit findings into a Directed Acyclic Graph (DAG) of discrete implementation work units.
- **Dynamic Planning Decision ($T_C$ Metric):**
  Simple, localized bug fixes suffer when forced through heavy planning cycles. The Planner evaluates whether planning is beneficial or should be bypassed:
  - *Bypass Planning ($T_C < 1.5$):* Single-symbol fixes, isolated typos, self-contained unit test updates, localized bug fixes within a single function. Direct dispatch via `DirectImplementationManifest` *(conceptual name; Pilot v2 routes via `DIRECT_IMPLEMENTATION` from `pilot_gate.py tc`)*.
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
- **Review Protocol (GAN-inspired Generator-Evaluator separation, [*Harness Design for Long-Running Apps*](https://www.anthropic.com/research/harness-design-long-running-apps); Opera Framework, [arXiv:2609.33987](https://arxiv.org/abs/2609.33987)):**
  1. Verifies that the patch resolves the original issue without regressions.
  2. Ensures that existing functionality remains intact across Pass-to-Pass (P2P) test suites and deterministic CI linters/structural tests emitting actionable `stderr` ([OpenAI *Harness Engineering*](https://openai.com/index/harness-engineering/)).
  3. Scans for synthetic regressions (hardcoded outputs, disabled assertions, test tampering).
  4. Enforces anti-verbosity guidelines (targeted safeguard): evaluates solutions based on efficacy and blast radius rather than superficial verbosity.
  5. Returns a structured verdict: `APPROVED` or `CHANGES_REQUESTED` with line-level findings and executable reproduction hypotheses.

---

## 3. Agent-Computer Interfaces (ACI) vs. Raw Shell

Modern agent harnesses do **not** discard shell execution in favor of a rigid windowed viewer. Instead, they pair a **sandboxed, composable shell primitive** with **dedicated file search/read/edit tools**, **OS-level sandboxing**, and **deterministic lifecycle hooks**.

```
┌─────────────────────────────────────────────────────────────────────────────┐
│        Unbounded Raw Shell vs. Modern Tool, Sandbox & MCP Design            │
├───────────────────────────────────┬─────────────────────────────────────────┤
│   Unbounded / Unsandboxed Shell   │   Modern Tool & Sandbox Design          │
├───────────────────────────────────┼─────────────────────────────────────────┤
│ • Uncapped scrolling output       │ • Sandboxed shell + output truncation   │
│ • Unrestricted FS / network       │ • OS sandbox (Seatbelt/bubblewrap)/VM   │
│ • Raw unstructured stderr dumps   │ • Actionable errors + lifecycle hooks   │
│ • Fragile `sed`/`awk`/`>` edits   │ • Dedicated read/glob/ripgrep + patch   │
│ • Dumping all tool schemas upfront│ • Tool Search + Programmatic Calling    │
└───────────────────────────────────┴─────────────────────────────────────────┘
```

### 3.1 Why Raw Shell Interfaces Fail
Raw shell execution only degrades reliability when left **unbounded, unsandboxed, and unguarded**:
1. **Unbounded Output Swamping:** Running unpaged `cat`, verbose builds, or full test suites dumps tens of thousands of uncached tokens into context, inflating turn cost and accelerating context rot (and subsequently editing or compacting those outputs mid-history invalidates the prompt-cache prefix from the modified point onward). Harnesses mitigate this with stdout/stderr truncation and pagination while keeping shell output inspectable.
2. **Lack of Guardrails & Isolation:** Unsandboxed shell commands expose credentials, host filesystems, and arbitrary networks. Production harnesses enforce OS-level or container sandboxing via OS primitives — e.g., macOS Seatbelt and Linux `bubblewrap` (see general sandboxing guidance in [Anthropic's sandboxing docs](https://code.claude.com/docs/en/sandboxing) and OpenAI's [sandboxed shell](https://developers.openai.com/api/docs/guides/tools-shell) and [sandboxed agents](https://developers.openai.com/api/docs/guides/agents/sandboxes) guides) — paired with explicit permission boundaries (evaluated in precedence order such as hooks → deny → ask → permission mode → allow → programmatic callbacks, where deny rules override allow rules and hook-level allows) and deterministic lifecycle hooks. Note the standard scope and threat-model boundary: base OS-level sandboxing isolates **shell/terminal execution and its child processes only**—built-in file tools, web tools, lifecycle hooks, and local MCP servers run **outside** that base shell boundary unless enclosed in a whole-process sandbox runtime, hardened container, or microVM. Consequently, shell-only OS sandboxing helps contain honest mistakes and runaway commands, **not** untrusted or malicious repositories, which require container or microVM isolation.
3. **Imprecise Text Mutation:** Ad-hoc `sed`, `awk`, or shell redirection (`>`) remains error-prone compared with dedicated native structured patch/string-replacement tools or anchored search/replace blocks (Section 4.1).

### 3.2 Agent-Computer Interface (ACI) Principles
Contemporary tool design synthesizes Anthropic's [*Writing Effective Tools for Agents*](https://www.anthropic.com/research/writing-tools-for-agents) and [*Code Execution with MCP*](https://www.anthropic.com/research/code-execution-with-mcp) with OpenAI's [Responses API tool guides](https://developers.openai.com/api/docs/guides/tools-shell):
1. **Composable Primitive Tools:** Expose a minimal, orthogonal set: sandboxed shell execution (builds, tests, git, scripts), dedicated file `read`, `glob`, and `ripgrep` search primitives (returning concise paths and matching lines), and native structured edit/patch tools.
2. **Namespacing & Disambiguation:** Namespace tools clearly by service/subsystem (e.g., `git_*`, `github_*`, `ast_*`) so models select the right action cleanly across large MCP and internal tool suites.
3. **Token-Efficient Concise Outputs & Tool-Use Examples:** Return high-signal identifiers, line ranges, and actionable remediation hints instead of verbose raw JSON dumps or UUID noise. Include concise **tool-use examples** demonstrating canonical parameter combinations and edge cases.
4. **Tool Search Tool (On-Demand Discovery):** When connecting many tools or MCP servers, expose a lightweight Tool Search mechanism that loads relevant tool schemas just in time rather than saturating the system prompt upfront.
5. **Programmatic Tool Calling:** For multi-step data gathering, filtering, or batch inspection, allow the agent to write and execute short scripts inside the sandbox that orchestrate tool calls and aggregate/filter results locally—returning only the distilled final output into the model's context window.

---

## 4. Codebase Representation & Scoped Editing

To navigate enterprise-scale repositories without blowing token budgets, modern agents employ structured code indexing and efficient diff representations.

### 4.1 Edit Representation Benchmarks

| Edit Format | Mechanics | Token Efficiency | Error Rate / Validation | Role in Modern Harnesses |
| :--- | :--- | :--- | :--- | :--- |
| **Native Structured Patch Tools** (e.g., vendor diff-patch tools [[reference](https://developers.openai.com/api/docs/guides/tools-apply-patch)] and schema-validated exact string-replacement editors) | Structured tool calls expressing multi-file context diffs **without line-count headers** or schema-validated exact string replacements. | High (only modified hunks and minimal context). | **Very Low.** Validated and applied deterministically by the harness; eliminates raw line-count math. | **Pilot v2 primary transport** across Antigravity (`edit_file`), Claude Code (`Edit`/`Write`), Codex (`apply_patch`), and OpenCode (`edit`/`patch`). |
| **Anchored Search/Replace (text block)** | Text-protocol blocks: `<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE`. | High (changes plus anchoring context). | Low. Exact string matching avoids line-count hallucinations, though requires unambiguous anchors. | Legacy/fallback text format for runtimes lacking native structured edit tools (not used by Pilot v2). |
| **Unified Diff (`diff`)** | Standard `diff -u` patches with explicit line counts (`@@ -14,6 +14,8 @@`). | High (modified lines and context only). | Moderate without tool-side fuzzy hunk recovery; models fine-tuned on `diff -u` perform well, while un-tuned plain-text emitters miscount lines. | Viable for fine-tuned pipelines, patch exchange, and git interoperability (review diffs). |
| **Whole File (`whole`)** | Model streams the complete updated file contents. | Very Low on large files (wastes thousands of tokens per edit). | Low syntax risk, higher risk of accidental omissions on long files. | Best reserved for **new file creation** or very small configuration files. |

### 4.2 Multi-Language AST Pre-Indexing & Graph Localization
Per Anthropic's [*Effective Context Engineering for AI Agents*](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents) and modern agent runtime practice, harnesses default to **just-in-time retrieval** rather than pre-loading entire file trees into context: lightweight identifiers (`glob`, `ripgrep`, file paths, symbol names) locate relevant slices dynamically on demand, keeping active context lean and fresh.

For very large repositories or dedicated enterprise indexing services, just-in-time retrieval can be complemented by **optional deterministic Tree-sitter AST symbol graphs** (Pilot v2 omits bundled compiled AST binaries to avoid ~168 MB multi-toolchain overhead and relies on native harness search/LSP + `pilot_gate.py partition-units`):
1. **Tree-Sitter Grammar Parsing:** Parses source files across 10 major languages (Python, C#, Java, Go, C, C++, TypeScript, JavaScript, Rust, Kotlin) into concrete syntax trees (CSTs) and symbol graphs.
2. **Incremental Mtime Caching:** Extracted symbol tags and dependency edges are cached locally using file modification timestamps (`mtime`) for zero-overhead incremental invalidation.
3. **Personalized PageRank & Centrality Scoring:**
   - Constructs a directed graph where nodes represent source files/symbols and edges represent references/calls.
   - Computes **Personalized PageRank** seeded with task-relevant files or architectural hub importance via degree centrality.
4. **Token-Budget Packing & Prompt Caching:** Formats compact markdown subgraphs (`<partition_ast_subgraph>`) fitted within a bounded budget (e.g., 1,024 tokens) and placed in the static left-to-right prefix (`tools` → `system` → `messages`, verified `2026-12-20`)—using automatic prefix caching or provider-supported explicit cache breakpoints (see [Anthropic's prompt caching guide](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) and [OpenAI's prompt caching guide](https://developers.openai.com/api/docs/guides/prompt-caching) for prefix-caching rules). Ensure the *cumulative* prefix meets the target model's minimum cacheable token floor (model-dependent: e.g., 512 tokens on current frontier Anthropic models and 1,024–4,096 tokens on other tiers; 1,024 tokens on OpenAI) so requests do not silently miss cache, and verify hits via provider usage telemetry. Read discounts and write premiums vary by provider and tier: Anthropic reads are 10% or less of the base input rate (90%+ discount, lower on select frontier models) with cache-write multipliers of **1.25×** (default 5-minute TTL) and **2×** (1-hour TTL); OpenAI automatic prefix caching discounts cached input tokens by 50% up to 95% depending on model tier. Because prefix matching is strict (exact byte-for-byte on OpenAI; ordered `tools` → `system` → `messages` on Anthropic), mutating top-level tools, system prompts, schemas, or request settings such as reasoning effort or text verbosity—or applying context editing/compaction to earlier turns—invalidates the cache from the modified point onward; preserve the cached prefix by appending incremental updates mid-conversation via provider-supported control blocks (e.g., mid-conversation system-role messages and tool-addition blocks on Anthropic, or dynamic configuration updates on newer OpenAI models).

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
2. **Context Bloat Amnesia & Context Anxiety:** As trajectories grow long, agents forget earlier failed attempts and repeat dead-end strategies (**amnesia**), or prematurely wrap up work and cut corners as they sense a filling context window (**context anxiety**, Anthropic [*Harness Design for Long-Running Apps*](https://www.anthropic.com/research/harness-design-long-running-apps)).
3. **Stacked Retries:** Outer agent loops, SDK middleware, and tool wrappers all attempt independent retries, causing an exponential explosion of identical calls.

### 5.2 Deterministic Countermeasures & Loop Breakers

> **Pilot v2 Status:** Pilot v2 actively enforces worktree isolation, `diff-hash` oscillation detection, per-role turn ceilings (`maxTurns` in Claude Code, `steps` in OpenCode), and `PreToolUse` / permission guards (`scripts/guard_tool.py`, `.opencode/plugins/pilot.js`). Subsections 1–3 below (rolling 8-turn action hashing, progress scoring, and `retryable: false` tool payloads) describe reference harness patterns not implemented in Pilot v2.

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
Enforce non-negotiable step limits natively in the harness (see general [subagent lifecycle guidance](https://code.claude.com/docs/en/sub-agents)) rather than relying solely on prompt instructions:
- **Auditor:** Max 15 tool turns ceiling.
- **Verifier:** Max 10 tool turns per finding.
- **Implementer:** Max 8 edit-and-test turns per work unit.
- If the ceiling is reached, the agent must halt and produce an unverified or incomplete status report rather than continuing to consume tokens.

#### 5. Deterministic Fail-Closed Lifecycle Hooks
Move hard safety invariants and loop gates out of prompt prose into lifecycle hooks executed deterministically by the harness (see general [lifecycle-hook design guidance](https://code.claude.com/docs/en/hooks)). Because lifecycle hooks commonly **default to fail-open**—logging a non-blocking warning and allowing the action to proceed on crash, timeout, missing executable, or malformed output—fail-closed enforcement requires **explicit configuration** on deterministic hook types (command, HTTP, or MCP-tool hooks). Model-evaluated hooks (prompt- or agent-based hooks) do not support fail-closed blocking and must not serve as sole security or hard verification gates:
- **Pre-tool interception:** Intercept duplicate action hashes, forbidden file writes outside assigned worktree/symbol locks, or dangerous commands before execution (noting that a hook returning allow does not override a matching static deny rule).
- **Post-tool validation:** Run fast linters, formatters, or structural sensors and feed concise, actionable `stderr` back to the model.
- **Stage and subagent exit gates:** Enforce completion requirements (e.g., required schema output, test execution receipt) using explicitly fail-closed deterministic hooks that block on error, timeout, or invalid output so agents cannot declare victory prematurely or silently bypass verification.

#### 6. Clean Context Resets & File-Based Handoff Artifacts
When selective context editing (clearing stale tool outputs or reasoning traces) or server-side compaction alone leaves residual drift or triggers **context anxiety** on long-running work—and noting that pruning or compacting earlier turns invalidates the prompt-cache prefix from the modified point onward—perform a clean **Context Reset** (Anthropic [*Effective Harnesses for Long-Running Agents*](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents); [*Harness Design for Long-Running Apps*](https://www.anthropic.com/research/harness-design-long-running-apps)):
- Persist concise structured state to disk (e.g., task ledgers, progress notes, `.workflow_state.json`, failing test logs, git diff/worktree state).
- Spawn a fresh context window initialized strictly from the repository state and handoff artifact rather than carrying forward dead-end tool traces.
- Combined with subagent isolation and periodic compaction, clean resets eliminate both context-bloat amnesia and premature-completion anxiety.
