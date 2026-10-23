# Orchestrator Decision Logic & Concurrency Protocol

## 1. Environment & Scoped Toolchain Profiling Logic
At execution launch, the Orchestrator probes the target environment to configure execution parameters dynamically:
- **Scope Detection:**
  - *Full Codebase:* Entire repository symbol tree active.
  - *Feature / Subsystem:* Path filter active; Tree-sitter map restricted to subsystem subtree.
  - *Commit / Diff Range:* Commit range (`git diff A..B`) analyzed; analysis restricted to modified AST nodes and direct callers.
- **Directory-Scoped Toolchain & Virtual Environment Resolution:**
  To support polyglot monorepos and isolated language runtimes, toolchain discovery traverses upward from the target finding's `target_files` rather than assuming a single root runner:
  - If Python: Inspects closest directory for `pyproject.toml` (Poetry/Flit/Hatch), `uv.lock` (`uv run pytest`), or `.venv/` (`.venv/Scripts/pytest` or `.venv/bin/pytest`).
  - If Node.js: Resolves local `pnpm test`, `yarn test`, or `npx jest` from closest `package.json`.
  - If .NET / Rust / Go / Java: Invokes `dotnet test`, `cargo test`, `go test ./...`, or `mvn test` in the closest project/module directory.
- **Test Infrastructure Discovery:**
  - If a test runner and existing test files are discovered: Sets `TEST_MODE = EXISTING_SUITE`.
  - If no test framework or test suite exists: Sets `TEST_MODE = SYNTHESIZED_HARNESS`, instructing the Verifier to author self-contained scripts in `.agent_harness/`.

---

## 2. Dynamic Agent Pool Sizing & Fan-Out / Fan-In Heuristics

To prevent context saturation, shallow AST recall, and sequential verification bottlenecks, the Orchestrator dynamically sizes parallel agent pools for both the Audit and Verification stages.

### 2.1 Auditor Pool Sizing Heuristic ($N_{\text{auditors}}$)
The Orchestrator calculates the number of parallel Auditor agents dynamically based on codebase size, architectural domains, and commit scope:

$$N_{\text{auditors}} = \text{clamp}\left(1, \; \max\left(D_{\text{domains}}, \; \left\lceil \frac{F_{\text{files}}}{25} \right\rceil \right), \; K_{\text{max\_auditors}}\right)$$

Where:
- $F_{\text{files}}$: Total source file count in target scope.
- $D_{\text{domains}}$: Count of decoupled top-level directories / modules (e.g., `src/api/`, `src/core/`, `src/data/`).
- $K_{\text{max\_auditors}} = 4$: Concurrency ceiling to prevent host saturation.

#### Partitioning Strategy Selection:
1. **Domain / Directory Partitioning (Default when $D_{\text{domains}} \ge 2$):**  
   Partitions the repository by architectural subsystem. Each Auditor is dispatched with a scoped Tree-sitter AST subgraph, drastically reducing input token load and maximizing prompt caching hits.
2. **Orthogonal Analysis Lens Partitioning (When $D_{\text{domains}} < 2$ and $F_{\text{files}} \ge 10$):**  
   Dispatches auditors across the same target module under specialized heuristic lenses:
   - *Auditor 1 (Correctness & Edge Cases):* Boundary conditions, null safety, off-by-one errors.
   - *Auditor 2 (Performance & Resource Leaks):* Unclosed descriptors, memory allocations, N+1 queries.
   - *Auditor 3 (Concurrency & Thread Safety):* Race conditions, deadlocks, shared mutable state.
   - *Auditor 4 (Security & Invariant Assertions):* Input validation, sanitization, defensive programming.
3. **Single Auditor ($N_{\text{auditors}} = 1$):** Localized feature paths ($< 10$ files) or single-commit diff reviews.

