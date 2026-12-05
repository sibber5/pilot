# Multi-Iteration Loop & State Compaction Protocol

## 1. Multi-Iteration Parameters & Durable Checkpointing
- **Iteration Count ($X$):** Configured at launch (default $X=3$, recommended bounds $1 \le X \le 5$). The full workflow runs from iteration $1$ through $X$ completely autonomously.
- **Durable Checkpointing:** SQLite/JSON durable state store tracking across iterations:
  - Base, `iteration_start_head`, and active Git commit hashes (tracked in `.workflow_state.json`, with `iteration_start_head` initialized from `git rev-parse workflow/candidate-fixes` so Step 8 diffs `$iteration_start_head..workflow/candidate-fixes`).
  - Cumulative resolved findings registry.
  - **Unverified Tombstones Registry:** Registry of all candidate findings confirmed `UNVERIFIED` across prior rounds.
  - Cumulative Pass-to-Pass regression test matrix (including synthesized `.agent_harness/` scripts).
  - Cumulative token consumption and financial spend.
  - Normalized patch oscillation signature history.

---

## 2. State Delta Compaction & Anti-Context-Rot Protocol
Between iteration $N$ and $N+1$, conversational memory, intermediate reasoning traces, and raw tool execution logs from previous turns are purged. The Orchestrator constructs an immutable **State Delta Payload** containing strictly:
1. **Re-Indexed AST Map:** Fresh Tree-sitter PageRank symbol map computed over post-commit repository state.
2. **Resolved Findings Registry:** List of fixed finding IDs, target files, and commit SHAs.
3. **Active Regression Test Matrix:** Deterministic test execution commands (both existing test suites and synthesized harnesses in `.agent_harness/`).
4. **Unverified & Exhausted Tombstone Registry:** List of `(file_path, symbol_name, category, signature_hash)` tuples representing candidate findings confirmed `UNVERIFIED` in Stage 2, reaching turn ceiling exhaustion (`FAILED_CEILING_REACHED`) in Stage 4, permanently rejected after 2 review rounds (`FAILED_REVIEW`), or aborting rebase realignment (`CONFLICT_ABORT`). The signature hash is computed deterministically as:
   $$\text{signature\_hash} = \text{SHA256}(\text{file\_path} \mathbin{\Vert} \text{symbol\_name} \mathbin{\Vert} \text{category})$$
   The Auditor receives this list as an explicit constraint (`<suppressed_candidates>`) to permanently eliminate the "Verify Again" trap and redundant implementation churn.

