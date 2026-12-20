# Pilot — Automated Defect Verification & Resolution Plugin

A research-grounded, multi-harness agentic plugin that discovers, empirically reproduces, plans, fixes, adversarially reviews, and safely integrates software defects, behavioral inconsistencies, and performance bottlenecks across any codebase.

Compatible with modern AI harnesses: **Antigravity CLI**, **OpenCode**, **OpenAI Codex CLI**, **Cursor**, and **Claude Code**.

---

## 1. Architectural Highlights

- **Universal Scope Support:** Operates across Full Codebase Mode, Feature/Directory Mode, or Commit/Diff Review Mode.
- **Deepness Activation Gate:** The workflow activates **strictly on the depth and rigor** of the verification requested, never by code size. Shallow, routine, or quick fixes bypass the multi-agent workflow for direct in-turn editing.
- **Empirical Fail-to-Pass Verification:** Zero tolerance for phantom bugs. Candidate issues are verified by reproducing them deterministically ($K=3$ consecutive runs with `exit 1` unpatched -> `exit 0` resolved).
- **Zero-Test Codebase Adaptation:** In codebases lacking test suites, the Verifier autonomously synthesizes self-contained reproduction scripts in `.agent_harness/reproduce_<finding_id>.<ext>` and baseline smoke checks.
- **Dynamic Planning Routing ($T_C$):** Grounded in start-simple routing and test-time compute scaling research (Kim et al., Apr 2026, arXiv:2604.16529), localized fixes ($T_C < 1.5$) bypass planning for direct surgical patching, while complex refactors ($T_C \ge 1.5$) generate a Directed Acyclic Graph (DAG) with exclusive AST symbol reservation locks.
- **Blast-Radius Containment:** Implementers operate inside isolated Git worktrees, emitting anchored search/replace blocks (`<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE`) capped at $\le 3$ files and $\le 5$ symbols.
- **Adversarial 4-Gate Review:** Independent Reviewer instantiated with a clean context window (zero confirmation bias) audits patches against path boundaries, external test runners, static analysis suppressions, and logic regressions.
- **Two-Stage Action Reversibility:** Tier 1 actions (worktree testing, committing to local branch `workflow/candidate-fixes`) are 100% autonomous; Tier 3 actions (merging into `main`, pushing remote) strictly require interactive human approval.

---

## 2. Directory & Plugin Structure

```text
pilot/
├── plugin.json                     # Canonical plugin manifest (Antigravity & modern harnesses)
├── package.json                    # Node/OpenCode package manifest (main -> .opencode/plugins/...)
├── index.js                        # OpenCode directory-based plugin entrypoint
├── AGENTS.md                       # Universal workspace rules and reversibility taxonomy
├── workflow.md                     # Complete architectural specification
├── ARCHITECTURAL_RECOMMENDATIONS.md # Research-grounded architectural roadmap & specifications
├── rules/
│   └── AGENTS.md                   # Bundled rules for Antigravity plugin loading
├── agents/                         # Native agent definitions (8 roles, *.agent.md)
│   ├── orchestrator.agent.md       # Primary lifecycle orchestrator
│   ├── sub-orchestrator.agent.md   # Domain-partitioned tactical sub-orchestrator
│   ├── auditor.agent.md            # Passive read-only scanning agent (prompt-enforced)
│   ├── auditor-synthesizer.agent.md # Fan-in correlation & deduplication agent
│   ├── verifier.agent.md           # Empirical reproduction testing agent
│   ├── planner.agent.md            # DAG decomposition & symbol locking agent
│   ├── implementer.agent.md        # Scoped worktree patching agent
│   └── reviewer.agent.md           # Adversarial quality review agent
├── workflow/                       # Canonical role specifications & operational protocols
│   ├── roles/                      # 8 role system prompts & Draft-07 JSON Schema contracts
│   └── protocols/                  # Decision logic (Tc), safeguards, iteration model, & HITL
├── skills/
│   └── verify-and-fix/             # Canonical Agent Skills standard directory
│       ├── SKILL.md                # Entrypoint orchestrator skill
│       ├── bin/
│       │   ├── common/             # Shared platform-independent indexers (.jar, .cjs, .py)
│       │   └── <os>-<arch>/        # Native platform binaries (Go, C#, C/C++, Rust)
│       ├── references/             # Tool mappings (Antigravity, OpenCode, Codex, Cursor, Claude)
│       └── scripts/                # decision_engine.py & workspace lifecycle scripts (.ps1 / .sh)
├── indexers/                       # Source code & build scripts for all 8 language AST indexers
│   ├── build-indexers.ps1          # Windows/cross-platform indexer build script
│   ├── build-indexers.sh           # POSIX/Linux/macOS indexer build script
│   └── {cpp,csharp,go,java,kotlin,python,rust,ts}/
├── scripts/                        # Maintainer tooling (excluded from npm bundle)
│   ├── generate_agents.py          # Generates all 40 native agent files across 5 harnesses
│   └── agent_templates/            # Canonical role templates, harnesses.json, & maintainer guide
├── .opencode/
│   ├── plugins/
│   │   └── pilot.js                # OpenCode native plugin implementation
│   └── agents/                     # OpenCode-native Markdown agent definitions (8 roles)
│       ├── orchestrator.md
│       ├── sub-orchestrator.md
│       ├── auditor.md
│       ├── auditor-synthesizer.md
│       ├── verifier.md
│       ├── planner.md
│       ├── implementer.md
│       └── reviewer.md
├── .antigravity-plugin/
│   └── plugin.json                 # Antigravity CLI plugin manifest
├── .codex-plugin/
│   └── plugin.json                 # OpenAI Codex CLI plugin manifest
├── .cursor-plugin/
│   └── plugin.json                 # Cursor IDE plugin manifest
├── .claude-plugin/
│   └── plugin.json                 # Claude Code plugin manifest
└── docs/
    ├── README.md                   # Master documentation index & agent navigation router
    ├── agent_architecture/         # Operational specifications, patterns, & implementation rules
    └── research_dossiers/          # Empirical literature dossiers & benchmark foundations
```

