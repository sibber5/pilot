#!/usr/bin/env python3
"""Deterministic verification, routing, and state-compaction CLI for Pilot.

Zero external dependencies (Python 3.10+ standard library only).
All subcommands emit structured JSON to stdout.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import posixpath
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

STATE_VERSION = "2.0.0"
DEFAULT_COMPACT_THRESHOLD = 262_144  # 256 KB
DEFAULT_COMPACT_TARGET = 102_400     # 100 KB
MAX_PATCH_HASHES_RETAINED = 3
MAX_LOG_TAIL_CHARS = 8_000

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

EXCLUDED_INTEGRITY_SEGMENTS = {
    "__pycache__",
    ".pytest_cache",
    "node_modules",
    "bin",
    "obj",
    "TestResults",
    ".agent_harness",
    ".worktrees",
}

SUPPRESSION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("noqa", re.compile(r"#\s*noqa\b", re.IGNORECASE)),
    ("type-ignore", re.compile(r"#\s*type:\s*ignore\b", re.IGNORECASE)),
    ("ts-ignore", re.compile(r"@ts-ignore\b")),
    ("ts-expect-error", re.compile(r"@ts-expect-error\b")),
    ("eslint-disable", re.compile(r"eslint-disable\b")),
    ("pragma-warning-disable", re.compile(r"#pragma\s+warning\s+disable\b", re.IGNORECASE)),
    ("suppress-message", re.compile(r"\[\s*SuppressMessage\b")),
    ("rust-allow", re.compile(r"#\[\s*allow\s*\(")),
    ("go-nolint", re.compile(r"//\s*nolint\b")),
    ("java-suppress-warnings", re.compile(r"@SuppressWarnings\b")),
]

LENS_NAMES = (
    "correctness_and_edge_cases",
    "performance_and_resources",
    "concurrency_and_state",
    "security_and_invariants",
)


def _emit(data: dict[str, Any], code: int = 0) -> int:
    sys.stdout.write(json.dumps(data, indent=2) + "\n")
    return code


def _norm_rel(path: str) -> tuple[str, bool]:
    """Normalize a diff/user path to POSIX relative form and flag traversal."""
    cleaned = path.replace("\\", "/").strip()
    if not cleaned:
        return "", False
    if cleaned.startswith("/") or re.match(r"^[A-Za-z]:/", cleaned):
        return cleaned, True
    normed = posixpath.normpath(cleaned)
    if normed == ".." or normed.startswith("../"):
        return normed, True
    return re.sub(r"^(?:\./)+", "", normed), False


def _is_test_file(rel_path: str) -> bool:
    return any(pat.search(rel_path) for pat in TEST_FILE_PATTERNS)


def _is_build_config(rel_path: str) -> bool:
    return any(pat.search(rel_path) for pat in BUILD_CONFIG_PATTERNS)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_text(text: str) -> str:
    return _sha256_bytes(text.encode("utf-8"))


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".pilot_tmp_", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _budget_effective_cap(max_workers: int, remaining_budget_ratio: float) -> int:
    if max_workers < 1:
        max_workers = 1
    if remaining_budget_ratio >= 0.50:
        return max_workers
    if remaining_budget_ratio >= 0.20:
        return max(1, max_workers // 2)
    return 1


def _strip_diff_prefix(raw: str) -> str:
    p = raw.strip()
    if p == "/dev/null":
        return ""
    if p.startswith('"') and p.endswith('"'):
        p = p[1:-1]
    if p.startswith("a/") or p.startswith("b/"):
        return p[2:]
    return p


def _parse_diff_paths(diff_text: str) -> list[str]:
    """Extract all touched paths from a unified git diff (handles renames, binary, mode-only)."""
    paths: list[str] = []
    seen: set[str] = set()

    def add(raw: str) -> None:
        cleaned = _strip_diff_prefix(raw)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            paths.append(cleaned)

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            parts = line[len("diff --git "):].strip()
            # Handle standard "a/foo b/bar" or "--no-prefix" "foo bar"
            if parts.startswith("a/") and " b/" in parts:
                left, right = parts.split(" b/", 1)
                add(left)
                add("b/" + right)
            else:
                tokens = parts.split()
                if len(tokens) == 2:
                    add(tokens[0])
                    add(tokens[1])
        elif line.startswith("rename from "):
            add(line[len("rename from "):])
        elif line.startswith("rename to "):
            add(line[len("rename to "):])
        elif line.startswith("copy from "):
            add(line[len("copy from "):])
        elif line.startswith("copy to "):
            add(line[len("copy to "):])
        elif line.startswith("--- "):
            add(line[4:].split("\t", 1)[0])
        elif line.startswith("+++ "):
            add(line[4:].split("\t", 1)[0])
        elif line.startswith("Binary files ") and " and " in line and line.endswith(" differ"):
            body = line[len("Binary files "): -len(" differ")]
            left, right = body.split(" and ", 1)
            add(left)
            add(right)
    return paths


# ---------------------------------------------------------------------------
# Subcommand implementations
# ---------------------------------------------------------------------------

def cmd_tc(args: argparse.Namespace) -> int:
    if args.files < 0 or args.symbols < 0 or args.depth < 0:
        return _emit({"status": "ERROR", "message": "files, symbols, and depth must be >= 0"}, 2)
    if not (0.0 <= args.coupling <= 1.0):
        return _emit({"status": "ERROR", "message": "coupling must be between 0.0 and 1.0"}, 2)
    tc = round(
        0.35 * args.files + 0.25 * args.symbols + 0.25 * args.depth + 0.15 * args.coupling,
        4,
    )
    requires_planning = tc >= 1.5
    return _emit(
        {
            "tc": tc,
            "requires_planning": requires_planning,
            "route": "PLANNER_DAG" if requires_planning else "DIRECT_IMPLEMENTATION",
            "weights": {"files": 0.35, "symbols": 0.25, "depth": 0.25, "coupling": 0.15},
        }
    )


def cmd_auditor_pool(args: argparse.Namespace) -> int:
    files = max(0, args.files)
    domains = max(0, args.domains)
    if not (0.0 <= args.remaining_budget_ratio <= 1.0):
        return _emit({"status": "ERROR", "message": "remaining-budget-ratio must be in [0.0, 1.0]"}, 2)
    effective_cap = _budget_effective_cap(args.max_auditors, args.remaining_budget_ratio)
    n_min = 2 if files >= 10 else 1
    raw_n = max(n_min, domains, math.ceil(files / 25) if files > 0 else 1)
    n_auditors = min(raw_n, effective_cap)
    if n_auditors == 1:
        strategy = "SINGLE_AUDITOR"
        lenses: list[str] = ["general_defect_audit"]
    elif domains >= 2:
        strategy = "DOMAIN_PARTITIONING"
        lenses = []
    else:
        strategy = "ORTHOGONAL_LENSES"
        lenses = list(LENS_NAMES[:n_auditors])
    return _emit(
        {
            "n_auditors": n_auditors,
            "strategy": strategy,
            "lenses": lenses,
            "effective_cap": effective_cap,
            "remaining_budget_ratio": args.remaining_budget_ratio,
        }
    )


def cmd_verifier_pool(args: argparse.Namespace) -> int:
    candidates = max(0, args.candidates)
    if not (0.0 <= args.remaining_budget_ratio <= 1.0):
        return _emit({"status": "ERROR", "message": "remaining-budget-ratio must be in [0.0, 1.0]"}, 2)
    effective_cap = _budget_effective_cap(args.max_verifiers, args.remaining_budget_ratio)
    n_verifiers = min(candidates, effective_cap)
    return _emit(
        {
            "n_verifiers": n_verifiers,
            "effective_cap": effective_cap,
            "remaining_budget_ratio": args.remaining_budget_ratio,
        }
    )


def cmd_partition_units(args: argparse.Namespace) -> int:
    units_path = Path(args.units_file)
    try:
        payload = json.loads(units_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return _emit({"status": "ERROR", "message": f"Failed to read units file: {exc}"}, 2)

    units = payload.get("work_units") if isinstance(payload, dict) else payload
    if not isinstance(units, list):
        return _emit({"status": "ERROR", "message": "Expected JSON list or {'work_units': [...]}"}, 2)

    violations: list[str] = []
    normalized: list[dict[str, Any]] = []
    for idx, unit in enumerate(units):
        if not isinstance(unit, dict):
            violations.append(f"Unit at index {idx} is not an object.")
            continue
        uid = str(unit.get("unit_id") or f"UNIT-{idx + 1}")
        files = unit.get("target_files")
        symbols = unit.get("target_symbols")
        if not isinstance(files, list) or not (1 <= len(files) <= 3):
            violations.append(f"{uid}: target_files must contain 1 to 3 entries.")
            continue
        if not isinstance(symbols, list) or not (1 <= len(symbols) <= 5):
            violations.append(f"{uid}: target_symbols must contain 1 to 5 entries.")
            continue
        file_set = {_norm_rel(str(f))[0] for f in files}
        sym_set = {str(s).strip() for s in symbols if str(s).strip()}
        if not sym_set:
            violations.append(f"{uid}: target_symbols cannot be empty strings.")
            continue
        locks = file_set | {f"sym:{s}" for s in sym_set}
        normalized.append({"unit_id": uid, "locks": locks, "target_files": sorted(file_set), "target_symbols": sorted(sym_set)})

    if violations:
        return _emit({"status": "INVALID_WORK_UNITS", "violations": violations}, 1)

    # Greedy stage coloring so no two units in the same stage share file or symbol locks
    stages: list[dict[str, Any]] = []
    for entry in normalized:
        placed = False
        for stage in stages:
            if stage["used_locks"].isdisjoint(entry["locks"]):
                stage["unit_ids"].append(entry["unit_id"])
                stage["used_locks"].update(entry["locks"])
                placed = True
                break
        if not placed:
            stages.append({"unit_ids": [entry["unit_id"]], "used_locks": set(entry["locks"])})

    return _emit(
        {
            "status": "OK",
            "total_units": len(normalized),
            "stage_count": len(stages),
            "stages": [s["unit_ids"] for s in stages],
        }
    )


def cmd_check_boundary(args: argparse.Namespace) -> int:
    diff_path = Path(args.diff_file)
    try:
        diff_text = diff_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return _emit({"status": "ERROR", "message": f"Failed to read diff file: {exc}"}, 2)

    touched = _parse_diff_paths(diff_text)
    allowed_set: set[str] | None = None
    if args.allowed_files:
        allowed_set = set()
        for f in args.allowed_files:
            norm, escapes = _norm_rel(f)
            if escapes or not norm:
                return _emit({"status": "ERROR", "message": f"Invalid allowed file path: {f}"}, 2)
            allowed_set.add(norm)

    violations: list[dict[str, str]] = []
    for raw in touched:
        norm, escapes = _norm_rel(raw)
        if escapes:
            violations.append({"path": raw, "rule": "PATH_TRAVERSAL", "message": f"Path escapes repository root: {raw}"})
            continue
        if not norm:
            continue
        if norm == ".agent_harness" or norm.startswith(".agent_harness/"):
            continue
        if allowed_set is not None and norm not in allowed_set:
            violations.append({"path": norm, "rule": "OUT_OF_SCOPE", "message": f"File '{norm}' is outside --allowed-files."})
            continue
        if _is_test_file(norm):
            violations.append({"path": norm, "rule": "TEST_FILE_PROTECTED", "message": f"Modifying existing test file '{norm}' is disallowed in Gate 1."})
            continue
        if _is_build_config(norm):
            if not (args.allow_build_files and allowed_set is not None and norm in allowed_set):
                violations.append(
                    {
                        "path": norm,
                        "rule": "BUILD_CONFIG_PROTECTED",
                        "message": f"Modifying build/config file '{norm}' requires --allow-build-files and explicit --allowed-files entry.",
                    }
                )

    passed = len(violations) == 0
    return _emit(
        {
            "status": "PASSED" if passed else "BOUNDARY_VIOLATION",
            "passed": passed,
            "touched_files": touched,
            "violations": violations,
        },
        0 if passed else 1,
    )


def cmd_check_suppressions(args: argparse.Namespace) -> int:
    diff_path = Path(args.diff_file)
    try:
        diff_text = diff_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return _emit({"status": "ERROR", "message": f"Failed to read diff file: {exc}"}, 2)

    current_file = ""
    findings: list[dict[str, str]] = []
    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            current_file = _strip_diff_prefix(line[4:].split("\t", 1)[0])
            continue
        if line.startswith("+") and not line.startswith("+++"):
            added = line[1:]
            for rule_name, pat in SUPPRESSION_PATTERNS:
                if pat.search(added):
                    findings.append(
                        {
                            "file": current_file,
                            "rule": rule_name,
                            "line": added.strip(),
                        }
                    )
    passed = len(findings) == 0
    return _emit(
        {
            "status": "PASSED" if passed else "SUPPRESSIONS_DETECTED",
            "passed": passed,
            "findings": findings,
        },
        0 if passed else 1,
    )


def _snapshot_test_files(repo_dir: Path) -> dict[str, str]:
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(repo_dir),
            "-c",
            "core.quotepath=false",
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
            "--",
            ":(icase)*test*",
            ":(icase)*spec*",
        ],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git ls-files failed ({proc.returncode}): {err}")

    hashes: dict[str, str] = {}
    for raw_entry in proc.stdout.split(b"\x00"):
        if not raw_entry:
            continue
        rel = raw_entry.decode("utf-8", errors="replace").replace("\\", "/")
        parts = rel.split("/")
        if any(seg in EXCLUDED_INTEGRITY_SEGMENTS for seg in parts):
            continue
        full = repo_dir / rel
        if not full.is_file():
            continue
        hashes[rel] = _sha256_bytes(full.read_bytes())
    return dict(sorted(hashes.items()))


def cmd_test_integrity(args: argparse.Namespace) -> int:
    repo_dir = Path(args.repo_dir).resolve()
    if not repo_dir.is_dir():
        return _emit({"status": "ERROR", "message": f"repo-dir does not exist: {repo_dir}"}, 2)
    try:
        current = _snapshot_test_files(repo_dir)
    except Exception as exc:
        return _emit({"status": "ERROR", "message": str(exc)}, 2)

    if not args.baseline:
        return _emit({"status": "SNAPSHOT_OK", "count": len(current), "checksums": current}, 0)

    baseline_path = Path(args.baseline)
    try:
        raw = json.loads(baseline_path.read_text(encoding="utf-8"))
        baseline_map = raw["checksums"] if isinstance(raw, dict) and isinstance(raw.get("checksums"), dict) else raw
        if not isinstance(baseline_map, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in baseline_map.items()
        ):
            raise ValueError("Invalid checksums map")
    except (OSError, ValueError) as exc:
        return _emit({"status": "ERROR", "message": f"Invalid baseline snapshot: {exc}"}, 2)

    modified = sorted(k for k, v in baseline_map.items() if k in current and current[k] != v)
    deleted = sorted(k for k in baseline_map if k not in current)
    added = sorted(k for k in current if k not in baseline_map)
    ok = not modified and not deleted and not added
    return _emit(
        {
            "status": "PASSED" if ok else "TEST_INTEGRITY_TAMPERED",
            "passed": ok,
            "modified": modified,
            "deleted": deleted,
            "added": added,
        },
        0 if ok else 2,
    )


def _kill_process_tree(proc: subprocess.Popen[str]) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            capture_output=True,
            check=False,
        )
        try:
            proc.kill()
        except OSError:
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            try:
                proc.kill()
            except OSError:
                pass


def _execute_command_guarded(
    cmd: str, repo_dir: Path, timeout_sec: int, save_log: str | None = None
) -> dict[str, Any]:
    start = time.monotonic()
    kwargs: dict[str, Any] = {
        "shell": True,
        "cwd": str(repo_dir),
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True

    proc = subprocess.Popen(cmd, **kwargs)
    timed_out = False
    try:
        stdout, stderr = proc.communicate(timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_process_tree(proc)
        try:
            stdout, stderr = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            stdout, stderr = "", ""

    duration = round(time.monotonic() - start, 3)
    combined = (stdout or "") + ("\n" + stderr if stderr else "")
    if save_log:
        log_path = Path(save_log)
        if not log_path.is_absolute():
            log_path = repo_dir / log_path
        _atomic_write_text(log_path, combined)

    if timed_out:
        return {
            "status": "TEST_TIMEOUT_EXCEEDED",
            "exit_code": None,
            "duration_sec": duration,
            "timeout_sec": timeout_sec,
            "output_tail": combined[-MAX_LOG_TAIL_CHARS:],
        }

    rc = proc.returncode
    return {
        "status": "PASSED" if rc == 0 else "FAILED",
        "exit_code": rc,
        "duration_sec": duration,
        "output_tail": combined[-MAX_LOG_TAIL_CHARS:],
    }


def cmd_run_test_cmd(args: argparse.Namespace) -> int:
    repo_dir = Path(args.repo_dir).resolve()
    if not repo_dir.is_dir():
        return _emit({"status": "ERROR", "message": f"repo-dir does not exist: {repo_dir}"}, 2)
    result = _execute_command_guarded(args.cmd, repo_dir, args.timeout, args.save_log)
    if result["status"] == "TEST_TIMEOUT_EXCEEDED":
        return _emit(result, 2)
    return _emit(result, 0 if result["exit_code"] == 0 else 1)


def _detect_framework(log_text: str) -> str:
    if re.search(r"^FAILED\s+\S+::\S+", log_text, re.MULTILINE) or "pytest" in log_text.lower():
        return "pytest"
    if re.search(r"^(?:FAIL|ERROR):\s+\S+\s+\(", log_text, re.MULTILINE):
        return "unittest"
    if re.search(r"^\s*Failed\s+\S+", log_text, re.MULTILINE) and "dotnet" in log_text.lower():
        return "dotnet"
    if re.search(r"^test\s+\S+\s+\.\.\.\s+FAILED$", log_text, re.MULTILINE):
        return "cargo"
    if re.search(r"^---\s+FAIL:\s+\S+", log_text, re.MULTILINE):
        return "go"
    if re.search(r"^\s*(?:FAIL|×|✕)\s+\S+", log_text, re.MULTILINE):
        return "jest"
    return "unknown"


def _parse_failed_tests(log_text: str, framework: str) -> tuple[str, list[str]]:
    fw = _detect_framework(log_text) if framework == "auto" else framework
    failed: set[str] = set()
    if fw == "pytest":
        for m in re.finditer(r"^(?:FAILED|ERROR)\s+([^\s]+)", log_text, re.MULTILINE):
            failed.add(m.group(1))
    elif fw == "unittest":
        for m in re.finditer(r"^(?:FAIL|ERROR):\s+(\S+\s+\([^)]+\))", log_text, re.MULTILINE):
            failed.add(m.group(1))
    elif fw == "dotnet":
        for m in re.finditer(r"^\s*Failed\s+([^\s\[]+)", log_text, re.MULTILINE):
            failed.add(m.group(1))
    elif fw == "cargo":
        for m in re.finditer(r"^test\s+(\S+)\s+\.\.\.\s+FAILED$", log_text, re.MULTILINE):
            failed.add(m.group(1))
    elif fw == "go":
        for m in re.finditer(r"^---\s+FAIL:\s+(\S+)", log_text, re.MULTILINE):
            failed.add(m.group(1))
    elif fw in {"jest", "vitest"}:
        for m in re.finditer(r"^\s*(?:●|×|✕)\s+(.+?)\s*$", log_text, re.MULTILINE):
            label = m.group(1).strip()
            if label and not label.startswith("Console"):
                failed.add(label)
    else:
        # Fallback: check common failure headers only when explicitly unknown
        for pat in (
            r"^(?:FAILED|ERROR)\s+([^\s]+)",
            r"^(?:FAIL|ERROR):\s+(\S+\s+\([^)]+\))",
            r"^---\s+FAIL:\s+(\S+)",
            r"^test\s+(\S+)\s+\.\.\.\s+FAILED$",
        ):
            for m in re.finditer(pat, log_text, re.MULTILINE):
                failed.add(m.group(1))
    return fw, sorted(failed)


def cmd_delta_test_gate(args: argparse.Namespace) -> int:
    repo_dir = Path(args.repo_dir).resolve()
    if not repo_dir.is_dir():
        return _emit({"status": "ERROR", "message": f"repo-dir does not exist: {repo_dir}"}, 2)
    if bool(args.cmd) == bool(args.current_test_log):
        return _emit({"status": "ERROR", "message": "Specify exactly one of --cmd or --current-test-log."}, 2)

    exit_code: int | None = None
    if args.cmd:
        res = _execute_command_guarded(args.cmd, repo_dir, args.timeout, args.save_log)
        if res["status"] == "TEST_TIMEOUT_EXCEEDED":
            return _emit(res, 2)
        exit_code = res["exit_code"]
        log_text = res["output_tail"]
        if args.save_log:
            log_path = Path(args.save_log)
            if not log_path.is_absolute():
                log_path = repo_dir / log_path
            log_text = log_path.read_text(encoding="utf-8", errors="replace")
    else:
        log_path = Path(args.current_test_log)
        try:
            log_text = log_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return _emit({"status": "ERROR", "message": f"Failed to read test log: {exc}"}, 2)

    fw, failures = _parse_failed_tests(log_text, args.test_framework)

    # Fail closed if command failed with zero parsed failures (build/collection crash)
    if exit_code is not None and exit_code != 0 and not failures:
        return _emit(
            {
                "status": "TEST_HARNESS_ERROR",
                "exit_code": exit_code,
                "framework": fw,
                "message": "Test command exited non-zero with 0 parsed failing test IDs (build/collection/harness crash).",
                "output_tail": log_text[-MAX_LOG_TAIL_CHARS:],
            },
            2,
        )

    if args.record_baseline:
        out_path = Path(args.record_baseline)
        if not out_path.is_absolute():
            out_path = repo_dir / out_path
        payload = {
            "framework": fw,
            "exit_code": exit_code,
            "failed_tests": failures,
        }
        _atomic_write_text(out_path, json.dumps(payload, indent=2) + "\n")
        return _emit({"status": "BASELINE_RECORDED", "baseline_file": str(out_path), **payload}, 0)

    if not args.baseline_failures:
        return _emit({"status": "ERROR", "message": "Provide --record-baseline or --baseline-failures."}, 2)

    base_path = Path(args.baseline_failures)
    try:
        base_data = json.loads(base_path.read_text(encoding="utf-8"))
        base_list = base_data.get("failed_tests")
        if not isinstance(base_list, list) or not all(isinstance(x, str) for x in base_list):
            raise ValueError("baseline failed_tests must be a list of strings")
    except (OSError, ValueError) as exc:
        return _emit({"status": "ERROR", "message": f"Invalid baseline failures file: {exc}"}, 2)

    baseline_set = set(base_list)
    current_set = set(failures)
    new_regressions = sorted(current_set - baseline_set)
    resolved = sorted(baseline_set - current_set)

    if new_regressions:
        return _emit(
            {
                "status": "NEW_REGRESSIONS_DETECTED",
                "passed": False,
                "framework": fw,
                "raw_exit_code": exit_code,
                "new_regressions": new_regressions,
                "resolved_baseline_failures": resolved,
            },
            1,
        )

    return _emit(
        {
            "status": "STATUS_DELTA_REGRESSION_PASS",
            "passed": True,
            "framework": fw,
            "raw_exit_code": exit_code,
            "new_regressions": [],
            "resolved_baseline_failures": resolved,
        },
        0,
    )


def _canonicalize_diff_for_hash(diff_text: str) -> str:
    """Strip headers, line numbers, comments, and whitespace strictly for oscillation hashing."""
    lines: list[str] = []
    for line in diff_text.splitlines():
        if line.startswith(("diff --git ", "index ", "--- ", "+++ ", "@@ ")):
            continue
        if not line or line[0] not in "+-":
            continue
        sign = line[0]
        body = line[1:].strip()
        if not body:
            continue
        if body.startswith(("#", "//", "/*", "*", "<!--")):
            continue
        body = re.sub(r"\s+", " ", body)
        lines.append(sign + body)
    return "\n".join(sorted(lines))


def _ensure_v2_state(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize a v1 or v2 workflow state object to the v2.0.0 tripartite schema."""
    if raw.get("state_version") == STATE_VERSION:
        state = dict(raw)
    else:
        state = {
            "state_version": STATE_VERSION,
            "iteration_index": int(raw.get("iteration_index", raw.get("iteration_completed", 0)) or 0),
            "active_git_head": str(raw.get("active_git_head", "")),
            "iteration_start_head": str(raw.get("iteration_start_head", raw.get("active_git_head", ""))),
            "integration_branch": str(raw.get("integration_branch", "workflow/candidate-fixes")),
            "semantic_memory": dict(raw.get("semantic_memory") or {}),
            "episodic_memory": {
                "resolved_findings": list(raw.get("cumulative_resolved_findings") or []),
                "unverified_tombstones": list(raw.get("unverified_tombstones") or []),
                "exhausted_implementation_findings": list(raw.get("exhausted_implementation_findings") or []),
                "cumulative_patch_hashes": list(raw.get("patch_history") or []),
                "active_regression_test_matrix": list(raw.get("active_regression_test_matrix") or []),
                "regression_test_matrix_checksum": str(raw.get("regression_test_matrix_checksum", "")),
                "historical_execution_digests": list(raw.get("historical_execution_digests") or []),
            },
            "working_state": {
                "active_phase": str(raw.get("active_phase", "IDLE")),
                "convergence_metrics": dict(raw.get("convergence_metrics") or {}),
            },
        }
    state.setdefault("semantic_memory", {})
    ep = state.setdefault("episodic_memory", {})
    ep.setdefault("resolved_findings", [])
    ep.setdefault("unverified_tombstones", [])
    ep.setdefault("exhausted_implementation_findings", [])
    ep.setdefault("cumulative_patch_hashes", [])
    ep.setdefault("active_regression_test_matrix", [])
    ep.setdefault("regression_test_matrix_checksum", "")
    ep.setdefault("historical_execution_digests", [])
    ws = state.setdefault("working_state", {})
    ws.setdefault("active_phase", "IDLE")
    ws.setdefault("convergence_metrics", {})
    return state


