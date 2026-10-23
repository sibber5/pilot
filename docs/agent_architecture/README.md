# Agent Architecture & Operational Specifications Index

This module provides the formal architectural specifications, specialized agent role definitions, prompt contracts, and operational safeguards for the **Automated Defect Verification & Resolution Workflow**. For empirical literature and academic benchmarks grounding these specifications, see the [`../research_dossiers/`](../research_dossiers/README.md) module; for the top-level documentation router, see [`../README.md`](../README.md).

---

## 1. Architecture Modules Directory

| Document | File Path | Focus Areas & Technical Coverage |
| :--- | :--- | :--- |
| **Agentic Software Patterns** | [`agentic_software_patterns.md`](./agentic_software_patterns.md) | Agent harness architectures ("Agent = Model + Harness"); hierarchical multi-agent topologies (BOAD); specialized agent roles (Auditor, Auditor Synthesizer, Verifier, Planner, Implementer, Reviewer); Agent-Computer Interfaces (ACIs); search/replace edit formats; mitigating Infinite Agentic Loops (IALs). |
| **Orchestration & Iteration** | [`orchestration_and_iteration.md`](./orchestration_and_iteration.md) | "Plan vs. No-Plan" dynamic decision algorithm ($T_C$ metric); AST symbol reservation and concurrency control; multi-iteration loop state carryover via deterministic file-based memory; convergence criteria ($\Delta I = 0$, oscillation detection); harness-agnostic execution via MCP. |
| **Prompt Engineering & Role Framing** | [`prompt_engineering_research.md`](./prompt_engineering_research.md) | Native reasoning models (extended thinking active) vs. standard models; test-time compute scaling; capability-based conditioning vs. model-name anti-patterns; prompt caching mechanics (prefix matching, TTL, KV cache reuse); "Lost in the Middle" attention degradation; constrained decoding (CFG/FSM token masking); negative constraint enforcement. |
| **Verification & Safeguards** | [`verification_and_safeguards.md`](./verification_and_safeguards.md) | Dual-suite deterministic testing (Fail-to-Pass vs. Pass-to-Pass); micro-mutation sensitivity validation (ReVeal/MutGen); RLVR verifier gaming and test tampering mitigations; static analysis gates; Human-in-the-Loop (HITL) pause-and-resume state management. |

---

## 2. Stage-to-Research Mapping Matrix

