# Modernization Backlog (`docs/` Alignment Audit)

- **Source of Truth:** [`docs/`](./docs/README.md) (read-only; verified `2026-12-20`)
- **Audit Scope:** Full repository outside `docs/`
- **Related Backlog:** [`ARCHITECTURAL_RECOMMENDATIONS.md`](./ARCHITECTURAL_RECOMMENDATIONS.md) (tracks the subset of open/deferred plugin recommendations prior to this full audit)

## Classification Thresholds

- **Applied immediately (small/safe alignment):** Localized edits across 1–3 source-of-truth files (plus deterministic regeneration of affected harness agent files via `scripts/generate_agents.py`) with no breaking public API or JSON Schema changes, no dependency upgrades, no new CLI subcommands, and minimal regression risk.
- **Deferred here (large modernization):** New CLI subcommands or flags, breaking Draft-07 JSON Schema / strict structured-output migrations, repo-wide 8-role prompt architecture rewrites, multi-harness lifecycle hook or sandbox runtime integrations, new transcript retention pipelines, or stateless MCP server subsystems.

---

## Summary Index

| # | Title | Status | Primary Target Area |
| :-: | :--- | :---: | :--- |
| 1 | Automated `verify-mutant` CLI Subcommand (Post-Patch Gate 2 Mutation Sensitivity) | `Pending` | `decision_engine.py`, Gate 2 protocols/templates |
| 2 | Budget-Aware Dynamic Pool Sizing (`--remaining-budget-ratio`) | `Pending` | `decision_engine.py`, `decision_logic.md`, `workflow.md` |
| 3 | Symbol-Level Critique Scope Checking in Gate 1 (`check_diff_boundary`) | `Pending` | `decision_engine.py`, `safeguards_and_gates.md`, templates |
| 4 | Deterministic Fail-Closed Lifecycle Hooks, Mechanical CI/Linter Sensors, & Multi-Harness Sandbox Enforcement | `Pending` | Harness manifests/plugins, `harnesses.json`, `decision_engine.py`, protocols |
| 5 | Repo-Wide Prompt Modernization: Adaptive Thinking Effort Controls, Native Structured Outputs, & Legacy Wrapper Removal | `Pending` | All 8 templates, all 8 roles, `iteration_model.md`, `harnesses.json`, 40 generated agents |
| 6 | Strict Structured Outputs JSON Schema Portability & Client-Side Bounds Validation | `Pending` | All Draft-07 schemas, `decision_engine.py`, 40 generated agents, parity tests |
| 7 | Raw Execution & Review Transcript Retention, Trace Capture, & 3-Grader Spot-Check Audit Pipeline (`pass@k` / `pass^k`) | `Pending` | `decision_engine.py`, protocols, `SKILL.md`, `.gitignore`, tests |
| 8 | Clean Context Resets (PDR Distillation), Server-Side Context Clearing/Compaction, & Periodic Entropy/GC Agent Passes | `Pending` | `workflow.md`, `iteration_model.md`, `SKILL.md`, templates, `harnesses.json` |
| 9 | Stateless MCP (`2026-07-28`) Tool Interface, On-Demand Tool Search, & Programmatic Tool Calling | `Pending` | New MCP adapter, harness manifests, tool reference docs, tests |
| 10 | First-Class Native Structured Patch Tool Parity Alongside Portable `editblock` Contract | `Pending` | `implementer.md`, `harnesses.json`, tool reference docs, 5 generated implementer agents |

---

## Deferred Modernization Entries

### 1. Automated `verify-mutant` CLI Subcommand (Post-Patch Gate 2 Mutation Sensitivity)

