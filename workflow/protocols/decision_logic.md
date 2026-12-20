# Orchestrator Decision Logic & Concurrency Protocol

## 1. Environment & Scoped Toolchain Profiling Logic
At execution launch, the Orchestrator probes the target environment to configure execution parameters dynamically:
- **Scope Detection:**
  - *Full Codebase:* Entire repository symbol tree active.
  - *Feature / Subsystem:* Path filter active; AST symbol map restricted to subsystem subtree.
  - *Commit / Diff Range:* Commit range (`git diff A..B`, via `--commit-range <base..head>` or `--files`) analyzed; modified files are wired as Personalized PageRank seeds so modified AST nodes and direct callers rank first.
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
The Orchestrator calculates the number of parallel Auditor agents dynamically based on codebase size, architectural domains, and commit scope using a **monotonically non-decreasing** sizing rule (increasing $F_{\text{files}}$ or $D_{\text{domains}}$ never reduces $N_{\text{auditors}}$):

$$N_{\text{min}} = \begin{cases} 2 & \text{if } F_{\text{files}} \ge 10 \\ 1 & \text{otherwise} \end{cases}$$

$$N_{\text{auditors}} = \min\left(\max\left(N_{\text{min}}, \; D_{\text{domains}}, \; \left\lceil \frac{F_{\text{files}}}{25} \right\rceil \right), \; K_{\text{max\_auditors}}\right)$$

Where:
- $F_{\text{files}}$: Total source file count in target scope.
- $D_{\text{domains}}$: Count of decoupled top-level directories / modules (e.g., `src/api/`, `src/core/`, `src/data/`).
- $N_{\text{min}}$: Minimum pool floor ($2$ once $F_{\text{files}} \ge 10$, ensuring multi-lens coverage without exceeding multi-domain pool sizes).
- $K_{\text{max\_auditors}} = 4$: Concurrency ceiling to prevent host saturation ($K_{\text{max\_auditors}} \ge 1$).

#### Partitioning Strategy Selection:
1. **Domain / Directory Partitioning (Default when $D_{\text{domains}} \ge 2$):**  
   Partitions the repository across $N_{\text{auditors}}$ architectural subsystems. Each Auditor is dispatched with a scoped AST subgraph, drastically reducing input token load and maximizing prompt caching hits.
2. **Orthogonal Analysis Lens Partitioning (When $D_{\text{domains}} < 2$ and $F_{\text{files}} \ge 10$):**  
   Dispatches $N_{\text{auditors}}$ auditors ($2 \le N_{\text{auditors}} \le K_{\text{max\_auditors}}$, scaling monotonically with $F_{\text{files}}$) across the same target module using the top $N_{\text{auditors}}$ specialized heuristic lenses in priority order:
   - *Auditor 1 (Correctness & Edge Cases):* Boundary conditions, null safety, off-by-one errors.
   - *Auditor 2 (Performance & Resource Leaks):* Unclosed descriptors, memory allocations, N+1 queries.
   - *Auditor 3 (Concurrency & Thread Safety):* Race conditions, deadlocks, shared mutable state.
   - *Auditor 4 (Security & Invariant Assertions):* Input validation, sanitization, defensive programming.
3. **Single Auditor ($N_{\text{auditors}} = 1$, when $D_{\text{domains}} < 2$ and $F_{\text{files}} < 10$):** Localized feature paths ($< 10$ files) or single-commit diff reviews.

### 2.2 Auditor Synthesis & Deduplication (Fan-In Reduction)
When $N_{\text{auditors}} > 1$, the Orchestrator routes all incoming `IndividualAuditReport` outputs through the **Auditor Synthesizer Agent** ([`auditor_synthesizer.md`](../roles/auditor_synthesizer.md)):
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
- **Dedicated Worktrees:** Each Verifier executes in an isolated ephemeral worktree branched from `workflow/candidate-fixes`:  
  `git worktree add -B workflow/verify/<finding_id> .worktrees/verify-<finding_id> workflow/candidate-fixes`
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
> python <PLUGIN_ROOT>/scripts/decision_engine.py tc --files <F> --symbols <S> --depth <D> --coupling <A>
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

