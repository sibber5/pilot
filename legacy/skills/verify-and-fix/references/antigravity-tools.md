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
| **Deterministic Decision Engine** | `run_command` | Execute `python <PLUGIN_ROOT>/scripts/decision_engine.py` subcommands (`tc`, `auditor-pool`, `verifier-pool`, `partition-units`, `diff-hash`, `tombstone-hash`, `compact-state`, `loop-detect`, `test-integrity`, `delta-test-gate`, `run-test-cmd`, `check-boundary`, `check-suppressions`, `parse-editblocks`, `ast-index`, `ast-query`, `eval`) and workspace scripts (`<PLUGIN_ROOT>/scripts/setup-workspace.*`, `<PLUGIN_ROOT>/scripts/clean-workspace.*`). Resolve `<PLUGIN_ROOT>` from the parent directory of the loaded `SKILL.md`. |
| **Human Escalation Modal** | `ask_question` | Multi-choice interactive modal for Tier 3 approvals and blockers. Projects `decision_context` to `question` and `actionable_options[].label` to `options`. |
| **Web Search** | `search_web` | Query external documentation or error resolutions. |
| **Inspect Running Subagents** | `manage_subagents` | Inspect or terminate running background subagents (use `manage_task` for background shell commands). |

---

## Language-Specific AST Indexer Architecture

The harness provides high-fidelity, deterministic AST symbol extraction across 10 major programming languages. Platform-independent artifacts are distributed in `<PLUGIN_ROOT>/bin/common/`, and platform-specific native binaries are distributed in `<PLUGIN_ROOT>/bin/<platform>/` (`windows-amd64`, `windows-arm64`, `linux-amd64`, `linux-arm64`, `darwin-amd64`, `darwin-arm64`). Native Go, Rust, and C/C++ binaries execute standalone; the remaining indexers require their standard host runtimes (**Python 3** for Python, **.NET 10** runtime for C#, **JDK** for Java and Kotlin, and **Node.js** for TypeScript/JavaScript):

| Language | Extensions | AST Engine | Distributed Artifact (`<PLUGIN_ROOT>/bin/`) |
| :--- | :--- | :--- | :--- |
| **Go** | `.go` | Standard Library `go/parser`, `go/token`, `go/ast` (standalone native binary) | `bin/<platform>/ast-indexer-go[.exe]` |
| **C#** | `.cs` | Microsoft Roslyn `Microsoft.CodeAnalysis.CSharp` (`SelfContained=false`; requires **.NET 10** runtime) | `bin/<platform>/ast-indexer-csharp[.exe]` |
| **Rust** | `.rs` | Official Rust Parser `syn`, `quote`, `proc-macro2` (standalone native binary) | `bin/<platform>/ast-indexer-rust[.exe]` |
| **C / C++** | `.c`, `.h`, `.cpp`, `.hpp`, `.cc`, `.cxx`, `.hxx` | Official Tree-sitter C & C++ AST Parsers `tree-sitter-c`, `tree-sitter-cpp` (standalone native binary) | `bin/<platform>/ast-indexer-cpp[.exe]` |
| **Java** | `.java` | Java Compiler Tree API `com.sun.source.tree`, `jdk.compiler` (executed via `java -jar`; requires JDK) | `bin/common/ast-indexer-java.jar` |
| **TypeScript** | `.ts`, `.tsx`, `.mts`, `.cts` | Official TypeScript Compiler API `typescript` (executed via `node`; requires Node.js) | `bin/common/ast-indexer-ts.cjs` |
| **JavaScript** | `.js`, `.jsx`, `.mjs`, `.cjs` | Official TypeScript Compiler API `typescript` (executed via `node`; requires Node.js) | `bin/common/ast-indexer-ts.cjs` |
| **Python** | `.py` | Python Standard Library `ast` & `ast.NodeVisitor` (executed via `python`; requires Python 3) | `bin/common/ast-indexer-python.py` |
| **Kotlin** | `.kt`, `.kts` | Regex- and brace-scoped Kotlin scanner packaged as JAR (executed via `java -jar`; requires JDK/JVM) | `bin/common/ast-indexer-kotlin.jar` |

### Rebuilding Precompiled Indexers (Maintainer Build Step)
Source files for the indexers live at the repository root in `indexers/` (outside the distributed `./skills/` directory) and are compiled into `<PLUGIN_ROOT>/bin/common/` and `<PLUGIN_ROOT>/bin/<platform>/` prior to plugin distribution:
- **Maintainer Build Prerequisites:** **.NET 10 SDK** (for `indexers/csharp/indexer.cs` single-file `#:package` build), **Go**, **Rust / Cargo** (with target triple installed for cross-compilation), **JDK** (for `javac`/`jar` and Kotlin compilation), and **Node.js / npm** (for `esbuild` bundling).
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
