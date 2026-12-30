# Pilot — Empirical Code Audit & Remediation Plugin

Pilot is a multi-harness agent plugin that discovers, empirically reproduces, safely fixes, adversarially reviews, and integrates software defects across a repository, subdirectory, or git diff range.

Supported harnesses:
- **Antigravity**
- **Claude Code**
- **Codex**
- **OpenCode**

---

## How It Works

- **Four Specialist Roles:** Your active session coordinates four focused subagents — `auditor` (read-only discovery), `verifier` (deterministic Fail-to-Pass reproduction), `implementer` (scoped worktree patching), and `reviewer` (clean-context adversarial review of raw diffs and test logs).
- **Worktree Isolation & Safety Hooks:** Verification and patching run inside isolated git worktrees so your working branch stays clean. Safety hooks enforce workflow gates (e.g., `git push`, `main`/`master` merges, destructive deletes, package installs) and file boundaries while a Pilot workflow is active, plus Pilot-specific safeguards (`setup-workspace --reset-integration-branch`, `.worktrees/*` boundaries, and `workflow/candidate-fixes` merges/rebases/pushes) while leaving normal non-Pilot work untouched.
- **4-Gate Verification Pipeline:**
  1. **Boundary Gate:** Blocks path traversal, out-of-scope edits, existing test tampering, `.agent_harness/**` mutations during implementation, and unauthorized build/CI config edits (while allowing Stage 2 verifiers to author reproduction scripts under `.worktrees/verify-*/.agent_harness/`).
  2. **Test & Integrity Gate:** Runs reproduction and regression suites under a timeout guard, compares failures against a recorded baseline (failing closed on crashes or timeouts), and verifies existing test files were not altered.
  3. **Suppression Gate:** Rejects newly introduced inline linter or type suppressions (`# noqa`, `# type: ignore`, `@ts-ignore`, `eslint-disable`, etc.).
  4. **Adversarial Review Gate:** Evaluates the raw unified diff and test logs in a clean context window with no implementer history, capped at two total attempts (initial + one revision) shared across verification and review.
- **Resumable Bounded Iteration:** Tracks resolved fixes, disproven-finding tombstones, and oscillation detection in `.workflow_state.json` with automatic state compaction so multi-pass runs stay bounded and converge cleanly.

---

## Installation

### Prerequisites
- **Git** (with worktree support)
- **Python 3.10+** (standard library only; no `pip` packages required)
- **Node.js 20+** (only required for OpenCode)

### Antigravity (`agy` / App / IDE)
```bash
agy plugin install https://github.com/sibber5/pilot
```
- **Team / workspace sharing:** Place Pilot under `.agents/plugins/pilot` or reference a shared directory from `.agents/plugins.json`.

### Claude Code
Pilot ships a self-hosted Claude Code marketplace catalog ([`.claude-plugin/marketplace.json`](./.claude-plugin/marketplace.json)).

Install from your shell:
```bash
claude plugin install pilot --marketplace sibber5/pilot
```
Or inside an interactive session:
```text
/plugin install pilot --marketplace sibber5/pilot
```
- **Updates:** Run `claude plugin update pilot@sibber-pilot` (or enable auto-update for `sibber-pilot` under `/plugin` -> **Marketplaces**).
- **Team / repository setup:** Run `claude plugin marketplace add sibber5/pilot --scope project` (or configure `extraKnownMarketplaces` and `enabledPlugins` in `.claude/settings.json`).
- **Local development only:** Load a local checkout for a single session with `claude --plugin-dir ./pilot`.

### Codex (CLI & Desktop)
Pilot ships a Codex marketplace catalog ([`.agents/plugins/marketplace.json`](./.agents/plugins/marketplace.json)) alongside its Portable Agent Plugins manifest ([`plugin.json`](./plugin.json)). *(Codex plugins are supported in Codex CLI and Codex Desktop, not the IDE extension. Because Pilot bundles lifecycle safety hooks, it is distributed via a Git-backed marketplace rather than the public directory.)*

1. Add the marketplace and install Pilot via Codex CLI:
   ```bash
   codex plugin marketplace add sibber5/pilot
   codex plugin add pilot@sibber-pilot
   ```
   *(Alternatively, open `/plugins` after adding the marketplace to inspect and install interactively. Workspace admins can also sync `https://github.com/sibber5/pilot` from **Admin Console > Plugins > Import marketplace**.)*
