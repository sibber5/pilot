# Harness Tool & Subagent Invocation Reference

Use the native primitives for the active harness. All four harnesses run the same `skills/audit-and-fix/scripts/pilot_gate.py` CLI and workspace lifecycle scripts. Throughout `SKILL.md`, `<SKILL_ROOT>` denotes the concrete absolute `skills/audit-and-fix` directory (distinct from manifest/hook template variables `${CLAUDE_PLUGIN_ROOT}` / `${PLUGIN_ROOT}`, which are not expanded in skill or reference files).

> **Trust boundary note:** `PreToolUse` / `Stop` hooks and permission guards are an honest-mistake guard only; when auditing or executing untrusted repositories, run `verifier` and `implementer` inside a hardened container or microVM.

## Google Antigravity (`agy` / App / IDE)
- **Skill root resolution (`<SKILL_ROOT>`):** Parent directory of the loaded `SKILL.md` (`skills/audit-and-fix`).
- **Spawn specialist subagent:** Call `invoke_subagent`:
  - `TypeName`: `"auditor"`, `"verifier"`, `"implementer"`, or `"reviewer"`
  - `Role`: short 2–5 word label (for example, `"Correctness Auditor"`)
  - `Workspace`: `"inherit"` (subagents operate inside `.worktrees/<id>` paths managed by the coordinator so root `.agent_harness/` and git state stay synchronized)
  - `Prompt`: include the target worktree/scope path (and your conversation ID if requesting async `send_message` delivery). When a patch alters public signatures, include affected caller file paths for `reviewer` (since Antigravity `reviewer` has `read_file` only, without `grep`/`glob`).
- **File & shell tools:** `read_file`, `edit_file`, `write_file`, `run_command`.
- **Human escalation (Tier 3 / `BLOCKED`):** `ask_question`.
- **Safety hooks:** Root `hooks.json` runs `scripts/guard_tool.py --harness antigravity` on `PreToolUse` (`run_command|edit_file|write_file`) and `--event stop` on `Stop` (reminding to finalize active `.workflow_state.json`, loop-guarded via `continuationActive`). User hooks return `force_ask` or `deny` (exit `0`; Antigravity user/workspace hooks fail open on runtime crash because `hooks.json` does not support `onFailure`). During `STAGE_1*`, quote-aware shell filtering allows read-only inspection commands (defined canonically in `scripts/policy.json`, blocking `git -c` / `--ext-diff`, redirections, subshells, and mutating commands) plus canonical Stage 1 lifecycle scripts (`pilot_gate.py` restricted to Stage 1 subcommands and `clean-workspace`); during active workflows, Tier 2 package installs require `force_ask` (CI: `deny`), premature `git commit` inside `.worktrees/feature-*` is denied, primary-checkout file edits outside `.agent_harness/**` (including direct edits to `.workflow_state.json`) are denied, edits inside `.worktrees/verify-*` are restricted strictly to `.agent_harness/*`, and `setup-workspace --reset-integration-branch` is Tier 3 gated even when workflow state is inactive.
- **Notes:** Because Antigravity's built-in tool set has no dedicated `grep`/`glob` tools, `agents/auditor.md` includes `run_command` under `commandExecutionPolicy: sandbox` for read-only inspection (`git diff`, `git grep`, `rg`), reinforced by `guard_tool.py`'s `STAGE_1_AUDIT` read-only shell filter.

