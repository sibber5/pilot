#!/usr/bin/env python3
"""PreToolUse / permission safety guard for Pilot across Antigravity, Claude Code, Codex, and OpenCode.

Enforces:
1. Tier 3 irreversible command gating (git push, main/master/default_branch merge/rebase/delete,
   git reset --hard outside .worktrees/, git clean -f / checkout -- / restore outside .worktrees/,
   file deletion outside .worktrees/, clean-workspace --reset-root / -ResetRoot).
2. Stage 1 read-only shell filtering (auditor / STAGE_1_AUDIT).
3. Gate 1 active feature-worktree and verify-worktree file boundary protection (denying
   .agent_harness/** and existing test files in feature worktrees; enforcing per-unit allowlists
   under <primary_root>/.agent_harness/units/<unit_id>/allowed_files.json; restricting verify
   worktrees to .agent_harness/*).

Activates only when Pilot workflow state is active in the workspace so normal
non-Pilot sessions experience zero interference.
"""

from __future__ import annotations

import argparse
import json
import os
import posixpath
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

def _load_policy() -> dict[str, Any]:
    policy_path = Path(__file__).resolve().parent / "policy.json"
    return json.loads(policy_path.read_text(encoding="utf-8"))


_POLICY = _load_policy()


def _compile_patterns(entries: list[dict[str, Any]]) -> tuple[re.Pattern[str], ...]:
    return tuple(
        re.compile(e["pattern"], re.IGNORECASE if e.get("ignore_case") else 0)
        for e in entries
    )


TEST_FILE_PATTERNS = _compile_patterns(_POLICY["test_file_patterns"])
BUILD_CONFIG_PATTERNS = _compile_patterns(_POLICY["build_config_patterns"])

PATCH_FILE_RE = re.compile(
    r"^\*\*\*\s+(?:Update|Add|Delete)\s+File:\s*(.+?)\s*$"
    r"|^\*\*\*\s+Move\s+to:\s*(.+?)\s*$",
    re.MULTILINE,
)

POWERSHELL_RM_ALIASES = set(_POLICY["powershell_rm_aliases"])
DEFAULT_PROTECTED_BRANCHES = set(_POLICY["default_protected_branches"])
DEFAULT_INTEGRATION_BRANCH = "workflow/candidate-fixes"
TERMINAL_WORKFLOW_PHASES = set(_POLICY["terminal_workflow_phases"])
DYNAMIC_PATH_CHARS_RE = re.compile(r"[$`*?\[]")
STALE_STATE_HINT = str(_POLICY["stale_state_hint"])
STAGE1_READONLY_GIT_SUBCMDS = set(_POLICY["readonly_git_subcommands"])
STAGE1_READONLY_CMDS = set(_POLICY["readonly_shell_commands"])
PACKAGE_INSTALL_CMDS: dict[str, set[str]] = {
    k.lower(): {s.lower() for s in v}
    for k, v in (_POLICY.get("package_install_commands") or {}).items()
}
PLUGIN_ROOT_DIR = Path(__file__).resolve().parents[1]
PILOT_GATE_SCRIPT = (PLUGIN_ROOT_DIR / "skills" / "audit-and-fix" / "scripts" / "pilot_gate.py").resolve()
CLEAN_WORKSPACE_SCRIPTS = {
    (PLUGIN_ROOT_DIR / "skills" / "audit-and-fix" / "scripts" / name).resolve()
    for name in ("clean-workspace.sh", "clean-workspace.ps1")
}
STAGE1_ALLOWED_PILOT_GATE_SUBCMDS = {
    "auditor-pool",
    "merge-audits",
    "validate-report",
    "update-state",
    "test-integrity",
}
STAGE1_ALLOWED_UPDATE_PHASES = ("STAGE_1", "STAGE_2")
STOP_BYPASS_REASONS = {
    "USER_CANCELED",
    "ERROR",
    "MAX_INVOCATIONS",
    "MAX_FORCED_INVOCATIONS",
    "MAX_TOKEN_BUDGET_EXCEEDED",
}
WORKER_AGENT_NAMES = {"auditor", "verifier", "implementer", "reviewer"}
PRIMARY_GUARD_PHASE_PREFIXES = ("STAGE_1", "STAGE_2", "STAGE_3", "STAGE_4", "STAGE_5")
UNSAFE_READONLY_GIT_GLOBAL_FLAGS = {"--config-env", "--exec-path", "--git-dir", "--work-tree"}
ONLY_MATCHING_SHORT_O_CMDS = {"rg", "grep", "egrep", "fgrep", "ag", "ack"}
DANGEROUS_READONLY_FLAGS = {
    "--pre", "--exec", "--execdir", "--ok", "--okdir",
    "-exec", "-execdir", "-ok", "-okdir", "-delete",
    "-fprint", "-fprint0", "-fprintf", "-fls",
}
GIT_BRANCH_MUTATION_FLAGS = {
    "-d", "-D", "-f", "-m", "-M", "-c", "-C",
    "--delete", "--force", "--move", "--copy",
    "--set-upstream-to", "--unset-upstream", "--edit-description",
}
SAFE_STDERR_REDIR_RE = re.compile(
    r"(?:^|(?<=\s))(?:[12*]?>&\s*[12]|[2*]>\s*(?:/dev/null|\$null))(?=\s|$|[;&|)])",
    re.IGNORECASE,
)


def _is_truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def _is_non_interactive() -> bool:
    return _is_truthy(os.environ.get("CI")) or _is_truthy(
        os.environ.get("PILOT_NON_INTERACTIVE")
    )


def _norm_posix(path_str: str) -> str:
    return path_str.replace("\\", "/")


def _is_strictly_inside(candidate: Path, container: Path) -> bool:
    try:
        cand = candidate.resolve()
        base = container.resolve()
        rel = cand.relative_to(base)
        return str(rel) not in ("", ".")
    except (OSError, ValueError):
        return False


def _is_inside_worktree_dir(cwd: str) -> tuple[bool, str]:
    norm = _norm_posix(os.path.abspath(cwd))
    lower = norm.lower()
    if "/.worktrees/feature-" in lower or lower.endswith("/.worktrees/feature"):
        return True, "feature"
    if "/.worktrees/verify-" in lower or lower.endswith("/.worktrees/verify"):
        return True, "verify"
    if "/.worktrees/" in lower:
        return True, "other"
    return False, ""


def _extract_unit_id(branch: str, cwd: str, repo_root: Path | None) -> str:
    if branch.startswith("workflow/feature/"):
        raw = branch[len("workflow/feature/"):].strip()
        if raw and ".." not in raw and "/" not in raw and "\\" not in raw:
            return raw
    for probe in (cwd, str(repo_root) if repo_root is not None else ""):
        if not probe:
            continue
        norm = _norm_posix(probe)
        m = re.search(r"/\.worktrees/feature-([^/]+)", norm, re.IGNORECASE)
        if m:
            raw = m.group(1).strip()
            if raw and ".." not in raw:
                return raw
    return ""


def _git_query(cwd: str, *args: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-C", cwd, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def _find_repo_root_fallback(cwd: str) -> Path | None:
    cur = Path(cwd).resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / ".workflow_state.json").is_file() or (candidate / ".git").exists():
            return candidate
    return None


def _read_workflow_state(root: Path) -> tuple[bool, dict[str, Any] | None]:
    """Return (exists, parsed_dict_or_None) for <root>/.workflow_state.json."""
    state_path = root / ".workflow_state.json"
    if not state_path.is_file():
        return False, None
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        return True, data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return True, None


def _is_state_active(state: dict[str, Any] | None) -> bool:
    if state is None:
        return True
    ws = state.get("working_state")
    if isinstance(ws, dict):
        phase = str(ws.get("active_phase") or "").strip().upper()
        if phase in TERMINAL_WORKFLOW_PHASES:
            return False
    return True


