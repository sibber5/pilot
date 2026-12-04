# Repository & Plugin Audit Report (`verify-and-fix`)

- **Audit Date:** 2026-12-04
- **Repository Baseline:** Branch `main` (`89dedca` codebase baseline; `119` tracked codebase files; `git count-objects -vH`: `78.70 MiB` across `789` loose objects)
- **Plugin Version:** `1.0.0`
- **Audit Scope:** End-to-end static code inspection, binary header/Mach-O/Roslyn metadata verification, programmatic schema/link/CLI-flag auditing, and live empirical reproduction across all plugin manifests, agent trees (`agents/`, `.opencode/agents/`, `workflow/roles/`), skills, protocols, `decision_engine.py`, workspace scripts, all 8 AST indexers, build scripts, documentation, and precompiled binaries.

---

## 1. Executive Summary

This audit identified **60 concrete defects** across the `verify-and-fix` repository and plugin—comprising **7 Critical**, **16 High**, **23 Medium**, and **14 Low** findings—alongside **6 unimplemented roadmap proposals** documented in [`ARCHITECTURAL_RECOMMENDATIONS.md`](ARCHITECTURAL_RECOMMENDATIONS.md). Every finding below is backed by direct code/binary inspection and empirical reproduction.

| Category | Count | Recommend Fix | Recommend Defer / Low Priority | Split (Fix Docs/Rubric, Retain Code) | Recommend Retain As-Is |
|---|---:|---:|---:|---:|---:|
| **Critical (`[CRIT-01]`–`[CRIT-07]`)** | 7 | 7 | 0 | 0 | 0 |
| **High (`[HIGH-01]`–`[HIGH-16]`)** | 16 | 16 | 0 | 0 | 0 |
| **Medium (`[MED-01]`–`[MED-23]`)** | 23 | 20 | 0 | 3 (`[MED-02]`, `[MED-03]`, `[MED-13]`) | 0 |
| **Low (`[LOW-01]`–`[LOW-14]`)** | 14 | 10 | 3 (`[LOW-07]`, `[LOW-10]`, `[LOW-11]`) | 1 (`[LOW-13]`) | 0 |
| **Total Defects** | **60** | **53** | **3** | **4** | **0** |
| **Roadmap Proposals (`[ROAD-01]`–`[ROAD-06]`)** | **6** | 1 (`[ROAD-02]`) | 3 (`[ROAD-01]`, `[ROAD-04]`, `[ROAD-05]`) | 1 (`[ROAD-03]`) | 1 (`[ROAD-06]`) |

### Key Risk Themes

1. **Destructive Workspace Cleanup & Rollback Hazards (`[CRIT-04]`, `[CRIT-06]`, `[CRIT-07]`, `[HIGH-13]`):** Normal no-argument invocation of `clean-workspace.ps1`/`.sh` at Step 7.4 executes `git reset --hard HEAD` and `git clean -fdx` on the root repository (destroying `.env`, `node_modules/`, and `-AllowDirty` user work), deletes unrelated secondary worktrees and all `feature/*` branches, and falls back to `Remove-Item -Recurse -Force` / `rm -rf` on any unvalidated `-WorktreePath` (including `.` or `src/`). Meanwhile, `.opencode/agents/verifier.md:34` omits `--exclude=.worktrees` and `git worktree prune`.
2. **Cross-Platform Distribution & Packaging Breakage (`[CRIT-01]`, `[CRIT-02]`, `[CRIT-03]`, `[CRIT-05]`, `[HIGH-01]`, `[HIGH-03]`, `[HIGH-12]`):** C/C++ and Rust indexers are missing on Linux and macOS; `windows-arm64` ships x86_64 PE copies for C/C++ and Rust; zero Unix binaries or `.sh` scripts have Git executable mode `100755`; `ast-indexer-go --dir .` always returns `0` symbols; 44 CWD-relative script invocations fail on external repository installations; `skills/verify-and-fix/bin/` occupies `200.54 MiB` (`62.67 MiB` duplicated across 6 platform directories); and Windows `cp1252` decoding crashes `decision_engine.py` on non-ASCII indexer output.
3. **Orchestrator Lifecycle, Commit/Diff Mode, & Safeguard Gate Bypasses (`[HIGH-04]`, `[HIGH-06]`–`[HIGH-11]`, `[HIGH-14]`–`[HIGH-16]`):** Gate 1's `.agent_harness/` whitelist is broken by `.lstrip("./")`, and Gate 1/Gate 3 can be bypassed via `--no-prefix` diffs, renames, binary/mode-only diffs, `test_*.py`/`*Tests.*`/`__tests__/`, standalone lint/test/CI configs, and missing suppression patterns. Gate 2 misses CamelCase/non-ASCII tests and fails open on `git ls-files` errors. Orchestrator runbooks omit `--allowed-files`, run Gate 2 against root instead of the worktree, never initialize `$iteration_start_head`, drift from `workflow/candidate-fixes`, skip workspace setup/cleanup on direct `@orchestrator` invocations, bypass Gates 1–3 in Sub-Orchestrators, and fail at Step 1 in Commit / Diff Review Mode (`ast-index --path main..HEAD`).
4. **Cross-Harness Schema & Tool-Contract Drift (`[HIGH-05]`, `[MED-15]`, `[MED-22]`):** `.opencode/agents/` diverges from `agents/` and `workflow/roles/` on 5 of 8 JSON schemas (including breaking Planner and Verifier contract mismatches); 1-Auditor promotion emits incompatible `raw_findings`/`synthesis_metadata`; and `.claude-plugin`, `.codex-plugin`, and `.cursor-plugin` manifests point directly to Antigravity-specific `agents/*.agent.md` frontmatter and tool calls (`send_message`, `invoke_subagent`, `define_subagent`, `ask_question`).
5. **Indexer Fidelity, Encoding, & `decision_engine.py` Reliability (`[MED-05]`, `[MED-06]`, `[MED-08]`, `[MED-09]`, `[MED-11]`, `[MED-12]`, `[MED-14]`, `[MED-16]`–`[MED-20]`, `[MED-23]`):** Blanket exclusion of `packages/` breaks monorepo AST indexing across all 8 indexers; Java/Kotlin JARs emit non-UTF-8 `cp1252` stdout on Windows and fail on control chars (`< 0x20`) and UTF-8 BOMs (alongside Python); AST caches are written non-atomically and poisoned on indexer errors/timeouts; and multiple `decision_engine.py` subcommands crash with unhandled exceptions on null fields or malformed JSON.
6. **Zero Automated Test Coverage (`[HIGH-02]`):** No unit, integration, golden-indexer, or schema-parity tests exist anywhere in the repository.

### Verified Baselines & Positive Controls

- All `darwin-arm64` Mach-O binaries (`ast-indexer-go`, `ast-indexer-csharp`) carry `LC_CODE_SIGNATURE` (ad-hoc signed); `darwin-amd64` `ast-indexer-go` is unsigned (permitted on x86_64 macOS).
- Embedded Roslyn dependencies inside `ast-indexer-csharp.exe` match `Microsoft.CodeAnalysis.CSharp/5.9.0` targeting `net10.0`.
- All 49 `decision_engine.py` CLI invocations across operational Markdown files reference valid subcommands and flags.

---

## 2. Audit Findings

All 60 defects (`[CRIT-01]`–`[CRIT-07]`, `[HIGH-01]`–`[HIGH-16]`, `[MED-01]`–`[MED-23]`, `[LOW-01]`–`[LOW-14]`) and 6 unimplemented roadmap proposals (`[ROAD-01]`–`[ROAD-06]`) are detailed below in severity order with direct empirical evidence and Fix-vs-Retain trade-off analysis.

### 2.1 Critical Findings

