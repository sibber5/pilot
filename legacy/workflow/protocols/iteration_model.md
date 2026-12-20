# Multi-Iteration Loop & State Compaction Protocol

## 1. Multi-Iteration Parameters & Durable Checkpointing (Tripartite Memory Tiering v2)
- **Iteration Count ($X$):** Configured at launch (default $X=3$, recommended bounds $1 \le X \le 5$). The full workflow runs from iteration $1$ through $X$ completely autonomously.
- **Durable Checkpointing (`.workflow_state.json`, `state_version: "2.0.0"`):** Deterministic file-based state store partitioned into three explicit memory tiers (with legacy v1 flat payloads deterministically auto-migrated on compaction without data loss):
  - **Top-Level Anchors:** `state_version` (`"2.0.0"`), `iteration_index`, `active_git_head`, `iteration_start_head` (initialized from `git rev-parse workflow/candidate-fixes` so Step 8 diffs `$iteration_start_head..workflow/candidate-fixes`), and `integration_branch`.
  - **`semantic_memory`:** Deterministic AST cache manifest path (`.agent_harness/ast_cache/manifest.json`), `global_symbol_count`, and `indexed_languages`.
  - **`episodic_memory`:** Compact durable history across rounds:
    - `resolved_findings`: Fixed finding IDs and commit SHAs (`git show <commit>`), never raw diff bodies.
    - `unverified_tombstones`: **Unverified Tombstones Registry** of all candidate findings confirmed `UNVERIFIED` across prior rounds (with optional `ast_kind` disambiguation).
    - `exhausted_implementation_findings`: Findings reaching `FAILED_CEILING_REACHED`, `FAILED_REVIEW`, or `CONFLICT_ABORT`.
    - `cumulative_patch_hashes`: Normalized patch oscillation signatures (capped to the last 3 hashes upon compaction — sufficient for 1-, 2-, and 3-cycle detection).
    - `active_regression_test_matrix` and `regression_test_matrix_checksum` (SHA-256).
    - `historical_execution_digests`: Compact SHA-256 execution checksums of pruned historical logs/outputs.
  - **`working_state`:** Transient execution phase (`active_phase`, `active_domain`), cumulative `token_spend` (`prompt_tokens`, `completion_tokens`, `tokens_consumed`, `financial_spend_usd`), and `convergence_metrics`.

```json
{
  "state_version": "2.0.0",
  "iteration_index": 2,
  "active_git_head": "<commit_sha>",
  "iteration_start_head": "<commit_sha>",
  "integration_branch": "workflow/candidate-fixes",
  "semantic_memory": {
    "ast_cache_manifest": ".agent_harness/ast_cache/manifest.json",
    "global_symbol_count": 1420,
    "indexed_languages": ["python", "typescript"]
  },
  "episodic_memory": {
    "resolved_findings": [
      { "finding_id": "AUD-001", "commit_hash": "9f8e7d6c..." }
    ],
    "unverified_tombstones": [
      {
        "canonical_key": "src/core/auth.py::verify_token::bug#ast_kind=functiondef",
        "file_path": "src/core/auth.py",
        "symbol_name": "verify_token",
        "category": "bug",
        "ast_kind": "FunctionDef",
        "signature_hash": "a1b2c3d4...",
        "suppressed_in_iteration": 1
      }
    ],
    "exhausted_implementation_findings": [],
    "cumulative_patch_hashes": ["e3b0c442...", "8f4b23a1..."],
    "active_regression_test_matrix": [],
    "regression_test_matrix_checksum": "9b12a64c...",
    "historical_execution_digests": []
  },
  "working_state": {
    "active_phase": "STAGE_3_PLANNING",
    "active_domain": "core",
    "token_spend": {
      "prompt_tokens": 42100,
      "completion_tokens": 8340,
      "tokens_consumed": 50440,
      "financial_spend_usd": 0.42
    },
    "convergence_metrics": {
      "iterations_completed": 2,
      "total_resolved": 1,
      "total_unverified_tombstones": 1,
      "total_exhausted": 0,
      "oscillation_detected": false
    }
  }
}
```

