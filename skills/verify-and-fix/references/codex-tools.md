# Tool Mapping for Codex CLI

When the workflow specifies actions, substitute OpenAI Codex CLI equivalents:

| Workflow Action | Codex CLI Tool | Usage Notes |
| :--- | :--- | :--- |
| **Dispatch Subagent** | `task` / `agent` | Multi-agent execution mode when enabled via CLI flags. |
| **Read File** | `read_file` / `read` | Read file lines. |
| **Edit File** | `edit_file` / `patch` | Scoped search/replace or patch editing. |
| **Run Shell Command** | `bash` / `execute_command` | Execute commands in the shell-only OS sandbox (built-in file, web, hook, and local MCP tools operate outside that base shell boundary unless container/VM-isolated). |
| **Deterministic Decision Engine & Scripts** | `bash` / `execute_command` | Execute `python <PLUGIN_ROOT>/scripts/decision_engine.py <subcommand>` and `<PLUGIN_ROOT>/scripts/setup-workspace.*` / `clean-workspace.*`. Resolve `<PLUGIN_ROOT>` from the parent directory of the loaded `SKILL.md`. |
| **Search Files** | `search` / `find` | Locate file patterns and symbols. |
| **Skill Invocation** | `skills` | Discovered from `~/.codex/skills/`, `.codex/skills/`, or `./skills/`. |
| **Human Escalation / Approval** | `ask_user` / prompt | Structured user prompt for Tier 3 irreversible decisions and blocked findings. |