- **Status:** `Pending`
- **Affected files/modules:** [`skills/verify-and-fix/scripts/decision_engine.py`](./skills/verify-and-fix/scripts/decision_engine.py), [`workflow/protocols/safeguards_and_gates.md`](./workflow/protocols/safeguards_and_gates.md), [`skills/verify-and-fix/SKILL.md`](./skills/verify-and-fix/SKILL.md), [`scripts/agent_templates/orchestrator.md`](./scripts/agent_templates/orchestrator.md), [`scripts/agent_templates/sub-orchestrator.md`](./scripts/agent_templates/sub-orchestrator.md), [`tests/test_decision_engine.py`](./tests/test_decision_engine.py), [`tests/test_schema_and_link_parity.py`](./tests/test_schema_and_link_parity.py)
- **`docs/` reference:** [`docs/agent_architecture/verification_and_safeguards.md`](./docs/agent_architecture/verification_and_safeguards.md) (§1.2) and [`docs/research_dossiers/verification/mutation_and_coverage_guided_testing_coverup_repoexec.md`](./docs/research_dossiers/verification/mutation_and_coverage_guided_testing_coverup_repoexec.md) (§2.2, §4); cross-reference [`ARCHITECTURAL_RECOMMENDATIONS.md`](./ARCHITECTURAL_RECOMMENDATIONS.md) (§2.1).
- **Reason deferred:** Introduces a new CLI subcommand requiring AST-capable source rewriters (existing bundled AST indexers are read-only symbol extractors), spans 6+ operational files plus tests, and carries regression risk in Gate 2 execution and timeout handling. Note that `tests/test_schema_and_link_parity.py` intentionally guards against referencing `verify-mutant` in verifier prompts until the CLI ships.
- **High-level implementation outline:**
  1. Add an AST-based mutant generator in `decision_engine.py` starting with Python (`ast` + `ast.unparse`) to mutate target symbol return values or boolean conditions.
  2. Wire a `verify-mutant` subcommand executed strictly post-patch at Gate 2 inside an isolated worktree under the existing 120-second process-tree timeout guard (`run_command_with_timeout`).
  3. Require `ExitCode(repro_script, mutant) != 0`; otherwise reject with `INVALID_REPRODUCTION_HARNESS` and actionable `stderr` naming the mutated symbol, observed exit code, and required assertion fix.
  4. Wire documentation and prompt updates across `safeguards_and_gates.md`, `SKILL.md`, and orchestrator/sub-orchestrator templates, then regenerate all 40 agent files.
- **Suggested validation steps:**
  1. Add unit tests proving a vacuous harness (e.g., `assert 1 == 1`) fails with `INVALID_REPRODUCTION_HARNESS` and actionable `stderr`.
  2. Confirm a defect-sensitive reproduction script kills the mutant and exits `0`.
  3. Verify timeout enforcement cleanly kills hung mutant runs and fails closed (`exit 2`).
  4. Run `python scripts/generate_agents.py --check` and `python -m unittest discover -s tests -v`.

---

### 2. Budget-Aware Dynamic Pool Sizing (`--remaining-budget-ratio`)

- **Status:** `Pending`
- **Affected files/modules:** [`skills/verify-and-fix/scripts/decision_engine.py`](./skills/verify-and-fix/scripts/decision_engine.py) (`calculate_auditor_pool`, `calculate_verifier_pool`, CLI parser, `eval` dispatch), [`workflow/protocols/decision_logic.md`](./workflow/protocols/decision_logic.md), [`workflow.md`](./workflow.md), [`skills/verify-and-fix/SKILL.md`](./skills/verify-and-fix/SKILL.md), [`scripts/agent_templates/orchestrator.md`](./scripts/agent_templates/orchestrator.md), [`tests/test_decision_engine.py`](./tests/test_decision_engine.py)
- **`docs/` reference:** [`docs/research_dossiers/orchestration/hierarchical_orchestration_boad_magentic_one.md`](./docs/research_dossiers/orchestration/hierarchical_orchestration_boad_magentic_one.md) (§4); cross-reference [`ARCHITECTURAL_RECOMMENDATIONS.md`](./ARCHITECTURAL_RECOMMENDATIONS.md) (§2.2).
- **Reason deferred:** Adds new CLI flags and changes dynamic concurrency calculation semantics across 5+ files, affecting orchestrator dispatch behavior and the `eval` subcommand surface.
- **High-level implementation outline:**
  1. Extend `calculate_auditor_pool` and `calculate_verifier_pool` with an optional `remaining_budget_ratio: float = 1.0` parameter (`--remaining-budget-ratio`, validated in `[0.0, 1.0]`).
  2. Apply tiered concurrency clamps (`>= 0.50` → `K_max`, `[0.20, 0.50)` → `max(1, floor(K_max * 0.5))`, `< 0.20` → `1`).
  3. Expose the flag in `auditor-pool`, `verifier-pool`, and `eval` CLI subcommands and update `decision_logic.md`, `workflow.md`, `SKILL.md`, and `scripts/agent_templates/orchestrator.md`.
