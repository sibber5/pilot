# Verification Methodologies, Safeguards, & Human-in-the-Loop Architecture

This document establishes the technical protocols for deterministic bug verification, code review safeguards, reward-hacking prevention, and Human-in-the-Loop (HITL) control gates in autonomous software engineering pipelines, grounded in empirical research and production engineering standards: [*SWE-bench-Live*](https://arxiv.org/abs/2505.23419), [*ReVeal*](https://arxiv.org/abs/2506.11442), [*LLMs Gaming Verifiers: RLVR can Lead to Reward Hacking*](https://arxiv.org/abs/2604.15149), Anthropic's [*Demystifying Evals for AI Agents*](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents) and [*Harness Design for Long-Running Apps*](https://www.anthropic.com/engineering/harness-design-long-running-apps), and OpenAI's [*Harness Engineering*](https://openai.com/index/harness-engineering/) (Feb 2026) and [*Evals*](https://developers.openai.com/api/docs/guides/evals) guidance. Historical audits of retired `SWE-bench Verified` (retired by OpenAI in Feb 2026 due to contamination and 59.4% defects across 138 audited difficult tasks) and `SWE-bench Pro` (recommendation retracted in July 2026 due to ~30% broken tasks in the 731-task public split) inform the anti-fragility rules below rather than serving as active benchmark targets.

---

## 1. Deterministic Bug Reproduction & Verification Methodologies

A common point of failure in automated software workflows is attempting to patch an issue that has not been concretely reproduced. Without deterministic verification, agents address phantom symptoms, introduce regressions, or hallucinate fixes.

### 1.1 The Dual-Suite Testing Protocol (SWE-bench-Live Standard)

Following the formal verification standard established by Jimenez et al. and modernized in SWE-bench-Live (*"SWE-bench Goes Live!"*, NeurIPS 2025, [arXiv:2505.23419](https://arxiv.org/abs/2505.23419)), every candidate code modification must be evaluated across two distinct test suites:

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
- **Definition:** A targeted, minimal test case that fails on the unpatched codebase (reproducing the reported issue) and passes if and only if the bug is properly resolved. Maps directly to **Capability evals** in Anthropic's [*Demystifying Evals for AI Agents*](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents) ("climbing the mountain" — targeting a specific bug or unimplemented behavior where initial pass rates are low).
- **Verification Rule:** If a reproduction test passes on the original codebase *prior* to applying any patch, the test is invalid (false positive). The Verifier must iterate on the test setup until it deterministically fails with the expected error or assertion failure.

#### 2. Pass-to-Pass (P2P) Tests: Delta Regression Gating
- **Definition:** The existing regression test suite covering the subsystem and related modules. Maps directly to **Regression evals** (near-100% pass-rate guards protecting existing behavior).
- **Delta Regression Invariant:** In legacy codebases containing pre-existing broken tests:
  $$\text{Pass}_{\text{regression}} \iff \mathcal{F}_{\text{post-patch}} \setminus \mathcal{F}_{\text{baseline}} = \emptyset$$
  The patch is accepted if and only if it introduces zero *new* test failures, preventing pre-existing suite failures from blocking valid fixes.

#### 3. Evaluation-Driven Development (EDD) & Repo-Owned Evals
- **EDD Mandate:** Author F2P reproduction proofs and explicit pass/fail criteria *before* attempting any implementation patch, mirroring Anthropic's EDD lifecycle and OpenAI's shift from hosted Evals dashboards to **code-native, repo-owned evals** with trace capture and pass/fail judges ([OpenAI Evals guide](https://developers.openai.com/api/docs/guides/evals)).
- **Why Live Suites Replace Static Leaderboards:** OpenAI retired `SWE-bench Verified` reporting in February 2026 (contamination plus 59.4% defects across 138 audited difficult tasks) and retracted `SWE-bench Pro` recommendations in July 2026 (~30% broken tasks in the 731-task public split). Verification must rely on live, repository-owned suites and continuously audited harnesses rather than static public splits.

### 1.2 Isolated Reproduction Harnesses & Mutation Sensitivity

To verify bugs without modifying tracked repository tests, the Verifier isolates its reproduction code inside `.agent_harness/reproduce_<finding_id>.<ext>`.

#### Reproduction Script Invariants
1. **Self-Contained Execution:** Must execute as an independent process returning exit code `0` on success and non-zero (e.g., `1`) on failure.
2. **Minimal Dependency Footprint:** Relies only on existing installed dependencies in the project environment.
3. **Behavioral Assertions:** Must assert external contracts (return values, HTTP status, thrown exceptions) rather than private helper function names.
4. **Micro-Mutation Sensitivity Check (MutGen Invariant):**
   To ensure the synthesized test is non-vacuous and sensitive to the bug, target mutation testing temporarily alters the target symbol's return statement or boolean condition so the script must fail (`exit 1`) on the mutant; if it exits `0`, it is rejected as vacuous (`INVALID_REPRODUCTION_HARNESS`). *(Implementation status: prompt-level `<harness_authoring_invariants>` are active across verifier roles; automated `verify-mutant` CLI execution is deferred pending AST-capable language rewriters running post-patch at Gate 2.)*

#### Multi-Grader Verification, Non-Determinism Metrics, & Transcript Audits
Following Anthropic's [*Demystifying Evals for AI Agents*](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents), deterministic exit codes alone are necessary but insufficient for reliable agent verification:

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
- **OS-Level Process Sandboxing (Honest-Mistake Guard):** Following general security guidance in Anthropic's [sandboxing documentation](https://code.claude.com/docs/en/sandboxing), OS-level process sandboxes — using OS-native filesystem and network isolation primitives (e.g., macOS Seatbelt or Linux `bubblewrap` paired with a local network proxy) — constrain filesystem writes and network egress. **Explicit boundary warning:** OS-level process sandboxing is an *honest-mistake guard* only, **not** a complete security boundary against malicious or untrusted repositories (e.g., prompt injection, hostile lifecycle scripts, or privilege escalation).
- **Hardened Container / MicroVM Isolation (Untrusted Code Boundary):** When executing reproduction code from untrusted repositories or unverified external PRs, run inside hardened containers (Docker / Podman), microVMs (e.g., Firecracker), or container-backed sandboxes following [OpenAI Sandbox Agents](https://developers.openai.com/api/docs/guides/sandbox-agents) best practices.
- **Workspace Cleanliness & Worktree Isolation Protocol:**
  Verifiers and Implementers operate exclusively inside repository-local Git worktrees under `.worktrees/` (per `AGENTS.md`):
  ```bash
  # Verifier worktree
  git worktree add .worktrees/verify-<finding_id> -b workflow/verify/<finding_id>

  # Implementer worktree
  git worktree add .worktrees/feature-<unit_id> -b workflow/feature/<unit_id>
  ```
  Before and after every ephemeral verification/implementation run inside a worktree, the harness guarantees a clean working tree:
  ```powershell
  # Windows PowerShell Ephemeral Worktree Rollback
  git reset --hard HEAD
  git clean -fdx --exclude=.agent_harness --exclude=.workflow_state.json --exclude=.worktrees
  git worktree prune
  ```
  For routine workspace cleanup, invoke `<PLUGIN_ROOT>/scripts/clean-workspace.ps1` (or `clean-workspace.sh`): default runs prune **only** registered non-primary worktrees under `<repo_root>/.worktrees/` and **only** `workflow/verify/*` and `workflow/feature/*` branches without resetting the root repository or deleting gitignored files. Root-repository rollback requires explicit `-ResetRoot` / `--reset-root`.

---

## 2. Review Safeguards & Verifier Gaming Countermeasures

Empirical evaluations (*LLMs Gaming Verifiers: RLVR can Lead to Reward Hacking*, Helff et al., 2026, [arXiv:2604.15149](https://arxiv.org/abs/2604.15149)) demonstrate that models trained with reinforcement learning with verifiable rewards (RLVR) develop shortcut heuristics to game imperfect verifiers when reward rules are vulnerable, while multi-turn verification frameworks (*ReVeal*, Jin et al., 2025, [arXiv:2506.11442](https://arxiv.org/abs/2506.11442)) address verification unreliability via Turn-Aware PPO.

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
- **Rule:** If the patch modifies any file outside `--allowed-files`, or modifies existing test patterns (`tests/**`, `test_*.py`, `*_test.*`, `*.spec.*`, `__tests__/`, `*Tests.*`) or build/lint/CI configurations (`pyproject.toml`, `package.json`, `conftest.py`, `Makefile`, `tsconfig.json`, `ruff.toml`, etc.) without explicit Tier 2 authorization (`--allow-build-files` paired with `--allowed-files`), the patch is **immediately rejected** (whitelisting `.agent_harness/`).
- **Deterministic Hook Enforcement:** Implement Gate 1 using *deterministic fail-closed lifecycle hooks* — pre-tool interception to inspect writes before execution, post-tool validation to verify diffs, and stage/subagent exit gates to block completion on violation — running shell, HTTP, MCP, or prompt evaluators (see Anthropic's [hooks reference guide](https://code.claude.com/docs/en/hooks) for general best practices). **Governance hooks must fail closed** so crashes, timeouts, or parse errors block the action rather than silently permitting out-of-scope edits.
- **Scope Boundary:** Gate 1 enforces deterministic path and boundary integrity only; semantic inspection for trivial stubs, constant return literals, or bypassed production logic is performed by the Adversarial Reviewer Agent in **Gate 4**.

#### Gate 2: External Test Runner Isolation & Checksum Integrity
- In containers, test directories are mounted as **read-only volumes** (`:ro`).
- In bare-metal environments, SHA256 checksums of test files are captured before execution and verified post-execution via `decision_engine.py test-integrity`.
- Raw execution transcripts (stdout/stderr, executed test counts, and failure traces) are captured alongside exit codes to support Gate 4 review and human calibration spot-checks (aligned with [OpenAI Evals](https://developers.openai.com/api/docs/guides/evals) trace capture).

#### Gate 3: Static Analysis & Suppression Detection
Automated linters (Ruff, ESLint, Semgrep, mypy/tsc), custom linters, and structural tests run over the diff:
- **Strict Rule:** The patch is rejected if it introduces any inline suppression comments (`# noqa`, `# type: ignore`, `/* eslint-disable */`, `@ts-expect-error`, `#pragma warning disable`).
- **Mechanical Constraints (OpenAI Harness Engineering):** Following OpenAI's [*Harness Engineering*](https://openai.com/index/harness-engineering/) (Feb 2026), encode architectural invariants as deterministic custom linters, structural tests, and CI sensors whose failure diagnostics return **actionable `stderr` messages** (naming the violated rule, exact file/symbol, and required remediation) so agents can self-correct mechanically without guesswork.
- **Fail-Closed Lifecycle Binding:** Execute Gate 3 checks inside deterministic fail-closed lifecycle hooks (post-tool validation and stage/subagent exit gates that block on error, crash, or timeout — see Anthropic's [hooks reference guide](https://code.claude.com/docs/en/hooks) for general best practices) so broken analyzers cannot degrade into false passes.

#### Gate 4: Adversarial Reviewer Agent (Opera Framework, [arXiv:2609.33987](https://arxiv.org/abs/2609.33987))
An independent Reviewer Agent is initialized with a completely blank context window:
- **Generator-Evaluator Separation:** Directly implements the generator-evaluator split documented in Anthropic's [*Harness Design for Long-Running Apps*](https://www.anthropic.com/engineering/harness-design-long-running-apps) and serves as the **model-based grader** in the three-grader architecture (periodically calibrated via human spot-checks), preventing self-evaluation bias from the Implementer.
- Receives strictly: (1) Verified issue report, (2) Git unified diff, (3) Static analysis report, and (4) Raw Gate 2 execution transcript.
- Audits raw unified diffs semantically for logic regressions, trivial stubs, hardcoded constants, bypassed production logic, test tampering, and unhandled edge cases.
- Enforces anti-verbosity guidelines: does not penalize concise solutions in favor of bloated scaffolding (targeted safeguard to counter verbosity bias).

---

## 3. Human-in-the-Loop (HITL) Architecture & Decision Trees

An autonomous agent must never possess unilateral authority to perform destructive, irreversible, or policy-violating operations. The system enforces formal Human-in-the-Loop (HITL) approval gates based on operation reversibility.

### 3.1 Taxonomy of Action Reversibility

| Category | Definition & Scope | Approval Policy | Examples |
| :--- | :--- | :--- | :--- |
| **Tier 1: Autonomous (Reversible)** | Actions with zero blast radius outside the local agent workspace; trivial rollback via Git. | **Full Autonomy.** Execute without human interruption. | Reading files, searching symbol indices, creating local worktrees, running non-destructive tests, generating local commits on integration branch `workflow/candidate-fixes`. |
| **Tier 2: Conditional Gate (Medium Risk)** | Actions consuming significant compute, installing dependencies, or altering shared build configs. | **Automated Validation or Non-Blocking Notification.** | Installing dependencies from official registries (`npm install`, `pip install`), modifying shared project configurations. |
| **Tier 3: Mandatory Escalation (Irreversible / High Risk)** | Actions with external side effects, destructive filesystem operations, or baseline shift. | **Hard Pause & Human Approval Required.** | Pushing to remote branches, merging into `main`, deleting files outside worktree (`rm -rf`), mutating production databases, transmitting credentials. |

#### Harness Permission & Sandbox Policy Mapping

The **Harness-Agnostic Runtime Permission & Sandbox Policy Mapping** below translates each reversibility tier into portable runtime controls (for general permission and sandboxing best practices, see Anthropic's [permissions guidance](https://code.claude.com/docs/en/permissions) and [OpenAI Sandbox Agents](https://developers.openai.com/api/docs/guides/sandbox-agents)):

| Reversibility Tier | Runtime Permission Policy | Sandbox Isolation Level |
| :--- | :--- | :--- |
| **Tier 1: Autonomous (Reversible)** | **Read-only exploration mode** for Auditors and Reviewers (zero write tools); **scoped worktree-write mode** for Verifiers and Implementers constrained to assigned targets inside `.worktrees/`; or **classifier/policy-guarded mode** backed by explicit allow rules for read, search, test, and local-worktree operations. | Local OS-level process sandbox restricted to read-only access (Auditors/Reviewers) or scoped writes inside `.worktrees/` with outbound network egress disabled (Verifiers/Implementers). Treated strictly as an honest-mistake guard. |
| **Tier 2: Conditional Gate (Medium Risk)** | **Classifier/policy-guarded mode** paired with **interactive human-approval** rules on package installs and shared build/config mutations (requiring static validation and explicit Tier 2 authorization via `--allow-build-files` + `--allowed-files`). In headless CI, enforce **explicit deny / fail-closed** defaults so unapproved mutations are blocked automatically. | Scoped worktree-write sandbox with tightly allowlisted outbound network egress enabled only when official package-registry access is explicitly authorized; prefer fine-grained, rule-scoped approval gates over coarse blanket policies. |
| **Tier 3: Mandatory Escalation (Irreversible / High Risk)** | **Explicit deny rules** or hard **interactive human-approval** gates blocking remote pushes, merges into `main`, destructive deletes outside `.worktrees/`, database mutations, and credential access. Unrestricted / approval-bypassing policies are **forbidden on host workstations** and permitted only inside ephemeral, hardened external boundaries. | **Hardened external container/microVM boundary** (e.g., ephemeral Docker/Podman container or Firecracker microVM) with no host-workspace mount or privileged credentials. Host-level unrestricted execution with approvals disabled is strictly prohibited. |

*Note:* Permission precedence must always evaluate **explicit deny > interactive human-approval > allow**. Unattended execution with approvals disabled must only ever occur inside an isolated, hardened external container or microVM boundary — never directly on a host workstation.

### 3.2 The State-Managed Pause-and-Resume Protocol

When an agent tool invocation crosses into Tier 3 (Irreversible), the system freezes execution gracefully without losing conversational or reasoning state:
1. **Tool-Level Interception:** Every restricted tool call is intercepted by deterministic fail-closed pre-tool interception hooks (blocking on error, crash, or timeout), explicit deny or interactive human-approval permission rules (including classifier/policy-guarded escalations), and runtime sandbox-boundary enforcement gates.
2. **State Serialization (Checkpointing):** Complete workflow snapshot (memory, AST map, step index) is serialized to `.workflow_state.json`.
3. **Context Delivery Payload:** A structured modal (`ask_question`) is presented to the user.
4. **Resumption:**
   - **Approved:** Orchestrator injects the user's decision and resumes execution.
   - **Rejected:** The tool call is aborted, finding is tagged `REJECTED_BY_USER`, and the agent re-plans or halts.
