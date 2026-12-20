# Tool Mapping for Cursor

When the workflow specifies actions, substitute Cursor agent equivalents:

| Workflow Action | Cursor Tool | Usage Notes |
| :--- | :--- | :--- |
| **Read File** | `read_file` | Read line-range or full file contents. |
| **Edit File** | `edit_file` | Apply diffs or anchored replacements. |
| **Run Shell Command** | `terminal` / `run_terminal_command` | Execute shell tasks. Gated by Action Reversibility Taxonomy. |
| **Deterministic Decision Engine & Scripts** | `terminal` / `run_terminal_command` | Execute `python <PLUGIN_ROOT>/scripts/decision_engine.py <subcommand>` and `<PLUGIN_ROOT>/scripts/setup-workspace.*` / `clean-workspace.*`. Resolve `<PLUGIN_ROOT>` from the parent directory of the loaded `SKILL.md`. |
| **Search Code** | `codebase_search` / `grep` | Semantic and keyword symbol search. |
| **File Search** | `file_search` | Search files by pattern. |
| **Subagent Execution** | Subagent task mode | Delegated child tasks where supported. |
| **Human Escalation / Approval** | User input prompt | Interactive user confirmation for Tier 3 actions and blocked items. |
