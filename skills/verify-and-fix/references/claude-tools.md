# Tool Mapping for Claude Code

When the workflow specifies actions, substitute Claude Code equivalents:

| Workflow Action | Claude Code Tool | Usage Notes |
| :--- | :--- | :--- |
| **Dispatch Subagent** | `Task` | Invokes specialized subagent tasks with designated prompts. |
| **Read File** | `Read` | Windowed file reading with 1-based line indexing. |
| **Edit File** | `Edit` | Precise search/replace editing. |
| **Run Shell Command** | `Bash` | Executes terminal commands within the current workspace. |
| **Deterministic Decision Engine & Scripts** | `Bash` | Execute `python <PLUGIN_ROOT>/scripts/decision_engine.py <subcommand>` and `<PLUGIN_ROOT>/scripts/setup-workspace.*` / `clean-workspace.*`. Resolve `<PLUGIN_ROOT>` from `${CLAUDE_PLUGIN_ROOT}` or the parent directory of the loaded `SKILL.md`. |
| **Search Code** | `Grep` / `Glob` | File pattern matching and AST searches. |
| **Web Fetch** | `WebFetch` | Fetches external URLs. |
| **Human Escalation / Approval** | `AskUserQuestion` / prompt | Structured user question for Tier 3 irreversible decisions and blocked items. |