- **Suggested validation steps:**
  1. Unit test ratios `0.60`, `0.35`, and `0.10` with `K_max = 4` verifying effective caps `4`, `2`, and `1`.
  2. Verify omitting `--remaining-budget-ratio` preserves existing monotonic geometric sizing.
  3. Verify out-of-range ratios fail closed with non-zero exit code and clear `stderr`.
  4. Run `python scripts/generate_agents.py --check` and `python -m unittest discover -s tests -v`.

---

### 3. Symbol-Level Critique Scope Checking in Gate 1 (`check_diff_boundary`)

- **Status:** `Pending`
- **Affected files/modules:** [`skills/verify-and-fix/scripts/decision_engine.py`](./skills/verify-and-fix/scripts/decision_engine.py) (`check_diff_boundary` and CLI), [`workflow/protocols/safeguards_and_gates.md`](./workflow/protocols/safeguards_and_gates.md), [`skills/verify-and-fix/SKILL.md`](./skills/verify-and-fix/SKILL.md), [`scripts/agent_templates/orchestrator.md`](./scripts/agent_templates/orchestrator.md), [`scripts/agent_templates/sub-orchestrator.md`](./scripts/agent_templates/sub-orchestrator.md), [`tests/test_decision_engine.py`](./tests/test_decision_engine.py)
- **`docs/` reference:** [`docs/research_dossiers/orchestration/generator_critic_convergence_and_self_correction.md`](./docs/research_dossiers/orchestration/generator_critic_convergence_and_self_correction.md) (§2.2, §4).
- **Reason deferred:** Extends Gate 1 from file-level path checking to AST symbol-level critique and diff-scope validation, requiring cross-language integration with the AST indexers and touching 5+ modules with high false-rejection risk if symbol matching is imprecise.
- **High-level implementation outline:**
  1. Add optional `--allowed-symbols` / `--review-report` validation in `decision_engine.py` backed by the existing AST index to map diff hunks and Reviewer finding line ranges to enclosing AST symbols.
  2. Return structured violations with actionable `stderr` naming the out-of-scope file, line range, and symbol.
  3. Integrate into Gate 1 / Gate 4 handoff orchestration and regenerate harness agent files.
- **Suggested validation steps:**
  1. Test diffs modifying only assigned symbols pass while edits to adjacent unassigned symbols in the same file are rejected.
  2. Test Reviewer findings targeting unmodified symbols outside the work unit blast radius are flagged.
  3. Confirm backward compatibility when symbol-level flags are omitted.
  4. Run `python -m unittest discover -s tests -v`.

---

### 4. Deterministic Fail-Closed Lifecycle Hooks, Mechanical CI/Linter Sensors, & Multi-Harness Sandbox Enforcement

- **Status:** `Pending`
- **Affected files/modules:** [`.claude-plugin/plugin.json`](./.claude-plugin/plugin.json), [`.opencode/plugins/pilot.js`](./.opencode/plugins/pilot.js), [`.antigravity-plugin/plugin.json`](./.antigravity-plugin/plugin.json), [`.codex-plugin/plugin.json`](./.codex-plugin/plugin.json), [`.cursor-plugin/plugin.json`](./.cursor-plugin/plugin.json), [`scripts/agent_templates/harnesses.json`](./scripts/agent_templates/harnesses.json), [`skills/verify-and-fix/scripts/decision_engine.py`](./skills/verify-and-fix/scripts/decision_engine.py), [`workflow/protocols/safeguards_and_gates.md`](./workflow/protocols/safeguards_and_gates.md), [`workflow/protocols/human_input_and_blockers.md`](./workflow/protocols/human_input_and_blockers.md)
- **`docs/` reference:** [`docs/agent_architecture/agentic_software_patterns.md`](./docs/agent_architecture/agentic_software_patterns.md) (§1, §5.2.5), [`docs/agent_architecture/verification_and_safeguards.md`](./docs/agent_architecture/verification_and_safeguards.md) (§2.2, §3.1–§3.2), and [`docs/research_dossiers/verification/mutation_and_coverage_guided_testing_coverup_repoexec.md`](./docs/research_dossiers/verification/mutation_and_coverage_guided_testing_coverup_repoexec.md) (§3–§4).
- **Reason deferred:** Multi-harness architectural change involving runtime hook registration, permission-policy configs, OS/container sandbox wrappers, actionable `stderr` sensor formatting, and optional branch-execution coverage checks across all 5 supported harnesses. High regression and compatibility risk across Windows/Linux/macOS runtimes.
- **High-level implementation outline:**
  1. Define a portable fail-closed hook contract (pre-tool interception, post-tool validation, stage/subagent exit gates) invoking `decision_engine.py` Gate 1–3 checks and blocking on crash, parse error, or timeout.
  2. Wire native hook/permission adapters per harness (starting with `.opencode/plugins/pilot.js` and Claude Code / Codex configs) respecting precedence `explicit deny > interactive human-approval > allow`.
  3. Upgrade Gate 1–3 violation payloads to return concise, actionable `stderr` naming the violated rule, exact path/symbol, and required remediation.
  4. Document and optionally provide container/microVM runner scripts (`:ro` test mounts) for untrusted repositories, plus branch-execution verification confirming synthesized harnesses traverse the modified AST symbol.
