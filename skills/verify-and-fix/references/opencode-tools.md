# Tool Mapping for OpenCode

When the workflow specifies actions, use OpenCode native tools:

| Workflow Action | OpenCode Tool | Usage Notes |
| :--- | :--- | :--- |
| **Dispatch Subagent** | `subagent` | Pass `agent` name (`"orchestrator"`, `"sub-orchestrator"`, `"auditor"`, `"auditor-synthesizer"`, `"verifier"`, `"planner"`, `"implementer"`, `"reviewer"`), `description`, `prompt`, and optionally `sessionID`. |
| **Read File** | `read` | Read contents of files with path and optional line ranges. |
| **Edit / Patch File** | `patch`, `edit`, `write` | Use `patch` with `patchText` (anchored blocks/diffs); use `edit` for targeted changes, or `write` to create files. |
| **Run Shell Command** | `shell` | Arguments: `command`, `workdir`, `timeout`, `background`. |
| **Deterministic Decision Engine & Scripts** | `shell` | Execute `python <PLUGIN_ROOT>/scripts/decision_engine.py <subcommand>` and `<PLUGIN_ROOT>/scripts/setup-workspace.*` / `clean-workspace.*`. `<PLUGIN_ROOT>` is injected as `pluginRootDir` by `.opencode/plugins/verify-and-fix.js` or resolved from the parent directory of the loaded `SKILL.md`. |
| **Search Files** | `grep`, `glob` | Search symbol patterns, regex matches, and directory trees. |
| **Web Fetch / Search** | `webfetch`, `websearch` | Web queries and external documentation retrieval. |
| **Skill Invocation** | `skill` | OpenCode's native `skill` tool to list and load skills. |
| **Human Escalation / Approval** | `ask_user` / prompt | Render structured question with decision context and actionable options for Tier 3 actions and blockers. |
