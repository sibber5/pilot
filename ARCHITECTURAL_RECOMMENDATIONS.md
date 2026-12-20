# Architectural Recommendations for the Automated Defect Verification & Resolution Plugin

- **Target Component:** Automated Defect Verification & Resolution Harness Plugin (`pilot`)
- **Document Status:** Open & Deferred Backlog (Reorganized `2026-12-20` — implemented items removed; see [`workflow.md`](./workflow.md) and [`docs/`](./docs/README.md) for active architecture)
- **Grounding Literature:** [`docs/research_dossiers/`](./docs/research_dossiers/README.md) & [`docs/agent_architecture/`](./docs/agent_architecture/README.md) — Anthropic ([*Demystifying Evals for AI Agents*](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents), [*Harness Design for Long-Running Apps*](https://www.anthropic.com/engineering/harness-design-long-running-apps), [*Prompting Best Practices*](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices)), OpenAI ([*Harness Engineering*](https://openai.com/index/harness-engineering/) Feb 2026, [*Evals*](https://developers.openai.com/api/docs/guides/evals)), and 2025–2026 literature (BOAD ICLR 2026, *Scaling Inference-Time Compute with Teams of Coding Agents* Oct 2026, *MutGen* arXiv:2506.02954 / IEEE TSE, *ReVeal* arXiv:2506.11442, *Agent-RLVR* arXiv:2506.11425, *LLMs Gaming Verifiers* arXiv:2604.15149)

---

## 1. Scope & Backlog Overview

This document tracks **only unimplemented, deferred, and optional** recommendations for the plugin. Active, implemented architecture and contracts are documented in [`workflow.md`](./workflow.md), [`skills/verify-and-fix/SKILL.md`](./skills/verify-and-fix/SKILL.md), [`workflow/roles/`](./workflow/roles/), [`workflow/protocols/`](./workflow/protocols/), and [`docs/`](./docs/README.md).

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│                          OPEN & DEFERRED ARCHITECTURAL RECOMMENDATIONS                           │
│                                                                                                  │
│   ┌────────────────────────────────────────────────────────┐                                     │
│   │ [P0] verify-mutant CLI (Gate 2)             [DEFERRED] │ ──► Automates Mutation Sensitivity  │
│   └────────────────────────────────────────────────────────┘                                     │
│   ┌────────────────────────────────────────────────────────┐                                     │
│   │ [P2] Budget-Aware Pool Sizing Clamps            [OPEN] │ ──► Prevents Budget Exhaustion      │
│   └────────────────────────────────────────────────────────┘                                     │
│   ┌────────────────────────────────────────────────────────┐                                     │
│   │ [P2] Reviewer Prompt-Style Refresh          [OPTIONAL] │ ──► Softens ALL-CAPS Negatives      │
│   └────────────────────────────────────────────────────────┘                                     │
│   ┌────────────────────────────────────────────────────────┐                                     │
│   │ [P2] Raw Transcript Retention & Audits      [OPTIONAL] │ ──► Completes 3-Grader Blend        │
│   └────────────────────────────────────────────────────────┘                                     │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘
```

| Recommendation | Priority | Status | Primary Target Surface |
| :--- | :---: | :---: | :--- |
| **§2.1 Automated `verify-mutant` CLI subcommand** | P0 | **Deferred** | [`decision_engine.py`](./skills/verify-and-fix/scripts/decision_engine.py) (post-patch at Gate 2) |
| **§2.2 Budget-aware dynamic pool sizing clamps** | P2 | **Open** | [`decision_engine.py:433-498`](./skills/verify-and-fix/scripts/decision_engine.py#L433-L498), [`decision_logic.md:24-70`](./workflow/protocols/decision_logic.md#L24-L70) |
| **§2.3 Reviewer prompt-style refresh** | P2 | **Optional** | [`scripts/agent_templates/reviewer.md`](./scripts/agent_templates/reviewer.md), [`workflow/roles/reviewer.md:47-52`](./workflow/roles/reviewer.md#L47-L52) |
| **§2.4 Raw transcript retention & spot-check audits** | P2 | **Optional** | Gate 2 / Gate 4 artifact retention & audit workflow |

---

## 2. Unimplemented Recommendations

### 2.1 [P0 — Deferred] Automated `verify-mutant` CLI Subcommand (Post-Patch Gate 2)

#### Target Files & Artifacts
- [`skills/verify-and-fix/scripts/decision_engine.py`](./skills/verify-and-fix/scripts/decision_engine.py) (new CLI subcommand alongside existing `test-integrity` at [`L2267`](./skills/verify-and-fix/scripts/decision_engine.py#L2267) / [`L5510-L5511`](./skills/verify-and-fix/scripts/decision_engine.py#L5510-L5511))
- [`workflow/protocols/safeguards_and_gates.md:15-45`](./workflow/protocols/safeguards_and_gates.md#L15-L45)

#### Grounding Research
- *LLMs Gaming Verifiers: RLVR can Lead to Reward Hacking* (Helff et al., April 2026, [arXiv:2604.15149](https://arxiv.org/abs/2604.15149)); *ReVeal: Self-Evolving Code Agents via Reliable Self-Verification* (Jin et al., June 2025, [arXiv:2506.11442](https://arxiv.org/abs/2506.11442)); *MutGen: Mutation-Guided Unit Test Generation with a Large Language Model* (Wang et al., 2025/2026, [arXiv:2506.02954](https://arxiv.org/abs/2506.02954) / IEEE TSE); *Agent-RLVR* (Da et al., June 2025, [arXiv:2506.11425](https://arxiv.org/abs/2506.11425))
- OpenAI [*Harness Engineering*](https://openai.com/index/harness-engineering/) (mechanical sensors returning actionable `stderr`); Anthropic [*Demystifying Evals for AI Agents*](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents); [`docs/research_dossiers/verification/mutation_and_coverage_guided_testing_coverup_repoexec.md`](./docs/research_dossiers/verification/mutation_and_coverage_guided_testing_coverup_repoexec.md)

#### Architectural Problem
In zero-test codebases ([`workflow.md:18-20`](./workflow.md#L18-L20)), standalone reproduction scripts (`.agent_harness/reproduce_<finding_id>.<ext>`) are currently guarded only by prompt-level `<harness_authoring_invariants>` rather than deterministic mutation-sensitivity execution. A subtle vacuous script can still pass Gate 2 without proving sensitivity to the patched defect.

#### Design Constraints & Proposed Specification
1. **AST-Capable Rewriters:** Existing multi-language AST indexers in `decision_engine.py` are read-only symbol extractors and cannot rewrite ASTs. Build mutation injection using AST-capable language rewriters, starting with Python (`ast` + `ast.unparse`).
2. **Execution Placement & Isolation:** Run strictly **post-patch at Gate 2** (never mutating production source during pre-patch Verifier execution), inside an isolated worktree under the existing 120-second process-tree timeout guard ([`decision_engine.py:2491`](./skills/verify-and-fix/scripts/decision_engine.py#L2491)) and threat-model-appropriate sandbox boundary (OS-level process sandboxing as an honest-mistake guard; hardened containers or microVMs with read-only `:ro` test mounts for untrusted repositories).
3. **Validation Rule:** $\text{ExitCode}(\text{ReproductionScript}, \text{Mutant}) \neq 0$. If the script exits `0` on the mutated symbol, reject with `INVALID_REPRODUCTION_HARNESS` and emit actionable `stderr` diagnostics naming the mutated symbol, observed exit code, and required assertion fix.
4. **Prompt Parity Guard:** Keep `verify-mutant` references out of agent role/template/generated prompt files until the CLI subcommand lands (`tests/test_schema_and_link_parity.py` enforces this boundary).

---

### 2.2 [P2 — Open] Budget-Aware Dynamic Pool Sizing Clamps

#### Target Files & Artifacts
- [`skills/verify-and-fix/scripts/decision_engine.py:433-498`](./skills/verify-and-fix/scripts/decision_engine.py#L433-L498) (`calculate_auditor_pool`, `calculate_verifier_pool`)
- [`workflow/protocols/decision_logic.md:24-70`](./workflow/protocols/decision_logic.md#L24-L70)
- [`workflow.md:235-242`](./workflow.md#L235-L242)

#### Grounding Research
- BOAD (Xu et al., ICLR 2026, [arXiv:2512.23631](https://arxiv.org/abs/2512.23631)); *Scaling Inference-Time Compute with Teams of Coding Agents* (Samway et al., Oct 2026, [arXiv:2610.17471](https://arxiv.org/abs/2610.17471)); [`docs/research_dossiers/orchestration/hierarchical_orchestration_boad_magentic_one.md`](./docs/research_dossiers/orchestration/hierarchical_orchestration_boad_magentic_one.md)
- Anthropic [*Harness Design for Long-Running Apps*](https://www.anthropic.com/engineering/harness-design-long-running-apps) (match compute to complexity; avoid unnecessary scaffolding)

#### Architectural Problem
Current pool-sizing formulas respond only to repository geometry and candidate counts:
- Auditors: $N_{\text{min}} = 2 \text{ if } F_{\text{files}} \ge 10 \text{ else } 1$, $N_{\text{auditors}} = \min(\max(N_{\text{min}}, D_{\text{domains}}, \lceil F_{\text{files}} / 25 \rceil), K_{\text{max\_auditors}})$ with $K_{\text{max\_auditors}} = 4$.
- Verifiers: $N_{\text{verifiers}} = \min(M_{\text{candidates}}, K_{\text{max\_verifiers}})$ with $K_{\text{max\_verifiers}} = 4$.

In long-running or budget-constrained runs, fanning out 4 concurrent workers with a depleted token budget can exhaust budget mid-implementation and leave in-flight worktrees incomplete.

#### Proposed Technical Specification
1. Add optional `--remaining-budget-ratio` ($0.0 \le B_r \le 1.0$, default `1.0` for backward compatibility) to `calculate_auditor_pool` and `calculate_verifier_pool`:
   $$K_{\text{effective\_max}} = \begin{cases}
   K_{\text{max}}, & \text{if } B_r \ge 0.50 \\
   \max(1, \lfloor K_{\text{max}} \cdot 0.5 \rfloor), & \text{if } 0.20 \le B_r < 0.50 \\
   1, & \text{if } B_r < 0.20
   \end{cases}$$
   *(With default $K_{\max} = 4$, the middle tier yields `2`.)*
2. **Graceful Single-Lane Throttle:** Below 20% remaining budget, serialize execution to `1` worker so in-flight candidate patches reach clean verification and integration.

---

### 2.3 [P2 — Optional] Reviewer Prompt-Style Refresh

#### Target Files & Artifacts
- [`scripts/agent_templates/reviewer.md`](./scripts/agent_templates/reviewer.md) (single source of truth; regenerate harness files via `scripts/generate_agents.py`)
- [`workflow/roles/reviewer.md:47-52`](./workflow/roles/reviewer.md#L47-L52)

#### Grounding Research
- Anthropic [*Prompting Best Practices*](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices) (`2026-12-20`); [`docs/research_dossiers/evaluation/llm_as_a_judge_biases_and_adversarial_review.md`](./docs/research_dossiers/evaluation/llm_as_a_judge_biases_and_adversarial_review.md)

#### Architectural Problem
Legacy ALL-CAPS negative directives (`Do NOT penalize...`, `MUST be preferred...`) in `<review_invariants>` can cause literal-following frontier models to over-correct and suppress legitimate defect findings (such as missing boundary guards).

#### Proposed Replacement Framing
Replace ALL-CAPS negative directives with calm, positive sufficiency criteria paired with brief rationale (preserving the raw unified diff and 4-category rubric contract):
> *"Evaluate patch sufficiency strictly on correctness, safety, contracts, and verification evidence: favor minimal changes that satisfy all four rubric categories because smaller diffs reduce regression surface. Report concrete defects with a failing input and expected assertion/reproduction hypothesis; omit subjective style preferences unless project lint rules fail."*

---

### 2.4 [P2 — Optional] Raw Transcript Retention & Spot-Check Audits

#### Target Files & Artifacts
- Gate 2 / Gate 4 artifact retention policy (`.agent_harness/` or CI artifact output; exact storage format TBD)
- [`docs/research_dossiers/evaluation/llm_as_a_judge_biases_and_adversarial_review.md`](./docs/research_dossiers/evaluation/llm_as_a_judge_biases_and_adversarial_review.md)

#### Grounding Research
- Anthropic [*Demystifying Evals for AI Agents*](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents) (3-grader blend & mandatory raw transcript inspection); OpenAI [*Evals*](https://developers.openai.com/api/docs/guides/evals) (code-native repo-owned evals & trace grading)

#### Architectural Problem & Proposed Scope
Aggregate exit codes and final judge verdicts can conceal reward hacking, shortcutting, or systematic judge drift. Define a lightweight retention convention for raw Gate 2 execution transcripts and Gate 4 review transcripts to enable periodic human spot-check audits alongside automated gates, without bloating `.workflow_state.json`.

---

## 3. Acceptance Criteria (When Implemented)

1. **`verify-mutant` CLI (§2.1):** Executed post-patch at Gate 2 under the 120s timeout guard, an intentionally vacuous test (e.g., `assert 1 == 1`) fails with `INVALID_REPRODUCTION_HARNESS` and actionable `stderr` diagnostics naming the mutated symbol, while a sensitive reproduction script kills the mutant and exits `0`.
2. **Budget-Aware Pool Clamping (§2.2):** `--remaining-budget-ratio` values of `0.60`, `0.35`, and `0.10` with $K_{\max} = 4$ yield effective caps of `4`, `2`, and `1`, respectively; omitting the flag preserves existing geometric pool sizing.
3. **Reviewer Prompt-Style Refresh (§2.3):** Updated `scripts/agent_templates/reviewer.md` and regenerated harness reviewer files replace legacy ALL-CAPS negative directives with calm positive sufficiency criteria + rationale while keeping schema/link parity tests green.
4. **Raw Transcript Retention (§2.4):** Raw Gate 2/Gate 4 transcripts are persisted outside `.workflow_state.json` for periodic spot-check audits without breaking state compaction budgets.