- **Suggested validation steps:**
  1. Verify pre-tool hooks block writes outside `.worktrees/` and to protected test/build files, and fail closed when the hook script exits non-zero or times out.
  2. Run `node --test tests/opencode_plugin.test.mjs` and add tests for hook interception paths.
  3. Validate manifests and generated agent parity across all 5 harnesses via `python scripts/generate_agents.py --check` and `python -m unittest discover -s tests -v`.

---

### 5. Repo-Wide Prompt Modernization: Adaptive Thinking Effort Controls, Native Structured Outputs, & Legacy Wrapper Removal

- **Status:** `Pending`
- **Affected files/modules:** All 8 templates in [`scripts/agent_templates/`](./scripts/agent_templates/), all 8 role specs in [`workflow/roles/`](./workflow/roles/), [`workflow/protocols/iteration_model.md`](./workflow/protocols/iteration_model.md), [`scripts/agent_templates/harnesses.json`](./scripts/agent_templates/harnesses.json), and all 40 generated agent files across `agents/`, `.opencode/agents/`, `.claude-plugin/agents/`, `.codex-plugin/agents/`, and `.cursor-plugin/agents/`
- **`docs/` reference:** [`docs/agent_architecture/prompt_engineering_research.md`](./docs/agent_architecture/prompt_engineering_research.md) (§1.1, §1.3, §3.2, §4.1–§4.2, §5) and [`docs/agent_architecture/README.md`](./docs/agent_architecture/README.md) (§2).
- **Reason deferred:** Cross-cutting rewrite across all 8 canonical role templates, 8 role specifications, `iteration_model.md`, and 40 generated agent files. Also changes output-parsing expectations (`<output>...</output>` / `<scratchpad>...</scratchpad>` wrappers and duplicated `<invariants_summary>` blocks) and requires careful evaluation across all 5 harnesses and non-thinking fallback runtimes.
- **High-level implementation outline:**
  1. Replace legacy `extended thinking` / `standard instruction mode` phrasing and mandatory `<scratchpad>` / `<output>` wrappers with capability-based directives steering runtime effort controls (`output_config.effort`, `reasoning.effort`, `thinkingConfig`) and native Structured Outputs (keeping `<scratchpad>` / `<output>` strictly documented as a fallback when native features are unavailable).
  2. Audit and remove redundant ALL-CAPS shouting and duplicated `<invariants_summary>` negative prohibitions across the remaining 7 role templates (the `reviewer` role rubric was already refreshed in the small-fix pass).
  3. Add optional per-role reasoning-effort recommendations (e.g., high effort for architectural audit/verification vs. low/minimal for schema formatting or localized lint fixes) in `harnesses.json` where harnesses support it.
  4. Regenerate all 40 native agent files via `python scripts/generate_agents.py`.
- **Suggested validation steps:**
  1. Run `python scripts/generate_agents.py --check` and confirm zero cross-harness leaks.
  2. Verify every role still enforces its Draft-07 schema contract and boundary invariants.
  3. Spot-test representative prompts on both adaptive-thinking/native-structured-output models and legacy non-thinking fallback runtimes.
  4. Run `python -m unittest discover -s tests -v`.

---

### 6. Strict Structured Outputs JSON Schema Portability & Client-Side Bounds Validation

