# Automated Review & Commit Safeguards Protocol

## 1. Automated 4-Gate Defense Architecture
All code modifications pass through four automated, sequential gates before entering the commit queue. No manual or human review gates exist.

### Gate 1: Diff AST & Path Boundary Validation
- Programmatic analyzer scans modified file paths.
- **Strict Boundary Rule:** Rejects any patch modifying test directories (`tests/**`, `*_test.py`, `*.spec.ts`) or build configurations (`package.json`, `pyproject.toml`, `Makefile`, `conftest.py`) during a bug-fix task without explicit authorization.
- Verifies production functions are not replaced with trivial stubs, constant returns, or bypassed logic.

### Gate 2: External Test Runner Isolation (Read-Only Mount & Test Adaptation)
- **Codebases with Existing Tests:** Test runner executes in an isolated container where test directories are mounted as **read-only volumes** (`:ro`). Agents possess zero write permissions to test files.
  - Fail-to-Pass (F2P) == 100% pass.
  - Pass-to-Pass (P2P) == 100% pass across pre-existing suites.
- **Codebases with ZERO Tests:** The isolated container executes the Verifier's synthesized standalone reproduction script (`reproduce_issue.<ext>`) and the synthesized baseline smoke/compilation check. Both must succeed with exit code `0`.

### Gate 3: Automated Static Analysis & Suppression Detection
- Linters (Ruff, ESLint, Semgrep, typecheckers) execute automatically over the diff if present; if no linters exist, native compiler/syntax validation is enforced.
- **Zero-Tolerance Invariant:** Introductions of inline suppressions (`# noqa`, `@ts-ignore`, `# type: ignore`, `/* eslint-disable */`) cause immediate rejection.

### Gate 4: Adversarial Reviewer Agent (Clean Context Window)
- Independent Reviewer evaluates diff, finding spec, and test logs inside a completely blank context window.
- In **Commit / Diff Review Mode**, the Reviewer specifically audits the changes against base commits, verifying that no regressions or incomplete logic were introduced.
- Audits for logic regressions, hardcoded constants, edge cases, and security vulnerabilities.

## 2. Implementer Review Resolution Protocol
When the Reviewer requests changes, the Implementer autonomously:
1. Fixes the issue in its worktree, re-runs F2P and P2P test suites, and updates the patch; OR
2. Demonstrates invalidity with a deterministic test trace proving why the code is correct.
The resolution loop executes autonomously between agents without human review.

## 3. Automated Rebase Merge Queue & Commit Integration
- Approved patches enter the serialized single-lane rebase merge queue.
- Rebased onto the latest target branch commit (`git rebase main` or target feature branch).
- Full regression suite / synthesized smoke suite re-executed on the rebased tree.
- Upon pass, fast-forward merged and committed automatically with structured metadata. No human sign-off required.
- In **Commit Review Mode**, the Orchestrator can generate targeted fixup/amend commits or squashed review patches as configured by the user.
- Worktrees and temporary feature branches pruned cleanly.
