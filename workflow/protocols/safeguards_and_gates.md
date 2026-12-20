# Automated Review & Commit Safeguards Protocol

## 1. Automated 4-Gate Defense Architecture
All code modifications pass through four automated, sequential gates before entering the integration queue. Manual human code-review bottlenecks are replaced by rigorous adversarial multi-agent inspection and deterministic verification.

### Gate 1: Diff Path & Boundary Validation
- Programmatic analyzer (`<PLUGIN_ROOT>/scripts/decision_engine.py check-boundary`) parses unified git diffs (including standard `a/`/`b/` headers, `--no-prefix` diffs, renames, binary diffs, and mode-only changes) to validate modified file paths before test execution.
- **Strict Boundary Rule & Authorized Tier 2 Edits:** Enforces `--allowed-files <files...>` blast-radius containment and rejects any patch modifying existing test directories/files (`tests/**`, `test_*.py`, `*_test.*`, `*.spec.*`, `__tests__/`, `*Tests.*`) or build/lint/CI configurations (`package.json`, `pyproject.toml`, `Makefile`, `conftest.py`, `tsconfig.json`, `ruff.toml`, `.eslintrc*`, `.github/workflows/*`, `Dockerfile*`) during a bug-fix task. When a Tier 2 task explicitly authorizes modifying specific build or configuration files, callers pass `--allow-build-files` together with `--allowed-files <files...>` so only those explicitly authorized build paths are permitted while unauthorized build edits remain rejected.
- **Zero-Test Codebase Whitelist:** New files created strictly within the reserved harness directory `.agent_harness/**` (normalized against path traversal) are explicitly permitted to enable autonomous Fail-to-Pass verification on repositories lacking test suites.
- **Scope Boundary (Semantic Stub Detection Belongs to Gate 4):** Gate 1 enforces deterministic path and boundary integrity only; semantic inspection for trivial stubs, hardcoded constant returns, or bypassed production logic is performed by the Adversarial Reviewer Agent in **Gate 4**.

### Gate 2: External Test Runner Isolation (Dual-Environment Execution)
To guarantee harness-agnostic execution across both containerized and bare-metal host environments:
1. **Containerized Environments (Docker / Podman):**
   - Repository test directories are mounted into the test runner container as **read-only volumes** (`:ro`), physically preventing test tampering.
2. **Bare-Metal / Native Host Environments (Local CLI / Antigravity CLI):**
   - **Pre-Test Checksum Snapshot (Worktree-Targeted):** The runtime invokes `<PLUGIN_ROOT>/scripts/decision_engine.py test-integrity --repo-dir <worktree_path>` (targeting the isolated worktree, e.g., `.worktrees/feature-<unit_id>`, via `git -C <repo_dir>`). It queries test files with UTF-8-safe, case-insensitive matching (`git -C <repo_dir> -c core.quotepath=false ls-files -z --cached --others --exclude-standard -- ":(icase)*test*" ":(icase)*spec*"`) and calculates SHA256 checksums while filtering cache/build directories by exact path segment (`__pycache__`, `.pytest_cache`, `node_modules`, `bin`, `obj`, `TestResults`).
   - **Post-Test Integrity Verification (Fail-Closed):** Following execution, the runtime invokes `<PLUGIN_ROOT>/scripts/decision_engine.py test-integrity --repo-dir <worktree_path> --baseline <baseline.json>` to confirm tracked and untracked test file checksums match the baseline snapshot with 100% byte fidelity. Note that SHA256 verifies file byte contents, not filesystem `mtime` timestamps. Any modified test file outside `.agent_harness/**`, invalid baseline payload, or `git` error fails closed (`exit 2`) and immediately rejects the patch (`TEST_INTEGRITY_TAMPERED` / `ERROR`).
3. **Sandbox Isolation Boundary (Threat Model):**
   - OS-level process sandboxing (e.g., macOS Seatbelt or Linux/WSL2 `bubblewrap`) isolates **shell/terminal execution and child processes only**—built-in file tools, web tools, lifecycle hooks, local MCP servers, and LSP servers run outside that base boundary. Native Windows and WSL1 are unsupported (WSL2 required), and missing dependencies (e.g., `bubblewrap`/`socat`) or unsupported platforms trigger an unsandboxed fallback warning by default unless hard-fail behavior is enabled. It acts as an *honest-mistake guard only* and is **not** a complete security boundary against malicious or untrusted repositories; executing untrusted code or external PRs requires hardened container/microVM isolation with `:ro` test mounts.