- **Status:** `Pending`
- **Affected files/modules:** All Draft-07 JSON Schemas in [`workflow/roles/`](./workflow/roles/) and [`workflow/protocols/decision_logic.md`](./workflow/protocols/decision_logic.md), [`workflow/protocols/human_input_and_blockers.md`](./workflow/protocols/human_input_and_blockers.md), [`workflow/protocols/iteration_model.md`](./workflow/protocols/iteration_model.md), [`skills/verify-and-fix/scripts/decision_engine.py`](./skills/verify-and-fix/scripts/decision_engine.py), all 40 generated agent files, [`tests/test_schema_and_link_parity.py`](./tests/test_schema_and_link_parity.py)
- **`docs/` reference:** [`docs/agent_architecture/agentic_software_patterns.md`](./docs/agent_architecture/agentic_software_patterns.md) (§2.2) and [`docs/agent_architecture/prompt_engineering_research.md`](./docs/agent_architecture/prompt_engineering_research.md) (§3.3).
- **Reason deferred:** Breaking schema contract migration. Strict constrained-decoding engines (e.g., OpenAI `strict: true`) reject `minItems`, `maxItems`, `minimum`, `maximum`, certain `oneOf` constructs, non-`required` properties, and `additionalProperties: true` (currently present on `convergence_metrics` in `iteration_model.md`). Requires deciding whether to alter canonical Draft-07 schemas directly or emit a strict-mode projection alongside client-side validation.
- **High-level implementation outline:**
  1. Inventory all unsupported strict-decoding keywords across all 11 schemas (`minItems`, `maxItems`, `minimum`, `maximum`, `default`, `format`, `oneOf`, `additionalProperties: true`, optional keys).
  2. Decide between (a) stripping unsupported keywords from canonical schemas and moving bounds/enum/length checks into a `decision_engine.py validate-schema` command, or (b) generating strict-mode schema projections inside `scripts/generate_agents.py`.
  3. Update `workflow/roles/*.md` and `tests/test_schema_and_link_parity.py` atomically and regenerate all 40 agent files.
- **Suggested validation steps:**
  1. Validate generated strict schemas against provider constrained-decoding compatibility checks (every object has `additionalProperties: false`, all keys in `required`, zero unsupported bounds keywords).
  2. Verify client-side validator rejects invalid lengths/ranges (e.g., empty `target_files`, `confidence_score > 1.0`).
  3. Run `python scripts/generate_agents.py --check` and `python -m unittest discover -s tests -v`.

---

### 7. Raw Execution & Review Transcript Retention, Trace Capture, & 3-Grader Spot-Check Audit Pipeline (`pass@k` / `pass^k`)

- **Status:** `Pending`
- **Affected files/modules:** [`skills/verify-and-fix/scripts/decision_engine.py`](./skills/verify-and-fix/scripts/decision_engine.py), [`workflow/protocols/safeguards_and_gates.md`](./workflow/protocols/safeguards_and_gates.md), [`workflow/protocols/iteration_model.md`](./workflow/protocols/iteration_model.md), [`skills/verify-and-fix/SKILL.md`](./skills/verify-and-fix/SKILL.md), [`scripts/agent_templates/orchestrator.md`](./scripts/agent_templates/orchestrator.md), [`scripts/agent_templates/sub-orchestrator.md`](./scripts/agent_templates/sub-orchestrator.md), [`.gitignore`](./.gitignore), tests
- **`docs/` reference:** [`docs/agent_architecture/verification_and_safeguards.md`](./docs/agent_architecture/verification_and_safeguards.md) (§1.2, §2.2), [`docs/research_dossiers/evaluation/llm_as_a_judge_biases_and_adversarial_review.md`](./docs/research_dossiers/evaluation/llm_as_a_judge_biases_and_adversarial_review.md) (§2.2, §4), and [`docs/research_dossiers/evaluation/swe_bench_verified_and_agent_benchmarking.md`](./docs/research_dossiers/evaluation/swe_bench_verified_and_agent_benchmarking.md) (§2.4, §3); cross-reference [`ARCHITECTURAL_RECOMMENDATIONS.md`](./ARCHITECTURAL_RECOMMENDATIONS.md) (§2.3).
- **Reason deferred:** Introduces a new artifact storage format, retention/redaction policy, and optional eval-metrics reporting (`pass@k` for capability/F2P vs. `pass^k` for regression/P2P) spanning 7+ files while ensuring `.workflow_state.json` remains compact (`<= 100 KB`).
- **High-level implementation outline:**
  1. Define a deterministic directory layout under `.agent_harness/transcripts/<iteration>/<unit_id>/` storing raw Gate 2 stdout/stderr logs and Gate 4 reviewer transcripts separately from `.workflow_state.json`.
  2. Record SHA-256 digests and relative transcript paths inside `episodic_memory.historical_execution_digests` so compaction preserves auditability without state bloat.
  3. Add optional `pass@k` (capability/F2P) and `pass^k` (regression/P2P) aggregation helpers and a periodic human spot-check audit checklist.
