# Multi-Iteration Loop & State Compaction Protocol

## 1. Multi-Iteration Parameters & Durable Checkpointing
- **Iteration Count ($X$):** Configured at launch (default $X=3$, recommended bounds $1 \le X \le 5$). The full workflow runs from iteration $1$ through $X$ completely autonomously.
- **Durable Checkpointing:** SQLite/JSON durable state store tracking across iterations:
  - Base and active Git commit hashes.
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
4. **Unverified Tombstone Registry:** List of `(file_path, symbol_name, signature_hash)` tuples representing candidate findings confirmed `UNVERIFIED` in earlier rounds. The Auditor receives this list as an explicit constraint (`<suppressed_candidates>`) to permanently eliminate the "Verify Again" trap.

### Deployable Compaction Prompt Template
```markdown
<system_contract>
You are the Workflow State Compaction Controller.
Your objective is to purge conversational memory, tool traces, and terminal logs between iteration rounds while synthesizing an immutable State Delta Payload for Iteration {{next_iteration_number}}.
</system_contract>

<task_definition>
Condense the execution history of Iteration {{current_iteration_number}} into an immutable state delta.
</task_definition>

<raw_iteration_history>
<![CDATA[
{{raw_iteration_logs}}
]]>
</raw_iteration_history>

<operational_constraints>
Emit an immutable JSON payload adhering to the following schema:
{
  "iteration_completed": {{current_iteration_number}},
  "active_git_head": "string (commit SHA)",
  "cumulative_resolved_findings": [
    {"finding_id": "string", "commit_hash": "string", "resolved_files": ["string"]}
  ],
  "unverified_tombstones": [
    {"file_path": "string", "symbol_name": "string", "signature_hash": "string"}
  ],
  "active_regression_test_matrix": [
    {"test_identifier": "string", "test_type": "EXISTING_P2P | SYNTHESIZED_HARNESS", "command": "string"}
  ],
  "cumulative_cost": {
    "tokens_consumed": "integer",
    "financial_spend_usd": "number"
  },
  "canonical_patch_hashes": ["string"]
}
Drop all conversational turns, reasoning traces, and intermediate file views.
</operational_constraints>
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