4. **Raw Execution Transcript Capture:**
   - Capture raw execution transcripts (`stdout`/`stderr`, executed test counts, and failure traces) alongside exit codes so Gate 4 reviewers and human spot-checks can verify tests actually executed the intended code path rather than trusting exit code `0` alone.
5. **120-Second Process-Tree Timeout Guard (Windows & POSIX):**
   - Every Gate 2 Fail-to-Pass (F2P) reproduction command and Pass-to-Pass (P2P) regression suite executes under an explicit **120-second timeout guard** (`<PLUGIN_ROOT>/scripts/decision_engine.py run-test-cmd --cmd "<cmd>" --repo-dir <worktree_path> --timeout 120` or `delta-test-gate --cmd "<cmd>" --repo-dir <worktree_path> --timeout 120`).
   - On timeout, the engine forcefully terminates the entire child process tree (`taskkill /F /T /PID <pid>` + `kill()` fallback on Windows; `os.killpg(pgid, SIGKILL)` on POSIX) to prevent hung grandchildren from holding pipes or `.worktrees/` file locks, and fails closed with `status: "TEST_TIMEOUT_EXCEEDED"` (`exit 2`).
6. **Dual-Suite Verification Criteria & Automated Delta Regression Gating:**
   - **Fail-to-Pass (F2P):** 100% pass (`exit 0`) on the target reproduction test or synthesized `.agent_harness/` script executed under the 120s timeout guard (`run-test-cmd --timeout 120`).
   - **Delta Pass-to-Pass (P2P):** Evaluates existing regression suites via `<PLUGIN_ROOT>/scripts/decision_engine.py delta-test-gate` (supporting `auto`, `pytest`, `unittest`, `jest`, `vitest`, `dotnet`, `cargo`, and `go`) to eliminate false positives from pre-existing failing or flaky tests in legacy codebases:
     - **Baseline Recording (Pre-Patch):** Record pre-existing failures atomically before patching:
       ```bash
       python <PLUGIN_ROOT>/scripts/decision_engine.py delta-test-gate \
           --record-baseline .agent_harness/baseline_failures.json \
           --cmd "<test_suite_cmd>" --repo-dir . --timeout 120 --test-framework auto
       ```
     - **Post-Patch Delta Evaluation:** Compute $\Delta \mathcal{F}_{\text{regressions}} = \mathcal{F}_{\text{post-patch}} \setminus \mathcal{F}_{\text{baseline}}$ either from a saved log (`--baseline-failures .agent_harness/baseline_failures.json --current-test-log .agent_harness/post_patch_test_run.log --test-framework <fw>`) or in one atomic live call (`--baseline-failures .agent_harness/baseline_failures.json --cmd "<test_suite_cmd>" --repo-dir <worktree_path> --timeout 120`):
       $$\text{Regression Detected} \iff \Delta \mathcal{F}_{\text{regressions}} = \mathcal{F}_{\text{post-patch}} \setminus \mathcal{F}_{\text{baseline}} \neq \emptyset$$
     - **Fail-Closed Verdicts & Exit Codes:**
       - `STATUS_DELTA_REGRESSION_PASS` (`exit 0`): $\Delta \mathcal{F}_{\text{regressions}} = \emptyset$ and tests executed cleanly without harness crashes or timeout.
       - `NEW_REGRESSIONS_DETECTED` (`exit 1`): $\Delta \mathcal{F}_{\text{regressions}} \neq \emptyset$ (lists exact regressed test IDs).
       - `TEST_HARNESS_ERROR` / `TEST_TIMEOUT_EXCEEDED` / `ERROR` (`exit 2`): Fail-closed rejection on timeout, build/compilation/collection crash, corrupt/missing baseline, or non-zero test exit code with `0` parsed failures (never vacuously passes a broken build).
   - **Zero-Test Codebases:** The synthesized reproduction script and baseline smoke/compilation check must both succeed with exit code `0` within the 120-second timeout guard.

### Gate 3: Automated Static Analysis & Suppression Detection
- Linters (Ruff, ESLint, Semgrep, language-specific typecheckers) execute automatically over modified files; if no linters are configured, native compiler/syntax validation (`ast.parse`, `tsc --noEmit`, `dotnet build`) is enforced.
- **Zero-Tolerance Suppression Invariant:** If the diff introduces any inline linter or type suppression annotations (e.g., `# noqa`, `# type: ignore`, `// @ts-ignore`, `/* eslint-disable */`), the patch is **automatically rejected**. Fixes must resolve root causes.

