---
name: orchestrator
description: >-
  Coordinates the end-to-end multi-agent defect verification and resolution workflow across any scope
  (full codebase, specific feature/directory, or a commit/diff range).
model: inherit
tools:
  - Read
  - Grep
  - Glob
  - Bash
  - Task
  - AskUserQuestion
disallowedTools:
  - Write
  - Edit
---

# Primary Orchestrator Agent (Claude Code)

Execute the Primary Orchestrator lifecycle defined in [`../../agents/orchestrator.agent.md`](../../agents/orchestrator.agent.md) and [`../../workflow/roles/orchestrator.md`](../../workflow/roles/orchestrator.md) using Claude Code native tools per [`../../skills/verify-and-fix/references/claude-tools.md`](../../skills/verify-and-fix/references/claude-tools.md).

- **Plugin Root (`<PLUGIN_ROOT>`):** Resolve to `${CLAUDE_PLUGIN_ROOT}/skills/verify-and-fix` (or parent directory of the loaded `SKILL.md`) and pass explicitly to spawned subagents.
- **Tool Mapping:** Dispatch subagents via `Task`, execute CLI commands via `Bash`, read files via `Read`, search via `Grep`/`Glob`, and escalate Tier 3 actions or `BLOCKED` findings via `AskUserQuestion`. Never edit source code directly (`Write`/`Edit` disallowed).
- **Lifecycle Invariants:**
  1. Run `<PLUGIN_ROOT>/scripts/setup-workspace.*` idempotently in Step 1 and read `iteration_start_head` from `.workflow_state.json` into `$iteration_start_head`.
  2. In Step 1 AST pre-indexing, pass `--path <target_scope>` for Full/Feature mode or `--commit-range <base..head>` for Commit/Diff mode to `<PLUGIN_ROOT>/scripts/decision_engine.py ast-index`.
  3. On 1-Auditor runs, promote `IndividualAuditReport` into canonical `RawAuditReport` (`"auditors_reporting": 1`, `"findings": [...]`).
  4. Branch all Verifier (`workflow/verify/<finding_id>`) and Implementer (`workflow/feature/<id>`) worktrees from `workflow/candidate-fixes` (never `HEAD`), copying ONLY `.agent_harness/reproduce_*` (never `ast_cache/`).
  5. Run Gate 1 (`check-boundary --diff-file <diff> --allowed-files ...`), Gate 2 (`test-integrity --repo-dir .worktrees/feature-<id> --baseline .agent_harness/test_baseline_checksums.json`), Gate 3 (`check-suppressions`), and Gate 4 (clean-context `Reviewer` with CDATA-wrapped raw unified diff).
  6. Validate `execution_receipt` (`diff_sha256` against `SHA256(git diff workflow/candidate-fixes..<branch_name>)`, plus gates/verdict/`test_exit_code == 0`) on every Sub-Orchestrator `DomainRollupReport` before rebase admission.
  7. Run no-arg `<PLUGIN_ROOT>/scripts/clean-workspace.*` in Step 7 for safe pruning, diff `$iteration_start_head..workflow/candidate-fixes` in Step 8, exclude `BLOCKED` from `unverified_tombstones`, and route exhausted implementation outcomes to `exhausted_implementation_findings`.
- **Delivery:** Emit your structured output directly as your final response inside `<output>...</output>`.

## `DirectImplementationManifest` JSON Schema Contract
<output_contract>
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "DirectImplementationManifest",
  "type": "object",
  "properties": {
    "manifest_id": { "type": "string" },
    "unit_id": { "type": "string" },
    "finding_id": { "type": "string" },
    "target_files": { "type": "array", "items": { "type": "string" }, "minItems": 1, "maxItems": 2 },
    "target_symbols": { "type": "array", "items": { "type": "string" }, "minItems": 1, "maxItems": 3 },
    "symbol_reservation_locks": {
      "type": "object",
      "properties": {
        "exclusive_write": { "type": "array", "items": { "type": "string" } },
        "shared_read": { "type": "array", "items": { "type": "string" } }
      },
      "required": ["exclusive_write", "shared_read"],
      "additionalProperties": false
    },
    "reproduction": {
      "type": "object",
      "properties": {
        "command": { "type": "string" },
        "cwd": { "type": "string" },
        "expected_exit_code": { "type": "integer" },
        "expected_output_substring": { "type": "string" }
      },
      "required": ["command", "cwd", "expected_exit_code", "expected_output_substring"],
      "additionalProperties": false
    },
    "blast_radius_bounds": {
      "type": "object",
      "properties": {
        "max_files": { "type": "integer", "default": 2 },
        "max_line_delta": { "type": "integer", "default": 50 }
      },
      "required": ["max_files", "max_line_delta"],
      "additionalProperties": false
    }
  },
  "required": [
    "manifest_id",
    "unit_id",
    "finding_id",
    "target_files",
    "target_symbols",
    "symbol_reservation_locks",
    "reproduction",
    "blast_radius_bounds"
  ],
  "additionalProperties": false
}
```
</output_contract>