def _get_pilot_context(cwd: str) -> dict[str, Any]:
    effective_cwd = cwd if cwd and os.path.isdir(cwd) else os.getcwd()
    in_wt, wt_kind = _is_inside_worktree_dir(effective_cwd)
    repo_root_str = _git_query(effective_cwd, "rev-parse", "--show-toplevel")
    branch = _git_query(effective_cwd, "branch", "--show-current") or ""
    repo_root = (
        Path(repo_root_str).resolve()
        if repo_root_str
        else _find_repo_root_fallback(effective_cwd)
    )

    primary_root = repo_root
    has_active_state = False
    active_phase = ""
    protected_branches = set(DEFAULT_PROTECTED_BRANCHES)
    integration_branch = DEFAULT_INTEGRATION_BRANCH
    if repo_root is not None:
        exists, state = _read_workflow_state(repo_root)
        if exists:
            if _is_state_active(state):
                has_active_state = True
                if isinstance(state, dict) and isinstance(state.get("working_state"), dict):
                    active_phase = str(state["working_state"].get("active_phase") or "").strip().upper()
            if isinstance(state, dict):
                db = state.get("default_branch")
                if isinstance(db, str) and db.strip() and not db.strip().startswith("workflow/"):
                    protected_branches.add(db.strip())
                ib = state.get("integration_branch")
                if isinstance(ib, str) and ib.strip().startswith("workflow/"):
                    integration_branch = ib.strip()
        norm_root = _norm_posix(str(repo_root))
        wt_marker = "/.worktrees/"
        if wt_marker in norm_root.lower():
            idx = norm_root.lower().index(wt_marker)
            primary_root = Path(norm_root[:idx]).resolve()
            p_exists, p_state = _read_workflow_state(primary_root)
            if p_exists:
                if _is_state_active(p_state):
                    has_active_state = True
                    if isinstance(p_state, dict) and isinstance(p_state.get("working_state"), dict):
                        p_phase = str(p_state["working_state"].get("active_phase") or "").strip().upper()
                        if p_phase:
                            active_phase = p_phase
                if isinstance(p_state, dict):
                    db = p_state.get("default_branch")
                    if isinstance(db, str) and db.strip() and not db.strip().startswith("workflow/"):
                        protected_branches.add(db.strip())
                    ib = p_state.get("integration_branch")
                    if isinstance(ib, str) and ib.strip().startswith("workflow/"):
                        integration_branch = ib.strip()

    active = (
        has_active_state
        or branch.startswith("workflow/")
        or wt_kind in {"verify", "feature"}
    )
    feature_active = branch.startswith("workflow/feature/") or wt_kind == "feature"
    unit_id = _extract_unit_id(branch, effective_cwd, repo_root) if feature_active else ""
    return {
        "active": active,
        "feature_active": feature_active,
        "active_phase": active_phase,
        "in_worktree": in_wt,
        "wt_kind": wt_kind,
        "branch": branch,
        "repo_root": repo_root,
        "primary_root": primary_root,
        "unit_id": unit_id,
        "protected_branches": protected_branches,
        "integration_branch": integration_branch,
        "cwd": effective_cwd,
    }


def _emit_no_opinion(harness: str) -> None:
    if harness in {"antigravity", "opencode"}:
        sys.stdout.write("{}\n")


def _emit_decision(harness: str, decision: str, reason: str) -> None:
    if harness == "antigravity":
        mapped = "force_ask" if decision == "ask" else decision
        sys.stdout.write(json.dumps({"decision": mapped, "reason": reason}) + "\n")
    elif harness == "opencode":
        mapped = "ask" if decision == "force_ask" else decision
        sys.stdout.write(json.dumps({"effect": mapped, "message": reason}) + "\n")
    elif harness == "claude":
        sys.stdout.write(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": decision,
                        "permissionDecisionReason": reason,
                    }
                }
            )
            + "\n"
        )
    else:  # codex: PreToolUse does NOT support permissionDecision "ask"
        mapped = "deny" if decision in {"deny", "ask", "force_ask"} else decision
        sys.stdout.write(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": mapped,
                        "permissionDecisionReason": reason,
                    }
                }
            )
            + "\n"
        )


def _normalize_agent_name(raw: Any) -> str:
    text = str(raw or "").strip().lower()
    if not text:
        return ""
    # Normalize namespaced plugin subagent IDs such as Claude Code's "pilot:implementer".
    if ":" in text:
        text = text.rsplit(":", 1)[-1].strip()
    return text


def _extract_event(
    harness: str, payload: dict[str, Any]
) -> tuple[str, str, str, list[str], list[str]]:
    """Return (cwd, agent, tool_name, shell_commands, target_file_paths)."""
    cwd = payload.get("cwd") or os.getcwd()
    agent = _normalize_agent_name(payload.get("agent") or payload.get("agent_type"))
    if harness == "opencode":
        action = str(payload.get("action") or "").strip().lower()
        resources = [str(r) for r in (payload.get("resources") or []) if r is not None]
        if action in {"shell", "bash"}:
            return str(cwd), agent, action, resources, []
        if action in {"edit", "write", "patch"}:
            return str(cwd), agent, action, [], [r.strip() for r in resources if r.strip()]
        return str(cwd), agent, action, [], []

    if harness == "antigravity":
        tool_call = payload.get("toolCall") if isinstance(payload.get("toolCall"), dict) else {}
        tool_name = str(tool_call.get("name") or "")
        args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}
        cmds: list[str] = []
        files: list[str] = []
        if tool_name == "run_command":
            raw = args.get("CommandLine")
            if isinstance(raw, str):
                cmds.append(raw)
        elif tool_name in {"edit_file", "write_file"}:
            raw = args.get("Path")
            if isinstance(raw, str) and raw.strip():
                files.append(raw.strip())
        return str(cwd), agent, tool_name, cmds, files

    tool_name = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    cmds = []
    files = []
    if tool_name in {"Bash", "PowerShell"}:
        raw = tool_input.get("command")
        if isinstance(raw, str):
            cmds.append(raw)
    elif tool_name in {"Edit", "Write"}:
        raw = tool_input.get("file_path")
        if isinstance(raw, str) and raw.strip():
            files.append(raw.strip())
    elif tool_name == "NotebookEdit":
        raw = tool_input.get("notebook_path") or tool_input.get("file_path")
        if isinstance(raw, str) and raw.strip():
            files.append(raw.strip())
    elif tool_name == "apply_patch":
        raw = tool_input.get("command")
        if isinstance(raw, str):
            for match in PATCH_FILE_RE.finditer(raw):
                path = (match.group(1) or match.group(2) or "").strip()
                if path:
                    files.append(path)
    return str(cwd), agent, tool_name, cmds, files


def _build_override_ctx(raw: dict[str, Any], fallback_cwd: str) -> dict[str, Any]:
    repo_raw = raw.get("repoRoot") or raw.get("repo_root")
    primary_raw = raw.get("primaryRoot") or raw.get("primary_root") or repo_raw
    cwd = str(raw.get("cwd") or fallback_cwd)
    branch = str(raw.get("branch") or "")
    repo_root = Path(str(repo_raw)).resolve() if repo_raw else None
    primary_root = Path(str(primary_raw)).resolve() if primary_raw else repo_root
    protected = set(raw.get("protectedBranches") or raw.get("protected_branches") or DEFAULT_PROTECTED_BRANCHES)
    ib_raw = raw.get("integrationBranch") or raw.get("integration_branch")
    integration_branch = (
        ib_raw.strip()
        if isinstance(ib_raw, str) and ib_raw.strip().startswith("workflow/")
        else DEFAULT_INTEGRATION_BRANCH
    )
    feature_active = bool(raw.get("featureActive", raw.get("feature_active", False)))
    unit_id = str(raw.get("unitId") or raw.get("unit_id") or "")
    if not unit_id and feature_active:
        unit_id = _extract_unit_id(branch, cwd, repo_root)
    return {
        "active": bool(raw.get("active", False)),
        "feature_active": feature_active,
        "active_phase": str(raw.get("activePhase") or raw.get("active_phase") or "").strip().upper(),
        "in_worktree": bool(raw.get("inWorktree", raw.get("in_worktree", False))),
        "wt_kind": str(raw.get("wtKind") or raw.get("wt_kind") or ""),
        "branch": branch,
        "repo_root": repo_root,
        "primary_root": primary_root,
        "unit_id": unit_id,
        "protected_branches": protected,
        "integration_branch": integration_branch,
        "cwd": cwd,
    }


