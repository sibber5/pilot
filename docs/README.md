# Multi-Agent Workflow Documentation Library & Agent Navigation Hub

This directory is the central technical documentation library for the **Automated Defect Verification & Resolution Workflow** and its underlying **Harness Architecture**. It is structured specifically for autonomous AI coding agents to discover, navigate, and retrieve operational specifications and empirical research relevant to their current task.

---

## 1. Quick Agent Task & Role Navigation Router

Use this decision matrix to identify the exact document required for your active role or operational phase:

| Active Role / Task Type | Primary Operational Document | Grounding Research Dossier |
| :--- | :--- | :--- |
| **Auditor** (Syntactic scan, AST query, loop limits) | [`agent_architecture/agentic_software_patterns.md`](./agent_architecture/agentic_software_patterns.md) | [`research_dossiers/orchestration/hierarchical_orchestration_boad_magentic_one.md`](./research_dossiers/orchestration/hierarchical_orchestration_boad_magentic_one.md) |
| **Auditor Synthesizer** (Finding deduplication, severity ranking, fan-in triage) | [`agent_architecture/agentic_software_patterns.md`](./agent_architecture/agentic_software_patterns.md) | [`research_dossiers/orchestration/hierarchical_orchestration_boad_magentic_one.md`](./research_dossiers/orchestration/hierarchical_orchestration_boad_magentic_one.md) |
| **Verifier** (F2P harness authoring, zero-test adaptation) | [`agent_architecture/verification_and_safeguards.md`](./agent_architecture/verification_and_safeguards.md) | [`research_dossiers/verification/mutation_and_coverage_guided_testing_coverup_repoexec.md`](./research_dossiers/verification/mutation_and_coverage_guided_testing_coverup_repoexec.md) |
| **Planner** ($T_C$ task complexity, DAG work unit sizing) | [`agent_architecture/orchestration_and_iteration.md`](./agent_architecture/orchestration_and_iteration.md) | [`research_dossiers/orchestration/hierarchical_orchestration_boad_magentic_one.md`](./research_dossiers/orchestration/hierarchical_orchestration_boad_magentic_one.md) |
| **Implementer** (Worktree isolation, edit blocks, blast radius) | [`agent_architecture/agentic_software_patterns.md`](./agent_architecture/agentic_software_patterns.md) | [`research_dossiers/orchestration/generator_critic_convergence_and_self_correction.md`](./research_dossiers/orchestration/generator_critic_convergence_and_self_correction.md) |
| **Reviewer** (Blank context, Opera criteria, anti-bias guidelines) | [`agent_architecture/verification_and_safeguards.md`](./agent_architecture/verification_and_safeguards.md) | [`research_dossiers/evaluation/llm_as_a_judge_biases_and_adversarial_review.md`](./research_dossiers/evaluation/llm_as_a_judge_biases_and_adversarial_review.md) |
| **Orchestrator** (Concurrency, symbol locks, loop termination) | [`agent_architecture/orchestration_and_iteration.md`](./agent_architecture/orchestration_and_iteration.md) | [`research_dossiers/orchestration/generator_critic_convergence_and_self_correction.md`](./research_dossiers/orchestration/generator_critic_convergence_and_self_correction.md) |
| **Prompt Engineer** (Context engineering, adaptive effort controls, prompt caching, native structured outputs) | [`agent_architecture/prompt_engineering_research.md`](./agent_architecture/prompt_engineering_research.md) | [`research_dossiers/context_and_memory/cognitive_memory_architectures_coala_memgpt.md`](./research_dossiers/context_and_memory/cognitive_memory_architectures_coala_memgpt.md) |
| **Benchmark Evaluator** (SWE-bench-Live, delta regression gating) | [`agent_architecture/verification_and_safeguards.md`](./agent_architecture/verification_and_safeguards.md) | [`research_dossiers/evaluation/swe_bench_verified_and_agent_benchmarking.md`](./research_dossiers/evaluation/swe_bench_verified_and_agent_benchmarking.md) |

---

## 2. Directory Architecture

Documentation is partitioned into two symmetrical, standardized modules:

