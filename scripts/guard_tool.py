#!/usr/bin/env python3
"""PreToolUse safety guard for Pilot across Antigravity, Claude Code, and Codex.

Enforces:
1. Tier 3 irreversible command gating (git push, main/master merge/rebase/delete,
   git reset --hard outside .worktrees/, recursive forced deletion outside .worktrees/).
2. Gate 1 active feature-worktree file boundary protection (whitelisting .agent_harness/**
   and optional .agent_harness/allowed_files.json; denying existing test/build edits).

Activates only when Pilot workflow state is active in the workspace so normal
non-Pilot sessions experience zero interference.
"""

from __future__ import annotations

import argparse
import json
import os
import posixpath
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

TEST_FILE_PATTERNS = (
    re.compile(r"(^|/)tests?/", re.IGNORECASE),
    re.compile(r"(^|/)__tests__/", re.IGNORECASE),
    re.compile(r"(^|/)test_[^/]+\.py$", re.IGNORECASE),
    re.compile(r"_test\.[^/]+$", re.IGNORECASE),
    re.compile(r"\.spec\.[^/]+$", re.IGNORECASE),
    re.compile(r"\.test\.[^/]+$", re.IGNORECASE),
    re.compile(r"Tests?\.[^/]+$"),
)

BUILD_CONFIG_PATTERNS = (
    re.compile(r"(^|/)pyproject\.toml$", re.IGNORECASE),
    re.compile(r"(^|/)package\.json$", re.IGNORECASE),
    re.compile(r"(^|/)package-lock\.json$", re.IGNORECASE),
    re.compile(r"(^|/)pnpm-lock\.yaml$", re.IGNORECASE),
    re.compile(r"(^|/)yarn\.lock$", re.IGNORECASE),
    re.compile(r"(^|/)Cargo\.toml$", re.IGNORECASE),
    re.compile(r"(^|/)Cargo\.lock$", re.IGNORECASE),
    re.compile(r"(^|/)go\.mod$", re.IGNORECASE),
    re.compile(r"(^|/)go\.sum$", re.IGNORECASE),
    re.compile(r"(^|/)Makefile$", re.IGNORECASE),
    re.compile(r"(^|/)CMakeLists\.txt$", re.IGNORECASE),
    re.compile(r"(^|/)conftest\.py$", re.IGNORECASE),
    re.compile(r"(^|/)tsconfig(\.[^/]+)?\.json$", re.IGNORECASE),
    re.compile(r"(^|/)ruff\.toml$", re.IGNORECASE),
    re.compile(r"(^|/)\.eslintrc(\.[^/]+)?$", re.IGNORECASE),
    re.compile(r"(^|/)eslint\.config\.[^/]+$", re.IGNORECASE),
    re.compile(r"(^|/)\.github/workflows/", re.IGNORECASE),
    re.compile(r"(^|/)Dockerfile(\.[^/]+)?$", re.IGNORECASE),
    re.compile(r"\.csproj$", re.IGNORECASE),
    re.compile(r"(^|/)Directory\.Packages\.props$", re.IGNORECASE),
    re.compile(r"(^|/)Directory\.Build\.(props|targets)$", re.IGNORECASE),
)

PATCH_FILE_RE = re.compile(
    r"^\*\*\*\s+(?:Update|Add|Delete)\s+File:\s*(.+?)\s*$"
    r"|^\*\*\*\s+Move\s+to:\s*(.+?)\s*$",
    re.MULTILINE,
)


def _is_truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def _is_non_interactive() -> bool:
    return _is_truthy(os.environ.get("CI")) or _is_truthy(
        os.environ.get("PILOT_NON_INTERACTIVE")
    )


def _norm_posix(path_str: str) -> str:
    return path_str.replace("\\", "/")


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


def _get_pilot_context(cwd: str) -> dict[str, Any]:
    effective_cwd = cwd if cwd and os.path.isdir(cwd) else os.getcwd()
    in_wt, wt_kind = _is_inside_worktree_dir(effective_cwd)
    repo_root_str = _git_query(effective_cwd, "rev-parse", "--show-toplevel")
    branch = _git_query(effective_cwd, "branch", "--show-current") or ""
    repo_root = Path(repo_root_str).resolve() if repo_root_str else _find_repo_root_fallback(effective_cwd)

    has_state_file = False
    if repo_root is not None:
        if (repo_root / ".workflow_state.json").is_file():
            has_state_file = True
        # Also check primary checkout if inside .worktrees/<name>
        norm_root = _norm_posix(str(repo_root))
        wt_marker = "/.worktrees/"
        if wt_marker in norm_root.lower():
            idx = norm_root.lower().index(wt_marker)
            primary_root = Path(norm_root[:idx])
            if (primary_root / ".workflow_state.json").is_file():
                has_state_file = True

    active = (
        has_state_file
        or branch.startswith("workflow/")
        or wt_kind in {"verify", "feature"}
    )
    feature_active = branch.startswith("workflow/feature/") or wt_kind == "feature"
    return {
        "active": active,
        "feature_active": feature_active,
        "in_worktree": in_wt,
        "wt_kind": wt_kind,
        "branch": branch,
        "repo_root": repo_root,
        "cwd": effective_cwd,
    }