def _split_shell_segments(cmd: str) -> list[str]:
    """Split a shell command on unquoted &&, ||, ;, |, and newlines, stripping unquoted comments."""
    segments: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    i = 0
    n = len(cmd)
    while i < n:
        ch = cmd[i]
        if quote is not None:
            buf.append(ch)
            if ch == quote:
                quote = None
            elif quote == '"' and ch == "\\" and i + 1 < n:
                i += 1
                buf.append(cmd[i])
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch == "#" and (not buf or buf[-1].isspace()):
            # Strip unquoted comment until newline
            while i < n and cmd[i] != "\n":
                i += 1
            continue
        if ch in ("\n", "\r", ";"):
            seg = "".join(buf).strip()
            if seg:
                segments.append(seg)
            buf = []
            i += 1
            continue
        if ch == "&" and i + 1 < n and cmd[i + 1] == "&":
            seg = "".join(buf).strip()
            if seg:
                segments.append(seg)
            buf = []
            i += 2
            continue
        if ch == "|":
            seg = "".join(buf).strip()
            if seg:
                segments.append(seg)
            buf = []
            i += 2 if (i + 1 < n and cmd[i + 1] == "|") else 1
            continue
        buf.append(ch)
        i += 1
    seg = "".join(buf).strip()
    if seg:
        segments.append(seg)
    return segments


def _tokenize_preserve_backslash(seg: str) -> list[str] | None:
    """Quote-aware tokenizer preserving backslashes for Windows/PowerShell paths."""
    tokens: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    in_tok = False
    i = 0
    n = len(seg)
    while i < n:
        ch = seg[i]
        if quote is not None:
            if quote == '"' and ch == "\\" and i + 1 < n and seg[i + 1] == '"':
                buf.append('"')
                i += 2
                in_tok = True
                continue
            if ch == quote:
                quote = None
            else:
                buf.append(ch)
            in_tok = True
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            in_tok = True
            i += 1
            continue
        if ch.isspace():
            if in_tok:
                tokens.append("".join(buf))
                buf = []
                in_tok = False
            i += 1
            continue
        buf.append(ch)
        in_tok = True
        i += 1
    if quote is not None:
        return None
    if in_tok:
        tokens.append("".join(buf))
    return tokens


def _worktrees_container(ctx: dict[str, Any]) -> Path | None:
    primary_root: Path | None = ctx.get("primary_root")
    if primary_root is None:
        return None
    return (primary_root / ".worktrees").resolve()


def _resolve_target_path(raw: str, cwd: str) -> Path | None:
    cleaned = raw.strip()
    if not cleaned or DYNAMIC_PATH_CHARS_RE.search(cleaned):
        return None
    try:
        if os.path.isabs(cleaned) or re.match(r"^[A-Za-z]:[/\\]", cleaned):
            return Path(cleaned).resolve()
        return (Path(cwd) / cleaned).resolve()
    except (OSError, ValueError):
        return None


def _all_targets_inside_worktrees(targets: list[str], ctx: dict[str, Any]) -> bool:
    wt_root = _worktrees_container(ctx)
    if wt_root is None or not targets:
        return False
    cwd = ctx["cwd"]
    for raw in targets:
        resolved = _resolve_target_path(raw, cwd)
        if resolved is None or not _is_strictly_inside(resolved, wt_root):
            return False
    return True


def _extract_git_dir_and_subcmd(tokens: list[str]) -> tuple[str | None, str | None, list[str]]:
    """Parse git [-C <dir>] [global flags...] <subcmd> <args...>."""
    if not tokens:
        return None, None, []
    cmd_base = posixpath.basename(_norm_posix(tokens[0])).lower()
    if cmd_base not in {"git", "git.exe"}:
        return None, None, []
    git_dir: str | None = None
    i = 1
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok == "-C" and i + 1 < n:
            git_dir = tokens[i + 1]
            i += 2
        elif tok.startswith("-C") and len(tok) > 2:
            git_dir = tok[2:]
            i += 1
        elif tok in {"-c", "--git-dir", "--work-tree", "--namespace"} and i + 1 < n:
            i += 2
        elif tok.startswith("-"):
            i += 1
        else:
            return git_dir, tok.lower(), tokens[i + 1:]
    return git_dir, None, []


def _check_rm_segment(seg: str, ctx: dict[str, Any]) -> str | None:
    try:
        tokens = shlex.split(seg, posix=True)
    except ValueError:
        if re.search(r"\brm\b", seg):
            return (
                "Tier 3 action blocked by Pilot: unparseable deletion command "
                "requires explicit human approval."
            )
        return None
    if not tokens:
        return None
    idx = 0
    while idx < len(tokens) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[idx]):
        idx += 1
    if idx >= len(tokens):
        return None
    cmd_base = posixpath.basename(_norm_posix(tokens[idx])).lower()
    if cmd_base != "rm":
        return None
    after_dd = False
    targets: list[str] = []
    for tok in tokens[idx + 1:]:
        if not after_dd and tok == "--":
            after_dd = True
            continue
        if not after_dd and tok.startswith("-") and len(tok) > 1:
            continue
        targets.append(tok)
    if targets and not _all_targets_inside_worktrees(targets, ctx):
        return (
            "Tier 3 action blocked by Pilot: deleting files ('rm') "
            "outside .worktrees/ requires explicit human approval."
        )
    return None


def _check_powershell_rm_segment(seg: str, ctx: dict[str, Any]) -> str | None:
    if not re.search(r"\b(?:Remove-Item|ri|del|erase|rd|rmdir)\b", seg, re.IGNORECASE):
        return None
    tokens = _tokenize_preserve_backslash(seg)
    if tokens is None:
        return (
            "Tier 3 action blocked by Pilot: unparseable PowerShell removal command "
            "requires explicit human approval."
        )
    if not tokens:
        return None
    cmd_base = tokens[0].lower()
    if cmd_base not in POWERSHELL_RM_ALIASES:
        return None
    targets: list[str] = []
    i = 1
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        low = tok.lower()
        if low.startswith("-"):
            if low in {"-path", "-literalpath"} and i + 1 < n:
                targets.extend([p.strip() for p in tokens[i + 1].split(",") if p.strip()])
                i += 2
                continue
            if low.startswith("-path:") or low.startswith("-literalpath:"):
                val = tok.split(":", 1)[1]
                targets.extend([p.strip() for p in val.split(",") if p.strip()])
                i += 1
                continue
            i += 1
            continue
        targets.extend([p.strip() for p in tok.split(",") if p.strip()])
        i += 1
    if targets and not _all_targets_inside_worktrees(targets, ctx):
        return (
            "Tier 3 action blocked by Pilot: PowerShell deletion "
            "outside .worktrees/ requires explicit human approval."
        )
    return None