### Automated 256 KB State Compaction Invariant
At every iteration boundary, the Orchestrator invokes:
```bash
python <PLUGIN_ROOT>/scripts/decision_engine.py compact-state --state-file .workflow_state.json
```
*(or passes `--compact` alongside `diff-hash --history-file .workflow_state.json`).*
- **Auto-Trigger Threshold:** Fires automatically whenever serialized `.workflow_state.json` exceeds **256 KB** (`262,144` bytes; configurable via `--threshold-bytes`), or immediately on `--force`.
- **Legacy v1 Resume Migration (`< 256 KB`):** When resuming an existing `.workflow_state.json` whose `state_version != "2.0.0"` (even if its size is below 256 KB), invoke `python <PLUGIN_ROOT>/scripts/decision_engine.py compact-state --state-file .workflow_state.json --force` once after workspace bootstrap to upgrade it to `2.0.0` before appending to `episodic_memory.*` or `working_state.*`.
- **Bounded Output Invariant:** Deterministically compacts the serialized file strictly to $\le 100\text{ KB}$ (`102,400` bytes) via atomic write (`tempfile` + `fsync` + `os.replace`) by:
  1. Migrating any legacy v1 flat payload into the v2.0.0 tripartite schema.
  2. Hashing verbose historical test outputs, error logs, and iteration transcripts into compact SHA-256 execution digests (`historical_execution_digests` / `archived_history_sha256`).
  3. Retaining strictly the last **3** patch oscillation hashes in `episodic_memory.cumulative_patch_hashes` (while tracking cumulative seen count via `archived_patch_hashes_pruned`).
  4. Pruning verbose resolved finding diffs/details to compact IDs and commit SHAs (`git show <commit>`), and rolling older resolved entries into `archived_resolved_sha256` / `archived_resolved_count` when needed to maintain the 100 KB ceiling.
  5. Strictly preserving **100%** of active `unverified_tombstones`, `exhausted_implementation_findings`, git branch/HEAD anchors, `token_spend`, and core `convergence_metrics` (emitting `COMPACTED_OVER_BUDGET` and a CLI stderr warning only if irreducible active tombstones exceed `target_bytes`).

---

## 2. State Delta Compaction & Anti-Context-Rot Protocol
Between iteration $N$ and $N+1$, conversational memory, intermediate reasoning traces, and raw tool execution logs from previous turns are purged. The Orchestrator constructs an immutable **State Delta Payload** aligned with the v2.0.0 tripartite schema (`state_version: "2.0.0"`, `semantic_memory`, `episodic_memory`, `working_state`; legacy v1 flat payloads using `iteration_completed`, `cumulative_resolved_findings`, `cumulative_cost`, and `patch_history` remain backward-compatible and are deterministically upgraded by `decision_engine.py compact-state`) containing strictly:
1. **Re-Indexed AST Map (`semantic_memory`):** Fresh Tree-sitter PageRank symbol map computed over post-commit repository state.
2. **Resolved Findings Registry (`episodic_memory.resolved_findings`):** List of fixed finding IDs, target files, and commit SHAs (plus `archived_resolved_sha256`/`archived_resolved_count` if older entries rolled).
3. **Active Regression Test Matrix (`episodic_memory.active_regression_test_matrix`):** Deterministic test execution commands (both existing test suites and synthesized harnesses in `.agent_harness/`), plus `regression_test_matrix_checksum`.
4. **Unverified & Exhausted Tombstone Registry (`--ast-kind` Disambiguated):** List of `(file_path, symbol_name, category, ast_kind?, signature_hash)` records representing candidate findings confirmed `UNVERIFIED` in Stage 2, reaching turn ceiling exhaustion (`FAILED_CEILING_REACHED`) in Stage 4, permanently rejected after 2 review rounds (`FAILED_REVIEW`), or aborting rebase realignment (`CONFLICT_ABORT`). The signature hash is computed deterministically via `decision_engine.py tombstone-hash --file <f> --symbol <s> --category <c> [--ast-kind <kind>]`:
   - When `--ast-kind` is provided (e.g., `ClassDef`, `FunctionDef`, `MethodDef`, `PropertyDef`):
     $$\text{signature\_hash} = \text{SHA256}(\text{"v2"} \mathbin{\Vert} \text{NUL} \mathbin{\Vert} \text{file\_path} \mathbin{\Vert} \text{NUL} \mathbin{\Vert} \text{symbol\_name} \mathbin{\Vert} \text{NUL} \mathbin{\Vert} \text{category} \mathbin{\Vert} \text{NUL} \mathbin{\Vert} \text{lower(ast\_kind)})$$
     with `canonical_key = "<file_path>::<symbol_name>::<category>#ast_kind=<lower_ast_kind>"`, preventing `::` delimiter collisions across C++/Rust symbols and disambiguating classes, methods, and properties sharing the same identifier in the same file.
   - When `--ast-kind` is omitted (backward-compatible 3-tuple):
     $$\text{signature\_hash} = \text{SHA256}(\text{file\_path} \mathbin{\Vert} \text{"::"} \mathbin{\Vert} \text{symbol\_name} \mathbin{\Vert} \text{"::"} \mathbin{\Vert} \text{category})$$
   The Auditor receives this list as an explicit constraint (`<suppressed_candidates>`) to permanently eliminate the "Verify Again" trap and redundant implementation churn.

