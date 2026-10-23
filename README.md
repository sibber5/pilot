# Automated Defect Verification & Resolution Plugin

A research-grounded, multi-harness agentic plugin that discovers, empirically reproduces, plans, fixes, adversarially reviews, and safely integrates software defects, behavioral inconsistencies, and performance bottlenecks across any codebase.

Compatible with modern AI harnesses: **Antigravity CLI**, **OpenCode**, **OpenAI Codex CLI**, **Cursor**, and **Claude Code**.

---

## 1. Architectural Highlights

- **Universal Scope Support:** Operates across Full Codebase Mode, Feature/Directory Mode, or Commit/Diff Review Mode.
- **Deepness Activation Gate:** The workflow activates **strictly on the depth and rigor** of the verification requested, never by code size. Shallow, routine, or quick fixes bypass the multi-agent workflow for direct in-turn editing.
- **Empirical Fail-to-Pass Verification:** Zero tolerance for phantom bugs. Candidate issues are verified by reproducing them deterministically ($K=3$ consecutive runs with `exit 1` unpatched -> `exit 0` resolved).
- **Zero-Test Codebase Adaptation:** In codebases lacking test suites, the Verifier autonomously synthesizes self-contained reproduction scripts in `.agent_harness/reproduce_<finding_id>.<ext>` and baseline smoke checks.
- **Dynamic Planning Routing ($T_C$):** Grounded in Agentless research, localized fixes ($T_C < 1.5$) bypass planning for direct surgical patching, while complex refactors ($T_C \ge 1.5$) generate a Directed Acyclic Graph (DAG) with exclusive AST symbol reservation locks.
- **Blast-Radius Containment:** Implementers operate inside isolated Git worktrees, emitting anchored search/replace blocks (`<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE`) capped at $\le 3$ files and $\le 5$ symbols.
- **Adversarial 4-Gate Review:** Independent Reviewer instantiated with a clean context window (zero confirmation bias) audits patches against path boundaries, external test runners, static analysis suppressions, and logic regressions.
- **Two-Stage Action Reversibility:** Tier 1 actions (worktree testing, committing to local branch `workflow/candidate-fixes`) are 100% autonomous; Tier 3 actions (merging into `main`, pushing remote) strictly require interactive human approval.

---

## 2. Directory & Plugin Structure

```text
workflow-setup/
├── plugin.json                 # Canonical plugin manifest (Antigravity & modern harnesses)
├── package.json                # Node/OpenCode package manifest (main -> .opencode/plugins/...)
├── index.js                    # OpenCode directory-based plugin entrypoint
├── AGENTS.md                   # Universal workspace rules and reversibility taxonomy
├── workflow.md                 # Complete architectural specification
├── rules/
│   └── AGENTS.md               # Bundled rules for Antigravity plugin loading
├── agents/                     # Native agent definitions (*.agent.md)
│   ├── orchestrator.agent.md   # Primary lifecycle orchestrator
│   ├── auditor.agent.md        # Passive read-only scanning agent
│   ├── auditor-synthesizer.agent.md # Fan-in correlation & deduplication agent
│   ├── verifier.agent.md       # Empirical reproduction testing agent
│   ├── planner.agent.md        # DAG decomposition & symbol locking agent
│   ├── implementer.agent.md    # Scoped worktree patching agent
│   └── reviewer.agent.md       # Adversarial quality review agent
├── skills/
│   └── verify-and-fix/         # Canonical Agent Skills standard directory
│       ├── SKILL.md            # Entrypoint orchestrator skill
│       ├── references/         # Tool mappings (Antigravity, OpenCode, Codex, Cursor, Claude)
│       └── scripts/            # Workspace hygiene rollback scripts (.sh / .ps1)
├── .opencode/
│   ├── plugins/
│   │   └── verify-and-fix.js   # OpenCode native plugin implementation
│   └── agents/                 # OpenCode-native Markdown agent definitions
│       ├── orchestrator.md
│       ├── auditor.md
│       ├── auditor-synthesizer.md
│       ├── verifier.md
│       ├── planner.md
│       ├── implementer.md
│       └── reviewer.md
├── .antigravity-plugin/
│   └── plugin.json             # Antigravity CLI plugin manifest
├── .codex-plugin/
│   └── plugin.json             # OpenAI Codex CLI plugin manifest
├── .cursor-plugin/
│   └── plugin.json             # Cursor IDE plugin manifest
├── .claude-plugin/
│   └── plugin.json             # Claude Code plugin manifest
├── docs/
│   ├── README.md               # Master documentation index & agent navigation router
│   ├── agent_architecture/     # Operational specifications, patterns, & implementation rules
│   └── research_dossiers/      # Empirical literature dossiers & benchmark foundations
└── .agent_harness/             # Designated folder for autonomous reproduction tests
```

---

## 3. Harness Installation & Usage

### Antigravity CLI (`agy`)
- **Workspace Discovery:** Place this repository or symlink it inside `.agents/plugins/verify-and-fix`.
- **Global Installation:** Symlink or copy to `~/.gemini/config/plugins/verify-and-fix`.
- **Trigger:** Type `/verify-and-fix` or prompt: `"Run a deep empirical defect verification pass on this codebase"`. Antigravity automatically discovers all 7 subagents declared in `plugin.json`.

### OpenCode
- **Local Directory Configuration:** In `opencode.json`, add the repository path to `plugins`:
  ```json
  {
    "plugins": ["/path/to/workflow-setup"]
  }
  ```
- **Git Spec Installation:**
  ```json
  {
    "plugins": ["verify-and-fix@git+https://github.com/<owner>/workflow-setup.git"]
  }
  ```
- **Trigger:** Type `/verify-and-fix` or invoke the primary orchestrator `@orchestrator`. Subagents `@auditor`, `@verifier`, `@planner`, `@implementer`, and `@reviewer` are registered automatically.

### OpenAI Codex CLI
- **Installation:** Symlink or copy to `~/.codex/skills/` or declare under your Codex plugin marketplace.
- **Trigger:** Invoked via `/verify-and-fix` skill or directly via prompt. Codex reads `.codex-plugin/plugin.json` and `./skills/`.

### Cursor IDE
- **Installation:** Load as a local Cursor plugin or configure in `.cursor/plugins/`.
- **Trigger:** Cursor recognizes `.cursor-plugin/plugin.json` and `./skills/verify-and-fix/SKILL.md`.

### Claude Code
- **Installation:** Place under `.claude-plugin/` or install via plugin manager. Claude Code auto-discovers `skills/`.

---

## 4. Empirical Grounding & Research References

The design of this plugin is grounded in published empirical research across software engineering benchmarks:
- **AutoCodeRover (ISSTA 2024, arXiv:2404.05427):** AST symbol extraction and localized search.
- **Agentless (Xia et al., arXiv:2407.01489):** Proof that over-planning degrades localized fixes ($T_C$ routing).
- **SWE-bench (Jimenez et al., ICLR 2024, arXiv:2310.06770):** Formal dual-suite testing (Fail-to-Pass + Pass-to-Pass).
- **SWE-agent (Yang et al., NeurIPS 2024, arXiv:2405.15793):** Agent-Computer Interface (ACI) and anchored search/replace blocks.
- **Multiagent Debate (Du et al., ICML 2024, arXiv:2305.14325):** Adversarial verification in clean context windows.
- Full technical specifications and research dossiers are documented in [`docs/`](./docs/README.md) (see [`docs/agent_architecture/`](./docs/agent_architecture/README.md) and [`docs/research_dossiers/`](./docs/research_dossiers/README.md)).

---

## 5. License
MIT