### Deployable Compaction Prompt Template
```markdown
<system_contract>
You are the Workflow State Compaction Controller.
Your objective is to purge conversational memory, tool traces, and terminal logs between iteration rounds while synthesizing an immutable State Delta Payload for Iteration {{next_iteration_number}}.
</system_contract>

<invariants>
1. Synthesize an immutable, fully structured StateDeltaPayload JSON object strictly conforming to the schema.
2. Purge 100% of conversational memory, tool logs, and intermediate reasoning traces.
3. Preserve all resolved findings, tombstones, exhausted findings, regression tests, and cumulative spend accurately across rounds.
</invariants>

<execution_deliberation_directive>
- When operating with native internal reasoning / extended thinking enabled:
  Do not emit conversational commentary, preamble, or intermediate conversational thought; emit the compacted state delta strictly as a validated StateDeltaPayload JSON object inside <output>...</output> tags.
- When operating in standard instruction mode (without native thinking):
  Deliberate inside <scratchpad>...</scratchpad> tags before emitting the JSON payload:
  - Verify all resolved finding IDs and commit SHAs.
  - Compute tombstone signature hashes for unverified and exhausted findings.
  - Compile the regression test matrix and update cumulative cost.
</execution_deliberation_directive>

<operational_constraints>
<!-- Static instructions and Draft-07 JSON Schema placed ahead of volatile history for KV prefix caching -->
Emit an immutable JSON payload strictly conforming to the following Draft-07 JSON Schema:
<output_contract>
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "StateDeltaPayload",
  "type": "object",
  "properties": {
    "iteration_completed": { "type": "integer" },
    "active_git_head": { "type": "string" },
    "cumulative_resolved_findings": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "finding_id": { "type": "string" },
          "commit_hash": { "type": "string" },
          "resolved_files": { "type": "array", "items": { "type": "string" } }
        },
        "required": ["finding_id", "commit_hash", "resolved_files"],
        "additionalProperties": false
      }
    },
    "unverified_tombstones": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "canonical_key": { "type": "string" },
          "file_path": { "type": "string" },
          "symbol_name": { "type": "string" },
          "category": { "type": "string" },
          "signature_hash": { "type": "string" }
        },
        "required": ["canonical_key", "file_path", "symbol_name", "category", "signature_hash"],
        "additionalProperties": false
      }
    },
    "exhausted_implementation_findings": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "finding_id": { "type": "string" },
          "file_path": { "type": "string" },
          "symbol_name": { "type": "string" },
          "category": { "type": "string" },
          "signature_hash": { "type": "string" },
          "reason": { "type": "string" }
        },
        "required": ["finding_id", "file_path", "symbol_name", "category", "signature_hash", "reason"],
        "additionalProperties": false
      }
    },
    "active_regression_test_matrix": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "test_identifier": { "type": "string" },
          "test_type": { "type": "string", "enum": ["EXISTING_P2P", "SYNTHESIZED_HARNESS"] },
          "command": { "type": "string" }
        },
        "required": ["test_identifier", "test_type", "command"],
        "additionalProperties": false
      }
    },
    "cumulative_cost": {
      "type": "object",
      "properties": {
        "tokens_consumed": { "type": "integer" },
        "financial_spend_usd": { "type": "number" }
      },
      "required": ["tokens_consumed", "financial_spend_usd"],
      "additionalProperties": false
    },
    "patch_history": {
      "type": "array",
      "items": { "type": "string" }
    }
  },
  "required": [
    "iteration_completed",
    "active_git_head",
    "cumulative_resolved_findings",
    "unverified_tombstones",
    "exhausted_implementation_findings",
    "active_regression_test_matrix",
    "cumulative_cost",
    "patch_history"
  ],
  "additionalProperties": false
}
```
</output_contract>
Drop all conversational turns, reasoning traces, and intermediate file views.
</operational_constraints>

<task_definition>
Condense the execution history of Iteration {{current_iteration_number}} into an immutable state delta.
</task_definition>

<raw_iteration_history>
<![CDATA[
{{raw_iteration_logs}}
]]>
</raw_iteration_history>

<invariants_summary>
1. Emit strictly validated StateDeltaPayload JSON within <output>...</output> tags.
2. Purge all conversational fluff and intermediate traces to guarantee zero context rot across iterations.
3. Accurately maintain tombstones and regression matrices across lifecycle transitions.
</invariants_summary>
```

---

## 3. Convergence & Termination Criteria
The iteration loop terminates deterministically when any of the following criteria are met:

1. **True Convergence ($\Delta I = 0$):**
   - In Iteration 1: Zero candidate findings discovered by Auditor $\implies$ exits cleanly with `STATUS_NO_FINDINGS_DISCOVERED`.
   - In Iteration $N > 1$: Zero candidate findings confirmed by Verifier $\implies$ exits cleanly with `STATUS_CONVERGED`.
2. **All Candidates Unverified Guard:**
   If the Auditor discovered candidate findings, but 100% of candidate findings failed reproduction in Stage 2, the workflow terminates with `STATUS_ALL_CANDIDATES_UNVERIFIED`. It outputs detailed diagnostic failure traces for each candidate rather than falsely claiming convergence.
3. **Blocked Findings Human-Input Trigger:**
   If confirmed findings $\Delta I = 0$ but blocked findings count $> 0$, execution **does not converge**. It pauses and triggers the Human Escalation modal for the blocked items.
4. **Normalized Patch Oscillation Detection:**
   To prevent flip-flop loops between alternate implementations across rounds, the runtime computes normalized patch hashes:
   $$\text{PatchHash}_N = \text{SHA256}(\text{Canonicalize}(\text{Diff}_N))$$
   where `Canonicalize` strips file header indices, line number chunks (`@@ ... @@`), comments, and leading/trailing whitespace.
   - If $\text{PatchHash}_N == \text{PatchHash}_{N-2}$: The runtime halts immediately with `STATUS_OSCILLATION_DETECTED`, rolls back oscillating changes, and alerts the user.
5. **Iteration Cap:** Reaches user-specified iteration ceiling $X$. Exits with `STATUS_MAX_ITERATIONS_REACHED`.
6. **Budget Ceiling:** Exceeds token or financial cost ceiling. Halts immediately with `STATUS_BUDGET_EXCEEDED`.
