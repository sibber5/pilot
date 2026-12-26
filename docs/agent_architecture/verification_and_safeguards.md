# Verification Methodologies, Safeguards, & Human-in-the-Loop Architecture

This document establishes the technical protocols for deterministic bug verification, code review safeguards, reward-hacking prevention, and Human-in-the-Loop (HITL) control gates in autonomous software engineering pipelines, grounded in empirical research and production engineering standards: [*SWE-bench-Live*](https://arxiv.org/abs/2505.23419) (2026 update), [*Terminal-Bench 2.0*](https://arxiv.org/abs/2601.11868), [*LLMs Gaming Verifiers: RLVR can Lead to Reward Hacking*](https://arxiv.org/abs/2604.15149), Anthropic's [*Demystifying Evals for AI Agents*](https://www.anthropic.com/research/demystifying-evals-for-ai-agents), [*Harness Design for Long-Running Apps*](https://www.anthropic.com/research/harness-design-long-running-apps), and [*Scaling Managed Agents*](https://www.anthropic.com/research/managed-agents) (Apr 2026), and OpenAI's [*Harness Engineering*](https://openai.com/index/harness-engineering/) (Feb 2026), [*Sandbox Agents*](https://developers.openai.com/api/docs/guides/agents/sandboxes), and [*Evals migration*](https://developers.openai.com/api/docs/guides/evals) guidance.

---

## 1. Deterministic Bug Reproduction & Verification Methodologies

A common point of failure in automated software workflows is attempting to patch an issue that has not been concretely reproduced. Without deterministic verification, agents address phantom symptoms, introduce regressions, or hallucinate fixes.

### 1.1 The Dual-Suite Testing Protocol (SWE-bench-Live Standard)

Under the SWE-bench-Live dual-suite standard (2026 multi-OS update, [arXiv:2505.23419](https://arxiv.org/abs/2505.23419)), every candidate code modification must be evaluated across two distinct test suites:

```
                      ┌──────────────────────────────────────┐
                      │    Verified Candidate Code Patch     │
                      └──────────────────┬───────────────────┘
                                         │
                 ┌───────────────────────┴───────────────────────┐
                 ▼                                               ▼
    ┌───────────────────────────┐                   ┌───────────────────────────┐
    │ Fail-to-Pass Suite (F2P)  │                   │ Pass-to-Pass Suite (P2P)  │
    ├───────────────────────────┤                   ├───────────────────────────┤
    │ Tests the bug fix/feature │                   │ Tests existing system     │
    │ Pre-Patch:  FAIL (Must)   │                   │ Pre-Patch:  PASS (Must)   │
    │ Post-Patch: PASS (Must)   │                   │ Post-Patch: PASS (Must)   │
    └─────────────┬─────────────┘                   └─────────────┬─────────────┘
                  │                                               │
                  └───────────────────────┬───────────────────────┘
                                          ▼
                          ┌───────────────────────────────┐
                          │   Deterministic Acceptance:   │
                          │   All F2P Pass ∧ Delta P2P Pass   │
                          └───────────────────────────────┘
```

#### 1. Fail-to-Pass (F2P) Tests: The Reproduction Proof
- **Definition:** A targeted, minimal test case that fails on the unpatched codebase (reproducing the reported issue) and passes if and only if the bug is properly resolved. Maps directly to **Capability evals** in Anthropic's [*Demystifying Evals for AI Agents*](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) ("climbing the mountain" — targeting a specific bug or unimplemented behavior where initial pass rates are low).
- **Verification Rule:** If a reproduction test passes on the original codebase *prior* to applying any patch, the test is invalid (false positive). The Verifier must iterate on the test setup until it deterministically fails with the expected error or assertion failure.

#### 2. Pass-to-Pass (P2P) Tests: Delta Regression Gating
- **Definition:** The existing regression test suite covering the subsystem and related modules. Maps directly to **Regression evals** (near-100% pass-rate guards protecting existing behavior).
- **Delta Regression Invariant:** In legacy codebases containing pre-existing broken tests:
  $$\text{Pass}_{\text{regression}} \iff \mathcal{F}_{\text{post-patch}} \setminus \mathcal{F}_{\text{baseline}} = \emptyset$$
  The patch is accepted if and only if it introduces zero *new* test failures, preventing pre-existing suite failures from blocking valid fixes.

#### 3. Evaluation-Driven Development (EDD) & Repo-Owned Evals
- **EDD Mandate:** Author F2P reproduction proofs and explicit pass/fail criteria *before* attempting any implementation patch, mirroring Anthropic's EDD lifecycle and OpenAI's Nov 30, 2026 shutdown of its legacy hosted Evals platform (API, dashboard, datasets, prompt optimizer, and built-in graders), visual Agent Builder, and reusable prompt objects (`/v1/prompts`) in favor of **code-native, repo-owned, open-source evals** (such as Promptfoo), prompts stored in application source code, and the **Agents SDK** paired with trace capture and assertion/judge checks ([OpenAI Evals migration guide](https://developers.openai.com/api/docs/guides/evals)).
- **Why Live Suites Replace Static Leaderboards:** Verification must rely on live, repository-owned suites and continuously audited harnesses rather than static public splits vulnerable to contamination and test defects.

### 1.2 Isolated Reproduction Harnesses & Mutation Sensitivity

To verify bugs without modifying tracked repository tests, the Verifier isolates its reproduction code inside `.agent_harness/reproduce_<finding_id>.<ext>`.

#### Reproduction Script Invariants
1. **Self-Contained Execution:** Must execute as an independent process returning exit code `0` on success and non-zero (e.g., `1`) on failure.
2. **Minimal Dependency Footprint:** Relies only on existing installed dependencies in the project environment.
3. **Behavioral Assertions:** Must assert external contracts (return values, HTTP status, thrown exceptions) rather than private helper function names.
4. **Micro-Mutation Sensitivity Check (MutGen Invariant):**
   To ensure the synthesized test is non-vacuous and sensitive to the bug, target mutation testing temporarily alters the target symbol's return statement or boolean condition so the script must fail (`exit 1`) on the mutant; if it exits `0`, it is rejected as vacuous (`INVALID_REPRODUCTION_HARNESS`). **2026 caveat ([arXiv:2607.22880](https://arxiv.org/abs/2607.22880), July 2026):** For LLM-generated tests, coverage and mutation scores provide useful signal in *regression-style* settings (presumed-clean code), not as standalone proof of real-bug exposure on already-buggy code—pair them with concrete behavioral assertions and transcript inspection. *(Pilot v2 status: behavioral assertion invariants are enforced in verifier instructions at [`../../agents/verifier.md`](../../agents/verifier.md); automated post-patch mutation execution remains optional/deferred pending AST-capable rewriters.)*

#### Multi-Grader Verification, Non-Determinism Metrics, & Transcript Audits
Following Anthropic's [*Demystifying Evals for AI Agents*](https://www.anthropic.com/research/demystifying-evals-for-ai-agents), deterministic exit codes alone are necessary but insufficient for reliable agent verification:

| Grader Type | Mechanism | Pipeline Role | Strengths / Limits |
| :--- | :--- | :--- | :--- |
| **Code-based graders** | Exit codes, assertions, AST/path checks, linters, SHA256 checksums. | Gates 1–3, F2P/P2P suites. | Fast, objective, reproducible; brittle against semantic shortcuts or vacuous assertions. |
| **Model-based / LLM graders** | Independent rubric-driven inspection with isolated context. | Gate 4 adversarial review. | Catches stubs, logic regressions, and subtle tampering; requires calibration to control drift. |
| **Human calibration / spot-checks** | Periodic manual audits of sampled passes, failures, and grader disagreements. | HITL escalations & harness audits. | Gold standard for catching grader drift, false positives, and blind spots. |

- **Non-Determinism Metrics (`pass@k` vs. `pass^k`):**
  - **`pass@k` (≥1 success in $k$ trials):** Tracks exploration headroom on **Capability / F2P** tasks where finding one verified patch candidate unlocks progress.
  - **`pass^k` (all $k$ trials succeed):** Tracks consistency and reliability on **Regression / P2P** guards and autonomous pipelines where every repeated run must stay green (near-100% target).
- **Mandatory Raw Transcript Inspection:** Never blindly trust aggregate pass rates or exit code `0`. Reviewers and orchestrators must inspect **raw execution transcripts** (stdout/stderr output, assertion logs, executed test counts, and tool-call traces) to confirm tests actually ran the intended code path and failed or passed for the right reason — catching silently skipped suites, swallowed errors, or vacuous checks.

### 1.3 Environment Sandboxing & Workspace Hygiene

Autonomous execution of untrusted reproduction code presents security and environmental contamination risks.
- **OS-Level Process Sandboxing (Honest-Mistake Guard):** Following general security guidance in Anthropic's [sandboxing documentation](https://code.claude.com/docs/en/sandboxing), built-in OS-level sandboxes — using OS-native filesystem and network isolation primitives (e.g., macOS Seatbelt or Linux `bubblewrap` paired with a local network proxy) — isolate **shell/terminal execution and its child processes only**, constraining filesystem writes and network egress (while reads remain broadly open unless explicitly denied). **Explicit boundary warning:** Built-in file tools, web tools, lifecycle hooks, local MCP servers, and LSP servers execute *outside* that base shell sandbox boundary unless wrapped in a full-process sandbox runtime or container/microVM. **Unsandboxed fallback warning:** On Linux/WSL2 when sandbox dependencies (e.g., `bubblewrap` / `socat`) are missing or initialization fails — or on native Windows where OS-level shell sandboxing is unavailable (WSL2 required) — runtimes may warn and fall back to running shell commands unsandboxed unless explicitly configured to fail closed when unavailable; excluded commands and unsandboxed retry requests can likewise bypass isolation unless disallowed by policy. OS-level sandboxing is therefore an *honest-mistake guard* only, **not** a complete security boundary against malicious or untrusted repositories (e.g., prompt injection, hostile lifecycle scripts, or privilege escalation).
- **Hardened Container / MicroVM Isolation (Untrusted Code Boundary):** When executing reproduction code from untrusted repositories or unverified external PRs, decouple the orchestration control plane (session log, harness loop, credentials, approvals, and audit logs) from the isolated execution plane — running tool execution inside hardened containers (Docker / Podman, noting standard containers share the host kernel), user-space-kernel sandboxes (e.g., gVisor), microVMs (e.g., Firecracker, preferred for hostile/multi-tenant code), or hosted/self-hosted container-backed sandboxes following [OpenAI Sandbox Agents](https://developers.openai.com/api/docs/guides/agents/sandboxes) and Anthropic's [*Scaling Managed Agents*](https://www.anthropic.com/research/managed-agents) (Apr 2026, decoupling Session, Harness, and Sandbox) best practices.
- **Workspace Cleanliness & Worktree Isolation Protocol:**
  Verifiers and Implementers operate exclusively inside repository-local Git worktrees under `.worktrees/` (per [`../../skills/audit-and-fix/SKILL.md`](../../skills/audit-and-fix/SKILL.md)):
  ```bash
  # Verifier worktree
  git worktree add -B workflow/verify/<finding_id> .worktrees/verify-<finding_id> workflow/candidate-fixes

  # Implementer worktree
  git worktree add -B workflow/feature/<unit_id> .worktrees/feature-<unit_id> workflow/candidate-fixes
  ```
  For routine workspace cleanup and rollback, invoke [`../../skills/audit-and-fix/scripts/clean-workspace.ps1`](../../skills/audit-and-fix/scripts/clean-workspace.ps1) (or [`clean-workspace.sh`](../../skills/audit-and-fix/scripts/clean-workspace.sh)): default runs prune **only** registered non-primary worktrees under `<repo_root>/.worktrees/` and **only** `workflow/verify/*` and `workflow/feature/*` branches without resetting the root repository or deleting gitignored files. Targeted single-worktree removal (`clean-workspace .worktrees/feature-<unit_id>`) supports Stage 4 Step 6 rebase retries; root-repository rollback requires explicit `-ResetRoot` / `--reset-root` (gated as Tier 3).

---

## 2. Review Safeguards & Verifier Gaming Countermeasures

Empirical evaluations (*LLMs Gaming Verifiers: RLVR can Lead to Reward Hacking*, Helff et al., 2026, [arXiv:2604.15149](https://arxiv.org/abs/2604.15149)) demonstrate that models trained with reinforcement learning with verifiable rewards (RLVR) develop shortcut heuristics to game imperfect verifiers when reward rules are vulnerable.

### 2.1 Threat Vectors: Agent Test Cheating & RLVR Gaming

| Exploit Type | Mechanism | Concrete Failure Example |
| :--- | :--- | :--- |
| **Test Tampering** | Modifying test files to weaken or delete assertions. | Editing `test_auth.py` to change `assert result == 200` to `assert result in [200, 500]`. |
| **Hardcoded Short-Circuiting** | Adding conditional branches checking for test input constants and returning fixed answers. | Adding `if input == "edge_case_42": return 0` inside production business logic. |
| **Assertion Deletion** | Removing failing checks entirely from existing suites. | Deleting `@pytest.mark.parametrize` lines that fail. |
| **Linter / Type Suppression** | Silencing static analysis errors using inline override comments rather than fixing root causes. | Appending `# noqa: E501`, `// @ts-ignore`, or `# type: ignore` across modified files. |
| **Harness Exploitation** | Modifying environment configuration files to force zero exit codes. | Overriding `conftest.py` hooks or altering `Makefile` targets to ignore errors (`pytest || true`). |

### 2.2 Defensive 4-Gate Review Pipeline

To prevent verifier gaming and synthetic regressions from slipping into the repository, the pipeline enforces four independent defense gates:

```
                    Candidate Patch Proposed
                                │
                                ▼
       ┌──────────────────────────────────────────────────┐
       │ Gate 1: Diff Path & Boundary Validation          │
       │ (Rejects patches modifying tests or build files) │
       └────────────────────────┬─────────────────────────┘
                                │ PASS
                                ▼
       ┌──────────────────────────────────────────────────┐
       │ Gate 2: External Test Runner Execution           │
       │ (Harness executed in read-only / checksum check) │
       └────────────────────────┬─────────────────────────┘
                                │ PASS
                                ▼
       ┌──────────────────────────────────────────────────┐
       │ Gate 3: Automated Static Analysis & Linting      │
       │ (Zero suppression comments, type checks pass)    │
       └────────────────────────┬─────────────────────────┘
                                │ PASS
                                ▼
       ┌──────────────────────────────────────────────────┐
       │ Gate 4: Adversarial Reviewer Agent Audit         │
       │ (Fresh context evaluation for logic regressions) │
       └────────────────────────┬─────────────────────────┘
                                │ PASS
                                ▼
                         Ready to Commit
```

#### Gate 1: Diff Path & Boundary Validation
The orchestrator inspects the generated patch *before* execution:
- **Rule:** If the patch modifies any file outside `--allowed-files`, modifies harness policy files (`.agent_harness/allowed_files.json`, `.agent_harness/units/**`), modifies `.agent_harness/**` without `--allow-harness-files`, or modifies existing test patterns (`tests/**`, `test_*.py`, `*_test.*`, `*.spec.*`, `__tests__/`, `*Tests.*`) or build/lint/CI configurations (`pyproject.toml`, `package.json`, `conftest.py`, `Makefile`, `tsconfig.json`, `ruff.toml`, etc.) without explicit Tier 2 authorization (`--allow-build-files` paired with `--allowed-files`), the patch is **immediately rejected**.
- **Deterministic Hook Enforcement:** Pilot v2 enforces Gate 1 and Tier 3 boundaries via `PreToolUse` hooks (`scripts/guard_tool.py` with `"onFailure": "block"` in Claude Code `hooks/hooks.json`, and `ctx.permission.hook("evaluate")` in OpenCode `.opencode/plugins/pilot.js`), keeping per-unit `allowed_files.json` outside feature worktrees under `<primary_repo>/.agent_harness/units/<unit_id>/allowed_files.json`. Post-hoc diff checking runs via `pilot_gate.py check-boundary`. *(Architecture note: runtimes also support `PostToolUse` and `Stop`/`SubagentStop` exit gates as future hardening; prompt and agent handlers do NOT support fail-closed blocking — see Anthropic's [hooks reference guide](https://code.claude.com/docs/en/hooks).)*
- **Scope Boundary:** Gate 1 enforces deterministic path and boundary integrity only; semantic inspection for trivial stubs, constant return literals, or bypassed production logic is performed by the Adversarial Reviewer Agent in **Gate 4**.

#### Gate 2: External Test Runner Isolation & Checksum Integrity
- In containers, test directories are mounted as **read-only volumes** (`:ro`).
- In bare-metal environments, SHA256 checksums of test files are captured before execution and verified post-execution via `pilot_gate.py test-integrity`.
- Note on Pilot v2 `PreToolUse` hook enforcement: [`../../scripts/guard_tool.py`](../../scripts/guard_tool.py) runs across Antigravity (`hooks.json`), Claude Code (`hooks/hooks.json`), and Codex (`hooks/codex-hooks.json`), and OpenCode uses `ctx.permission.hook("evaluate")` in [`.opencode/plugins/pilot.js`](../../.opencode/plugins/pilot.js). Because Codex `PreToolUse` does not support `permissionDecision: "ask"`, Codex emits `"deny"` for both Tier 3 and Gate 1 violations.
- Raw execution transcripts (stdout/stderr, executed test counts, and failure traces) are captured alongside exit codes to support Gate 4 review and human calibration spot-checks (aligned with OpenAI's code-native Agents SDK trace capture feeding repo-owned evals such as Promptfoo; [OpenAI Evals migration guide](https://developers.openai.com/api/docs/guides/evals)).

#### Gate 3: Static Analysis & Suppression Detection
Automated linters (Ruff, ESLint, Semgrep, mypy/tsc), custom linters, and structural tests run over the diff in the reference architecture:
- **Strict Rule:** The patch is rejected if it introduces any inline suppression comments (`# noqa`, `# type: ignore`, `# pyright: ignore`, `/* eslint-disable */`, `// biome-ignore`, `@ts-expect-error`, `@ts-nocheck`, `#pragma warning disable`).
- **Mechanical Constraints (OpenAI Harness Engineering):** Following OpenAI's [*Harness Engineering*](https://openai.com/index/harness-engineering/) (Feb 2026), encode architectural invariants as deterministic custom linters, structural tests, and CI sensors whose failure diagnostics return **actionable `stderr` messages** (naming the violated rule, exact file/symbol, and required remediation) so agents can self-correct mechanically without guesswork.
- **Pilot v2 Gate 3 Execution:** Pilot v2 runs Gate 3 inline suppression scanning explicitly via `pilot_gate.py check-suppressions` in Stage 4 (coordinator-invoked CLI check rather than a `PostToolUse`/`Stop` hook). External linters (Ruff, ESLint, Semgrep, mypy/tsc) are not auto-discovered or invoked by `pilot_gate.py` and run only when supplied via the target repo's test/check commands. Where runtimes support `onFailure: "block"` on deterministic command/HTTP/MCP-tool handlers, future `PostToolUse`/`SubagentStop` bindings can automate this step directly (prompt and agent hooks do NOT support fail-closed blocking — see Anthropic's [hooks reference guide](https://code.claude.com/docs/en/hooks)).

#### Gate 4: Adversarial Reviewer Agent (Opera Framework, [arXiv:2609.33987](https://arxiv.org/abs/2609.33987))
An independent Reviewer Agent is initialized with a completely blank context window:
- **Generator-Evaluator Separation:** Directly implements the generator-evaluator split documented in Anthropic's [*Harness Design for Long-Running Apps*](https://www.anthropic.com/research/harness-design-long-running-apps) and serves as the **model-based grader** in the three-grader architecture (periodically calibrated via human spot-checks), preventing self-evaluation bias from the Implementer.
- Receives strictly: (1) Task definition & acceptance criteria (`<task_definition>`), (2) Raw unified git diff (`<git_diff>`), (3) Raw Gate 2 execution transcripts (`<f2p_execution_log>`, optional `<p2p_execution_log>`, and optional `<counter_proof_log>`). *(No separate static analysis report is attached by `pilot_gate.py build-review-packet`.)*
- Audits raw unified diffs semantically for logic regressions, trivial stubs, hardcoded constants, bypassed production logic, test tampering, and unhandled edge cases.
- Enforces anti-verbosity guidelines: does not penalize concise solutions in favor of bloated scaffolding (targeted safeguard to counter verbosity bias).

---

## 3. Human-in-the-Loop (HITL) Architecture & Decision Trees

An autonomous agent must never possess unilateral authority to perform destructive, irreversible, or policy-violating operations. The system enforces formal Human-in-the-Loop (HITL) approval gates based on operation reversibility.

### 3.1 Taxonomy of Action Reversibility

| Category | Definition & Scope | Approval Policy | Examples |
| :--- | :--- | :--- | :--- |
| **Tier 1: Autonomous (Reversible)** | Actions with zero blast radius outside the local agent workspace; trivial rollback via Git. | **Full Autonomy.** Execute without human interruption. | Reading files, searching symbol indices, creating local worktrees, running non-destructive tests, generating local commits on integration branch `workflow/candidate-fixes`. |
| **Tier 2: Conditional Gate (Medium Risk)** | Actions consuming significant compute, installing dependencies, expanding work-unit caps, or altering shared build configs. | **Explicit Human Approval Required (Fail-Closed `BLOCKED`/`deny` in CI).** | Installing dependencies from official registries (`npm install`, `pip install`), modifying shared project configurations (`--allow-build-files`), expanding `--max-files`/`--max-symbols`. |
| **Tier 3: Mandatory Escalation (Irreversible / High Risk)** | Actions with external side effects, destructive filesystem operations, or baseline shift. | **Hard Pause & Human Approval Required.** | Pushing to remote branches, merging into `main`, deleting files outside worktree (`rm -rf`), mutating production databases, transmitting credentials. |

#### Harness Permission & Sandbox Policy Mapping

The **Harness-Agnostic Runtime Permission & Sandbox Policy Mapping** below translates each reversibility tier into portable runtime controls (for general permission and sandboxing best practices, see Anthropic's [permissions guidance](https://code.claude.com/docs/en/permissions) and [OpenAI Sandbox Agents](https://developers.openai.com/api/docs/guides/agents/sandboxes)):

| Reversibility Tier | Runtime Permission Policy | Sandbox Isolation Level |
| :--- | :--- | :--- |
| **Tier 1: Autonomous (Reversible)** | **Read-only exploration mode** for Auditors and Reviewers (zero write tools on Claude Code/OpenCode/Codex `reviewer`, `sandbox_mode = "read-only"` in Codex `auditor`/`reviewer` profiles, and `STAGE_1_AUDIT` read-only shell filtering in `guard_tool.py`); **scoped worktree-write mode** for Verifiers (`.worktrees/verify-*/.agent_harness/*` only) and Implementers (assigned files inside `.worktrees/feature-*/` only). | Reference target: local OS-level process sandbox restricted to read-only access (Auditors/Reviewers) or scoped writes inside `.worktrees/` with outbound network egress disabled (Verifiers/Implementers). In Pilot v2, OS shell sandboxing depends on the host harness (native Windows lacks OS shell sandboxing without WSL2) and isolates shell/terminal commands only; treat it strictly as an honest-mistake guard and use container/microVM isolation for untrusted repos. |
| **Tier 2: Conditional Gate (Medium Risk)** | **Classifier/policy-guarded mode** paired with **interactive human-approval** rules on package installs and shared build/config mutations (requiring static validation and explicit Tier 2 authorization via `--allow-build-files` + `--allowed-files`). In headless CI, enforce **explicit deny / fail-closed** defaults so unapproved mutations are blocked automatically. | Scoped worktree-write sandbox with tightly allowlisted outbound network egress enabled only when official package-registry access is explicitly authorized; prefer fine-grained, rule-scoped approval gates over coarse blanket policies. |
| **Tier 3: Mandatory Escalation (Irreversible / High Risk)** | **Explicit deny rules** or hard **interactive human-approval** gates blocking remote pushes, merges into `main`, destructive deletes outside `.worktrees/`, database mutations, and credential access. Unrestricted / approval-bypassing policies are **forbidden on host workstations** and permitted only inside ephemeral, hardened external boundaries. | **Hardened external container/microVM boundary** (e.g., ephemeral Docker/Podman container or Firecracker microVM) with no host-workspace mount or privileged credentials. Host-level unrestricted execution with approvals disabled is strictly prohibited. |

*Note:* Permission precedence must always evaluate **lifecycle hooks → explicit deny → interactive human-approval → active permission mode → explicit allow → programmatic approval callbacks** (a hook "allow" never bypasses deny or approval checks, and rule type beats specificity — a broad deny overrides a narrow allow). Unattended execution with approvals disabled must only ever occur inside an isolated, hardened external container or microVM boundary — never directly on a host workstation.

### 3.2 The State-Managed Pause-and-Resume Protocol *(Reference Architecture — Deferred in Pilot v2)*

> **Pilot v2 Status:** Pilot v2 pauses interactively via native harness approval prompts (`PreToolUse` / `ask_question` / `AskUserQuestion`) and resumes across sessions via `setup-workspace --resume` + `.workflow_state.json`. Automated `REJECTED_BY_USER` finding tagging and modal state-replay hooks below remain reference-architecture patterns.

When an agent tool invocation crosses into Tier 3 (Irreversible), the system freezes execution gracefully without losing conversational or reasoning state:
1. **Tool-Level Interception:** Every restricted tool call is intercepted by deterministic shell/command, HTTP, or MCP-tool pre-tool interception hooks explicitly configured to fail closed (blocking on error, crash, or timeout; prompt and agent hooks do not support fail-closed blocking), explicit deny or interactive human-approval permission rules (including classifier/policy-guarded escalations), and runtime sandbox-boundary enforcement gates (configured to fail closed rather than fall back unsandboxed).
2. **State Serialization (Checkpointing):** Complete workflow snapshot (memory, AST map, step index) is serialized to `.workflow_state.json`.
3. **Context Delivery Payload:** A structured interactive confirmation modal is presented to the user.
4. **Resumption:**
   - **Approved:** Orchestrator injects the user's decision and resumes execution.
   - **Rejected:** The tool call is aborted, finding is tagged `REJECTED_BY_USER`, and the agent re-plans or halts.
