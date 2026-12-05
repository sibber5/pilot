# Multi-Harness Agent Generation (Single Source of Truth)

All **40 native agent files** across the 5 supported AI harnesses are **auto-generated** from a single source of truth so that role prompts, invariants, and Draft-07 JSON schemas never drift across harnesses.

> **Do NOT hand-edit files under:**
> - `agents/*.agent.md` (Antigravity CLI)
> - `.opencode/agents/*.md` (OpenCode)
> - `.claude-plugin/agents/*.md` (Claude Code)
> - `.codex-plugin/agents/*.md` (Codex CLI)
> - `.cursor-plugin/agents/*.md` (Cursor)
>
> Any direct edits will be rejected by `python scripts/generate_agents.py --check` and `tests/test_schema_and_link_parity.py`.

---

## 1. Source-of-Truth Files (What to Edit)

| What You Want to Change | File(s) to Edit |
|---|---|
| **Role instructions, lifecycle steps, or invariants** | [`scripts/agent_templates/<role>.md`](./) (8 canonical templates: `orchestrator.md`, `sub-orchestrator.md`, `auditor.md`, `auditor-synthesizer.md`, `verifier.md`, `planner.md`, `implementer.md`, `reviewer.md`) |
| **Role Draft-07 JSON output schema** | [`workflow/roles/<role>.md`](../../workflow/roles/) — the generator extracts each role's single Draft-07 JSON schema block verbatim and injects it into `{{JSON_SCHEMA}}` across all 5 harness trees |
| **Per-harness YAML frontmatter, tool permissions, sandbox flags, or tool-name mappings** | [`scripts/agent_templates/harnesses.json`](./harnesses.json) |
| **Generator logic or output layout** | [`scripts/generate_agents.py`](../generate_agents.py) |

---

## 2. How Generation Works

1. `scripts/generate_agents.py` reads [`harnesses.json`](./harnesses.json) to enumerate the 8 roles and 5 target harnesses.
2. For each role, it extracts the canonical Draft-07 JSON Schema verbatim from `workflow/roles/<role>.md` and validates the schema `title`.
3. For each `(harness, role)` pair, it:
   - Renders harness-native YAML frontmatter from `harnesses.json`.
   - Stamps the `<!-- AUTO-GENERATED ... -->` notice immediately after the closing `---` (preserving line-1 YAML frontmatter parsing).
   - Substitutes `{{JSON_SCHEMA}}` (preserving indentation) and all harness-specific tokens (`{{TOOL_REF}}`, `{{ESCALATE_TOOL}}`, `{{DISPATCH_*}}`, `{{AUDITOR_READONLY_NOTE}}`, `{{DELIVERY_EXTRA}}`, etc.).
   - Fails fast if any generator placeholder remains unresolved.
   - Writes the resulting file with LF line endings.

---

## 3. Maintainer Commands & CI Automation

```bash
# 1. Regenerate all 40 agent files across all 5 harnesses
python scripts/generate_agents.py

# 2. Verify zero drift between source of truth and committed agent files
python scripts/generate_agents.py --check

# 3. Run the full parity & unit test suite
python -m unittest discover -s tests -v
```

**CI Automation ([`.github/workflows/generate-agents.yml`](../../.github/workflows/generate-agents.yml)):**
- On **pull requests** touching `scripts/generate_agents.py`, `scripts/agent_templates/**`, `workflow/roles/**`, or any generated agent directory, CI runs `generate_agents.py --check` and `tests/test_schema_and_link_parity.py`.
- On **pushes to `main`** touching source-of-truth files (or manual **Actions → Generate & Sync Multi-Harness Agents → Run workflow**), CI regenerates all 40 agent files, runs parity tests, and opens/updates a PR (`chore/regenerate-agent-files` → `main`) if any generated file changed.

---

## 4. Common Maintainer Recipes

- **Update a role's behavior across all harnesses:** Edit `scripts/agent_templates/<role>.md`, run `python scripts/generate_agents.py`, then run `python -m unittest tests/test_schema_and_link_parity.py -v`.
- **Update a JSON output contract:** Edit the Draft-07 JSON Schema block inside `workflow/roles/<role>.md`, then run `python scripts/generate_agents.py`. All 5 harness trees update automatically.
- **Adjust tool permissions for one harness:** Edit that harness's `frontmatter` or `tokens` section in [`harnesses.json`](./harnesses.json), then run `python scripts/generate_agents.py`.
- **Add a new AI harness:** Add a new entry under `"harnesses"` in [`harnesses.json`](./harnesses.json), create its `skills/verify-and-fix/references/<harness>-tools.md` mapping and plugin manifest, run `python scripts/generate_agents.py`, and add the new directory to [`tests/test_schema_and_link_parity.py`](../../tests/test_schema_and_link_parity.py).