2. Review and trust Pilot's safety hooks once via `/hooks`. Note that Codex denies blocked actions with an explanation rather than prompting interactively.
3. Update later with `codex plugin marketplace upgrade sibber-pilot`.
4. *(Optional)* Copy the role profiles from [`skills/audit-and-fix/references/codex-agents.toml.example`](./skills/audit-and-fix/references/codex-agents.toml.example) into `.codex/agents/` to configure per-role reasoning effort and disable shell access on `reviewer`.

### OpenCode (V2)
Pilot uses OpenCode's **V2** server plugin API (`setup(ctx)`; OpenCode V1 does not run V2 plugins).

Install from npm via the CLI (recommended):
```bash
opencode plugin add @sibber/pilot@latest
```
Or declare it in your project or global `opencode.json(c)`:
```json
{
  "$schema": "https://opencode.ai/config.json",
  "plugins": ["@sibber/pilot@latest"]
}
```
Alternatively, install directly from GitHub:
```bash
opencode plugin add github:sibber5/pilot
```

OpenCode exposes plugin skills to the agent via its `skill` tool rather than slash commands.

---

## Permissions & Troubleshooting

- **Non-interactive / CI mode (`CI=true` or `PILOT_NON_INTERACTIVE=true`):** Pilot's `PreToolUse` safety guard (`scripts/guard_tool.py`) and OpenCode's `permission.hook("evaluate")` automatically convert Tier 2 package-install and Tier 3 confirmation prompts (`ask` / `force_ask`) into hard `deny` verdicts so headless runs never hang or proceed past human gates.
- **`python` vs. `python3` hook resolution:** All three hook configs (`hooks.json`, `hooks/hooks.json`, `hooks/codex-hooks.json`) invoke `python ... || python3 ...` so stock macOS/Linux environments without a `python` shim still execute the guard. Ensure Python 3.10+ is available as either `python` or `python3` on `PATH`. In Claude Code, `hooks/hooks.json` also sets `"onFailure": "block"` so broken hook invocations fail closed.
- **Codex hook trust:** After installing in Codex, approve Pilot's hooks once via `/hooks`. Codex `PreToolUse` does not support interactive `ask` decisions, so Tier 2 package-install prompts, Tier 3 actions, and Gate 1 violations emit `deny` with an explanation.
- **Destructive workspace reset & finalization:** Passing `--reset-root` to `clean-workspace.sh` or `-ResetRoot` to `clean-workspace.ps1` runs `git reset --hard HEAD` and `git clean -fd` on the primary checkout, and passing `--reset-integration-branch` / `-ResetIntegrationBranch` to `setup-workspace` force-resets `workflow/candidate-fixes`; both are gated as Tier 3 actions. Passing `--finalize` / `-Finalize` marks `.workflow_state.json` as `COMPLETED` so safety hooks deactivate cleanly after a run finishes (artifacts are excluded locally via `.git/info/exclude`).
- **Feature-worktree allowlists:** During Stage 4 implementation, per-unit allowlists live outside the feature worktree at `<primary_repo>/.agent_harness/units/<unit_id>/allowed_files.json`. Edits to `.agent_harness/**` and existing test files are denied inside `workflow/feature/*` worktrees to prevent self-modifying policies or F2P test tampering.

---

## Documentation & Development

See [`docs/README.md`](./docs/README.md) for the full architecture specifications and research references.

To run the test and validation suite locally when contributing (all harness validators also run in CI):
```bash
python -m unittest discover -s tests -v
node --test tests/opencode_plugin.test.mjs
npm pack --dry-run --json

# Harness CLI validators (run whichever CLIs you have installed):
agy plugin validate --json .
claude plugin validate --strict .
codex plugin marketplace add . --json && codex plugin list --available --json
```

### Releasing
1. Bump `version` identically across [`package.json`](./package.json), [`plugin.json`](./plugin.json), [`.antigravity-plugin/plugin.json`](./.antigravity-plugin/plugin.json), and [`.claude-plugin/plugin.json`](./.claude-plugin/plugin.json) (enforced by CI) and push to `main` (this automatically updates the Git-hosted Claude Code `sibber-pilot` marketplace, Codex `sibber-pilot` marketplace, and Antigravity direct GitHub installs).
2. Tag and push `vX.Y.Z` to trigger [`.github/workflows/release.yml`](./.github/workflows/release.yml), which verifies version alignment, runs the test suite, publishes `@sibber/pilot` to npm via OIDC Trusted Publishing, pushes the Claude Code `pilot--vX.Y.Z` version tag, and publishes a GitHub Release with `pilot-vX.Y.Z.zip`.

## License
MIT