This matrix maps each phase of an agentic code-improvement lifecycle to its grounding research literature, prompt engineering strategies, architectural patterns, and operational invariants.

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│                             AGENTIC CODE-IMPROVEMENT LIFECYCLE                                   │
│                                                                                                  │
│  ┌──────────┐   ┌──────────┐   ┌──────────┐   ┌──────────┐   ┌──────────┐   ┌──────────────┐     │
│  │ 1. Audit │──►│ 2. Verify│──►│ 3. Plan  │──►│ 4. Impl  │──►│ 5. Review│──►│ 6. Integrate │──┐  │
│  └──────────┘   └──────────┘   └──────────┘   └──────────┘   └──────────┘   └──────────────┘  │  │
│        ▲                                                                                      │  │
│        │                                    7. Iteration Loop                                 │  │
│        └──────────────────────────────────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘
```

| Workflow Stage | Primary Research & Citations | Prompt Engineering Strategy | Architectural Pattern / Tooling | Operational Rules & Strict Invariants |
| :--- | :--- | :--- | :--- | :--- |
| **1. Audit** (Passive Codebase Scanning) | • **Harness Engineering** (Barbaste et al., Sept 2026, [arXiv:2609.00006](https://arxiv.org/abs/2609.00006))<br>• **BOAD** (Xu et al., ICLR 2026, [arXiv:2512.23631](https://arxiv.org/abs/2512.23631)) | • Senior engineering persona.<br>• Front-load architectural guidelines.<br>• Negative constraints: forbid diff generation and code modifications. | • Multi-language AST symbol extraction.<br>• Mtime-invalidated caching.<br>• Read-only file inspection tools.<br>• Windowed viewing (100 lines). | • **Zero Write Permission:** Read-only operations only.<br>• Must not propose diffs, write fixes, or plan implementation steps.<br>• Max 15 tool turns ceiling. |
| **2. Verification** (Active Reproduction) | • **SWE-bench-Live** (NeurIPS 2025, [arXiv:2505.23419](https://arxiv.org/abs/2505.23419))<br>• **MutGen** (Wang et al., 2025/2026, [arXiv:2506.02954](https://arxiv.org/abs/2506.02954) / IEEE TSE)<br>• **ReVeal** (June 2025, [arXiv:2506.11442](https://arxiv.org/abs/2506.11442)) | • Reasoning model prompting (concise, zero-shot, constraint-focused).<br>• Enforce structured scratchpad tracing hypothesis before running tests. | • Standalone reproduction scripts in `.agent_harness/`.<br>• Micro-mutation sensitivity checks.<br>• Fail-to-Pass (F2P) test isolation. | • Item marked `UNVERIFIED` if reproduction fails.<br>• Clean git rollback before and after each run.<br>• Performance improvements must demonstrate verified benefit. |
| **3. Planning, When Needed** (Dynamic Graph Sizing) | • **Scaling Test-Time Compute for Agentic Coding** (Kim et al., April 2026, [arXiv:2604.16529](https://arxiv.org/abs/2604.16529))<br>• **Dev-Primitives / HERMES** (Jin et al., Oct 2026, [arXiv:2610.07832](https://arxiv.org/abs/2610.07832)) | • Structured JSON Schema output via constrained decoding (`strict: true`).<br>• Eliminate "Think step by step" CoT in reasoning models. | • Orchestrator $T_C$ complexity evaluation.<br>• Dynamic bypass of planning for $T_C < 1.5$.<br>• Sub-Orchestrator activation when $M \ge 6$ or $D \ge 2$. | • Bypass planning on single-file, localized fixes.<br>• Never generate plan updates during active coding without explicit error events. |
| **4. Implementation** (Scoped Patching) | • **Harness Engineering** (Barbaste et al., Sept 2026, [arXiv:2609.00006](https://arxiv.org/abs/2609.00006))<br>• **SWE-Replay** (Ding & Zhang, Jan 2026, [arXiv:2601.22129](https://arxiv.org/abs/2601.22129)) | • Anchored search/replace block formatting (`<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE`).<br>• Invariant reinforcement at beginning and end of prompt. | • Disjoint Git worktrees for parallel agents.<br>• Pessimistic AST symbol reservation locks.<br>• Single-lane rebase merge queue. | • **Blast Radius Invariant:** Strictly modify only assigned files/symbols ($\le 3$ files).<br>• Preserve all comments and unrelated formatting.<br>• Max 8 edit-and-test turns. |
| **5. Review & Resolution** (Adversarial Quality Gate) | • **Opera: Verbal Critic Framework** (Sept 2026, [arXiv:2609.33987](https://arxiv.org/abs/2609.33987))<br>• **Don't Judge Code by Its Cover** (Moon et al., 2025, [arXiv:2505.16222](https://arxiv.org/abs/2505.16222)) | • Clean-context adversarial role framing.<br>• Anti-verbosity guidelines to counter LLM judge bias.<br>• Require executable test hypotheses for rejections. | • Read-only test harness mounting (`:ro`).<br>• Automated static analysis (Ruff, ESLint, Semgrep).<br>• Suppression comment scanning (`# noqa`). | • Reviewer must have zero access to implementer's conversational history.<br>• Patches modifying tests without explicit permission are rejected. |
| **6. Commit Gating & Integration** (Two-Stage Quarantine) | • **Harness Engineering** (Barbaste et al., Sept 2026, [arXiv:2609.00006](https://arxiv.org/abs/2609.00006))<br>• **Dev-Primitives / HERMES** (Jin et al., Oct 2026, [arXiv:2610.07832](https://arxiv.org/abs/2610.07832)) | • Atomic commit formatting with structured change metadata.<br>• Automated cherry-pick / merge conflict resolution prompts. | • Single-lane rebase merge queue.<br>• Two-stage quarantine (`workflow/candidate-fixes`).<br>• Regression test suite execution on integrated tree. | • Tier 1 autonomous commit on local candidate branch.<br>• Merging into default branch requires human sign-off (Tier 3). |
| **7. Iteration Loop** (Multi-Pass Convergence) | • **When Agents Do Not Stop (IALs)** (Hou et al., July 2026, [arXiv:2607.01641](https://arxiv.org/abs/2607.01641))<br>• **Harness Engineering** (Barbaste et al., Sept 2026, [arXiv:2609.00006](https://arxiv.org/abs/2609.00006)) | • State delta compaction: drop raw tool outputs, pass cryptographic commit and tombstone hashes. | • Durable state checkpointing (`.workflow_state.json`).<br>• Action hashing ($H_t$) loop detection.<br>• Normalized patch oscillation hash tracking. | • Automatic termination on convergence ($\Delta I = 0$).<br>• Immediate stop if patch oscillation detected.<br>• Default $X=3$ iterations; hard ceiling at $X=5$. |

---

## 3. Key Findings & Cross-Cutting Architectural Principles

### 3.1 Separation of Discovery from Verification Collapses False Positives
Unassisted LLMs scanning codebases identify numerous "potential bugs" that turn out to be deliberate architectural patterns, dead code, or intended behavior. By enforcing an independent **Verifier Agent** equipped with an isolated test runner and SWE-bench-Live Fail-to-Pass verification, false-positive findings are filtered out prior to planning or implementation.

### 3.2 Over-Planning Degrades Localized Bug Fixes
Empirical evidence across inference scaling research demonstrates that open-ended planning and autonomous trial-and-error harm performance on localized software tasks. The orchestrator must evaluate task complexity dynamically ($T_C$ metric), assigning localized bug fixes directly to implementers while reserving formal DAG planning and Sub-Orchestrator delegation for complex, multi-file refactors.

### 3.3 Prompt Caching Dictates Prompt Structural Order
Prompt caching delivers up to a 90% reduction in input token costs and an 85% reduction in Time to First Token (TTFT). Because cache matching operates strictly on exact byte prefixes, prompts must be organized with completely static content first (tools, system contracts, repository maps) and volatile conversation turns appended at the end.

### 3.4 Adversarial Reviewers Require Clean Context Windows
Implementer agents suffer from cognitive confirmation bias when evaluating their own code. Reviewer agents must be instantiated with fresh context windows containing only the task requirements, the git diff, and the test execution logs—preventing context pollution from the implementer's trial-and-error attempts.
