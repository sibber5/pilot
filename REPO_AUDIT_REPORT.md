# Repository & Plugin Audit Report (`verify-and-fix`)

- **Initial Audit Date:** 2026-12-04 (Baseline: `main` @ `89dedca`; `119` tracked files; `git count-objects -vH`: `78.70 MiB` across `789` loose objects)
- **Remediation & Re-Verification Date:** 2026-12-05 (Current state: `main` @ `0db33a7` + post-CI remediation pass; all 28 multi-platform AST indexer binaries committed and verified)
- **Plugin Version:** `1.0.0`
- **Audit Scope:** End-to-end static code inspection, binary header/Mach-O/Roslyn metadata verification, programmatic schema/link/CLI-flag auditing, and live empirical verification across all plugin manifests (`.antigravity-plugin/`, `.claude-plugin/`, `.codex-plugin/`, `.cursor-plugin/`, `plugin.json`, `package.json`), all agent trees (`agents/`, `.opencode/agents/`, `.claude-plugin/agents/`, `.codex-plugin/agents/`, `.cursor-plugin/agents/`, `workflow/roles/`), skills, protocols, `decision_engine.py`, workspace scripts, all 8 AST indexers, build scripts, GitHub Actions CI workflow, automated test suite (`tests/`), and documentation.

---

## 1. Executive Summary

The initial audit (`89dedca`) identified **60 concrete defects**—comprising **7 Critical**, **16 High**, **23 Medium**, and **14 Low** findings—alongside **6 unimplemented roadmap proposals** documented in [`ARCHITECTURAL_RECOMMENDATIONS.md`](ARCHITECTURAL_RECOMMENDATIONS.md).

Following remediation (`0db33a7` CI binary PR merge, post-audit parity fixes, and roadmap implementations), **58 of 60 defects** and **5 of 6 roadmap proposals** are verified **Fixed** (63/66 total). The remaining **2 Partially Fixed defects** reflect intentional architectural tradeoffs: **`[HIGH-01]`** (shared `.jar`/`.cjs`/`.py` deduplicated to `bin/common/`, `package.json` `"files"` configured and `__pycache__`/`*.pyc` excluded; native binaries intentionally remain bundled in-repo rather than fetched from GitHub Releases so all 5 AI harnesses download them directly with the plugin) and **`[MED-02]`** (per-harness read-only enforcement posture accurately documented across `AGENTS.md`, `rules/AGENTS.md`, and `workflow/roles/auditor.md`, with direct write tools disabled on OpenCode/Claude/Codex while Antigravity/Cursor retain combined write+shell access strictly for `ast-query` under prompt-level enforcement). The **1 remaining roadmap item** (`[ROAD-06]`) remains intentionally **Won't Fix** as recommended.

| Category | Total | Fixed | Partially Fixed (Intentional Design) | Deferred / Won't Fix |
|---|---:|---:|---:|---:|
| **Critical (`[CRIT-01]`–`[CRIT-07]`)** | 7 | 7 | 0 | 0 |
| **High (`[HIGH-01]`–`[HIGH-16]`)** | 16 | 15 | 1 (`[HIGH-01]`) | 0 |
| **Medium (`[MED-01]`–`[MED-23]`)** | 23 | 22 | 1 (`[MED-02]`) | 0 |
| **Low (`[LOW-01]`–`[LOW-14]`)** | 14 | 14 | 0 | 0 |
| **Subtotal — Audit Defects** | **60** | **58** | **2** | **0** |
| **Roadmap Proposals (`[ROAD-01]`–`[ROAD-06]`)** | **6** | **5** (`[ROAD-01]`–`[ROAD-05]`) | **0** | **1** (`[ROAD-06]`) |
| **Grand Total** | **66** | **63** | **2** | **1** |

### Key Remediation Highlights