#### `[CRIT-01]` Missing C/C++ and Rust AST Indexer Binaries on Linux and macOS
- **Summary:** `ast-indexer-cpp` and `ast-indexer-rust` are shipped only for Windows (`windows-amd64`, `windows-arm64`), causing Linux and macOS runs to log a warning and return `[]`.
- **Evidence:** Direct directory inspection shows `skills/verify-and-fix/bin/{linux,darwin}-{amd64,arm64}/` each contain only 6 files (`csharp`, `go`, `java.jar`, `kotlin.jar`, `python.py`, `ts.cjs`), whereas `windows-{amd64,arm64}/` contain 8 files. [`skills/verify-and-fix/scripts/decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L813-L857) logs `[WARN] No AST indexer binary found for language '<lang>' in <bin_dir>` (L855) and returns `[]` (L857).
- **Fix-vs-Retain Analysis:**
  - *Impact if retained:* C, C++, and Rust AST pre-indexing is non-functional on Linux and macOS (and combined with `[MED-12]`, poisons the AST cache with `0` symbols).
  - *Cost & risk of fixing:* Committing 8 additional ~3–5 MiB native binaries directly into Git would add ~25–35 MiB of uncompressible blobs to `.git` history, compounding `[HIGH-01]`. Building via a GitHub Actions OS/arch matrix and distributing via GitHub Releases with SHA-256 verification avoids Git bloat at the cost of network fetch logic on first run (if strictly offline `git+https://` installs are mandatory, bundle with `[HIGH-01]` deduplication and `[CRIT-02]`/`[CRIT-03]`).
- **Recommendation:** `Fix` (via CI build matrix + GitHub Releases on-demand fetch with SHA-256 verification).

#### `[CRIT-02]` `windows-arm64` Ships x86_64 PE Binaries for C/C++ and Rust (Cargo `--target` Omitted)
- **Summary:** Both `windows-arm64` Cargo binaries are x86_64 (`PE:0x8664`) copies identical to `windows-amd64` because `build-indexers.ps1` and `build-indexers.sh` invoke `cargo build --release` without `--target`.
- **Evidence:** PE header and SHA-256 verification confirms:
  - `skills/verify-and-fix/bin/windows-arm64/ast-indexer-cpp.exe`: `4,346,880 B`, `PE:0x8664`, SHA-256 `be08d35f57ce...` (byte-identical to `windows-amd64`).
  - `skills/verify-and-fix/bin/windows-arm64/ast-indexer-rust.exe`: `2,632,192 B`, `PE:0x8664`, SHA-256 `34e21ac345a1...` (byte-identical to `windows-amd64`).
  - By contrast, `windows-arm64` `csharp` and `go` are genuine `PE:0xaa64`, and all Linux/macOS `go`/`csharp` ELF (`0x003e`/`0x00b7`) and Mach-O (`0x1000007`/`0x100000c`) headers match their declared architectures.
  - [`indexers/build-indexers.ps1`](indexers/build-indexers.ps1#L100-L121) and [`indexers/build-indexers.sh`](indexers/build-indexers.sh#L94-L103) invoke `cargo build --release` without `--target`.
- **Fix-vs-Retain Analysis:** Straightforward build-script fix with zero downside (silent cross-compile corruption in build scripts; partially masked at runtime on Windows 11 ARM64 only via Prism x64 emulation). Map platform names to explicit Rust target triples, pass `--target`, and fail fast when the target toolchain is absent; replace the mislabeled `windows-arm64` binaries once genuine `aarch64-pc-windows-msvc` builds are produced.
- **Recommendation:** `Fix`

#### `[CRIT-03]` All Linux & macOS Native Binaries and `.sh` Scripts Committed as Non-Executable (`100644`)
- **Summary:** Zero tracked files have Git executable mode `100755`, breaking all Linux/macOS native indexers and direct `.sh` invocation on fresh clones.
- **Evidence:** `git ls-files -s` reports `0` tracked files at mode `100755` (`100%` at `100644`), including all 8 Linux/macOS `ast-indexer-{go,csharp}` binaries, [`setup-workspace.sh`](skills/verify-and-fix/scripts/setup-workspace.sh), [`clean-workspace.sh`](skills/verify-and-fix/scripts/clean-workspace.sh), and [`indexers/build-indexers.sh`](indexers/build-indexers.sh). [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L822-L845) executes `[bin_path, mode_flag, target_path]` directly via `subprocess.run` without ensuring `+x`.
- **Fix-vs-Retain Analysis:** Trivial fix with zero downside: run `git update-index --chmod=+x` on all Unix binaries and `.sh` scripts, plus add a defensive POSIX `os.chmod` check (guarded for read-only mounts) in `decision_engine.py`.
- **Recommendation:** `Fix`

#### `[CRIT-04]` Destructive Scope Bugs in `clean-workspace.ps1` and `clean-workspace.sh`
- **Summary:** Both cleanup scripts (1) delete unrelated user worktrees outside `.worktrees/` (violating Tier 3 in [`AGENTS.md#L40`](AGENTS.md#L40)), (2) force-delete all local `feature/*` branches, and (3) fall through to a full repository `git reset --hard HEAD` + `git clean -fdx` wipe if `-WorktreePath` does not exist.
- **Evidence:**
  1. [`clean-workspace.ps1`](skills/verify-and-fix/scripts/clean-workspace.ps1#L62-L91) and [`clean-workspace.sh`](skills/verify-and-fix/scripts/clean-workspace.sh#L41-L55) enumerate every secondary worktree from `git worktree list --porcelain` and force-delete it without verifying residency under `.worktrees/`, violating Tier 3 reversibility at [`AGENTS.md#L40`](AGENTS.md#L40).
  2. [`clean-workspace.ps1`](skills/verify-and-fix/scripts/clean-workspace.ps1#L107-L114) and [`clean-workspace.sh`](skills/verify-and-fix/scripts/clean-workspace.sh#L66-L69) unconditionally run `git branch -D` on all local `verify/*` and `feature/*` branches.
  3. [`clean-workspace.ps1`](skills/verify-and-fix/scripts/clean-workspace.ps1#L10) (`if ($WorktreePath -and (Test-Path $WorktreePath))`) and [`clean-workspace.sh`](skills/verify-and-fix/scripts/clean-workspace.sh#L7) (`if [[ -n "$WORKTREE_PATH" && -d "$WORKTREE_PATH" ]]`) fall into the destructive `else` full-wipe branch whenever a provided worktree path is misspelled or already removed.
  *(See also `[CRIT-06]` for normal no-arg Step 7.4 destruction of gitignored files/`-AllowDirty` work, and `[CRIT-07]` for unvalidated `-WorktreePath` arbitrary directory deletion.)*
- **Fix-vs-Retain Analysis:** Immediate high-priority fix with negligible downside. Scope bulk pruning strictly to `.worktrees/`, namespace workflow branches under `workflow/verify/*` and `workflow/feature/*` (updating `git worktree add` templates across `SKILL.md` and orchestrator/sub-orchestrator specs), and exit cleanly/error when a supplied `-WorktreePath` is missing rather than falling through to full reset.
- **Recommendation:** `Fix`

#### `[CRIT-05]` `ast-indexer-go --dir .` Always Returns 0 Symbols (Breaks Full Codebase Mode for Go)
- **Summary:** `filepath.Walk(dirPath, ...)` visits the root directory `.` first, matching `strings.HasPrefix(info.Name(), ".")` and immediately returning `filepath.SkipDir`; dot-prefixed leaf roots (`.`, `..`, `.worktrees`) fail while `.worktrees/feature-1` succeeds because `info.Name()` is `"feature-1"`.
- **Evidence:** [`indexers/go/indexer.go`](indexers/go/indexer.go#L54-L64) checks `strings.HasPrefix(name, ".")` without guarding `path != dirPath`. Empirically reproduced: `ast-indexer-go.exe --dir .` returned **`0` symbols**, `ast-indexer-go.exe --dir indexers/go` returned **`8` symbols**, `ast-indexer-go.exe --dir .worktrees/feature-1` returned `['GoFn']`, and `ast-indexer-go.exe --dir .worktrees` returned `[]`.
- **Fix-vs-Retain Analysis:** One-line fix (`path != dirPath`) with zero downside; rebuild all 6 Go binaries bundled with `[MED-09]` #1.
- **Recommendation:** `Fix`

#### `[CRIT-06]` Normal No-Arg `clean-workspace.*` Invocation at Step 7.4 Destroys Gitignored User Files & `-AllowDirty` Work
- **Summary:** Step 7.4 of `SKILL.md` invokes `clean-workspace.ps1`/`.sh` without `-WorktreePath`, routing into the `else` branch that runs `git reset --hard HEAD` and `git clean -fdx` on the root repo—permanently wiping gitignored `.env`/`node_modules/`/`.venv/` and `-AllowDirty` user work.
- **Evidence:**
  - [`skills/verify-and-fix/SKILL.md`](skills/verify-and-fix/SKILL.md#L212): Step 7.4 invokes `clean-workspace.ps1` / `clean-workspace.sh` with no `-WorktreePath` argument.
  - [`skills/verify-and-fix/scripts/clean-workspace.ps1`](skills/verify-and-fix/scripts/clean-workspace.ps1#L54-L59) and [`skills/verify-and-fix/scripts/clean-workspace.sh`](skills/verify-and-fix/scripts/clean-workspace.sh#L34-L39): the `else` branch unconditionally runs `git reset --hard HEAD` and `git clean -fdx --exclude=.agent_harness --exclude=.workflow_state.json --exclude=.worktrees`.
  - **Empirical reproduction:** In an isolated temp Git repo with gitignored `.env` (`SECRET=123`) and uncommitted edit to `app.py`, running `setup-workspace.ps1 -AllowDirty` (rc `0`) followed by no-arg `clean-workspace.ps1` (rc `0`) permanently deleted `.env` (`exists: False`) and reverted `app.py` to committed `HEAD`, contradicting [`setup-workspace.ps1`](skills/verify-and-fix/scripts/setup-workspace.ps1#L52-L57), [`setup-workspace.sh`](skills/verify-and-fix/scripts/setup-workspace.sh#L32-L38), and Tier 3 reversibility in [`AGENTS.md`](AGENTS.md#L40).
- **Fix-vs-Retain Analysis:**
  - *Impact if retained:* Every end-to-end run following `SKILL.md` Step 7.4 risks irreversible loss of `.env` credentials, local dependency trees, and uncommitted user work in the root repository.
  - *Cost & risk of fixing:* Low complexity, zero downside: make default/no-arg invocation prune `.worktrees/*` and `workflow/*` branches **only** without resetting or cleaning the root repo; gate root rollback behind an explicit `--reset-root` switch (defaulting to `git clean -fd` without `-x` so gitignored secrets/environments are preserved).
- **Recommendation:** `Fix`

#### `[CRIT-07]` Unvalidated `-WorktreePath` Arbitrary Directory Deletion in `clean-workspace.ps1` and `clean-workspace.sh`
- **Summary:** Both cleanup scripts' targeted `if` branch never validates that the supplied path is a registered secondary worktree under `.worktrees/` and falls back directly to `Remove-Item -Recurse -Force` / `rm -rf`, silently deleting any existing non-worktree directory with exit code `0`.
- **Evidence:**
  - [`skills/verify-and-fix/scripts/clean-workspace.ps1`](skills/verify-and-fix/scripts/clean-workspace.ps1#L10-L47): checks only `if ($WorktreePath -and (Test-Path $WorktreePath))` (L10), suppresses `git worktree remove --force $WorktreePath 2>$null` (L33), and executes `Remove-Item -Recurse -Force $WorktreePath` (L39) without checking `$matchedPath` or `.worktrees/` containment. Passing `.` (the primary worktree) is even more severe: `$matchedPath` matches the primary worktree, `git worktree remove --force .` fails, fallback deletion attempts to wipe the repository root, and L49–L51 deletes `$targetBranch` if on `verify/*` or `feature/*`.
  - [`skills/verify-and-fix/scripts/clean-workspace.sh`](skills/verify-and-fix/scripts/clean-workspace.sh#L7-L27): checks only `if [[ -n "$WORKTREE_PATH" && -d "$WORKTREE_PATH" ]]` (L7) and runs `git worktree remove --force "$WORKTREE_PATH" 2>/dev/null || rm -rf "$WORKTREE_PATH"` (L26) without checking `MATCHED == "true"` or `.worktrees/` containment.
  - **Empirical reproduction:** In an isolated temporary Git repository containing committed `src/important.py`, executing `pwsh -NoProfile -NonInteractive -File clean-workspace.ps1 -WorktreePath src` exited with code **`0`**, printed `Worktree removal completed for: src`, and permanently deleted `src/` (`os.path.exists("src") == False`), directly violating Tier 3 reversibility in [`AGENTS.md#L40`](AGENTS.md#L40).
- **Fix-vs-Retain Analysis:**
  - *Impact if retained:* Any mistaken or malformed `-WorktreePath` argument pointing to an existing directory (such as `.`, `src`, or a parent directory) causes silent, irreversible data loss with exit code `0`.
  - *Cost & risk of fixing:* Low complexity, zero downside: reject any `$WorktreePath` whose canonical resolved path is not both a registered *non-primary* worktree in `git worktree list --porcelain` and strictly contained within `<repo_root>/.worktrees/`; exit non-zero on validation failure and never invoke `rm -rf` / `Remove-Item` on unvalidated paths.
- **Recommendation:** `Fix`

---

### 2.2 High-Priority Findings

#### `[HIGH-01]` 200.54 MiB Working-Tree Binary Footprint & 6× Duplication of Platform-Independent Artifacts
- **Summary:** `skills/verify-and-fix/bin/` totals `200.54 MiB` across `40` files; 4 platform-independent artifacts (`.jar`, `.cjs`, `.py`) are duplicated 6× (`62.67 MiB` wasted on disk, though Git deduplicates blobs), while 6 C# binaries account for `98.64 MiB` and `.git` holds `78.70 MiB` across `789` loose objects.
- **Evidence:**
  - Total `bin/` footprint: `40` files, `210,284,050 B` (**200.54 MiB**).
  - 4 shared artifacts (`java.jar` `4,787,243 B`, `kotlin.jar` `4,782,604 B`, `ts.cjs` `3,566,669 B`, `python.py` `6,644 B`): 1 unique SHA-256 each across all 6 directories (`ast-indexer-python.py` matches `indexers/python/indexer.py`, SHA-256 `ae5e7894e121...`); 1 copy = `13,143,160 B` (`12.53 MiB`); 5 redundant copies = `65,715,800 B` (**62.67 MiB**).
  - 6 `ast-indexer-csharp` binaries: `103,433,168 B` (**98.64 MiB**).
  - `git count-objects -vH`: **`78.70 MiB` across `789` loose objects**.
- **Fix-vs-Retain Analysis:**
  - *Deduplicating `.jar`/`.cjs`/`.py` into `bin/common/`:* Trivial lookup change in [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L783-L842), saves 62.67 MiB on checkout/tarballs, eliminates multi-copy drift risk, zero downside.
  - *Removing native binaries from Git in favor of GitHub Releases:* Shrinks `.git` from ~79 MiB to <2 MiB and solves `[CRIT-01]`, at the trade-off of losing zero-network offline `git+https://` installs and adding first-run download + SHA-256 verification logic. Avoid Git LFS (skipped by many plugin installers).
- **Recommendation:** `Fix` (deduplicate shared artifacts into `bin/common/` immediately; move native binaries to GitHub Releases when implementing CI matrix for `[CRIT-01]`).

#### `[HIGH-02]` Zero Automated Tests for the Plugin & Tooling
- **Summary:** No unit, integration, schema-parity, or golden indexer tests exist anywhere in the repository.
- **Evidence:** `git ls-files` confirms zero test files covering `decision_engine.py` (1,551 lines), `.opencode/plugins/verify-and-fix.js` (105 lines), workspace scripts, agent schema parity, or the 8 language indexers.
- **Fix-vs-Retain Analysis:** Adding a zero-dependency `tests/` suite (`unittest` + `node --test` + golden fixtures across all 8 indexers + schema-parity assertions) has high ROI and zero runtime dependency cost.
- **Recommendation:** `Fix`

#### `[HIGH-03]` Windows `cp1252` `UnicodeDecodeError` in `decision_engine.py` Drops Entire Language Symbol Graph
- **Summary:** `run_language_specific_indexer` calls `subprocess.run(cmd, capture_output=True, text=True, timeout=30)` without `encoding="utf-8", errors="replace"`, crashing on Windows `cp1252` whenever an indexer outputs UTF-8 bytes undefined in `cp1252`.
- **Evidence:** [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L845) (and [L439](skills/verify-and-fix/scripts/decision_engine.py#L439)) omit `encoding="utf-8", errors="replace"`. Empirically reproduced with `PYTHONUTF8=0` on a `.ts` file containing `🔍`: raised `UnicodeDecodeError: 'charmap' codec can't decode byte 0x8d`, followed by `[WARN] Error executing AST indexer for typescript: 'NoneType' object has no attribute 'strip'`, returning `total_symbols: 0`.
- **Fix-vs-Retain Analysis:** One-line parameter addition to every `subprocess.run(..., text=True)` call in `decision_engine.py` with zero downside.
- **Recommendation:** `Fix`

#### `[HIGH-04]` Gate 1 (`check_diff_boundary`) and Gate 3 (`check_inline_suppressions`) Integrity Bypasses
- **Summary:** Gate 1 is completely bypassed on `git diff --no-prefix` diffs and misses pytest `test_*.py`, `.NET`/Java/Kotlin `*Tests.*`, `__tests__/`, standalone lint/typecheck/test/Python/CI/container configs, pure renames, binary diffs, and git-quoted paths; Gate 3 omits `@ts-expect-error`, `#![allow(...)]`, `#[expect(...)]`, `#![expect(...)]`, `#[cfg_attr(..., allow(...))]`, `@Suppress(...)`, `@file:Suppress(...)`, whitespace-padded annotations/pragmas (`#[ allow(...) ]`, `# pragma warning disable`, `@SuppressWarnings (...)`), `#nullable disable`, `eslint-disable`, `eslint-disable-line`, `biome-ignore`, `/* nolint */`, `# ruff: noqa`, `# pyright: ignore`, `# mypy: ignore-errors`, MSVC `#pragma warning(disable: ...)`, test-skip decorators (`@pytest.mark.skip`), and skips any added line beginning with `++`.
- **Evidence:** Verified in [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L530-L666) and empirically reproduced — every bypass below returned `status: "PASSED"`:
  - **Gate 1 (`L543-L572`):**
    1. `git diff --no-prefix` / `diff.noprefix = true` diff modifying `tests/test_auth.py` returned `status: "PASSED", modified_files: []` (0 files detected because `L543` only matches `--- a/` and `+++ b/`), and Gate 3 (`L638`) reported `"file": "unknown"`.
    2. Test conventions: `test_auth.py` (cited in [`verification_and_safeguards.md`](docs/agent_architecture/verification_and_safeguards.md#L83)), `MyApp.Tests/AuthTests.cs`, and `src/__tests__/auth.ts`.
    3. Standalone lint/typecheck/test/Python/CI/container configs: `tsconfig.json`, `ruff.toml`, `.eslintrc.json`, `pytest.ini`, `.golangci.yml`, `requirements.txt`, `.github/workflows/ci.yml`, and `Dockerfile`.
    4. Diff structures: pure renames (`rename from`/`rename to`), binary diffs (`Binary files ... differ`), and C-quoted non-ASCII paths. *(See also `[MED-16]` #2 for mode-only bypass and content-line header spoofing.)*
  - **Gate 3 (`L615-L659`):** `// @ts-expect-error` (mandated at [`verification_and_safeguards.md`](docs/agent_architecture/verification_and_safeguards.md#L135)), `#![allow(dead_code)]`, `#[expect(dead_code)]`, `#![expect(dead_code)]`, `#[cfg_attr(all(), allow(unused))]`, `#[ allow(unused) ]`, `@Suppress("UNCHECKED_CAST")`, `@file:Suppress("UNUSED")`, `@SuppressWarnings ("unchecked")`, `# pragma warning disable`, `#nullable disable`, `// eslint-disable`, `// eslint-disable-line`, `// biome-ignore`, `/* nolint */`, `+++counter; // @ts-ignore`, `# ruff: noqa`, `# pyright: ignore`, `# mypy: ignore-errors`, MSVC `#pragma warning(disable: 4996)`, and `@pytest.mark.skip`.
- **Fix-vs-Retain Analysis:** Small, surgical hardening with negligible downside. Parse `diff --git` (supporting `a/`/`b/`, `--no-prefix`, and custom prefixes), `rename from`/`rename to`, `Binary files`, mode changes, and C-quoted git paths; add `(^|/)__tests__/`, `(^|/)test_[^/]+$`, and `\.tests?/`/`Tests?\.(cs|java|kt)$` carefully to avoid false positives (e.g., `contest.py`); expand `forbidden_build_patterns` to cover standalone lint/typecheck/test/Python/CI/container configs (`tsconfig.json`, `ruff.toml`/`.ruff.toml`, `.eslintrc*`/`eslint.config.*`, `biome.json`, `mypy.ini`, `pyrightconfig.json`, `pytest.ini`, `jest.config.*`, `vitest.config.*`, `.golangci.yml`, `requirements*.txt`, `setup.cfg`, `setup.py`, `uv.lock`, `poetry.lock`, `*.sln`, `*.vbproj`, `settings.gradle(.kts)`, `.github/workflows/*`, `Dockerfile*`); add missing Gate 3 patterns (allowing optional whitespace after `#` and before `(`) and track hunk state instead of `not line.startswith("+++")`.
- **Recommendation:** `Fix`

#### `[HIGH-05]` Cross-Tree JSON Schema Drift & `RawAuditReport` Contract Mismatch
- **Summary:** `.opencode/agents/` diverges from `agents/` and `workflow/roles/` on 5 of 8 roles (breaking Planner `target_finding_id` vs. `finding_id`, breaking Verifier missing `acceptance_criteria`, plus extra optional fields in Auditor/Synthesizer/Implementer); `SKILL.md:106` and `agents/orchestrator.agent.md:82` emit incompatible `raw_findings`/`synthesis_metadata` for 1-Auditor promotion.
- **Evidence:** Programmatic recursive JSON Schema diff across all 8 roles × 3 trees confirms:
  - `agents/` == `workflow/roles/` on all 8 roles (`orchestrator`, `sub-orchestrator`, `auditor`, `auditor-synthesizer`, `verifier`, `planner`, `implementer`, `reviewer`).
  - `orchestrator`, `reviewer`, and `sub-orchestrator` match 100% across all 3 trees.
  - Exact `.opencode/agents/` divergences: `planner.md` replaces `"finding_id"` with `"target_finding_id"` in `properties` and `required` (with `"additionalProperties": false`); `verifier.md` omits `"acceptance_criteria"` from `properties` and `required`; `auditor.md` and `auditor-synthesizer.md` add optional `"source_auditors"`; `implementer.md` adds optional `"work_unit_id"`.
  - [`SKILL.md`](skills/verify-and-fix/SKILL.md#L106) and [`agents/orchestrator.agent.md`](agents/orchestrator.agent.md#L82) instruct wrapping 1-auditor output in `"raw_findings"` + `"synthesis_metadata"`, contradicting [`workflow/roles/auditor_synthesizer.md`](workflow/roles/auditor_synthesizer.md#L80-L129) (`"findings"` + `"auditors_reporting"`, `"additionalProperties": false`).
- **Fix-vs-Retain Analysis:** Straightforward reconciliation with zero downside; lock permanently with a schema-parity unit test (`[HIGH-02]`).
- **Recommendation:** `Fix`

#### `[HIGH-06]` Gate 1 `.agent_harness/` Whitelist Is Completely Broken by `.lstrip("./")`
- **Summary:** `norm_f = f.lstrip("./")` strips the leading `.` from `.agent_harness/...`, making `norm_f.startswith(".agent_harness/")` permanently `False`; path checking also lacks `posixpath.normpath` traversal normalization.
- **Evidence:** Verified at [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L575-L581) and empirically reproduced: both `.agent_harness/reproduce_F1.py` (with `allowed_files=["src/app.py"]`) and `.agent_harness/reproduce_test.py` (no `allowed_files`) returned `status: "REJECTED"`.
- **Fix-vs-Retain Analysis:** Trivial fix (`posixpath.normpath` + stripping exact leading `./` prefixes via regex) with zero downside.
- **Recommendation:** `Fix`

#### `[HIGH-07]` Sub-Orchestrator Role Bypasses Automated Gates 1–3 and Stage 3 (`tc`/Planner) Across All 3 Agent Trees
- **Summary:** None of the 3 `sub-orchestrator` definitions invoke `check-boundary`, `test-integrity`, `check-suppressions`, `tc`/Planner, `partition-units`, or Gate 4 CDATA prompt wrappers, skipping deterministic safeguards on large multi-domain runs.
- **Evidence:** Direct inspection of [`agents/sub-orchestrator.agent.md`](agents/sub-orchestrator.agent.md#L45-L51), [`.opencode/agents/sub-orchestrator.md`](.opencode/agents/sub-orchestrator.md#L36-L42), and [`workflow/roles/sub_orchestrator.md`](workflow/roles/sub_orchestrator.md#L29-L34) shows they jump directly from Implementer dispatch to Reviewer dispatch, contradicting [`agents/orchestrator.agent.md`](agents/orchestrator.agent.md#L109-L110) and [`safeguards_and_gates.md`](workflow/protocols/safeguards_and_gates.md#L4).
- **Fix-vs-Retain Analysis:** Prompt/spec alignment across 3 files with zero downside (best paired with `[ROAD-02]` `execution_receipt`).
- **Recommendation:** `Fix`

#### `[HIGH-08]` Gate 2 (`get_test_file_checksums`) Misses CamelCase Tests, Drops `"bin/"`/`"obj/"` Substrings, and Lacks UTF-8 Decoding
- **Summary:** `git ls-files -- *test* *spec*` is case-sensitive (missing `MyApp.Tests/AuthTests.cs`), substring filtering drops `src/cabin/test_seat.py`, and `subprocess.run` lacks `encoding="utf-8", errors="replace"`.
- **Evidence:** Verified at [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L436-L459) and empirically reproduced in a temp Git repo containing `tests_lower.py`, `src/cabin/test_seat.py`, and `MyApp.Tests/AuthTests.cs`: `get_test_file_checksums()` returned only `['tests_lower.py']`. *(See also `[MED-17]` #2 for silent omission of non-ASCII test filenames via `core.quotepath`.)*
- **Fix-vs-Retain Analysis:** Small, clean fix (`-c core.quotepath=false`, `:(icase)*test*` / `:(icase)*spec*`, path-segment matching via `set(norm_path.split("/")) & EXCLUDED_DIRS`, and UTF-8 decoding) with zero downside.
- **Recommendation:** `Fix`

#### `[HIGH-09]` Orchestrator Runbooks Omit `--allowed-files` in Gate 1 and Run Gate 2 `test-integrity` Against Root Instead of the Worktree
- **Summary:** All three orchestrator runbooks invoke `check-boundary` without `--allowed-files` and run `test-integrity` without targeting `.worktrees/feature-<id>`.
- **Evidence:** Verified across all three runbooks at Step 6 Gate 1–2: [`SKILL.md`](skills/verify-and-fix/SKILL.md#L160-L167), [`agents/orchestrator.agent.md`](agents/orchestrator.agent.md#L191-L198), and [`.opencode/agents/orchestrator.md`](.opencode/agents/orchestrator.md#L181-L188). Gate 1 omits `--allowed-files`, leaving [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L596-L597) dormant, and Gate 2 executes in the unmodified root working tree instead of the Implementer's worktree.
- **Fix-vs-Retain Analysis:** Add `--repo-dir` / `--cwd` to `test-integrity` (and `git -C`) and update Gate 1–2 command templates across all orchestrator runbooks; low effort, zero downside.
- **Recommendation:** `Fix`

#### `[HIGH-10]` Integration Branch Lifecycle, Uninitialized `$iteration_start_head`, & Multi-Iteration `HEAD` Drift
- **Summary:** `setup-workspace.*` creates `workflow/candidate-fixes` without checking it out; Step 7 commits approved patches to `workflow/candidate-fixes`, yet Step 8 diffs against `HEAD` using an uninitialized `$iteration_start_head` variable, and Step 3/Step 5/Sub-Orchestrator branch worktrees from `HEAD`.
- **Evidence:** Verified at [`setup-workspace.ps1`](skills/verify-and-fix/scripts/setup-workspace.ps1#L66), [`setup-workspace.sh`](skills/verify-and-fix/scripts/setup-workspace.sh#L46), Step 7 ([`SKILL.md`](skills/verify-and-fix/SKILL.md#L210), [`agents/orchestrator.agent.md`](agents/orchestrator.agent.md#L242), [`.opencode/agents/orchestrator.md`](.opencode/agents/orchestrator.md#L232)), Step 8 ([`SKILL.md`](skills/verify-and-fix/SKILL.md#L217), [`agents/orchestrator.agent.md`](agents/orchestrator.agent.md#L248), [`.opencode/agents/orchestrator.md`](.opencode/agents/orchestrator.md#L238)), and worktree creation (`SKILL.md#L118,L149`, `agents/orchestrator.agent.md#L96,L183`, `.opencode/agents/orchestrator.md#L87,L173`, `agents/sub-orchestrator.agent.md#L47`, `.opencode/agents/sub-orchestrator.md#L38`, `workflow/roles/sub_orchestrator.md#L30`). Cross-repo scan confirms `$iteration_start_head` appears exclusively at those 3 Step 8 lines and is never initialized or persisted in Step 1 or `setup-workspace.*`.
- **Fix-vs-Retain Analysis:** High impact if retained (breaks multi-iteration convergence, sequential DAG work units, and oscillation detection on every run where root stays on `main`). Low-risk command template updates across `SKILL.md`, `orchestrator`, and `sub-orchestrator` files: record `iteration_start_head` (from `git rev-parse workflow/candidate-fixes` / `.workflow_state.json`) at the start of every iteration, branch all worktrees from `workflow/candidate-fixes`, diff `$iteration_start_head..workflow/candidate-fixes` in Step 8, and index/verify against an integration worktree without ever mutating `main`.
- **Recommendation:** `Fix`

#### `[HIGH-11]` Gate 2 (`test-integrity`) Fails Open with Exit Code `0` on `git ls-files` Errors & Misses Untracked Test Files
- **Summary:** On `git ls-files` errors, `test-integrity --baseline` returns an error JSON dict without `"tampered": True` and exits `0`; empty `{}` baseline skips verification; `git ls-files` misses newly added untracked test files.
- **Evidence:** Verified at [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L437-L442), [L462](skills/verify-and-fix/scripts/decision_engine.py#L462), [L1357-L1360](skills/verify-and-fix/scripts/decision_engine.py#L1357-L1360), and [L1547](skills/verify-and-fix/scripts/decision_engine.py#L1547). Empirically reproduced in a non-Git temp directory: `decision_engine.py test-integrity --baseline base.json` printed `{"error": "Failed to list test files: ...", "checksums": {}}` and exited with **`returncode: 0`**.
- **Fix-vs-Retain Analysis:** Small, surgical fix with zero downside: fail closed (`sys.exit(2)` + `"status": "ERROR"`) whenever `"error"` is present, check `if baseline_data is not None:`, and consider `--cached --others --exclude-standard` for untracked test-file detection.
- **Recommendation:** `Fix`

#### `[HIGH-12]` Hardcoded CWD-Relative Plugin Script Paths Break Every External Repository Installation
- **Summary:** 44 CWD-relative CLI references + 4 broken Markdown links (`48` total matches) across `SKILL.md`, `agents/`, `.opencode/agents/`, `workflow/`, and `references/` invoke `skills/verify-and-fix/scripts/...` relative to the target repository's CWD, failing whenever the plugin is installed globally or in another repo; `SKILL.md:54-57` also passes CWD-relative `agents/orchestrator.agent.md` prompt paths; `.opencode/plugins/verify-and-fix.js` computes `pluginRootDir` (`L15`) yet never injects it into `OPENCODE_TOOL_MAPPING` or skill content.
- **Evidence:** Programmatic scan across the 8 operational files: [`SKILL.md`](skills/verify-and-fix/SKILL.md#L49-L232) (`14` CLI invocations + `4` broken Markdown links at `L78` × 2, `L212` × 2 = `18`, plus `agents/orchestrator.agent.md` prompt paths at `L54-L57`), [`agents/orchestrator.agent.md`](agents/orchestrator.agent.md#L56-L257) (`12`), [`.opencode/agents/orchestrator.md`](.opencode/agents/orchestrator.md#L54-L247) (`12`), [`agents/auditor.agent.md`](agents/auditor.agent.md#L32-L46) (`2`), [`.opencode/agents/auditor.md`](.opencode/agents/auditor.md#L47) (`1`), [`workflow/roles/auditor.md`](workflow/roles/auditor.md#L11) (`1`), [`antigravity-tools.md`](skills/verify-and-fix/references/antigravity-tools.md#L14) (`1`), and [`decision_logic.md`](workflow/protocols/decision_logic.md#L91) (`1`); plus [`.opencode/plugins/verify-and-fix.js`](.opencode/plugins/verify-and-fix.js#L15-L16), [L47-L55](.opencode/plugins/verify-and-fix.js#L47-L55), and [L68-L76](.opencode/plugins/verify-and-fix.js#L68-L76).
- **Fix-vs-Retain Analysis:**
  - *Impact if retained:* Every real-world execution on an external target repository fails out-of-the-box with `FileNotFoundError` / `can't open file` unless the LLM ad-hoc searches the filesystem to locate the installed plugin directory (wasting turns and breaking determinism).
  - *Cost & risk of fixing:* Low complexity and low risk: introduce a `<PLUGIN_ROOT>` resolution convention in Layer 1 of `SKILL.md` (deriving `PLUGIN_ROOT` from the loaded `SKILL.md` path or harness-injected root such as `${CLAUDE_PLUGIN_ROOT}`), pass `<PLUGIN_ROOT>` into spawned Orchestrator/Auditor prompts, and inject `pluginRootDir` directly into `OPENCODE_TOOL_MAPPING` / transformed skill content in `.opencode/plugins/verify-and-fix.js`.
- **Recommendation:** `Fix`

#### `[HIGH-13]` Destructive Verifier Rollback Command in `.opencode/agents/verifier.md:34` Omits `--exclude=.worktrees` and `git worktree prune`
- **Summary:** OpenCode Verifier's mandatory rollback command omits `--exclude=.worktrees` and `&& git worktree prune`, violating `AGENTS.md#L51` and risking deletion of sibling `.worktrees/verify-*` directories during parallel verification.
- **Evidence:** [`.opencode/agents/verifier.md`](.opencode/agents/verifier.md#L34) runs `git reset --hard HEAD && git clean -fdx --exclude=.agent_harness --exclude=.workflow_state.json`, omitting `--exclude=.worktrees && git worktree prune` required by [`AGENTS.md`](AGENTS.md#L51), [`rules/AGENTS.md`](rules/AGENTS.md#L51), [`agents/verifier.agent.md`](agents/verifier.agent.md#L37), and [`workflow/roles/verifier.md`](workflow/roles/verifier.md#L28) & [L45](workflow/roles/verifier.md#L45).
- **Fix-vs-Retain Analysis:** Trivial one-line fix with zero downside.
- **Recommendation:** `Fix`

#### `[HIGH-14]` Direct `@orchestrator` Invocation Bypasses Workspace Setup & Worktree Cleanup Entirely
- **Summary:** Direct `@orchestrator` invocation (enabled via `user-invokable: true` / `mode: primary`) omits `setup-workspace.*` in Step 1 and worktree pruning in Step 7, leaving `workflow/candidate-fixes` uncreated, `.workflow_state.json` uninitialized, `.agent_harness/` absent before Step 1 redirection, and `.worktrees/*` leaked.
- **Evidence:**
  - Direct invocation advertised/enabled at [`README.md`](README.md#L94), [`agents/orchestrator.agent.md`](agents/orchestrator.agent.md#L7), and [`.opencode/agents/orchestrator.md`](.opencode/agents/orchestrator.md#L3).
  - [`SKILL.md`](skills/verify-and-fix/SKILL.md#L48-L50), [L78](skills/verify-and-fix/SKILL.md#L78), and [L212](skills/verify-and-fix/SKILL.md#L212) invoke `setup-workspace.*` and `clean-workspace.*`.
  - [`agents/orchestrator.agent.md`](agents/orchestrator.agent.md#L47-L65) & [L239-L243](agents/orchestrator.agent.md#L239-L243), and [`.opencode/agents/orchestrator.md`](.opencode/agents/orchestrator.md#L45-L60) & [L229-L233](.opencode/agents/orchestrator.md#L229-L233) omit both `setup-workspace.*` and worktree cleanup completely.
- **Fix-vs-Retain Analysis:**
  - *Impact if retained:* Any user invoking `@orchestrator` directly in OpenCode or Antigravity hits missing-branch integration errors, disabled oscillation tracking, and orphaned worktrees.
  - *Cost & risk of fixing:* Trivial prompt alignment in the two orchestrator agent files (ensure idempotent `<PLUGIN_ROOT>/scripts/setup-workspace.*` in Step 1 and safe worktree pruning in Step 7); zero downside.
- **Recommendation:** `Fix`

#### `[HIGH-15]` `partition_work_units` Path-Normalization, Partial/Empty Write-Lock Bypass, & Null-Field/Non-List Crashes
- **Summary:** `partition_work_units` does not normalize `./` or `..` segments on `target_files`, explicit `"exclusive_write": []` or partial `exclusive_write` lists bypass fallback locking from `target_symbols`, null fields (`symbol_reservation_locks`, `target_files`, `target_symbols`, `dependencies`, `shared_read`) raise unhandled `AttributeError`/`TypeError`, and passing a JSON object without `"work_units"` crashes by iterating dict keys.
- **Evidence:**
  - [`skills/verify-and-fix/scripts/decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L179-L191), [L265-L282](skills/verify-and-fix/scripts/decision_engine.py#L265-L282), & [L1330-L1338](skills/verify-and-fix/scripts/decision_engine.py#L1330-L1338).
  - **Empirical reproduction:**
    - `partition_work_units([{"unit_id": "U1", "target_files": ["./a.py"], "target_symbols": ["f"]}, {"unit_id": "U2", "target_files": ["a.py"], "target_symbols": ["g"]}])` returned `valid: True, total_stages: 1, mode: "PARALLEL", work_unit_ids: ["U1", "U2"]`.
    - Both `"exclusive_write": []` (shared `target_symbols: ["f"]`) and partial `"exclusive_write": ["f"]` (with `target_symbols: ["f", "g"]` vs. `U2` targeting `"g"`) returned `valid: True, total_stages: 1, mode: "PARALLEL"`.
    - `"symbol_reservation_locks": null` raised `AttributeError: 'NoneType' object has no attribute 'get'`; `"target_files": null`, `"target_symbols": null`, `"dependencies": null`, and `"shared_read": null` each raised `TypeError: 'NoneType' object is not iterable`; and `partition-units --units-json '{"foo": 1}'` exited `1` with `AttributeError: 'str' object has no attribute 'get'`.
- **Fix-vs-Retain Analysis:** Small, surgical fix (`posixpath.normpath` + stripping leading `./` on `target_files`, always unioning `target_symbols` into `exclusive_write` or rejecting omissions, validating `isinstance(units, list)` and each element `isinstance(unit, dict)`, and using `(unit.get(...) or [])` / `(unit.get("symbol_reservation_locks") or {})`) with zero downside.
- **Recommendation:** `Fix`

#### `[HIGH-16]` Commit / Diff Review Mode (`COMMIT_RANGE`) Is Unimplemented in `decision_engine.py` and Fails at Step 1 Across All Orchestrator Runbooks
- **Summary:** Commit / Diff Review Mode (`git diff <base>..<head>`) is advertised as one of the plugin's three headline operational scope modes, yet `decision_engine.py ast-index` only accepts a single filesystem `--path` and fails immediately at Step 1 when given a commit range.
- **Evidence:**
  - Headline mode advertised at [`AGENTS.md:15`](AGENTS.md#L15), [`rules/AGENTS.md:15`](rules/AGENTS.md#L15), [`README.md:11`](README.md#L11), [`workflow.md:16`](workflow.md#L16), [`SKILL.md:46,75`](skills/verify-and-fix/SKILL.md#L46-L75), [`agents/orchestrator.agent.md:51`](agents/orchestrator.agent.md#L51), [`.opencode/agents/orchestrator.md:49`](.opencode/agents/orchestrator.md#L49), and [`decision_logic.md:8`](workflow/protocols/decision_logic.md#L8) (*"Commit range (`git diff A..B`) analyzed; analysis restricted to modified AST nodes and direct callers"*).
  - Step 1 in [`SKILL.md:82`](skills/verify-and-fix/SKILL.md#L82), [`agents/orchestrator.agent.md:56`](agents/orchestrator.agent.md#L56), and [`.opencode/agents/orchestrator.md:54`](.opencode/agents/orchestrator.md#L54) unconditionally invokes `python skills/verify-and-fix/scripts/decision_engine.py ast-index --path <target_scope> --max-tokens 1024`.
  - [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L1009-L1026) & [L1238-L1243](skills/verify-and-fix/scripts/decision_engine.py#L1238-L1243) only checks `os.path.isfile(target_path)` / `os.path.isdir(target_path)` and never exposes `--commit-range`, `--git-diff`, or `--files` (nor wires `active_seed_files` at `L868, L911-912`).
  - **Empirical reproduction:** Running `decision_engine.py ast-index --path main..HEAD` returned `{"status": "ERROR", "message": "Target path does not exist: main..HEAD", "partition_scope": "main..HEAD", "symbols": []}` with exit code `0`, and `--format markdown` silently printed `"\n"` with `returncode: 0` and empty `stderr` (per `[LOW-08]`).
- **Fix-vs-Retain Analysis:**
  - *Impact if retained:* One of the plugin's three core execution modes fails out-of-the-box on its first deterministic tool call, forcing the Orchestrator LLM to improvise ad-hoc git commands and forfeiting deterministic AST pre-indexing, PageRank seeding on changed files, and caller-graph scoping.
  - *Cost & risk of fixing:* Low complexity and negligible risk: add `--commit-range <base..head>` (and/or `--files <f1> ...`) to `ast-index` in `decision_engine.py` that resolves changed files via `git diff --name-only --diff-filter=ACMR <range>`, indexes affected scopes while wiring `active_seed_files` so modified files and their direct callers rank first, and document the Commit / Diff Mode command in Step 1 of `SKILL.md` and orchestrator agent files.
- **Recommendation:** `Fix`

---

### 2.3 Medium-Priority Findings

#### `[MED-01]` Hardcoded Machine-Specific Absolute Paths in 11 Markdown Files (171 Occurrences across 102 Lines)
- **Summary:** 11 Markdown files embed `171` hardcoded `file:///C:/Users/<user>/Desktop/workflow-setup/...` links across `102` lines, breaking navigation on every other machine and leaking a local workstation username in a public MIT repository.
- **Evidence:** Programmatic scan verified exact per-file counts across all 11 files (`ARCHITECTURAL_RECOMMENDATIONS.md`: 53/43, `workflow.md`: 26/15, `docs/research_dossiers/README.md`: 21/6, 4 dossier files: 12 each across 6/6/8/6 lines, `swe_bench_verified...md`: 11/5, `cognitive_memory...md`: 10/5, `decision_logic.md`: 1/1, `workflow/roles/orchestrator.md`: 1/1; total = 171 occurrences on 102 lines).
- **Fix-vs-Retain Analysis:** Mechanical replacement with repo-relative paths; zero downside.
- **Recommendation:** `Fix`

#### `[MED-02]` Soft Prompt-Level Read-Only Boundary on Auditor Agent (Both Antigravity and OpenCode)
- **Summary:** Both Antigravity (`enable_write_tools: true`) and OpenCode (`shell: true`, `bash: true`) grant shell execution to the Auditor so it can invoke `decision_engine.py ast-query`, making its read-only posture prompt-enforced rather than hard-sandboxed.
- **Evidence:** Verified at [`agents/auditor.agent.md`](agents/auditor.agent.md#L10) (`enable_write_tools: true`, prompt rule at [L32](agents/auditor.agent.md#L32)) and [`.opencode/agents/auditor.md`](.opencode/agents/auditor.md#L8-L12) (`shell: true`, `bash: true` alongside `edit/patch/write: false`).
- **Fix-vs-Retain Analysis:**
  - *Impact if retained:* A compromised or misbehaving Auditor could theoretically write via shell redirection despite prompt constraints (mitigated because Orchestrator owns git/worktrees).
  - *Cost & risk of fixing:* Building and maintaining a cross-harness read-only MCP server across 5 harnesses adds high deployment friction; revoking shell access breaks `ast-query`. Documenting the prompt-level enforcement honestly in `AGENTS.md` and `workflow/roles/auditor.md` has zero downside.
- **Recommendation:** `Retain As-Is` (runtime tool config) / `Fix` (documentation honesty).

#### `[MED-03]` C# Indexer Runtime Coupling (`SelfContained=false` + `.NET 10`) vs. Zero-Dependency Claims
- **Summary:** `ast-indexer-csharp` is published framework-dependent against `.NET 10.0` (`SelfContained=false`), contradicting *"zero runtime dependencies"* claims in documentation.
- **Evidence:** Embedded `runtimeconfig` inside `skills/verify-and-fix/bin/windows-amd64/ast-indexer-csharp.exe` specifies `"tfm": "net10.0"`, `"name": "Microsoft.NETCore.App"`, `"version": "10.0.0"`. Confirmed [`indexers/csharp/indexer.cs`](indexers/csharp/indexer.cs#L1-L2), [`build-indexers.ps1`](indexers/build-indexers.ps1#L138), [`build-indexers.sh`](indexers/build-indexers.sh#L117), [`antigravity-tools.md`](skills/verify-and-fix/references/antigravity-tools.md#L23), and [`decision_logic.md`](workflow/protocols/decision_logic.md#L160).
- **Fix-vs-Retain Analysis:**
  - *Impact if retained:* C# indexing silently fails on machines without `.NET 10` (and poisons cache per `[MED-12]`); docs mislead users.
  - *Cost & risk of fixing:* Flipping `SelfContained=true` would bloat each C# binary from ~17 MiB to ~70–90 MiB (~450+ MiB across 6 platforms) — unacceptable. Document `.NET 10` runtime requirement immediately; optionally migrate `indexer.cs` to `tree-sitter-c-sharp` in Rust (~3–4 MiB, true zero runtime) long-term since `indexer.cs` only walks syntax trees without semantic compilation.
- **Recommendation:** `Fix` (documentation immediately) / `Retain As-Is` (`SelfContained=false` until/unless migrating to Tree-sitter C#).

#### `[MED-04]` `build-indexers.ps1` Conflates Target `$Platform` with Host OS & Leaks Go Env Vars
- **Summary:** `$IsWin` tracks target `$Platform` but is reused for host tool paths (`kotlinc.bat`, `esbuild.cmd`), breaking cross-platform builds from Windows; `$env:GOOS`/`$env:GOARCH` are mutated without restoration.
- **Evidence:** Verified in [`indexers/build-indexers.ps1`](indexers/build-indexers.ps1#L28) (`$IsWin = $Platform.StartsWith("windows")`), [L92-L93](indexers/build-indexers.ps1#L92-L93) (no save/restore in `finally`), and [L157, L168, L193](indexers/build-indexers.ps1#L156-L198). *(See also `[LOW-10]` for the same leak on `$env:JAVA_HOME`/`$env:PATH` at L149–L150.)*
- **Fix-vs-Retain Analysis:** Trivial fix (use `$IsWindows` for host commands; restore `$env:GOOS`/`$env:GOARCH` in `finally`) with zero downside.
- **Recommendation:** `Fix`

#### `[MED-05]` Logic & Contract Bugs in `decision_engine.py`
- **Summary:** Five distinct logic bugs in `decision_engine.py`: (1) `canonicalize_diff` retains indented comments and drops `#include`/`*ptr`/`#[derive(...)]`, (2) `symbol_by_name`/`idx_by_name` collide across files, (3) `calculate_auditor_pool` is non-monotonic (`(10,1) -> 4` vs. `(10,2) -> 2`), (4) `query_ast_index` converts `ERROR` into `SUCCESS` with `0` matches, and (5) `partition_work_units` accepts duplicate `unit_id`s while `eval` (`test-integrity`) exits `0` instead of `2` on tampering.
- **Evidence:** Verified in [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py) (`L384-387`, `L870/903`, `L45-59`, `L1124-1159`, `L215`, `L1498-1502` vs. `L1358-1360`) and empirically reproduced:
  - `canonicalize_diff` output `'+++ b/a.c\n@@\n+# indented comment'` (retaining indented comment and dropping `#include`, `*ptr`, `#[derive(Debug)]`).
  - `calculate_auditor_pool(10, 1)["n_auditors"] == 4` vs. `(10, 2) == 2`.
  - `query_ast_index("does_not_exist_xyz_999")` returned `status: "SUCCESS", match_count: 0`.
  - `partition_work_units` accepted duplicate `"U1"` with `valid: True, work_unit_ids: ['U1', 'U1']`.
- **Fix-vs-Retain Analysis:** All 5 fixes are small, surgical, and have negligible downside (for #3, either enforce monotonicity or document the 4-lens override explicitly across `decision_logic.md`, `SKILL.md`, and docstring).
- **Recommendation:** `Fix`

#### `[MED-06]` Language Indexer Fidelity Bugs & Doc Misrepresentation (Kotlin, C#, Rust)
- **Summary:** (1) Kotlin indexer is a regex + brace-counter misdescribed as *"Native Kotlin AST Parser"*, absorbs subsequent functions after single-expression `fun`, uses `\n`-only annotation matching that breaks on Windows CRLF, omits `companion object` declarations, and truncates signatures on nested `)` in higher-order types/default calls; (2) C# drops single-line XML `<summary>` comments, omits constructors, and misses `do`/`catch`/`switch`-expression/`case`-pattern complexity; (3) Rust omits inline `mod` blocks, trait methods (`TraitItem::Fn`), and `for` loops in cyclomatic complexity.
- **Evidence:** Verified in [`indexers/kotlin/indexer.kt`](indexers/kotlin/indexer.kt#L136-L297), [`antigravity-tools.md`](skills/verify-and-fix/references/antigravity-tools.md#L35), [`indexers/csharp/indexer.cs`](indexers/csharp/indexer.cs#L131-L132), [L182-L206](indexers/csharp/indexer.cs#L182-L206), & [L226](indexers/csharp/indexer.cs#L226), and [`indexers/rust/indexer.rs`](indexers/rust/indexer.rs#L135-L187), [L221](indexers/rust/indexer.rs#L221), & [L256-L270](indexers/rust/indexer.rs#L256-L270), and empirically reproduced:
  - Kotlin: `oneLiner` absorbed `second` (`callees: ['helper', 'oneLiner', 'second']`); `@JvmStatic\r\nfun annotated()` emitted `line_range: [2, 4], signature: 'fun annotated()'` vs. `[1, 4], '@JvmStatic\nfun annotated()'` on LF; `companion object` was never indexed (`companion` missing from `typeRegex`); and `([^)]*)` truncated `fun higherOrder(cb: (Int) -> Unit)` to `"fun higherOrder(cb: (Int)"` and `fun withDefault(items: List<String> = emptyList())` to `"fun withDefault(items: List<String> = emptyList()"`.
  - C#: single-line `/// <summary>Single line summary</summary>` returned `docstring: None`; `public Svc() {}` constructor was omitted; and `CalculateComplexity` omitted `DoStatementSyntax`, `CatchClauseSyntax`, `SwitchExpressionArmSyntax`, and `CasePatternSwitchLabelSyntax` (reporting `cyclomatic_complexity: 1` for a method containing a 3-arm `switch` expression, `do-while` loop, and `try/catch`).
  - Rust: `for` loop reported `cyclomatic_complexity: 1`; `mod inner { pub fn inside_mod() {} }` was omitted; `pub trait T { fn def_m(&self) { if true {} } }` emitted only `[('T', 'trait', 1)]`.
- **Fix-vs-Retain Analysis:** C# XML doc/constructor/complexity cases and Rust `Item::Mod`/`Item::Trait` methods/`visit_expr_for_loop` are small, clean fixes with zero downside. For Kotlin, fix single-expression detection, `\r?\n` annotation matching, `companion object`, and balanced-paren parameter scanning, and document honestly as regex-based (defer a full Tree-sitter Kotlin rewrite unless Kotlin repos are primary targets).
- **Recommendation:** `Fix`

#### `[MED-07]` Contradictory Antigravity `Workspace` Mode (`"branch"` vs. `"inherit"`) in `SKILL.md`
- **Summary:** `SKILL.md:241` instructs `Workspace: "branch"`, contradicting `Workspace: "inherit"` in Steps 2–6 (`L56, L120, L152, L172`) and `ARCHITECTURAL_RECOMMENDATIONS.md:400`, isolating subagents from untracked `.agent_harness/` scripts and `.worktrees/`.
- **Evidence:** Verified at [`SKILL.md`](skills/verify-and-fix/SKILL.md#L241) (`Workspace: "branch"`) vs. [L56](skills/verify-and-fix/SKILL.md#L56), [L120](skills/verify-and-fix/SKILL.md#L120), [L152](skills/verify-and-fix/SKILL.md#L152), [L172](skills/verify-and-fix/SKILL.md#L172) (`Workspace: "inherit"`), [`ARCHITECTURAL_RECOMMENDATIONS.md`](ARCHITECTURAL_RECOMMENDATIONS.md#L400), and [`.gitignore`](.gitignore#L9-L11).
- **Fix-vs-Retain Analysis:** One-line doc alignment in `SKILL.md:241` to `"inherit"` with zero downside.
- **Recommendation:** `Fix`

#### `[MED-08]` Non-Atomic AST Cache Writes Create Race Conditions Under Parallel Auditors
- **Summary:** `build_ast_index` comments `# Atomically write to cache_dir` but directly opens and streams `json.dump` to `cache_file` in place.
- **Evidence:** Verified at [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L1099-L1106).
- **Fix-vs-Retain Analysis:** Trivial 4-line temp-file + `os.replace()` fix with zero downside.
- **Recommendation:** `Fix`

#### `[MED-09]` Additional AST Indexer Fidelity Bugs (Go, TypeScript/JS, Python, C/C++, Kotlin, C#)
- **Summary:** (1) Go `exprToString` emits `*ast.ArrayType`/`**ast.IndexExpr` reflection names and skips `*_test.go`; (2) TS/JS truncates destructured signatures via `.split('{')[0]` and leaks inner arrow functions inside `VariableStatement` outer arrows (not `FunctionDeclaration`); (3) Python omits nested classes and conditional defs; (4) C/C++ omits header prototypes, pure virtuals, and anonymous C `typedef struct`/`enum` types, and truncates brace-initialized default arguments via `find('{')`; (5) Kotlin `extractCallees` pollutes every function with its own name; (6) C# `.Replace("*", "")` deletes asterisks in XML docs and omits properties.
- **Evidence:** Verified in source (`indexer.go:65, 179-180, 204-215`, `indexer.js:232-291`, `indexer.py:80`, `indexers/cpp/indexer.rs:146-153, 320, 357-363`, `indexers/kotlin/indexer.kt:287-297`, `indexers/csharp/indexer.cs:221`) and empirically reproduced: Go `func indexGoFile(path string) (*ast.ArrayType, error)` and `**ast.IndexExpr.Push`; TS `export function greet(` and `['arrowOuter', 'insideArrowOuter']` (while `FunctionDeclaration` emitted only `['greet']`); Python `['Outer']`; C/C++ `[('IService', 'class')]`, `void with_brace_default(int v =`, and `0` type records for `typedef struct { int x; } MyStruct;` / `typedef enum { A, B } MyEnum;`; Kotlin `callees: ['helper', 'second']`; C# `'Computes a  b'` and `Count` property omitted.
- **Fix-vs-Retain Analysis:** Go source slicing/`go/printer`, TS `node.body.getStart()` + `return` in `isVariableStatement`, C/C++ `body.start_byte()` slicing + `type_definition` parent lookup for anonymous `typedef struct`/`enum`, Python recursive visitor, Kotlin body slicing past signature, and C# leading-asterisk regex are small, clean fixes. For C/C++ header declarations and C# properties, either implement them or update [`decision_logic.md`](workflow/protocols/decision_logic.md#L162-L165) if intentionally omitted to save token budget.
- **Recommendation:** `Fix`

#### `[MED-10]` Workspace Script Bugs: `setup-workspace.sh` Misleading `ALLOW_DIRTY=true`, Blind `.worktrees/*` Wipe, and Hardcoded `main` Fallback
- **Summary:** `setup-workspace.sh` reads positional `$2` but prompts `pass ALLOW_DIRTY=true`; both setup scripts blindly `rm -rf` `.worktrees/*`; both clean scripts hardcode `git checkout main`.
- **Evidence:** Verified at [`setup-workspace.sh`](skills/verify-and-fix/scripts/setup-workspace.sh#L6), [L33](skills/verify-and-fix/scripts/setup-workspace.sh#L33), [L93-L101](skills/verify-and-fix/scripts/setup-workspace.sh#L93-L101), [`setup-workspace.ps1`](skills/verify-and-fix/scripts/setup-workspace.ps1#L113-L119), [`clean-workspace.ps1`](skills/verify-and-fix/scripts/clean-workspace.ps1#L103), and [`clean-workspace.sh`](skills/verify-and-fix/scripts/clean-workspace.sh#L63).
- **Fix-vs-Retain Analysis:** Small, surgical shell/PowerShell fixes with zero downside (`ALLOW_DIRTY="${ALLOW_DIRTY:-${2:-false}}"`, safe `git worktree remove` / lock awareness, dynamic default branch resolution via `git symbolic-ref`).
- **Recommendation:** `Fix`

#### `[MED-11]` `parse_anchored_editblocks` Fails on Empty `SEARCH`/`REPLACE` Blocks, Fenced Headers, and Embedded `=======` Separators
- **Summary:** The editblock regex requires newlines surrounding both `SEARCH` and `REPLACE` bodies (failing in natural marker-adjacent form while succeeding with an explicit blank line), mis-splits on embedded `=======` lines, and drops `file_path` when Markdown code fences wrap the block after a file header.
- **Evidence:** Verified at [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L669-L693) and empirically reproduced:
  - Natural marker-adjacent empty blocks fail (`<<<<<<< SEARCH\nold\n=======\n>>>>>>> REPLACE` and `<<<<<<< SEARCH\n=======\nnew\n>>>>>>> REPLACE` both return `total_blocks: 0`), whereas placing an explicit blank line inside the empty section (`=======\n\n>>>>>>> REPLACE`) returns `total_blocks: 1, replacement: ""`.
  - Embedded `=======` mis-splits at the first separator (`target: 'a', replacement: 'b\n=======\nc'`).
  - Markdown-fenced headers (``### src/app.py\n```\n<<<<<<< SEARCH\nold\n=======\nnew\n>>>>>>> REPLACE\n``` ``) fail to bridge the fence line at `L676` and emit `file_path: ""`.
- **Fix-vs-Retain Analysis:** Replacing the regex with a ~25-line line-oriented state-machine parser (skipping optional fence lines between a file header and `<<<<<<< SEARCH`) has zero downside.
- **Recommendation:** `Fix`

#### `[MED-12]` AST Cache Poisoning on Indexer Failure, Missing Runtime, or Hardcoded 30s Timeout
- **Summary:** When any language indexer fails, is missing, or exceeds the hardcoded 30s timeout, `build_ast_index` returns `"status": "SUCCESS"` and permanently caches `0`-symbol/partial output until source mtimes change.
- **Evidence:** Verified at [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L843-L857) (swallows exceptions, non-zero exit codes, and `timeout=30` at L845, returning `[]`) and [L1031-L1108](skills/verify-and-fix/scripts/decision_engine.py#L1031-L1108) (unconditionally writes `"status": "SUCCESS"` cache validated solely by source `mtime`/`size`).
- **Fix-vs-Retain Analysis:** Low-complexity fix with zero downside: propagate per-language status/errors from `run_language_specific_indexer`, skip cache writes when any indexer fails/times out, and expose a configurable `--timeout` (defaulting higher, e.g., 60–120s for batch `--dir` scans).
- **Recommendation:** `Fix`

#### `[MED-13]` Gate 1 Unconditionally Rejects Explicitly Authorized Tier 2 Build/Config Edits & Lacks Documented AST Literal/Stub Check
- **Summary:** `check_diff_boundary` rejects build/config files even when explicitly listed in `--allowed-files`, contradicting its docstring and Tier 2 policy; three spec files claim Gate 1 performs an AST literal/stub check that does not exist in code.
- **Evidence:** Verified at [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L537) & [L583-L598](skills/verify-and-fix/scripts/decision_engine.py#L583-L598) (empirically reproduced: `package.json` diff with `allowed_files=["package.json"]` returned **`status: "REJECTED"`**), contradicting [`AGENTS.md`](AGENTS.md#L39) and [`safeguards_and_gates.md`](workflow/protocols/safeguards_and_gates.md#L8). Documented-but-absent AST literal/stub check appears at [`safeguards_and_gates.md`](workflow/protocols/safeguards_and_gates.md#L10), [`workflow.md`](workflow.md#L304), and [`verification_and_safeguards.md`](docs/agent_architecture/verification_and_safeguards.md#L127).
- **Fix-vs-Retain Analysis:** Adding an explicit `--allow-build-files` flag is trivial and avoids Gate 1 deadlocks on legitimate Tier 2 edits. Implementing cross-language AST stub detection in Gate 1 has high complexity and false-positive risk on guard clauses; keep semantic stub detection in Gate 4 (Reviewer) and update Gate 1 docs accurately.
- **Recommendation:** `Fix` (add `--allow-build-files` and update Gate 1 docs) / `Retain As-Is` (keep stub detection in Gate 4).

#### `[MED-14]` Java & Kotlin Indexers Emit Invalid JSON on Control Characters (`< 0x20`), Leak `StandardJavaFileManager`, and Kotlin Omits Class Qualification & Matches Inside Block Comments/Raw Strings
- **Summary:** Both custom `escapeJson()` implementations fail to escape ASCII control chars `< 0x20`; Java leaks `StandardJavaFileManager`; Kotlin fails to qualify class member methods and matches declarations inside multiline block comments (`/* ... */`) and raw strings (`""" ... """`) (single-line `//` comments do not match).
- **Evidence:** Empirically reproduced across all four issues:
  - [`indexers/java/indexer.kt`](indexers/java/indexer.kt#L46-L55) and [`indexers/kotlin/indexer.kt`](indexers/kotlin/indexer.kt#L39-L48) only escape `\`, `"`, `\b`, `\f`, `\n`, `\r`, `\t`. With `\x1b` (ESC), both `ast-indexer-java.jar` and `ast-indexer-kotlin.jar` emitted invalid JSON (`json.loads()` failed with `Invalid control character`), causing `decision_engine.py:847` to drop 100% of that language's symbols.
  - [`indexers/java/indexer.kt`](indexers/java/indexer.kt#L97) opens `compiler.getStandardFileManager(null, null, null)` without closing it.
  - [`indexers/kotlin/indexer.kt`](indexers/kotlin/indexer.kt#L136-L211) emitted bare `symbol_name: "second"` / `"function"` for `class Foo { fun second(y: Int) { ... } }`, ignored `// fun singleLineComment()`, and falsely matched `('FakeClass', 'class')`, `('insideBlockComment', 'function')`, and `('insideString', 'function')` inside `/* ... */` and `""" ... """`.
- **Fix-vs-Retain Analysis:** Escaping any `ch.code < 0x20` as `\u00XX` and wrapping `fileManager.use { ... }` is trivial with zero downside. For Kotlin class qualification and comment/string stripping, either add lightweight lexer pre-stripping + brace-scope class tracking or document regex limitations until a Tree-sitter Kotlin upgrade.
- **Recommendation:** `Fix`

#### `[MED-15]` OpenCode Orchestrator & Plugin Parity Gaps (`orchestrator.md`/`verifier.md`/Passive Agents Tool Denials, Single-Auditor Branch, & `verify-and-fix.js` Hook Ordering)
- **Summary:** `.opencode/agents/orchestrator.md` omits `edit/patch/write: false` and the `N_auditors == 1` promotion step; `.opencode/agents/verifier.md` omits `edit/patch: false`; passive agents (`auditor-synthesizer`, `planner`, `reviewer`) omit `shell/bash: false`; `.opencode/agents/sub-orchestrator.md` and `workflow/roles/sub_orchestrator.md` copy all of `.agent_harness/` (including `ast_cache/`) into worktrees; `.opencode/plugins/verify-and-fix.js` skips `ctx.session.hook('context')` when `ctx.skill` is absent or throws, and omits standalone `orchestrator` from `OPENCODE_TOOL_MAPPING`.
- **Evidence:** Verified at [`.opencode/agents/orchestrator.md`](.opencode/agents/orchestrator.md#L4-L10) & [L75](.opencode/agents/orchestrator.md#L75), [`.opencode/agents/verifier.md`](.opencode/agents/verifier.md#L4-L9), [`.opencode/agents/auditor-synthesizer.md`](.opencode/agents/auditor-synthesizer.md#L4-L11), [`.opencode/agents/planner.md`](.opencode/agents/planner.md#L4-L11), [`.opencode/agents/reviewer.md`](.opencode/agents/reviewer.md#L4-L11), [`.opencode/agents/sub-orchestrator.md`](.opencode/agents/sub-orchestrator.md#L39), [`workflow/roles/sub_orchestrator.md`](workflow/roles/sub_orchestrator.md#L30), and [`.opencode/plugins/verify-and-fix.js`](.opencode/plugins/verify-and-fix.js#L49) & [L58-L99](.opencode/plugins/verify-and-fix.js#L58-L99) (empirically reproduced via `index.js`: `hookNoSkill: false` and `hookAfterThrow: false`).
- **Fix-vs-Retain Analysis:** Small, low-risk edits across the OpenCode agent files and `verify-and-fix.js` (isolating `ctx.session.hook` in its own `try` block and adding consistent explicit tool denials across all passive/orchestration agents) with zero downside.
- **Recommendation:** `Fix`

#### `[MED-16]` `decision_engine.py` Silent Failure, Diff-Parsing, Cache-Key, & Dead-Code Defects
- **Summary:** (1) `diff-hash --history-file <missing>` silently exits `0` with `history_length: 0`; (2) Gate 1 misses mode-only changes and false-positives on diff body lines starting with `++ b/` or `-- a/`; (3) `query_ast_index` misses caches built with non-default `--max-tokens`; (4) `active_seed_files` is unwired dead code.
- **Evidence:** Empirically reproduced against [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py):
  1. [L1309](skills/verify-and-fix/scripts/decision_engine.py#L1309): `diff-hash --diff-text "+x = 1" --history-file does_not_exist_state.json` exited `0` with empty `stderr` and `history_length: 0`.
  2. [L543](skills/verify-and-fix/scripts/decision_engine.py#L543) & [L638](skills/verify-and-fix/scripts/decision_engine.py#L638): mode-only diff (`old mode 100755` / `new mode 100644` on `tests/run.sh`) returned `status: "PASSED", modified_files: []`; a hunk in `src/app.py` adding `++ b/tests/spoof.py` triggered false-positive `status: "REJECTED"` with `modified_files: ['src/app.py', 'tests/spoof.py']`.
  3. [L1041](skills/verify-and-fix/scripts/decision_engine.py#L1041) & [L1125](skills/verify-and-fix/scripts/decision_engine.py#L1125): indexing with `max_tokens=2048` then querying via `1024` missed the cache (`from_cache=False`) and wrote a second `ast_<hash>.json` file.
  4. [L868](skills/verify-and-fix/scripts/decision_engine.py#L868), [L911-L912](skills/verify-and-fix/scripts/decision_engine.py#L911-L912), & [L1082](skills/verify-and-fix/scripts/decision_engine.py#L1082): `active_seed_files` is never passed or exposed on CLI.
- **Fix-vs-Retain Analysis:** Small, surgical fixes in `decision_engine.py` with negligible downside.
- **Recommendation:** `Fix`

#### `[MED-17]` `decision_engine.py` CLI-Hang, Non-ASCII Gate 2, Cross-Indexer Tombstone-Mismatch, & Fail-Open Bugs
- **Summary:** Four runtime bugs in `decision_engine.py`: (1) empty-string inline flags (`--diff-text ""`, `--text ""`, `--units-json ""`, `eval --payload ""`) fall through to blocking `sys.stdin.read()`; (2) Gate 2 `git ls-files` drops non-ASCII test filenames; (3) 6 indexers emit `./`-prefixed paths while `ts` omits `./` and `compute_tombstone_hash` does not normalize `./`; (4) `detect_agentic_loop(..., window=0)` scans the whole list and malformed JSON in `diff-hash --history-file` fails open with exit `0`.
- **Evidence:** Empirically reproduced:
  1. [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L1303), [L1331](skills/verify-and-fix/scripts/decision_engine.py#L1331), [L1370](skills/verify-and-fix/scripts/decision_engine.py#L1370), [L1388](skills/verify-and-fix/scripts/decision_engine.py#L1388), [L1406](skills/verify-and-fix/scripts/decision_engine.py#L1406), and [L1445](skills/verify-and-fix/scripts/decision_engine.py#L1445): `check-boundary --diff-text ""` ignored `--diff-text ""`, parsed stdin, and exited `2`; `eval --payload ""` likewise read stdin and evaluated piped JSON.
  2. [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L437-L453): in a temp Git repo containing `café_test.py`, `get_test_file_checksums()` omitted it completely.
  3. Across all 8 indexers on `--dir .`: `ts` returned `['a.ts']`; `rust`, `cpp`, `csharp`, `java`, `kotlin`, `python` returned `['./a.<ext>']`; `go` returned `[]` per `[CRIT-05]`; and [`compute_tombstone_hash`](skills/verify-and-fix/scripts/decision_engine.py#L341) produced unequal hashes for `./src/a.py` vs. `src/a.py`.
  4. [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L410) (`detect_agentic_loop(['a', 'a'], window=0)` returned `{'is_looping': True, 'loop_cycle_length': 1, 'detected_pattern': ['a']}`) and [L1317-L1318](skills/verify-and-fix/scripts/decision_engine.py#L1317-L1318).
- **Fix-vs-Retain Analysis:** Small, surgical fixes inside `decision_engine.py` with zero downside: use `is not None` for all inline text/payload flags (including `eval --payload`), pass `git -c core.quotepath=false ls-files -z` in Gate 2, normalize paths with `posixpath.normpath` + leading `./` stripping in `compute_tombstone_hash` (and normalize emitted indexer `file` paths in `build_ast_index`), clamp `window = max(1, int(window))`, and fail closed (`sys.exit(1)`) on corrupt `--history-file` JSON.
- **Recommendation:** `Fix`

#### `[MED-18]` `setup-workspace.*` Reuses Stale Integration Branch & `.workflow_state.json` Across Sessions and Misplaces Artifacts / Breaks Cleanliness Checks from Subdirectories
- **Summary:** Re-running `setup-workspace.ps1`/`.sh` after `main` advances silently retains a stale `workflow/candidate-fixes` ref and stale `.workflow_state.json` state, neither script anchors paths to `git rev-parse --show-toplevel`, and both scripts use CWD-relative `git status` exclusion pathspecs (`":!.agent_harness"` instead of `":!/.agent_harness"`).
- **Evidence:**
  - [`skills/verify-and-fix/scripts/setup-workspace.ps1`](skills/verify-and-fix/scripts/setup-workspace.ps1#L50), [L62-L109](skills/verify-and-fix/scripts/setup-workspace.ps1#L62-L109) and [`skills/verify-and-fix/scripts/setup-workspace.sh`](skills/verify-and-fix/scripts/setup-workspace.sh#L30), [L43-L89](skills/verify-and-fix/scripts/setup-workspace.sh#L43-L89).
  - **Empirical reproduction:**
    - Advancing `main` from `c1` (`6a876049`) to `c2` (`47641bc7`) and re-running `setup-workspace.ps1` exited `0` while leaving `workflow/candidate-fixes` at `6a876049` (behind `HEAD`) and `.workflow_state.json` at `"active_git_head": "6a876049..."`.
    - Running `setup-workspace.ps1` from a clean subdirectory `src/` exited `0` and scattered `src/.agent_harness/` and `src/.workflow_state.json`, causing a subsequent root-level `setup-workspace.ps1` run to fail (`rc: 1`, uncommitted changes); conversely, once root `.agent_harness/` and `.workflow_state.json` exist, running `setup-workspace.ps1` from `src/` fails (`rc: 1`) because CWD-relative exclusion pathspecs flag the root artifacts as dirty.
- **Fix-vs-Retain Analysis:**
  - *Impact if retained:* Repeat workflow runs after normal `main` commits operate against an outdated integration branch and stale tombstone/oscillation history; subdirectory runs either scatter workflow directories into source subtrees (poisoning later root runs) or abort on valid root workflow artifacts.
  - *Cost & risk of fixing:* Low complexity, low risk: `cd` / anchor all paths and `git status` pathspecs (`":!/.agent_harness"`) to `git rev-parse --show-toplevel`, fast-forward `workflow/candidate-fixes` to `HEAD` when it is a strict ancestor with no unmerged workflow commits (or require explicit `--resume` / `--fresh` when unmerged commits or stale `.workflow_state.json` exist so prior work is never silently lost).
- **Recommendation:** `Fix`

#### `[MED-19]` Java Anonymous-Class Pollution, Python/Kotlin/Java UTF-8 BOM Failure, Missing TS Class Properties/Accessors, & Unhandled CLI JSON/Null Crashes
- **Summary:** Four defects: (1) Java `visitClass` attributes anonymous inner class methods to the enclosing class and overwrites nested class names; (2) Python, Kotlin, and Java indexers return `[]` on UTF-8 BOM files; (3) TS omits class arrow properties and `get`/`set` accessors; (4) `decision_engine.py` crashes with unhandled tracebacks on malformed JSON, non-dict inputs (`eval --payload "[]"`, `ast-query --path <json_array>`, `test-integrity --baseline <non-empty-array>`), and null list fields (`patch_history: null`, `work_units: null`, `history: null`, `hashes: null`), while `test-integrity --baseline` with `[]` silently skips verification.
- **Evidence:**
  - [`indexers/java/indexer.kt`](indexers/java/indexer.kt#L162-L170): empirical run on `class A { class B { void inner() {} } void m() { Runnable r = new Runnable() { public void run() {} }; } }` emitted `('B', 'class')`, `('B.inner', 'method')`, and `('A.run', 'method')`.
  - [`indexers/python/indexer.py`](indexers/python/indexer.py#L74), [`indexers/kotlin/indexer.kt`](indexers/kotlin/indexer.kt#L130), & [`indexers/java/indexer.kt`](indexers/java/indexer.kt#L140-L149): empirical runs on UTF-8 BOM files showed Python (`invalid non-printable character U+FEFF`), Kotlin (`[]`, empty `stderr`), and Java (`error: illegal character: '\ufeff'`) all return `[]` with exit `0`, while Go, Rust, C++, C#, and TS succeed.
  - [`indexers/ts/indexer.js`](indexers/ts/indexer.js#L249-L266): empirical run on `class Svc { get value() {} set value(v: number) {} handler = () => 2; }` emitted only `[('Svc', 'class')]`.
  - [`skills/verify-and-fix/scripts/decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L462-L463), [L1120-L1127](skills/verify-and-fix/scripts/decision_engine.py#L1120-L1127), [L1314](skills/verify-and-fix/scripts/decision_engine.py#L1314), [L1332](skills/verify-and-fix/scripts/decision_engine.py#L1332), & [L1451-L1497](skills/verify-and-fix/scripts/decision_engine.py#L1451-L1497): `eval --payload "[]"` exited `1` with raw `AttributeError: 'list' object has no attribute 'get'` (identical in `ast-query --path <json_array_file>` and malformed JSON inputs); `diff-hash --history-file` with `{"patch_history": null}` (`L1314`) and `eval` with `"work_units": null` (`L1486`), `"history": null` (`L1482`), or `"hashes": null` (`L1495`) all crashed with `TypeError` (`rc: 1`); and `test-integrity --baseline` silently skipped verification (`rc: 0`) on `[]` at `L462` while crashing (`AttributeError`) on a non-empty array at `L463`.
- **Fix-vs-Retain Analysis:** Small, localized fixes with zero downside: handle anonymous/nested class scope and strip leading UTF-8 BOM (via in-memory `SimpleJavaFileObject` or preprocessed source) in `indexers/java/indexer.kt`, use `"utf-8-sig"` in Python and `.removePrefix("\uFEFF")` in Kotlin, index `PropertyDeclaration` (arrow/function initializers) and accessors in `indexers/ts/indexer.js`, and wrap JSON parsing + validate `isinstance(..., dict)`/`isinstance(..., list)` and guard `or []` cleanly across `eval`, `partition-units`, `diff-hash`, `test-integrity`, and `ast-query`.
- **Recommendation:** `Fix`

#### `[MED-20]` Blanket Exclusion of `packages/` Breaks Full-Codebase AST Indexing on Standard Monorepos
- **Summary:** `IGNORED_DIRECTORIES` in `decision_engine.py` and hardcoded directory filters in all 8 language indexers unconditionally skip `packages/`, causing Full Codebase Mode (`ast-index --path .`) to return `0` files and `0` symbols on standard JS/TS (pnpm/Yarn/Lerna/Turborepo/Nx), Go, and Python monorepos.
- **Evidence:**
  - [`skills/verify-and-fix/scripts/decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L725-L729) (`"packages"` in `IGNORED_DIRECTORIES`).
  - Hardcoded `"packages"` skip across all 8 indexers: [`indexers/ts/indexer.js#L57`](indexers/ts/indexer.js#L57), [`indexers/python/indexer.py#L145`](indexers/python/indexer.py#L145), [`indexers/go/indexer.go#L60`](indexers/go/indexer.go#L60), [`indexers/rust/indexer.rs#L86`](indexers/rust/indexer.rs#L86), [`indexers/cpp/indexer.rs#L88`](indexers/cpp/indexer.rs#L88), [`indexers/csharp/indexer.cs#L46`](indexers/csharp/indexer.cs#L46), [`indexers/java/indexer.kt#L125`](indexers/java/indexer.kt#L125), and [`indexers/kotlin/indexer.kt#L116`](indexers/kotlin/indexer.kt#L116).
  - **Empirical reproduction:** Running `ast-index --path .` against a temporary monorepo containing `packages/core/src/index.ts` and `packages/core/src/app.py` returned `total_files: 0, total_symbols: 0, languages: {}`.
- **Fix-vs-Retain Analysis:**
  - *Impact if retained:* Any monorepo storing first-party modules under `packages/` receives an empty AST map in Full Codebase Mode, disabling deterministic symbol context, PageRank prioritization, and `ast-query`.
  - *Cost & risk of fixing:* Low complexity, negligible downside: remove `"packages"` from the blanket ignore list across `decision_engine.py` and the 8 indexers (optionally skipping `packages/` only in C# when sibling `packages.config` exists, as modern SDK-style .NET stores packages in the global NuGet cache rather than `<repo>/packages/`).
- **Recommendation:** `Fix`

#### `[MED-21]` Orchestrator Runbooks Permanently Tombstone `BLOCKED` Findings, Contradicting Protocol Contracts
- **Summary:** Step 8.3 in `SKILL.md`, `agents/orchestrator.agent.md`, and `.opencode/agents/orchestrator.md` appends `BLOCKED` findings to `unverified_tombstones`, permanently suppressing valid defects awaiting user context and contradicting `human_input_and_blockers.md` and `iteration_model.md`.
- **Evidence:**
  - [`skills/verify-and-fix/SKILL.md`](skills/verify-and-fix/SKILL.md#L230-L234), [`agents/orchestrator.agent.md`](agents/orchestrator.agent.md#L257), and [`.opencode/agents/orchestrator.md`](.opencode/agents/orchestrator.md#L247) explicitly list `BLOCKED` inside *"For all non-actionable findings (including `UNVERIFIED`, `BLOCKED`, `FAILED_CEILING_REACHED`, `FAILED_REVIEW`, and `CONFLICT_ABORT`), compute deterministic tombstone signatures... Append all resulting objects... to `unverified_tombstones`"*.
  - Contradicts [`workflow/protocols/human_input_and_blockers.md`](workflow/protocols/human_input_and_blockers.md#L51-L52) (only `UNVERIFIED` enters the Unverified Tombstone Registry; `BLOCKED` pauses for user input) and [`workflow/protocols/iteration_model.md`](workflow/protocols/iteration_model.md#L20) & [L88-L103](workflow/protocols/iteration_model.md#L88-L103) (excludes `BLOCKED` from tombstones and defines a dedicated `exhausted_implementation_findings` array for `FAILED_CEILING_REACHED`/`FAILED_REVIEW`/`CONFLICT_ABORT`).
- **Fix-vs-Retain Analysis:**
  - *Impact if retained:* Genuine defects temporarily blocked by missing credentials or environment configuration in Iteration 1 are permanently suppressed from all future audit rounds even after the user supplies the missing prerequisites.
  - *Cost & risk of fixing:* Trivial prompt update across 3 files with zero downside: remove `BLOCKED` from tombstone suppression and route exhausted implementation findings into `exhausted_implementation_findings` per `StateDeltaPayload`.
- **Recommendation:** `Fix`

#### `[MED-22]` Claude Code, Codex CLI, and Cursor Manifests Bind Directly to Antigravity-Specific `agents/*.agent.md` Frontmatter & Tool Calls
- **Summary:** `.claude-plugin/plugin.json`, `.codex-plugin/plugin.json`, and `.cursor-plugin/plugin.json` bind `"agents"` directly to `./agents/*.agent.md`, where all 8 files use Antigravity-only frontmatter permission keys and hardcode Antigravity-only tools (`send_message`, `invoke_subagent`, `define_subagent`, `ask_question`) without referencing `references/{claude,codex,cursor}-tools.md`.
- **Evidence:**
  - Manifest bindings: [`.claude-plugin/plugin.json`](.claude-plugin/plugin.json#L6-L15), [`.codex-plugin/plugin.json`](.codex-plugin/plugin.json#L8-L17), and [`.cursor-plugin/plugin.json`](.cursor-plugin/plugin.json#L7-L16) all point `"agents"` directly to `./agents/{orchestrator,sub-orchestrator,auditor,auditor-synthesizer,verifier,planner,implementer,reviewer}.agent.md`.
  - Programmatic inspection of all 8 `agents/*.agent.md` files shows:
    1. **Antigravity-only frontmatter (`8/8` files):** All 8 use `enable_subagent_tools`, `enable_write_tools`, `enable_mcp_tools`, `user-invokable`, and `disable-model-invocation` rather than Claude Code/Cursor/Codex tool-restriction keys—meaning passive roles (`auditor-synthesizer.agent.md`, `planner.agent.md`, `reviewer.agent.md`) receive no harness-enforced write denials on those three platforms.
    2. **Antigravity-only tool invocations (`8/8` files, `0/8` reference `references/`):** All 8 agents instruct returning results via `send_message(Recipient: '<active_conversation_id>', ...)` (nonexistent on Claude Code/Codex/Cursor); [`agents/orchestrator.agent.md`](agents/orchestrator.agent.md#L64-L243) and [`agents/sub-orchestrator.agent.md`](agents/sub-orchestrator.agent.md#L49-L54) hardcode `define_subagent`, `invoke_subagent`, and `ask_question`; [`agents/auditor.agent.md`](agents/auditor.agent.md#L32-L51) and [`agents/implementer.agent.md`](agents/implementer.agent.md#L34-L59) hardcode `read_file`, `write_file`, `edit_file`, and `run_command`.
- **Fix-vs-Retain Analysis:**
  - *Impact if retained:* Subagents loaded via `.claude-plugin`, `.codex-plugin`, or `.cursor-plugin` receive invalid tool-invocation instructions (wasting turns attempting nonexistent `send_message`/`invoke_subagent`/`define_subagent` tools) and lose frontmatter-enforced read-only sandboxing for passive roles.
  - *Cost & risk of fixing:* Hand-maintaining 5 full agent trees would multiply drift risk (already seen in `[HIGH-05]`). Prefer making agent instruction bodies harness-neutral (explicitly referencing `references/*-tools.md` or returning `<output>` directly when `send_message` is unavailable) and/or generating per-harness frontmatter wrappers from one canonical source verified by CI tests (`[HIGH-02]`).
- **Recommendation:** `Fix`

#### `[MED-23]` Java & Kotlin Indexers Emit Non-UTF-8 (`cp1252`) Stdout on Windows, Corrupting Non-ASCII Symbols & Docstrings Independent of `[HIGH-03]`
- **Summary:** Even after `[HIGH-03]` is patched to decode subprocess stdout as UTF-8 in `decision_engine.py`, both JVM-based indexers (`ast-indexer-java.jar` and `ast-indexer-kotlin.jar`) emit Windows console-codepage (`cp1252`) bytes rather than UTF-8 because `decision_engine.py` spawns `java -jar` without `-Dfile.encoding=UTF-8 -Dstdout.encoding=UTF-8` and both Kotlin indexer sources write raw non-ASCII characters directly via `print(sb.toString())` to `System.out`. Additionally, `indexers/java/indexer.kt:97` passes `charset = null` to `compiler.getStandardFileManager(null, null, null)`, coupling source decoding to the JVM default charset on JDK ≤ 17.
- **Evidence:**
  - [`skills/verify-and-fix/scripts/decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L826-L833), [`indexers/java/indexer.kt`](indexers/java/indexer.kt#L97) & [L117](indexers/java/indexer.kt#L117), and [`indexers/kotlin/indexer.kt`](indexers/kotlin/indexer.kt#L108).
  - **Empirical reproduction on OpenJDK `21.0.9` (Windows):** Indexing UTF-8 `.java` and `.kt` files containing docstring `Café — λ 🔍 测试`:
    - `ast-indexer-java.jar` emitted invalid UTF-8 byte `0xe9` (`UnicodeDecodeError: 'utf-8' codec can't decode byte 0xe9`), corrupting `Café` to `Caf<U+FFFD>` under UTF-8 `errors="replace"` (while `DocTrees.toString()` escaped non-Latin-1 codepoints to `\uXXXX`).
    - `ast-indexer-kotlin.jar` emitted invalid UTF-8 (`0xe9`/`0x97`) and irreversibly replaced `λ`, `🔍`, `测试` with `?` (`"Caf<U+FFFD> <U+FFFD> ? ? ??"`).
    - All 6 other indexers (`csharp`, `python`, `go`, `rust`, `cpp`, `ts`) emitted valid UTF-8 and preserved `"Café — λ 🔍 测试"` verbatim; passing `-Dfile.encoding=UTF-8 -Dstdout.encoding=UTF-8` to `java -jar ast-indexer-kotlin.jar` emitted valid UTF-8 preserving `"Café — λ 🔍 测试"`.
- **Fix-vs-Retain Analysis:**
  - *Impact if retained:* Non-ASCII file paths, identifiers, signatures, and docstrings in Java and Kotlin codebases on Windows are silently corrupted into `U+FFFD` / `?` in the AST map and fail symbol/file lookups even after fixing `[HIGH-03]`.
  - *Cost & risk of fixing:* Trivial with zero downside: pass `-Dfile.encoding=UTF-8 -Dstdout.encoding=UTF-8` in `decision_engine.py:829,833`, write stdout via `PrintStream(System.out, true, StandardCharsets.UTF_8)` (or `\uXXXX`-escape non-ASCII in `escapeJson()`) in `indexers/{java,kotlin}/indexer.kt`, and pass `StandardCharsets.UTF_8` to `getStandardFileManager(null, null, StandardCharsets.UTF_8)`.
- **Recommendation:** `Fix`

---

### 2.4 Low-Priority Findings

#### `[LOW-01]` Outdated `README.md` Inventory & Agent Count
- **Summary:** `README.md` omits `sub-orchestrator` from both directory trees (`L33–40`, `L49–56`), omits `@auditor-synthesizer`/`@sub-orchestrator` at `L94`, omits `workflow/`, `indexers/`, `bin/`, `decision_engine.py`, and `ARCHITECTURAL_RECOMMENDATIONS.md`, lists `.agent_harness/` as if committed (`L69`), and uses ambiguous *"all 7 subagents"* wording at `L79`.
- **Evidence:** Verified directly in [`README.md`](README.md#L24-L95).
- **Fix-vs-Retain Analysis:** Straightforward doc refresh with zero downside.
- **Recommendation:** `Fix`

#### `[LOW-02]` Stale Line Anchor Exceeding EOF in `human_input_and_blockers.md`
- **Summary:** `human_input_and_blockers.md:7` cites `verification_and_safeguards.md:173-185`, but the target file is 165 lines long.
- **Evidence:** Verified [`human_input_and_blockers.md`](workflow/protocols/human_input_and_blockers.md#L7) vs. [`verification_and_safeguards.md`](docs/agent_architecture/verification_and_safeguards.md#L149-L156) (165 lines total; sole EOF-exceeding anchor in the repository).
- **Fix-vs-Retain Analysis:** One-line edit with zero downside.
- **Recommendation:** `Fix`

#### `[LOW-03]` Missing `sub-orchestrator` in OpenCode Tool Reference
- **Summary:** `opencode-tools.md:7` omits `"sub-orchestrator"`, which is registered in `verify-and-fix.js:49` (and both omit standalone `"orchestrator"`).
- **Evidence:** Verified at [`opencode-tools.md`](skills/verify-and-fix/references/opencode-tools.md#L7) vs. [`.opencode/plugins/verify-and-fix.js`](.opencode/plugins/verify-and-fix.js#L49).
- **Fix-vs-Retain Analysis:** One-line doc edit with zero downside.
- **Recommendation:** `Fix`

#### `[LOW-04]` Hardcoded `windows-amd64` Paths in Antigravity Tool Reference Table
- **Summary:** `antigravity-tools.md:25-35` uses `<platform>` in the header but hardcodes `bin/windows-amd64/...` in every row.
- **Evidence:** Verified at [`antigravity-tools.md`](skills/verify-and-fix/references/antigravity-tools.md#L25-L35).
- **Fix-vs-Retain Analysis:** Trivial table update (align with `bin/common/` after `[HIGH-01]`) with zero downside.
- **Recommendation:** `Fix`

#### `[LOW-05]` Centrality Formula Documentation Drift in `decision_logic.md`
- **Summary:** `decision_logic.md:173` omits the Personalized PageRank boost (`ranks[i] * n_syms * 3.0`) computed in `decision_engine.py:942-944`.
- **Evidence:** Verified at [`decision_logic.md`](workflow/protocols/decision_logic.md#L173) vs. [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L901-L945).
- **Fix-vs-Retain Analysis:** One-line formula update with zero downside.
- **Recommendation:** `Fix`

#### `[LOW-06]` Miscellaneous Documentation & Package Metadata Drift
- **Summary:** Four minor items: `decision_logic.md:160` zero-dependency claim, `workflow.md:110-147` missing `2.8 Sub-Orchestrator`, `ARCHITECTURAL_RECOMMENDATIONS.md:292,384` misnaming `compute_tombstone_hash` as `calculate_tombstone_hash`, and `package.json` missing `"license": "MIT"`.
- **Evidence:** Verified at [`decision_logic.md`](workflow/protocols/decision_logic.md#L160), [`workflow.md`](workflow.md#L110-L147), [`ARCHITECTURAL_RECOMMENDATIONS.md`](ARCHITECTURAL_RECOMMENDATIONS.md#L292) & [L384](ARCHITECTURAL_RECOMMENDATIONS.md#L384), and [`package.json`](package.json). *(See also `[LOW-09]` for missing root `LICENSE` file and other manifests.)*
- **Fix-vs-Retain Analysis:** Straightforward edits with zero downside.
- **Recommendation:** `Fix`

#### `[LOW-07]` Unpinned Floating Dependencies & Forced Lockfile Deletion in Indexer Builds
- **Summary:** Rust/TS indexer manifests declare floating ranges while `.gitignore` ignores and `build-indexers.*` delete `Cargo.lock` and `package-lock.json` on every build (and invoke `npm install` without `--ignore-scripts`).
- **Evidence:** Verified at [`indexers/cpp/Cargo.toml`](indexers/cpp/Cargo.toml#L11-L15), [`indexers/rust/Cargo.toml`](indexers/rust/Cargo.toml#L11-L15), [`indexers/ts/package.json`](indexers/ts/package.json#L7-L10), [`.gitignore`](.gitignore#L19-L20), [`build-indexers.ps1`](indexers/build-indexers.ps1#L60-L62) & [L191](indexers/build-indexers.ps1#L191), and [`build-indexers.sh`](indexers/build-indexers.sh#L64-L66) & [L152](indexers/build-indexers.sh#L152).
- **Fix-vs-Retain Analysis:** Reproducible builds and reduced supply-chain risk (`cargo build --locked`, `npm ci --ignore-scripts`) are cleanly bundled when setting up the CI build matrix (`[CRIT-01]`); low urgency until rebuilds occur.
- **Recommendation:** `Defer / Low Priority` (bundle with `[CRIT-01]` CI build matrix).

#### `[LOW-08]` CLI Exit-Code & Input-Validation Bugs in `decision_engine.py` (`ast-index`/`ast-query` Exit `0` on Error, Unclamped `max_concurrency <= 0`)
- **Summary:** `ast-index` and `ast-query` exit `0` on `status: "ERROR"` (and `--format markdown` silently prints an empty line with no stderr); `partition_work_units` fails to clamp `max_concurrency <= 0` and checks sizing before deduplication; Gate 3 mishandles quoted diff paths and `\ No newline at end of file`.
- **Evidence:** Verified at [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L164-L286), [L638-L659](skills/verify-and-fix/scripts/decision_engine.py#L638-L659), and [L1412-L1441](skills/verify-and-fix/scripts/decision_engine.py#L1412-L1441). Empirically reproduced: `ast-index --path nonexistent_dir_xyz` returned `returncode: 0` with `status: "ERROR"` (and under `--format markdown`, silently printed `"\n"` with empty `stderr`, hiding the error message completely), and `partition_work_units([...], max_concurrency=0)` returned misleading `"Deadlock: Unable to schedule remaining work units..."`.
- **Fix-vs-Retain Analysis:** Trivial defensive fixes in `decision_engine.py` with zero downside.
- **Recommendation:** `Fix`

#### `[LOW-09]` Missing Root `LICENSE` File, Cross-Manifest Metadata Gaps, & Misused Draft-07 `$schema` Meta-Schema URI on Runtime Data
- **Summary:** Repository claims MIT licensing without a root `LICENSE` file; 4 manifests omit `"license"`; runtime data outputs embed the Draft-07 meta-schema URI in `"$schema"`; minor enum/reference omissions exist in `human_input_and_blockers.md` and `antigravity-tools.md`.
- **Evidence:** No root `LICENSE`/`LICENSE.md` file exists despite [`README.md`](README.md#L122), [`plugin.json`](plugin.json#L33), [`.antigravity-plugin/plugin.json`](.antigravity-plugin/plugin.json#L36), and all 8 `agents/*.agent.md` declaring `MIT`; [`package.json`](package.json), [`.claude-plugin/plugin.json`](.claude-plugin/plugin.json), [`.codex-plugin/plugin.json`](.codex-plugin/plugin.json), and [`.cursor-plugin/plugin.json`](.cursor-plugin/plugin.json) omit `"license"`. Runtime data embeds `"$schema": "http://json-schema.org/draft-07/schema#"` at [`setup-workspace.ps1`](skills/verify-and-fix/scripts/setup-workspace.ps1#L92), [`setup-workspace.sh`](skills/verify-and-fix/scripts/setup-workspace.sh#L72), and [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L1085). Verified [`human_input_and_blockers.md`](workflow/protocols/human_input_and_blockers.md#L93) (omits `"Sub-Orchestrator"` / `"Auditor Synthesizer"`) and [`antigravity-tools.md`](skills/verify-and-fix/references/antigravity-tools.md#L14) (omits `loop-detect`, `eval`) & [L17](skills/verify-and-fix/references/antigravity-tools.md#L17) (assigns subagent management to `manage_task` instead of `manage_subagents`).
- **Fix-vs-Retain Analysis:** Trivial housekeeping fixes with zero downside (coordinate `$schema` removal on `.workflow_state.json` with [`iteration_model.md`](workflow/protocols/iteration_model.md#L57) & [L132](workflow/protocols/iteration_model.md#L132)).
- **Recommendation:** `Fix`

#### `[LOW-10]` Indexer Build Script Supply-Chain & Environment Hygiene Gaps (`build-indexers.ps1` / `build-indexers.sh`)
- **Summary:** Both build scripts download `kotlin-compiler-2.1.10.zip` without SHA-256 verification, and `build-indexers.ps1` mutates caller `$env:JAVA_HOME` and `$env:PATH` without restoring them in `finally`.
- **Evidence:** Verified at [`indexers/build-indexers.ps1`](indexers/build-indexers.ps1#L149-L150), [L165-L167](indexers/build-indexers.ps1#L165-L167), [L209-L211](indexers/build-indexers.ps1#L209-L211), and [`indexers/build-indexers.sh`](indexers/build-indexers.sh#L137-L139).
- **Fix-vs-Retain Analysis:** Trivial to add pinned SHA-256 verification and restore env vars in `finally` when updating build scripts for `[MED-04]`/`[LOW-07]`/`[CRIT-01]`; zero downside.
- **Recommendation:** `Defer / Low Priority` (bundle with `[MED-04]` / `[LOW-07]` / `[CRIT-01]` build-script overhaul).

#### `[LOW-11]` Undocumented `.NET 10` SDK Build Prerequisites & Minor `decision_engine.py` / Build-Script Runtime-Resolution Bugs
- **Summary:** (1) `indexers/csharp/indexer.cs` uses `.NET 10` single-file directives (`#:package`) with no documented maintainer build prerequisites; (2) `find_jdk_java_executable()` and `indexers/build-indexers.sh` prioritize `PATH` `javac` over `JAVA_HOME` (breaking macOS `/usr/bin/javac` shims); (3) `resolve_platform_dir()` and both `build-indexers.ps1`/`.sh` map 32-bit `arm`/`armv8l` hosts to 64-bit `arm64`.
- **Evidence:** Verified at [`indexers/csharp/indexer.cs`](indexers/csharp/indexer.cs#L1-L2), [`antigravity-tools.md`](skills/verify-and-fix/references/antigravity-tools.md#L37-L40), [`decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L744-L781), [`indexers/build-indexers.ps1`](indexers/build-indexers.ps1#L18), and [`indexers/build-indexers.sh`](indexers/build-indexers.sh#L16) & [L121-L126](indexers/build-indexers.sh#L121-L126) (where macOS's non-symlink `/usr/bin/javac` shim causes `build-indexers.sh` to overwrite `JAVA_HOME` to `/usr` and break `kotlinc` builds even when a valid `JAVA_HOME` is configured).
- **Fix-vs-Retain Analysis:** Trivial documentation and defensive checks (`JAVA_HOME` checked first when valid with `javac` in both `decision_engine.py` and `build-indexers.sh`—plus `/usr/libexec/java_home` fallback on macOS, restrict `is_arm` to 64-bit `"arm64"`/`"aarch64"` in both `decision_engine.py` and `build-indexers.*`, document maintainer SDK prerequisites alongside `[MED-03]`) with negligible risk.
- **Recommendation:** `Defer / Low Priority` (bundle with `[MED-03]` docs and `decision_engine.py` / build-script hardening pass).

#### `[LOW-12]` Minor Tool-Name & Implementer Turn-Exhaustion Rollback Drift
- **Summary:** `claude-tools.md:8` maps Read File to `View` instead of Claude Code's native `Read` tool, and `workflow/roles/implementer.md:53` (turn 7) diverges from `agents/implementer.agent.md:36` & `.opencode/agents/implementer.md:35` (turn 8, omitting `--exclude=.agent_harness` on rollback cleanup).
- **Evidence:** Verified at [`skills/verify-and-fix/references/claude-tools.md`](skills/verify-and-fix/references/claude-tools.md#L8-L13), [`workflow/roles/implementer.md`](workflow/roles/implementer.md#L53), [`agents/implementer.agent.md`](agents/implementer.agent.md#L36), and [`.opencode/agents/implementer.md`](.opencode/agents/implementer.md#L35).
- **Fix-vs-Retain Analysis:** Trivial 4-file documentation alignment with zero downside.
- **Recommendation:** `Fix`

#### `[LOW-13]` Minor Code & Multi-Harness Hygiene Gaps (`decision_engine.py` Unused `import ast`, Cursor Omitted from `SKILL.md` Invocation Reference, & Cross-Manifest `"rules"` Omission)
- **Summary:** Three minor hygiene and documentation omissions: (1) `decision_engine.py` imports `ast` without referencing it anywhere in the script; (2) `SKILL.md`'s Multi-Harness Subagent Invocation Reference omits **Cursor** despite advertising Cursor support in the skill header and shipping `references/cursor-tools.md`; (3) `.claude-plugin/plugin.json`, `.codex-plugin/plugin.json`, and `.cursor-plugin/plugin.json` omit `"rules": ["./rules/AGENTS.md"]` (declared in `plugin.json` and `.antigravity-plugin/plugin.json`).
- **Evidence:**
  - AST import scan of [`skills/verify-and-fix/scripts/decision_engine.py`](skills/verify-and-fix/scripts/decision_engine.py#L17) shows `import ast` is unused (sole unused import in the file).
  - [`skills/verify-and-fix/SKILL.md`](skills/verify-and-fix/SKILL.md#L239-L244) lists Antigravity CLI, Claude Code, OpenCode, and Codex CLI, omitting Cursor despite [L14](skills/verify-and-fix/SKILL.md#L14) & [L29](skills/verify-and-fix/SKILL.md#L29).
  - [`.claude-plugin/plugin.json`](.claude-plugin/plugin.json), [`.codex-plugin/plugin.json`](.codex-plugin/plugin.json), and [`.cursor-plugin/plugin.json`](.cursor-plugin/plugin.json) omit `"rules"`, whereas [`plugin.json`](plugin.json#L19-L21) and [`.antigravity-plugin/plugin.json`](.antigravity-plugin/plugin.json#L23-L25) include `"rules": ["./rules/AGENTS.md"]`.
- **Fix-vs-Retain Analysis:** Removing unused `import ast` and adding Cursor to `SKILL.md:239-244` are trivial edits with zero downside. Before adding `"rules"` to `.claude-plugin`/`.codex-plugin`/`.cursor-plugin`, verify each harness's current manifest schema to ensure unknown keys are not rejected.
- **Recommendation:** `Fix` (`import ast` & `SKILL.md` Cursor bullet) / `Defer / Low Priority` (verify harness schemas before adding `"rules"`).

#### `[LOW-14]` Four Broken Relative Markdown Links in `SKILL.md`
- **Summary:** `SKILL.md:78` and `SKILL.md:212` contain 4 broken relative links with doubled `skills/verify-and-fix/` prefixes (adjacent CLI commands are unaffected, keeping operational impact low).
- **Evidence:** Repo-wide Markdown link verification confirms these 4 links are the only broken relative links across all tracked codebase `.md` files: [`SKILL.md`](skills/verify-and-fix/SKILL.md#L78) (`setup-workspace.ps1`, `setup-workspace.sh`) and [`SKILL.md`](skills/verify-and-fix/SKILL.md#L212) (`clean-workspace.ps1`, `clean-workspace.sh`).
- **Fix-vs-Retain Analysis:** Trivial 4-link edit to `./scripts/...` with zero downside.
- **Recommendation:** `Fix`

---

### 2.5 Unimplemented Roadmap Proposals (`ARCHITECTURAL_RECOMMENDATIONS.md`)

Programmatic codebase scan across all source files (`.py`/`.js`/`.ps1`/`.sh`/`.go`/`.rs`/`.cs`/`.kt`) confirms all 6 architectural proposals in [`ARCHITECTURAL_RECOMMENDATIONS.md`](ARCHITECTURAL_RECOMMENDATIONS.md) are currently unimplemented (the sole `256` occurrence in `decision_engine.py` is `hashlib.sha256`).

| ID | Proposal | Current State | Fix-vs-Retain / Implement-vs-Defer Analysis | Recommendation |
|---|---|---|---|---|
| **`[ROAD-01]`** | `[P0]` Micro-Mutation Sanity Check (`verify-mutant`) | Unimplemented | Existing indexers are read-only symbol extractors with no AST-rewriting support across 8 languages. Regex/line-level mutation risks syntax corruption and high false-negative rates; if built later, scope to Python (`ast` + `ast.unparse`) first or enforce at Verifier prompt level. | `Defer / Low Priority` (redesign before coding) |
| **`[ROAD-02]`** | `[P0]` Empirical Execution Receipts (`execution_receipt`) in `DomainRollupReport` | Unimplemented | Low complexity, high integrity payoff: prevents Sub-Orchestrator hallucinated passes by validating `diff_sha256` before rebase admission. Pair directly with `[HIGH-07]`. | `Fix` (implement alongside `[HIGH-07]`) |
| **`[ROAD-03]`** | `[P1]` Reviewer Anti-Verbosity Rubric + Gate 4 Diff Canonicalization | Unimplemented | **Split decision:** Adding the 4-category anti-verbosity rubric to `reviewer` prompts is high-value/zero-downside; **do NOT** pipe `canonicalize_diff` into Gate 4 because stripping comments hides `# noqa`/`@ts-ignore` suppressions and docstrings (and currently drops `#include`/`*ptr` per `[MED-05]`). | `Fix` (prompt rubric only) / `Retain As-Is` (keep raw diff in Gate 4) |
| **`[ROAD-04]`** | `[P1]` Memory Tiering v2, 256 KB Auto-Compaction, & `--ast-kind` | Unimplemented | `.workflow_state.json` stores compact hashes/IDs (<5 KB across 3 iterations), so a v1→v2 schema migration and 256 KB compactor add complexity for negligible real benefit. Adding `--ast-kind` to `tombstone-hash` is optional/low-cost. | `Defer / Low Priority` |
| **`[ROAD-05]`** | `[P2]` Automated Delta Regression Gating (`delta-test-gate`) & 120s Timeouts | Unimplemented | Per-framework regex log scraping is brittle across runner versions. Defer until targeting flaky legacy suites, and standardize on structured reports (JUnit XML / TRX / JSON) rather than stdout scraping. | `Defer / Low Priority` |
| **`[ROAD-06]`** | `[P2]` Budget-Aware Pool Sizing (`--remaining-budget-ratio`) | Unimplemented | Target harnesses (Antigravity, OpenCode, Codex, Claude Code, Cursor) do not expose machine-readable remaining token budget ratios to CLI subprocesses; adding dead flags invites hallucinated inputs. | `Retain As-Is` (Won't Fix) |

---

## 3. Prioritized Action Plan

### Critical / High Priority (Fix Immediately)

1. **`[CRIT-04]`** + **`[CRIT-06]`** + **`[CRIT-07]`** + **`[HIGH-13]`** Eliminate all destructive workspace cleanup/rollback bugs: validate `-WorktreePath` against registered non-primary worktrees strictly inside `<repo_root>/.worktrees/` before removal (never fall back to `Remove-Item -Recurse -Force` / `rm -rf` on unvalidated paths, and never fall through to full reset on missing paths); make default no-arg `clean-workspace.ps1`/`.sh` prune `.worktrees/*` and `workflow/*` branches **only** without running `git reset --hard HEAD` or `git clean -fdx` on the root repo (preserve `.env`, `node_modules/`, `.venv/`, and `-AllowDirty` work; gate root resets behind explicit `--reset-root` without `-x`); namespace workflow branches under `workflow/verify/*` and `workflow/feature/*`; and add `--exclude=.worktrees && git worktree prune` to `.opencode/agents/verifier.md:34`.
2. **`[HIGH-12]`** Fix hardcoded CWD-relative `skills/verify-and-fix/scripts/` (44 CLI invocations + 4 Markdown links) and `agents/*.agent.md` prompt paths by establishing a `<PLUGIN_ROOT>` resolution convention in `SKILL.md`/orchestrator/auditor templates and injecting `pluginRootDir` in `.opencode/plugins/verify-and-fix.js`.
3. **`[HIGH-14]`** + **`[HIGH-09]`** + **`[HIGH-10]`** Fix Orchestrator & Sub-Orchestrator Git/lifecycle contracts: add idempotent `setup-workspace.*` (Step 1) and safe worktree pruning (Step 7) to `agents/orchestrator.agent.md` and `.opencode/agents/orchestrator.md` for direct `@orchestrator` invocations, add `--repo-dir`/`--cwd` to `test-integrity`, pass `--allowed-files` in Gate 1, record `$iteration_start_head` at iteration start, branch all worktrees from `workflow/candidate-fixes` (not `HEAD`), and diff `$iteration_start_head..workflow/candidate-fixes` in Step 8.
4. **`[CRIT-03]`** Set executable mode `100755` (`git update-index --chmod=+x`) on all Linux/macOS native binaries and `.sh` scripts, plus defensive POSIX `os.chmod` in `decision_engine.py`.
5. **`[CRIT-05]`** Guard `path != dirPath` in `indexers/go/indexer.go` so `--dir .` (and dot-prefixed leaf dirs) indexes Go repos, and rebuild Go binaries across all 6 platforms.
6. **`[HIGH-03]`** Pass `encoding="utf-8", errors="replace"` to every `subprocess.run(..., text=True)` call in `decision_engine.py` (`L439`, `L845`).
7. **`[CRIT-02]`** + **`[MED-04]`** Pass explicit Cargo `--target <triple>` in `build-indexers.ps1`/`.sh`, replace `$IsWin` with `$IsWindows` for host tool checks, and restore `$env:GOOS`/`$env:GOARCH` (and `$env:JAVA_HOME`/`$env:PATH` per `[LOW-10]`) in `finally`; replace mislabeled `windows-arm64` PE binaries.
8. **`[HIGH-15]`** Fix `partition_work_units` concurrency isolation & input validation: normalize `target_files` with `posixpath.normpath` + leading `./` stripping before overlap detection, always union `target_symbols` into `exclusive_write` (closing both empty and partial write-lock bypasses), validate `isinstance(units, list)` and dict items (preventing non-list dict key-iteration crashes), and guard nullable fields (`target_files`, `target_symbols`, `dependencies`, `shared_read`, `symbol_reservation_locks`) with `or []` / `or {}`.
9. **`[HIGH-11]`** + **`[HIGH-08]`** + **`[MED-17]`** (#2) Harden Gate 2 (`get_test_file_checksums` / `test-integrity`): fail closed (`sys.exit(2)`) on `git ls-files` errors, check `baseline_data is not None`, use `git -c core.quotepath=false ls-files -z` with `:(icase)*test*` / `:(icase)*spec*`, match excluded dirs by path segment, and consider untracked test detection.
10. **`[HIGH-06]`** + **`[HIGH-04]`** + **`[MED-13]`** + **`[MED-16]`** (#2) Harden Gate 1 (`check_diff_boundary`) and Gate 3 (`check_inline_suppressions`): fix `.agent_harness/` `.lstrip("./")` bug + `posixpath.normpath` traversal protection, parse `diff --git` (supporting `--no-prefix` / `diff.noprefix = true`), renames, binary, mode-only, and quoted paths with hunk-state tracking (preventing content-line `+++ b/` spoofing), cover `test_*.py`, `__tests__/`, `.NET`/Java/Kotlin test conventions, and standalone linter/typecheck/test/Python/CI/container configs (`tsconfig.json`, `ruff.toml`, `.eslintrc*`, `pytest.ini`, `.golangci.yml`, `requirements*.txt`, `.github/workflows/*`, `Dockerfile*`, etc.), add `--allow-build-files` for authorized Tier 2 edits, and add missing Gate 3 patterns (`@ts-expect-error`, `#![allow(`, `#[expect(`, `#![expect(`, `cfg_attr(..., allow(`, whitespace-padded `#[ allow(`, `@Suppress(`, `@file:Suppress(`, `@SuppressWarnings (`, `eslint-disable`, `eslint-disable-line`, `biome-ignore`, `# ruff: noqa`, `# pyright: ignore`, `# mypy: ignore-errors`, C# `# pragma warning disable` / `#nullable disable`, Go `/* nolint */`, MSVC `#pragma warning(disable: ...)`, `@pytest.mark.skip`).
11. **`[HIGH-16]`** Implement Commit / Diff Review Mode (`--commit-range <base..head>` / `--files`) in `decision_engine.py ast-index` (wiring `active_seed_files` for PageRank boosting of modified files and direct callers) and update Step 1 across `SKILL.md`, `agents/orchestrator.agent.md`, and `.opencode/agents/orchestrator.md`.
12. **`[HIGH-07]`** + **`[HIGH-05]`** + **`[ROAD-02]`** Reconcile all 8 JSON schemas across all 3 agent trees + 1-Auditor `RawAuditReport` promotion, and wire Stage 3 (`tc`/Planner, `partition-units`), automated Gates 1–3, Gate 4 CDATA templates, and `execution_receipt` into all 3 `sub-orchestrator` specs.
13. **`[HIGH-02]`** Add a zero-dependency automated test suite (`unittest` + `node --test` + 8-language indexer golden fixtures + cross-tree schema-parity test).
14. **`[HIGH-01]`** + **`[CRIT-01]`** Deduplicate `.jar`/`.cjs`/`.py` into `skills/verify-and-fix/bin/common/` immediately (saves 62.67 MiB on checkout); build missing Linux/macOS C++/Rust native binaries via GitHub Actions matrix and distribute via GitHub Releases with SHA-256 verification.

### Medium Priority

15. **`[MED-12]`** + **`[MED-08]`** + **`[MED-16]`** (#1, #3, #4) + **`[MED-17]`** (#1, #3, #4) + **`[MED-19]`** (#4) Harden `decision_engine.py` reliability: prevent AST cache poisoning on indexer error/missing runtime/timeout, expose configurable `--timeout`, make AST cache writes atomic via temp file + `os.replace()`, decouple AST cache keys from `max_tokens`, normalize `./` paths in `compute_tombstone_hash` and `build_ast_index`, use `is not None` for `--diff-text`/`--text`/`--units-json`/`--payload`, wrap JSON parsing and validate `isinstance(..., dict)`/`isinstance(..., list)` and guard `or []` cleanly across `eval`, `partition-units`, `diff-hash`, `test-integrity`, and `ast-query`, clamp `detect_agentic_loop` `window >= 1`, fail closed on missing or corrupt `--history-file` in `diff-hash`, and wire `active_seed_files` (paired with `[HIGH-16]`).
16. **`[MED-20]`** Remove `"packages"` from the blanket directory ignore list in `decision_engine.py:728` and all 8 language indexers (or restrict NuGet `packages/` skipping strictly to repos with `packages.config`) so Full Codebase Mode works on JS/TS/Go/Python monorepos.
17. **`[MED-05]`** + **`[MED-11]`** Fix remaining `decision_engine.py` logic bugs (`canonicalize_diff` comments vs. C/C++/Rust syntax, file-qualified symbol graph keys, `calculate_auditor_pool` monotonicity/docs, `query_ast_index` error propagation, duplicate `unit_id` rejection, `eval` `test-integrity` exit code `2`, line-oriented `parse_anchored_editblocks` supporting empty blocks, embedded `=======`, and Markdown-fenced file headers).
18. **`[MED-23]`** + **`[MED-14]`** + **`[MED-06]`** + **`[MED-09]`** + **`[MED-19]`** (#1–#3) Fix indexer encoding, fidelity, & JSON correctness across Java/Kotlin (pass `-Dfile.encoding=UTF-8 -Dstdout.encoding=UTF-8` in `decision_engine.py:829,833`, write UTF-8 `PrintStream` + `StandardCharsets.UTF_8` in `getStandardFileManager`, `escapeJson` control characters `< 0x20`, `fileManager.use`, Java UTF-8 BOM handling + anonymous/nested class scoping, Kotlin UTF-8 BOM stripping + `\r?\n` annotation matching + `companion object` + balanced-paren signatures + single-expression/self-callee/class-qualification/block-comment-and-raw-string handling), C# (single-line XML doc, `*` stripping, constructors, `do`/`catch`/`switch`-expression/`case`-pattern complexity, properties or doc update), Rust (`Item::Mod`, `TraitItem::Fn` trait methods, `visit_expr_for_loop`), Go (`go/printer`/slicing including generic receivers, `*_test.go`), TS/JS (signature slicing, `VariableStatement` inner arrow leak, class arrow properties + `get`/`set` accessors), Python (`utf-8-sig` BOM handling, recursive class/def visitor), and C/C++ (`body.start_byte()` signature slicing for brace-init defaults, anonymous C `typedef struct`/`enum` naming, + header declarations or doc update).
19. **`[MED-18]`** + **`[MED-10]`** Fix workspace scripts: anchor `setup-workspace.*` and `git status` exclusion pathspecs (`":!/.agent_harness"`, `":!/.workflow_state.json"`, `":!/.worktrees"`) to `git rev-parse --show-toplevel`, detect/handle stale `workflow/candidate-fixes` and `.workflow_state.json` across sessions, support `ALLOW_DIRTY` env+positional in `setup-workspace.sh`, fix safe `.worktrees/` cleanup, and resolve the default branch dynamically in `clean-workspace.*`.
20. **`[MED-21]`** + **`[MED-15]`** + **`[MED-22]`** Fix Orchestrator tombstoning and multi-harness parity gaps: exclude `BLOCKED` from `unverified_tombstones` and route exhausted implementation outcomes to `exhausted_implementation_findings` across `SKILL.md`, `agents/orchestrator.agent.md`, and `.opencode/agents/orchestrator.md`; close OpenCode tool-denial gaps (`edit/patch/write: false` and 1-auditor rule in `.opencode/agents/orchestrator.md`, `edit/patch: false` in `.opencode/agents/verifier.md`, `shell/bash: false` in passive `auditor-synthesizer`/`planner`/`reviewer` agents), `.agent_harness/reproduce_*` copy hygiene in `sub-orchestrator`, and isolate `ctx.session.hook` from `ctx.skill` and skill-registration exceptions in `verify-and-fix.js`; decouple Claude Code, Codex CLI, and Cursor manifests from Antigravity-specific `agents/*.agent.md` frontmatter and tool names (`send_message`/`invoke_subagent`/`define_subagent`/`ask_question`).
21. **`[MED-01]`** + **`[MED-07]`** + **`[MED-03]`** (docs) + **`[MED-02]`** (docs) + **`[ROAD-03]`** (prompt rubric only) Replace all 171 hardcoded absolute paths across 11 markdown files with relative paths, align `SKILL.md:241` to `Workspace: "inherit"`, document `.NET 10` runtime requirement and prompt-level Auditor read-only caveat honestly, and add the 4-category anti-verbosity rubric to `reviewer` prompts.

### Low Priority / Defer

22. **`[LOW-08]`** + **`[LOW-11]`** Return non-zero exit codes (and emit stderr/error text even under `--format markdown`) on `status: "ERROR"` in `ast-index`/`ast-query`, clamp `max_concurrency >= 1` and deduplicate before sizing checks in `partition_work_units`, fix Gate 3 quoted-path / `\ No newline` tracking, prefer valid `JAVA_HOME` in `find_jdk_java_executable` and `indexers/build-indexers.sh` (preventing macOS `/usr/bin/javac` stub from overwriting `JAVA_HOME` to `/usr`), restrict `is_arm` to 64-bit ARM in `decision_engine.py` and `build-indexers.*`, and document maintainer build SDK prerequisites (`.NET 10 SDK`, Go, Cargo, JDK, Node).
23. **`[LOW-01]`**–**`[LOW-06]`** + **`[LOW-09]`** + **`[LOW-12]`**–**`[LOW-14]`** Fix the 4 broken relative links in `SKILL.md`, remove unused `import ast` in `decision_engine.py:17`, add Cursor to `SKILL.md:239-244` (and verify harness schemas before adding `"rules"` to `.claude-plugin`/`.codex-plugin`/`.cursor-plugin`), refresh `README.md` (including `workflow/`, `indexers/`, `bin/`, `decision_engine.py`, `ARCHITECTURAL_RECOMMENDATIONS.md`, and 8-agent inventory), fix `human_input_and_blockers.md:7` anchor and role enum, update `opencode-tools.md`, `antigravity-tools.md`, and `claude-tools.md` (`View` → `Read`), align implementer turn-exhaustion rollback wording across `workflow/roles/implementer.md` and agent definitions, fix `decision_logic.md` centrality formula & dependency wording, add `2.8 Sub-Orchestrator` to `workflow.md`, fix `compute_tombstone_hash` naming in `ARCHITECTURAL_RECOMMENDATIONS.md`, add root `LICENSE` (MIT) and harmonize `"license": "MIT"` across manifests, and remove misused Draft-07 meta-schema `$schema` URIs on runtime JSON files.
24. **`[LOW-07]`** + **`[LOW-10]`** Commit `Cargo.lock`/`package-lock.json`, remove lockfile deletion from `build-indexers.*` and `.gitignore`, switch to `cargo build --locked` / `npm ci --ignore-scripts`, verify SHA-256 on downloaded Kotlin compiler archives, and restore `$env:JAVA_HOME`/`$env:PATH` in `build-indexers.ps1` (bundle with `[CRIT-01]` CI matrix).
25. **`[ROAD-01]`**, **`[ROAD-04]`**, **`[ROAD-05]`** Defer `verify-mutant` (redesign for AST-capable languages starting with Python), v2 memory tiering/256 KB compaction, and `delta-test-gate` (use structured JUnit/TRX/JSON outputs if built later).

### Retain As-Is / Won't Fix

- **Do not** build a cross-harness read-only MCP server solely to restrict Auditor shell access (`[MED-02]`): high operational friction across 5 harnesses; document the prompt-level boundary clearly instead.
- **Do not** flip `SelfContained=true` on Roslyn C# builds (`[MED-03]`): would bloat repo/releases by ~450+ MiB across 6 platforms; document `.NET 10` or migrate to Tree-sitter C# later.
- **Do not** duplicate multi-language AST stub/literal detection inside Gate 1 (`[MED-13]`): high complexity and false-positive risk; keep semantic stub/hardcoding inspection in Gate 4 (Reviewer) and update Gate 1 docs.
- **Do not** pipe `canonicalize_diff` into Gate 4 Reviewer (`[ROAD-03]`): strips inline suppressions and docstrings that the Reviewer needs to see.
- **Do not** implement `--remaining-budget-ratio` (`[ROAD-06]`): unsupported by target harness runtimes.
