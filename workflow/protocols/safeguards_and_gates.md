# Automated Review & Commit Safeguards Protocol

## 1. Automated 4-Gate Defense Architecture
All code modifications pass through four automated, sequential gates before entering the integration queue. Manual human code-review bottlenecks are replaced by rigorous adversarial multi-agent inspection and deterministic verification.

### Gate 1: Diff AST & Path Boundary Validation
- Programmatic analyzer scans modified file paths and AST deltas before test execution.
- **Strict Boundary Rule:** Rejects any patch modifying existing test directories (`tests/**`, `*_test.py`, `*.spec.ts`) or build configurations (`package.json`, `pyproject.toml`, `Makefile`, `conftest.py`) during a bug-fix task without explicit task authorization.
- **Zero-Test Codebase Whitelist:** New files created strictly within the reserved harness directory `.agent_harness/**` are explicitly permitted to enable autonomous Fail-to-Pass verification on repositories lacking test suites.
- **AST Literal Check:** Verifies that production functions are not replaced with trivial stubs, constant returns, or bypassed logic.

### Gate 2: External Test Runner Isolation (Dual-Environment Execution)
To guarantee harness-agnostic execution across both containerized and bare-metal host environments:
1. **Containerized Environments (Docker / Podman):**
   - Repository test directories are mounted into the test runner container as **read-only volumes** (`:ro`), physically preventing test tampering.
2. **Bare-Metal / Native Host Environments (Local CLI / Antigravity CLI):**
   - **Pre-Test Checksum Snapshot:** The runtime queries tracked test files via `git ls-files -- "*test*" "*spec*"` and calculates SHA256 checksums for each tracked test file, explicitly ignoring test runner cache directories (`__pycache__`, `.pytest_cache`, `.coverage*`, `node_modules/.cache`, `TestResults`).
   - **Post-Test Integrity Verification:** Following execution, the runtime re-verifies that tracked test file checksums match the baseline snapshot with 100% byte fidelity. Any modified tracked test file outside `.agent_harness/**` results in immediate patch rejection (`TEST_INTEGRITY_TAMPERED`).
3. **Dual-Suite Verification Criteria:**
   - **Fail-to-Pass (F2P):** 100% pass (`exit 0`) on the target reproduction test or synthesized `.agent_harness/` script.
   - **Delta Pass-to-Pass (P2P):** Evaluates existing regression suites using delta regression gating to eliminate false positives from pre-existing flaky tests:
     $$\text{Regression Detected} \iff \text{Status}(T, \text{Patch}) == \text{FAIL} \land \text{Status}(T, \text{Baseline}) == \text{PASS}$$
   - **Zero-Test Codebases:** The synthesized reproduction script and baseline smoke/compilation check must both succeed with exit code `0`.

### Gate 3: Automated Static Analysis & Suppression Detection
- Linters (Ruff, ESLint, Semgrep, language-specific typecheckers) execute automatically over modified files; if no linters are configured, native compiler/syntax validation (`ast.parse`, `tsc --noEmit`, `dotnet build`) is enforced.
- **Zero-Tolerance Suppression Invariant:** If the diff introduces any inline linter or type suppression annotations (e.g., `# noqa`, `# type: ignore`, `// @ts-ignore`, `/* eslint-disable */`), the patch is **automatically rejected**. Fixes must resolve root causes.

