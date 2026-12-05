# Verification Methodologies, Safeguards, & Human-in-the-Loop Architecture

This document establishes the technical protocols for deterministic bug verification, code review safeguards, reward-hacking prevention, and Human-in-the-Loop (HITL) control gates in autonomous software engineering pipelines, grounded in empirical research (*SWE-bench-Live*, *ReVeal*, *LLMs Gaming Verifiers: RLVR can Lead to Reward Hacking* [arXiv:2604.15149], and SWE-bench Verified).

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
- **Definition:** A targeted, minimal test case that fails on the unpatched codebase (reproducing the reported issue) and passes if and only if the bug is properly resolved.
- **Verification Rule:** If a reproduction test passes on the original codebase *prior* to applying any patch, the test is invalid (false positive). The Verifier must iterate on the test setup until it deterministically fails with the expected error or assertion failure.

#### 2. Pass-to-Pass (P2P) Tests: Delta Regression Gating
- **Definition:** The existing regression test suite covering the subsystem and related modules.
- **Delta Regression Invariant:** In legacy codebases containing pre-existing broken tests:
  $$\text{Pass}_{\text{regression}} \iff \mathcal{F}_{\text{post-patch}} \setminus \mathcal{F}_{\text{baseline}} = \emptyset$$
  The patch is accepted if and only if it introduces zero *new* test failures, preventing pre-existing suite failures from blocking valid fixes.

### 1.2 Isolated Reproduction Harnesses & Mutation Sensitivity

To verify bugs without modifying tracked repository tests, the Verifier isolates its reproduction code inside `.agent_harness/reproduce_<finding_id>.<ext>`.

#### Reproduction Script Invariants
1. **Self-Contained Execution:** Must execute as an independent process returning exit code `0` on success and non-zero (e.g., `1`) on failure.
2. **Minimal Dependency Footprint:** Relies only on existing installed dependencies in the project environment.
3. **Behavioral Assertions:** Must assert external contracts (return values, HTTP status, thrown exceptions) rather than private helper function names.
4. **Micro-Mutation Sensitivity Check (MutGen Invariant):**
   To ensure the synthesized test is non-vacuous and sensitive to the bug, the harness temporarily mutates the target symbol's return statement. The test must fail (`exit 1`) on the mutant; if it passes (`exit 0`), it is rejected as vacuous (`INVALID_REPRODUCTION_HARNESS`).

### 1.3 Environment Sandboxing & Workspace Hygiene

Autonomous execution of untrusted reproduction code presents security and environmental contamination risks.
- **Sandboxed Execution Layer:** Commands execute within an isolated container (Docker / Podman) or secure sandbox (e.g., `bwrap` / firecracker microVMs).
- **Workspace Cleanliness & Rollback Protocol:**
  Before and after every verification run, the harness guarantees a clean git working tree:
  ```powershell
  # Windows PowerShell Workspace Clean
  git reset --hard HEAD
  git clean -fdx --exclude=.agent_harness --exclude=.workflow_state.json --exclude=.worktrees
  git worktree prune
  ```
  Implementers operate exclusively inside isolated Git worktrees (`git worktree add ../temp-worktree`).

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
- **Scope Boundary:** Gate 1 enforces deterministic path and boundary integrity only; semantic inspection for trivial stubs, constant return literals, or bypassed production logic is performed by the Adversarial Reviewer Agent in **Gate 4**.

#### Gate 2: External Test Runner Isolation & Checksum Integrity
- In containers, test directories are mounted as **read-only volumes** (`:ro`).
- In bare-metal environments, SHA256 checksums of test files are captured before execution and verified post-execution via `decision_engine.py test-integrity`.

#### Gate 3: Static Analysis & Suppression Detection
Automated linters (Ruff, ESLint, Semgrep, mypy/tsc) run over the diff.
- *Strict Rule:* The patch is rejected if it introduces any inline suppression comments (`# noqa`, `# type: ignore`, `/* eslint-disable */`, `@ts-expect-error`, `#pragma warning disable`).

#### Gate 4: Adversarial Reviewer Agent (Opera Framework, [arXiv:2609.33987](https://arxiv.org/abs/2609.33987))
An independent Reviewer Agent is initialized with a completely blank context window:
- Receives strictly: (1) Verified issue report, (2) Git unified diff, (3) Static analysis report.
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

### 3.2 The State-Managed Pause-and-Resume Protocol

When an agent tool invocation crosses into Tier 3 (Irreversible), the system freezes execution gracefully without losing conversational or reasoning state:
1. **Tool-Level Interception:** Every restricted tool call is intercepted by the runtime.
2. **State Serialization (Checkpointing):** Complete workflow snapshot (memory, AST map, step index) is serialized to `.workflow_state.json`.
3. **Context Delivery Payload:** A structured modal (`ask_question`) is presented to the user.
4. **Resumption:**
   - **Approved:** Orchestrator injects the user's decision and resumes execution.
   - **Rejected:** The tool call is aborted, finding is tagged `REJECTED_BY_USER`, and the agent re-plans or halts.