### 4.1 Supported Languages, Symbol Extraction & Runtime Requirements
The engine supports 10 major programming languages across 8 dedicated indexers. Native Go, Rust, and C/C++ binaries execute standalone; the remaining indexers require their standard host runtimes (**Python 3** for Python, **.NET 10** runtime for C#, **JDK** for Java and Kotlin, and **Node.js** for TypeScript/JavaScript):
- **Python (`.py`)** *(Python 3 standard library `ast`)*: Classes (including nested classes), async/sync functions and methods (including conditional definitions inside `if`/`else`/`try`/`with`), base classes, parameter lists, docstrings, cyclomatic complexity, and call references.
- **C# (`.cs`)** *(Roslyn syntax parser; requires `.NET 10` runtime)*: Classes, interfaces, structs, records, enums, constructors, async/sync methods, properties, XML `/// <summary>` docstrings, cyclomatic complexity, and call references.
- **Java (`.java`)** *(JDK `javac` Compiler Tree API; requires JDK, not JRE)*: Classes (including nested classes), interfaces, records, enums, constructors, methods, Javadoc `/** ... */` comments, cyclomatic complexity, and call references.
- **Go (`.go`)** *(Native `go/parser` binary; standalone)*: Structs, interfaces, type aliases, standalone functions, receiver methods (`func (r *Receiver) Method(...)`), `//` doc comments, cyclomatic complexity, and call references.
- **C / C++ (`.c`, `.h`, `.cpp`, `.hpp`, `.cc`, `.cxx`, `.hxx`)** *(Native Tree-sitter binary; standalone)*: Classes, structs, enums, unions (including anonymous C `typedef struct`/`typedef enum`), functions, methods, operator overloads, header prototypes / pure virtual declarations, doc comments, cyclomatic complexity, and call references.
- **TypeScript / JavaScript (`.ts`, `.tsx`, `.mts`, `.cts`, `.js`, `.jsx`, `.mjs`, `.cjs`)** *(Bundled TypeScript Compiler API; requires Node.js)*: Classes, interfaces, type aliases, enums, functions, constructors, class methods, class arrow/function properties, `get`/`set` accessors, `const`/`let` arrow and function expressions, JSDoc/leading comments, cyclomatic complexity, and call references.
- **Rust (`.rs`)** *(Native `syn` AST binary; standalone)*: Inline `mod` blocks, structs, enums, traits (including trait methods), type aliases, `impl` methods, standalone `fn` functions, `///` doc comments, cyclomatic complexity, and call references.
- **Kotlin (`.kt`, `.kts`)** *(Regex- and brace-scoped scanner packaged as JAR; requires JDK/JVM)*: Classes (including `data`, `sealed`, `enum`, `value`, and `inline` classes), interfaces, objects, `companion object` declarations, `fun` / `suspend fun` functions and class-qualified methods, preceding KDoc/line comments, estimated cyclomatic complexity, and call references.

### 4.2 Centrality Ranking & Token-Budgeted Subgraphs
1. **Symbol Dependency Graph:** Constructs directed caller/callee edges across all partition symbols.
2. **Centrality Scoring:** Runs Personalized PageRank ($d = 0.85$, 15 power iterations, seeded by symbol kind, capped complexity, and a $3\times$ boost on active/modified task files) over the directed symbol graph and combines it with structural hub metrics:
   $$\text{Score}(s) = \text{PageRank}(s) \cdot N_{\text{syms}} \cdot 3.0 + 2.0 \cdot \text{InDegree}(s) + 1.0 \cdot \text{OutDegree}(s) + W_{\text{kind}}(s) + 0.1 \cdot \text{Complexity}(s)$$
   where $\text{PageRank}(s)$ is the symbol's Personalized PageRank value (`ranks[i]`), $N_{\text{syms}}$ is the total indexed symbol count, and $W_{\text{kind}} = 2.5$ for classes, interfaces, traits, structs, records, and objects ($1.0$ for functions/methods).
3. **Token-Budget Packing:** Sorts symbols by score descending and formats a compact markdown block (`<partition_ast_subgraph>`) fitted strictly within the configured ceiling (default: 1,024 tokens $\approx 4,096$ characters).
4. **Prompt Caching Placement:** Injected into Auditor system prompt `<codebase_context>` via automatic prefix caching or explicit `cache_control={"type": "ephemeral"}` breakpoints where supported (unlocking provider- and tier-dependent 75%–95% prompt-caching read discounts and substantially lower TTFT on long cached prefixes).

### 4.3 Invalidation & Ephemeral Caching Lifecycle
- Symbol indices are cached at `.agent_harness/ast_cache/ast_<partition_hash>.json`.
- Cache validity is governed by an aggregate SHA256 checksum of file paths, modification times (`mtime`), and file sizes. Any file edit by an Implementer or external tool automatically invalidates the cache on the next run ($<35\text{ms}$ rebuild time).

---

## 5. Dynamic Concurrency & Symbol Reservation Locks
1. **AST Symbol Reservation Lock:** Before dispatching an Implementer, the Orchestrator reserves write locks on target AST symbols and read locks on immediate callers.
2. **Work Unit Sizing Cap:** Every individual work unit is strictly capped at $\le 3$ files and $\le 5$ AST symbols to prevent LLM focus degradation and context rot. Tasks exceeding these thresholds must be partitioned into sequential units by the Planner.
3. **Execution Partitioning:**
   - **Disjoint Symbol Sets:** Executed concurrently across separate Git worktrees branched from `workflow/candidate-fixes` (e.g., `git worktree add -B workflow/feature/<unit_id> .worktrees/feature-<unit_id> workflow/candidate-fixes`). Concurrency ceiling:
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
To maximize KV cache hit rates (provider- and tier-dependent 75%–95% read discounts and substantially lower TTFT—up to ~80% latency reduction on long prefixes across Anthropic, OpenAI, and Google tiers), prompts must follow an exact static-to-dynamic left-to-right prefix order (`tools` → `system` → `messages`, using automatic prefix caching or explicit `cache_control` breakpoints where supported):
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
**Prefix Stability Invariant:** Prompts must not inject volatile session IDs, timestamps, or randomized seeds prior to Tier 4, preserving the exact byte prefix across sequential turns. Mutating top-level `tools`, system prompts, schemas, or request settings (e.g., reasoning effort or text verbosity)—or applying context clearing/compaction to earlier turns—invalidates the cached prefix from the modified point onward (use provider-supported mid-conversation control blocks where available to preserve prior prefixes).