### Gate 4: Adversarial Reviewer Agent (Clean Context Window)
- An independent Reviewer Agent is instantiated with a **completely blank context window**, containing strictly:
  1. The verified finding description and acceptance criteria.
  2. The unified git diff (`git diff`).
  3. Static analysis reports and test execution logs.
  *(Zero access to the Implementer's conversational history, eliminating confirmation bias).*
- In **Commit / Diff Review Mode**, the Reviewer specifically audits the changes against base commits, verifying that no regressions, broken caller contracts, or incomplete logic were introduced.
- Concludes with an unambiguous machine-readable verdict adhering to the `ReviewerReport` JSON Schema: `APPROVED` or `CHANGES_REQUESTED`.

---

## 2. Implementer Review Resolution Protocol & Loop Ceiling
When the Reviewer issues a `CHANGES_REQUESTED` verdict:
1. The Implementer receives the structured line-level findings and autonomously resolves each finding by either:
   - **Verify and Fix:** Modifying the code in the worktree, re-verifying locally against F2P and P2P tests, and submitting an updated patch back through Gates 1–4.
   - **Demonstrate Invalidity:** Providing a deterministic technical counter-proof (reproducible test trace or formal call-stack) proving that the Reviewer's concern does not apply.
2. **Loop Ceiling ($R_{\text{max}} = 2$ Rounds):**
   To prevent Infinite Agentic Loops (IALs) and supervisor-evaluator debate churn, the review-resolution cycle is strictly bounded to a maximum of **2 rounds**:
   - If after 2 resolution cycles the Reviewer maintains a `CHANGES_REQUESTED` verdict:
     - **Technical Dispute:** The candidate patch is marked `FAILED_REVIEW`, the worktree branch is discarded, and the finding is documented as unresolvable.
     - **Subjective Tradeoff:** If the dispute stems from ambiguous design preferences, the Orchestrator serializes state and escalates to the user via `ask_question`.

---

## 3. Automated Rebase Merge Queue & Two-Stage Integration

### 3.1 Automated Rebase Conflict & Rollback Protocol
Approved candidate patches enter the serialized single-lane rebase merge queue:
1. The feature worktree branch is rebased onto the tip of the integration branch (`git rebase <TargetBranch>`).
2. **Automated Conflict Handling & Rescheduling Ceiling:**
   If a merge conflict occurs ($LASTEXITCODE \ne 0$), the runtime executes an immediate clean abort:
   ```powershell
   # Automated Rebase Conflict Handler
   $rebaseOutput = git rebase $TargetBranch 2>&1
   if ($LASTEXITCODE -ne 0) {
       git rebase --abort
       Write-Warning "Rebase conflict detected on work unit $UnitId. Rebase aborted."
       # Rescheduling ceiling: Allow at most 1 re-alignment attempt (R_rebase_max = 1)
       if ($RealignAttempts -lt 1) {
           # Reschedule work unit for Implementer re-alignment on updated target branch
       } else {
           # Mark FAILED_REBASE_CONFLICT and escalate to human review modal
       }
   }
   ```
3. Full regression suite / synthesized smoke check is re-executed on the rebased tree.

### 3.2 Two-Stage Integration Boundary (Tier 1 vs. Tier 3)
To guarantee strict compliance with Action Reversibility invariants:
1. **Tier 1 (Autonomous Local Integration):**  
   Upon passing rebase regression checks, the Orchestrator fast-forwards and commits the patch autonomously onto an isolated local integration branch (`workflow/candidate-fixes` or designated feature branch). No human sign-off is required for local integration branch commits.
2. **Tier 3 (Default-Branch / Remote Escalation Gate):**  
   Fast-forward merging the integration branch into `main` (or default branch) and pushing to a remote origin repository are **Tier 3 actions**. The Orchestrator serializes state, pauses, and prompts the user via a structured modal displaying the cumulative patch diff, resolved finding IDs, and verification test proofs. Unilateral merging into `main` without human approval is permitted only if the user explicitly launched the workflow with the `--autonomous-main-merge` execution flag.

### 3.3 Windows-Safe Worktree Pruning
To prevent Windows file-handle locking collisions from LSPs and file watchers on Windows 11:
```powershell
# Safe Worktree Pruning Handler
git worktree remove --force $WorktreePath 2>$null
if (Test-Path $WorktreePath) {
    Start-Sleep -Milliseconds 500
    Remove-Item -Recurse -Force $WorktreePath -ErrorAction SilentlyContinue
    git worktree prune
}
```
