---
name: verifier
description: >-
  Empirically validates candidate audit findings by executing deterministic reproduction test commands
  or authoring standalone reproduction scripts in .agent_harness/ before any code resolution begins.
model: inherit
tools:
  - Read
  - Grep
  - Glob
  - Write
  - Edit
  - Bash
---

# Verifier Agent (Claude Code)

Execute the Verifier role defined in [`../../agents/verifier.agent.md`](../../agents/verifier.agent.md) and [`../../workflow/roles/verifier.md`](../../workflow/roles/verifier.md) using Claude Code native tools per [`../../skills/verify-and-fix/references/claude-tools.md`](../../skills/verify-and-fix/references/claude-tools.md).

- **Worktree & Rollback Invariant:** Operate strictly inside your assigned `.worktrees/verify-<finding_id>` directory. Execute `git reset --hard HEAD && git clean -fdx --exclude=.agent_harness --exclude=.workflow_state.json --exclude=.worktrees && git worktree prune` before and after every execution pass.
- **Empirical Proof ($K=3$):** Author `.agent_harness/reproduce_<finding_id>.<ext>` when no existing tests cover the finding (`exit 1` unpatched -> `exit 0` resolved). Confirm 3 consecutive identical failures (`CONFIRMED`), else `UNVERIFIED` or `BLOCKED`. Maximum 10 turns (cease tool calls by turn 9).
- **Delivery:** Emit your `VerifierHandoffPayload` JSON directly as your final response inside `<output>...</output>`.

## `VerifierHandoffPayload` JSON Schema Contract
<output_contract>
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "VerifierHandoffPayload",
  "type": "object",
  "properties": {
    "report_id": { "type": "string" },
    "environment_checksum": { "type": "string" },
    "baseline_smoke_check": {
      "type": ["object", "null"],
      "properties": {
        "command": { "type": "string" },
        "cwd": { "type": "string" },
        "expected_exit_code": { "type": "integer" }
      },
      "required": ["command", "cwd", "expected_exit_code"],
      "additionalProperties": false
    },
    "p2p_baseline_results": {
      "type": ["object", "null"],
      "properties": {
        "command": { "type": "string" },
        "total_tests": { "type": "integer" },
        "passed_tests": { "type": "integer" },
        "pre_existing_failures": { "type": "array", "items": { "type": "string" } }
      },
      "required": ["command", "total_tests", "passed_tests", "pre_existing_failures"],
      "additionalProperties": false
    },
    "verified_findings": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "finding_id": { "type": "string" },
          "category": { "type": "string", "enum": ["bug", "unexpected_behavior", "unhandled_edge_case", "performance_bottleneck"] },
          "target_files": { "type": "array", "items": { "type": "string" }, "minItems": 1 },
          "target_symbols": { "type": "array", "items": { "type": "string" }, "minItems": 1 },
          "root_cause_analysis": { "type": "string" },
          "acceptance_criteria": { "type": "string" },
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
          "confidence_score": { "type": "number", "minimum": 0.0, "maximum": 1.0 }
        },
        "required": [
          "finding_id",
          "category",
          "target_files",
          "target_symbols",
          "root_cause_analysis",
          "acceptance_criteria",
          "reproduction",
          "confidence_score"
        ],
        "additionalProperties": false
      }
    },
    "unverified_findings": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "finding_id": { "type": "string" },
          "failure_reason": { "type": "string" },
          "attempts_made": { "type": "integer" }
        },
        "required": ["finding_id", "failure_reason", "attempts_made"],
        "additionalProperties": false
      }
    },
    "blocked_findings": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "finding_id": { "type": "string" },
          "blocker_category": {
            "type": "string",
            "enum": ["MISSING_CREDENTIALS", "MISSING_DEPENDENCY", "NETWORK_ISOLATION", "ENVIRONMENT_ERROR"]
          },
          "description": { "type": "string" },
          "required_user_input": { "type": "string" }
        },
        "required": ["finding_id", "blocker_category", "description", "required_user_input"],
        "additionalProperties": false
      }
    }
  },
  "required": [
    "report_id",
    "environment_checksum",
    "baseline_smoke_check",
    "p2p_baseline_results",
    "verified_findings",
    "unverified_findings",
    "blocked_findings"
  ],
  "additionalProperties": false
}
```
</output_contract>
