# Architectural Recommendations for the Automated Defect Verification & Resolution Plugin

- **Target Component:** Automated Defect Verification & Resolution Harness Plugin (`verify-and-fix`)
- **Document Status:** Production Architectural Specification
- **Author:** Principal AI Systems Researcher & Senior Agentic Architect
- **Grounding Literature:** [`docs/research_dossiers/`](file:///C:/Users/ghass/Desktop/workflow-setup/docs/research_dossiers/README.md) (BOAD ICLR 2026, *Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents* Sept 2026, *Scaling Test-Time Compute for Agentic Coding* April 2026, *SWE-Replay* Jan 2026, *Opera* Sept 2026, *SWE-bench-Live* NeurIPS 2025, MutGen IEEE TSE, *ReVeal*, *Agent-RLVR*, *Don't Judge Code by Its Cover* 2025, *TRACE* 2026)

---

## 1. Executive Summary & Context

The **Automated Defect Verification & Resolution Workflow** ([`workflow.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md)) and its multi-harness plugin implementation ([`skills/verify-and-fix/SKILL.md`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/SKILL.md), [`agents/`](file:///C:/Users/ghass/Desktop/workflow-setup/agents/), [`workflow/roles/`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/), [`workflow/protocols/`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/), [`decision_engine.py`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py)) provide an autonomous, research-grounded pipeline for software quality engineering. The system decouples passive discovery from empirical verification, gates planning via task complexity metrics ($T_C$), enforces worktree-isolated patching within strict blast-radius bounds ($\le 3$ files, $\le 5$ symbols), and screens candidate diffs through a 4-gate verification pipeline.

Recent frontier evaluations across autonomous coding benchmarks (SWE-bench-Live, SWE-bench Verified, RepoExec, DeepSWE, SWE-Bench Pro) and agentic systems research highlight critical points where production agent workflows frequently stumble:
1. **Synthesized Test Vacuity in Zero-Test Repositories:** Agents generating standalone test harnesses (`.agent_harness/reproduce_<id>.<ext>`) often write vacuous assertions or leak the expected patch into the test premise, creating false positives.
2. **Unverified Agent Self-Reporting in Hierarchies:** Child agents reporting completion to supervisors often emit optimistic textual summaries without verifiable execution receipts.
3. **LLM-as-a-Judge Biases in Code Review:** Evaluator models exhibit strong verbosity and superficial formatting biases, occasionally rejecting minimal, optimal fixes in favor of bloated scaffolding.
4. **State Degradation across Iteration Rounds:** Multi-round iterations ($X \ge 3$) accumulate state bloat unless structured according to deterministic file-based memory hierarchies (working state, episodic delta, and semantic structural memory).
5. **Flaky Test Rejections on Legacy Codebases:** Absolute test suite passing criteria cause valid patches to be discarded when pre-existing, unrelated test failures exist in legacy repositories.

This specification details **six prioritized architectural enhancements** for the plugin to harden reliability, eliminate subtle failure modes, and maximize task resolution rates across all supported execution environments.

---

## 2. Prioritized Architectural Recommendations

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│                               ARCHITECTURAL ROADMAP OVERVIEW                                     │
│                                                                                                  │
│   ┌────────────────────────────────────────────────────────┐                                     │
│   │ [P0] Micro-Mutation Sanity Check for Zero-Test Harnesses│ ──► Solves Vacuous Assertions       │
│   └────────────────────────────────────────────────────────┘                                     │
│   ┌────────────────────────────────────────────────────────┐                                     │
│   │ [P0] Empirical Execution Receipts in Sub-Orchestrator   │ ──► Enforces Progress Ledger        │
│   └────────────────────────────────────────────────────────┘                                     │
│   ┌────────────────────────────────────────────────────────┐                                     │
│   │ [P1] Reviewer Anti-Verbosity & Objective Rubrics       │ ──► Eliminates LLM Judge Biases     │
│   └────────────────────────────────────────────────────────┘                                     │
│   ┌────────────────────────────────────────────────────────┐                                     │
│   │ [P1] Deterministic Memory Tiering & State Compaction   │ ──► Prevents Iteration Context Rot  │
│   └────────────────────────────────────────────────────────┘                                     │
│   ┌────────────────────────────────────────────────────────┐                                     │
│   │ [P2] Automated Delta Regression Gating in Gate 2       │ ──► Prevents Legacy Flakiness Halts │
│   └────────────────────────────────────────────────────────┘                                     │
│   ┌────────────────────────────────────────────────────────┐                                     │
│   │ [P2] Budget-Aware Dynamic Pool Sizing Clamps           │ ──► Prevents Host/Budget Exhaustion │
│   └────────────────────────────────────────────────────────┘                                     │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘
```

---

### 2.1 [P0] Micro-Mutation Sanity Check for In-Situ Synthesized Test Harnesses

#### Target Files & Artifacts
- [`skills/verify-and-fix/scripts/decision_engine.py:427-476`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py#L427-L476)
- [`workflow/roles/verifier.md:30-55`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/verifier.md#L30-L55)
- [`agents/verifier.agent.md:35-55`](file:///C:/Users/ghass/Desktop/workflow-setup/agents/verifier.agent.md#L35-L55)
- [`skills/verify-and-fix/SKILL.md:120-125`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/SKILL.md#L120-L125)

#### Grounding Research
- *LLMs Gaming Verifiers: RLVR can Lead to Reward Hacking* (Helff et al., April 2026, [arXiv:2604.15149](https://arxiv.org/abs/2604.15149)); *ReVeal: Self-Evolving Code Agents via Reliable Self-Verification* (Jin et al., June 2025, [arXiv:2506.11442](https://arxiv.org/abs/2506.11442)); [`docs/research_dossiers/verification/mutation_and_coverage_guided_testing_coverup_repoexec.md`](file:///C:/Users/ghass/Desktop/workflow-setup/docs/research_dossiers/verification/mutation_and_coverage_guided_testing_coverup_repoexec.md)
- *MutGen: Mutation-Guided Unit Test Generation with a Large Language Model* (Wang et al., 2025/2026, [arXiv:2506.02954](https://arxiv.org/abs/2506.02954) / IEEE TSE); *Agent-RLVR: Training Software Engineering Agents via Guidance and Environment Rewards* (Da et al., June 2025, [arXiv:2506.11425](https://arxiv.org/abs/2506.11425))

#### Architectural Problem
In Zero-Test Codebases, the workflow directs the Verifier to author self-contained scripts in `.agent_harness/reproduce_<finding_id>.<ext>` ([`workflow.md:18-20`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L18-L20)). However, without verification of the test harness itself, an agent can author a test with vacuous assertions (e.g., `assert True`, or asserting that an uninitialized variable is `None`), which passes after applying any arbitrary code change. This circularity enables tautological fixes that pass Gate 2 without resolving the underlying defect.

#### Concrete Technical Specification

1. **New CLI Subcommand in `decision_engine.py`:** Add `verify-mutant`:
   ```bash
   python skills/verify-and-fix/scripts/decision_engine.py verify-mutant \
       --script .agent_harness/reproduce_AUD-001.py \
       --target-file src/core/streamer.py \
       --target-symbol FileStreamer.read_chunks \
       --cwd .worktrees/verify-AUD-001
   ```

2. **Micro-Mutation Algorithm:**
   - Parse the target file's AST using the existing multi-language AST engine in `decision_engine.py`.
   - Locate the target AST node corresponding to `--target-symbol`.
   - Inject an ephemeral in-memory or temporary on-disk semantic mutant:
     - If boolean comparison (`==`, `!=`, `<`, `>`): invert operator (`!=`, `==`, `>=`, `<=`).
     - If return statement: substitute with dummy constant (`return None` or `return False` or raise `RuntimeError("MUTANT_INJECTED")`).
   - Execute `--script` against the mutated code in the isolated worktree.
   - **Validation Rule:**
     $$\text{ExitCode}(\text{ReproductionScript}, \text{Mutant}) \neq 0$$
     If the script exits `0` on the mutated code, the script is declared **vacuous** (`INVALID_REPRODUCTION_HARNESS`).

3. **Verifier Prompt Invariant Update:**
   Add to [`workflow/roles/verifier.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/verifier.md) and [`agents/verifier.agent.md`](file:///C:/Users/ghass/Desktop/workflow-setup/agents/verifier.agent.md):
   ```markdown
   <harness_authoring_invariants>
   When authoring reproduction scripts in .agent_harness/reproduce_<finding_id>.<ext>:
   1. The script must contain explicit assertions checking exact functional return values or specific caught exceptions.
   2. Bare exit codes without state inspection or tautological assertions (e.g., `assert True`, `assert obj is not None`) are strictly prohibited.
   3. The script must be validated via `decision_engine.py verify-mutant` to confirm that mutating the target symbol causes the test to fail deterministically.
   </harness_authoring_invariants>
   ```

---

### 2.2 [P0] Empirical Execution Receipts & Progress Ledgers in Sub-Orchestrator Rollups

#### Target Files & Artifacts
- [`workflow/roles/sub_orchestrator.md:67-105`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/sub_orchestrator.md#L67-L105)
- [`agents/sub-orchestrator.agent.md:65-100`](file:///C:/Users/ghass/Desktop/workflow-setup/agents/sub-orchestrator.agent.md#L65-L100)
- [`workflow.md:8-11`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L8-L11)
- [`skills/verify-and-fix/SKILL.md:131-140`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/SKILL.md#L131-L140)

#### Grounding Research
- *Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents — A Source-Code Study of Eleven Systems* (Barbaste et al., Sept 2026, [arXiv:2609.00006](https://arxiv.org/abs/2609.00006)); *Scaling Inference-Time Compute with Teams of Coding Agents* (Samway et al., Oct 2026, [arXiv:2610.17471](https://arxiv.org/abs/2610.17471)); [`docs/research_dossiers/orchestration/hierarchical_orchestration_boad_magentic_one.md`](file:///C:/Users/ghass/Desktop/workflow-setup/docs/research_dossiers/orchestration/hierarchical_orchestration_boad_magentic_one.md)
- BOAD: Discovering Hierarchical Software Engineering Agents via Bandit Optimization (Xu et al., ICLR 2026, [arXiv:2512.23631](https://arxiv.org/abs/2512.23631))

#### Architectural Problem
Currently, the `DomainRollupReport` schema ([`workflow/roles/sub_orchestrator.md:67-105`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/sub_orchestrator.md#L67-L105)) allows a Sub-Orchestrator to report a work unit as resolved simply by providing a branch name and a list of modified files. If a sub-orchestrator misinterprets a child Implementer's trajectory or hallucinates that tests passed, the Primary Orchestrator blindly admits the unverified branch into the serialized rebase queue, causing downstream rebase/test failures.

#### Concrete Technical Specification

1. **Enhanced `DomainRollupReport` Draft-07 JSON Schema:**
   Enforce an immutable, empirical `execution_receipt` for every resolved unit:
   ```json
   {
     "$schema": "http://json-schema.org/draft-07/schema#",
     "title": "DomainRollupReport",
     "type": "object",
     "properties": {
       "domain_id": { "type": "string" },
       "total_units": { "type": "integer" },
       "resolved_units": {
         "type": "array",
         "items": {
           "type": "object",
           "properties": {
             "unit_id": { "type": "string" },
             "branch_name": { "type": "string" },
             "modified_files": { "type": "array", "items": { "type": "string" } },
             "execution_receipt": {
               "type": "object",
               "properties": {
                 "f2p_test_exit_code": { "type": "integer", "enum": [0] },
                 "p2p_regression_exit_code": { "type": "integer", "enum": [0] },
                 "test_duration_ms": { "type": "integer", "minimum": 1 },
                 "diff_sha256": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
                 "verified_symbols": { "type": "array", "items": { "type": "string" }, "minItems": 1 },
                 "reviewer_verdict": { "type": "string", "enum": ["APPROVED"] }
               },
               "required": [
                 "f2p_test_exit_code",
                 "p2p_regression_exit_code",
                 "test_duration_ms",
                 "diff_sha256",
                 "verified_symbols",
                 "reviewer_verdict"
               ],
               "additionalProperties": false
             }
           },
           "required": ["unit_id", "branch_name", "modified_files", "execution_receipt"],
           "additionalProperties": false
         }
       },
       "failed_units": {
         "type": "array",
         "items": {
           "type": "object",
           "properties": {
             "unit_id": { "type": "string" },
             "reason": { "type": "string" },
             "last_failing_exit_code": { "type": ["integer", "null"] },
             "last_error_log_snippet": { "type": ["string", "null"] }
           },
           "required": ["unit_id", "reason"],
           "additionalProperties": false
         }
       },
       "status": { "type": "string", "enum": ["COMPLETED", "PARTIALLY_COMPLETED", "FAILED"] }
     },
     "required": ["domain_id", "total_units", "resolved_units", "failed_units", "status"],
     "additionalProperties": false
   }
   ```

2. **Primary Orchestrator Verification Gate:**
   Before placing a branch into the serialized rebase queue, the Primary Orchestrator computes the git diff hash of the candidate branch and asserts:
   $$\text{SHA256}(\text{git diff TargetBranch..CandidateBranch}) == \text{receipt.diff\_sha256}$$
   Any mismatch immediately aborts admission with `TAMPERED_RECEIPT_ERROR`.

---

### 2.3 [P1] Adversarial Reviewer Anti-Verbosity Constraints & Objective Rubric Gating

#### Target Files & Artifacts
- [`workflow/roles/reviewer.md:15-55`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/reviewer.md#L15-L55)
- [`agents/reviewer.agent.md:20-60`](file:///C:/Users/ghass/Desktop/workflow-setup/agents/reviewer.agent.md#L20-L60)
- [`skills/verify-and-fix/scripts/decision_engine.py:361-401`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py#L361-L401)
- [`skills/verify-and-fix/SKILL.md:172-203`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/SKILL.md#L172-L203)

#### Grounding Research
- *Don't Judge Code by Its Cover: Exploring Biases in LLM Judges for Code Evaluation* (Moon et al., 2025, [arXiv:2505.16222](https://arxiv.org/abs/2505.16222)); *Comparing Developer and LLM Biases in Code Evaluation (TRACE)* (Mittal et al., 2026, [arXiv:2603.24586](https://arxiv.org/abs/2603.24586)); [`docs/research_dossiers/evaluation/llm_as_a_judge_biases_and_adversarial_review.md`](file:///C:/Users/ghass/Desktop/workflow-setup/docs/research_dossiers/evaluation/llm_as_a_judge_biases_and_adversarial_review.md)
- *Bias in the Loop: Auditing LLM-as-a-Judge for Software Engineering* (Zhao et al., April 2026, [arXiv:2604.16790](https://arxiv.org/abs/2604.16790)); *Opera: A Verbal Critic Framework for Long-horizon Coding Agents* (Mei et al., Sept 2026, [arXiv:2609.33987](https://arxiv.org/abs/2609.33987))

#### Architectural Problem
Empirical audits of LLM-as-a-Judge code reviews reveal strong **verbosity bias** (evaluators scoring longer patches with extraneous docstrings higher than concise, idiomatic one-liners) and **superficial variation bias** (rejecting patches due to cosmetic formatting choices). In addition, reviewers often demand speculative changes without providing an empirical failing case, dragging the Implementer into fruitless 2-round debate loops.

#### Concrete Technical Specification

1. **Reviewer Prompt Negative Constraints & Objective Rubric:**
   Update the system contract in [`workflow/roles/reviewer.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/reviewer.md) and [`agents/reviewer.agent.md`](file:///C:/Users/ghass/Desktop/workflow-setup/agents/reviewer.agent.md):
   ```markdown
   <review_invariants>
   1. Anti-Verbosity Rule: Do NOT penalize concise, minimal implementations in favor of verbose scaffolding. If a 2-line change correctly resolves the defect without regressions, it MUST be preferred over a 20-line refactor.
   2. Anti-Style Rule: Do NOT request changes based on subjective formatting, variable naming preferences, or docstring styles unless existing project lint rules are explicitly violated.
   3. Empirical Critique Requirement: You are strictly forbidden from issuing CHANGES_REQUESTED based on speculative edge cases unless you provide a concrete input and expected assertion failure. Every item in `findings` must include a reproduction hypothesis.
   4. Blast-Radius Check: Verify that the patch does not touch files outside the assigned work unit's blast radius bounds (<= 3 files).
   </review_invariants>

   <review_rubric_categories>
   Structure all critique evaluations across four explicit checklist dimensions:
   1. Contract Adherence: Does the candidate diff resolve the reported issue and preserve external API contracts?
   2. Edge Case Handling: Are boundary conditions verified with concrete, non-speculative assertion tests?
   3. Hardcoded Constants: Does the patch contain any test-input sniffing or short-circuit literal returns?
   4. Blast Radius Bounds: Are modifications strictly bounded to the assigned files and AST symbols?
   </review_rubric_categories>
   ```

2. **Diff Canonicalization Pre-Filtering in `decision_engine.py`:**
   In Gate 4 dispatch, pipe the raw diff through `decision_engine.py` to strip superficial whitespace and comments before prompt rendering. This ensures that the Reviewer evaluates pure semantic AST deltas, neutralizing superficial text perturbation sensitivity.

---

### 2.4 [P1] Deterministic File-Based Memory Tiering & Automated State Compaction

#### Target Files & Artifacts
- [`.workflow_state.json`](file:///C:/Users/ghass/Desktop/workflow-setup/.workflow_state.json)
- [`workflow/protocols/iteration_model.md:40-65`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/iteration_model.md#L40-L65)
- [`skills/verify-and-fix/scripts/decision_engine.py:328-356`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py#L328-L356)
- [`skills/verify-and-fix/SKILL.md:214-236`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/SKILL.md#L214-L236)

#### Grounding Research
- *Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents — A Source-Code Study of Eleven Systems* (Barbaste et al., Sept 2026, [arXiv:2609.00006](https://arxiv.org/abs/2609.00006)); [`docs/research_dossiers/context_and_memory/cognitive_memory_architectures_coala_memgpt.md`](file:///C:/Users/ghass/Desktop/workflow-setup/docs/research_dossiers/context_and_memory/cognitive_memory_architectures_coala_memgpt.md)
- *Harness Engineering for Software Engineering via Modular Executable Dev-Primitives* (Jin et al., Oct 2026, [arXiv:2610.07832](https://arxiv.org/abs/2610.07832)); Anthropic Prompt Caching Specifications

#### Architectural Problem
In multi-iteration runs ($X \ge 3$), `.workflow_state.json` currently grows unbounded as raw patch diffs, full tombstone lists, and verbose execution messages accumulate. This causes state serialization latency, increases disk I/O, and risks injecting thousands of stale tokens into downstream prompts, triggering context rot and degradation.

#### Concrete Technical Specification

1. **Tripartite Memory Partitioning in `.workflow_state.json`:**
   Restructure `.workflow_state.json` into three explicit deterministic memory tiers:
   ```json
   {
     "state_version": "2.0.0",
     "iteration_index": 2,
     "semantic_memory": {
       "ast_cache_manifest": ".agent_harness/ast_cache/manifest.json",
       "global_symbol_count": 1420,
       "indexed_languages": ["python", "typescript"]
     },
     "episodic_memory": {
       "resolved_findings": ["AUD-001", "AUD-004"],
       "unverified_tombstones": [
         {
           "canonical_key": "src/core/auth.py:verify_token:bug",
           "signature_hash": "a1b2c3d4...",
           "ast_kind": "FunctionDef",
           "suppressed_in_iteration": 1
         }
       ],
       "cumulative_patch_hashes": ["e3b0c442...", "8f4b23a1..."],
       "regression_test_matrix_checksum": "9b12a64c..."
     },
     "working_state": {
       "active_phase": "STAGE_3_PLANNING",
       "active_domain": "core",
       "token_spend": {
         "prompt_tokens": 42100,
         "completion_tokens": 8340
       }
     }
   }
   ```

2. **Automated Compaction Trigger in `decision_engine.py`:**
   Add a `--compact` flag or automatic check:
   - When `.workflow_state.json` exceeds **256 KB**, prune verbose historical test outputs into SHA256 execution checksums.
   - Retain only the last 3 patch oscillation hashes in `cumulative_patch_hashes` (sufficient for 1-cycle, 2-cycle, and 3-cycle detection).
   - Prune resolved finding diffs to their commit hashes (`git show <commit>`).

3. **Tombstone Signature AST Node Kind Inclusion:**
   Update `calculate_tombstone_hash` in [`decision_engine.py:333-354`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py#L333-L354) to ingest `--ast-kind` (e.g., `ClassDef`, `FunctionDef`, `MethodDef`), eliminating false-positive tombstone collisions between methods and properties with identical identifiers.

---

### 2.5 [P2] Automated Delta Regression Gating in Gate 2 Verification

#### Target Files & Artifacts
- [`skills/verify-and-fix/scripts/decision_engine.py:427-476`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py#L427-L476)
- [`workflow/protocols/safeguards_and_gates.md:15-35`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/safeguards_and_gates.md#L15-L35)
- [`workflow.md:306-310`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L306-L310)

#### Grounding Research
- *SWE-bench Goes Live!* (NeurIPS 2025 Datasets and Benchmarks Track, Microsoft / Shanghai AI Lab, [arXiv:2505.23419](https://arxiv.org/abs/2505.23419)); [`docs/research_dossiers/evaluation/swe_bench_verified_and_agent_benchmarking.md`](file:///C:/Users/ghass/Desktop/workflow-setup/docs/research_dossiers/evaluation/swe_bench_verified_and_agent_benchmarking.md)
- *SWE-bench Verified: Human-Validated Software Engineering Benchmark* (OpenAI, Aug 2024); *Beyond the Model: Demystifying Harness Effects in Software Engineering Agents* (Sept 2026, [arXiv:2609.32459](https://arxiv.org/abs/2609.32459))

#### Architectural Problem
The conceptual workflow mandates Delta Regression Gating ([`workflow.md:309-310`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L309-L310)), but currently `decision_engine.py` only implements static file SHA256 checksum snapshots via `test-integrity`. When executing on legacy enterprise codebases where 2 or 3 tests in the existing suite already fail due to environmental assumptions, standard test runners return a non-zero exit code, causing Gate 2 to reject valid, bug-free candidate patches.

#### Concrete Technical Specification

1. **CLI Subcommand: `delta-test-gate`:**
   Add native test failure delta calculation into `decision_engine.py`:
   ```bash
   python skills/verify-and-fix/scripts/decision_engine.py delta-test-gate \
       --baseline-failures .agent_harness/baseline_failures.json \
       --current-test-log .agent_harness/post_patch_test_run.log \
       --test-framework pytest # (or jest, dotnet, cargo, go)
   ```

2. **Delta Evaluation Invariant:**
   - Parse failed test identifiers from both logs into sets: $\mathcal{F}_{\text{baseline}}$ and $\mathcal{F}_{\text{post-patch}}$.
   - Compute new regressions:
     $$\Delta \mathcal{F}_{\text{regressions}} = \mathcal{F}_{\text{post-patch}} \setminus \mathcal{F}_{\text{baseline}}$$
   - **Verdict:**
     - If $\Delta \mathcal{F}_{\text{regressions}} == \emptyset$: Gate 2 passes (`STATUS_DELTA_REGRESSION_PASS`), even if pre-existing tests failed.
     - If $\Delta \mathcal{F}_{\text{regressions}} \neq \emptyset$: Gate 2 rejects with `NEW_REGRESSIONS_DETECTED` listing the exact regressed test IDs.

---

### 2.6 [P2] Budget-Aware Dynamic Pool Sizing Clamps

#### Target Files & Artifacts
- [`skills/verify-and-fix/scripts/decision_engine.py:28-94`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py#L28-L94)
- [`workflow/protocols/decision_logic.md:24-70`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/protocols/decision_logic.md#L24-L70)
- [`workflow.md:232-237`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow.md#L232-L237)

#### Grounding Research
- BOAD: Discovering Hierarchical Software Engineering Agents via Bandit Optimization (Xu et al., ICLR 2026, [arXiv:2512.23631](https://arxiv.org/abs/2512.23631)); [`docs/research_dossiers/orchestration/hierarchical_orchestration_boad_magentic_one.md`](file:///C:/Users/ghass/Desktop/workflow-setup/docs/research_dossiers/orchestration/hierarchical_orchestration_boad_magentic_one.md)
- *Scaling Inference-Time Compute with Teams of Coding Agents* (Samway et al., Oct 2026, [arXiv:2610.17471](https://arxiv.org/abs/2610.17471))

#### Architectural Problem
Currently, the sizing formulas for Auditors ($N_{\text{auditors}} = \text{clamp}(1, \max(D, \lceil F / 25 \rceil), 4)$) and Verifiers ($N_{\text{verifiers}} = \min(M, 4)$) are purely geometric, responding only to file count, domains, and candidate counts. In long-running multi-iteration runs or API-constrained environments, spawning 4 concurrent agents when remaining token budget is low leads to abrupt token exhaustion mid-implementation, leaving worktrees orphaned.

#### Concrete Technical Specification

1. **Budget-Aware Sizing Logic:**
   Update `calculate_auditor_pool` and `calculate_verifier_pool` in `decision_engine.py` to accept `--remaining-budget-ratio` ($0.0 \le B_r \le 1.0$):
   $$K_{\text{effective\_max}} = \begin{cases}
   K_{\text{max}}, & \text{if } B_r \ge 0.50 \\
   \max(1, \lfloor K_{\text{max}} \cdot 0.5 \rfloor) = 2, & \text{if } 0.20 \le B_r < 0.50 \\
   1, & \text{if } B_r < 0.20
   \end{cases}$$
2. **Graceful Single-Lane Throttle:** When budgets drop below 20%, the system automatically throttles parallelism to single-agent sequential mode, preventing token exhaustion crashes and guaranteeing that in-flight candidate patches reach clean integration.

---

## 3. Implementation Roadmap & Staging Plan

To execute these architectural improvements with zero disruption to active workflows, implementation is sequenced across three distinct engineering phases:

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                 PHASED IMPLEMENTATION TIMELINE                                   │
├────────────────────────────┬─────────────────────────────┬───────────────────────────────────────┤
│ Phase 1: Core Safeguards   │ Phase 2: Memory & Hierarchy │ Phase 3: Evaluation & Robustness      │
│ (P0 Recommendations)       │ (P1 Recommendations)        │ (P2 Recommendations)                  │
├────────────────────────────┼─────────────────────────────┼───────────────────────────────────────┤
│ • `verify-mutant` CLI tool │ • State schema partitioning │ • Delta regression gating engine      │
│ • Verifier mutation prompt │ • State auto-compaction     │ • Budget-aware sizing clamps          │
│ • Execution receipts in    │ • Reviewer anti-verbosity   │ • Timeout guards in test runner       │
│   `DomainRollupReport`     │   objective rubrics         │ • AST index query caching             │
└────────────────────────────┴─────────────────────────────┴───────────────────────────────────────┘
```

### Phase 1: Core Safeguards & Verification Integrity (P0)
- **Step 1.1:** Implement `verify-mutant` subcommand in [`skills/verify-and-fix/scripts/decision_engine.py`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py).
- **Step 1.2:** Update [`workflow/roles/verifier.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/verifier.md) and [`agents/verifier.agent.md`](file:///C:/Users/ghass/Desktop/workflow-setup/agents/verifier.agent.md) to mandate mutation sensitivity verification for synthesized test harnesses.
- **Step 1.3:** Update `DomainRollupReport` schema in [`workflow/roles/sub_orchestrator.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/sub_orchestrator.md) and [`agents/sub-orchestrator.agent.md`](file:///C:/Users/ghass/Desktop/workflow-setup/agents/sub-orchestrator.agent.md) to require empirical `execution_receipt` objects.

### Phase 2: Memory Architecture & Review Bias Mitigation (P1)
- **Step 2.1:** Restructure [`.workflow_state.json`](file:///C:/Users/ghass/Desktop/workflow-setup/.workflow_state.json) schema into semantic, episodic, and working tiers.
- **Step 2.2:** Add state compaction logic in [`skills/verify-and-fix/scripts/decision_engine.py`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py) triggered when serialized state exceeds 256 KB.
- **Step 2.3:** Enhance `calculate_tombstone_hash` with `--ast-kind` parameter.
- **Step 2.4:** Inject anti-verbosity and objective critique requirements into [`workflow/roles/reviewer.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/reviewer.md) and [`agents/reviewer.agent.md`](file:///C:/Users/ghass/Desktop/workflow-setup/agents/reviewer.agent.md).

### Phase 3: Evaluation Decoupling & Host Robustness (P2)
- **Step 3.1:** Implement `delta-test-gate` in [`skills/verify-and-fix/scripts/decision_engine.py`](file:///C:/Users/ghass/Desktop/workflow-setup/skills/verify-and-fix/scripts/decision_engine.py) to support baseline subtraction on legacy test suites.
- **Step 3.2:** Introduce `--remaining-budget-ratio` scaling in `calculate_auditor_pool` and `calculate_verifier_pool`.
- **Step 3.3:** Add explicit 120-second timeout wrappers to test runner executions in Gate 2 to prevent hung process locks on Windows.

---

## 4. Multi-Harness Compatibility Matrix

The proposed recommendations maintain complete harness agnosticism across all supported execution environments:

| Harness Environment | Dispatch Primitive | Worktree Isolation Mechanism | Receipt & Verification Validation |
|---|---|---|---|
| **Google Antigravity CLI (AGY)** | `invoke_subagent` (`Workspace: "inherit"`) | `git worktree add -B verify/<id> .worktrees/...` | Validates receipts via `decision_engine.py` in Orchestrator session. |
| **OpenCode** | `subagent(agent: "verifier")` | Dedicated worktree directories created via bash tool. | JSON Schema contract enforced via OpenCode tool schema validation. |
| **Claude Code** | `Task(subagent_name)` | Filesystem-isolated worktrees. | Pre-commit hook or script invocation via Bash tool. |
| **Cursor** | Composer background agent | Directory path bounding. | Terminal command execution of `decision_engine.py`. |
| **Codex CLI** | `task` background process | Git worktree directories. | CLI execution receipts checked in parent process. |

---

## 5. Verification & Acceptance Criteria

Every recommendation must satisfy the following empirical acceptance criteria upon implementation:

1. **Mutation Sensitivity Verification:** Running `decision_engine.py verify-mutant` on an intentionally vacuous test (e.g. `assert 1 == 1`) returns exit code `1` and status `INVALID_REPRODUCTION_HARNESS`. Running on a true bug reproduction script returns exit code `0` and status `MUTANT_KILLED_CONFIRMED`.
2. **Receipt Integrity Verification:** Attempting to pass a `DomainRollupReport` with mismatched `diff_sha256` or non-zero test exit codes is rejected with schema validation error.
3. **Compaction Invariant:** Injecting 50 simulated iteration turns into `.workflow_state.json` triggers compaction, keeping the resulting serialized file strictly $\le 100\text{ KB}$ while preserving all active tombstones and convergence metrics.
4. **Delta Regression Invariant:** In a test suite with 2 pre-existing failing tests, introducing a patch that fixes the target defect without introducing new failures passes Gate 2 with status `STATUS_DELTA_REGRESSION_PASS`.