def _check_git_segment(seg: str, ctx: dict[str, Any]) -> tuple[str | None, bool]:
    """Return (tier3_reason_or_None, switched_to_protected_branch)."""
    tokens = _tokenize_preserve_backslash(seg)
    if tokens is None:
        if re.search(r"\bgit(?:\.exe)?\b", seg, re.IGNORECASE):
            return (
                "Tier 3 action blocked by Pilot: unparseable git command "
                "requires explicit human approval.",
                False,
            )
        return None, False
    idx = 0
    while idx < len(tokens) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[idx]):
        idx += 1
    git_dir, subcmd, args = _extract_git_dir_and_subcmd(tokens[idx:])
    if not subcmd:
        return None, False

    protected: set[str] = set(ctx.get("protected_branches") or DEFAULT_PROTECTED_BRANCHES)
    protected_refs = {f"refs/heads/{b}" for b in protected}
    protected_all = protected | protected_refs

    if subcmd == "push":
        return (
            "Tier 3 action blocked by Pilot: 'git push' publishes changes externally and "
            "requires explicit human approval.",
            False,
        )

    if subcmd == "branch":
        has_mut_flag = False
        targets_default = False
        for a in args:
            if a in {"-D", "-d", "-f", "-M", "-m", "--delete", "--force", "--move"}:
                has_mut_flag = True
            elif a in protected_all:
                targets_default = True
            elif re.match(r"^-[dDfMm]+$", a):
                has_mut_flag = True
        if has_mut_flag and targets_default:
            return (
                "Tier 3 action blocked by Pilot: deleting or force-updating a protected branch "
                "requires explicit human approval.",
                False,
            )

    if subcmd == "checkout":
        if "--" in args:
            wt_root = _worktrees_container(ctx)
            eff_dir_raw = git_dir if git_dir is not None else ctx["cwd"]
            eff_dir = _resolve_target_path(eff_dir_raw, ctx["cwd"])
            if eff_dir is None or wt_root is None or not _is_strictly_inside(eff_dir, wt_root):
                return (
                    "Tier 3 action blocked by Pilot: 'git checkout --' discards uncommitted "
                    "changes outside an isolated .worktrees/ checkout and requires explicit human approval.",
                    False,
                )
        has_force_b = any(a in {"-B", "--force"} for a in args)
        targets_default = any(a in protected for a in args)
        if has_force_b and targets_default:
            return (
                "Tier 3 action blocked by Pilot: force-resetting a protected branch "
                "requires explicit human approval.",
                False,
            )
        return None, targets_default

    if subcmd == "restore":
        has_staged = any(
            a == "--staged" or (a.startswith("-") and not a.startswith("--") and "S" in a[1:])
            for a in args
        )
        has_worktree = any(
            a == "--worktree" or (a.startswith("-") and not a.startswith("--") and "W" in a[1:])
            for a in args
        )
        if not (has_staged and not has_worktree):
            wt_root = _worktrees_container(ctx)
            eff_dir_raw = git_dir if git_dir is not None else ctx["cwd"]
            eff_dir = _resolve_target_path(eff_dir_raw, ctx["cwd"])
            if eff_dir is None or wt_root is None or not _is_strictly_inside(eff_dir, wt_root):
                return (
                    "Tier 3 action blocked by Pilot: 'git restore' discards working-tree "
                    "changes outside an isolated .worktrees/ checkout and requires explicit human approval.",
                    False,
                )

    if subcmd == "switch":
        has_force_c = any(a in {"-C", "--force-create"} for a in args)
        targets_default = any(a in protected for a in args)
        if has_force_c and targets_default:
            return (
                "Tier 3 action blocked by Pilot: force-resetting a protected branch "
                "requires explicit human approval.",
                False,
            )
        return None, targets_default

    if subcmd == "update-ref":
        if any(a in protected_refs for a in args):
            return (
                "Tier 3 action blocked by Pilot: updating a protected branch ref "
                "requires explicit human approval.",
                False,
            )

    if subcmd in {"merge", "rebase"}:
        if "--abort" in args:
            return None, False
        effective_branch = ctx["branch"]
        if git_dir:
            eff = _resolve_target_path(git_dir, ctx["cwd"])
            if eff is None:
                return (
                    "Tier 3 action blocked by Pilot: unresolvable 'git -C' target for "
                    f"{subcmd} requires explicit human approval.",
                    False,
                )
            queried = _git_query(str(eff), "branch", "--show-current")
            if not queried:
                return (
                    "Tier 3 action blocked by Pilot: unable to verify branch for "
                    f"'git -C {git_dir} {subcmd}'; requires explicit human approval.",
                    False,
                )
            effective_branch = queried
        if effective_branch in protected:
            return (
                f"Tier 3 action blocked by Pilot: merging or rebasing while on '{effective_branch}' "
                "requires explicit human approval.",
                False,
            )

    if subcmd == "reset" and "--hard" in args:
        wt_root = _worktrees_container(ctx)
        eff_dir_raw = git_dir if git_dir is not None else ctx["cwd"]
        eff_dir = _resolve_target_path(eff_dir_raw, ctx["cwd"])
        if eff_dir is None or wt_root is None or not _is_strictly_inside(eff_dir, wt_root):
            return (
                "Tier 3 action blocked by Pilot: 'git reset --hard' outside an isolated "
                ".worktrees/ checkout requires explicit human approval.",
                False,
            )

    if subcmd == "clean":
        has_force = any(
            a == "--force" or (a.startswith("-") and not a.startswith("--") and "f" in a[1:])
            for a in args
        )
        if has_force:
            wt_root = _worktrees_container(ctx)
            eff_dir_raw = git_dir if git_dir is not None else ctx["cwd"]
            eff_dir = _resolve_target_path(eff_dir_raw, ctx["cwd"])
            if eff_dir is None or wt_root is None or not _is_strictly_inside(eff_dir, wt_root):
                return (
                    "Tier 3 action blocked by Pilot: 'git clean -f' outside an isolated "
                    ".worktrees/ checkout requires explicit human approval.",
                    False,
                )

    return None, False


def _reset_integration_branch_reason(cmd: str) -> str | None:
    stripped = cmd.strip()
    if not stripped:
        return None
    for seg in _split_shell_segments(stripped):
        if re.search(r"setup-workspace\.(?:sh|ps1)", seg, re.IGNORECASE) and re.search(
            r"(?:--reset-integration-branch|-ResetIntegrationBranch)\b", seg, re.IGNORECASE
        ):
            return (
                "Tier 3 action blocked by Pilot: 'setup-workspace --reset-integration-branch' / "
                "'-ResetIntegrationBranch' force-resets 'workflow/candidate-fixes' to HEAD, "
                "discarding unmerged commits, and requires explicit human approval."
            )
    return None


def _integration_branch_delivery_reason(cmd: str, ctx: dict[str, Any]) -> str | None:
    stripped = cmd.strip()
    if not stripped:
        return None
    raw_ib = ctx.get("integration_branch")
    branch = (
        raw_ib.strip()
        if isinstance(raw_ib, str) and raw_ib.strip().startswith("workflow/")
        else DEFAULT_INTEGRATION_BRANCH
    )
    targets = {branch, f"refs/heads/{branch}"}

    def _matches_branch_arg(arg: str) -> bool:
        if not arg or arg.startswith("-"):
            return False
        if arg.lstrip("+") in targets:
            return True
        if ":" in arg:
            src, dst = arg.split(":", 1)
            if src.lstrip("+") in targets or dst in targets:
                return True
        return False

    for seg in _split_shell_segments(stripped):
        tokens = _tokenize_preserve_backslash(seg)
        if tokens is None:
            if (
                branch in seg
                and re.search(r"\bgit(?:\.exe)?\b", seg, re.IGNORECASE)
                and re.search(r"\b(?:merge|rebase|push)\b", seg, re.IGNORECASE)
            ):
                return (
                    f"Tier 3 action blocked by Pilot: unparseable git command referencing Pilot "
                    f"integration branch '{branch}' requires explicit human approval."
                )
            continue
        idx = 0
        while idx < len(tokens) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[idx]):
            idx += 1
        _, subcmd, gargs = _extract_git_dir_and_subcmd(tokens[idx:])
        if subcmd not in {"merge", "rebase", "push"}:
            continue
        if "--abort" in gargs:
            continue
        if any(_matches_branch_arg(a) for a in gargs):
            return (
                f"Tier 3 action blocked by Pilot: 'git {subcmd}' referencing Pilot integration "
                f"branch '{branch}' is a final delivery action and requires explicit human approval."
            )
    return None


def _tier2_package_install_reason(cmd: str) -> str | None:
    stripped = cmd.strip()
    if not stripped:
        return None
    for seg in _split_shell_segments(stripped):
        tokens = _tokenize_preserve_backslash(seg)
        if not tokens:
            continue
        idx = 0
        while idx < len(tokens) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[idx]):
            idx += 1
        if idx >= len(tokens):
            continue
        argv = tokens[idx:]
        cmd_base = posixpath.basename(_norm_posix(argv[0])).lower()
        if cmd_base.endswith(".exe"):
            cmd_base = cmd_base[:-4]
        args = argv[1:]
        subcmds = PACKAGE_INSTALL_CMDS.get(cmd_base)
        if subcmds is not None:
            pos = [a.lower() for a in args if not a.startswith("-")]
            if pos and pos[0] in subcmds:
                return (
                    f"Tier 2 action blocked by Pilot: package installation ('{cmd_base} {pos[0]}') "
                    "requires explicit human approval (fail-closed in CI)."
                )
        if cmd_base in {"python", "python3", "py"}:
            for j, tok in enumerate(args):
                if tok == "-m" and j + 2 < len(args) and args[j + 1].lower() == "pip" and args[j + 2].lower() == "install":
                    return (
                        "Tier 2 action blocked by Pilot: package installation ('python -m pip install') "
                        "requires explicit human approval (fail-closed in CI)."
                    )
        if cmd_base == "uv":
            pos = [a.lower() for a in args if not a.startswith("-")]
            if (len(pos) >= 2 and pos[0] == "pip" and pos[1] == "install") or (pos and pos[0] in {"add", "sync"}):
                return (
                    "Tier 2 action blocked by Pilot: package installation ('uv') "
                    "requires explicit human approval (fail-closed in CI)."
                )
        if cmd_base == "dotnet":
            pos = [a.lower() for a in args if not a.startswith("-")]
            if len(pos) >= 2 and pos[0] == "add" and "package" in pos[1:]:
                return (
                    "Tier 2 action blocked by Pilot: package installation ('dotnet add package') "
                    "requires explicit human approval (fail-closed in CI)."
                )
    return None


