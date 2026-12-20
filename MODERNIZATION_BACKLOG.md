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


---

## Refresh Addendum (2026-12-20 — Post-`docs/` Update Audit)

The following entries were appended after auditing the full repository against the refreshed `docs/` corpus (commit `538ac0f`), preserving existing entries #1–#10 intact without modification.

| # | Title | Status | Primary Target Area |
| :-: | :--- | :---: | :--- |
| 11 | Code-Native Repo-Owned Eval Suite & Trace-to-Eval Pipeline (Post–OpenAI Hosted Evals Shutdown) | `Pending` | New repo eval config/suite, `decision_engine.py`, CI workflows, docs |
| 12 | Provider-Aware Prompt Caching Configuration, Prefix-Invalidation Guards, & Cache-Hit Telemetry | `Pending` | `harnesses.json`, templates, `iteration_model.md`, `decision_logic.md`, telemetry checks |
| 13 | Structured Non-Retryable Error Contract (`error_code`, `retryable`, `suggested_action`) in `decision_engine.py` | `Pending` | `decision_engine.py` (`_emit_cli_error` and callers), `tests/test_decision_engine.py`, tests |
| 14 | 2026 Constraint Addendum for Existing Deferred Entries #1, #4, #5, #6, & #8 | `Pending` | Hook/sandbox/model-lifecycle/strict-schema/context-reset implementation specs |

---

### 11. Code-Native Repo-Owned Eval Suite & Trace-to-Eval Pipeline (Post–OpenAI Hosted Evals Shutdown)

- **Status:** `Pending`
- **Affected files/modules:** New repo-owned eval configuration (e.g., `promptfooconfig.yaml` or Python harness under `evals/`), [`.github/workflows/ci.yml`](./.github/workflows/ci.yml), [`skills/verify-and-fix/scripts/decision_engine.py`](./skills/verify-and-fix/scripts/decision_engine.py), [`workflow/protocols/safeguards_and_gates.md`](./workflow/protocols/safeguards_and_gates.md), [`package.json`](./package.json) (if dev dependencies added)
- **`docs/` reference:** [`docs/agent_architecture/verification_and_safeguards.md`](./docs/agent_architecture/verification_and_safeguards.md) (§1.1), [`docs/research_dossiers/evaluation/swe_bench_verified_and_agent_benchmarking.md`](./docs/research_dossiers/evaluation/swe_bench_verified_and_agent_benchmarking.md) (§1, §2.4, §3), and [`docs/research_dossiers/evaluation/llm_as_a_judge_biases_and_adversarial_review.md`](./docs/research_dossiers/evaluation/llm_as_a_judge_biases_and_adversarial_review.md) (§2.2).
- **Reason deferred:** Introduces a new evaluation harness subsystem, potential external dev dependencies (e.g., Promptfoo), CI pipeline changes, and explicit separation of capability vs. regression eval suites; distinct from Entry #7 (which covers raw Gate 2/Gate 4 transcript retention and periodic human spot-check audits).
- **High-level implementation outline:**
  1. Establish a version-controlled, code-native, repo-owned eval suite (e.g., Promptfoo or zero-dependency Python runner) replacing any reliance on legacy hosted Evals platforms (OpenAI hosted Evals API/dashboard, datasets, prompt optimizer, graders, Agent Builder, and `/v1/prompts` shut down Nov 30, 2026).
  2. Partition eval cases into capability evals (graduating to regression guards once mastered) and regression evals (near-100% CI gates) paired with trace-to-eval conversion capturing model calls, tool calls, guardrails, and handoffs.
  3. Wire deterministic code-based assertions alongside calibrated rubric judges and keep prompts stored in repository source control.
- **Suggested validation steps:**
  1. Run the repo-owned eval suite locally and verify deterministic pass/fail thresholds against seeded defect/regression cases.
  2. Verify trace capture converts an observed failure into a repeatable eval test case without bloating `.workflow_state.json`.
  3. Confirm `npm pack --dry-run` excludes eval configs/fixtures from the published plugin bundle.

---

### 12. Provider-Aware Prompt Caching Configuration, Prefix-Invalidation Guards, & Cache-Hit Telemetry

