# Hierarchical Multi-Agent Orchestration & Harness Architectures: BOAD, Coding Agent Anatomies, and Inference-Time Team Scaling

- **Source / Citation:** Xu et al., *"BOAD: Discovering Hierarchical Software Engineering Agents via Bandit Optimization"*, ICLR 2026 / [arXiv:2512.23631](https://arxiv.org/abs/2512.23631); Barbaste et al., 2026, *"Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents — A Source-Code Study of Eleven Systems"*, Sept 2026 / [arXiv:2609.00006](https://arxiv.org/abs/2609.00006); Samway et al., 2026, *"Scaling Inference-Time Compute with Teams of Coding Agents"*, Oct 2026 / [arXiv:2610.17471](https://arxiv.org/abs/2610.17471)
- **Core Category:** Orchestration
- **Relevant Plugin Artifacts:** [`workflow.md:8-11`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L8-L11), [`workflow/roles/sub_orchestrator.md:3-11`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/sub_orchestrator.md#L3-L11), [`workflow/protocols/decision_logic.md:24-70`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/decision_logic.md#L24-L70), [`skills/verify-and-fix/SKILL.md:131-140`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/SKILL.md#L131-L140)

## 1. Executive Summary
The rapid maturity of autonomous software engineering harnesses (including Claude Code, Codex CLI, Google Antigravity CLI, and OpenHands) fundamentally reshaped multi-agent systems engineering. Generic agent frameworks (e.g., LangChain, AutoGen, CrewAI) have proven inadequate for repository-scale code generation; comprehensive source-code analysis of coding agent harnesses (*Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents — A Source-Code Study of Eleven Systems*, Barbaste et al., arXiv:2609.00006) proves that high-performance agentic engineering relies on **Model + Harness** co-design using hand-rolled asynchronous loops, deterministic tool abstractions (Tree-sitter AST, `ripgrep`), and hierarchical subagent isolation. Furthermore, the **BOAD** framework (Xu et al., ICLR 2026, [arXiv:2512.23631](https://arxiv.org/abs/2512.23631)) and inference-time compute scaling research (Samway et al., Oct 2026, [arXiv:2610.17471](https://arxiv.org/abs/2610.17471)) demonstrate that flat, unconstrained multi-agent swarms collapse under quadratic message overhead ($O(N^2)$). Instead, allocating test-time compute across structured, bandit-optimized hierarchies (Strategic Lead $\rightarrow$ Domain Tactical Sub-Orchestrator $\rightarrow$ Isolated Operational Leaf Workers) raises real-world task resolution from 12.3% to 20.0% on SWE-bench-Live and achieves 53.2% on SWE-bench-Verified, while targeted team-based delegation achieves parity with frontier models at 50%–70% lower inference compute cost.

## 2. Key Mechanisms and Principles

### 2.1 The "Agent = Model + Harness" Paradigm
Empirical analysis of coding agent harnesses demonstrates that the harness—not just the foundation model weights—is the primary driver of task success in software engineering:
1. **Elimination of General Framework Bloat:** Modern agent systems avoid complex abstraction layers. They implement dedicated, tight event loops managing tool execution, permission boundary gates, and subprocess lifecycles directly.
2. **Deterministic Context Anchors over Vector DBs:** Modern harnesses utilize version-controlled markdown contracts (`AGENTS.md`, `CLAUDE.md`) and deterministic symbol graphs rather than noisy embedding-based RAG for code context.
3. **Ephemeral Subagent Isolation:** Rather than maintaining long-lived conversational threads across a multi-stage workflow, subagents are dynamically instantiated for single work units with pristine context windows and torn down upon task completion.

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

### 2.2 Inference-Time Team Scaling & Bandit-Optimized Hierarchy (BOAD)
Inference scaling research treats multi-agent delegation as an inference compute allocation problem:
- **Compute Sizing Formulation:**
  $$U(\mathcal{H}) = \mathbb{E}[R_{\text{pass}}(\mathcal{H})] - \lambda \cdot \frac{C_{\text{token}}(\mathcal{H})}{B}$$
  Where $\mathcal{H}$ represents the agent organizational hierarchy, $R_{\text{pass}}$ is the pass rate on SWE-bench-Live, and $C_{\text{token}}$ is cumulative token burn.
- **Dynamic Collapse on Localized Tasks:** For localized edits ($T_C < 1.5$), the hierarchy collapses to depth 1 (Orchestrator directly dispatches the Implementer), bypassing planning and supervisory overhead.
- **Sub-Orchestrator Triggering on Decoupled Modules:** When task volume $M \ge 6$ or decoupled subsystems $D \ge 2$, tactical sub-orchestration is enforced. This isolates token consumption to domain-level partitions, preventing global orchestrator context saturation.

### 2.3 Progress Ledgers vs. Self-Reported Textual Claims
A major vulnerability in multi-agent pipelines is conversational sycophancy: child agents reporting "Task completed successfully" when code edits fail to compile or pass tests. Modern harnesses implement **Progress Ledgers**:
- Progress is recorded strictly via deterministic execution facts (exit codes, test durations, cryptographic diff hashes).
- Textual commentary from worker agents is discarded in favor of structured schema outputs (`execution_receipt`).

## 3. Direct Relevance to the Harness Plugin & Workflow
The workflow and plugin architecture already incorporate a Sub-Orchestrator specification ([`workflow/roles/sub_orchestrator.md:1-11`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/sub_orchestrator.md#L1-L11)) and dynamic pool sizing heuristics ([`workflow/protocols/decision_logic.md:24-70`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/decision_logic.md#L24-L70)). Applying empirical harness engineering research provides critical validations and targeted optimizations:

1. **Validation of Direct Implementation Routing:**
   The workflow's $T_C < 1.5$ bypass rule ([`workflow/protocols/decision_logic.md:73-86`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/decision_logic.md#L73-L86)) is strongly corroborated by autonomous coding agent evaluations (e.g., Agentless, Xia et al., [arXiv:2407.01489](https://arxiv.org/abs/2407.01489)) and inference scaling studies, which demonstrate that imposing intermediate multi-agent planning on localized single-file and single-symbol fixes introduces planning hallucination, unnecessary context bloat, and compounding error states compared to direct localization and repair.
2. **Transition from Textual Summaries to Empirical Receipts:**
   In [`workflow/roles/sub_orchestrator.md:67-105`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/sub_orchestrator.md#L67-L105), the `DomainRollupReport` must be updated to enforce empirical receipts (`f2p_test_exit_code: 0`, `diff_sha256`) to conform to modern Progress Ledger invariants.
3. **Single-Unit Ephemeral Workers:**
   Ensuring that Implementers and Reviewers are spawned as ephemeral, single-task subagents ([`skills/verify-and-fix/SKILL.md:142-174`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/SKILL.md#L142-L174)) prevents conversational history accumulation across disparate work units.

## 4. Concrete Implementation Recommendations
- [ ] **[`workflow/roles/sub_orchestrator.md:78-86`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/sub_orchestrator.md#L78-L86):** Update `DomainRollupReport` JSON schema to require an `execution_receipt` object per resolved unit (`f2p_test_exit_code`, `p2p_regression_exit_code`, `test_duration_ms`, `diff_sha256`).
- [ ] **[`skills/verify-and-fix/SKILL.md:142-157`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/SKILL.md#L142-L157):** Mandate that Sub-Orchestrators dispatch Implementers with `max_work_units_per_agent = 1`, terminating the subagent session immediately upon work unit completion.
- [ ] **[`skills/verify-and-fix/scripts/decision_engine.py:28-70`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py#L28-L70):** Add budget-aware throttling to `calculate_auditor_pool` to scale pool size dynamically based on remaining token allocation.

## 5. Comparative Trade-Offs

| Approach / Strategy | Strengths | Failure Modes / Costs | Recommended Context |
|---|---|---|---|
| **Generic Multi-Agent Frameworks (LangChain/AutoGen)** | High-level abstractions; rapid toy prototyping. | Heavy runtime bloat; unmanageable async loops; fails on repository-scale SWE. | Outdated; unsuitable for production. |
| **Monolithic Single-Agent CLI** | Minimal coordination overhead; single context stream. | Severe context saturation on $>10$ files; tool hallucination; no independent verification. | Localized one-file fixes ($T_C < 1.0$). |
| **Hierarchical Multi-Agent Harness (Current Workflow)** | Bounded context windows; isolated Git worktrees; empirical progress ledgers; linear token scaling. | Requires explicit inter-agent schemas and disciplined state machine coordination. | **Complex repository defect resolution and multi-file workflows ($T_C \ge 1.5$).** |
| **Bandit-Optimized Dynamic Swarms (BOAD)** | Automatically discovers optimal subagent teams per repository profile. | Requires continuous reward tracking and meta-policy optimization across runs. | Large-scale enterprise fleets running thousands of automated PR passes daily. |