### Deployable Compaction Prompt Template
```markdown
<system_contract>
You are the Workflow State Compaction Controller.
Your objective is to purge conversational memory, tool traces, and terminal logs between iteration rounds while synthesizing an immutable State Delta Payload for Iteration {{next_iteration_number}}.
</system_contract>

<invariants>
1. Synthesize an immutable, fully structured StateDeltaPayload JSON object strictly conforming to the v2.0.0 tripartite schema (legacy v1 flat inputs are deterministically migrated via `decision_engine.py compact-state`).
2. Purge 100% of conversational memory, tool logs, and intermediate reasoning traces.
3. Preserve all resolved findings, tombstones, exhausted findings, regression tests, and cumulative spend accurately across rounds.
</invariants>

<execution_deliberation_directive>
- When operating with native internal reasoning / extended thinking enabled:
  Do not emit conversational commentary, preamble, or intermediate conversational thought; emit the compacted state delta strictly as a validated StateDeltaPayload JSON object inside <output>...</output> tags.
- When operating in standard instruction mode (without native thinking):
  Deliberate inside <scratchpad>...</scratchpad> tags before emitting the JSON payload:
  - Populate `semantic_memory` AST cache metadata, `episodic_memory` registries, and `working_state` phase/spend/convergence counters.
  - Compute tombstone signature hashes for unverified and exhausted findings.
  - Compile the regression test matrix checksum and verify cumulative spend and `total_resolved` counts.
</execution_deliberation_directive>

<operational_constraints>
<!-- Static instructions and Draft-07 JSON Schema placed ahead of volatile history for KV prefix caching -->
Emit an immutable JSON payload strictly conforming to the following Draft-07 JSON Schema (v2.0.0 tripartite schema; legacy v1 keys such as `iteration_completed`, `cumulative_resolved_findings`, `cumulative_cost`, and `patch_history` are auto-migrated when read by `decision_engine.py`):
<output_contract>
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "StateDeltaPayload",
  "type": "object",
  "properties": {
    "state_version": { "type": "string", "const": "2.0.0" },
    "iteration_index": { "type": "integer", "minimum": 0 },
    "active_git_head": { "type": "string" },
    "iteration_start_head": { "type": "string" },
    "integration_branch": { "type": "string" },
    "target_branch": { "type": "string" },
    "semantic_memory": {
      "type": "object",
      "properties": {
        "ast_cache_manifest": { "type": "string" },
        "global_symbol_count": { "type": "integer", "minimum": 0 },
        "indexed_languages": { "type": "array", "items": { "type": "string" } },
        "ast_snapshot_sha256": { "type": "string" }
      },
      "required": ["ast_cache_manifest", "global_symbol_count", "indexed_languages"],
      "additionalProperties": false
    },
    "episodic_memory": {
      "type": "object",
      "properties": {
        "resolved_findings": {
          "type": "array",
          "items": {
            "oneOf": [
              { "type": "string" },
              {
                "type": "object",
                "properties": {
                  "finding_id": { "type": "string" },
                  "commit_hash": { "type": "string" },
                  "resolved_files": { "type": "array", "items": { "type": "string" } },
                  "diff_sha256": { "type": "string" }
                },
                "additionalProperties": false
              }
            ]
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
              "ast_kind": { "type": ["string", "null"] },
              "signature_hash": { "type": "string" },
              "suppressed_in_iteration": { "type": "integer" },
              "evidence_sha256": { "type": "string" }
            },
            "required": ["file_path", "symbol_name", "category", "signature_hash"],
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
              "ast_kind": { "type": ["string", "null"] },
              "signature_hash": { "type": "string" },
              "outcome": { "type": "string" },
              "attempts": { "type": "integer", "minimum": 0 },
              "reason": { "type": "string" },
              "evidence_sha256": { "type": "string" }
            },
            "required": ["finding_id"],
            "additionalProperties": false
          }
        },
        "cumulative_patch_hashes": {
          "type": "array",
          "items": { "type": "string" }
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
        "regression_test_matrix_checksum": { "type": "string" },
        "regression_test_matrix_count": { "type": "integer", "minimum": 0 },
        "historical_execution_digests": {
          "type": "array",
          "items": {
            "type": "object",
            "properties": {
              "source": { "type": "string" },
              "sha256": { "type": "string" },
              "pruned_bytes": { "type": "integer", "minimum": 0 },
              "item_count": { "type": "integer", "minimum": 0 }
            },
            "required": ["source", "sha256", "pruned_bytes"],
            "additionalProperties": false
          }
        },
        "archived_history_sha256": { "type": "string" },
        "archived_entries_count": { "type": "integer", "minimum": 0 },
        "archived_resolved_sha256": { "type": "string" },
        "archived_resolved_count": { "type": "integer", "minimum": 0 },
        "archived_patch_hashes_pruned": { "type": "integer", "minimum": 0 }
      },
      "required": [
        "resolved_findings",
        "unverified_tombstones",
        "exhausted_implementation_findings",
        "cumulative_patch_hashes",
        "active_regression_test_matrix",
        "regression_test_matrix_checksum",
        "historical_execution_digests"
      ],
      "additionalProperties": false
    },
    "working_state": {
      "type": "object",
      "properties": {
        "active_phase": { "type": "string" },
        "active_domain": { "type": "string" },
        "target_branch": { "type": "string" },
        "token_spend": {
          "type": "object",
          "properties": {
            "prompt_tokens": { "type": "integer", "minimum": 0 },
            "completion_tokens": { "type": "integer", "minimum": 0 },
            "tokens_consumed": { "type": "integer", "minimum": 0 },
            "financial_spend_usd": { "type": "number", "minimum": 0 }
          },
          "required": ["prompt_tokens", "completion_tokens", "tokens_consumed", "financial_spend_usd"],
          "additionalProperties": false
        },
        "convergence_metrics": {
          "type": "object",
          "properties": {
            "iterations_completed": { "type": "integer", "minimum": 0 },
            "total_resolved": { "type": "integer", "minimum": 0 },
            "total_unverified_tombstones": { "type": "integer", "minimum": 0 },
            "total_exhausted": { "type": "integer", "minimum": 0 },
            "total_patch_hashes_seen": { "type": "integer", "minimum": 0 },
            "delta_i": { "type": "number" },
            "oscillation_detected": { "type": "boolean" }
          },
          "required": [
            "iterations_completed",
            "total_resolved",
            "total_unverified_tombstones",
            "total_exhausted",
            "oscillation_detected"
          ],
          "additionalProperties": true
        }
      },
      "required": ["active_phase", "active_domain", "token_spend", "convergence_metrics"],
      "additionalProperties": false
    }
  },
  "required": [
    "state_version",
    "iteration_index",
    "active_git_head",
    "iteration_start_head",
    "integration_branch",
    "semantic_memory",
    "episodic_memory",
    "working_state"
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