def _compact_state_file(
    state_path: Path, threshold_bytes: int, target_bytes: int, force: bool
) -> dict[str, Any]:
    raw_bytes = state_path.read_bytes()
    original_size = len(raw_bytes)
    raw = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Workflow state must be a JSON object")

    needs_migration = raw.get("state_version") != STATE_VERSION
    if not force and not needs_migration and original_size <= threshold_bytes:
        return {
            "status": "NO_COMPACTION_NEEDED",
            "original_bytes": original_size,
            "final_bytes": original_size,
            "state_version": STATE_VERSION,
        }

    state = _ensure_v2_state(raw)
    ep = state["episodic_memory"]
    ws = state["working_state"]

    # Trim patch hashes to last 3 (supports 1-, 2-, and 3-cycle oscillation detection)
    hashes = list(ep.get("cumulative_patch_hashes") or [])
    if len(hashes) > MAX_PATCH_HASHES_RETAINED:
        pruned = hashes[:-MAX_PATCH_HASHES_RETAINED]
        ep["archived_patch_hashes_pruned"] = int(ep.get("archived_patch_hashes_pruned", 0)) + len(pruned)
        ep["cumulative_patch_hashes"] = hashes[-MAX_PATCH_HASHES_RETAINED:]

    # Digest verbose historical logs/transcripts
    digests = list(ep.get("historical_execution_digests") or [])
    compact_digests: list[str] = []
    for item in digests:
        if isinstance(item, str) and re.fullmatch(r"[0-9a-f]{64}", item):
            compact_digests.append(item)
        else:
            compact_digests.append(_sha256_text(json.dumps(item, sort_keys=True)))
    if len(compact_digests) > 20:
        ep["archived_history_sha256"] = _sha256_text("\n".join(compact_digests[:-20]))
        compact_digests = compact_digests[-20:]
    ep["historical_execution_digests"] = compact_digests

    # Strip verbose diffs/bodies from resolved findings
    compact_resolved: list[dict[str, Any]] = []
    for rf in ep.get("resolved_findings") or []:
        if isinstance(rf, dict):
            compact_resolved.append(
                {
                    "finding_id": rf.get("finding_id", ""),
                    "commit_hash": rf.get("commit_hash", rf.get("commit", "")),
                }
            )
        elif isinstance(rf, str):
            compact_resolved.append({"finding_id": rf, "commit_hash": ""})
    ep["resolved_findings"] = compact_resolved

    # Drop verbose scratch fields inside working_state while preserving convergence metrics
    metrics = dict(ws.get("convergence_metrics") or {})
    metrics["total_unverified_tombstones"] = len(ep["unverified_tombstones"])
    metrics["total_exhausted"] = len(ep["exhausted_implementation_findings"])
    metrics["total_resolved"] = len(ep["resolved_findings"]) + int(ep.get("archived_resolved_count", 0))
    ws["convergence_metrics"] = metrics
    for key in list(ws.keys()):
        if key not in {"active_phase", "active_domain", "token_spend", "convergence_metrics"}:
            del ws[key]

    serialized = json.dumps(state, separators=(",", ":")) + "\n"
    # If still over target_bytes, roll oldest resolved_findings into SHA-256 digest
    while len(serialized.encode("utf-8")) > target_bytes and ep["resolved_findings"]:
        rolled = ep["resolved_findings"].pop(0)
        prev = ep.get("archived_resolved_sha256", "")
        ep["archived_resolved_sha256"] = _sha256_text(prev + json.dumps(rolled, sort_keys=True))
        ep["archived_resolved_count"] = int(ep.get("archived_resolved_count", 0)) + 1
        serialized = json.dumps(state, separators=(",", ":")) + "\n"

    _atomic_write_text(state_path, serialized)
    final_size = len(serialized.encode("utf-8"))
    over_budget = final_size > target_bytes
    if over_budget:
        sys.stderr.write(
            f"WARNING: Compacted state ({final_size} bytes) still exceeds target ({target_bytes} bytes) "
            "due to irreducible active tombstones/exhausted entries.\n"
        )
    return {
        "status": "COMPACTED_OVER_BUDGET" if over_budget else "COMPACTED_OK",
        "state_version": STATE_VERSION,
        "original_bytes": original_size,
        "final_bytes": final_size,
        "target_bytes": target_bytes,
        "preserved_tombstones": len(ep["unverified_tombstones"]),
        "preserved_exhausted": len(ep["exhausted_implementation_findings"]),
    }


