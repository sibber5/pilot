# Tool Mapping for Antigravity CLI

When the workflow specifies actions, use the corresponding Antigravity CLI native tools:

| Workflow Action | Antigravity CLI Tool | Usage Notes |
| :--- | :--- | :--- |
| **Register Subagent Type** | `define_subagent` | Dynamically register custom subagent types (`auditor`, `verifier`, etc.) if not pre-registered in harness configuration. |
| **Dispatch Subagent** | `invoke_subagent` | Pass `TypeName` (registered type or `"self"` with role overrides), `Role`, `Prompt`, and `Workspace` (`"inherit"` for read-only auditor, `"branch"` for verifier/implementer). |
| **Communicate with Subagent** | `send_message` | Send messages using `Recipient: <conversationId>` returned by `invoke_subagent`. Subagents MUST use `send_message` to report results. |
| **Read File** | `read_file` | Supports `Path`, `StartLine`, `EndLine`, `ByteOffset`. |
| **Write File** | `write_file` | Used to create new files or overwrite with full content. |
| **Edit File** | `edit_file` | Targeted contiguous `Target` and `Replacement` string blocks. When parsing anchored search/replace blocks (`<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE`), map the SEARCH content to `Target` and REPLACE content to `Replacement` (or use `decision_engine.py parse-editblocks`). |
| **Run Shell Command** | `run_command` | Execute commands via pwsh on Windows / bash on Linux. Set `WaitMsBeforeAsync` appropriately. |
| **Deterministic Decision Engine** | `run_command` | Execute `python skills/verify-and-fix/scripts/decision_engine.py` subcommands: `tc`, `auditor-pool`, `verifier-pool`, `partition-units`, `diff-hash`, `tombstone-hash`, `test-integrity`, `check-boundary`, `check-suppressions`, `parse-editblocks`. |
| **Human Escalation Modal** | `ask_question` | Multi-choice interactive modal for Tier 3 approvals and blockers. Projects `decision_context` to `question` and `actionable_options[].label` to `options`. |
| **Web Search** | `search_web` | Query external documentation or error resolutions. |
| **Inspect Running Tasks** | `manage_task` | Inspect or terminate background subagents or commands. |
