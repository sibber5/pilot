# Multi-Agent Defect Verification & Resolution Workspace Guidelines (`rules/AGENTS.md`)

This plugin provides the **Automated Defect Verification & Resolution Workflow**. All AI coding agents operating within this workspace or utilizing this plugin (Antigravity CLI, OpenAI Codex, Claude Code, Cursor, OpenCode) must adhere to the rules, safety boundaries, and execution protocols documented below.

---

## 1. Primary Workflow Capabilities & Triggering

The multi-agent workflow is an intensive, high-rigor pipeline (Auditor -> Verifier -> Planner -> Implementer -> Reviewer -> Integrator) designed for comprehensive code quality, defect eradication, and deep architectural resolution.

### Target Scope Invariance (Any Code Subset Supported):
The workflow is designed to execute against **any subset of code**—scope width is **NEVER** an activation prerequisite:
1. **Full Codebase Mode:** Scans the entire repository AST symbol map.
2. **Feature / Path Mode:** Bounds analysis strictly to a designated directory, subsystem, or service (e.g. `src/auth/`).
3. **Commit / Diff Review Mode:** Evaluates changes in a specific commit or range of commits (`git diff <base>..<head>`).

### Activation Gate: Triggered Strictly by "Deepness" (Rigor of Verification):
The trigger decision is governed entirely by the **depth and rigor** of the requested task, NOT by how many files or lines are involved.

- **Activate `/verify-and-fix` ONLY when:**
  1. The user explicitly requests `/verify-and-fix`, or asks to launch the multi-agent defect verification and resolution workflow.
  2. The user requests a **deep, rigorous verification and resolution pass** on the targeted code subset (whether an entire codebase, a single feature/module, or a single commit diff) that requires:
     - Empirical proof of defects (writing reproduction scripts/tests in `.agent_harness/` with deterministic `exit 1` unpatched -> `exit 0` resolved).
     - Exhaustive edge-case discovery, deep root-cause diagnosis, or systematic defect eradication.
     - Multi-stage lifecycle execution: worktree-isolated implementation, AST symbol locks, and adversarial review gates.

- **Do NOT Activate `/verify-and-fix` for (Bypass for in-turn response):**
  1. Routine, localized, or shallow bug fixes (e.g., typos, simple off-by-one errors, obvious null checks, quick syntax or lint fixes).
  2. Conversational queries, code explanations, or informal inspection requests.
  3. Routine feature additions, straightforward tests, or standard small refactors that do not require empirical test harnesses, worktrees, or adversarial reviewer subagents.
  *For all such shallow or routine tasks, perform the work directly and locally in-turn within the active conversation without launching the multi-agent workflow.*

---

## 2. Invariant Rules for All Agents

### Rule 1: Action Reversibility Taxonomy (Non-Negotiable)
- **Tier 1 (Autonomous):** Reading files, code searches, isolated local worktrees under `.worktrees/` (branched on `workflow/verify/*` and `workflow/feature/*`), non-destructive test execution, and atomic commits on isolated local integration branches (`workflow/candidate-fixes`) are 100% autonomous.
- **Tier 2 (Conditional Gate):** Installing packages from official package registries or editing project build files requires static validation.
- **Tier 3 (Mandatory Human Sign-off):** Merging into `main`/default branch, pushing to a remote origin, deleting files/directories outside the active worktree, or mutating databases strictly requires interactive human approval via modal.