- **Suggested validation steps:**
  1. Confirm transcripts persist cleanly across compaction (`compact-state`) and do not push `.workflow_state.json` over 100 KB.
  2. Verify secret/credential redaction safeguards and `.gitignore` behavior before persisting logs.
  3. Run `python -m unittest discover -s tests -v`.

---

### 8. Clean Context Resets (PDR Distillation), Server-Side Context Clearing/Compaction, & Periodic Entropy/GC Agent Passes

- **Status:** `Pending`
- **Affected files/modules:** [`workflow.md`](./workflow.md), [`workflow/protocols/iteration_model.md`](./workflow/protocols/iteration_model.md), [`skills/verify-and-fix/SKILL.md`](./skills/verify-and-fix/SKILL.md), [`scripts/agent_templates/orchestrator.md`](./scripts/agent_templates/orchestrator.md), [`scripts/agent_templates/implementer.md`](./scripts/agent_templates/implementer.md), [`scripts/agent_templates/harnesses.json`](./scripts/agent_templates/harnesses.json), [`skills/verify-and-fix/scripts/decision_engine.py`](./skills/verify-and-fix/scripts/decision_engine.py)
- **`docs/` reference:** [`docs/agent_architecture/agentic_software_patterns.md`](./docs/agent_architecture/agentic_software_patterns.md) (§1, §5.2.6), [`docs/agent_architecture/orchestration_and_iteration.md`](./docs/agent_architecture/orchestration_and_iteration.md) (§3.1), [`docs/agent_architecture/prompt_engineering_research.md`](./docs/agent_architecture/prompt_engineering_research.md) (§2.2), and [`docs/research_dossiers/orchestration/generator_critic_convergence_and_self_correction.md`](./docs/research_dossiers/orchestration/generator_critic_convergence_and_self_correction.md) (§2.1, §3.3).
- **Reason deferred:** Architectural workflow extension touching multi-iteration lifecycle orchestration, inter-round handoff artifact formats, harness compaction configuration, and a new optional GC/entropy-management pass across 7+ files.
- **High-level implementation outline:**
  1. Formalize clean cross-iteration context resets (spawning fresh sessions seeded strictly from `.workflow_state.json`, Git state, and distilled PDR failure facts) distinct from intra-iteration server-side context clearing and compaction.
  2. Define a compact PDR fact-distillation payload for Round 2 Implementer refinement so review feedback appends distilled facts after static context without mutating prior cached prefixes.
  3. Add an optional scheduled entropy-management / GC agent pass to detect doc/code drift, dead wrappers, and pattern violations across long-running iteration campaigns.
- **Suggested validation steps:**
  1. Verify cross-iteration reset handoffs preserve all active tombstones, commit SHAs, and convergence metrics with zero raw conversational carryover.
  2. Confirm prefix stability (static content unchanged before cache breakpoint) on Round 2 dispatches.
  3. Run `python scripts/generate_agents.py --check` and `python -m unittest discover -s tests -v`.

---

### 9. Stateless MCP (`2026-07-28`) Tool Interface, On-Demand Tool Search, & Programmatic Tool Calling