- **Status:** `Pending`
- **Affected files/modules:** [`scripts/agent_templates/harnesses.json`](./scripts/agent_templates/harnesses.json), all 8 templates in [`scripts/agent_templates/`](./scripts/agent_templates/), [`workflow/protocols/decision_logic.md`](./workflow/protocols/decision_logic.md), [`workflow/protocols/iteration_model.md`](./workflow/protocols/iteration_model.md), [`skills/verify-and-fix/SKILL.md`](./skills/verify-and-fix/SKILL.md), all 40 generated agent files
- **`docs/` reference:** [`docs/agent_architecture/prompt_engineering_research.md`](./docs/agent_architecture/prompt_engineering_research.md) (§2.3) and [`docs/research_dossiers/context_and_memory/cognitive_memory_architectures_coala_memgpt.md`](./docs/research_dossiers/context_and_memory/cognitive_memory_architectures_coala_memgpt.md) (§2.2).
- **Reason deferred:** Spans harness metadata, all 8 role templates, protocol docs, and 40 generated agent files; requires provider-specific runtime adapter design across Anthropic, OpenAI, Google Gemini, and DeepSeek caching semantics.
- **High-level implementation outline:**
  1. Model provider-aware caching hints cleanly in harness configuration: Anthropic automatic caching / up to 4 explicit `cache_control` breakpoints with 20-block lookback awareness and mid-conversation `role: "system"` / `tool_addition` updates; OpenAI `prompt_cache_options.ttl` (`30m`/`12h`, replacing deprecated `prompt_cache_retention` on GPT-5.6+), `prompt_cache_key`, `configuration_update` / `allowed_tools`; Google Gemini implicit caching (explicit on 2.5/3 only; note Gemini 4 1.25× cache-write pricing effective Jan 12, 2027); DeepSeek automatic 64-token disk caching.
  2. Document/check minimum cacheable prefix floors (`512`–`4,096` tokens by model tier) so short prefixes do not silently miss cache.
  3. Add optional cache-hit telemetry checks (`cached_tokens`, `cache_write_tokens`, `cachedContentTokenCount`) and ensure static-prefix invariance across `tools`, `system`, schemas, and effort/verbosity settings.
- **Suggested validation steps:**
  1. Verify static prefixes remain byte-identical across turns and exceed the target model's minimum cacheable token floor.
  2. Inspect provider usage telemetry confirming non-zero cache reads across multi-turn agent loops.
  3. Run `python scripts/generate_agents.py --check` and `python -m unittest discover -s tests -v`.

---

### 13. Structured Non-Retryable Error Contract (`error_code`, `retryable`, `suggested_action`) in `decision_engine.py`

- **Status:** `Pending`
- **Affected files/modules:** [`skills/verify-and-fix/scripts/decision_engine.py`](./skills/verify-and-fix/scripts/decision_engine.py) (`_emit_cli_error` at line 409 and CLI/error call sites), [`tests/test_decision_engine.py`](./tests/test_decision_engine.py), [`tests/test_delta_test_gate.py`](./tests/test_delta_test_gate.py), [`tests/test_memory_tiering.py`](./tests/test_memory_tiering.py)
- **`docs/` reference:** [`docs/agent_architecture/agentic_software_patterns.md`](./docs/agent_architecture/agentic_software_patterns.md) (§5.2.3).
- **Reason deferred:** Breaking or additive CLI JSON output schema change across `_emit_cli_error` and all subcommands in `decision_engine.py` (currently emits `{"status": "ERROR", "error": message, "message": message}` without `error_code`, `retryable`, or `suggested_action`), requiring coordinated updates and verification across multiple test suites and downstream consumers.
- **High-level implementation outline:**
  1. Extend `_emit_cli_error` with optional `error_code: str`, `retryable: bool = False`, and `suggested_action: Optional[str] = None` fields while preserving existing `status`/`error`/`message` keys for backward compatibility.
  2. Audit deterministic error call sites across `decision_engine.py` (e.g., invalid paths, missing files, bad JSON/schemas, invalid CLI bounds, integrity mismatches) to supply machine-readable `error_code`, `retryable: false`, and concrete `suggested_action` remediation hints.
  3. Add unit tests validating the error payload contract across representative subcommands.
- **Suggested validation steps:**
  1. Trigger deterministic failure paths (e.g., missing `--diff-file`, invalid `--timeout`, traversal path) and assert `error_code`, `retryable == false`, and non-empty `suggested_action`.
  2. Verify existing callers checking `status`, `error`, and `message` remain unaffected.
  3. Run `python -m unittest discover -s tests -v`.

---

### 14. 2026 Constraint Addendum for Existing Deferred Entries #1, #4, #5, #6, & #8