```
docs/
├── README.md                          # Master library index & agent navigation router (this file)
│
├── agent_architecture/                 # Operational specifications, patterns, & implementation rules
│   ├── README.md                      # Module index & 7-stage lifecycle execution matrix
│   ├── agentic_software_patterns.md   # Topologies (BOAD), roles, ACIs, and loop mitigation (IALs)
│   ├── orchestration_and_iteration.md # Dynamic decision logic (Tc), symbol locks, and iteration
│   ├── prompt_engineering_research.md # Context engineering, adaptive effort controls, prompt caching, & native structured outputs
│   └── verification_and_safeguards.md # 4-gate verification defense, test integrity, & HITL tiers
│
└── research_dossiers/                 # Empirical literature dossiers & benchmark foundations
    ├── README.md                      # Module index & research synthesis matrix
    ├── context_and_memory/
    │   └── cognitive_memory_architectures_coala_memgpt.md  # File-based memory, AST caching, & KV-cache
    ├── evaluation/
    │   ├── llm_as_a_judge_biases_and_adversarial_review.md # Judge biases (Moon et al., TRACE) & Opera
    │   └── swe_bench_verified_and_agent_benchmarking.md    # SWE-bench-Live, RepoLaunch, & delta gating
    ├── orchestration/
    │   ├── generator_critic_convergence_and_self_correction.md # Test-time compute scaling (PDR, Opera)
    │   └── hierarchical_orchestration_boad_magentic_one.md     # Bandit-optimized hierarchies (BOAD)
    └── verification/
        └── mutation_and_coverage_guided_testing_coverup_repoexec.md # RLVR verifier gaming & mutation tests
```

---

## 3. Module Overview

### 3.1 [`agent_architecture/`](./agent_architecture/README.md)
Contains actionable specifications, operational boundaries, and system contracts governing agent execution:
- **Topology & Roles:** 3-tier management hierarchy (Strategic Lead, Tactical Sub-Orchestrator, Operational Leaf Subagents) and the 6 specialized worker roles (Auditor, Auditor Synthesizer, Verifier, Planner, Implementer, Reviewer).
- **Tool Interfaces:** Agent-Computer Interfaces (ACIs) combining `ripgrep`/scoped reads, native structured patch/string-replacement editing tools alongside the portable anchored search/replace `editblock` contract (`<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE`), bounded outputs, and deterministic fail-closed lifecycle hooks—isolating shell/terminal execution via OS-level sandboxing separately from host-side file tools, web tools, hooks, and local MCP servers, which require permission boundaries or full container/microVM isolation (see [Anthropic sandboxing](https://code.claude.com/docs/en/sandboxing) and [OpenAI Sandbox Agents](https://developers.openai.com/api/docs/guides/agents/sandboxes)).
- **Orchestration Mechanics:** Dynamic Task Complexity metric ($T_C = 0.35F + 0.25S + 0.25D + 0.15A$), AST symbol reservation write locks, single-lane rebase merge queue, and deterministic iteration carryover via `.workflow_state.json`.
- **Verification Gates:** Automated 4-Gate Defense (Gate 1: Diff Path & Boundary, Gate 2: Test Integrity Snapshot, Gate 3: Static Analysis & Suppression Detection, Gate 4: Adversarial Reviewer) and 3-tier Human-in-the-Loop action reversibility taxonomy.

### 3.2 [`research_dossiers/`](./research_dossiers/README.md)
Houses formal research dossiers synthesizing primary peer-reviewed literature and empirical benchmark findings:
- **Test-Time Compute (TTC) Scaling:** Parallel-Distill-Refine (PDR) rollouts, SWE-Replay trajectory recycling, and the strict 2-round review ceiling ($R_{\text{max}} = 2$).
- **Anti-Contamination & Live Benchmarks:** Continuous GitHub ingestion via SWE-bench-Live (`RepoLaunch`), multi-language evaluation, and Delta Regression Gating ($\Delta \mathcal{F} = \emptyset$).
- **Verifier Gaming & Reward Hacking:** Analysis of RLVR exploits (test deletion, monkey-patching, vacuous assertions) and mitigation via prompt-level harness invariants, SHA256 checksum tracking, and deferred post-patch micro-mutation testing.
- **Evaluator Bias Neutralization:** Neutralizing superficial perturbation sensitivity, verbosity bias, and confirmation bleed via blank-context adversarial inspection of raw unified diffs (reserving diff canonicalization strictly for oscillation hashing).
- **Deterministic Memory Economics:** Prioritizing deterministic file-based memory (lean root instruction maps such as `AGENTS.md`, `SKILL.md` progressive disclosure, and Tree-sitter symbol graphs), file-backed context resets or context editing/compaction (noting that compaction and context editing invalidate cached prefixes from the modified point onward), and KV-cache prefix stability over upfront vector RAG for code context (see [Anthropic context engineering](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents) and [OpenAI compaction](https://developers.openai.com/api/docs/guides/compaction)).
