# Benchmark Evolution & Anti-Contamination: SWE-bench-Live, SWE-bench Verified, and Delta Regression Gating

- **Source / Citation:** *"SWE-bench Goes Live!"*, NeurIPS 2025 Datasets and Benchmarks Track / [arXiv:2505.23419](https://arxiv.org/abs/2505.23419); OpenAI & SWE-bench Team, Aug 2024, *"SWE-bench Verified: Human-Validated Software Engineering Benchmark"*, [openai.com/index/swe-bench-verified/](https://openai.com/index/swe-bench-verified/); OpenAI, Feb 2026, *"Why SWE-bench Verified no longer measures frontier coding capabilities"* (openai.com; verified `2026-12-20`); OpenAI, July 2026, *"Separating signal from noise in coding evaluations"* (openai.com; verified `2026-12-20`); *"Beyond the Model: Demystifying Harness Effects in Software Engineering Agents"*, Sept 2026 / [arXiv:2609.32459](https://arxiv.org/abs/2609.32459); Anthropic, *"Demystifying Evals for AI Agents"*, [anthropic.com/engineering/demystifying-evals-for-ai-agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents) (verified `2026-12-20`); OpenAI, *"Evals"*, [developers.openai.com/api/docs/guides/evals](https://developers.openai.com/api/docs/guides/evals) (verified `2026-12-20`)
- **Core Category:** Evaluation
- **Relevant Plugin Artifacts:** [`workflow.md:3`](../../../workflow.md#L3), [`workflow.md:18-20`](../../../workflow.md#L18-L20), [`workflow.md:130-134`](../../../workflow.md#L130-L134), [`workflow.md:306-310`](../../../workflow.md#L306-L310), [`workflow/protocols/safeguards_and_gates.md:12-24`](../../../workflow/protocols/safeguards_and_gates.md#L12-L24), [`skills/verify-and-fix/scripts/decision_engine.py:427-476`](../../../skills/verify-and-fix/scripts/decision_engine.py#L427-L476)

## 1. Executive Summary
The rapid capability jump in frontier coding models rendered static software engineering benchmarks obsolete. The original SWE-bench suffered from severe data contamination (training sets absorbing benchmark solutions), evaluation noise (brittle, over-specified internal unit tests), and platform constraints (Linux/Python monorepo bias). In 2025, Microsoft and the Shanghai AI Laboratory introduced **SWE-bench-Live** (*"SWE-bench Goes Live!"*, NeurIPS 2025, arXiv:2505.23419), introducing the automated `RepoLaunch` pipeline to continuously extract live GitHub issues, build isolated environments across multiple operating systems, and evaluate agents on uncontaminated real-world tasks. Concurrently, the historical **SWE-bench Verified** effort (OpenAI, Aug 2024) and subsequent evaluations demonstrated that grading agents on real-world repositories requires decoupling behavioral requirements from internal implementation details and enforcing **Delta Regression Gating** ($\Delta \mathcal{F} = \emptyset$) to prevent pre-existing flaky tests from blocking valid resolutions. However, OpenAI formally stopped reporting **SWE-bench Verified** scores in Feb 2026 due to training-data contamination and material test/task defects (59.4% of 138 audited difficult tasks), and subsequently retracted its **SWE-bench Pro** recommendation in July 2026 (~30% broken tasks in the 731-task public split). Both are now treated as historical lessons rather than active frontier ranking benchmarks (verified `2026-12-20`).

Modern agent evaluation guidance reinforces this shift away from static external leaderboards toward repository-native verification loops. Following the sunsetting of OpenAI's hosted Evals dashboard, OpenAI recommends **code-native, repository-owned eval suites** combining execution trace capture, error analysis, and automated pass/fail LLM judges/monitors. Complementing this, Anthropic's *"Demystifying Evals for AI Agents"* advocates **Evaluation-Driven Development (EDD)**, explicitly separating **capability evals** (hard tasks for climbing the mountain) from **regression evals** (near-100% guards), tracking non-determinism via **`pass@k`** vs. **`pass^k`**, combining **3 grader types** (code-based, model-based/LLM, and human calibration/spot-check), and **inspecting raw transcripts** rather than blindly trusting aggregate pass rates (verified `2026-12-20`).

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
OpenAI's Feb 2026 audit of SWE-bench Verified (138 unresolved difficult tasks, 27.6% of the 500-task set) demonstrated that 59.4% of audited problem instances contained material defects in task and test design, where legitimate agent fixes were penalized because historical unit tests were over-specified or asserted unmentioned private helper function names and internal class properties. In July 2026, OpenAI reported similar structural failure modes in SWE-bench Pro's 731-task public split (27.4% automated, 34.1% human-reviewed defect rate, including overly strict tests and underspecified prompts), leading OpenAI to retract its SWE-bench Pro recommendation as well. Modern verification guidelines require:
- **Behavioral Assertions Only:** Tests must validate public interfaces (return values, status codes, thrown exceptions).
- **Zero Internal State Coupling:** Reproduction harnesses must not inspect private attributes (`_internal_cache`, `privateFields`).

### 2.4 Code-Native Eval Architecture, Blended Graders, and Trial Metrics
Authoritative industry guidance from Anthropic (*"Demystifying Evals for AI Agents"*) and OpenAI (*"Evals"*) formalizes how teams operate reliable agent evaluations outside brittle third-party leaderboards (verified `2026-12-20`):
- **Capability Evals vs. Regression Evals (Anthropic):** Separate *capability evals* (challenging tasks with room to climb the mountain as agent performance improves) from *regression evals* (near-100% pass-rate guards ensuring established behaviors do not backslide, directly reinforcing Delta Regression Gating).
- **Non-Determinism Metrics — `pass@k` vs. `pass^k` (Anthropic):** Because agent runs are stochastic, report **`pass@k`** (probability of $\ge 1$ success across $k$ trials, suited for discovery/solving workflows) separately from **`pass^k`** (probability that *all* $k$ trials succeed, suited for reliability-critical invariants where consistency matters on every run).
- **Three Blended Grader Types (Anthropic):** Combine (1) **code-based graders** (deterministic unit tests, static checks, exit codes, delta-failure diffs), (2) **model-based/LLM graders** (rubric-driven judges and pass/fail monitors for semantic behavior and trace quality), and (3) **human calibration/spot-checks** (periodic expert review to catch grader drift and mis-specified tasks).
- **Evaluation-Driven Development (EDD) & Raw Transcript Inspection (Anthropic):** Author evals *before* iterating on prompts or harnesses to define success objectively, and **inspect raw transcripts** regularly rather than blindly trusting aggregate pass rates (which hide flaky assertions, task defects, and reward hacking).
- **Code-Native, Repository-Owned Eval Suites & Trace Grading (OpenAI):** Following the sunsetting of OpenAI's hosted Evals dashboard, teams favor **code-native, repository-owned eval suites** versioned alongside source code, paired with **execution trace capture**, systematic **error analysis**, and **automated pass/fail LLM judges/monitors**.

## 3. Direct Relevance to the Harness Plugin & Workflow
The workflow currently incorporates SWE-bench dual-suite testing ([`workflow.md:18-20`](../../../workflow.md#L18-L20)) and explicitly defines Delta Regression Gating in [`workflow.md:309-310`](../../../workflow.md#L309-L310). Live benchmarking research directly validates the workflow's multi-language AST engine and provides key implementation directives:

1. **Validation of Multi-Language Pre-Indexing:**
   The workflow's native multi-language AST pre-indexer in `decision_engine.py` (supporting Python, C#, Java, Go, C, C++, TypeScript, JavaScript, Rust, Kotlin) directly aligns with SWE-bench-Live's multi-lingual requirements, eliminating the Python-only limitation of early coding agents.
2. **Automating Delta Regression Calculations in `decision_engine.py`:**
   Currently, the workflow specifies delta regression conceptually, but Gate 2 lacks a native CLI subcommand to subtract baseline failure sets. Adding `delta-test-gate` directly operationalizes delta regression gating robustness.
3. **Behavioral Invariants for Synthesized Tests:**
   In Zero-Test mode, Verifiers authoring `.agent_harness/reproduce_<id>.<ext>` must be constrained to assert external contracts rather than private AST structures.
4. **Capability vs. Regression Separation & EDD (`pass@k` / `pass^k`):**
   Following Anthropic's *"Demystifying Evals for AI Agents"*, defect-reproduction harnesses in `.agent_harness/` act as **Evaluation-Driven Development (EDD)** specs authored before patches: newly targeted bugs behave as *capability evals* (often tracked with **`pass@k`** when exploring fixes), while established baseline suites act as *regression evals* requiring near-100% pass rates and **`pass^k`** reliability across repeated runs.
5. **Code-Native Repo-Owned Eval Suites, Blended Graders & Trace Audits:**
   Aligned with OpenAI's transition from its sunsetted hosted Evals dashboard to **code-native, repository-owned eval suites**, the workflow keeps verification artifacts inside the repository (`.agent_harness/`), blends **3 grader types** (code-based Gate 1–2 execution checks, model-based/LLM judges in Gate 4 review, and human calibration/spot-checks at Tier 3 sign-off), and captures raw execution traces/transcripts for error analysis rather than blindly trusting aggregate pass rates.

## 4. Concrete Implementation Recommendations
- [ ] **[`skills/verify-and-fix/scripts/decision_engine.py:427-476`](../../../skills/verify-and-fix/scripts/decision_engine.py#L427-L476):** Add a `delta-test-gate` subcommand that records pre-patch test failures in `.agent_harness/baseline_failures.json` and asserts $\mathcal{F}_{\text{post}} \setminus \mathcal{F}_{\text{pre}} == \emptyset$.
- [ ] **[`workflow/roles/verifier.md:30-45`](../../../workflow/roles/verifier.md#L30-L45):** Instruct Verifiers: *"Author reproduction tests that assert public behavioral contracts. Do not assert internal helper methods or private AST structures."*
- [ ] **[`workflow/protocols/safeguards_and_gates.md:12-24`](../../../workflow/protocols/safeguards_and_gates.md#L12-L24):** Enforce strict timeout wrappers ($T_{\text{timeout}} = 120\text{s}$) to detect infinite loops or hung subprocesses introduced by candidate patches.

## 5. Comparative Trade-Offs

| Approach / Strategy | Strengths | Failure Modes / Costs | Recommended Context |
|---|---|---|---|
| **Static Synthetic Benchmarks (HumanEval)** | Instant evaluation; zero environment setup. | High memorization; saturated (95%+ pass); unreflective of real SWE. | Outdated; useless for modern agent harness evaluation. |
| **Raw Static SWE-bench (Legacy)** | Real GitHub PRs; established initial baseline. | Saturated/contaminated; over-specified internal tests; brittle environments. | Historical reference only. |
| **SWE-bench Verified (Aug 2024; Retired by OpenAI Feb 2026)** | Human-validated 500-task subset; surfaced behavioral decoupling lessons. | Training-data contamination/memorization; 59.4% defect rate in 138 audited difficult tasks; OpenAI stopped reporting scores (Feb 2026) and later retracted its SWE-bench Pro recommendation (July 2026, ~30% broken). | Historical reference only; do not use for frontier ranking. |
| **SWE-bench-Live & Delta Regression Gating (Current Workflow)** | Dynamic live ingestion (`RepoLaunch`), contamination-resistant; multi-lingual/multi-OS; delta regression gating; objective behavioral criteria. | Requires dynamic Docker runtime or disciplined local worktree sandboxes. | **Autonomous software engineering evaluation and continuous verification.** |
| **Code-Native Repo-Owned Eval Suites (`pass@k` / `pass^k`, Blended Graders)** | Versioned in-repo after hosted dashboard sunsetting (OpenAI); separates capability vs. regression evals (Anthropic EDD); blends code-based, model-based/LLM judge, and human calibration graders; tracks non-determinism (`pass@k` vs. `pass^k`) with trace/transcript inspection. | Requires disciplined rubric calibration, trace storage, and periodic human spot-checks to prevent grader drift or blind reliance on aggregate pass rates. | **Primary production standard for ongoing agent harness and workflow evaluation.** |
| **Continuous Fuzzing in Production** | Detects real-world traffic anomalies. | High infrastructure cost; potential data corruption if unconstrained. | Live canary deployments; security penetration testing. |