def _extract_cd_target(argv: list[str]) -> str | None:
    if not argv:
        return None
    cmd_base = posixpath.basename(_norm_posix(argv[0])).lower()
    if cmd_base.endswith(".exe"):
        cmd_base = cmd_base[:-4]
    if cmd_base not in {"cd", "pushd", "set-location", "sl"}:
        return None
    args = argv[1:]
    i = 0
    n = len(args)
    after_dd = False
    while i < n:
        tok = args[i]
        low = tok.lower()
        if not after_dd and tok == "--":
            after_dd = True
            i += 1
            continue
        if not after_dd and low.startswith("-"):
            if low in {"-path", "-literalpath"} and i + 1 < n:
                return args[i + 1]
            if low.startswith(("-path:", "-literalpath:")):
                val = tok.split(":", 1)[1].strip()
                return val if val else None
            if low == "-stackname" and i + 1 < n:
                i += 2
                continue
            i += 1
            continue
        return tok
    return None


def _implementer_commit_reason(cmd: str, ctx: dict[str, Any], agent: str) -> str | None:
    """Prevent premature 'git commit' inside feature worktrees; coordinator commits via pilot_gate.py commit-unit."""
    stripped = cmd.strip()
    if not stripped:
        return None
    eff_cwd = str(ctx["cwd"])
    for seg in _split_shell_segments(stripped):
        tokens = _tokenize_preserve_backslash(seg)
        if not tokens:
            continue
        idx = 0
        while idx < len(tokens) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[idx]):
            idx += 1
        argv = tokens[idx:]
        if not argv:
            continue
        cd_target = _extract_cd_target(argv)
        if cd_target is not None:
            resolved_dir = _resolve_target_path(cd_target, eff_cwd)
            if resolved_dir is not None:
                eff_cwd = str(resolved_dir)
            continue
        git_dir, subcmd, _ = _extract_git_dir_and_subcmd(argv)
        if subcmd != "commit":
            continue
        if agent == "implementer" or ctx.get("feature_active"):
            return (
                "Gate 1 commit boundary violation: leave edits uncommitted in .worktrees/feature-<unit_id>; "
                "the coordinator commits strictly via 'pilot_gate.py commit-unit' after Gate 4 APPROVED."
            )
        target_dir = _resolve_target_path(git_dir, eff_cwd) if git_dir else Path(eff_cwd)
        if target_dir is not None:
            _, kind = _is_inside_worktree_dir(str(target_dir))
            if kind == "feature":
                return (
                    "Gate 1 commit boundary violation: commit inside .worktrees/feature-<unit_id> "
                    "must go through 'pilot_gate.py commit-unit' after Gate 4 APPROVED."
                )
    return None


def _tier3_reason(cmd: str, ctx: dict[str, Any]) -> str | None:
    stripped = cmd.strip()
    if not stripped:
        return None

    reset_int_reason = _reset_integration_branch_reason(stripped)
    if reset_int_reason is not None:
        return reset_int_reason

    segments = _split_shell_segments(stripped)
    switched_to_default = False

    for seg in segments:
        if re.search(r"clean-workspace\.(?:sh|ps1)", seg, re.IGNORECASE) and re.search(
            r"(?:--reset-root|-ResetRoot)\b", seg, re.IGNORECASE
        ):
            return (
                "Tier 3 action blocked by Pilot: 'clean-workspace --reset-root' / '-ResetRoot' "
                "runs 'git reset --hard' and 'git clean -fd' on the primary checkout and requires "
                "explicit human approval."
            )

        git_reason, did_switch = _check_git_segment(seg, ctx)
        if git_reason is not None:
            return git_reason
        if switched_to_default:
            tokens = _tokenize_preserve_backslash(seg)
            if tokens:
                _, subcmd, args = _extract_git_dir_and_subcmd(tokens)
                if subcmd in {"merge", "rebase"} and "--abort" not in args:
                    return (
                        "Tier 3 action blocked by Pilot: merging or rebasing into 'main'/'master' "
                        "requires explicit human approval."
                    )
        if did_switch:
            switched_to_default = True

        rm_reason = _check_rm_segment(seg, ctx)
        if rm_reason is not None:
            return rm_reason

        ps_rm_reason = _check_powershell_rm_segment(seg, ctx)
        if ps_rm_reason is not None:
            return ps_rm_reason

    return None


def _rel_repo_path(raw_path: str, ctx: dict[str, Any]) -> tuple[str | None, bool]:
    """Return (normalized_repo_relative_posix_path, has_traversal)."""
    norm = _norm_posix(raw_path.strip())
    if not norm:
        return None, False

    repo_root: Path | None = ctx["repo_root"]
    cwd: str = ctx["cwd"]
    if os.path.isabs(raw_path) or re.match(r"^[A-Za-z]:[/\\]", raw_path):
        abs_path = Path(raw_path).resolve()
        if repo_root is not None:
            try:
                rel = abs_path.relative_to(repo_root)
                return _norm_posix(rel.as_posix()), False
            except ValueError:
                return _norm_posix(abs_path.as_posix()), True
        return _norm_posix(abs_path.as_posix()), False

    cleaned = posixpath.normpath(norm)
    if cleaned == ".." or cleaned.startswith("../"):
        return cleaned, True

    if repo_root is not None:
        try:
            abs_path = (Path(cwd) / raw_path).resolve()
            rel = abs_path.relative_to(repo_root)
            return _norm_posix(rel.as_posix()), False
        except ValueError:
            return cleaned, True
    return cleaned, False