- **Status:** `Pending`
- **Affected files/modules:** New MCP server module/adapter wrapping [`skills/verify-and-fix/scripts/decision_engine.py`](./skills/verify-and-fix/scripts/decision_engine.py), plugin manifests ([`plugin.json`](./plugin.json), [`.antigravity-plugin/plugin.json`](./.antigravity-plugin/plugin.json), [`.claude-plugin/plugin.json`](./.claude-plugin/plugin.json), [`.codex-plugin/plugin.json`](./.codex-plugin/plugin.json), [`.cursor-plugin/plugin.json`](./.cursor-plugin/plugin.json)), [`skills/verify-and-fix/references/`](./skills/verify-and-fix/references/), [`package.json`](./package.json), new integration tests
- **`docs/` reference:** [`docs/agent_architecture/agentic_software_patterns.md`](./docs/agent_architecture/agentic_software_patterns.md) (§3.2), [`docs/agent_architecture/orchestration_and_iteration.md`](./docs/agent_architecture/orchestration_and_iteration.md) (§4.2), and [`docs/agent_architecture/prompt_engineering_research.md`](./docs/agent_architecture/prompt_engineering_research.md) (§2.2).
- **Reason deferred:** Large new subsystem introducing a protocol server, namespaced tool schemas, Streamable HTTP / stateless request-response transport aligned with MCP `2026-07-28`, potential dependencies, manifest updates across all 5 harnesses, and npm packaging changes.
- **High-level implementation outline:**
  1. Expose `decision_engine.py` subcommands as namespaced stateless MCP tools (e.g., `ast_index`, `ast_query`, `gate_check_boundary`, `gate_delta_test`, `state_compact`) returning structured outputs and concise tool-use examples.
  2. Support on-demand tool discovery (Tool Search pattern) and sandboxed programmatic tool calling so batch inspection scripts return distilled summaries rather than raw dumps.
  3. Wire optional MCP configuration across harness manifests without breaking the zero-dependency CLI execution path.
- **Suggested validation steps:**
  1. Verify stateless MCP tool calls succeed independently without session-init handshakes and return schema-valid structured outputs.
  2. Confirm `npm pack --dry-run` hygiene checks and existing CLI invocation tests remain green.
  3. Test tool discovery and execution across at least two supported harnesses.

---

### 10. First-Class Native Structured Patch Tool Parity Alongside Portable `editblock` Contract

- **Status:** `Pending`
- **Affected files/modules:** [`workflow/roles/implementer.md`](./workflow/roles/implementer.md), [`scripts/agent_templates/implementer.md`](./scripts/agent_templates/implementer.md), [`scripts/agent_templates/harnesses.json`](./scripts/agent_templates/harnesses.json), [`skills/verify-and-fix/references/antigravity-tools.md`](./skills/verify-and-fix/references/antigravity-tools.md), [`skills/verify-and-fix/references/claude-tools.md`](./skills/verify-and-fix/references/claude-tools.md), [`skills/verify-and-fix/references/codex-tools.md`](./skills/verify-and-fix/references/codex-tools.md), [`skills/verify-and-fix/references/cursor-tools.md`](./skills/verify-and-fix/references/cursor-tools.md), [`skills/verify-and-fix/references/opencode-tools.md`](./skills/verify-and-fix/references/opencode-tools.md), and 5 generated implementer agent files
- **`docs/` reference:** [`docs/agent_architecture/agentic_software_patterns.md`](./docs/agent_architecture/agentic_software_patterns.md) (§4.1) and [`docs/agent_architecture/prompt_engineering_research.md`](./docs/agent_architecture/prompt_engineering_research.md) (§3.1).
- **Reason deferred:** Spans 8+ source files plus 5 generated agent files and requires updating harness token mappings (`harnesses.json`) so each runtime uses its native structured patch/string-replacement tool as primary transport while keeping `editblock` cleanly as the portable fallback without regressing existing implementer invariants.
- **High-level implementation outline:**
  1. Define per-harness native edit tool preference metadata in `harnesses.json` (e.g., structured diff-patch tools without line-count headers or schema-validated exact string-replacement editors).
  2. Update `scripts/agent_templates/implementer.md` and `workflow/roles/implementer.md` to position native structured edit tools as primary where available and `<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE` (`editblock`) as the portable text-protocol fallback.
  3. Align all 5 `skills/verify-and-fix/references/*-tools.md` guides and regenerate all 40 agent files via `python scripts/generate_agents.py`.
- **Suggested validation steps:**
  1. Run `python scripts/generate_agents.py --check` and confirm zero cross-harness tool-name leaks.
  2. Verify `decision_engine.py parse-editblocks` tests remain green for fallback compatibility.
  3. Run `python -m unittest discover -s tests -v`.
