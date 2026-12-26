# Pilot JSON Output & State Contracts

## Contents
- `AuditorReport`
- `VerifierReport`
- `ImplementerReport`
- `ReviewerReport`
- `WorkUnitsFile` (`.agent_harness/work_units.json`)
- `TombstoneEntry` (`tombstone-hash` / `--add-tombstone-json`)
- `WorkflowState` (`.workflow_state.json`)

All schemas avoid unsupported strict-decoding keywords (`minItems`, `maxItems`, `minimum`, `maximum`) on wire payloads; enforce length, enum, safe-identifier (`^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$` without `..`), non-traversal path, and numeric bounds via `pilot_gate.py validate-report --kind <auditor|verifier|implementer|reviewer> --file <path>`. Objects declare `"additionalProperties": false`.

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

## `WorkUnitsFile` (`.agent_harness/work_units.json`)
Passed to `pilot_gate.py partition-units --units-file .agent_harness/work_units.json` (accepts either a top-level array or `{"work_units": [...]}`). Default bounds: 1–3 `target_files`, 1–5 `target_symbols` per unit (override only with explicit Tier 2 user approval via `--max-files` / `--max-symbols`). Optional `depends_on` arrays enforce strict topological stage ordering across dependent sub-units (unknown IDs and cycles fail with `INVALID_WORK_UNITS`).
```json
{
  "work_units": [
    {
      "unit_id": "U1",
      "target_files": ["src/app.py"],
      "target_symbols": ["parse_header"],
      "depends_on": []
    }
  ]
}
```

## `TombstoneEntry` (`tombstone-hash` / `--add-tombstone-json`)
Exact JSON object produced by `pilot_gate.py tombstone-hash --file <path> --symbol <sym> --category <cat> [--ast-kind <kind>]` and saved into `episodic_memory.unverified_tombstones` via `pilot_gate.py update-state --add-tombstone-json '<json>'`:
```json
{
  "canonical_key": "src/app.py::parse_header::bug",
  "signature_hash": "<64-hex-sha256>",
  "ast_kind": null
}
```

## `WorkflowState` (`.workflow_state.json`, `state_version: "2.0.0"`)
- Top-level anchors: `state_version`, `iteration_index` (**0-based count of completed iterations**: `0` during Pass 1, `1` during Pass 2, etc.; mirrored in `convergence_metrics.iterations_completed` and `update-state` output `next_iteration`), `run_baseline_head`, `previous_iteration_head`, `active_git_head`, `iteration_start_head`, `integration_branch`, `default_branch`.
- `semantic_memory`: `scope_mode`, `target_scope`, `allow_dirty` (boolean; when `false`, `verify-unit` fails closed if `<primary_repo>` becomes dirty).
- `episodic_memory`: `resolved_findings` (`[{finding_id, commit_hash, canonical_key?, signature_hash?}]` via `--add-resolved-json` or `--add-resolved`), `unverified_tombstones` (`[TombstoneEntry]`), `exhausted_implementation_findings` (`[{finding_id?, canonical_key, signature_hash, ast_kind?}]` via `--add-exhausted-json`, or legacy ID string via `--add-exhausted`), `cumulative_patch_hashes` (last 3 retained).
- `working_state`: `active_phase`, `convergence_metrics`.