def _load_allowed_files(ctx: dict[str, Any]) -> tuple[set[str] | None, bool]:
    candidates: list[Path] = []
    primary_root: Path | None = ctx.get("primary_root")
    repo_root: Path | None = ctx.get("repo_root")
    unit_id: str = ctx.get("unit_id") or ""

    if primary_root is not None and unit_id:
        candidates.append(primary_root / ".agent_harness" / "units" / unit_id / "allowed_files.json")
    if repo_root is not None:
        candidates.append(repo_root / ".agent_harness" / "allowed_files.json")

    allowed_path = next((p for p in candidates if p.is_file()), None)
    if allowed_path is None:
        return None, False
    try:
        data = json.loads(allowed_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set(), False
    allow_build_files = False
    if isinstance(data, dict) and isinstance(data.get("allowed_files"), list):
        items = data["allowed_files"]
        allow_build_files = data.get("allow_build_files") is True
    elif isinstance(data, list):
        items = data
    else:
        return set(), False
    result: set[str] = set()
    for item in items:
        if isinstance(item, str) and item.strip():
            result.add(re.sub(r"^(?:\./)+", "", posixpath.normpath(_norm_posix(item.strip()))))
    return result, allow_build_files


def _is_test_file(rel_path: str) -> bool:
    return any(pat.search(rel_path) for pat in TEST_FILE_PATTERNS)


def _is_build_config(rel_path: str) -> bool:
    return any(pat.search(rel_path) for pat in BUILD_CONFIG_PATTERNS)


def _check_single_gate1(raw: str, ctx: dict[str, Any]) -> str | None:
    allowed, allow_build_files = _load_allowed_files(ctx)
    rel, escapes = _rel_repo_path(raw, ctx)
    if rel is None:
        return None
    if escapes:
        return (
            f"Gate 1 boundary violation: '{raw}' escapes the active feature worktree. "
            "Restrict edits strictly to assigned files inside the worktree."
        )
    rel_clean = re.sub(r"^(?:\./)+", "", rel)
    if rel_clean == ".agent_harness" or rel_clean.startswith(".agent_harness/"):
        return (
            f"Gate 1 harness-integrity violation: editing '{rel_clean}' inside a "
            "workflow/feature/* worktree is blocked. Reproduction scripts and allowlists "
            "are read-only during implementation."
        )
    if _is_test_file(rel_clean):
        return (
            f"Gate 1 test-integrity violation: editing existing test file '{rel_clean}' "
            "is blocked inside workflow/feature/* worktrees. Write synthesized proofs "
            "during Stage 2 verification instead."
        )
    if allowed is None:
        return (
            f"Gate 1 boundary violation: missing allowed_files.json for feature worktree "
            f"('{rel_clean}' blocked). Write <primary_repo>/.agent_harness/units/<unit_id>/allowed_files.json first."
        )
    if rel_clean not in allowed:
        return (
            f"Gate 1 boundary violation: '{rel_clean}' is not listed in the unit's "
            "allowed_files.json allowlist."
        )
    if _is_build_config(rel_clean):
        if not (rel_clean in allowed and allow_build_files):
            return (
                f"Gate 1 build-config violation: editing '{rel_clean}' requires explicit "
                "Tier 2 authorization ('allow_build_files': true) in the unit's allowed_files.json."
            )
    return None


def _target_feature_context(raw: str, ctx: dict[str, Any]) -> dict[str, Any] | None:
    """Detect edits targeting <primary_root>/.worktrees/feature-<unit_id>/... even from primary cwd."""
    primary_root: Path | None = ctx.get("primary_root")
    if primary_root is None:
        return None
    wt_root = (primary_root / ".worktrees").resolve()
    try:
        if os.path.isabs(raw) or re.match(r"^[A-Za-z]:[/\\]", raw):
            abs_path = Path(raw).resolve()
        else:
            abs_path = (Path(ctx["cwd"]) / raw).resolve()
        rel_wt = _norm_posix(abs_path.relative_to(wt_root).as_posix())
    except (OSError, ValueError):
        return None
    m = re.match(r"^feature-([^/]+)/", rel_wt, re.IGNORECASE)
    if not m:
        return None
    wt_dir_name = rel_wt.split("/", 1)[0]
    unit_id = m.group(1).strip()
    if not unit_id or ".." in unit_id:
        return None
    return {
        "primary_root": primary_root,
        "repo_root": (wt_root / wt_dir_name).resolve(),
        "unit_id": unit_id,
        "feature_active": True,
        "cwd": ctx["cwd"],
    }


def _primary_phase_guard_reason(raw: str, ctx: dict[str, Any]) -> str | None:
    """During active Pilot stages (STAGE_1..STAGE_5), restrict primary-checkout file edits."""
    if not ctx.get("active") or ctx.get("feature_active") or ctx.get("wt_kind") == "verify":
        return None
    phase = str(ctx.get("active_phase") or "")
    if not phase.startswith(PRIMARY_GUARD_PHASE_PREFIXES):
        return None
    primary_root: Path | None = ctx.get("primary_root")
    if primary_root is None:
        return None
    try:
        if os.path.isabs(raw) or re.match(r"^[A-Za-z]:[/\\]", raw):
            abs_path = Path(raw).resolve()
        else:
            abs_path = (Path(ctx["cwd"]) / raw).resolve()
        rel = _norm_posix(abs_path.relative_to(primary_root.resolve()).as_posix())
    except (OSError, ValueError):
        return None
    rel_clean = re.sub(r"^(?:\./)+", "", rel)
    if rel_clean == ".workflow_state.json":
        return (
            "Gate 1 state-integrity violation: direct file edits to '.workflow_state.json' "
            f"are blocked during {phase}. Use 'pilot_gate.py update-state' or "
            f"'clean-workspace --finalize' instead.{STALE_STATE_HINT}"
        )
    if rel_clean == ".agent_harness" or rel_clean.startswith(".agent_harness/"):
        return None
    return (
        f"Gate 1 boundary violation: editing primary-checkout path '{rel_clean}' is blocked "
        f"during {phase}. Target assigned files inside .worktrees/feature-<unit_id>/ (or "
        ".worktrees/verify-<finding_id>/.agent_harness/ during Stage 2)."
        f"{STALE_STATE_HINT}"
    )


def _unsafe_readonly_shell_syntax(cmd: str) -> str | None:
    """Quote-aware check rejecting command substitution, process substitution, and unquoted file redirections."""
    quote: str | None = None
    i = 0
    n = len(cmd)
    while i < n:
        ch = cmd[i]
        if quote == "'":
            if ch == "'":
                quote = None
            i += 1
            continue
        if quote == '"':
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                quote = None
                i += 1
                continue
            if ch == "`" or (ch == "$" and i + 1 < n and cmd[i + 1] == "("):
                return "command substitution (`...` or $(...)) is blocked in read-only shell mode"
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            continue
        if ch == "#" and (i == 0 or cmd[i - 1].isspace()):
            while i < n and cmd[i] != "\n":
                i += 1
            continue
        if ch == "`" or (ch == "$" and i + 1 < n and cmd[i + 1] == "("):
            return "command substitution (`...` or $(...)) is blocked in read-only shell mode"
        if ch in ("<", ">") and i + 1 < n and cmd[i + 1] == "(":
            return "process substitution (<(...) / >(...)) is blocked in read-only shell mode"
        if ch == ">":
            start = i
            if i > 0 and cmd[i - 1] in ("1", "2", "*") and (i == 1 or cmd[i - 2].isspace()):
                start = i - 1
            m = SAFE_STDERR_REDIR_RE.match(cmd, start)
            if m and m.end() > i:
                i = m.end()
                continue
            return "unquoted output redirection ('>') is blocked in read-only shell mode"
        i += 1
    if quote is not None:
        return "unclosed quote / unparseable shell command"
    return None


def _resolve_script_path(raw: str, cwd: str) -> Path | None:
    cleaned = raw.strip()
    if not cleaned or DYNAMIC_PATH_CHARS_RE.search(cleaned):
        return None
    try:
        if os.path.isabs(cleaned) or re.match(r"^[A-Za-z]:[/\\]", cleaned):
            return Path(cleaned).resolve()
        return (Path(cwd) / cleaned).resolve()
    except (OSError, ValueError):
        return None


def _is_stage1_pilot_gate_allowed(script_args: list[str]) -> bool:
    if not script_args:
        return False
    subcmd = script_args[0].strip().lower()
    if subcmd not in STAGE1_ALLOWED_PILOT_GATE_SUBCMDS:
        return False
    if subcmd == "update-state":
        rest = script_args[1:]
        i = 0
        while i < len(rest):
            tok = rest[i]
            phase_val: str | None = None
            if tok == "--phase" and i + 1 < len(rest):
                phase_val = rest[i + 1]
                i += 2
            elif tok.startswith("--phase="):
                phase_val = tok.split("=", 1)[1]
                i += 1
            else:
                i += 1
                continue
            if not phase_val.strip().upper().startswith(STAGE1_ALLOWED_UPDATE_PHASES):
                return False
    return True


def _is_readonly_segment_allowed(seg: str, *, allow_stage1_lifecycle: bool, cwd: str = "") -> bool:
    cleaned = SAFE_STDERR_REDIR_RE.sub(" ", seg).strip()
    if not cleaned:
        return True
    tokens = _tokenize_preserve_backslash(cleaned)
    if not tokens:
        return False
    idx = 0
    while idx < len(tokens) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[idx]):
        idx += 1
    if idx >= len(tokens):
        return True
    argv = tokens[idx:]
    cmd_base = posixpath.basename(_norm_posix(argv[0])).lower()
    if cmd_base.endswith(".exe"):
        cmd_base = cmd_base[:-4]
    args = argv[1:]

    for tok in args:
        low = tok.lower()
        if low in DANGEROUS_READONLY_FLAGS or low.startswith(("--pre=", "--exec=", "--execdir=", "--output=")):
            return False
        if low == "--output":
            return False
        if low == "-o" and cmd_base not in ONLY_MATCHING_SHORT_O_CMDS:
            return False

    if cmd_base in STAGE1_READONLY_CMDS:
        return True

    if cmd_base == "git":
        # Reject global config/exec overrides (e.g., git -c core.pager=..., git -c diff.external=...)
        # before parsing the subcommand, while still permitting -C <dir> to target worktrees.
        gi = 0
        while gi < len(args):
            tok = args[gi]
            low_tok = tok.lower()
            if tok == "-C":
                gi += 2
                continue
            if tok.startswith("-C") and len(tok) > 2:
                gi += 1
                continue
            if (
                tok == "-c"
                or tok.startswith("-c=")
                or low_tok in UNSAFE_READONLY_GIT_GLOBAL_FLAGS
                or low_tok.startswith(("--config-env=", "--exec-path=", "--git-dir=", "--work-tree="))
            ):
                return False
            if not tok.startswith("-"):
                break
            gi += 1
        _, subcmd, gargs = _extract_git_dir_and_subcmd(argv)
        if subcmd in STAGE1_READONLY_GIT_SUBCMDS:
            if any(a == "--ext-diff" for a in gargs):
                return False
            return True
        if subcmd == "branch":
            if any(
                a in GIT_BRANCH_MUTATION_FLAGS or re.match(r"^-[dDfMmCc]+$", a)
                for a in gargs
            ):
                return False
            has_list_flag = any(a in {"-l", "--list", "-a", "--all", "-r", "--remotes", "--show-current"} for a in gargs)
            positional = [a for a in gargs if not a.startswith("-")]
            return has_list_flag or len(positional) == 0
        if subcmd == "tag":
            has_list_flag = any(a in {"-l", "--list"} for a in gargs)
            positional = [a for a in gargs if not a.startswith("-")]
            return has_list_flag or len(positional) == 0
        if subcmd == "worktree":
            if gargs and gargs[0].lower() == "list":
                return True
            if allow_stage1_lifecycle and len(gargs) >= 2 and gargs[0].lower() == "add" and "--detach" in gargs:
                return True
        return False

    if allow_stage1_lifecycle:
        eff_cwd = cwd or os.getcwd()
        if cmd_base in {"python", "python3", "py"}:
            p_idx = 0
            while p_idx < len(args) and args[p_idx].startswith("-") and args[p_idx] not in {"-c", "-m"}:
                p_idx += 1
            if p_idx < len(args):
                resolved = _resolve_script_path(args[p_idx], eff_cwd)
                if resolved == PILOT_GATE_SCRIPT and _is_stage1_pilot_gate_allowed(args[p_idx + 1:]):
                    return True
            return False

        if cmd_base in {"bash", "sh"}:
            s_idx = 0
            while s_idx < len(args):
                tok = args[s_idx]
                if tok in {"--", "-"}:
                    s_idx += 1
                    break
                if not (tok.startswith("-") or tok.startswith("+")):
                    break
                if tok in {"-o", "+o"}:
                    s_idx += 2
                    continue
                if tok.startswith("--"):
                    if tok in {"--rcfile", "--init-file"} or tok.startswith(("--rcfile=", "--init-file=")):
                        return False
                    s_idx += 1
                    continue
                if tok.startswith("-") and ("c" in tok[1:] or "s" in tok[1:]):
                    return False
                if len(tok) > 1 and tok.endswith("o"):
                    s_idx += 2
                    continue
                s_idx += 1
            if s_idx < len(args):
                resolved = _resolve_script_path(args[s_idx], eff_cwd)
                return resolved in CLEAN_WORKSPACE_SCRIPTS
            return False

        if cmd_base in {"pwsh", "powershell"}:
            ps_cwd = eff_cwd
            pwsh_val_flags = {
                "-executionpolicy", "-ep", "-ex",
                "-workingdirectory", "-wd",
                "-inputformat", "-if",
                "-outputformat", "-of",
                "-configurationname", "-config",
                "-settingsfile", "-settings",
                "-custompipename",
                "-windowstyle", "-w",
                "-version", "-v",
            }
            p_idx = 0
            while p_idx < len(args):
                tok = args[p_idx]
                if tok == "--":
                    p_idx += 1
                    break
                if not tok.startswith("-"):
                    break
                low = tok.lower()
                flag, has_colon, _ = low.partition(":")
                if flag in {"-c", "-command", "-e", "-ec", "-en", "-enc", "-encodedcommand"} or flag.startswith(
                    ("-comm", "-encod")
                ):
                    return False
                if flag in {"-f", "-fi", "-fil", "-file"}:
                    if has_colon:
                        script_tok = tok.split(":", 1)[1]
                    elif p_idx + 1 < len(args):
                        script_tok = args[p_idx + 1]
                    else:
                        return False
                    resolved = _resolve_script_path(script_tok, ps_cwd)
                    return resolved in CLEAN_WORKSPACE_SCRIPTS
                if flag in pwsh_val_flags:
                    if has_colon:
                        val_tok = tok.split(":", 1)[1]
                        p_idx += 1
                    elif p_idx + 1 < len(args):
                        val_tok = args[p_idx + 1]
                        p_idx += 2
                    else:
                        return False
                    if flag in {"-workingdirectory", "-wd"}:
                        wd_resolved = _resolve_target_path(val_tok, ps_cwd)
                        if wd_resolved is None:
                            return False
                        ps_cwd = str(wd_resolved)
                    continue
                p_idx += 1
            if p_idx < len(args):
                resolved = _resolve_script_path(args[p_idx], ps_cwd)
                return resolved in CLEAN_WORKSPACE_SCRIPTS
            return False

    return False


