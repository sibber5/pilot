# Multi-Iteration Loop & State Compaction Protocol

## 1. Multi-Iteration Parameters
- **Iteration Count ($X$):** Configured at launch (default $X=3$, recommended bounds $1 \le X \le 5$). The full workflow runs from iteration $1$ through $X$ completely autonomously.
- **Durable Checkpointing:** SQLite/JSON durable state store tracking:
  - Base and active Git commit hashes.
  - Cumulative resolved findings registry.
  - Cumulative Pass-to-Pass regression test matrix.
  - Cumulative token consumption and financial spend.
  - Patch oscillation signature history.

## 2. State Delta Compaction (Anti-Context-Rot)
Between iteration $N$ and $N+1$, conversational memory and raw tool execution logs from previous turns are purged. The Orchestrator constructs a clean, compact context payload containing only:
1. Current repository AST map (re-indexed post-commits).
2. List of resolved finding IDs and associated commit hashes.
3. Active regression test assertions.

## 3. Convergence & Termination Criteria
The iteration loop terminates deterministically when any of the following occur:
1. **True Convergence ($\Delta I = 0$):** Zero candidate findings confirmed in Stage 2. Workflow exits with `STATUS_CONVERGED`.
2. **Patch Oscillation Detection:** Flip-flop edits detected across rounds:
   $$\text{Hash}(\text{Patch}_N) == \text{Hash}(\text{Patch}_{N-2})$$
   Halts immediately with `STATUS_OSCILLATION_DETECTED`, rolling back oscillating changes and alerting the user.
3. **Iteration Cap:** Reaches iteration ceiling $X$. Exits with `STATUS_MAX_ITERATIONS_REACHED`.
4. **Budget Ceiling:** Exceeds token or financial cost ceiling. Halts with `STATUS_BUDGET_EXCEEDED`.