> **Runtime-Generated Artifacts (Gitignored — Not Committed to the Repository):**
> During execution inside a target workspace, the plugin dynamically creates `.agent_harness/` (synthesized reproduction scripts and ephemeral AST caches), `.workflow_state.json` (durable iteration state), and `.worktrees/` (isolated Git worktrees for `workflow/verify/*` and `workflow/feature/*` branches).

---

## 3. Harness Installation & Usage

### Antigravity CLI (`agy`)
- **Workspace Discovery:** Place this repository or symlink it inside `.agents/plugins/pilot`.
- **Global Installation:** Symlink or copy to `~/.gemini/config/plugins/pilot`.
- **Trigger:** Type `/verify-and-fix` or prompt: `"Run a deep empirical defect verification pass on this codebase"`. Antigravity automatically discovers all 8 agent roles declared in `plugin.json` (`orchestrator` plus 7 specialized subagents: `sub-orchestrator`, `auditor`, `auditor-synthesizer`, `verifier`, `planner`, `implementer`, and `reviewer`).

### OpenCode
- **Local Directory Configuration:** In `opencode.json`, add the repository path to `plugins`:
  ```json
  {
    "plugins": ["/path/to/pilot"]
  }
  ```
- **Git Spec Installation:**
  ```json
  {
    "plugins": ["pilot@git+https://github.com/sibber5/pilot.git"]
  }
  ```
- **Trigger:** Type `/verify-and-fix` or invoke the primary orchestrator `@orchestrator`. All 7 subagents (`@sub-orchestrator`, `@auditor`, `@auditor-synthesizer`, `@verifier`, `@planner`, `@implementer`, and `@reviewer`) are registered automatically.

### OpenAI Codex CLI
- **Installation:** Symlink or copy to `~/.codex/skills/` or declare under your Codex plugin marketplace.
- **Trigger:** Invoked via `/verify-and-fix` skill or directly via prompt. Codex reads `.codex-plugin/plugin.json` and `./skills/`.

### Cursor IDE
- **Installation:** Load as a local Cursor plugin or configure in `.cursor/plugins/`.
- **Trigger:** Cursor recognizes `.cursor-plugin/plugin.json` and `./skills/verify-and-fix/SKILL.md`.

### Claude Code
- **Installation:** Place under `.claude-plugin/` or install via plugin manager. Claude Code auto-discovers `skills/`.

---

## 4. Runtime & Maintainer Build Prerequisites