### Rule 2: Specialized Stage Invariants
- **Auditor:** Passive read-only scanning only. Direct file write/edit tools are disabled on harnesses supporting independent shell/write toggles (OpenCode `edit/patch/write: false`, Claude Code `disallowedTools: [Write, Edit]`, Codex `sandbox: read-only`), while harnesses that couple shell execution with write permissions (Antigravity `enable_write_tools: true`, Cursor `readonly: false`) retain combined tool access strictly so the Auditor can invoke `<PLUGIN_ROOT>/scripts/decision_engine.py ast-query`; across all non-sandboxed harnesses, the read-only boundary is **prompt-enforced** (all repository mutations are owned exclusively by the Orchestrator and worktree-isolated workers). No code diffs or implementation plans. Hard ceiling: 15 tool turns.
- **Auditor Synthesizer:** Passive fan-in deduplication and AST symbol correlation across Auditor streams; zero code editing; emits canonical `RawAuditReport` JSON.
- **Verifier:** Empirical reproduction proofs required (`exit 1` unpatched, `exit 0` resolved) inside isolated `workflow/verify/<finding_id>` worktrees. In zero-test repositories, author self-contained scripts inside `.agent_harness/`. Hard ceiling: 10 tool turns per finding.
- **Planner:** Conditionally activated when Task Complexity $T_C \ge 1.5$. Bounds work units to $\le 3$ files and $\le 5$ symbols. Localized fixes ($T_C < 1.5$) bypass planning.
- **Sub-Orchestrator:** Dynamically instantiated at Stage 3 when findings span $\ge 2$ decoupled domains or workload volume $M \ge 6$. Enforces Stage 3 (`tc`/Planner, `partition-units`), isolated `workflow/feature/<unit_id>` worktrees, automated Gates 1–3, Gate 4 clean-context review, and `execution_receipt` rollups without directly editing source code.
- **Implementer:** Blast radius containment. Edit only assigned target files and symbols inside isolated `workflow/feature/<unit_id>` worktrees. Emit changes using Anchored Search/Replace blocks (`<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE`). Hard ceiling: 8 edit-and-test turns per unit.
- **Reviewer:** Adversarial inspection with a blank context window. Audits raw unified diffs for logic regressions, trivial stubs, test tampering, hardcoded constants, and inline suppressions. Zero write tools.

### Rule 3: Zero-Test Codebase Adaptation, `.agent_harness/`, & Safe Cleanup
- All synthesized reproduction scripts must be written to `.agent_harness/reproduce_<finding_id>.<ext>`.
- Ephemeral Verifier/Implementer worktree rollback must always use: `git reset --hard HEAD && git clean -fdx --exclude=.agent_harness --exclude=.workflow_state.json --exclude=.worktrees && git worktree prune`.
- Routine worktree and branch cleanup must use `<PLUGIN_ROOT>/scripts/clean-workspace.ps1` / `clean-workspace.sh`: default no-arg runs prune ONLY registered non-primary worktrees under `<repo_root>/.worktrees/` and ONLY `workflow/verify/*` and `workflow/feature/*` branches without resetting the root repository or deleting gitignored files; targeted removal validates `.worktrees/` residency and fails closed on invalid paths; root-repo rollback requires explicit `-ResetRoot` / `--reset-root` (using `git clean -fd` without `-x`).
- Additions within `.agent_harness/` are whitelisted from Gate 1 test-tampering rejection rules.

---

## 3. Reference Architecture Map
- [`workflow.md`](../workflow.md): Complete end-to-end workflow architecture.
- [`scripts/agent_templates/README.md`](../scripts/agent_templates/README.md): Single-source-of-truth maintainer guide for agent generation (`scripts/generate_agents.py`).
- [`agents/`](../agents/): Auto-generated Antigravity CLI native agent declarations (`*.agent.md`; generated alongside `.opencode/agents/`, `.claude-plugin/agents/`, `.codex-plugin/agents/`, and `.cursor-plugin/agents/` from `scripts/agent_templates/` + `workflow/roles/` — do not hand-edit directly).
- [`skills/verify-and-fix/SKILL.md`](../skills/verify-and-fix/SKILL.md): Orchestrator execution runbook for local sessions and CI pipelines.
- [`workflow/roles/`](../workflow/roles/): Canonical role specifications and Draft-07 JSON schemas (schema source of truth).
- [`workflow/protocols/`](../workflow/protocols/): Decision logic ($T_C$), safeguards, multi-iteration convergence, and HITL escalation.
