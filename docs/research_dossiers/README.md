# Research Dossiers & Empirical Foundations Index

This directory houses structured research dossiers, empirical benchmarks, and academic literature analyses that directly ground the **Automated Defect Verification & Resolution Workflow** (`workflow.md`) and the **Harness Plugin** implementation (`skills/verify-and-fix/`, `agents/`, `workflow/`). For operational specifications, prompt contracts, and role definitions, see the [`../agent_architecture/`](../agent_architecture/README.md) module; for the top-level documentation router, see [`../README.md`](../README.md).

Every dossier synthesizes high-signal primary literature (peer-reviewed arXiv preprints, NeurIPS/ICLR proceedings, and frontier lab technical reports from Microsoft Research, Shanghai AI Lab, OpenAI, Anthropic, and Google DeepMind). Generic agent frameworks have been systematically replaced by modern **Model + Harness** co-design specifications.

---

## 1. Research Dossiers Directory

### 1.1 Multi-Agent Orchestration & Control Flow
- [`hierarchical_orchestration_boad_magentic_one.md`](./orchestration/hierarchical_orchestration_boad_magentic_one.md):
  - **Primary Sources:** BOAD (Xu et al., ICLR 2026, [arXiv:2512.23631](https://arxiv.org/abs/2512.23631)); *Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents — A Source-Code Study of Eleven Systems* (Barbaste et al., Sept 2026, [arXiv:2609.00006](https://arxiv.org/abs/2609.00006)); *Scaling Inference-Time Compute with Teams of Coding Agents* (Samway et al., Oct 2026, [arXiv:2610.17471](https://arxiv.org/abs/2610.17471)).
  - **Plugin Components Informed:** [`workflow.md:8-11`](../../workflow.md#L8-L11), [`workflow/roles/sub_orchestrator.md`](../../workflow/roles/sub_orchestrator.md), [`workflow/protocols/decision_logic.md:24-70`](../../workflow/protocols/decision_logic.md#L24-L70), [`skills/verify-and-fix/SKILL.md:131-140`](../../skills/verify-and-fix/SKILL.md#L131-L140).
  - **Key Focus:** Hierarchical topology optimization, "Model + Harness" co-design, empirical progress ledgers, and bandit-sized sub-orchestrators.
- [`generator_critic_convergence_and_self_correction.md`](./orchestration/generator_critic_convergence_and_self_correction.md):
  - **Primary Sources:** *Scaling Test-Time Compute for Agentic Coding* (Kim et al., April 2026, [arXiv:2604.16529](https://arxiv.org/abs/2604.16529)); *SWE-Replay: Efficient Test-Time Scaling for Software Engineering Agents* (Ding & Zhang, Jan 2026, [arXiv:2601.22129](https://arxiv.org/abs/2601.22129)); *Opera: A Verbal Critic Framework for Long-horizon Coding Agents* (Sept 2026, [arXiv:2609.33987](https://arxiv.org/abs/2609.33987)); *ReVeal* (arXiv:2506.11442).
  - **Plugin Components Informed:** [`workflow.md:33, 198-212, 315-321`](../../workflow.md#L33), [`workflow/roles/reviewer.md`](../../workflow/roles/reviewer.md), [`workflow/roles/implementer.md`](../../workflow/roles/implementer.md), [`skills/verify-and-fix/SKILL.md:204-207`](../../skills/verify-and-fix/SKILL.md#L204-L207).
  - **Key Focus:** Test-time compute (TTC) scaling, Parallel-Distill-Refine (PDR), verbal critic noise suppression, and the 2-round review ceiling ($R_{\text{max}} = 2$).

### 1.2 Context Engineering & State Persistence
- [`cognitive_memory_architectures_coala_memgpt.md`](./context_and_memory/cognitive_memory_architectures_coala_memgpt.md):
  - **Primary Sources:** *Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents — A Source-Code Study of Eleven Systems* (Barbaste et al., Sept 2026, [arXiv:2609.00006](https://arxiv.org/abs/2609.00006)); *Harness Engineering for Software Engineering via Modular Executable Dev-Primitives* (Oct 2026, [arXiv:2610.07832](https://arxiv.org/abs/2610.07832)); Anthropic Prompt Caching Specifications.
  - **Plugin Components Informed:** [`workflow.md:35, 257-274`](../../workflow.md#L35), [`workflow/protocols/iteration_model.md:40-65`](../../workflow/protocols/iteration_model.md#L40-L65), [`skills/verify-and-fix/scripts/decision_engine.py:328-420`](../../skills/verify-and-fix/scripts/decision_engine.py#L328-L420), `.workflow_state.json`.
  - **Key Focus:** Rejection of vector DBs in favor of deterministic file-based memory (`AGENTS.md`), AST-indexed file subgraphs, KV-cache byte-order prefix stability, and Unverified Tombstone Registries.

### 1.3 Automated Verification, Tool Use, & Efficacy
- [`mutation_and_coverage_guided_testing_coverup_repoexec.md`](./verification/mutation_and_coverage_guided_testing_coverup_repoexec.md):
  - **Primary Sources:** *LLMs Gaming Verifiers: RLVR can Lead to Reward Hacking* (Helff et al., 2026, [arXiv:2604.15149](https://arxiv.org/abs/2604.15149)); *ReVeal: Self-Evolving Code Agents via Reliable Self-Verification* (Jin et al., 2025, [arXiv:2506.11442](https://arxiv.org/abs/2506.11442)); *Agent-RLVR: Training Software Engineering Agents via Guidance and Environment Rewards* (Da et al., 2025, [arXiv:2506.11425](https://arxiv.org/abs/2506.11425)); *MutGen: Mutation-Guided Unit Test Generation with a Large Language Model* (Wang et al., 2025/2026, [arXiv:2506.02954](https://arxiv.org/abs/2506.02954) / IEEE TSE); *CoverUp: Coverage-Guided LLM-Based Test Generation* (Pizzorno & Berger 2024, [arXiv:2403.16218](https://arxiv.org/abs/2403.16218)).
  - **Plugin Components Informed:** [`workflow.md:18-20, 127-135, 165-178`](../../workflow.md#L18-L20), [`workflow/roles/verifier.md`](../../workflow/roles/verifier.md), [`skills/verify-and-fix/SKILL.md:120-125`](../../skills/verify-and-fix/SKILL.md#L120-L125), [`workflow/protocols/safeguards_and_gates.md:15-50`](../../workflow/protocols/safeguards_and_gates.md#L15-L50).
  - **Key Focus:** Countering RLVR verifier gaming (test file tampering, assertion deletion), zero-test codebase adaptation, micro-mutation sensitivity validation, and cryptographic test integrity snapshotting.

### 1.4 Agent Evaluation & Harness Benchmarking
- [`llm_as_a_judge_biases_and_adversarial_review.md`](./evaluation/llm_as_a_judge_biases_and_adversarial_review.md):
  - **Primary Sources:** *Don't Judge Code by Its Cover: Exploring Biases in LLM Judges for Code Evaluation* (Moon et al., 2025, [arXiv:2505.16222](https://arxiv.org/abs/2505.16222)); *Bias in the Loop: Auditing LLM-as-a-Judge for Software Engineering* (April 2026, [arXiv:2604.16790](https://arxiv.org/abs/2604.16790)); *Opera: A Verbal Critic Framework* (Sept 2026, [arXiv:2609.33987](https://arxiv.org/abs/2609.33987)); *Comparing Developer and LLM Biases in Code Evaluation (TRACE)* (2026, [arXiv:2603.24586](https://arxiv.org/abs/2603.24586)).
  - **Plugin Components Informed:** [`workflow.md:33, 144-147, 198-212, 315-321`](../../workflow.md#L33), [`workflow/roles/reviewer.md`](../../workflow/roles/reviewer.md), [`skills/verify-and-fix/SKILL.md:172-203`](../../skills/verify-and-fix/SKILL.md#L172-L203).
  - **Key Focus:** Code review distortion vectors (superficial text variation, verbosity skew, confirmation bleed), blank-context adversarial inspection, and CDATA input encapsulation.
- [`swe_bench_verified_and_agent_benchmarking.md`](./evaluation/swe_bench_verified_and_agent_benchmarking.md):
  - **Primary Sources:** *SWE-bench Goes Live!* (NeurIPS 2025 Datasets and Benchmarks Track, Microsoft / Shanghai AI Lab, [arXiv:2505.23419](https://arxiv.org/abs/2505.23419)); *SWE-bench Verified* (OpenAI, Aug 2024); *Beyond the Model: Demystifying Harness Effects in Software Engineering Agents* (Sept 2026, [arXiv:2609.32459](https://arxiv.org/abs/2609.32459)).
  - **Plugin Components Informed:** [`workflow.md:3, 18-20, 130-134, 306-310`](../../workflow.md#L3), [`workflow/protocols/safeguards_and_gates.md:15-35`](../../workflow/protocols/safeguards_and_gates.md#L15-L35), [`skills/verify-and-fix/scripts/decision_engine.py:427-476`](../../skills/verify-and-fix/scripts/decision_engine.py#L427-L476).
  - **Key Focus:** Superseding static contaminated benchmarks with live dynamic GitHub pipelines (`RepoLaunch`), multi-lingual evaluation, and Delta Regression Gating ($\Delta \mathcal{F} = \emptyset$).

---

## 2. Research Delta Matrix: Outdated Paradigms vs. Modern Harness Consensus

| Architectural Domain | Outdated Paradigm (Removed / Deprecated) | Modern State-of-the-Art | Primary Grounding Sources | Concrete Plugin Impact |
|---|---|---|---|---|
| **Harness Architecture** | Monolithic bots or generic agent frameworks (LangChain, AutoGen, CrewAI). | **Model + Harness co-design**: Hand-rolled async loops, Tree-sitter AST indexers, isolated Git worktrees. | *Harness Engineering* (Barbaste et al., 2026); *Beyond the Model* (2026) | Replaced framework dependencies with self-contained Python CLI (`decision_engine.py`) and subagents. |
| **Multi-Agent Scaling** | Flat collaborative swarms with unconstrained chat channels. | **Bandit-Optimized Hierarchies (BOAD)** and structured inference-time compute allocation. | BOAD (ICLR 2026); *Scaling Inference-Time Compute* (Oct 2026) | Validates Sub-Orchestrator activation on decoupled modules ($D \ge 2$) and dynamic planning bypass ($T_C < 1.5$). |
| **Self-Correction & Critique** | Unassisted LLM self-reflection (Reflexion, Self-Refine) or endless multi-agent debate. | **Extrinsically Grounded RLVR Oracles** paired with verbal critics (Opera) and PDR test-time scaling. | *Opera* (2026); *Scaling Test-Time Compute for Agentic Coding* (April 2026); *SWE-Replay* (Jan 2026) | Enforces hardstop 2-round review ceiling ($R_{\text{max}} = 2$) and requires empirical test cases for review findings. |
| **Agent Memory** | RAG over vector embeddings (Chroma, LangChain VectorStores). | **Deterministic File-Based Memory**: `AGENTS.md`, Tree-sitter symbol graphs, state delta compaction. | *Harness Engineering* (Barbaste et al., 2026); Anthropic Prompt Caching Specifications | Abandoned vector databases; uses mtime-cached AST JSON and tombstone hash registries. |
| **Test Verification** | Unchecked LLM test generation relying on exit codes (`exit 1` $\rightarrow$ `exit 0`). | **Micro-Mutation Testing & Verifier Gaming Protection**: Pre/post SHA256 checksums, mutant killing checks. | *LLMs Gaming Verifiers* (Helff et al., 2026); *ReVeal* (Jin et al., 2025); MutGen (Wang et al., 2025/2026, [arXiv:2506.02954](https://arxiv.org/abs/2506.02954)) | Requires synthesized reproduction scripts in `.agent_harness/` to pass mutation checks. |
| **Benchmark Validation** | Static SWE-bench snapshots (prone to contamination and over-specified tests). | **SWE-bench-Live (`RepoLaunch`)** and human-verified delta regression suites. | *SWE-bench Goes Live!* (NeurIPS 2025); *SWE-bench Verified* (OpenAI 2024) | Implements Delta Regression Gating ($\Delta \mathcal{F} = \emptyset$) to prevent false rejections on legacy suites. |