## Anthropic Claude Code
- **Skill root resolution (`<SKILL_ROOT>`):** Resolve to the concrete absolute parent directory of the loaded `SKILL.md` (the skill base directory). Never emit literal `${CLAUDE_PLUGIN_ROOT}` variables in shell commands (they are not expanded inside reference files and are rejected by `guard_tool.py`'s Stage 1 path validation).
- **Spawn specialist subagent:** Call the `Agent` tool (renamed from `Task` in Claude Code 2.1.63) with:
  - `subagent_type`: `"pilot:auditor"`, `"pilot:verifier"`, `"pilot:implementer"`, or `"pilot:reviewer"`
  - Pass the target worktree/scope path in the prompt.
- **File & shell tools:** `Read`, `Grep`, `Glob`, `Edit`, `Write`, `Bash` (or `PowerShell`).
- **Human escalation (Tier 3 / `BLOCKED`):** `AskUserQuestion`.
- **Safety hooks:** `hooks/hooks.json` runs `scripts/guard_tool.py --harness claude` (`python` with `python3` fallback, `onFailure: "block"`) on `PreToolUse` (`Bash|PowerShell|Edit|Write|NotebookEdit`) and `--event stop` on `Stop` (loop-guarded via `stop_hook_active`). Parses Claude Code's `agent_type` field (normalizing `pilot:<role>`) to enforce per-role boundaries deterministically alongside phase, Tier 2 package-install, and premature-commit guards, returning `hookSpecificOutput.permissionDecision` (`ask` or `deny`, exit `0`).
- **Notes:** `claude-agents/auditor.md` restricts tools to `[Read, Grep, Glob]` (disallowing `Bash`/`PowerShell`); pass diff file lists from Stage 0 in the prompt. `claude-agents/reviewer.md` sets `omitClaudeMd: true` for clean-context adversarial review; plugin subagents intentionally omit `hooks`, `mcpServers`, `permissionMode`, and `initialPrompt` because Claude Code ignores them in plugin-scoped agents.

## OpenAI Codex
- **Skill root resolution (`<SKILL_ROOT>`):** Resolve to the concrete absolute parent directory of the loaded `SKILL.md` (the skill base directory). Never emit literal `${PLUGIN_ROOT}` variables in shell commands (they are not expanded inside reference files and are rejected by `guard_tool.py`'s Stage 1 path validation).
- **Spawn specialist subagent:** Delegate using Codex's native subagent workflow (in parallel for read-heavy audit/verification pools). Users can optionally copy [codex-agents.toml.example](./codex-agents.toml.example) into `.codex/agents/` to pin role-specific profiles (`model_reasoning_effort`, `sandbox_mode = "read-only"` on `auditor`/`reviewer`, `features.shell_tool = false` on `reviewer`). **Stock install fallback:** If `.codex/agents/<role>.toml` is not installed, read `<SKILL_ROOT>/../../agents/<role>.md` (using the concrete resolved `<SKILL_ROOT>` path) once per stage and embed its role contract, boundaries, and output JSON schema in the delegated subagent prompt.
- **Skill discovery note (Codex CLI 0.176+):** Codex CLI omits skill `description` text from the initial skill catalog by default (`omit_skill_descriptions = true`). Pilot ships `skills/audit-and-fix/agents/openai.yaml` with `allow_implicit_invocation: false` to prevent accidental triggers from bare name matching; invoke Pilot explicitly with `$audit-and-fix`.
- **File & shell tools:** Native file read/search, `apply_patch`, and `Bash`/shell.
- **Human escalation (Tier 3 / `BLOCKED`):** Pause and ask the user directly.
- **Safety hook:** `hooks/codex-hooks.json` (wired via `extensions["com.openai"].hooks` in root `plugin.json`) runs `scripts/guard_tool.py --harness codex` on `PreToolUse` (`Bash|apply_patch`). Users must trust the hook once via `/hooks`. Because Codex `PreToolUse` does not support `permissionDecision: "ask"` (and fails open on hook timeout/crash), Tier 2 package installs, Tier 3 actions, and Gate 1 violations emit `"deny"`.

## OpenCode
- **Skill root resolution (`<SKILL_ROOT>`):** Injected automatically by `.opencode/plugins/pilot.js` (replaces `<SKILL_ROOT>` and appends OpenCode tool mapping to the loaded skill body; during active workflows only, `session:context` adds a brief 2-line script-root reminder for resumed sessions, leaving unrelated sessions untouched).
- **Spawn specialist subagent:** Call `subagent` with `agent: "auditor"`, `"verifier"`, `"implementer"`, or `"reviewer"`. Native `steps` ceilings (`15/10/8/6`) are registered by the plugin.
- **File & shell tools:** `read`, `grep`, `glob`, `edit`, `patch`, `write`, `shell` / `bash`.
- **Human escalation (Tier 3 / `BLOCKED`):** Prompt the user directly.
- **Safety hook:** `.opencode/plugins/pilot.js` registers `ctx.permission.hook("evaluate")` with a zero-subprocess fast path for inactive sessions (still intercepting `setup-workspace --reset-integration-branch` and worktree edits), delegating active evaluations to `scripts/guard_tool.py --harness opencode`. `auditor` denies `edit`/`write`/`patch`/`shell`/`bash` by default via V2 permissions and derives its read-only shell allowlist dynamically from `scripts/policy.json` in exact parity with `guard_tool.py`.