1. **Workspace Cleanup & Rollback Safety (`[CRIT-04]`, `[CRIT-06]`, `[CRIT-07]`, `[HIGH-13]`, `[MED-10]`, `[MED-18]`):** Rewrote [`clean-workspace.ps1`](skills/verify-and-fix/scripts/clean-workspace.ps1), [`clean-workspace.sh`](skills/verify-and-fix/scripts/clean-workspace.sh), [`setup-workspace.ps1`](skills/verify-and-fix/scripts/setup-workspace.ps1), and [`setup-workspace.sh`](skills/verify-and-fix/scripts/setup-workspace.sh) to anchor to `git rev-parse --show-toplevel`, fail closed on unvalidated `-WorktreePath`, keep default no-arg cleanup strictly scoped to registered non-primary `.worktrees/*` and `workflow/verify/*` + `workflow/feature/*` branches (preserving `.env`, `node_modules/`, `.venv/`, and `-AllowDirty` edits), gate root reset behind explicit `-ResetRoot`/`--reset-root` (`git clean -fd`, no `-x`), and add `--exclude=.worktrees && git worktree prune` to [`.opencode/agents/verifier.md`](.opencode/agents/verifier.md#L36).
2. **Bundled-in-Plugin Distribution Across All 5 AI Harnesses (`[CRIT-01]`, `[CRIT-02]`, `[CRIT-03]`, `[HIGH-01]`, `[HIGH-12]`):** Because Antigravity, Claude Code, Codex CLI, Cursor, and OpenCode install plugins directly from the repository/package directory (not from GitHub Releases), removed the GitHub Releases downloader from [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py), added explicit `"exports"` and `"files"` bundling to [`package.json`](package.json#L8-L21) (verified via `npm pack --dry-run`), deduplicated `.jar`/`.cjs`/`.py` artifacts into `skills/verify-and-fix/bin/common/`, established `<PLUGIN_ROOT>` resolution across all operational files and [`.opencode/plugins/pilot.js`](.opencode/plugins/pilot.js), set `100755` executable mode on `.sh` scripts and Unix binaries, and added [`.github/workflows/build-indexers.yml`](.github/workflows/build-indexers.yml) (using current Actions majors `checkout@v7`, `setup-go@v7`, `setup-dotnet@v6`, `setup-python@v7`, `setup-java@v6`, `setup-node@v7`, `upload-artifact@v7`, `download-artifact@v8`, `macos-15`, `ilammy/msvc-dev-cmd@v1`, JDK 25 + Kotlin `2.5.0` `-jvm-target 17`) to compile all 6 native platforms + common artifacts, verify PE/ELF/Mach-O headers, and open a PR committing all 28 binaries into `skills/verify-and-fix/bin/`. Locally-built binaries under `skills/verify-and-fix/bin/` have been staged for removal so the CI PR populates them cleanly.
3. **Orchestrator Lifecycle, Commit/Diff Mode, & Safeguard Gates (`[HIGH-04]`, `[HIGH-06]`–`[HIGH-11]`, `[HIGH-14]`–`[HIGH-16]`, `[MED-13]`, `[MED-21]`):** Hardened Gate 1 (`.agent_harness/` whitelist + traversal protection + `--no-prefix`/renames/binary/mode-only/quoted diffs + `--allow-build-files`), Gate 2 (`--repo-dir`, `:(icase)*test*` / `:(icase)*spec*`, `core.quotepath=false`, `-z`, untracked files, fail-closed `exit 2`), and Gate 3 (hunk-state tracking + 22 suppression patterns); implemented Commit / Diff Review Mode (`--commit-range` / `--files` + Personalized PageRank `active_seed_files`); wired Stage 3, Gates 1–4, and `execution_receipt` (`[ROAD-02]`) into all Sub-Orchestrator specs; fixed direct `@orchestrator` setup/cleanup and `$iteration_start_head..workflow/candidate-fixes`; and stopped tombstoning `BLOCKED` findings.
4. **Cross-Harness Schema & Native Agent Parity (`[HIGH-05]`, `[MED-15]`, `[MED-22]`, `[ROAD-03]`):** Reconciled all 8 JSON schemas across all agent trees, fixed 1-Auditor `RawAuditReport` promotion, created native per-harness agent definitions under `.claude-plugin/agents/`, `.codex-plugin/agents/`, and `.cursor-plugin/agents/` with native read-only enforcement, closed OpenCode tool-denial and plugin hook ordering gaps, and added the Reviewer anti-verbosity rubric while retaining raw diffs in Gate 4.
5. **Indexer Fidelity, Encoding, & `decision_engine.py` Reliability (`[CRIT-05]`, `[HIGH-03]`, `[MED-05]`, `[MED-06]`, `[MED-08]`, `[MED-09]`, `[MED-11]`, `[MED-12]`, `[MED-14]`, `[MED-16]`–`[MED-20]`, `[MED-23]`, `[LOW-08]`):** Fixed Go `--dir .`, Windows UTF-8 subprocess decoding and JVM UTF-8 stdout, atomic AST cache writes and cache-poisoning prevention, monorepo `packages/` indexing across all 8 indexers, all language parser fidelity/BOM/control-char bugs, and CLI error/null-input handling.
6. **Automated Zero-Dependency Test Suite (`[HIGH-02]`):** Added `tests/` covering `decision_engine.py`, all 8 language indexers (golden fixtures + monorepo `packages/`), cross-tree schema/link/manifest parity, PowerShell & Bash workspace scripts (`52` Python `unittest` tests), and OpenCode plugin loading (`7` `node --test` tests).

### Verified Baselines & Automated Checks

- `python -m unittest discover -s tests -v`: **114/114 passed** (including all 8 golden indexer tests, binary header/mode parity, orchestrator receipt/iteration-head parity, `[ROAD-04]` memory tiering/compaction/`--ast-kind` tests, `[ROAD-05]` `delta-test-gate`/120s timeout tests, and post-review regression checks).
- `node --test tests/opencode_plugin.test.mjs`: **7/7 passed**.
- `npm pack --dry-run`: Confirmed explicit `"files"` packs all 28 `skills/verify-and-fix/bin/` artifacts cleanly while omitting `tests/`, `indexers/`, `docs/`, and `skills/**/__pycache__/**`.
- [`.github/workflows/build-indexers.yml`](.github/workflows/build-indexers.yml), [`indexers/build-indexers.sh`](indexers/build-indexers.sh), and [`indexers/build-indexers.ps1`](indexers/build-indexers.ps1): Verified LF line endings, `bash -n`, and PowerShell AST parser syntax (`ALL OK`).

---

## 2. Audit Findings & Remediation Verification

All 60 defects (`[CRIT-01]`–`[CRIT-07]`, `[HIGH-01]`–`[HIGH-16]`, `[MED-01]`–`[MED-23]`, `[LOW-01]`–`[LOW-14]`) and 6 roadmap proposals (`[ROAD-01]`–`[ROAD-06]`) are documented below with their original issue summary, current status, and direct verification evidence.

### 2.1 Critical Findings

#### `[CRIT-01]` Missing C/C++ and Rust AST Indexer Binaries on Linux and macOS
- **Status:** `Fixed`
- **Original Issue:** `ast-indexer-cpp` and `ast-indexer-rust` were shipped only for Windows (`windows-amd64`, `windows-arm64`), causing Linux and macOS runs to log a warning and return `[]`.
- **Resolution & Evidence:** Removed the GitHub Releases downloader from [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py), created [`.github/workflows/build-indexers.yml`](.github/workflows/build-indexers.yml) to natively compile all 6 platforms plus `bin/common/`, and merged commit `0db33a7` shipping all 28 verified binaries (`linux-amd64` `ELF:0x003E`, `linux-arm64` `ELF:0x00B7`, `darwin-amd64` `MACHO64:0x01000007`, `darwin-arm64` `MACHO64:0x0100000C`, `windows-amd64` `PE:0x8664`, `windows-arm64` `PE:0xAA64`, plus `bin/common/`, all Unix binaries `100755`). Cache poisoning on missing binaries is prevented in [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L2409-L2456).

#### `[CRIT-02]` `windows-arm64` Ships x86_64 PE Binaries for C/C++ and Rust (Cargo `--target` Omitted)
- **Status:** `Fixed`
- **Original Issue:** Both `windows-arm64` Cargo binaries were x86_64 (`PE:0x8664`) copies identical to `windows-amd64` because `build-indexers.ps1` and `build-indexers.sh` invoked `cargo build --release` without `--target`.
- **Resolution & Evidence:** [`indexers/build-indexers.ps1`](indexers/build-indexers.ps1#L43-L50), [L127-L143](indexers/build-indexers.ps1#L127-L143), [L172](indexers/build-indexers.ps1#L172), [L184](indexers/build-indexers.ps1#L184) and [`indexers/build-indexers.sh`](indexers/build-indexers.sh#L68-L111), [L146-L151](indexers/build-indexers.sh#L146-L151), [L162](indexers/build-indexers.sh#L162), [L167](indexers/build-indexers.sh#L167) pass explicit `--target` triples and fail fast when the target toolchain is absent. Commit `0db33a7` shipped genuine `PE:0xAA64` binaries for all 4 `windows-arm64/*.exe` indexers, locked in [`tests/test_schema_and_link_parity.py`](tests/test_schema_and_link_parity.py#L256-L267).

#### `[CRIT-03]` All Linux & macOS Native Binaries and `.sh` Scripts Committed as Non-Executable (`100644`)
- **Status:** `Fixed`
- **Resolution & Evidence:** Set Git executable mode `100755` on [`indexers/build-indexers.sh`](indexers/build-indexers.sh), [`skills/verify-and-fix/scripts/setup-workspace.sh`](skills/verify-and-fix/scripts/setup-workspace.sh), [`skills/verify-and-fix/scripts/clean-workspace.sh`](skills/verify-and-fix/scripts/clean-workspace.sh), and all Linux/macOS native binaries; enforced `git update-index --chmod=+x` in [`.github/workflows/build-indexers.yml`](.github/workflows/build-indexers.yml#L247-L249); added defensive `_ensure_executable_posix()` in [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L396-L408) invoked at [L1711](skills/verify-and-fix/scripts/decision_engine.py#L1711); and guarded by `test_git_executable_mode_100755_on_sh_and_unix_native_binaries`.

#### `[CRIT-04]` Destructive Scope Bugs in `clean-workspace.ps1` and `clean-workspace.sh`
- **Status:** `Fixed`
- **Resolution & Evidence:** Rewrote [`clean-workspace.ps1`](skills/verify-and-fix/scripts/clean-workspace.ps1#L181-L306) and [`clean-workspace.sh`](skills/verify-and-fix/scripts/clean-workspace.sh#L199-L310) to scope bulk pruning strictly to registered non-primary worktrees under `<repo_root>/.worktrees/`, delete only `workflow/verify/*` and `workflow/feature/*` branches, and exit `1` on missing `-WorktreePath` without falling through to root reset. Updated all `git worktree add` templates across `SKILL.md` and orchestrator/sub-orchestrator specs. Verified by PowerShell and Bash tests in [`tests/test_workspace_scripts.py`](tests/test_workspace_scripts.py).

#### `[CRIT-05]` `ast-indexer-go --dir .` Always Returns 0 Symbols (Breaks Full Codebase Mode for Go)
- **Status:** `Fixed`
- **Resolution & Evidence:** Guarded root directory traversal (`if filepath.Clean(path) == cleanRoot { return nil }`) in [`indexers/go/indexer.go`](indexers/go/indexer.go#L56-L64) prior to dot-prefix skipping. Empirically verified `ast-indexer-go.exe --dir .` returns symbols (and covered by `test_go_indexer_golden`).

#### `[CRIT-06]` Normal No-Arg `clean-workspace.*` Invocation at Step 7.4 Destroys Gitignored User Files & `-AllowDirty` Work
- **Status:** `Fixed`
- **Resolution & Evidence:** Default no-arg execution in [`clean-workspace.ps1`](skills/verify-and-fix/scripts/clean-workspace.ps1#L243-L257) and [`clean-workspace.sh`](skills/verify-and-fix/scripts/clean-workspace.sh#L258-L264) prunes `.worktrees/*` and `workflow/*` branches only without touching the root repo; root reset is gated behind explicit `-ResetRoot` / `--reset-root` using `git clean -fd` (omitting `-x` so `.env`, `node_modules/`, and `.venv/` are preserved). Verified by `test_no_arg_clean_preserves_env_and_allow_dirty_while_pruning_workflow_worktrees` (PowerShell & Bash).

#### `[CRIT-07]` Unvalidated `-WorktreePath` Arbitrary Directory Deletion in `clean-workspace.ps1` and `clean-workspace.sh`
- **Status:** `Fixed`
- **Resolution & Evidence:** [`clean-workspace.ps1`](skills/verify-and-fix/scripts/clean-workspace.ps1#L190-L239) and [`clean-workspace.sh`](skills/verify-and-fix/scripts/clean-workspace.sh#L199-L255) canonicalize the supplied path, require strict containment inside `<repo_root>/.worktrees/` AND membership in registered non-primary Git worktrees, and exit `1` without touching disk on failure. Verified by `test_targeted_clean_rejects_src_dot_and_nonexistent` (PowerShell & Bash).

---

### 2.2 High-Priority Findings

#### `[HIGH-01]` 200.54 MiB Working-Tree Binary Footprint & 6× Duplication of Platform-Independent Artifacts
- **Status:** `Partially Fixed (Bundled-in-Plugin Architecture Retained by Design)`
- **Resolution & Evidence:** Deduplicated all 4 platform-independent artifacts (`.jar`, `.cjs`, `.py`) into `skills/verify-and-fix/bin/common/` (resolved first in [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L1711-L1743)), reducing binary footprint to `168.07 MiB`, and configured explicit `"exports"` and `"files"` (including `!skills/**/__pycache__/**` and `!skills/**/*.pyc` exclusions) in [`package.json`](package.json#L8-L24) so OpenCode/npm packages bundle `skills/verify-and-fix/bin/` cleanly while excluding `tests/`, `indexers/`, `docs/`, and Python bytecode caches (verified by `npm pack --dry-run` and `test_all_harness_manifests_bundle_skills_and_bin`). Native binaries remain intentionally committed inside `skills/verify-and-fix/bin/<platform>/` via [`.github/workflows/build-indexers.yml`](.github/workflows/build-indexers.yml) rather than fetched from GitHub Releases, because Antigravity, Claude Code, Codex CLI, Cursor, and OpenCode install plugins directly from the repository/package tree.

#### `[HIGH-02]` Zero Automated Tests for the Plugin & Tooling
- **Status:** `Fixed`
- **Resolution & Evidence:** Added a zero-dependency automated test suite under `tests/`: [`test_decision_engine.py`](tests/test_decision_engine.py), [`test_indexers_golden.py`](tests/test_indexers_golden.py) (with 8-language + monorepo fixtures), [`test_schema_and_link_parity.py`](tests/test_schema_and_link_parity.py), [`test_workspace_scripts.py`](tests/test_workspace_scripts.py), and [`opencode_plugin.test.mjs`](tests/opencode_plugin.test.mjs) (`52` Python tests + `7` Node tests).

#### `[HIGH-03]` Windows `cp1252` `UnicodeDecodeError` in `decision_engine.py` Drops Entire Language Symbol Graph
- **Status:** `Fixed`
- **Resolution & Evidence:** Added `encoding="utf-8", errors="replace"` to every `subprocess.run(..., text=True)` call in [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L982-L989), [L1587-L1594](skills/verify-and-fix/scripts/decision_engine.py#L1587-L1594), [L1755-L1762](skills/verify-and-fix/scripts/decision_engine.py#L1755-L1762), [L2091-L2116](skills/verify-and-fix/scripts/decision_engine.py#L2091-L2116). Verified under `PYTHONUTF8=0` by `TestEncodingHandling`.

#### `[HIGH-04]` Gate 1 (`check_diff_boundary`) and Gate 3 (`check_inline_suppressions`) Integrity Bypasses
- **Status:** `Fixed`
- **Resolution & Evidence:** Hardened [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L201-L393), [L1101-L1373](skills/verify-and-fix/scripts/decision_engine.py#L1101-L1373) with hunk-state tracking, `diff --git` (`--no-prefix`, renames, binary, mode-only, C-quoted paths), complete test and build/lint/CI config patterns (avoiding `contest.py` false positives), and all 22 Gate 3 suppression patterns. Verified by `TestGate1CheckDiffBoundary` and `TestGate3InlineSuppressions`.

#### `[HIGH-05]` Cross-Tree JSON Schema Drift & `RawAuditReport` Contract Mismatch
- **Status:** `Fixed`
- **Resolution & Evidence:** Reconciled all 8 JSON schemas recursively across all agent trees (verified by `test_recursive_json_schema_parity_across_all_agent_trees`). Updated 1-Auditor promotion in [`SKILL.md`](skills/verify-and-fix/SKILL.md#L120), [`agents/orchestrator.agent.md`](agents/orchestrator.agent.md#L98), and [`.opencode/agents/orchestrator.md`](.opencode/agents/orchestrator.md#L91) to emit canonical `"auditors_reporting": 1` and `"findings"`.

#### `[HIGH-06]` Gate 1 `.agent_harness/` Whitelist Is Completely Broken by `.lstrip("./")`
- **Status:** `Fixed`
- **Resolution & Evidence:** Replaced `.lstrip("./")` with `_normalize_rel_path()` (`posixpath.normpath` + regex `^(?:\./)+` stripping) and `_is_traversal_or_absolute()` in [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L36-L63), [L1177-L1188](skills/verify-and-fix/scripts/decision_engine.py#L1177-L1188). Verified by `test_agent_harness_whitelist_and_dot_slash_normalization` and `test_path_traversal_and_absolute_paths_rejected`.

#### `[HIGH-07]` Sub-Orchestrator Role Bypasses Automated Gates 1–3 and Stage 3 (`tc`/Planner) Across All 3 Agent Trees
- **Status:** `Fixed`
- **Resolution & Evidence:** Wired Stage 3 (`tc`/Planner, `partition-units`), automated Gates 1–3, Gate 4 CDATA Reviewer templates, and `execution_receipt` across [`agents/sub-orchestrator.agent.md`](agents/sub-orchestrator.agent.md#L45-L122), [`.opencode/agents/sub-orchestrator.md`](.opencode/agents/sub-orchestrator.md#L34-L107), [`workflow/roles/sub_orchestrator.md`](workflow/roles/sub_orchestrator.md#L33-L84), and the Claude/Codex/Cursor sub-orchestrator specs.

#### `[HIGH-08]` Gate 2 (`get_test_file_checksums`) Misses CamelCase Tests, Drops `"bin/"`/`"obj/"` Substrings, and Lacks UTF-8 Decoding
- **Status:** `Fixed`
- **Resolution & Evidence:** Updated [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L950-L1016) to use `git -C <repo_dir> -c core.quotepath=false ls-files -z --cached --others --exclude-standard -- :(icase)*test* :(icase)*spec*`, exact path-segment exclusion (`set(norm_path.split("/")) & EXCLUDED_TEST_DIRS`), and UTF-8 decoding. Verified by `test_camelcase_cabin_non_ascii_and_untracked_files`.

#### `[HIGH-09]` Orchestrator Runbooks Omit `--allowed-files` in Gate 1 and Run Gate 2 `test-integrity` Against Root Instead of the Worktree
- **Status:** `Fixed`
- **Resolution & Evidence:** Added `--repo-dir` / `--cwd` to `test-integrity` ([`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L2589)) and updated Gate 1–2 commands across [`SKILL.md`](skills/verify-and-fix/SKILL.md#L176-L181), [`agents/orchestrator.agent.md`](agents/orchestrator.agent.md#L211-L215), and [`.opencode/agents/orchestrator.md`](.opencode/agents/orchestrator.md#L201-L206). Verified by `test_repo_dir_targeting_worktree`.

#### `[HIGH-10]` Integration Branch Lifecycle, Uninitialized `$iteration_start_head`, & Multi-Iteration `HEAD` Drift
- **Status:** `Fixed`
- **Resolution & Evidence:** Persisted `iteration_start_head` in [`setup-workspace.ps1`](skills/verify-and-fix/scripts/setup-workspace.ps1#L81) and [`setup-workspace.sh`](skills/verify-and-fix/scripts/setup-workspace.sh#L113), updated all Verifier/Implementer worktree commands to branch from `workflow/candidate-fixes`, and updated Step 8 across [`SKILL.md`](skills/verify-and-fix/SKILL.md#L232-L249), [`agents/orchestrator.agent.md`](agents/orchestrator.agent.md#L272-L286), [`.opencode/agents/orchestrator.md`](.opencode/agents/orchestrator.md#L259-L268), and Claude/Codex/Cursor orchestrator specs to diff `$iteration_start_head..workflow/candidate-fixes` and advance `iteration_start_head`/`active_git_head` before each subsequent round (locked in `test_orchestrator_step7_receipts_and_step8_iteration_head_parity`).

#### `[HIGH-11]` Gate 2 (`test-integrity`) Fails Open with Exit Code `0` on `git ls-files` Errors & Misses Untracked Test Files
- **Status:** `Fixed`
- **Resolution & Evidence:** [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L978), [L994-L998](skills/verify-and-fix/scripts/decision_engine.py#L994-L998), [L1019](skills/verify-and-fix/scripts/decision_engine.py#L1019), [L2803-L2806](skills/verify-and-fix/scripts/decision_engine.py#L2803-L2806) now fails closed (`sys.exit(2)`) on `git ls-files` errors and invalid baselines, checks `if baseline_data is not None:`, and includes `--others --exclude-standard`. Verified by `test_non_git_dir_empty_dict_and_list_baseline_fail_closed`.

#### `[HIGH-12]` Hardcoded CWD-Relative Plugin Script Paths Break Every External Repository Installation
- **Status:** `Fixed`
- **Resolution & Evidence:** Replaced all CWD-relative `skills/verify-and-fix/scripts/` CLI calls with `<PLUGIN_ROOT>` across all operational files (verified by `test_zero_hardcoded_cwd_relative_script_cli_calls_in_operational_files`), added `<PLUGIN_ROOT>` resolution to [`SKILL.md`](skills/verify-and-fix/SKILL.md#L48-L62), and updated [`.opencode/plugins/pilot.js`](.opencode/plugins/pilot.js#L15-L63) to inject `pluginRootDir` and `skillPluginRoot` into `OPENCODE_TOOL_MAPPING` and loaded skill content.

#### `[HIGH-13]` Destructive Verifier Rollback Command in `.opencode/agents/verifier.md` Omits `--exclude=.worktrees` and `git worktree prune`
- **Status:** `Fixed`
- **Resolution & Evidence:** Updated [`.opencode/agents/verifier.md`](.opencode/agents/verifier.md#L36) to execute `git reset --hard HEAD && git clean -fdx --exclude=.agent_harness --exclude=.workflow_state.json --exclude=.worktrees && git worktree prune`.

#### `[HIGH-14]` Direct `@orchestrator` Invocation Bypasses Workspace Setup & Worktree Cleanup Entirely
- **Status:** `Fixed`
- **Resolution & Evidence:** Added idempotent `setup-workspace.*` in Step 1 and safe no-arg `clean-workspace.*` in Step 7 to [`agents/orchestrator.agent.md`](agents/orchestrator.agent.md#L54-L58), [L265-L268](agents/orchestrator.agent.md#L265-L268) and [`.opencode/agents/orchestrator.md`](.opencode/agents/orchestrator.md#L50-L53), [L254-L256](.opencode/agents/orchestrator.md#L254-L256).

#### `[HIGH-15]` `partition_work_units` Path-Normalization, Partial/Empty Write-Lock Bypass, & Null-Field/Non-List Crashes
- **Status:** `Fixed`
- **Resolution & Evidence:** Updated [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L587-L690) to normalize `target_files`, always union `target_symbols` into `exclusive_write`, validate `isinstance(work_units, list)` and dict items, and guard all nullable fields. Verified by `TestPartitionWorkUnits`.

#### `[HIGH-16]` Commit / Diff Review Mode (`COMMIT_RANGE`) Is Unimplemented in `decision_engine.py` and Fails at Step 1 Across All Orchestrator Runbooks
- **Status:** `Fixed`
- **Resolution & Evidence:** Added `--commit-range` and `--files` with `_resolve_commit_range_files()` and `active_seed_files` Personalized PageRank boosting in [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L1996-L2211), [L2611-L2612](skills/verify-and-fix/scripts/decision_engine.py#L2611-L2612), and documented Commit / Diff Review Mode in Step 1 of [`SKILL.md`](skills/verify-and-fix/SKILL.md#L94-L97), [`agents/orchestrator.agent.md`](agents/orchestrator.agent.md#L66-L69), and [`.opencode/agents/orchestrator.md`](.opencode/agents/orchestrator.md#L65-L69). Verified by `test_ast_index_commit_range_and_files_and_cache_decoupling`.

---

### 2.3 Medium-Priority Findings

#### `[MED-01]` Hardcoded Machine-Specific Absolute Paths in 11 Markdown Files (171 Occurrences)
- **Status:** `Fixed`
- **Resolution & Evidence:** Replaced all 171 hardcoded `file:///C:/Users/...` paths with repo-relative paths. Verified `0` occurrences across all tracked Markdown files via `test_zero_windows_user_absolute_paths_in_tracked_markdown`.

#### `[MED-02]` Soft Prompt-Level Read-Only Boundary on Auditor Agent (Both Antigravity and OpenCode)
- **Status:** `Partially Fixed (Per-Harness Posture Documented; Runtime Shell Retained for ast-query)`
- **Resolution & Evidence:** Documented the exact per-harness enforcement posture in [`AGENTS.md`](AGENTS.md#L43), [`rules/AGENTS.md`](rules/AGENTS.md#L43), and [`workflow/roles/auditor.md`](workflow/roles/auditor.md#L12): direct write/edit tools are disabled on harnesses supporting independent shell/write toggles (OpenCode `edit/patch/write: false`, Claude Code `disallowedTools: [Write, Edit]`, Codex `sandbox: read-only`), while harnesses coupling shell and write permissions (Antigravity `enable_write_tools: true`, Cursor `readonly: false`) retain combined tool access strictly for `ast-query` under prompt-level read-only enforcement.

#### `[MED-03]` C# Indexer Runtime Coupling (`SelfContained=false` + `.NET 10`) vs. Zero-Dependency Claims
- **Status:** `Fixed (Documentation Updated; `SelfContained=false` Retained per Recommendation)`
- **Resolution & Evidence:** Documented the `.NET 10` runtime requirement accurately in [`antigravity-tools.md`](skills/verify-and-fix/references/antigravity-tools.md#L23-L28), [`decision_logic.md`](workflow/protocols/decision_logic.md#L163-L165), and [`README.md`](README.md#L129).

#### `[MED-04]` `build-indexers.ps1` Conflates Target `$Platform` with Host OS & Leaks Go Env Vars
- **Status:** `Fixed`
- **Resolution & Evidence:** Separated `$HostIsWin` from `$TargetIsWin` and restored `$env:GOOS`/`$env:GOARCH` in `finally` in [`indexers/build-indexers.ps1`](indexers/build-indexers.ps1#L28-L29), [L68](indexers/build-indexers.ps1#L68), [L81-L82](indexers/build-indexers.ps1#L81-L82), [L159-L162](indexers/build-indexers.ps1#L159-L162), [L288-L289](indexers/build-indexers.ps1#L288-L289).

#### `[MED-05]` Logic & Contract Bugs in `decision_engine.py`
- **Status:** `Fixed`
- **Resolution & Evidence:** Fixed all 5 logic bugs in [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py): (1) `canonicalize_diff` strips indented comments while preserving `#include`, `*ptr`, `#[derive(...)]` (`L848-L916`); (2) file-qualified `(file, symbol_name)` call graph resolution (`L1927-L1978`); (3) monotonic `calculate_auditor_pool` (`L454-L457`); (4) `query_ast_index` propagates `ERROR` (`L2479-L2483`); (5) `partition_work_units` rejects duplicate `unit_id` (`L612-L615`) and `eval` `test-integrity` exits `2` on tampering (`L3019-L3022`).

#### `[MED-06]` Language Indexer Fidelity Bugs & Doc Misrepresentation (Kotlin, C#, Rust)
- **Status:** `Fixed`
- **Resolution & Evidence:** Fixed Kotlin single-expression `fun`, CRLF annotations, `companion object`, nested-paren signatures, and documented honestly as regex/brace-scoped in [`antigravity-tools.md`](skills/verify-and-fix/references/antigravity-tools.md#L35); fixed C# single-line `<summary>`, constructors, and `do`/`catch`/`switch`-expression/`case`-pattern complexity; fixed Rust `Item::Mod`, `TraitItem::Fn`, and `for`-loop complexity. Verified by [`tests/test_indexers_golden.py`](tests/test_indexers_golden.py).

#### `[MED-07]` Contradictory Antigravity `Workspace` Mode (`"branch"` vs. `"inherit"`) in `SKILL.md`
- **Status:** `Fixed`
- **Resolution & Evidence:** Aligned [`SKILL.md`](skills/verify-and-fix/SKILL.md#L258) to `Workspace: "inherit"`.

#### `[MED-08]` Non-Atomic AST Cache Writes Create Race Conditions Under Parallel Auditors
- **Status:** `Fixed`
- **Resolution & Evidence:** [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L2427-L2439) writes via `tempfile.NamedTemporaryFile(dir=cache_dir, delete=False)`, `flush()` + `os.fsync()`, and `os.replace()`.

#### `[MED-09]` Additional AST Indexer Fidelity Bugs (Go, TypeScript/JS, Python, C/C++, Kotlin, C#)
- **Status:** `Fixed`
- **Resolution & Evidence:** Fixed Go source slicing/generic receivers and `*_test.go` indexing; fixed TS destructured signature slicing and `VariableStatement` inner arrow leaks; fixed Python nested classes and conditional defs; fixed C/C++ header prototypes, pure virtuals, anonymous `typedef struct`/`enum`, and brace-init defaults; fixed Kotlin self-callee pollution; and fixed C# XML `*` stripping and property indexing. Verified by [`tests/test_indexers_golden.py`](tests/test_indexers_golden.py).

#### `[MED-10]` Workspace Script Bugs (`setup-workspace.sh` `ALLOW_DIRTY=true`, Blind `.worktrees/*` Wipe, Hardcoded `main`)
- **Status:** `Fixed`
- **Resolution & Evidence:** [`setup-workspace.sh`](skills/verify-and-fix/scripts/setup-workspace.sh#L73-L77) supports `ALLOW_DIRTY` env, `--allow-dirty`, and positional `$2`; both setup scripts prune only registered `.worktrees/*` worktrees via `git worktree remove --force`; both clean scripts resolve the default branch dynamically (`Resolve-DefaultBranch` / `resolve_default_branch`). Verified by [`tests/test_workspace_scripts.py`](tests/test_workspace_scripts.py).

#### `[MED-11]` `parse_anchored_editblocks` Fails on Empty `SEARCH`/`REPLACE` Blocks, Fenced Headers, and Embedded `=======`
- **Status:** `Fixed`
- **Resolution & Evidence:** Replaced regex with line-oriented state-machine parser in [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L1384-L1515). Verified by `test_parse_anchored_editblocks_empty_embedded_and_fenced`.

#### `[MED-12]` AST Cache Poisoning on Indexer Failure, Missing Runtime, or Hardcoded 30s Timeout
- **Status:** `Fixed`
- **Resolution & Evidence:** [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L1664), [L2313-L2329](skills/verify-and-fix/scripts/decision_engine.py#L2313-L2329), [L2384](skills/verify-and-fix/scripts/decision_engine.py#L2384), [L2408-L2453](skills/verify-and-fix/scripts/decision_engine.py#L2408-L2453) propagates per-language status/errors, sets `status: "PARTIAL"`, skips cache writes on any failure/timeout/missing binary, and exposes `--timeout` (default `90s`). Verified by `test_cache_not_written_on_indexer_failure`.

#### `[MED-13]` Gate 1 Unconditionally Rejects Explicitly Authorized Tier 2 Build/Config Edits & Lacks Documented AST Literal/Stub Check
- **Status:** `Fixed (Code + Docs; Semantic Stub Detection Retained in Gate 4 per Recommendation)`
- **Resolution & Evidence:** Added `--allow-build-files` in [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L1200), [L2596](skills/verify-and-fix/scripts/decision_engine.py#L2596), and updated [`safeguards_and_gates.md`](workflow/protocols/safeguards_and_gates.md#L8-L10), [`workflow.md`](workflow.md#L307-L309), and [`verification_and_safeguards.md`](docs/agent_architecture/verification_and_safeguards.md#L126-L127).

#### `[MED-14]` Java & Kotlin Indexers Emit Invalid JSON on Control Characters (`< 0x20`), Leak `StandardJavaFileManager`, & Kotlin Scope/Comment Bugs
- **Status:** `Fixed`
- **Resolution & Evidence:** Both indexers escape ASCII control chars `< 0x20` as `\u00XX`; [`indexers/java/indexer.kt`](indexers/java/indexer.kt) closes `StandardJavaFileManager` via `.use { ... }`; Kotlin qualifies class methods and strips block comments (`/* ... */`) and raw strings (`""" ... """`). Verified empirically and by [`tests/test_indexers_golden.py`](tests/test_indexers_golden.py).

#### `[MED-15]` OpenCode Orchestrator & Plugin Parity Gaps
- **Status:** `Fixed`
- **Resolution & Evidence:** Added explicit tool denials across `.opencode/agents/{orchestrator,verifier,auditor-synthesizer,planner,reviewer}.md`, added the 1-Auditor rule to [`.opencode/agents/orchestrator.md`](.opencode/agents/orchestrator.md#L91), restricted `sub-orchestrator` copies to `.agent_harness/reproduce_*`, added standalone `orchestrator` to `OPENCODE_TOOL_MAPPING`, and isolated `ctx.session.hook` in its own `try/catch` block in [`.opencode/plugins/pilot.js`](.opencode/plugins/pilot.js#L48-L127) (`7/7` Node tests passing).

#### `[MED-16]` `decision_engine.py` Silent Failure, Diff-Parsing, Cache-Key, & Dead-Code Defects
- **Status:** `Fixed`
- **Resolution & Evidence:** Missing `--history-file` now exits `1`, mode-only diffs are detected and hunk body spoofing is prevented, AST cache keys are decoupled from `max_tokens`, and `active_seed_files` is wired into `--commit-range` and `--files`. Verified by `TestGate1CheckDiffBoundary` and `TestIndexingCacheAndLogic`.

#### `[MED-17]` `decision_engine.py` CLI-Hang, Non-ASCII Gate 2, Cross-Indexer Tombstone-Mismatch, & Fail-Open Bugs
- **Status:** `Fixed`
- **Resolution & Evidence:** Inline flags use `is not None`, Gate 2 uses `git -c core.quotepath=false ls-files -z`, `compute_tombstone_hash` and `build_ast_index` normalize paths via `_normalize_rel_path()`, `detect_agentic_loop` clamps `window >= 1`, and corrupt `--history-file` JSON exits `1`. Verified by `TestIndexingCacheAndLogic` and `TestGate2TestIntegrity`.

#### `[MED-18]` `setup-workspace.*` Reuses Stale Integration Branch & `.workflow_state.json` and Misplaces Artifacts from Subdirectories
- **Status:** `Fixed`
- **Resolution & Evidence:** Both [`setup-workspace.ps1`](skills/verify-and-fix/scripts/setup-workspace.ps1#L152-L248) and [`setup-workspace.sh`](skills/verify-and-fix/scripts/setup-workspace.sh#L222-L293) anchor paths and `git status` pathspecs (`":!/.agent_harness"`) to `git rev-parse --show-toplevel`, fast-forward strict-ancestor `workflow/candidate-fixes`, and require `-Resume`/`--resume` or `-Fresh`/`--fresh` when unmerged commits exist. Verified by `test_subdirectory_setup_anchors_to_root_and_handles_advancing_main_and_schema`.

#### `[MED-19]` Java Anonymous-Class Pollution, Python/Kotlin/Java UTF-8 BOM Failure, Missing TS Class Properties/Accessors, & Unhandled CLI JSON/Null Crashes
- **Status:** `Fixed`
- **Resolution & Evidence:** Fixed Java nested/anonymous class scoping, UTF-8 BOM handling across Java/Kotlin/Python, TS class arrow properties and `get`/`set` accessors, and structured JSON/type/null validation across all `decision_engine.py` CLI subcommands. Verified by [`tests/test_indexers_golden.py`](tests/test_indexers_golden.py) and [`tests/test_decision_engine.py`](tests/test_decision_engine.py).

#### `[MED-20]` Blanket Exclusion of `packages/` Breaks Full-Codebase AST Indexing on Standard Monorepos
- **Status:** `Fixed`
- **Resolution & Evidence:** Removed `"packages"` from `IGNORED_DIRECTORIES` in [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L1547-L1551) and all 7 non-C# indexers; [`indexers/csharp/indexer.cs`](indexers/csharp/indexer.cs#L64) skips `packages/` only when sibling `packages.config` exists. Verified by `test_decision_engine_ast_index_monorepo_packages`.

#### `[MED-21]` Orchestrator Runbooks Permanently Tombstone `BLOCKED` Findings, Contradicting Protocol Contracts
- **Status:** `Fixed`
- **Resolution & Evidence:** [`SKILL.md`](skills/verify-and-fix/SKILL.md#L250-L251), [`agents/orchestrator.agent.md`](agents/orchestrator.agent.md#L283-L284), and [`.opencode/agents/orchestrator.md`](.opencode/agents/orchestrator.md#L271-L273) exclude `BLOCKED` from `unverified_tombstones` and route exhausted outcomes (`FAILED_CEILING_REACHED`, `FAILED_REVIEW`, `CONFLICT_ABORT`) to `exhausted_implementation_findings`.

#### `[MED-22]` Claude Code, Codex CLI, and Cursor Manifests Bind Directly to Antigravity-Specific `agents/*.agent.md` Frontmatter & Tool Calls
- **Status:** `Fixed`
- **Resolution & Evidence:** Created dedicated harness-native agent directories (`.claude-plugin/agents/`, `.codex-plugin/agents/`, `.cursor-plugin/agents/`, 24 files) wired from [`.claude-plugin/plugin.json`](.claude-plugin/plugin.json), [`.codex-plugin/plugin.json`](.codex-plugin/plugin.json), and [`.cursor-plugin/plugin.json`](.cursor-plugin/plugin.json) with native read-only enforcement (`disallowedTools`, `sandbox: read-only`, `readonly: true`) and zero Antigravity-only frontmatter keys or tool names.

#### `[MED-23]` Java & Kotlin Indexers Emit Non-UTF-8 (`cp1252`) Stdout on Windows
- **Status:** `Fixed`
- **Resolution & Evidence:** [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L1718-L1731) passes `-Dfile.encoding=UTF-8 -Dstdout.encoding=UTF-8`; [`indexers/java/indexer.kt`](indexers/java/indexer.kt) passes `StandardCharsets.UTF_8` to `getStandardFileManager` and both indexers write UTF-8 directly to stdout. Empirically verified `"Café — λ 🔍 测试"` round-trips verbatim on Windows.

---

### 2.4 Low-Priority Findings

#### `[LOW-01]` Outdated `README.md` Inventory & Agent Count
- **Status:** `Fixed`
- **Resolution & Evidence:** Refreshed [`README.md`](README.md) with all 8 agents, `workflow/`, `indexers/`, `bin/common/`, `decision_engine.py`, `ARCHITECTURAL_RECOMMENDATIONS.md`, and runtime/build prerequisites.

#### `[LOW-02]` Stale Line Anchor Exceeding EOF in `human_input_and_blockers.md`
- **Status:** `Fixed`
- **Resolution & Evidence:** Updated [`human_input_and_blockers.md`](workflow/protocols/human_input_and_blockers.md#L7) to `docs/agent_architecture/verification_and_safeguards.md:149-156`.

#### `[LOW-03]` Missing `sub-orchestrator` in OpenCode Tool Reference
- **Status:** `Fixed`
- **Resolution & Evidence:** Updated [`opencode-tools.md`](skills/verify-and-fix/references/opencode-tools.md#L7) to include `"orchestrator"` and `"sub-orchestrator"`.

#### `[LOW-04]` Hardcoded `windows-amd64` Paths in Antigravity Tool Reference Table
- **Status:** `Fixed`
- **Resolution & Evidence:** Updated [`antigravity-tools.md`](skills/verify-and-fix/references/antigravity-tools.md#L23-L35) table rows to `bin/common/...` and `bin/<platform>/...`.

#### `[LOW-05]` Centrality Formula Documentation Drift in `decision_logic.md`
- **Status:** `Fixed`
- **Resolution & Evidence:** Added $\text{PageRank}(s) \cdot N_{\text{syms}} \cdot 3.0$ to [`decision_logic.md`](workflow/protocols/decision_logic.md#L175-L177).

#### `[LOW-06]` Miscellaneous Documentation & Package Metadata Drift
- **Status:** `Fixed`
- **Resolution & Evidence:** Updated [`decision_logic.md`](workflow/protocols/decision_logic.md#L163), added `2.8 Sub-Orchestrator Agent` to [`workflow.md`](workflow.md#L148), renamed `calculate_tombstone_hash` to `compute_tombstone_hash` in [`ARCHITECTURAL_RECOMMENDATIONS.md`](ARCHITECTURAL_RECOMMENDATIONS.md#L292) & [L384](ARCHITECTURAL_RECOMMENDATIONS.md#L384), and added `"license": "MIT"` to [`package.json`](package.json#L5).

#### `[LOW-07]` Unpinned Floating Dependencies & Forced Lockfile Deletion in Indexer Builds
- **Status:** `Fixed`
- **Resolution & Evidence:** Removed `Cargo.lock`/`package-lock.json` from [`.gitignore`](.gitignore), committed `indexers/{cpp,rust}/Cargo.lock` and `indexers/ts/package-lock.json`, and updated [`build-indexers.ps1`](indexers/build-indexers.ps1#L172), [L184](indexers/build-indexers.ps1#L184), [L267](indexers/build-indexers.ps1#L267) and [`build-indexers.sh`](indexers/build-indexers.sh#L162), [L167](indexers/build-indexers.sh#L167), [L239](indexers/build-indexers.sh#L239) to use `cargo build --release --locked` and `npm ci --ignore-scripts`.

#### `[LOW-08]` CLI Exit-Code & Input-Validation Bugs in `decision_engine.py`
- **Status:** `Fixed`
- **Resolution & Evidence:** `ast-index` and `ast-query` exit `1` and emit `stderr` on `status == "ERROR"` even under `--format markdown`, `max_concurrency` is clamped `>= 1` with post-dedup sizing checks, and Gate 3 handles quoted diff paths and `\ No newline at end of file`. Verified by [`tests/test_decision_engine.py`](tests/test_decision_engine.py).

#### `[LOW-09]` Missing Root `LICENSE` File, Cross-Manifest Metadata Gaps, & Misused Draft-07 `$schema` URI on Runtime Data
- **Status:** `Fixed`
- **Resolution & Evidence:** Added root [`LICENSE`](LICENSE) (MIT), harmonized `"license": "MIT"` across all manifests (`test_license_file_and_manifest_license_fields`), removed `$schema` from runtime JSON outputs, added `"Sub-Orchestrator"`/`"Auditor Synthesizer"` to [`human_input_and_blockers.md`](workflow/protocols/human_input_and_blockers.md#L93), and updated [`antigravity-tools.md`](skills/verify-and-fix/references/antigravity-tools.md) (`loop-detect`, `eval`, `manage_subagents`).

#### `[LOW-10]` Indexer Build Script Supply-Chain & Environment Hygiene Gaps (`build-indexers.ps1` / `build-indexers.sh`)
- **Status:** `Fixed`
- **Resolution & Evidence:** Pinned SHA-256 verification on downloaded `kotlin-compiler-2.5.0.zip` (`eed3e0c994d7588d27f74e80c5623a97118006d78ed2c5bb756af97903815a27`, with `-jvm-target 17`) in [`build-indexers.ps1`](indexers/build-indexers.ps1#L77-L78), [L238-L256](indexers/build-indexers.ps1#L238-L256), [`build-indexers.sh`](indexers/build-indexers.sh#L119-L120), [L210-L233](indexers/build-indexers.sh#L210-L233), and [`.github/workflows/build-indexers.yml`](.github/workflows/build-indexers.yml#L168-L189); restored `$env:JAVA_HOME`/`$env:PATH` in `finally` in `build-indexers.ps1:83-84,290-291`.

#### `[LOW-11]` Undocumented `.NET 10` SDK Build Prerequisites & Minor `decision_engine.py` / Build-Script Runtime-Resolution Bugs
- **Status:** `Fixed`
- **Resolution & Evidence:** Documented maintainer SDK prerequisites in [`antigravity-tools.md`](skills/verify-and-fix/references/antigravity-tools.md#L39) and [`README.md`](README.md#L135); prioritized valid `JAVA_HOME` (and `/usr/libexec/java_home` on macOS, skipping `/usr/bin/javac` stub) in [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L1559-L1621) and [`build-indexers.sh`](indexers/build-indexers.sh#L180-L198); restricted `is_arm` strictly to `arm64`/`aarch64` across `decision_engine.py`, `build-indexers.ps1`, and `build-indexers.sh`.

#### `[LOW-12]` Minor Tool-Name & Implementer Turn-Exhaustion Rollback Drift
- **Status:** `Fixed`
- **Resolution & Evidence:** Fixed [`claude-tools.md`](skills/verify-and-fix/references/claude-tools.md#L8) (`View` → `Read`) and aligned turn-8 rollback commands across [`workflow/roles/implementer.md`](workflow/roles/implementer.md#L12), [L53](workflow/roles/implementer.md#L53), [`agents/implementer.agent.md`](agents/implementer.agent.md#L36), and [`.opencode/agents/implementer.md`](.opencode/agents/implementer.md#L35).

#### `[LOW-13]` Minor Code & Multi-Harness Hygiene Gaps (`import ast`, Cursor in `SKILL.md`, & Cross-Manifest `"rules"` Omission)
- **Status:** `Fixed`
- **Resolution & Evidence:** Removed unused `import ast` from [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L12-L26), added Cursor to [`SKILL.md`](skills/verify-and-fix/SKILL.md#L262), and added `"rules": ["./rules/AGENTS.md"]` to [`.cursor-plugin/plugin.json`](.cursor-plugin/plugin.json#L8-L10) (where Cursor's official manifest schema supports `"rules"`). Verified against official schemas that Claude Code's `.claude-plugin/plugin.json` does not define a `"rules"` key and Codex CLI auto-discovers root `AGENTS.md` without a manifest `"rules"` field. Locked in `test_all_harness_manifests_bundle_skills_and_bin`.

#### `[LOW-14]` Four Broken Relative Markdown Links in `SKILL.md`
- **Status:** `Fixed`
- **Resolution & Evidence:** Fixed all 4 links in [`SKILL.md`](skills/verify-and-fix/SKILL.md#L83) & [L227](skills/verify-and-fix/SKILL.md#L227) to `./scripts/...`. Verified by `test_zero_broken_relative_markdown_links_in_tracked_markdown`.

---

### 2.5 Roadmap Proposals (`ARCHITECTURAL_RECOMMENDATIONS.md`)

| ID | Proposal | Status | Evidence & Decision Notes |
|---|---|---|---|
| **`[ROAD-01]`** | `[P0]` Micro-Mutation Sanity Check (`verify-mutant`) | `Fixed (Split)` | Added `<harness_authoring_invariants>` across [`scripts/agent_templates/verifier.md`](scripts/agent_templates/verifier.md), [`workflow/roles/verifier.md`](workflow/roles/verifier.md), and all 5 regenerated verifier agents; `verify-mutant` CLI remains deferred per [`ARCHITECTURAL_RECOMMENDATIONS.md`](ARCHITECTURAL_RECOMMENDATIONS.md#L91-L92). Verified by `test_verifier_harness_authoring_invariants_parity_across_all_harnesses`. |
| **`[ROAD-02]`** | `[P0]` Empirical Execution Receipts (`execution_receipt`) in `DomainRollupReport` | `Fixed` | Implemented across all `sub-orchestrator` definitions (`agents/`, `.opencode/agents/`, `.claude-plugin/agents/`, `.codex-plugin/agents/`, `.cursor-plugin/agents/`, `workflow/roles/`) and validated with `TAMPERED_RECEIPT_ERROR` across all Orchestrator specs including [`SKILL.md`](skills/verify-and-fix/SKILL.md#L224-L227). Verified by `test_domain_rollup_execution_receipt_and_raw_audit_contract` and `test_orchestrator_step7_receipts_and_step8_iteration_head_parity`. |
| **`[ROAD-03]`** | `[P1]` Reviewer Anti-Verbosity Rubric + Gate 4 Diff Canonicalization | `Fixed (Split)` | Anti-verbosity rubric added across all 6 reviewer definitions; [`ARCHITECTURAL_RECOMMENDATIONS.md`](ARCHITECTURAL_RECOMMENDATIONS.md#L228-L229) updated to supersede Gate 4 diff canonicalization and mandate raw unified diffs verbatim so inline suppressions remain auditable. |
| **`[ROAD-04]`** | `[P1]` Memory Tiering v2, 256 KB Auto-Compaction, & `--ast-kind` | `Fixed` | Implemented tripartite `.workflow_state.json` v2.0.0 (`semantic_memory`, `episodic_memory`, `working_state`) with v1->v2 migration, atomic `compact-state` CLI (256 KB auto-trigger, `<= 100 KB` compacted output preserving active tombstones & convergence metrics, last-3 patch hashes, `diff-hash --compact`), `--ast-kind` tombstone disambiguation in [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py), workspace setup v2 initialization in [`setup-workspace.ps1`](skills/verify-and-fix/scripts/setup-workspace.ps1) / [`setup-workspace.sh`](skills/verify-and-fix/scripts/setup-workspace.sh), and updated protocols/agents. Verified by [`tests/test_memory_tiering.py`](tests/test_memory_tiering.py) and [`tests/test_workspace_scripts.py`](tests/test_workspace_scripts.py). |
| **`[ROAD-05]`** | `[P2]` Automated Delta Regression Gating (`delta-test-gate`) & 120s Timeouts | `Fixed` | Implemented multi-framework `delta-test-gate` (`pytest`, `unittest`, `jest`, `vitest`, `dotnet`, `cargo`, `go`, `auto`), `--record-baseline`, fail-closed harness/build-crash detection (`exit 2`), and cross-platform 120s process-tree timeout guards (`run-test-cmd` & `delta-test-gate --cmd`) in [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py), wired across Gate 2 protocols and multi-harness agents. Verified by [`tests/test_delta_test_gate.py`](tests/test_delta_test_gate.py). |
| **`[ROAD-06]`** | `[P2]` Budget-Aware Pool Sizing (`--remaining-budget-ratio`) | `Won't Fix` | Unimplemented per audit recommendation (`Retain As-Is`; target harnesses do not expose machine-readable budget ratios). |

---

## 3. Intentional Decisions & Deferred Roadmap Items

- **Bundled-in-plugin native binaries (`[HIGH-01]`):** Native binaries (`168.07 MiB` across all 6 platforms, compiled & verified in `0db33a7`) are bundled directly inside `skills/verify-and-fix/bin/` and explicitly included in [`package.json`](package.json#L11-L24) `"files"` (with `__pycache__`/`*.pyc` excluded) because none of the 5 target AI harnesses download GitHub Release assets on plugin installation; platform-independent `.jar`/`.cjs`/`.py` artifacts are deduplicated into `bin/common/`.
- **Manifest `"rules"` key parity (`[LOW-13]`):** Added `"rules": ["./rules/AGENTS.md"]` to [`.cursor-plugin/plugin.json`](.cursor-plugin/plugin.json#L8-L10) (matching `plugin.json` and `.antigravity-plugin/plugin.json`); intentionally omitted on `.claude-plugin/plugin.json` (unsupported manifest key) and `.codex-plugin/plugin.json` (auto-discovers root `AGENTS.md`).
- **Prompt-level Auditor read-only boundary (`[MED-02]`):** Direct write tools are disabled on OpenCode/Claude/Codex, while Antigravity/Cursor retain combined write+shell access strictly for `ast-query` under prompt-level enforcement; documented accurately across `AGENTS.md`, `rules/AGENTS.md`, and `workflow/roles/auditor.md`.
- **Framework-dependent C# indexer (`[MED-03]`):** `SelfContained=false` retained to avoid ~450+ MiB binary bloat; `.NET 10` runtime requirement documented.
- **Gate 4 semantic stub detection (`[MED-13]`):** Kept in Gate 4 Reviewer rather than duplicating fragile AST stub heuristics in Gate 1.
- **Deferred / Won't-Fix Roadmap Items (`[ROAD-01]` CLI, `[ROAD-06]`):** `verify-mutant` CLI deferred in favor of prompt-level `<harness_authoring_invariants>`; `[ROAD-06]` left unimplemented per audit recommendation.
