# Tool Mapping for Claude Code

When the workflow specifies actions, substitute Claude Code equivalents:

| Workflow Action | Claude Code Tool | Usage Notes |
| :--- | :--- | :--- |
| **Dispatch Subagent** | `Task` | Invokes specialized subagent tasks with designated prompts. |
| **Read File** | `View` | Windowed file reading with 1-based line indexing. |
| **Edit File** | `Edit` | Precise search/replace editing. |
| **Run Shell Command** | `Bash` | Executes terminal commands within the current workspace. |
| **Search Code** | `Grep` / `Glob` | File pattern matching and AST searches. |
| **Web Fetch** | `WebFetch` | Fetches external URLs. |
| **Human Escalation / Approval** | `AskUserQuestion` / prompt | Structured user question for Tier 3 irreversible decisions and blocked items. |