### 2.2 Auditor Synthesis & Deduplication (Fan-In Reduction)
When $N_{\text{auditors}} > 1$, the Orchestrator routes all incoming `RawAuditReport` outputs through the **Auditor Synthesizer Agent** ([`auditor_synthesizer.md`](file:///C:/Users/ghass/Desktop/workflow-setup/workflow/roles/auditor_synthesizer.md)):
1. **AST Symbol Intersection Matching:** Merges findings that share target files and overlapping AST symbols.
2. **Corroboration Score Boosting:** If an issue is independently flagged by $\ge 2$ auditors, sets `corroboration_count`, elevates `estimated_impact`, and increases verification priority.
3. **Contradiction Resolution:** If one auditor flags a pattern as a defect and another treats it as an intentional idiom, keeps the finding but tags `requires_strict_verification = true`.
4. **Tombstone Suppression Gate:** Filters out any candidate matching the active `unverified_tombstones` list.

### 2.3 Verifier Pool Sizing Heuristic ($N_{\text{verifiers}}$)
Because candidate findings are independent hypotheses with zero cross-finding dependencies, verification executes as an embarrassingly parallel worker pool:

$$N_{\text{verifiers}} = \min(M_{\text{candidates}}, \; K_{\text{max\_verifiers}})$$

Where:
- $M_{\text{candidates}}$: Count of candidate findings in the synthesized `RawAuditReport`.
- $K_{\text{max\_verifiers}} = 4$: Maximum concurrent verification worktrees.

#### Parallel Verification Isolation & Aggregation:
- **Dedicated Worktrees:** Each Verifier executes in an isolated ephemeral worktree:  
  `git worktree add -B verify/<finding_id> .worktrees/verify-<finding_id> HEAD`
- **Zero Collision in `.agent_harness/`:** In Zero-Test Codebases, each verifier writes `.agent_harness/reproduce_<finding_id>.<ext>`.
- **Verifier Aggregation:** Completed payloads are combined by the Orchestrator:
  - Union of `verified_findings` $\rightarrow$ Stage 3 ($T_C$ Calculation).
  - Union of `unverified_findings` $\rightarrow$ Appended to Unverified Tombstone Registry.
  - Union of `blocked_findings` $\rightarrow$ Consolidated into a single `HumanEscalationPayload`.

---

## 3. "Plan vs. No-Plan" Task Complexity Metric ($T_C$)
To eliminate planning churn on localized bug fixes while enforcing decomposition on complex refactors, the Orchestrator calculates $T_C$:

$$T_C = w_f \cdot F_{\text{count}} + w_s \cdot S_{\text{count}} + w_d \cdot D_{\text{depth}} + w_a \cdot A_{\text{score}}$$

- $F_{\text{count}}$: Count of target files requiring edits.
- $S_{\text{count}}$: Count of distinct AST symbols (classes, functions, interfaces) implicated.
- $D_{\text{depth}}$: Maximum depth of call-graph dependencies between modified symbols and external callers.
- $A_{\text{score}}$: Ambiguity Score ($0.0 \le A \le 1.0$), evaluating whether reproduction requires complex runtime state.
- **Calibrated Weights:** $w_f = 0.35, w_s = 0.25, w_d = 0.25, w_a = 0.15$.

### Threshold Gating:
- **$T_C < 1.5$ (Bypass Planning):** Single-file fixes, $\le 2$ localized symbols, verified reproduction command exists. Direct dispatch to Implementer Agent via `DirectImplementationManifest`.
- **$T_C \ge 1.5$ (Enforce Planning):** Multi-file edits, cross-module dependencies, interface/schema changes. Dispatches Planner Agent to construct DAG.

> [!TIP]
> **Deterministic Evaluation via `decision_engine.py`:**
> The Orchestrator invokes the zero-dependency Python script to eliminate floating-point calculation drift:
> ```bash
> python skills/verify-and-fix/scripts/decision_engine.py tc --files <F> --symbols <S> --depth <D> --coupling <A>
> ```
> Outputs structured JSON: `{"tc": 1.72, "requires_planning": true, "route": "PLANNER_DAG"}`.

### `DirectImplementationManifest` JSON Schema Contract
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

---

## 4. Deterministic Multi-Language AST Symbol Indexing & Cache Protocol

To provide structured architectural context without context saturation, the workflow employs a **Deterministic AST & Symbol Indexing Protocol** natively integrated into `decision_engine.py`.

### 4.1 Supported Languages & Grammar Extraction
The engine supports 10 major programming languages without external runtime dependencies:
- **Python (`.py`):** Standard library `ast` parsing for classes, async/sync functions, decorators, arguments, docstrings, and call references.
- **C# (`.cs`):** Namespaces, classes, interfaces, structs, records, enums, async/sync methods, properties, and XML `/// <summary>` docstrings.
- **Java (`.java`):** Packages, classes, interfaces, records, enums, constructors, methods, and Javadoc `/** ... */` comments.
- **Go (`.go`):** Package declarations, structs, interfaces, standalone functions, receiver methods (`func (r *Receiver) Method(...)`), and `//` doc comments.
- **C / C++ (`.c`, `.h`, `.cpp`, `.hpp`, `.cc`, `.cxx`, `.hxx`):** Namespaces, classes, structs, functions, methods, operator overloads, and header declarations.
- **TypeScript / JavaScript (`.ts`, `.tsx`, `.mts`, `.cts`, `.js`, `.jsx`, `.mjs`, `.cjs`):** Classes, interfaces, type aliases, enums, functions, class methods, exported arrow functions, and JSDoc blocks.
- **Rust (`.rs`):** Modules, structs, enums, traits, `impl` blocks, `fn` / `pub fn` functions, generics, and `///` doc comments.
- **Kotlin (`.kt`, `.kts`):** Packages, classes, data classes, interfaces, objects, `fun` / `suspend fun` methods, and KDoc blocks.

### 4.2 Centrality Ranking & Token-Budgeted Subgraphs
1. **Symbol Dependency Graph:** Constructs directed caller/callee edges across all partition symbols.
2. **Centrality Scoring:** Computes architectural hub importance:
   $$\text{Score}(s) = 2.0 \cdot \text{InDegree}(s) + 1.0 \cdot \text{OutDegree}(s) + W_{\text{kind}}(s) + 0.1 \cdot \text{Complexity}(s)$$
   where $W_{\text{kind}} = 2.5$ for classes, interfaces, traits, and structs ($1.0$ for functions/methods).
3. **Token-Budget Packing:** Sorts symbols by score descending and formats a compact markdown block (`<partition_ast_subgraph>`) fitted strictly within the configured ceiling (default: 1,024 tokens $\approx 4,096$ characters).
4. **Prompt Caching Placement:** Injected into Auditor system prompt `<codebase_context>` with `cache_control={"type": "ephemeral"}` prefix breakpoint (yielding a 90% read cost discount).

### 4.3 Invalidation & Ephemeral Caching Lifecycle
- Symbol indices are cached at `.agent_harness/ast_cache/ast_<partition_hash>.json`.
- Cache validity is governed by an aggregate SHA256 checksum of file paths, modification times (`mtime`), and file sizes. Any file edit by an Implementer or external tool automatically invalidates the cache on the next run ($<35\text{ms}$ rebuild time).

---

## 5. Dynamic Concurrency & Symbol Reservation Locks
1. **AST Symbol Reservation Lock:** Before dispatching an Implementer, the Orchestrator reserves write locks on target AST symbols and read locks on immediate callers.
2. **Work Unit Sizing Cap:** Every individual work unit is strictly capped at $\le 3$ files and $\le 5$ AST symbols to prevent LLM focus degradation and context rot. Tasks exceeding these thresholds must be partitioned into sequential units by the Planner.
3. **Execution Partitioning:**
   - **Disjoint Symbol Sets:** Executed concurrently across separate Git worktrees. Concurrency ceiling:
     $$N_{\text{agents}} = \min(M_{\text{disjoint\_clusters}}, K_{\text{max\_concurrency}})$$
     where $K_{\text{max\_concurrency}} = 4$ to prevent host CPU and memory saturation.
   - **Intersecting Symbol Sets:** Scheduled sequentially in a single lane, ordered by dependency depth.

---

## 6. Infinite Agentic Loop (IAL) Breakers & Cycle Detection
1. **Multi-Cycle Rolling Loop Detection:**  
   To intercept 1-cycle ($A \rightarrow A$), 2-cycle ($A \rightarrow B \rightarrow A \rightarrow B$), and 3-cycle alternating tool churn, the runtime monitors an 8-turn sliding history and returns structured loop metadata:
   ```python
   def detect_agentic_loop(action_hashes: list[str], window: int = 8) -> dict:
       clean_hashes = [str(h).strip().lower() for h in action_hashes if str(h).strip()]
       recent = clean_hashes[-window:]
       for period in [1, 2, 3]:
           if len(recent) >= period * 2:
               if recent[-period:] == recent[-2 * period : -period]:
                   return {
                       "is_looping": True,
                       "loop_cycle_length": period,
                       "detected_pattern": recent[-period:]
                   }
       return {
           "is_looping": False,
           "loop_cycle_length": None,
           "detected_pattern": []
       }
   ```
   If a cycle is confirmed (`is_looping == True`), execution halts and forces a strategy switch or marks the item incomplete.
2. **Structured Error Payloads:** Tools return `"retryable": false` on deterministic errors to prevent parameter-fiddling loops.

---

## 7. Prompt Caching Prefix Layout & Byte-Order Stability
To maximize KV cache hit rates (90% input cost reduction, 85% TTFT reduction) on Anthropic and OpenAI models, prompts must follow an exact static-to-dynamic prefix order:
```
┌─────────────────────────────────────────────────────────────┐
│ 1. Static Tool Definitions & Schemas (Never change)         │ ──► [Cached Prefix]
├─────────────────────────────────────────────────────────────┤
│ 2. System Contract & Invariants                             │ ──► [Cached Prefix]
├─────────────────────────────────────────────────────────────┤
│ 3. Repository Architectural AST Map (Personalized PageRank) │ ──► [Breakpoint: cache_control]
├─────────────────────────────────────────────────────────────┤
│ 4. Task Specification & Target Work Unit                    │ ──► [Semi-Static]
├─────────────────────────────────────────────────────────────┤
│ 5. Rolling Agent Trajectory & Scratchpad (Dynamic turns)    │ ──► [Volatile - Appended at end]
└─────────────────────────────────────────────────────────────┘
```
**Prefix Stability Invariant:** Prompts must not inject volatile session IDs, timestamps, or randomized seeds prior to Tier 4, preserving the exact byte prefix across sequential turns.