def _readonly_shell_reason(cmd: str, *, allow_stage1_lifecycle: bool, label: str, cwd: str = "") -> str | None:
    stripped = cmd.strip()
    if not stripped:
        return None
    syntax_err = _unsafe_readonly_shell_syntax(stripped)
    if syntax_err is not None:
        return f"{label}: {syntax_err}.{STALE_STATE_HINT}"
    segments = _split_shell_segments(stripped)
    for seg in segments:
        if not _is_readonly_segment_allowed(seg, allow_stage1_lifecycle=allow_stage1_lifecycle, cwd=cwd):
            return (
                f"{label}: command segment '{seg[:80]}' is not in the read-only inspection allowlist"
                + (" (or Stage 1 lifecycle scripts)" if allow_stage1_lifecycle else "")
                + f".{STALE_STATE_HINT}"
            )
    return None


def _stage1_shell_reason(cmd: str, ctx: dict[str, Any]) -> str | None:
    """During STAGE_1_AUDIT, allow read-only inspection (including pipes/chaining) and Stage 1 lifecycle scripts."""
    phase = str(ctx.get("active_phase") or "")
    if not phase.startswith("STAGE_1"):
        return None
    return _readonly_shell_reason(
        cmd,
        allow_stage1_lifecycle=True,
        label="Stage 1 read-only boundary violation",
        cwd=str(ctx.get("cwd") or ""),
    )


def _target_verify_context(raw: str, ctx: dict[str, Any]) -> dict[str, Any] | None:
    """Detect edits targeting <primary_root>/.worktrees/verify-<finding_id>/... from any cwd."""
    primary_root: Path | None = ctx.get("primary_root")
    if primary_root is None:
        return None
    wt_root = (primary_root / ".worktrees").resolve()
    try:
        if os.path.isabs(raw) or re.match(r"^[A-Za-z]:[/\\]", raw):
            abs_path = Path(raw).resolve()
        else:
            abs_path = (Path(ctx["cwd"]) / raw).resolve()
        rel_wt = _norm_posix(abs_path.relative_to(wt_root).as_posix())
    except (OSError, ValueError):
        return None
    m = re.match(r"^verify-([^/]+)/", rel_wt, re.IGNORECASE)
    if not m:
        return None
    wt_dir_name = rel_wt.split("/", 1)[0]
    finding_id = m.group(1).strip()
    if not finding_id or ".." in finding_id:
        return None
    return {
        "primary_root": primary_root,
        "repo_root": (wt_root / wt_dir_name).resolve(),
        "finding_id": finding_id,
        "cwd": ctx["cwd"],
    }


def _check_single_verify_boundary(raw: str, verify_ctx: dict[str, Any]) -> str | None:
    rel, escapes = _rel_repo_path(raw, verify_ctx)
    if rel is None:
        return None
    rel_clean = re.sub(r"^(?:\./)+", "", rel)
    if escapes or not (rel_clean.startswith(".agent_harness/") and len(rel_clean) > len(".agent_harness/")):
        return (
            f"Gate 1 verifier boundary violation: editing '{rel_clean}' inside "
            f".worktrees/verify-{verify_ctx['finding_id']}/ is blocked. Verifiers may only "
            "write reproduction scripts under .worktrees/verify-<finding_id>/.agent_harness/."
            f"{STALE_STATE_HINT}"
        )
    return None


