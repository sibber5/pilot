# Pilot Repository Map

Pilot is a multi-harness agent plugin providing an empirical code audit and remediation workflow (`/audit-and-fix`) for **Antigravity**, **Claude Code**, **Codex**, and **OpenCode**.

> **Contributor map vs. runtime rule:** This root `AGENTS.md` guides repository contributors and is intentionally ignored by Antigravity at plugin runtime. User-facing runtime rules live in [`rules/AGENTS.md`](./rules/AGENTS.md).

## Key Layout
- `.antigravity-plugin/plugin.json` — Antigravity v1 manifest (takes precedence over root `plugin.json`; auto-discovers `skills/`, `agents/`, `rules/`, and root `hooks.json`).
- `plugin.json` & `.agents/plugins/marketplace.json` — Portable Agent Plugins 1.0.0 manifest (`extensions["com.openai"]` wires `./hooks/codex-hooks.json`) and self-hosted Codex marketplace catalog (`sibber-pilot`).
- `.claude-plugin/plugin.json` & `.claude-plugin/marketplace.json` — Claude Code manifest (points to `claude-agents/`; auto-discovers `skills/` and `hooks/hooks.json`) and self-hosted marketplace catalog (`sibber-pilot`).
- `package.json`, `index.js`, & `.opencode/plugins/pilot.js` — Scoped npm package (`@sibber/pilot`) and zero-dependency OpenCode V2 server plugin entrypoint.
- `hooks.json`, `hooks/hooks.json`, `hooks/codex-hooks.json`, & `scripts/guard_tool.py` — Per-harness `PreToolUse` safety hook configs (`./scripts/guard_tool.py`, `${CLAUDE_PLUGIN_ROOT}`, `${PLUGIN_ROOT}`) invoking the shared guard (`--harness antigravity|claude|codex`).
- `skills/audit-and-fix/` — Coordinator `SKILL.md`, zero-dependency `scripts/pilot_gate.py`, workspace scripts (`setup-workspace`, `clean-workspace` in `.sh`/`.ps1`), and on-demand `references/` (including `codex-agents.toml.example`).
- `agents/`, `claude-agents/` — Four specialist roles (`auditor`, `verifier`, `implementer`, `reviewer`) with identical harness-neutral Markdown bodies (OpenCode loads `agents/*.md` directly via `.opencode/plugins/pilot.js`).
- `rules/AGENTS.md` & `assets/logo.svg` — Always-on Antigravity plugin rule and shared plugin icon.
- `.github/workflows/ci.yml` & `.github/workflows/release.yml` — Cross-OS CI + harness CLI validators, and tag-driven (`v*.*.*`) npm OIDC Trusted Publishing / GitHub Release workflow.
- `tests/` — Python `unittest` suite (`test_guard_tool.py`, `test_manifests_and_hygiene.py`, `test_pilot_gate.py`, `test_workspace_scripts.py`) and Node suite (`opencode_plugin.test.mjs`).
- `docs/` — Architecture specifications and research dossiers ([`docs/README.md`](./docs/README.md)).

## Verification
Run the applicable harness validators and test suites before finishing changes (all run in [`.github/workflows/ci.yml`](./.github/workflows/ci.yml)):
- **Antigravity:** `agy plugin validate --json .` *(must have 0 errors and only the 3 expected multi-tool warnings on `AGENTS.md`, `hooks/hooks.json`, and shadowed root `plugin.json`)*.
- **Claude Code:** `claude plugin validate --strict .`
- **Codex:** `codex plugin marketplace add . --json && codex plugin list --available --json`
- **OpenCode / npm:** `node --test tests/opencode_plugin.test.mjs && npm pack --dry-run --json`
- **Cross-harness & core tests:** `python -m unittest discover -s tests -v`
- **Workspace scripts** *(when edited)*: `bash -n skills/audit-and-fix/scripts/*.sh` (PowerShell AST parsing is covered by `tests/test_workspace_scripts.py`).

## Releasing
When cutting a new release:
1. Bump `version` (`MAJOR.MINOR.PATCH`) identically across [`package.json`](./package.json), [`plugin.json`](./plugin.json), [`.antigravity-plugin/plugin.json`](./.antigravity-plugin/plugin.json), and [`.claude-plugin/plugin.json`](./.claude-plugin/plugin.json) (enforced by CI; keep `version` omitted from [`.claude-plugin/marketplace.json`](./.claude-plugin/marketplace.json) so `plugin.json` stays canonical).
2. Run the verification checks above, commit, and push to `main` (updating the Git-hosted Claude Code `sibber-pilot` marketplace, Codex `sibber-pilot` marketplace, and Antigravity GitHub installs).
3. Create and push an annotated `v<MAJOR.MINOR.PATCH>` tag matching the manifest version. [`.github/workflows/release.yml`](./.github/workflows/release.yml) automatically validates all harnesses, publishes `@sibber/pilot` to npm via OIDC Trusted Publishing with provenance, pushes the Claude Code `pilot--v<MAJOR.MINOR.PATCH>` version tag, and publishes a GitHub Release with `pilot-v<MAJOR.MINOR.PATCH>.zip`.
4. Do not push commits or release tags without explicit human approval. If an npm OIDC publish fails because an unused Trusted Publisher binding expired, ask the maintainer to re-save the `sibber5/pilot` (`release.yml`) Trusted Publisher on npmjs.com before retrying.

## Conventions
- **Cross-harness parity:** Keep `agents/*.md` and `claude-agents/*.md` Markdown bodies byte-for-byte in sync (only YAML frontmatter differs). Use only verified Antigravity built-in tool names in `agents/*.md` (`test_antigravity_agents_use_only_verified_tools`), and keep Codex paths in `plugin.json` (`extensions["com.openai"]`) prefixed with `./`.
- **Skill & prompt hygiene:** Keep `skills/audit-and-fix/SKILL.md` under 14 KB (Antigravity truncates skill bodies at 24,000 bytes) and keep `<` and `>` out of `SKILL.md` frontmatter `description`. Use calm, direct, rationale-backed instructions; omit manual `<scratchpad>` prompts because modern frontier models reason natively and asking them to emit internal reasoning can trigger refusals.
- **Zero-dependency runtime & clean tarball:** Keep `pilot_gate.py` and `guard_tool.py` dependency-free (Python 3.10+ stdlib only) and `.opencode/plugins/pilot.js` zero-dependency ESM (Node 20+). Keep `package.json` `"files"` free of `tests/`, `docs/`, `.github/`, `__pycache__/`, and `node_modules/`.
- **Markdown links:** Keep all non-code relative Markdown links valid across the repository (enforced by `tests/test_manifests_and_hygiene.py`).