- **Status:** `Pending`
- **Affected files/modules:** Existing deferred items #1, #4, #5, #6, and #8 above (plus their target modules once scheduled).
- **`docs/` reference:** [`docs/agent_architecture/README.md`](./docs/agent_architecture/README.md) (§1, §3.3, §3.5), [`docs/agent_architecture/agentic_software_patterns.md`](./docs/agent_architecture/agentic_software_patterns.md) (§2.2, §3.1, §5.2.5), [`docs/agent_architecture/orchestration_and_iteration.md`](./docs/agent_architecture/orchestration_and_iteration.md) (§3.1, §4.2), [`docs/agent_architecture/prompt_engineering_research.md`](./docs/agent_architecture/prompt_engineering_research.md) (§1.1, §1.3, §2.3, §3.2–§3.3, §5.2), [`docs/agent_architecture/verification_and_safeguards.md`](./docs/agent_architecture/verification_and_safeguards.md) (§1.2–§1.3, §2.2, §3.1–§3.2), [`docs/research_dossiers/verification/mutation_and_coverage_guided_testing_coverup_repoexec.md`](./docs/research_dossiers/verification/mutation_and_coverage_guided_testing_coverup_repoexec.md) (§1, §2.2–§2.3, §3–§4), and [`docs/research_dossiers/orchestration/generator_critic_convergence_and_self_correction.md`](./docs/research_dossiers/orchestration/generator_critic_convergence_and_self_correction.md) (§2.1, §3).
- **Reason deferred:** Records binding 2026 design constraints introduced in `docs/` refresh commit `538ac0f` without overwriting existing entries #1–#10; each constraint takes effect when its parent deferred item is implemented.
- **High-level implementation outline (addendum constraints by entry):**
  1. **Entry #1 (`verify-mutant`):** Apply the `arXiv:2607.22880` replicability caveat—treat coverage/mutation scores as comparative signal in regression-style settings on presumed-clean code, not standalone proof of real-bug exposure on already-buggy code.
  2. **Entry #4 (Hooks & Sandboxes):** Governance hooks default to **fail-open** and must **explicitly configure fail-closed** on deterministic handlers only (`command`, `http`, `mcp_tool`); LLM-evaluated `prompt`/`agent` handlers do not support fail-closed blocking; preventive write blocking must occur **pre-tool** (post-tool hooks cannot undo completed writes); enforce full 6-stage permission precedence (`hooks → deny → ask → mode → allow → callbacks`, where static `deny`/`ask` override permissive hook allows); scope OS sandboxing accurately as **shell/terminal + child processes only** (file, web, hook, local MCP, and LSP calls sit outside it), requiring WSL2 on Windows and hard-fail configuration against unsandboxed fallback warnings.
  3. **Entry #5 (Prompt Modernization):** Remove deprecated **assistant message prefills** (HTTP `400` on Claude 4.6+/5.x), replace manual `budget_tokens` (deprecated on 4.6, HTTP `400` on 4.7+/5.x) with `output_config.effort` / `reasoning.effort` / `thinkingConfig`, drop any hardcoded model brand conditionals in favor of capability-based directives, and account for retired/deprecated Claude model schedules (`3.7 Sonnet`, `3.5 Haiku`, `3 Haiku`, `Sonnet 4`, `Opus 4`, `Opus 4.1`, `Sonnet 4.5` retired; `Opus 4.5` retiring `2027-01-22`).
  4. **Entry #6 (Strict JSON Schemas):** Account for Anthropic raw-API keyword rejections (`minimum`, `maximum`, `multipleOf`, `minLength`, `maxLength`, `maxItems`, and `minItems > 1` return HTTP `400`; only `minItems` of `0`/`1` accepted) alongside OpenAI's rejection of `minItems`/`maxItems`/`minimum`/`maximum`, and preserve the caveat that constrained decoding guarantees syntactic schema shape, not semantic accuracy.
  5. **Entry #8 (Context Resets & Compaction):** Explicitly weigh the prompt-cache invalidation trade-off (context clearing and compaction invalidate cached prefixes from the modified point onward, so batch above a token threshold), and treat forced generator context resets as model-dependent scaffolding that can be pruned on newer frontier models that mitigate context anxiety natively (while retaining fresh-context *evaluator* isolation).
- **Suggested validation steps:**
  1. Verify each parent item (#1, #4, #5, #6, #8) includes test assertions covering its corresponding addendum constraint above before closing.
  2. For Entry #4 specifically, test that hook crash/timeout/malformed output blocks the tool call on deterministic handlers and that static `deny` overrides permissive hook `allow`.
  3. For Entry #6 specifically, verify strict projections pass both OpenAI `strict: true` and Anthropic `output_config.format` keyword rules.