def _gate1_reason(files: list[str], ctx: dict[str, Any], agent: str = "") -> str | None:
    if not files:
        return None
    for raw in files:
        if agent in {"auditor", "reviewer"}:
            return (
                f"Gate 1 read-only violation: {agent} is read-only and may not edit '{raw}'."
                f"{STALE_STATE_HINT}"
            )
        if agent == "implementer":
            target_ctx = ctx if ctx["feature_active"] else _target_feature_context(raw, ctx)
            if target_ctx is None:
                return (
                    "Gate 1 boundary violation: implementer may only edit assigned files "
                    f"inside .worktrees/feature-<unit_id>/.{STALE_STATE_HINT}"
                )
            reason = _check_single_gate1(raw, target_ctx)
            if reason is not None:
                return reason
            continue
        if agent == "verifier":
            verify_ctx = _target_verify_context(raw, ctx)
            if verify_ctx is None:
                return (
                    "Gate 1 verifier boundary violation: verifier may only write reproduction "
                    f"scripts under .worktrees/verify-<finding_id>/.agent_harness/.{STALE_STATE_HINT}"
                )
            reason = _check_single_verify_boundary(raw, verify_ctx)
            if reason is not None:
                return reason
            continue
        if ctx["feature_active"]:
            reason = _check_single_gate1(raw, ctx)
            if reason is not None:
                return reason
            continue
        verify_ctx = _target_verify_context(raw, ctx)
        if verify_ctx is not None:
            reason = _check_single_verify_boundary(raw, verify_ctx)
            if reason is not None:
                return reason
            continue
        if ctx.get("wt_kind") == "verify":
            # Edits issued from inside a verify worktree targeting paths outside it fail closed.
            reason = _check_single_verify_boundary(
                raw,
                {
                    "primary_root": ctx.get("primary_root"),
                    "repo_root": ctx.get("repo_root"),
                    "finding_id": "active",
                    "cwd": ctx["cwd"],
                },
            )
            if reason is not None:
                return reason
            continue
        target_ctx = _target_feature_context(raw, ctx)
        if target_ctx is not None:
            reason = _check_single_gate1(raw, target_ctx)
            if reason is not None:
                return reason
        else:
            primary_reason = _primary_phase_guard_reason(raw, ctx)
            if primary_reason is not None:
                return primary_reason
    return None


def _handle_stop_event(harness: str, payload: dict[str, Any]) -> int:
    """Remind the agent to finalize active Pilot workflow state before exiting (loop-guarded)."""
    if harness == "antigravity":
        if payload.get("continuationActive") is True:
            _emit_no_opinion(harness)
            return 0
        term = str(payload.get("terminationReason") or "").strip().upper()
        if term in STOP_BYPASS_REASONS:
            _emit_no_opinion(harness)
            return 0
    elif harness == "claude":
        if payload.get("stop_hook_active") is True:
            return 0

    cwd = str(payload.get("cwd") or os.getcwd())
    override_raw = payload.get("override_ctx")
    ctx = (
        _build_override_ctx(override_raw, cwd)
        if isinstance(override_raw, dict)
        else _get_pilot_context(cwd)
    )
    if not ctx.get("active"):
        _emit_no_opinion(harness)
        return 0

    phase = ctx.get("active_phase") or "ACTIVE"
    reason = (
        f"Pilot workflow state (.workflow_state.json) is still active (phase: {phase}). "
        "If the run finished or aborted, run clean-workspace --finalize / -Finalize so safety "
        "hooks deactivate cleanly; if you are intentionally pausing for user input (Tier 2/3 "
        "approval or BLOCKED), reply to the user to continue."
    )
    if harness == "antigravity":
        sys.stdout.write(json.dumps({"decision": "continue", "reason": reason}) + "\n")
    elif harness == "claude":
        sys.stdout.write(json.dumps({"decision": "block", "reason": reason}) + "\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pilot PreToolUse / permission / Stop safety guard")
    parser.add_argument(
        "--harness",
        required=True,
        choices=("antigravity", "claude", "codex", "opencode"),
        help="Target harness hook protocol",
    )
    parser.add_argument(
        "--event",
        default="pre-tool-use",
        choices=("pre-tool-use", "stop"),
        help="Lifecycle hook event type (default: pre-tool-use)",
    )
    args = parser.parse_args(argv)
    harness: str = args.harness

    try:
        raw = sys.stdin.read()
        if not raw.strip():
            if args.event == "stop":
                _emit_no_opinion(harness)
                return 0
            _emit_decision(harness, "deny", "Pilot safety guard received empty hook payload.")
            return 0
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError("Expected JSON object")

        if args.event == "stop":
            return _handle_stop_event(harness, payload)

        cwd, agent, _tool_name, cmds, files = _extract_event(harness, payload)
        override_raw = payload.get("override_ctx")
        ctx = (
            _build_override_ctx(override_raw, cwd)
            if isinstance(override_raw, dict)
            else _get_pilot_context(cwd)
        )

        if agent == "reviewer" and cmds:
            _emit_decision(
                harness,
                "deny",
                f"Reviewer read-only boundary violation: reviewer may not run shell commands.{STALE_STATE_HINT}",
            )
            return 0

        if agent == "auditor" and cmds:
            for cmd in cmds:
                auditor_err = _readonly_shell_reason(
                    cmd,
                    allow_stage1_lifecycle=False,
                    label="Auditor read-only boundary violation",
                    cwd=str(ctx.get("cwd") or ""),
                )
                if auditor_err is not None:
                    _emit_decision(harness, "deny", auditor_err)
                    return 0

        if not ctx["active"]:
            for cmd in cmds:
                inactive_t3 = (
                    _reset_integration_branch_reason(cmd)
                    or _integration_branch_delivery_reason(cmd, ctx)
                )
                if inactive_t3 is not None:
                    if harness == "codex" or _is_non_interactive():
                        _emit_decision(harness, "deny", inactive_t3)
                    elif harness == "antigravity":
                        _emit_decision(harness, "force_ask", inactive_t3)
                    else:
                        _emit_decision(harness, "ask", inactive_t3)
                    return 0
            g1_inactive = _gate1_reason(files, ctx, agent=agent if agent in WORKER_AGENT_NAMES else "")
            if g1_inactive is not None:
                _emit_decision(harness, "deny", g1_inactive)
                return 0
            _emit_no_opinion(harness)
            return 0

        for cmd in cmds:
            t3 = _tier3_reason(cmd, ctx)
            if t3 is not None:
                msg = f"{t3}{STALE_STATE_HINT}"
                if harness == "codex" or _is_non_interactive():
                    _emit_decision(harness, "deny", msg)
                elif harness == "antigravity":
                    _emit_decision(harness, "force_ask", msg)
                else:
                    _emit_decision(harness, "ask", msg)
                return 0
            t2 = _tier2_package_install_reason(cmd)
            if t2 is not None:
                msg = f"{t2}{STALE_STATE_HINT}"
                if harness == "codex" or _is_non_interactive():
                    _emit_decision(harness, "deny", msg)
                elif harness == "antigravity":
                    _emit_decision(harness, "force_ask", msg)
                else:
                    _emit_decision(harness, "ask", msg)
                return 0
            ic = _implementer_commit_reason(cmd, ctx, agent)
            if ic is not None:
                _emit_decision(harness, "deny", f"{ic}{STALE_STATE_HINT}")
                return 0
            s1 = _stage1_shell_reason(cmd, ctx)
            if s1 is not None:
                _emit_decision(harness, "deny", s1)
                return 0

        g1 = _gate1_reason(files, ctx, agent=agent)
        if g1 is not None:
            _emit_decision(harness, "deny", g1)
            return 0

        _emit_no_opinion(harness)
        return 0
    except Exception as exc:
        if args.event == "stop":
            _emit_no_opinion(harness)
            return 0
        _emit_decision(
            harness,
            "deny",
            f"Pilot safety guard error (fail-closed): {exc}",
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
