# Orchestrator Decision Logic & Concurrency Protocol

## 1. Environment & Scope Profiling Logic
At execution launch, the Orchestrator probes the target environment to configure execution parameters:
- **Scope Detection:**
  - *Full Codebase:* Entire repository active.
  - *Feature / Subsystem:* Path filter active; Tree-sitter map restricted to subtree.
  - *Commit / Diff Range:* Commit range (`git diff A..B`) analyzed; Auditor restricted to modified AST nodes and direct callers.
- **Test Infrastructure Discovery:**
  - Probes for configuration files (`pytest.ini`, `package.json`, `Cargo.toml`, `*.sln`, `go.mod`, `pom.xml`).
  - If test runners are present: Sets `TEST_MODE = EXISTING_SUITE`.
  - If no test runner or test files exist: Sets `TEST_MODE = SYNTHESIZED_HARNESS`.

## 2. "Plan vs. No-Plan" Task Complexity Metric ($T_C$)
To prevent the planning churn documented in Agentless while maintaining rigorous decomposition on complex refactors, the Orchestrator calculates $T_C$:

$$T_C = w_f \cdot F_{\text{count}} + w_s \cdot S_{\text{count}} + w_d \cdot D_{\text{depth}} + w_a \cdot A_{\text{score}}$$

- $F_{\text{count}}$: Count of target files requiring edits.
- $S_{\text{count}}$: Count of distinct AST symbols (classes, functions, interfaces) implicated.
- $D_{\text{depth}}$: Maximum depth of call-graph dependencies between modified symbols and external callers.
- $A_{\text{score}}$: Ambiguity Score ($0.0 \le A \le 1.0$), evaluating whether reproduction requires non-standard runtime state.
- **Weights:** $w_f = 0.35, w_s = 0.25, w_d = 0.25, w_a = 0.15$.

### Threshold Gating:
- **$T_C < 1.5$ (Bypass Planning):** Single-file fixes, $\le 2$ localized symbols, verified reproduction command exists. Direct dispatch to Implementer Agent.
- **$T_C \ge 1.5$ (Enforce Planning):** Multi-file edits, cross-module dependencies, API changes. Dispatches Planner Agent.

## 3. Dynamic Concurrency & Symbol Reservation Locks
Parallel agent dispatch must prevent textual merge conflicts and semantic drift (breaking caller contracts):
1. **AST Symbol Reservation Lock:** Before dispatching an Implementer, the Orchestrator reserves write locks on target AST symbols and read locks on immediate callers.
2. **Execution Partitioning:**
   - **Disjoint Symbol Sets:** Executed concurrently across separate Git worktrees. Concurrency ceiling:
     $$N_{\text{agents}} = \min(M_{\text{disjoint\_clusters}}, K_{\text{max\_concurrency}})$$
     where $K_{\text{max\_concurrency}} = 4$ to prevent host CPU/memory saturation.
   - **Intersecting Symbol Sets:** Scheduled sequentially in a single lane, ordered by dependency depth.

## 4. Infinite Agentic Loop (IAL) Breakers
- **Action Fingerprint Hashing:** $H_t = \text{SHA256}(\text{ToolName} \mathbin{\Vert} \text{CanonicalJSON}(\text{Args}))$. If $H_t == H_{t-1} == H_{t-2}$, runtime halts execution.
- **Structured Error Payloads:** Tools return `"retryable": false` on deterministic errors to prevent parameter-fiddling loops.
