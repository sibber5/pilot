# Pilot JSON Output & State Contracts

All schemas avoid unsupported strict-decoding keywords (`minItems`, `maxItems`, `minimum`, `maximum`) on wire payloads; enforce length, enum, and numeric bounds via `pilot_gate.py validate-report --kind <auditor|verifier|implementer|reviewer> --file <path>`. Objects declare `"additionalProperties": false`.

## `AuditorReport`
```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["lens", "scope", "findings"],
  "properties": {
    "lens": { "type": "string" },
    "scope": { "type": "string" },
    "findings": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["finding_id", "category", "severity", "file_path", "symbol_name", "summary", "evidence"],
        "properties": {
          "finding_id": { "type": "string" },
          "category": { "type": "string", "enum": ["bug", "edge_case", "performance", "concurrency", "security"] },
          "severity": { "type": "string", "enum": ["high", "medium", "low"] },
          "file_path": { "type": "string" },
          "symbol_name": { "type": "string" },
          "ast_kind": { "type": ["string", "null"] },
          "summary": { "type": "string" },
          "evidence": { "type": "string" }
        }
      }
    }
  }
}
```

## `VerifierReport`
```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["finding_id", "status", "runs_attempted", "runs_failed_unpatched", "reproduction_command", "harness_file", "evidence", "blocker_reason"],
  "properties": {
    "finding_id": { "type": "string" },
    "status": { "type": "string", "enum": ["CONFIRMED", "UNVERIFIED", "BLOCKED"] },
    "runs_attempted": { "type": "integer" },
    "runs_failed_unpatched": { "type": "integer" },
    "reproduction_command": { "type": ["string", "null"] },
    "harness_file": { "type": ["string", "null"] },
    "evidence": { "type": "string" },
    "blocker_reason": { "type": ["string", "null"] }
  }
}
```

## `ImplementerReport`
```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["unit_id", "finding_id", "status", "modified_files", "f2p_command", "f2p_exit_code", "summary", "counter_proof"],
  "properties": {
    "unit_id": { "type": "string" },
    "finding_id": { "type": "string" },
    "status": { "type": "string", "enum": ["PATCHED", "FAILED_CEILING_REACHED", "BLOCKED"] },
    "modified_files": { "type": "array", "items": { "type": "string" } },
    "f2p_command": { "type": "string" },
    "f2p_exit_code": { "type": ["integer", "null"] },
    "summary": { "type": "string" },
    "counter_proof": { "type": ["string", "null"] }
  }
}
```
*Contract note:* When returning a counter-proof without code edits, `counter_proof` must hold **only the exact executable command** (run via `pilot_gate.py run-test-cmd`); record the raw output summary in `summary`.

## `ReviewerReport`
```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["unit_id", "verdict", "findings", "summary"],
  "properties": {
    "unit_id": { "type": "string" },
    "verdict": { "type": "string", "enum": ["APPROVED", "CHANGES_REQUESTED"] },
    "findings": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["category", "file_path", "line_hint", "issue", "reproduction_hypothesis"],
        "properties": {
          "category": { "type": "string", "enum": ["correctness", "safety_boundary", "contract_drift", "verification"] },
          "file_path": { "type": "string" },
          "line_hint": { "type": "string" },
          "issue": { "type": "string" },
          "reproduction_hypothesis": { "type": "string" }
        }
      }
    },
    "summary": { "type": "string" }
  }
}
```

## `WorkflowState` (`.workflow_state.json`, `state_version: "2.0.0"`)
- Top-level anchors: `state_version`, `iteration_index`, `run_baseline_head`, `previous_iteration_head`, `active_git_head`, `iteration_start_head`, `integration_branch`, `default_branch`.
- `semantic_memory`: `scope_mode`, `target_scope`.
- `episodic_memory`: `resolved_findings` (`[{finding_id, commit_hash}]`), `unverified_tombstones`, `exhausted_implementation_findings`, `cumulative_patch_hashes` (last 3 retained).
- `working_state`: `active_phase`, `convergence_metrics`.