def _emit_no_opinion(harness: str) -> None:
    if harness == "antigravity":
        sys.stdout.write("{}\n")


def _emit_decision(harness: str, decision: str, reason: str) -> None:
    if harness == "antigravity":
        mapped = decision
        if decision == "ask":
            mapped = "force_ask"
        sys.stdout.write(json.dumps({"decision": mapped, "reason": reason}) + "\n")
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


def _extract_event(harness: str, payload: dict[str, Any]) -> tuple[str, str, str | None, list[str]]:
    """Return (cwd, tool_name, shell_command, target_file_paths)."""
    cwd = payload.get("cwd") or os.getcwd()
    if harness == "antigravity":
        tool_call = payload.get("toolCall") if isinstance(payload.get("toolCall"), dict) else {}
        tool_name = str(tool_call.get("name") or "")
        args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}
        cmd: str | None = None
        files: list[str] = []
        if tool_name == "run_command":
            raw = args.get("CommandLine")
            cmd = raw if isinstance(raw, str) else None
        elif tool_name in {"edit_file", "write_file"}:
            raw = args.get("Path")
            if isinstance(raw, str) and raw.strip():
                files.append(raw.strip())
        return str(cwd), tool_name, cmd, files

    tool_name = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    cmd = None
    files = []
    if tool_name in {"Bash", "PowerShell"}:
        raw = tool_input.get("command")
        cmd = raw if isinstance(raw, str) else None
    elif tool_name in {"Edit", "Write"}:
        raw = tool_input.get("file_path")
        if isinstance(raw, str) and raw.strip():
            files.append(raw.strip())
    elif tool_name == "apply_patch":
        raw = tool_input.get("command")
        if isinstance(raw, str):
            for match in PATCH_FILE_RE.finditer(raw):
                path = (match.group(1) or match.group(2) or "").strip()
                if path:
                    files.append(path)
    return str(cwd), tool_name, cmd, files


def _tier3_reason(cmd: str, ctx: dict[str, Any]) -> str | None:
    stripped = cmd.strip()
    if not stripped:
        return None
    branch = ctx["branch"]
    in_wt = ctx["in_worktree"]

    if re.search(r"\bgit\s+(?:-[^\n]*?\s+)*push\b", stripped, re.IGNORECASE):
        return (
            "Tier 3 action blocked by Pilot: 'git push' publishes changes externally and "
            "requires explicit human approval."
        )

    if re.search(r"\bgit\s+(?:-[^\n]*?\s+)*branch\s+-(?:D|d|f|M|m)\s+(?:refs/heads/)?(?:main|master)\b", stripped):
        return (
            "Tier 3 action blocked by Pilot: deleting or force-updating 'main'/'master' "
            "requires explicit human approval."
        )

    if re.search(r"\bgit\s+(?:checkout|switch)\s+(?:-[^\n]*?\s+)*(?:main|master)\b.*?(?:&&|;|\|\|)\s*git\s+(?:merge|rebase)\b", stripped, re.IGNORECASE):
        return (
            "Tier 3 action blocked by Pilot: merging or rebasing into 'main'/'master' "
            "requires explicit human approval."
        )

    if branch in {"main", "master"} and re.search(
        r"\bgit\s+(?:-[^\n]*?\s+)*(?:merge|rebase)\b(?!\s+--abort\b)", stripped, re.IGNORECASE
    ):
        return (
            f"Tier 3 action blocked by Pilot: merging or rebasing while on '{branch}' "
            "requires explicit human approval."
        )

    if not in_wt and re.search(r"\bgit\s+(?:-[^\n]*?\s+)*reset\s+--hard\b", stripped, re.IGNORECASE):
        return (
            "Tier 3 action blocked by Pilot: 'git reset --hard' outside an isolated "
            ".worktrees/ checkout requires explicit human approval."
        )

    if not in_wt and re.search(r"\brm\s+-(?:[a-zA-Z]*r[a-zA-Z]*f|[a-zA-Z]*f[a-zA-Z]*r)\b", stripped):
        if ".worktrees/" not in _norm_posix(stripped):
            return (
                "Tier 3 action blocked by Pilot: recursive forced deletion ('rm -rf') "
                "outside .worktrees/ requires explicit human approval."
            )

    if not in_wt and re.search(r"\bRemove-Item\b", stripped, re.IGNORECASE):
        if re.search(r"-Recurse\b", stripped, re.IGNORECASE) and re.search(r"-Force\b", stripped, re.IGNORECASE):
            if ".worktrees" not in _norm_posix(stripped):
                return (
                    "Tier 3 action blocked by Pilot: 'Remove-Item -Recurse -Force' "
                    "outside .worktrees/ requires explicit human approval."
                )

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

    # Relative path: normalize via posixpath and detect escaping repo root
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


