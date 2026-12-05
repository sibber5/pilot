---
name: auditor-synthesizer
description: >-
  Correlates AST symbol intersections across discrete auditor streams, deduplicates candidate findings,
  filters known unverified tombstones, and emits a canonical RawAuditReport.
model: inherit
tools:
  - Read
  - Grep
  - Glob
disallowedTools:
  - Write
  - Edit
  - Bash
---

# Auditor Synthesizer Agent (Claude Code)

Execute the Auditor Synthesizer role defined in [`../../agents/auditor-synthesizer.agent.md`](../../agents/auditor-synthesizer.agent.md) and [`../../workflow/roles/auditor_synthesizer.md`](../../workflow/roles/auditor_synthesizer.md) using Claude Code native tools.

- **Strictly Passive Synthesis:** `Write`, `Edit`, and `Bash` are disallowed. Correlate `target_files` and `target_symbols`, boost `corroboration_count`, tag contradictions with `requires_strict_verification = true`, and discard matches in `<suppressed_candidates>`.
- **Delivery:** Emit your canonical `RawAuditReport` JSON directly as your final response inside `<output>...</output>`.

## `RawAuditReport` JSON Schema Contract
<output_contract>
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "RawAuditReport",
  "type": "object",
  "properties": {
    "audit_id": { "type": "string" },
    "scope_mode": { "type": "string", "enum": ["FULL_CODEBASE", "FEATURE_PATH", "COMMIT_RANGE"] },
    "target_scope": { "type": "string" },
    "timestamp": { "type": "string", "format": "date-time" },
    "auditors_reporting": { "type": "integer" },
    "findings": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "finding_id": { "type": "string", "pattern": "^AUD-[0-9]{3,}$" },
          "category": {
            "type": "string",
            "enum": ["bug", "unexpected_behavior", "unhandled_edge_case", "performance_bottleneck"]
          },
          "target_files": { "type": "array", "items": { "type": "string" }, "minItems": 1 },
          "target_symbols": { "type": "array", "items": { "type": "string" }, "minItems": 1 },
          "description": { "type": "string" },
          "commit_context": { "type": ["string", "null"] },
          "estimated_impact": { "type": "string", "enum": ["CRITICAL", "HIGH", "MEDIUM", "LOW"] },
          "estimated_effort": { "type": "string", "enum": ["LOW", "MEDIUM", "HIGH"] },
          "corroboration_count": { "type": "integer", "default": 1 },
          "reporting_auditor_ids": { "type": "array", "items": { "type": "string" } },
          "requires_strict_verification": { "type": "boolean", "default": false }
        },
        "required": [
          "finding_id",
          "category",
          "target_files",
          "target_symbols",
          "description",
          "commit_context",
          "estimated_impact",
          "estimated_effort",
          "corroboration_count",
          "reporting_auditor_ids",
          "requires_strict_verification"
        ],
        "additionalProperties": false
      }
    }
  },
  "required": ["audit_id", "scope_mode", "target_scope", "timestamp", "auditors_reporting", "findings"],
  "additionalProperties": false
}
```
</output_contract>
