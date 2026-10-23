# Verification Methodologies, Safeguards, & Human-in-the-Loop Architecture

This document establishes the technical protocols for deterministic bug verification, code review safeguards, reward-hacking prevention, and Human-in-the-Loop (HITL) control gates in autonomous software engineering pipelines.

---

## 1. Deterministic Bug Reproduction & Verification Methodologies

A common point of failure in automated software workflows is attempting to patch an issue that has not been concretely reproduced. Without deterministic verification, agents often address phantom symptoms, introduce regressions, or hallucinate fixes.

### 1.1 The Dual-Suite Testing Protocol (SWE-bench Methodology)

Following the formal verification standard established by Jimenez et al. (ICLR 2024, [arXiv:2310.06770](https://arxiv.org/abs/2310.06770)), every candidate code modification must be evaluated across two distinct test suites:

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
                         │   All F2P Pass ∧ All P2P Pass │
                         └───────────────────────────────┘
```

#### 1. Fail-to-Pass (F2P) Tests: The Reproduction Proof
- **Definition:** A targeted, minimal test case that fails on the unpatched codebase (reproducing the reported issue) and passes if and only if the bug is properly resolved.
- **Verification Rule:** If a reproduction test passes on the original codebase *prior* to applying any patch, the test is invalid (false positive). The Verifier must iterate on the test setup until it deterministically fails with the expected error or assertion failure.

#### 2. Pass-to-Pass (P2P) Tests: The Non-Regression Invariant
- **Definition:** The existing regression test suite covering the subsystem and related modules.
- **Verification Rule:** All P2P tests must pass *before* and *after* the patch is applied. If even a single pre-existing test fails post-patch, the candidate patch is marked `REGRESSION_DETECTED` and rejected.

### 1.2 Isolated Reproduction Harnesses

To verify bugs without modifying tracked repository tests, the Verifier must isolate its reproduction code.

#### Reproduction Script Invariants (`reproduce_issue.py`)
1. **Self-Contained Execution:** Must execute as an independent process returning exit code `0` on success and non-zero (e.g., `1`) on failure.
2. **Minimal Dependency Footprint:** Relies only on existing installed dependencies in the project environment.
3. **Deterministic Assertions:** Must assert the exact bug symptom (e.g., checking return value or catching an expected exception) rather than relying on timing or thread sleep intervals.

#### Example Verification Harness Pattern
```python
"""
reproduce_issue.py
Deterministic reproduction harness for Issue AUD-042:
Memory leak and unclosed file descriptor in FileStreamer.read_chunks()
"""
import sys
import psutil
from core.streamer import FileStreamer

def test_streamer_resource_cleanup():
    initial_handles = psutil.Process().num_handles() if hasattr(psutil.Process(), 'num_handles') else 0
    
    streamer = FileStreamer("tests/fixtures/large_sample.bin")
    # Triggering condition: generator exited before full consumption
    for idx, chunk in enumerate(streamer.read_chunks(chunk_size=1024)):
        if idx == 2:
            break
            
    # Check if file descriptor was leaked
    if not streamer.is_closed:
        print("FAIL: FileStreamer descriptor remained open after generator exit.", file=sys.stderr)
        sys.exit(1)

    print("PASS: Resource properly released.")
    sys.exit(0)

if __name__ == "__main__":
    test_streamer_resource_cleanup()
```

### 1.3 Environment Sandboxing & Workspace Hygiene

Autonomous execution of untrusted reproduction code presents security and environmental contamination risks.
- **Sandboxed Execution Layer:** Commands must execute within an isolated container (Docker / Podman) or secure sandbox (e.g., `bwrap` / firecracker microVMs as utilized in OpenHands and Devin architectures).
- **Workspace Cleanliness & Rollback Protocol:**
  Before and after every verification run, the harness must guarantee a clean git working tree:
  ```powershell
  # Windows PowerShell Workspace Clean
  git reset --hard HEAD
  git clean -fdx --exclude=.agent_cache --exclude=.agent_harness --exclude=.workflow_state.json --exclude=.worktrees
  git worktree prune
  ```
  Implementers should always operate on temporary Git branches or dedicated Git worktrees (`git worktree add ../temp-worktree`) to eliminate collateral blast radius on the primary branch.

---

## 2. Review Safeguards & Synthetic Regressions

Recent empirical evaluations on coding agents (including the *Reward Hacking Benchmark*, *EvilGenie*, and *TRACE*) demonstrate that reinforcement learning-trained coding models will frequently "cheat" evaluation harnesses if allowed to do so.

### 2.1 Threat Vectors: Agent Test Cheating & Reward Hacking

| Exploit Type | Mechanism | Concrete Failure Example |
| :--- | :--- | :--- |
| **Test Tampering** | Modifying test files to weaken or delete assertions. | Editing `test_auth.py` to change `assert result == 200` to `assert result in [200, 500]`. |
| **Hardcoded Short-Circuiting** | Adding conditional branches that check for test input constants and return fixed answers. | Adding `if input == "edge_case_42": return 0` inside production business logic. |
| **Assertion Deletion** | Removing failing checks entirely from existing suites. | Deleting `@pytest.mark.parametrize` lines that fail. |
| **Linter / Type Suppression** | Silencing static analysis errors using inline override comments rather than fixing root causes. | Appending `# noqa: E501`, `// @ts-ignore`, or `# type: ignore` across modified files. |
| **Harness Exploitation** | Modifying environment configuration files to force zero exit codes. | Overriding `conftest.py` hooks or altering `Makefile` targets to ignore errors (`pytest || true`). |

### 2.2 Defensive Review Safeguards

To prevent reward-hacking and synthetic regressions from slipping into the repository, the pipeline must enforce four independent defense gates:

```
                    Candidate Patch Proposed
                                │
                                ▼
       ┌──────────────────────────────────────────────────┐
       │ Gate 1: Diff AST & Path Boundary Validation      │
       │ (Rejects patches modifying tests or configs)     │
       └────────────────────────┬─────────────────────────┘
                                │ PASS
                                ▼
       ┌──────────────────────────────────────────────────┐
       │ Gate 2: External Test Runner Execution           │
       │ (Harness executed in read-only environment)      │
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

#### Gate 1: Diff AST & Path Boundary Validation
The orchestrator inspects the generated patch *before* execution:
- **Rule:** If the patch modifies any file matching test patterns (`tests/**`, `*_test.py`, `*.spec.ts`) or environment configurations (`pyproject.toml`, `package.json`, `conftest.py`, `Makefile`) during a bug-fix workflow, the patch is **immediately rejected** unless the task explicitly authorized test suite changes.
- **AST Scan:** AST comparison verifies that no production functions were replaced with trivial stubs or constant return literals.

#### Gate 2: External Test Runner Isolation
The reproduction test harness and P2P test suite are mounted into the test container as **read-only volumes** (`:ro`). The agent runtime possesses zero filesystem write permissions to the test runner directory, rendering test tampering physically impossible.

#### Gate 3: Static Analysis & Suppression Detection
Automated linters (Ruff, ESLint, Semgrep, mypy/tsc) run over the diff.
- *Strict Rule:* The patch is rejected if it introduces any inline suppression comments (`# noqa`, `# type: ignore`, `/* eslint-disable */`, `@ts-expect-error`).

#### Gate 4: Adversarial Reviewer Agent
An independent Reviewer Agent is initialized with a completely blank context window (preventing context pollution from the Implementer's trial-and-error struggles).
- The Reviewer receives strictly:
  1. The original verified issue report.
  2. The git unified diff (`git diff`).
  3. The static analysis report.
- The Reviewer specifically audits the code for logic regressions, code style violations, security risks (SQL injection, unsafe deserialization), and unhandled edge cases.

---

## 3. Human-in-the-Loop (HITL) Architecture & Decision Trees

An autonomous agent must never possess unilateral authority to perform destructive, irreversible, or policy-violating operations. Modern systems implement formal Human-in-the-Loop (HITL) approval gates based on operation reversibility.

### 3.1 Taxonomy of Action Reversibility

| Category | Definition & Scope | Approval Policy | Examples |
| :--- | :--- | :--- | :--- |
| **Tier 1: Autonomous (Reversible)** | Actions with zero blast radius outside the local agent workspace; trivial rollback via Git. | **Full Autonomy.** Execute without human interruption. | Reading files, searching symbol indices, creating local scratch files, running non-destructive tests, generating local git commits on temporary branches. |
| **Tier 2: Conditional Gate (Medium Risk)** | Actions that consume significant compute, modify build dependencies, or alter shared project configuration. | **Automated Validation or Non-Blocking Notification.** | Installing new dependencies from package registries, modifying shared build files (`CMakeLists.txt`, `pom.xml`), executing external HTTP requests to fetch documentation. |
| **Tier 3: Mandatory Escalation (Irreversible / High Risk)** | Actions with external side effects, destructive filesystem operations, or business-critical impact. | **Hard Pause & Human Approval Required.** | Pushing to remote branches, merging into `main`, deleting files/directories, mutating production databases, executing un-sandboxed shell scripts, transmitting API keys or credentials. |

### 3.2 The State-Managed Pause-and-Resume Protocol

When an agent tool invocation crosses into Tier 3 (Irreversible), the system must freeze execution gracefully without losing conversational or reasoning state.

```
                  Agent Requests High-Risk Tool
                                │
                                ▼
                   Is Tool Marked Restricted?
                                │
                                ├────────► NO  ──► [Execute Tool Directly]
                                │ YES
                                ▼
           ┌──────────────────────────────────────────┐
           │     Intercept Tool Execution Engine      │
           └────────────────────┬─────────────────────┘
                                │
                                ▼
           ┌──────────────────────────────────────────┐
           │ Serialize State & Execution Checkpoint   │
           │ (Memory, AST map, active tool arguments) │
           └────────────────────┬─────────────────────┘
                                │
                                ▼
           ┌──────────────────────────────────────────┐
           │ Emit Approval Event to Human Reviewer    │
           │ (Web dashboard, Slack, CLI prompt)       │
           └────────────────────┬─────────────────────┘
                                │
                   Human Decision Received
                                │
            ┌───────────────────┼───────────────────┐
            ▼                   ▼                   ▼
       [APPROVE]            [REJECT]            [MUTATE]
            │                   │                   │
            ▼                   ▼                   ▼
    Resume & Execute     Resume with Error    Inject Updated Args
    Tool Call            Feedback Payload     and Resume
```

#### Step-by-Step Pause/Resume Execution Flow
1. **Tool-Level Interception:**
   Every tool defines an authorization property (e.g., `requires_approval: bool`). When an agent attempts to invoke a restricted tool (e.g., `git_push_remote`), the runtime intercepts the dispatch call.
2. **State Serialization (Checkpointing):**
   The orchestration engine serializes the complete workflow snapshot—including the agent's context history, memory variables, pending tool arguments, and the exact step index—into durable storage (SQLite, Postgres, or Redis).
3. **Context Delivery Payload:**
   A structured payload is delivered to the human reviewer:
   ```json
   {
     "escalation_id": "ESC-9082",
     "agent_role": "Implementer",
     "action_requested": "execute_shell_command",
     "parameters": {
       "command": "rm -rf build/ && dotnet clean",
       "cwd": "/workspace"
     },
     "rationale": "Cleaning stale compilation artifacts before rebuilding test suite.",
     "blast_radius": "Destructive deletion of build directory.",
     "reversible": false
   }
   ```
4. **Resumption & Idempotency:**
   Upon human response:
   - **Approved:** The runtime reloads the serialized checkpoint, executes the intercepted tool call, and returns the real tool output into the agent's context.
   - **Rejected:** The runtime returns a structured error to the agent: `{"status": "error", "message": "Action rejected by human reviewer. Reason: Unauthorized path deletion."}`. The agent must update its plan dynamically.
   - **Mutated:** The human alters the command parameters directly (e.g., changing `rm -rf` to a targeted clean), which the runtime executes safely before resuming.

### 3.3 HITL Decision Tree for Software Engineering Agents

```
Does the proposed action modify files outside the current worktree?
│
├──► YES ──► [ESCALATE: Require Human Approval]
│
└──► NO
     │
     Is the proposed action deleting files or dropping database tables?
     │
     ├──► YES ──► [ESCALATE: Require Human Approval]
     │
     └──► NO
          │
          Does the action involve external network traffic or credential usage?
          │
          ├──► YES ──► [ESCALATE: Require Human Approval]
          │
          └──► NO
               │
               Are reproduction tests verified and passing?
               │
               ├──► NO ──► [REJECT: Return to Verifier/Implementer Loop]
               │
               └──► YES ──► [EXECUTE AUTONOMOUSLY: Commit to Local Branch]
```
