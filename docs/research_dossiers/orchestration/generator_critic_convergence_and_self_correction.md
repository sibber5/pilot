# Generator-Critic Architecture, Test-Time Compute Scaling, and Convergence Limits: Opera, SWE-Replay, and RLVR

- **Source / Citation:** Kim et al., April 2026, *"Scaling Test-Time Compute for Agentic Coding"*, [arXiv:2604.16529](https://arxiv.org/abs/2604.16529); Ding & Zhang, Jan 2026, *"SWE-Replay: Efficient Test-Time Scaling for Software Engineering Agents"*, [arXiv:2601.22129](https://arxiv.org/abs/2601.22129); Mei et al., Sept 2026, *"Opera: A Verbal Critic Framework for Long-horizon Coding Agents"*, [arXiv:2609.33987](https://arxiv.org/abs/2609.33987); Yiyang Jin et al., June 2025, *"ReVeal: Self-Evolving Code Agents via Reliable Self-Verification"*, [arXiv:2506.11442](https://arxiv.org/abs/2506.11442)
- **Core Category:** Orchestration
- **Relevant Plugin Artifacts:** [`workflow.md:33`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L33), [`workflow.md:198-212`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L198-L212), [`workflow.md:315-321`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L315-L321), [`workflow/roles/reviewer.md:1-40`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/reviewer.md#L1-L40), [`workflow/roles/implementer.md:1-45`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/implementer.md#L1-L45), [`skills/verify-and-fix/SKILL.md:204-207`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/SKILL.md#L204-L207)

## 1. Executive Summary
The deployment of native reasoning models (featuring reinforcement-learned extended thinking tokens) alongside autonomous coding harnesses revolutionized code generation and repair. However, recent empirical evaluations demonstrate that scaling internal reasoning tokens alone cannot prevent policy degradation during multi-turn review cycles. Without extrinsic verification, models easily fall victim to **verifier gaming**, confirmation bias, and critique noise. Research on **Opera** (Sept 2026) and **Scaling Test-Time Compute for Agentic Coding** (Kim et al., April 2026) demonstrates that iterative generator-critic loops achieve maximum Pareto efficiency under strict test-time compute constraints: using structured verbal critics, trajectory rollouts conditioned on distilled summaries (Parallel-Distill-Refine), and hardstopping peer review at a two-round ceiling ($R_{\text{max}} = 2$). Permitting unbounded debate cycles ($R \ge 3$) causes severe regression drift, where agents debate cosmetic code styles, exhibit sycophantic convergence around flawed logic, or introduce spurious edge cases that degrade agent pass rates.

## 2. Key Mechanisms and Principles

### 2.1 The Test-Time Compute Scaling Paradigm for SWE Agents
Kim et al. (April 2026) and Ding & Zhang (Jan 2026) establish that optimizing agentic coding requires scaling test-time compute (TTC) externally across structured rollouts rather than forcing endless single-thread reasoning:
1. **Parallel-Distill-Refine (PDR):** Instead of passing raw, verbose error histories between implementer and reviewer turns, intermediate rollout trajectories are distilled into compact factual summaries (failed assertions, exact line numbers, compiler error codes). Subsequent refinement is conditioned strictly on these distilled facts.
2. **Trajectory Recycling (SWE-Replay):** Rather than sampling entire agent trajectories from scratch upon a test failure, the harness branches off the critical juncture (the specific edit block that failed), preserving pre-computed AST context and reducing test-time scaling computation cost by up to 17.4% (with up to 3.8% resolve rate gains).
3. **Internal Thinking vs. Extrinsic Oracles:** Reasoning models excel at hypothesis generation, but require deterministic execution environments (test runners, linters) to anchor their self-refinement.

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
- **Grounding Filter:** The critic's observations are cross-checked against the AST symbol graph to ensure that the critique pertains strictly to modified functions or their immediate callers, preventing review scope creep.

### 2.3 The Two-Round Review Ceiling ($R_{\text{max}} = 2$) and Convergence Boundaries
Test-time compute scaling research confirms that iterative refinement yields diminishing returns:
- **Round 1 ($R=1$):** Reviewer identifies concrete omissions, edge-case regressions, or boundary defects. Implementer provides either a scoped code fix or an empirical counter-proof.
- **Round 2 ($R=2$):** Reviewer re-evaluates the updated diff or counter-proof against test execution facts. If objections remain unresolved, the patch is aborted with `FAILED_REVIEW` and rolled back.
- **Why $R \ge 3$ Fails:** In multi-turn debate benchmarks, rounds beyond $R=2$ show an exponential rise in agent sycophancy, oscillating edits, and cyclic argumentation that consumes inference budget without improving pass rates.

## 3. Direct Relevance to the Harness Plugin & Workflow
The workflow already enforces an independent adversarial Reviewer in a fresh context window ([`workflow.md:315-321`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L315-L321)) and caps the review resolution cycle at $R_{\text{max}} = 2$ ([`skills/verify-and-fix/SKILL.md:204-207`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/SKILL.md#L204-L207)). Inference scaling research validates these structural choices and provides actionable optimizations:

1. **Validation of Blank Context Isolation:**
   Opera proves that giving the Reviewer access to the Implementer's trajectory introduces confirmation bias and attention bleed, whereas verbal critics with persistent note tracking improve long-horizon task completion and resolve rates by 8.9 to 15.0 percentage points across SWE-Bench Pro and DeepSWE. The workflow's clean-context policy is empirically optimal.
2. **Empirical Grounding for Review Rejections:**
   Currently, [`workflow/roles/reviewer.md:1-40`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/reviewer.md#L1-L40) permits the Reviewer to reject patches based on textual assertions. Conforming to Opera requires that every `CHANGES_REQUESTED` finding include an executable test assertion.
3. **PDR Fact Distillation:**
   When review findings are returned to the Implementer, the dispatcher should pass structured, distilled facts rather than raw multi-turn dialogue, preserving prompt cache prefixes and preventing context bloat.

## 4. Concrete Implementation Recommendations
- [ ] **[`workflow/roles/reviewer.md:15-35`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/reviewer.md#L15-L35):** Mandate that every Reviewer finding in `findings` include a concrete `<reproduction_test_case>` or assertion snippet, forbidding speculative conceptual rejections.
- [ ] **[`workflow/roles/implementer.md:20-40`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/implementer.md#L20-L40):** Require that if an Implementer provides a counter-proof to the Reviewer, it must execute and pass the Reviewer's stated edge-case test case.
- [ ] **[`skills/verify-and-fix/scripts/decision_engine.py:530-605`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py#L530-L605):** Add an automated gate checking that Reviewer objections target only files and AST symbols within the work unit's blast radius ($\le 3$ files).

## 5. Comparative Trade-Offs

| Approach / Strategy | Strengths | Failure Modes / Costs | Recommended Context |
|---|---|---|---|
| **Intrinsic Self-Correction (Single Turn Prompting)** | Zero coordination overhead; minimal token cost. | **Severe degradation**; model hallucinates fixes and introduces subtle regressions. | Outdated; unsuitable for reliable software engineering. |
| **Unbounded Multi-Agent Debate ($R \ge 3$)** | Exhaustive dialogue; wide exploration. | Rapid token exhaustion; oscillating patches; sycophantic consensus around flawed logic. | Brainstorming; speculative architecture reviews. |
| **Grounded 2-Round Opera Gate (Current Workflow)** | High defect precision; objective execution verification; bounded inference compute. | May reject valid subjective style choices if ungrounded in deterministic tests. | **Automated defect verification and resolution workflows.** |
| **Trajectory-Guided MCTS Search (SWE-Replay)** | Maximizes exploration along high-value decision branches; recycles prior trials. | Higher implementation complexity; requires state snapshotting at every tool turn. | High-compute batch evaluation harnesses. |
