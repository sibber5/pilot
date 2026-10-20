# Tool Mapping for Codex CLI

When the workflow specifies actions, substitute OpenAI Codex CLI equivalents:

| Workflow Action | Codex CLI Tool | Usage Notes |
| :--- | :--- | :--- |
| **Dispatch Subagent** | `task` / `agent` | Multi-agent execution mode when enabled via CLI flags. |
| **Read File** | `read_file` / `read` | Read file lines. |
| **Edit File** | `edit_file` / `patch` | Scoped search/replace or patch editing. |
| **Run Shell Command** | `bash` / `execute_command` | Execute commands in the sandboxed workspace. |
| **Search Files** | `search` / `find` | Locate file patterns and symbols. |
| **Skill Invocation** | `skills` | Discovered from `~/.codex/skills/`, `.codex/skills/`, or `./skills/`. |
| **Human Escalation / Approval** | `ask_user` / prompt | Structured user prompt for Tier 3 irreversible decisions and blocked findings. |
