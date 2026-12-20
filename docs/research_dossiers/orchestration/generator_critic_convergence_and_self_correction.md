# Generator-Critic Architecture, Test-Time Compute Scaling, and Convergence Limits: Opera, SWE-Replay, and RLVR

- **Source / Citation:** Kim et al., April 2026, *"Scaling Test-Time Compute for Agentic Coding"*, [arXiv:2604.16529](https://arxiv.org/abs/2604.16529); Ding & Zhang, Jan 2026, *"SWE-Replay: Efficient Test-Time Scaling for Software Engineering Agents"*, [arXiv:2601.22129](https://arxiv.org/abs/2601.22129); Mei et al., Sept 2026, *"Opera: A Verbal Critic Framework for Long-horizon Coding Agents"*, [arXiv:2609.33987](https://arxiv.org/abs/2609.33987); Yiyang Jin et al., June 2025, *"ReVeal: Self-Evolving Code Agents via Reliable Self-Verification"*, [arXiv:2506.11442](https://arxiv.org/abs/2506.11442); Anthropic, [*"Harness Design for Long-Running Apps"*](https://www.anthropic.com/engineering/harness-design-long-running-apps) (GAN-inspired Generator-Evaluator separation & Context Resets); Anthropic, [*"Building Effective Agents"*](https://www.anthropic.com/engineering/building-effective-agents) (Evaluator-Optimizer workflow); Anthropic, [*Thinking / Adaptive Thinking*](https://platform.claude.com/docs/en/build-with-claude/thinking); OpenAI, Feb 2026, [*"Harness Engineering"*](https://openai.com/index/harness-engineering/) (mechanical constraints, custom linters & CI sensors) — corpus verified `2026-12-20`
- **Core Category:** Orchestration
- **Relevant Plugin Artifacts:** [`workflow.md:33`](../../../workflow.md#L33), [`workflow.md:203-216`](../../../workflow.md#L203-L216), [`workflow.md:321-326`](../../../workflow.md#L321-L326), [`workflow/roles/reviewer.md:47-60`](../../../workflow/roles/reviewer.md#L47-L60), [`workflow/roles/implementer.md:1-45`](../../../workflow/roles/implementer.md#L1-L45), [`skills/verify-and-fix/SKILL.md:223-226`](../../../skills/verify-and-fix/SKILL.md#L223-L226)

## 1. Executive Summary
The deployment of native reasoning models (featuring internal reasoning / [adaptive thinking steered via runtime reasoning effort controls](https://platform.claude.com/docs/en/build-with-claude/thinking), verified 2026-12-20) alongside autonomous coding harnesses revolutionized code generation and repair. However, recent empirical evaluations demonstrate that scaling internal reasoning tokens alone cannot prevent policy degradation during multi-turn review cycles. Without deterministic extrinsic verification (such as deterministic fail-closed lifecycle hooks—stage and subagent exit gates that block on error or timeout—and OpenAI's [mechanical linters and CI sensors returning actionable `stderr`](https://openai.com/index/harness-engineering/)), models easily fall victim to **verifier gaming**, confirmation bias, and critique noise. Structurally, this mirrors Anthropic's **Evaluator-Optimizer** workflow ([*Building Effective Agents*](https://www.anthropic.com/engineering/building-effective-agents)) and GAN-inspired **Generator-Evaluator separation** ([*Harness Design for Long-Running Apps*](https://www.anthropic.com/engineering/harness-design-long-running-apps)), reinforced by **Opera** (Sept 2026), **Scaling Test-Time Compute for Agentic Coding** (Kim et al., April 2026), **SWE-Replay** (Ding & Zhang, Jan 2026), and **ReVeal** (Jin et al., June 2025): iterative generator-critic loops achieve maximum Pareto efficiency under strict test-time compute constraints by separating generation from evaluation, using structured verbal critics, conditioning trajectory rollouts on distilled summaries (Parallel-Distill-Refine) with clean **Context Resets**, and hardstopping peer review at a two-round ceiling ($R_{\text{max}} = 2$). Permitting unbounded debate cycles ($R \ge 3$) causes severe regression drift, where agents debate cosmetic code styles, exhibit sycophantic convergence around flawed logic, or introduce spurious edge cases that degrade agent pass rates.

## 2. Key Mechanisms and Principles

### 2.1 The Test-Time Compute Scaling Paradigm for SWE Agents
Kim et al. (April 2026) and Ding & Zhang (Jan 2026) establish that optimizing agentic coding requires scaling test-time compute (TTC) externally across structured rollouts rather than forcing endless single-thread reasoning:
1. **Parallel-Distill-Refine (PDR) & Context Resets:** Instead of passing raw, verbose error histories between implementer and reviewer turns, intermediate rollout trajectories are distilled into compact factual summaries (failed assertions, exact line numbers, compiler error codes). Subsequent refinement is conditioned strictly on these distilled facts. Consistent with Anthropic's [*Harness Design for Long-Running Apps*](https://www.anthropic.com/engineering/harness-design-long-running-apps), pairing PDR distillation with clean **Context Resets**—spawning a fresh context window seeded by structured file-based handoff artifacts—combats **Context Anxiety** (where long-running generators prematurely wrap up or cut corners as their context fills).
2. **Trajectory Recycling (SWE-Replay):** Rather than sampling entire agent trajectories from scratch upon a test failure, the harness branches off the critical juncture (the specific edit block that failed), preserving pre-computed AST context and reducing test-time scaling computation cost by up to 17.4% (with up to 3.8% resolve rate gains).
3. **Internal Thinking vs. Extrinsic Oracles:** Reasoning models using [adaptive thinking and runtime reasoning effort controls](https://platform.claude.com/docs/en/build-with-claude/thinking) excel at hypothesis generation, but require deterministic execution environments to anchor their self-refinement—specifically deterministic fail-closed lifecycle hooks (pre-tool interception, post-tool validation, and stage/subagent exit gates that block on error or timeout) and OpenAI's [mechanical constraints, custom linters, and CI sensors returning actionable `stderr`](https://openai.com/index/harness-engineering/).

```
                  PARALLEL-DISTILL-REFINE (PDR) & OPERA CRITIC
  ┌────────────────────────────────────────────────────────────────────────┐
  │ Implementer Candidate Patch (Worktree)                                 │
  └───────────────────────────────────┬────────────────────────────────────┘
                                      │
                                      ▼
  ┌────────────────────────────────────────────────────────────────────────┐
  │ Deterministic Extrinsic Gate (F2P / P2P Tests + Compiler + Linter)     │
  └───────────────────────────────────┬────────────────────────────────────┘
                                      │ Distilled Execution Facts
                                      ▼
  ┌────────────────────────────────────────────────────────────────────────┐
  │ Opera Verbal Critic (Fresh Context Reviewer)                          │
  │ - Blank context (zero implementer reasoning history)                   │
  │ - Strict noise suppression & empirical failure hypothesis              │
  └───────────────────────────────────┬────────────────────────────────────┘
                                      │ Verdict: APPROVED or CHANGES_REQUESTED
                 ┌────────────────────┴────────────────────┐
                 ▼                                         ▼
            [APPROVED]                           [CHANGES_REQUESTED]
          Rebase Queue                         Implementer Refinement
                                               (Strict Max R = 2 Rounds)
```

### 2.2 Verbal Critic Noise Suppression (Opera Framework)
In long-horizon software engineering tasks, LLM critics introduce noise by evaluating superficial code formatting, speculating on untestable hypothetical edge cases, or hallucinating standard library API contracts. The **Opera** framework (Sept 2026) resolves this by enforcing two invariant critic mechanisms:
- **Reproduction Hypothesis Mandate:** Any critic objection asserting a logic regression must provide an empirical reproduction hypothesis or failing assertion that can be compiled and executed.
- **Grounding Filter:** The critic's observations are cross-checked against the AST symbol graph (and enforced deterministically via mechanical linters/CI sensors returning actionable `stderr` and fail-closed hook gates) to ensure that the critique pertains strictly to modified functions or their immediate callers, preventing review scope creep.

### 2.3 The Two-Round Review Ceiling ($R_{\text{max}} = 2$) and Convergence Boundaries
Test-time compute scaling research confirms that iterative refinement yields diminishing returns:
- **Round 1 ($R=1$):** Reviewer identifies concrete omissions, edge-case regressions, or boundary defects. Implementer provides either a scoped code fix or an empirical counter-proof.
- **Round 2 ($R=2$):** Reviewer re-evaluates the updated diff or counter-proof against test execution facts (gated by deterministic fail-closed lifecycle hooks—stage and subagent exit gates that block on error or timeout—and mechanical linters/CI sensors returning actionable `stderr`, using clean **Context Resets** with structured file-based handoff artifacts to avoid Context Anxiety). If objections remain unresolved, the patch is aborted with `FAILED_REVIEW` and rolled back.
- **Why $R \ge 3$ Fails:** In multi-turn debate benchmarks, rounds beyond $R=2$ show an exponential rise in agent sycophancy, oscillating edits, and cyclic argumentation that consumes inference budget without improving pass rates.

## 3. Direct Relevance to the Harness Plugin & Workflow
The workflow already enforces an independent adversarial Reviewer in a fresh context window ([`workflow.md:321-326`](../../../workflow.md#L321-L326))—matching Anthropic's GAN-inspired Generator-Evaluator separation ([*Harness Design for Long-Running Apps*](https://www.anthropic.com/engineering/harness-design-long-running-apps)) and Evaluator-Optimizer workflow ([*Building Effective Agents*](https://www.anthropic.com/engineering/building-effective-agents))—and caps the review resolution cycle at $R_{\text{max}} = 2$ ([`skills/verify-and-fix/SKILL.md:223-226`](../../../skills/verify-and-fix/SKILL.md#L223-L226)). Inference scaling research validates these structural choices and provides actionable optimizations:

1. **Validation of Blank Context Isolation:**
   Both Opera and Anthropic's Generator-Evaluator separation show that giving the Reviewer access to the Implementer's trajectory introduces confirmation bias and attention bleed, whereas verbal critics in isolated contexts with persistent note tracking improve long-horizon task completion and resolve rates by 8.9 to 15.0 percentage points across SWE-Bench Pro (note: OpenAI's July 2026 audit retracted SWE-bench Pro after finding ~30% broken tasks in the 731-task public split) and DeepSWE. The workflow's clean-context policy is empirically optimal.
2. **Empirical Grounding for Review Rejections:**
   [`workflow/roles/reviewer.md:47-52`](../../../workflow/roles/reviewer.md#L47-L52) now includes the empirical-critique rule requiring a concrete failing input and expected assertion failure / reproduction hypothesis for edge-case `CHANGES_REQUESTED` findings. On compatible runtimes, reinforce this deterministically outside the model via fail-closed lifecycle hooks (stage and subagent exit gates that block on error or timeout) and OpenAI's [mechanical linters and CI sensors returning actionable `stderr`](https://openai.com/index/harness-engineering/).
3. **PDR Fact Distillation & Context Resets:**
   When review findings are returned to the Implementer, the dispatcher should perform a clean **Context Reset** (per Anthropic's [*Harness Design for Long-Running Apps*](https://www.anthropic.com/engineering/harness-design-long-running-apps), combating Context Anxiety via structured file-based handoff artifacts) and pass structured, distilled facts (schema-enforced via native structured outputs across Anthropic, OpenAI, and Google; verified 2026-12-20) appended after static context rather than mutating raw multi-turn dialogue, preserving left-to-right prompt cache prefixes (Anthropic `tools → system → messages`, OpenAI and Google static-first prefix caching) and mitigating context rot/bloat.

## 4. Concrete Implementation Recommendations
- [x] **[`workflow/roles/reviewer.md:47-52`](../../../workflow/roles/reviewer.md#L47-L52):** Implemented the empirical-critique requirement forbidding speculative edge-case `CHANGES_REQUESTED` findings without a concrete failing input and expected assertion failure / reproduction hypothesis.
- [ ] **[`workflow/roles/implementer.md:20-40`](../../../workflow/roles/implementer.md#L20-L40):** Require that if an Implementer provides a counter-proof to the Reviewer, it must execute and pass the Reviewer's stated edge-case test case.
- [ ] **[`skills/verify-and-fix/scripts/decision_engine.py:4009`](../../../skills/verify-and-fix/scripts/decision_engine.py#L4009):** Extend automated Gate 1 path-boundary checks (`check_diff_boundary` already enforces file-level blast radius) with symbol-level critique scope checking (compatible with deterministic fail-closed lifecycle hooks and mechanical CI sensors returning actionable `stderr`) so Reviewer objections target only modified files and AST symbols within the work unit's blast radius ($\le 3$ files).

## 5. Comparative Trade-Offs

| Approach / Strategy | Strengths | Failure Modes / Costs | Recommended Context |
|---|---|---|---|
| **Intrinsic Self-Correction (Single Turn Prompting)** | Zero coordination overhead; minimal token cost. | **Severe degradation**; model hallucinates fixes and introduces subtle regressions. | Outdated; unsuitable for reliable software engineering. |
| **Unbounded Multi-Agent Debate ($R \ge 3$)** | Exhaustive dialogue; wide exploration. | Rapid token exhaustion; oscillating patches; sycophantic consensus around flawed logic. | Brainstorming; speculative architecture reviews. |
| **Grounded 2-Round Opera Gate (Current Workflow)** | High defect precision; objective execution verification; bounded inference compute. | May reject valid subjective style choices if ungrounded in deterministic tests. | **Automated defect verification and resolution workflows.** |
| **Trajectory-Guided MCTS Search (SWE-Replay)** | Maximizes exploration along high-value decision branches; recycles prior trials. | Higher implementation complexity; requires state snapshotting at every tool turn. | High-compute batch evaluation harnesses. |