### Gate 4: Adversarial Reviewer Agent (Clean Context Window)
- An independent Reviewer Agent is instantiated with a **completely blank context window**, containing strictly:
  1. The verified finding description and acceptance criteria.
  2. The raw unified git diff (`git diff`) — never comment-stripped, so inline suppressions and docstrings remain fully visible.
  3. Static analysis reports and test execution logs.
  *(Zero access to the Implementer's conversational history, eliminating confirmation bias).*
- Audits semantically for logic regressions, trivial stubs, hardcoded constant returns, bypassed production logic, test tampering, and broken caller contracts.
- In **Commit / Diff Review Mode**, the Reviewer specifically audits the changes against base commits, verifying that no regressions, broken caller contracts, or incomplete logic were introduced.
- Concludes with an unambiguous machine-readable verdict adhering to the `ReviewerReport` JSON Schema: `APPROVED` or `CHANGES_REQUESTED`.

---

## 2. Implementer Review Resolution Protocol & Loop Ceiling
When the Reviewer issues a `CHANGES_REQUESTED` verdict:
1. The Implementer receives the structured line-level findings and autonomously resolves each finding by either:
   - **Verify and Fix:** Modifying the code in the worktree, re-verifying locally against F2P and P2P tests, and submitting an updated patch back through Gates 1–4.
   - **Demonstrate Invalidity:** Providing an empirical technical counter-proof that actually executes and passes the Reviewer's stated edge-case test case or reproduction hypothesis (with raw command output), not merely arguing in prose.
2. **Loop Ceiling ($R_{\text{max}} = 2$ Rounds):**
   To prevent Infinite Agentic Loops (IALs) and supervisor-evaluator debate churn, the review-resolution cycle is strictly bounded to a maximum of **2 rounds**:
   - If after 2 resolution cycles the Reviewer maintains a `CHANGES_REQUESTED` verdict:
     - **Technical Dispute:** The candidate patch is marked `FAILED_REVIEW`, the worktree branch is discarded, and the finding is documented as unresolvable.
     - **Subjective Tradeoff:** If the dispute stems from ambiguous design preferences, the Orchestrator serializes state and escalates to the user via `ask_question`.

---

## 3. Automated Rebase Merge Queue & Two-Stage Integration

### 3.1 Automated Rebase Conflict & Rollback Protocol
Approved candidate patches enter the serialized single-lane rebase merge queue:
1. The feature worktree branch (`workflow/feature/<unit_id>`, branched from `workflow/candidate-fixes`) is rebased onto the tip of the integration branch (`git rebase <TargetBranch>`, typically `workflow/candidate-fixes`).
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
           # Mark CONFLICT_ABORT and escalate to human review modal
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
To prevent Windows file-handle locking collisions from LSPs and file watchers on Windows 11 while guaranteeing strict Tier 3 filesystem containment, targeted removal MUST verify that the canonical path is both (a) a registered **non-primary** worktree in `git worktree list --porcelain` and (b) strictly contained inside `<repo_root>/.worktrees/` before any removal or fallback deletion (exiting non-zero on validation failure and never falling through to a root reset):
```powershell
# Safe Worktree Pruning Handler (validates registered non-primary worktree + .worktrees/ containment)
$RepoRoot = [System.IO.Path]::GetFullPath((git rev-parse --show-toplevel).Trim())
$WorktreesRoot = [System.IO.Path]::GetFullPath((Join-Path $RepoRoot ".worktrees"))
$ResolvedTarget = [System.IO.Path]::GetFullPath($WorktreePath)
$Prefix = $WorktreesRoot.TrimEnd('\', '/') + [System.IO.Path]::DirectorySeparatorChar

$RegisteredNonPrimary = git worktree list --porcelain |
    Where-Object { $_ -like "worktree *" } |
    ForEach-Object { [System.IO.Path]::GetFullPath($_.Substring(9).Trim()) } |
    Select-Object -Skip 1

if (-not $ResolvedTarget.StartsWith($Prefix, [System.StringComparison]::OrdinalIgnoreCase) -or
    -not ($RegisteredNonPrimary -contains $ResolvedTarget)) {
    Write-Error "Refusing to remove unvalidated path outside <repo_root>/.worktrees/: $WorktreePath"
    exit 1
}

git worktree remove --force $ResolvedTarget 2>$null
if (Test-Path $ResolvedTarget) {
    Start-Sleep -Milliseconds 500
    Remove-Item -Recurse -Force $ResolvedTarget -ErrorAction SilentlyContinue
    git worktree prune
}
```
Only workflow-namespaced branches (`workflow/verify/*` and `workflow/feature/*`) may be pruned alongside validated worktrees; unrelated user worktrees and branches are never touched.