### Runtime Prerequisites (Plugin Users)
- **Core Requirements:** **Git** (for isolated worktrees and `workflow/*` branch lifecycle) and **Python 3** (for `skills/verify-and-fix/scripts/decision_engine.py` and `bin/common/ast-indexer-python.py`).
- **Language-Specific AST Indexer Runtimes** *(required only when indexing repositories in that language; native Go, Rust, and C/C++ indexers execute standalone)*:
  - **C# (`.cs`):** Requires the **.NET 10 runtime** (`ast-indexer-csharp` is published framework-dependent with `SelfContained=false` targeting `net10.0` to avoid ~450+ MiB cross-platform binary bloat).
  - **Java (`.java`) & Kotlin (`.kt`, `.kts`):** Requires a **JDK** (full JDK with `javac` Compiler Tree API for Java; JVM/JDK for Kotlin, invoking `skills/verify-and-fix/bin/common/ast-indexer-{java,kotlin}.jar`).
  - **TypeScript / JavaScript:** Requires **Node.js** (invoking `skills/verify-and-fix/bin/common/ast-indexer-ts.cjs`).

### Maintainer Workflow: Updating Multi-Harness Agent Definitions
All 40 native agent files (`agents/*.agent.md`, `.opencode/agents/*.md`, `.claude-plugin/agents/*.md`, `.codex-plugin/agents/*.md`, and `.cursor-plugin/agents/*.md`) are **auto-generated** from a single source of truth—do **not** hand-edit them directly:
- **Edit canonical prompt bodies:** [`scripts/agent_templates/<role>.md`](./scripts/agent_templates/)
- **Edit canonical Draft-07 JSON schemas:** [`workflow/roles/<role>.md`](./workflow/roles/)
- **Edit per-harness YAML frontmatter & tool mappings:** [`scripts/agent_templates/harnesses.json`](./scripts/agent_templates/harnesses.json)
- **Regenerate & verify:**
  ```bash
  python scripts/generate_agents.py
  python scripts/generate_agents.py --check
  python -m unittest discover -s tests -v
  ```
See [`scripts/agent_templates/README.md`](./scripts/agent_templates/README.md) for full maintainer recipes (including adding a new harness).

### Maintainer Build Prerequisites (Rebuilding AST Indexers)
Rebuilding all 8 indexers locally via `indexers/build-indexers.ps1` or `indexers/build-indexers.sh` requires:
- **.NET 10 SDK** (`indexers/csharp/indexer.cs` uses `.NET 10` single-file `#:package` directives)
- **Go toolchain** (`go`)
- **Rust / Cargo toolchain** (`cargo` with the corresponding `--target` triples installed for cross-compilation)
- **JDK** (`javac` with `JAVA_HOME` configured; `kotlinc` is auto-discovered or fetched by the build script)
- **Node.js & npm** (for bundling `ast-indexer-ts.cjs` via `esbuild`)

---

## 5. Empirical Grounding & Research References

The design of this plugin is grounded in published empirical research across software engineering benchmarks:
- **Scaling Test-Time Compute for Agentic Coding (Kim et al., Apr 2026, arXiv:2604.16529) & Anthropic Start-Simple Guidance:** Dynamic $T_C$ routing avoiding over-planning on localized fixes.
- **SWE-bench-Live (2026 multi-OS update, arXiv:2505.23419), Terminal-Bench 2.0 (Jan 2026, arXiv:2601.11868), & Delta Regression Gating:** Dynamic live dual-suite testing (Fail-to-Pass + delta Pass-to-Pass) and repo-owned evaluation harnesses.
- **LLMs Gaming Verifiers (Helff et al., Apr 2026, arXiv:2604.15149) & MutGen (IEEE TSE 2026, arXiv:2506.02954; replicability caveat arXiv:2607.22880):** Verifier-gaming countermeasures, SHA-256 test-integrity snapshots, and context-dependent mutation sensitivity.
- **Harness Engineering (Barbaste et al., Sept 2026, arXiv:2609.00006; OpenAI Feb 2026) & Structured Tool/Patch Design:** Sandboxed composable shell + dedicated search/read/edit tools, portable anchored search/replace (`editblock`) contracts, and mechanical verification gates.
- **BOAD (Xu et al., ICLR 2026, arXiv:2512.23631):** Hierarchical multi-agent orchestration (Lead Orchestrator -> Tactical Sub-Orchestrator -> Isolated Leaf Workers).
- **Opera (Mei et al., Sept 2026, arXiv:2609.33987) & Generator-Evaluator Separation:** Blank-context adversarial review with executable reproduction hypotheses (replacing unconstrained peer-to-peer debate).
- Full technical specifications and research dossiers are documented in [`docs/`](./docs/README.md) (see [`docs/agent_architecture/`](./docs/agent_architecture/README.md) and [`docs/research_dossiers/`](./docs/research_dossiers/README.md)).

---

## 6. License
MIT
