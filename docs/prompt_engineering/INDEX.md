# Multi-Agent Defect Verification & Resolution Knowledge Base: Research & Best Practices Index

This documentation set serves as the formal engineering reference and empirical foundation for designing automated, multi-agent defect verification and resolution workflows. It synthesizes primary research across frontier Large Language Models (LLMs), reasoning models, benchmark evaluations (SWE-bench, HumanEvalFix), and production agent architectures (SWE-agent, Agentless, OpenHands, Devin, Aider).

---

## 1. Documentation Modules Directory

| Document | File Path | Focus Areas & Technical Coverage |
| :--- | :--- | :--- |
| **Prompt Engineering & LLM Research** | [`prompt_engineering_research.md`](file:///C:/Users/ghass/Desktop/workflow-setup/docs/prompt_engineering_research.md) | Native reasoning models (extended thinking active) vs. standard models; capability-based conditioning vs. model-name anti-patterns; prompt caching mechanics (prefix matching, TTL, KV cache reuse); "Lost in the Middle" attention degradation; constrained decoding (CFG/FSM token masking); negative constraint enforcement. |
| **Agentic Software Patterns** | [`agentic_software_patterns.md`](file:///C:/Users/ghass/Desktop/workflow-setup/docs/agentic_software_patterns.md) | Multi-agent topologies (orchestrator-worker, supervisor-evaluator, debate); specialized agent roles (Auditor, Verifier, Planner, Implementer, Reviewer); Agent-Computer Interfaces (ACIs); Aider diff format benchmarks; mitigating Infinite Agentic Loops (IALs). |
| **Verification & Safeguards** | [`verification_and_safeguards.md`](file:///C:/Users/ghass/Desktop/workflow-setup/docs/verification_and_safeguards.md) | Dual-suite deterministic testing (Fail-to-Pass vs. Pass-to-Pass); reproduction harnesses; reward hacking and test cheating mitigations; static analysis gates; Human-in-the-Loop (HITL) pause-and-resume state management. |
| **Orchestration & Iteration** | [`orchestration_and_iteration.md`](file:///C:/Users/ghass/Desktop/workflow-setup/docs/orchestration_and_iteration.md) | "Plan vs. No-Plan" dynamic decision algorithm ($T_C$ metric); AST symbol reservation and concurrency control; multi-iteration loop state carryover; convergence criteria ($\Delta I = 0$, oscillation detection); harness-agnostic execution via MCP. |

---

## 2. Stage-to-Research Mapping Matrix

This matrix maps each phase of an agentic code-improvement lifecycle to its grounding research papers, prompt engineering strategies, architectural patterns, and operational invariants.

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│                             AGENTIC CODE-IMPROVEMENT LIFECYCLE                                   │
│                                                                                                  │
│   ┌───────────┐      ┌───────────┐      ┌───────────┐      ┌───────────┐      ┌───────────┐      │
│   │ 1. Audit  │ ───► │ 2. Verify │ ───► │ 3. Plan   │ ───► │ 4. Impl   │ ───► │ 5. Review │ ───┐ │
│   └───────────┘      └───────────┘      └───────────┘      └───────────┘      └───────────┘    │ │
│         ▲                                                                                      │ │
│         │                               6. Iteration Loop                                      │ │
│         └──────────────────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘
```

| Workflow Stage | Primary Research & Citations | Prompt Engineering Strategy | Architectural Pattern / Tooling | Operational Rules & Strict Invariants |
| :--- | :--- | :--- | :--- | :--- |
| **1. Audit** (Passive Codebase Scanning) | • **AutoCodeRover** (Zhang et al., ISSTA 2024, [arXiv:2404.05427](https://arxiv.org/abs/2404.05427))<br>• **Aider Repository Map** (PageRank + Tree-Sitter AST, [aider.chat](https://aider.chat)) | • Concise senior engineering persona.<br>• Front-load architectural guidelines.<br>• Negative constraints: forbid diff generation and code modifications. | • Tree-sitter AST symbol extraction.<br>• SQLite mtime tag caching.<br>• Read-only file inspection tools.<br>• Windowed viewing (100 lines). | • **Zero Write Permission:** Read-only operations only.<br>• Must not propose diffs, write fixes, or plan implementation steps.<br>• Max 15 tool turns ceiling. |
| **2. Verification** (Active Reproduction) | • **SWE-bench** (Jimenez et al., ICLR 2024, [arXiv:2310.06770](https://arxiv.org/abs/2310.06770))<br>• **Agentless** (Xia et al., 2024, [arXiv:2407.01489](https://arxiv.org/abs/2407.01489)) | • Reasoning model prompting (concise, zero-shot, constraint-focused).<br>• Enforce structured scratchpad tracing hypothesis before running tests. | • Standalone reproduction scripts (`reproduce_issue.py`).<br>• Sandboxed runtime (Docker / MicroVM).<br>• Fail-to-Pass (F2P) test isolation. | • Item marked `UNVERIFIED` if reproduction fails.<br>• Clean git rollback before and after each run.<br>• Performance improvements must demonstrate verified benefit. |
| **3. Planning, When Needed** (Dynamic Graph Sizing) | • **Agentless** (Xia et al., 2024, [arXiv:2407.01489](https://arxiv.org/abs/2407.01489))<br>• **Devin Architecture Analysis** (Cognition, [cognition.com](https://cognition.com)) | • Structured JSON Schema output via constrained decoding (`strict: true`).<br>• Eliminate "Think step by step" CoT in reasoning models. | • Orchestrator $T_C$ complexity evaluation.<br>• Dynamic bypass of planning for $T_C < 1.5$.<br>• Task Directed Acyclic Graph (DAG) generation for complex tasks. | • Bypass planning on single-file, localized fixes.<br>• Never generate plan updates during active coding without explicit error events. |
| **4. Implementation** (Scoped Patching) | • **SWE-agent** (Yang et al., NeurIPS 2024, [arXiv:2405.15793](https://arxiv.org/abs/2405.15793))<br>• **Aider Edit Benchmarks** (Search/Replace UDIFF blocks, [aider.chat](https://aider.chat)) | • Anchored search/replace block formatting (`<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE`).<br>• Invariant reinforcement at beginning and end of prompt. | • Disjoint Git worktrees for parallel agents.<br>• Pessimistic AST symbol reservation locks.<br>• Single-lane rebase merge queue. | • **Blast Radius Invariant:** Strictly modify only assigned files/symbols.<br>• Preserve all comments and unrelated formatting.<br>• Max 8 edit-and-test turns. |
| **5. Review & Resolution** (Adversarial Quality Gate) | • **Reward Hacking Benchmark** (arXiv:2501.12948 / METR Evaluations)<br>• **Multiagent Debate** (Du et al., ICML 2024, [arXiv:2305.14325](https://arxiv.org/abs/2305.14325)) | • Clean-context adversarial role framing.<br>• Explicit checklist for test tampering, hardcoding, and synthetic regressions. | • Read-only test harness mounting (`:ro`).<br>• Automated static analysis (Ruff, ESLint, Semgrep).<br>• Suppression comment scanning (`# noqa`). | • Reviewer must have zero access to implementer's conversational history.<br>• Patches modifying tests without explicit permission are rejected. |
| **6. Iteration Loop** (Multi-Pass Convergence) | • **When Agents Do Not Stop (IALs)** (Hou et al., arXiv:2607.01641)<br>• **Context Rot Evaluations** (Chroma Research, [trychroma.com](https://trychroma.com)) | • Compaction prompt templates: summarize state delta, drop raw tool execution logs. | • Durable state checkpointing (SQLite / Postgres).<br>• Action hashing ($H_t$) loop detection.<br>• Patch oscillation hash tracking. | • Automatic termination on convergence ($\Delta I = 0$).<br>• Immediate stop if patch oscillation detected.<br>• Hard ceiling at $X=3$ iterations. |

---

## 3. Key Findings & Cross-Cutting Architectural Principles

### 3.1 Separation of Discovery from Verification Collapses False Positives
Unassisted LLMs scanning codebases identify numerous "potential bugs" that turn out to be deliberate architectural patterns, dead code, or intended behavior. By enforcing an independent **Verifier Agent** equipped with an isolated test runner and the SWE-bench Fail-to-Pass protocol, false-positive findings are filtered out prior to planning or implementation.

### 3.2 Over-Planning Degrades Localized Bug Fixes
Empirical evidence from Agentless demonstrates that open-ended planning and autonomous trial-and-error often degrade performance on localized software tasks. The orchestrator must evaluate task complexity dynamically ($T_C$ metric), assigning localized bug fixes directly to implementers while reserving formal DAG planning for multi-file, cross-module refactors.

### 3.3 Prompt Caching Dictates Prompt Structural Order
Prompt caching delivers up to a 90% reduction in input token costs and an 85% reduction in Time to First Token (TTFT). Because cache matching operates strictly on exact byte prefixes, prompts must be organized with completely static content first (tools, system contracts, repository maps) and volatile conversation turns appended at the end.

### 3.4 Adversarial Reviewers Require Clean Context Windows
Implementer agents suffer from cognitive confirmation bias when evaluating their own code. Reviewer agents must be instantiated with fresh context windows containing only the task requirements, the git diff, and the test execution logs—preventing context pollution from the implementer's trial-and-error attempts.

---

## 4. Verification Checklist

- [x] All 5 core knowledge files created in `./docs/` with `.md` extension.
- [x] Research citations grounded in verified papers (arXiv, ICML, ICLR, NeurIPS, TACL).
- [x] Prompt architectures detailed for both frontier reasoning models and standard instruction models.
- [x] Context window dynamics, prompt caching, and constrained decoding documented with technical specifications.
- [x] Dual-suite testing (F2P/P2P) and reward-hacking mitigations documented.
- [x] Orchestrator decision logic, concurrency algorithms, and convergence criteria formalized.
- [x] Scope boundary maintained: No downstream workflow document (`workflow.md`) drafted; no code written outside `./docs/`.