def _load_allowed_files(repo_root: Path | None) -> set[str] | None:
    if repo_root is None:
        return None
    allowed_path = repo_root / ".agent_harness" / "allowed_files.json"
    if not allowed_path.is_file():
        return None
    try:
        data = json.loads(allowed_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if isinstance(data, dict) and isinstance(data.get("allowed_files"), list):
        items = data["allowed_files"]
    elif isinstance(data, list):
        items = data
    else:
        return set()
    result: set[str] = set()
    for item in items:
        if isinstance(item, str) and item.strip():
            result.add(re.sub(r"^(?:\./)+", "", posixpath.normpath(_norm_posix(item.strip()))))
    return result


def _is_test_file(rel_path: str) -> bool:
    return any(pat.search(rel_path) for pat in TEST_FILE_PATTERNS)


def _is_build_config(rel_path: str) -> bool:
    return any(pat.search(rel_path) for pat in BUILD_CONFIG_PATTERNS)


def _gate1_reason(files: list[str], ctx: dict[str, Any]) -> str | None:
    if not files or not ctx["feature_active"]:
        return None
    allowed = _load_allowed_files(ctx["repo_root"])

    for raw in files:
        rel, escapes = _rel_repo_path(raw, ctx)
        if rel is None:
            continue
        if escapes:
            return (
                f"Gate 1 boundary violation: '{raw}' escapes the active feature worktree. "
                "Restrict edits strictly to assigned files inside the worktree."
            )
        rel_clean = re.sub(r"^(?:\./)+", "", rel)
        if rel_clean == ".agent_harness" or rel_clean.startswith(".agent_harness/"):
            continue
        if allowed is not None and rel_clean not in allowed:
            return (
                f"Gate 1 boundary violation: '{rel_clean}' is not listed in "
                ".agent_harness/allowed_files.json for this work unit."
            )
        if allowed is None:
            if _is_test_file(rel_clean):
                return (
                    f"Gate 1 test-integrity violation: editing existing test file '{rel_clean}' "
                    "is blocked inside workflow/feature/* worktrees. Write synthesized proofs "
                    "under .agent_harness/ instead."
                )
            if _is_build_config(rel_clean):
                return (
                    f"Gate 1 build-config violation: editing '{rel_clean}' requires explicit "
                    "Tier 2 authorization in .agent_harness/allowed_files.json."
                )
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pilot PreToolUse safety guard")
    parser.add_argument(
        "--harness",
        required=True,
        choices=("antigravity", "claude", "codex"),
        help="Target harness hook protocol",
    )
    args = parser.parse_args(argv)
    harness: str = args.harness

    try:
        raw = sys.stdin.read()
        if not raw.strip():
            _emit_decision(harness, "deny", "Pilot safety guard received empty hook payload.")
            return 0
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError("Expected JSON object")
    except Exception as exc:
        _emit_decision(
            harness,
            "deny",
            f"Pilot safety guard failed to parse hook payload (fail-closed): {exc}",
        )
        return 0

    cwd, _tool_name, cmd, files = _extract_event(harness, payload)
    ctx = _get_pilot_context(cwd)
    if not ctx["active"]:
        _emit_no_opinion(harness)
        return 0

    if cmd is not None:
        t3 = _tier3_reason(cmd, ctx)
        if t3 is not None:
            if harness == "codex" or _is_non_interactive():
                _emit_decision(harness, "deny", t3)
            elif harness == "antigravity":
                _emit_decision(harness, "force_ask", t3)
            else:
                _emit_decision(harness, "ask", t3)
            return 0

    g1 = _gate1_reason(files, ctx)
    if g1 is not None:
        _emit_decision(harness, "deny", g1)
        return 0

    _emit_no_opinion(harness)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