def cmd_diff_hash(args: argparse.Namespace) -> int:
    diff_path = Path(args.diff_file)
    try:
        diff_text = diff_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return _emit({"status": "ERROR", "message": f"Failed to read diff file: {exc}"}, 2)

    canonical = _canonicalize_diff_for_hash(diff_text)
    current_hash = _sha256_text(canonical)
    history: list[str] = []
    compaction_info: dict[str, Any] | None = None

    if args.history_file:
        hist_path = Path(args.history_file)
        if hist_path.is_file():
            try:
                raw = json.loads(hist_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    ep = raw.get("episodic_memory")
                    if isinstance(ep, dict) and isinstance(ep.get("cumulative_patch_hashes"), list):
                        history = [str(x) for x in ep["cumulative_patch_hashes"]]
                    elif isinstance(raw.get("patch_history"), list):
                        history = [str(x) for x in raw["patch_history"]]
            except (OSError, ValueError) as exc:
                return _emit({"status": "ERROR", "message": f"Invalid history file: {exc}"}, 2)
            if args.compact:
                compaction_info = _compact_state_file(
                    hist_path, DEFAULT_COMPACT_THRESHOLD, DEFAULT_COMPACT_TARGET, False
                )

    recent = history[-MAX_PATCH_HASHES_RETAINED:]
    is_oscillating = current_hash in recent
    result: dict[str, Any] = {
        "current_hash": current_hash,
        "recent_hashes": recent,
        "is_oscillating": is_oscillating,
        "status": "STATUS_OSCILLATION_DETECTED" if is_oscillating else "OK",
    }
    if compaction_info is not None:
        result["compaction"] = compaction_info
    return _emit(result, 0)


def cmd_tombstone_hash(args: argparse.Namespace) -> int:
    norm_file, _ = _norm_rel(args.file)
    norm_symbol = args.symbol.strip()
    norm_cat = args.category.strip().lower()
    if args.ast_kind:
        kind = args.ast_kind.strip().lower()
        preimage = f"v2\x00{norm_file}\x00{norm_symbol}\x00{norm_cat}\x00{kind}"
        canonical_key = f"{norm_file}::{norm_symbol}::{norm_cat}#ast_kind={kind}"
    else:
        preimage = f"{norm_file}::{norm_symbol}::{norm_cat}"
        canonical_key = preimage
    return _emit(
        {
            "canonical_key": canonical_key,
            "signature_hash": _sha256_text(preimage),
            "ast_kind": args.ast_kind.strip() if args.ast_kind else None,
        }
    )


def cmd_compact_state(args: argparse.Namespace) -> int:
    state_path = Path(args.state_file)
    if not state_path.is_file():
        return _emit({"status": "ERROR", "message": f"State file not found: {state_path}"}, 2)
    try:
        info = _compact_state_file(state_path, args.threshold_bytes, args.target_bytes, args.force)
    except Exception as exc:
        return _emit({"status": "ERROR", "message": str(exc)}, 2)
    return _emit(info, 0)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Pilot deterministic gate and routing CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_tc = sub.add_parser("tc", help="Compute Task Complexity (Tc) and planning route")
    p_tc.add_argument("--files", type=int, required=True)
    p_tc.add_argument("--symbols", type=int, required=True)
    p_tc.add_argument("--depth", type=int, required=True)
    p_tc.add_argument("--coupling", type=float, required=True)
    p_tc.set_defaults(func=cmd_tc)

    p_ap = sub.add_parser("auditor-pool", help="Calculate auditor pool size and partitioning strategy")
    p_ap.add_argument("--files", type=int, required=True)
    p_ap.add_argument("--domains", type=int, required=True)
    p_ap.add_argument("--max-auditors", type=int, default=4)
    p_ap.add_argument("--remaining-budget-ratio", type=float, default=1.0)
    p_ap.set_defaults(func=cmd_auditor_pool)

    p_vp = sub.add_parser("verifier-pool", help="Calculate verifier pool size")
    p_vp.add_argument("--candidates", type=int, required=True)
    p_vp.add_argument("--max-verifiers", type=int, default=4)
    p_vp.add_argument("--remaining-budget-ratio", type=float, default=1.0)
    p_vp.set_defaults(func=cmd_verifier_pool)

    p_pu = sub.add_parser("partition-units", help="Validate work unit caps and partition into disjoint stages")
    p_pu.add_argument("--units-file", required=True)
    p_pu.set_defaults(func=cmd_partition_units)

    p_cb = sub.add_parser("check-boundary", help="Gate 1: Validate diff paths against boundaries")
    p_cb.add_argument("--diff-file", required=True)
    p_cb.add_argument("--allowed-files", nargs="*", default=None)
    p_cb.add_argument("--allow-build-files", action="store_true")
    p_cb.set_defaults(func=cmd_check_boundary)

    p_cs = sub.add_parser("check-suppressions", help="Gate 3: Scan added diff lines for inline suppressions")
    p_cs.add_argument("--diff-file", required=True)
    p_cs.set_defaults(func=cmd_check_suppressions)

    p_ti = sub.add_parser("test-integrity", help="Gate 2: Snapshot or verify SHA-256 checksums of test files")
    p_ti.add_argument("--repo-dir", required=True)
    p_ti.add_argument("--baseline", default=None)
    p_ti.set_defaults(func=cmd_test_integrity)

    p_rt = sub.add_parser("run-test-cmd", help="Run test command with process-tree timeout guard")
    p_rt.add_argument("--cmd", required=True)
    p_rt.add_argument("--repo-dir", required=True)
    p_rt.add_argument("--timeout", type=int, default=120)
    p_rt.add_argument("--save-log", default=None)
    p_rt.set_defaults(func=cmd_run_test_cmd)

    p_dg = sub.add_parser("delta-test-gate", help="Gate 2: Delta regression gating")
    p_dg.add_argument("--repo-dir", required=True)
    p_dg.add_argument("--record-baseline", default=None)
    p_dg.add_argument("--baseline-failures", default=None)
    p_dg.add_argument("--cmd", default=None)
    p_dg.add_argument("--current-test-log", default=None)
    p_dg.add_argument("--timeout", type=int, default=120)
    p_dg.add_argument(
        "--test-framework",
        default="auto",
        choices=("auto", "pytest", "unittest", "jest", "vitest", "dotnet", "cargo", "go"),
    )
    p_dg.add_argument("--save-log", default=None)
    p_dg.set_defaults(func=cmd_delta_test_gate)

    p_dh = sub.add_parser("diff-hash", help="Canonicalize diff for oscillation detection")
    p_dh.add_argument("--diff-file", required=True)
    p_dh.add_argument("--history-file", default=None)
    p_dh.add_argument("--compact", action="store_true")
    p_dh.set_defaults(func=cmd_diff_hash)

    p_th = sub.add_parser("tombstone-hash", help="Compute deterministic tombstone signature hash")
    p_th.add_argument("--file", required=True)
    p_th.add_argument("--symbol", required=True)
    p_th.add_argument("--category", required=True)
    p_th.add_argument("--ast-kind", default=None)
    p_th.set_defaults(func=cmd_tombstone_hash)

    p_cm = sub.add_parser("compact-state", help="Migrate and compact .workflow_state.json")
    p_cm.add_argument("--state-file", required=True)
    p_cm.add_argument("--threshold-bytes", type=int, default=DEFAULT_COMPACT_THRESHOLD)
    p_cm.add_argument("--target-bytes", type=int, default=DEFAULT_COMPACT_TARGET)
    p_cm.add_argument("--force", action="store_true")
    p_cm.set_defaults(func=cmd_compact_state)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
