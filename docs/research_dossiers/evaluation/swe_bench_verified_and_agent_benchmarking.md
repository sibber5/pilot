# Benchmark Evolution & Anti-Contamination: SWE-bench-Live, SWE-bench Verified, and Delta Regression Gating

- **Source / Citation:** *"SWE-bench Goes Live!"*, NeurIPS 2025 Datasets and Benchmarks Track / [arXiv:2505.23419](https://arxiv.org/abs/2505.23419); OpenAI & SWE-bench Team, Aug 2024, *"SWE-bench Verified: Human-Validated Software Engineering Benchmark"*, [openai.com/index/swe-bench-verified/](https://openai.com/index/swe-bench-verified/); *"Beyond the Model: Demystifying Harness Effects in Software Engineering Agents"*, Sept 2026 / [arXiv:2609.32459](https://arxiv.org/abs/2609.32459)
- **Core Category:** Evaluation
- **Relevant Plugin Artifacts:** [`workflow.md:3`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L3), [`workflow.md:18-20`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L18-L20), [`workflow.md:130-134`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L130-L134), [`workflow.md:306-310`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L306-L310), [`workflow/protocols/safeguards_and_gates.md:12-24`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/safeguards_and_gates.md#L12-L24), [`skills/verify-and-fix/scripts/decision_engine.py:427-476`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py#L427-L476)

## 1. Executive Summary
The rapid capability jump in frontier coding models rendered static software engineering benchmarks obsolete. The original SWE-bench suffered from severe data contamination (training sets absorbing benchmark solutions), evaluation noise (brittle, over-specified internal unit tests), and platform constraints (Linux/Python monorepo bias). In 2025, Microsoft and the Shanghai AI Laboratory introduced **SWE-bench-Live** (*"SWE-bench Goes Live!"*, NeurIPS 2025, arXiv:2505.23419), introducing the automated `RepoLaunch` pipeline to continuously extract live GitHub issues, build isolated environments across multiple operating systems, and evaluate agents on uncontaminated real-world tasks. Concurrently, **SWE-bench Verified** (OpenAI) demonstrated that evaluating agents on real-world repositories requires decoupling behavioral requirements from internal implementation details and enforcing **Delta Regression Gating** ($\Delta \mathcal{F} = \emptyset$) to prevent pre-existing flaky tests from blocking valid resolutions.

## 2. Key Mechanisms and Principles

### 2.1 The Transition from Static Benchmarks to Dynamic Live Harnesses
The software engineering evaluation landscape underwent a generational shift:
- **Static Dataset Failure (SWE-bench Legacy):** Static benchmarks suffer from rapid memorization and test rot; models achieve inflated scores by recalling PR patch fragments without genuine problem-solving.
- **Dynamic Live Generation (SWE-bench-Live / RepoLaunch):** Automatically ingests newly closed GitHub PRs, generates Docker environments dynamically, extracts Fail-to-Pass (F2P) and Pass-to-Pass (P2P) suites, and benchmarks models against zero-leakage codebases.
- **Multi-Lingual & Multi-OS Architecture:** Extends benchmarking beyond Python into Go, Rust, C#, TypeScript, Java, and C++, evaluating real-world multi-language monorepos.

```
       LEGACY STATIC EVALUATION                      SWE-BENCH-LIVE CONTINUOUS PIPELINE
  ┌───────────────────────────────────┐        ┌───────────────────────────────────┐
  │ Static Benchmark Snapshot         │        │ Live Dynamic GitHub Stream        │
  ├───────────────────────────────────┤        ├───────────────────────────────────┤
  │ • Data contamination & memorization│ ──►    │ • Continuous RepoLaunch ingestion │
  │ • Overly narrow unit assertions   │        │ • Multi-language & Multi-OS       │
  │ • Brittle environment assumptions │        │ • Zero data leakage               │
  └───────────────────────────────────┘        └───────────────────────────────────┘
```

### 2.2 Delta Regression Gating (The Non-Regression Invariant)
In enterprise repositories, existing test suites frequently contain flaky, environmentally sensitive, or pre-existing failing tests. Enforcing a naive zero-failure rule ($\sum \text{Failures} == 0$) causes agents to fail valid fixes because an unrelated test timed out or lacked credentials.
- **Delta Gating Rule:**
  $$\text{Pass}_{\text{regression}} \iff \mathcal{F}_{\text{post-patch}} \setminus \mathcal{F}_{\text{baseline}} = \emptyset$$
  Where $\mathcal{F}_{\text{baseline}}$ is the set of test failures existing *before* applying the candidate patch, and $\mathcal{F}_{\text{post-patch}}$ is the set of failures *after* applying the patch. A candidate patch passes Gate 2 if and only if it introduces zero *new* regressions.

### 2.3 Implementation Decoupling in Test Verification
SWE-bench Verified research audits (e.g. OpenAI's audit of unresolved difficult tasks) demonstrated that 59.4% of audited problem instances contained material defects in task and test design, where legitimate agent fixes were penalized because historical unit tests were over-specified or asserted unmentioned private helper function names and internal class properties. Modern verification guidelines require:
- **Behavioral Assertions Only:** Tests must validate public interfaces (return values, status codes, thrown exceptions).
- **Zero Internal State Coupling:** Reproduction harnesses must not inspect private attributes (`_internal_cache`, `privateFields`).

## 3. Direct Relevance to the Harness Plugin & Workflow
The workflow currently incorporates SWE-bench dual-suite testing ([`workflow.md:18-20`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L18-L20)) and explicitly defines Delta Regression Gating in [`workflow.md:309-310`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L309-L310). Live benchmarking research directly validates the workflow's multi-language AST engine and provides key implementation directives:

1. **Validation of Multi-Language Pre-Indexing:**
   The workflow's native multi-language AST pre-indexer in `decision_engine.py` (supporting Python, C#, Java, Go, C, C++, TypeScript, JavaScript, Rust, Kotlin) directly aligns with SWE-bench-Live's multi-lingual requirements, eliminating the Python-only limitation of early coding agents.
2. **Automating Delta Regression Calculations in `decision_engine.py`:**
   Currently, the workflow specifies delta regression conceptually, but Gate 2 lacks a native CLI subcommand to subtract baseline failure sets. Adding `delta-test-gate` directly operationalizes SWE-bench Verified robustness.
3. **Behavioral Invariants for Synthesized Tests:**
   In Zero-Test mode, Verifiers authoring `.agent_harness/reproduce_<id>.<ext>` must be constrained to assert external contracts rather than private AST structures.

## 4. Concrete Implementation Recommendations
- [ ] **[`skills/verify-and-fix/scripts/decision_engine.py:427-476`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py#L427-L476):** Add a `delta-test-gate` subcommand that records pre-patch test failures in `.agent_harness/baseline_failures.json` and asserts $\mathcal{F}_{\text{post}} \setminus \mathcal{F}_{\text{pre}} == \emptyset$.
- [ ] **[`workflow/roles/verifier.md:30-45`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/verifier.md#L30-L45):** Instruct Verifiers: *"Author reproduction tests that assert public behavioral contracts. Do not assert internal helper methods or private AST structures."*
- [ ] **[`workflow/protocols/safeguards_and_gates.md:12-24`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/safeguards_and_gates.md#L12-L24):** Enforce strict timeout wrappers ($T_{\text{timeout}} = 120\text{s}$) to detect infinite loops or hung subprocesses introduced by candidate patches.

## 5. Comparative Trade-Offs

| Approach / Strategy | Strengths | Failure Modes / Costs | Recommended Context |
|---|---|---|---|
| **Static Synthetic Benchmarks (HumanEval)** | Instant evaluation; zero environment setup. | High memorization; saturated (95%+ pass); unreflective of real SWE. | Outdated; useless for modern agent harness evaluation. |
| **Raw Static SWE-bench (Legacy)** | Real GitHub PRs; established initial baseline. | Saturated/contaminated; over-specified internal tests; brittle environments. | Historical reference only. |
| **SWE-bench-Live & Verified (Current Workflow)** | Zero data leakage; multi-lingual/multi-OS; delta regression gating; objective behavioral criteria. | Requires dynamic Docker runtime or disciplined local worktree sandboxes. | **Autonomous software engineering evaluation and continuous verification.** |
| **Continuous Fuzzing in Production** | Detects real-world traffic anomalies. | High infrastructure cost; potential data corruption if unconstrained. | Live canary deployments; security penetration testing. |
