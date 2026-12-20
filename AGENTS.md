# Pilot Repository Map

Pilot is a multi-harness agent plugin providing an empirical code audit and remediation workflow (`/audit-and-fix`) for **Antigravity**, **Claude Code**, **Codex**, and **OpenCode**.

## Key Layout
- `.antigravity-plugin/plugin.json` — Antigravity v1 manifest (auto-discovers `skills/`, `agents/`, `rules/`, `hooks.json`).
- `plugin.json` & `.agents/plugins/marketplace.json` — Portable Agent Plugins 1.0.0 manifest (`extensions["com.openai"]` wires `hooks/codex-hooks.json`) and self-hosted Codex marketplace catalog.
- `.claude-plugin/plugin.json` & `.claude-plugin/marketplace.json` — Claude Code manifest (points to `claude-agents/`; auto-discovers `skills/` and `hooks/hooks.json`) and self-hosted marketplace catalog.
- `package.json` & `index.js` — Scoped npm package (`@sibber/pilot`) and OpenCode V2 server plugin entrypoint (`.opencode/plugins/pilot.js`).
- `.github/workflows/ci.yml` & `.github/workflows/release.yml` — CI verification and tag-driven (`v*.*.*`) npm OIDC Trusted Publishing workflow.
- `scripts/guard_tool.py` — Shared `PreToolUse` safety guard (`--harness antigravity|claude|codex`).
- `skills/audit-and-fix/` — Coordinator `SKILL.md`, zero-dependency `scripts/pilot_gate.py`, workspace scripts (`setup-workspace`, `clean-workspace`), and `references/`.
- `agents/`, `claude-agents/` — 4 specialist roles (`auditor`, `verifier`, `implementer`, `reviewer`) with identical harness-neutral Markdown bodies (OpenCode loads shared bodies directly from `agents/` via `.opencode/plugins/pilot.js`).
- `tests/` — Python `unittest` suite and Node `node --test` suite.
- `docs/` — Architecture specifications and 2026 research dossiers ([docs/README.md](./docs/README.md)).

## Verification
Run the applicable harness validators and test suites before finishing plugin changes (all run in [`.github/workflows/ci.yml`](./.github/workflows/ci.yml)):
- **Antigravity:** `agy plugin validate --json .`
- **Claude Code:** `claude plugin validate --strict .`
- **Codex:** `codex plugin marketplace add . --json && codex plugin list --available --json`
- **OpenCode / npm:** `node --test tests/opencode_plugin.test.mjs && npm pack --dry-run --json`
- **Cross-harness & core tests:** `python -m unittest discover -s tests -v`

## Conventions
- Keep `skills/audit-and-fix/SKILL.md` under 14 KB (Antigravity truncates skill bodies at 24,000 bytes).
- Use calm, direct, rationale-backed instructions. Omit manual scratchpad-reasoning prompts because modern frontier models reason natively and asking them to emit internal reasoning can trigger refusals.
- Keep `pilot_gate.py` and `guard_tool.py` dependency-free (Python 3.10+ stdlib only).
