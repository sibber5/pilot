# Tool Mapping for Antigravity CLI

When the workflow specifies actions, use the corresponding Antigravity CLI native tools:

| Workflow Action | Antigravity CLI Tool | Usage Notes |
| :--- | :--- | :--- |
| **Register Subagent Type** | `define_subagent` | Dynamically register custom subagent types (`auditor`, `verifier`, etc.) if not pre-registered in harness configuration. |
| **Dispatch Subagent** | `invoke_subagent` | Pass `TypeName` (registered type or `"self"` with role overrides), `Role`, `Prompt`, and `Workspace` (`"inherit"` for access to repository root and `.worktrees/`, `"branch"` for isolated external clone). |
| **Communicate with Subagent** | `send_message` | Send messages using `Recipient: <conversationId>` returned by `invoke_subagent`. Subagents MUST use `send_message` to report results. |
| **Read File** | `read_file` | Supports `Path`, `StartLine`, `EndLine`, `ByteOffset`. |
| **Write File** | `write_file` | Used to create new files or overwrite with full content. |
| **Edit File** | `edit_file` | Targeted contiguous `Target` and `Replacement` string blocks. When parsing anchored search/replace blocks (`<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE`), map the SEARCH content to `Target` and REPLACE content to `Replacement` (or use `decision_engine.py parse-editblocks`). |
| **Run Shell Command** | `run_command` | Execute commands via pwsh on Windows / bash on Linux. Set `WaitMsBeforeAsync` appropriately. |
| **Deterministic Decision Engine** | `run_command` | Execute `python skills/verify-and-fix/scripts/decision_engine.py` subcommands: `tc`, `auditor-pool`, `verifier-pool`, `partition-units`, `diff-hash`, `tombstone-hash`, `test-integrity`, `check-boundary`, `check-suppressions`, `parse-editblocks`, `ast-index`, `ast-query`. |
| **Human Escalation Modal** | `ask_question` | Multi-choice interactive modal for Tier 3 approvals and blockers. Projects `decision_context` to `question` and `actionable_options[].label` to `options`. |
| **Web Search** | `search_web` | Query external documentation or error resolutions. |
| **Inspect Running Tasks** | `manage_task` | Inspect or terminate background subagents or commands. |

---

## Language-Specific AST Indexer Architecture

The harness provides high-fidelity, deterministic AST symbol extraction across 10 major programming languages. Precompiled standalone native binaries are distributed in `skills/verify-and-fix/bin/` with zero runtime dependencies. For interpreted and toolchain-managed languages, dedicated indexers execute using the user's installed environment:

| Language | Extensions | AST Engine | Distributed Artifact (`skills/verify-and-fix/bin/<platform>/`) |
| :--- | :--- | :--- | :--- |
| **Go** | `.go` | Standard Library `go/parser`, `go/token`, `go/ast` | `bin/windows-amd64/ast-indexer-go.exe` |
| **C#** | `.cs` | Microsoft Roslyn `Microsoft.CodeAnalysis.CSharp` | `bin/windows-amd64/ast-indexer-csharp.exe` |
| **Rust** | `.rs` | Official Rust Parser `syn`, `quote`, `proc-macro2` | `bin/windows-amd64/ast-indexer-rust.exe` |
| **C / C++** | `.c`, `.h`, `.cpp`, `.hpp`, `.cc`, `.cxx`, `.hxx` | Official Tree-sitter C & C++ AST Parsers `tree-sitter-c`, `tree-sitter-cpp` | `bin/windows-amd64/ast-indexer-cpp.exe` |
| **Java** | `.java` | Java Compiler Tree API `com.sun.source.tree`, `jdk.compiler` | `bin/windows-amd64/ast-indexer-java.jar` (executed via `java -jar`) |
| **TypeScript** | `.ts`, `.tsx`, `.mts`, `.cts` | Official TypeScript Compiler API `typescript` | `bin/windows-amd64/ast-indexer-ts.cjs` (executed via `node`) |
| **JavaScript** | `.js`, `.jsx`, `.mjs`, `.cjs` | Official TypeScript Compiler API `typescript` | `bin/windows-amd64/ast-indexer-ts.cjs` (executed via `node`) |
| **Python** | `.py` | Python Standard Library `ast` & `ast.NodeVisitor` | `bin/windows-amd64/ast-indexer-python.py` (executed via `python`) |
| **Kotlin** | `.kt`, `.kts` | Native Kotlin AST Parser | `bin/windows-amd64/ast-indexer-kotlin.jar` (executed via `java -jar`) |

### Rebuilding Precompiled Indexers (Maintainer Build Step)
Source files for the indexers live at the repository root in `indexers/` (outside the distributed `./skills/` directory) and are compiled into `skills/verify-and-fix/bin/<platform>/` prior to plugin distribution:
- **Windows (PowerShell 7+):** `pwsh -NoProfile -NonInteractive -File indexers/build-indexers.ps1`
- **Linux / macOS (Bash):** `bash indexers/build-indexers.sh`

### Standard Output Schema Contract
All indexers produce a uniform JSON array of symbol records:
```json
[
  {
    "file": "src/auth/service.go",
    "symbol_name": "AuthService.ValidateToken",
    "symbol_type": "method",
    "line_range": [14, 28],
    "signature": "func (s *AuthService) ValidateToken(token string) bool",
    "docstring": "Validates incoming JWT session token.",
    "callees": ["CheckExpiry", "VerifySignature"],
    "cyclomatic_complexity": 3
  }
]
```
