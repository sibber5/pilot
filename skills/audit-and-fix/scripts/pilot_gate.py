#!/usr/bin/env python3
"""Deterministic verification, routing, and state-compaction CLI for Pilot.

Zero external dependencies (Python 3.10+ standard library only).
All subcommands emit structured JSON to stdout.
"""

from __future__ import annotations

import argparse
import contextlib
import glob
import hashlib
import importlib.util
import io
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

def _load_policy() -> dict[str, Any]:
    policy_path = Path(__file__).resolve().parents[3] / "scripts" / "policy.json"
    return json.loads(policy_path.read_text(encoding="utf-8"))


_POLICY = _load_policy()


def _compile_patterns(entries: list[dict[str, Any]]) -> tuple[re.Pattern[str], ...]:
    return tuple(
        re.compile(e["pattern"], re.IGNORECASE if e.get("ignore_case") else 0)
        for e in entries
    )


TEST_FILE_PATTERNS = _compile_patterns(_POLICY["test_file_patterns"])
BUILD_CONFIG_PATTERNS = _compile_patterns(_POLICY["build_config_patterns"])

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

EXCLUDED_ARTIFACT_FILES = {".coverage", "coverage.xml"}
EXCLUDED_ARTIFACT_SUFFIXES = (".pyc", ".pyo")

SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
HARNESS_REPRO_RE = re.compile(r"^\.agent_harness/reproduce_[A-Za-z0-9._-]+\.[A-Za-z0-9]+$")
SENSITIVE_ENV_RE = re.compile(
    r"(?:^|_)(?:API_KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|CREDENTIALS|PRIVATE_KEY)$"
    r"|^(?:AWS_|GITHUB_|GH_|NPM_TOKEN|PYPI_|GOOGLE_APPLICATION_CREDENTIALS|SSH_AUTH_SOCK|ANTHROPIC_|OPENAI_|GEMINI_)",
    re.IGNORECASE,
)

CMD_RED_FLAG_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("network-tool", re.compile(r"\b(?:curl|wget|invoke-webrequest|invoke-restmethod|iwr|irm|ncat|nc)\b", re.IGNORECASE)),
    ("sensitive-path", re.compile(r"(?:~[/\\]\.(?:ssh|aws)|\.ssh[/\\]|\.aws[/\\]|/etc/passwd|\.workflow_state\.json)", re.IGNORECASE)),
    ("bypass-flag", re.compile(r"(?:^|\s)--no-verify(?=\s|$)")),
)

REPRO_SCRIPT_RED_FLAGS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("non-cwd-path", re.compile(r"\b__file__\b|\bimport\.meta\.url\b|\b__dirname\b")),
    ("network-call", re.compile(r"\b(?:urllib\.request|http\.client|requests\.(?:get|post|put|delete|head|request)|httpx\.|aiohttp|socket\.create_connection|fetch\s*\()")),
    ("sensitive-path", re.compile(r"(?:~[/\\]\.(?:ssh|aws)|\.ssh[/\\]|\.aws[/\\]|/etc/passwd|\.workflow_state\.json)", re.IGNORECASE)),
)

NON_CODE_SUPPRESSION_EXTS = {".md", ".markdown", ".rst", ".txt", ".adoc"}

SUPPRESSION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("noqa", re.compile(r"#\s*noqa\b", re.IGNORECASE)),
    ("type-ignore", re.compile(r"#\s*type:\s*ignore\b", re.IGNORECASE)),
    ("pyright-ignore", re.compile(r"#\s*pyright:\s*ignore\b", re.IGNORECASE)),
    ("ts-ignore", re.compile(r"@ts-ignore\b")),
    ("ts-expect-error", re.compile(r"@ts-expect-error\b")),
    ("ts-nocheck", re.compile(r"@ts-nocheck\b")),
    ("eslint-disable", re.compile(r"eslint-disable\b")),
    ("biome-ignore", re.compile(r"(?://|/\*)\s*biome-ignore\b")),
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


def _is_safe_id(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    s = value.strip()
    return bool(s) and ".." not in s and bool(SAFE_ID_RE.fullmatch(s))


def _is_excluded_untracked(rel_path: str) -> bool:
    parts = rel_path.split("/")
    if any(seg in EXCLUDED_INTEGRITY_SEGMENTS for seg in parts):
        return True
    name = parts[-1]
    if name in EXCLUDED_ARTIFACT_FILES or name.lower().endswith(EXCLUDED_ARTIFACT_SUFFIXES):
        return True
    return False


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


def _strip_worktree_prefix(norm_path: str) -> tuple[str, bool]:
    """Strip '.worktrees/<name>/' prefix; flag bare '.worktrees' or '.worktrees/<name>' as invalid."""
    if norm_path == ".worktrees" or norm_path.startswith(".worktrees/"):
        m = re.match(r"^\.worktrees/[^/]+/(.+)$", norm_path)
        if m:
            return m.group(1), False
        return norm_path, True
    return norm_path, False


def _load_json_arg(raw: str) -> Any:
    if raw.startswith("@"):
        return json.loads(Path(raw[1:]).read_text(encoding="utf-8"))
    return json.loads(raw)


def _is_test_file(rel_path: str) -> bool:
    return any(pat.search(rel_path) for pat in TEST_FILE_PATTERNS)


def _is_build_config(rel_path: str) -> bool:
    return any(pat.search(rel_path) for pat in BUILD_CONFIG_PATTERNS)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_text(text: str) -> str:
    return _sha256_bytes(text.encode("utf-8"))


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".pilot_tmp_", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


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
    max_files = args.max_files
    max_symbols = args.max_symbols
    if max_files < 1 or max_symbols < 1:
        return _emit({"status": "ERROR", "message": "--max-files and --max-symbols must be >= 1"}, 2)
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
        raw_uid = unit.get("unit_id")
        uid = str(raw_uid).strip() if raw_uid is not None else f"UNIT-{idx + 1}"
        if not _is_safe_id(uid):
            violations.append(f"Unit at index {idx}: invalid unit_id {raw_uid!r} (must match {SAFE_ID_RE.pattern} without '..').")
            continue
        files = unit.get("target_files")
        symbols = unit.get("target_symbols")
        if not isinstance(files, list) or not (1 <= len(files) <= max_files):
            violations.append(f"{uid}: target_files must contain 1 to {max_files} entries.")
            continue
        if not isinstance(symbols, list) or not (1 <= len(symbols) <= max_symbols):
            violations.append(f"{uid}: target_symbols must contain 1 to {max_symbols} entries.")
            continue
        file_set: set[str] = set()
        bad_file = False
        for f in files:
            norm, escapes = _norm_rel(str(f))
            if escapes or not norm:
                violations.append(f"{uid}: invalid or escaping target_files path {f!r}.")
                bad_file = True
                break
            if norm == ".worktrees" or norm.startswith(".worktrees/"):
                violations.append(f"{uid}: target_files path {f!r} must be repository-relative, not under '.worktrees/'.")
                bad_file = True
                break
            file_set.add(norm)
        if bad_file:
            continue
        sym_set = {str(s).strip() for s in symbols if str(s).strip()}
        if not sym_set:
            violations.append(f"{uid}: target_symbols cannot be empty strings.")
            continue
        deps_raw = unit.get("depends_on")
        deps: list[str] = []
        if deps_raw is not None:
            if not isinstance(deps_raw, list) or not all(isinstance(d, str) for d in deps_raw):
                violations.append(f"{uid}: depends_on must be an array of unit_id strings.")
                continue
            bad_dep = False
            for d in deps_raw:
                d_clean = d.strip()
                if not _is_safe_id(d_clean):
                    violations.append(f"{uid}: invalid depends_on unit_id {d!r}.")
                    bad_dep = True
                    break
                if d_clean == uid:
                    violations.append(f"{uid}: depends_on cannot reference itself.")
                    bad_dep = True
                    break
                if d_clean not in deps:
                    deps.append(d_clean)
            if bad_dep:
                continue
        locks = file_set | {f"sym:{s}" for s in sym_set}
        normalized.append({
            "unit_id": uid,
            "locks": locks,
            "target_files": sorted(file_set),
            "target_symbols": sorted(sym_set),
            "depends_on": deps,
        })

    # Validate unique unit_ids and dependency references
    by_id: dict[str, dict[str, Any]] = {}
    for entry in normalized:
        uid = entry["unit_id"]
        if uid in by_id:
            violations.append(f"Duplicate unit_id: {uid!r}.")
        else:
            by_id[uid] = entry
    for entry in normalized:
        for dep in entry["depends_on"]:
            if dep not in by_id:
                violations.append(f"{entry['unit_id']}: depends_on references unknown unit_id {dep!r}.")

    if violations:
        return _emit({"status": "INVALID_WORK_UNITS", "violations": violations}, 1)

    # Topological sort (Kahn's algorithm preserving input order) to honor depends_on edges and detect cycles
    in_degree: dict[str, int] = {e["unit_id"]: len(e["depends_on"]) for e in normalized}
    children: dict[str, list[str]] = {e["unit_id"]: [] for e in normalized}
    for entry in normalized:
        for dep in entry["depends_on"]:
            children[dep].append(entry["unit_id"])
    ready = [e["unit_id"] for e in normalized if in_degree[e["unit_id"]] == 0]
    topo_order: list[dict[str, Any]] = []
    while ready:
        uid = ready.pop(0)
        topo_order.append(by_id[uid])
        for child in children[uid]:
            in_degree[child] -= 1
            if in_degree[child] == 0:
                ready.append(child)
    if len(topo_order) != len(normalized):
        cyclic = sorted(uid for uid, deg in in_degree.items() if deg > 0)
        return _emit(
            {
                "status": "INVALID_WORK_UNITS",
                "violations": [f"Dependency cycle detected among units: {', '.join(cyclic)}."],
            },
            1,
        )

    # Stage assignment: honor min_stage from depends_on AND disjoint file/symbol locks within each stage
    stages: list[dict[str, Any]] = []
    unit_stage: dict[str, int] = {}
    for entry in topo_order:
        min_stage = max((unit_stage[d] + 1 for d in entry["depends_on"]), default=0)
        placed_idx: int | None = None
        for idx in range(min_stage, len(stages)):
            if stages[idx]["used_locks"].isdisjoint(entry["locks"]):
                stages[idx]["unit_ids"].append(entry["unit_id"])
                stages[idx]["used_locks"].update(entry["locks"])
                placed_idx = idx
                break
        if placed_idx is None:
            while len(stages) < min_stage:
                stages.append({"unit_ids": [], "used_locks": set()})
            stages.append({"unit_ids": [entry["unit_id"]], "used_locks": set(entry["locks"])})
            placed_idx = len(stages) - 1
        unit_stage[entry["unit_id"]] = placed_idx

    non_empty_stages = [s["unit_ids"] for s in stages if s["unit_ids"]]
    return _emit(
        {
            "status": "OK",
            "total_units": len(normalized),
            "stage_count": len(non_empty_stages),
            "stages": non_empty_stages,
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
        if (
            norm == ".agent_harness/allowed_files.json"
            or norm == ".agent_harness/units"
            or norm.startswith(".agent_harness/units/")
        ):
            violations.append(
                {
                    "path": norm,
                    "rule": "HARNESS_POLICY_PROTECTED",
                    "message": f"Modifying harness policy file '{norm}' is disallowed in Gate 1.",
                }
            )
            continue
        if norm == ".agent_harness" or norm.startswith(".agent_harness/"):
            if not args.allow_harness_files:
                violations.append(
                    {
                        "path": norm,
                        "rule": "HARNESS_FILE_PROTECTED",
                        "message": f"Modifying harness file '{norm}' requires --allow-harness-files.",
                    }
                )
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
        if Path(current_file).suffix.lower() in NON_CODE_SUPPRESSION_EXTS:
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
        if not _is_test_file(rel):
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
        payload = {"status": "SNAPSHOT_OK", "count": len(current), "checksums": current}
        if getattr(args, "out", None):
            out_path = Path(args.out)
            if not out_path.is_absolute():
                out_path = Path.cwd() / out_path
            _atomic_write_text(out_path, json.dumps(payload, indent=2) + "\n")
            payload["out_file"] = str(out_path)
        return _emit(payload, 0)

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


_GUARD_MODULE: Any = None


def _load_guard_module() -> Any:
    global _GUARD_MODULE
    if _GUARD_MODULE is not None:
        return _GUARD_MODULE
    guard_path = Path(__file__).resolve().parents[3] / "scripts" / "guard_tool.py"
    spec = importlib.util.spec_from_file_location("pilot_guard_tool", guard_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load safety guard module from {guard_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _GUARD_MODULE = mod
    return mod


def _check_cmd_for_tier3(cmd: str, repo_dir: Path) -> str | None:
    try:
        guard = _load_guard_module()
        ctx = guard._get_pilot_context(str(repo_dir))
        return guard._tier3_reason(cmd, ctx)
    except Exception as exc:
        return f"Tier 3 guard check failed (fail-closed): {exc}"


def _check_cmd_for_tier2_install(cmd: str) -> str | None:
    try:
        guard = _load_guard_module()
        return guard._tier2_package_install_reason(cmd)
    except Exception as exc:
        return f"Tier 2 package-install guard check failed (fail-closed): {exc}"


def _has_unquoted_shell_chaining_or_subshell(cmd: str) -> str | None:
    """Quote-aware scan rejecting unquoted chaining, redirection, and command substitution."""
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
                return "command substitution (`...` or $(...)) is disallowed"
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            continue
        if ch == "`" or (ch == "$" and i + 1 < n and cmd[i + 1] == "("):
            return "command substitution (`...` or $(...)) is disallowed"
        if ch in (";", "|", ">", "<", "\n", "\r"):
            return f"unquoted shell metacharacter '{ch}' is disallowed"
        if ch == "&" and i + 1 < n and cmd[i + 1] == "&":
            return "unquoted shell chaining ('&&') is disallowed"
        i += 1
    if quote is not None:
        return "unclosed quote in command"
    return None


def _check_cmd_red_flags(cmd: str) -> str | None:
    meta_err = _has_unquoted_shell_chaining_or_subshell(cmd)
    if meta_err is not None:
        return f"Command red flag rejected: {meta_err}."
    for label, pat in CMD_RED_FLAG_PATTERNS:
        if pat.search(cmd):
            return f"Command red flag rejected ({label}): unsafe pattern in command."
    return None


def _check_repro_script(script_path: Path) -> str | None:
    if not script_path.is_file():
        return f"Reproduction script not found: {script_path}"
    try:
        content = script_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"Failed to read reproduction script: {exc}"
    for label, pat in REPRO_SCRIPT_RED_FLAGS:
        m = pat.search(content)
        if m:
            return (
                f"Reproduction script red flag ({label}) in '{script_path.name}': "
                f"matched {m.group(0)!r}. Use Path.cwd()/process.cwd() and avoid network or sensitive-path access."
            )
    return None


def _extract_repro_script_from_cmd(cmd: str, repo_dir: Path) -> Path | None:
    patterns = (
        r'"([^"]*\.agent_harness[/\\]reproduce_[A-Za-z0-9._-]+\.[A-Za-z0-9]+)"',
        r"'([^']*\.agent_harness[/\\]reproduce_[A-Za-z0-9._-]+\.[A-Za-z0-9]+)'",
        r'([^\s"\']*\.agent_harness[/\\]reproduce_[A-Za-z0-9._-]+\.[A-Za-z0-9]+)',
    )
    raw: str | None = None
    for pat in patterns:
        m = re.search(pat, cmd)
        if m:
            raw = m.group(1)
            break
    if not raw:
        return None
    p = Path(raw)
    if p.is_absolute():
        return p if p.is_file() else None
    for base in (Path.cwd(), repo_dir):
        cand = (base / p).resolve()
        if cand.is_file():
            return cand
    return None


def _build_subprocess_env(pass_env: list[str] | None = None) -> dict[str, str]:
    allow = {k.upper() if os.name == "nt" else k for k in (pass_env or []) if k}
    cleaned: dict[str, str] = {}
    for k, v in os.environ.items():
        cmp_k = k.upper() if os.name == "nt" else k
        if cmp_k in allow or not SENSITIVE_ENV_RE.search(k):
            cleaned[k] = v
    return cleaned


def _execute_command_guarded_with_full_output(
    cmd: str,
    repo_dir: Path,
    timeout_sec: int,
    save_log: str | None = None,
    pass_env: list[str] | None = None,
) -> tuple[dict[str, Any], str]:
    start = time.monotonic()
    kwargs: dict[str, Any] = {
        "shell": True,
        "cwd": str(repo_dir),
        "env": _build_subprocess_env(pass_env),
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
            log_path = Path.cwd() / log_path
        _atomic_write_text(log_path, combined)

    if timed_out:
        return (
            {
                "status": "TEST_TIMEOUT_EXCEEDED",
                "exit_code": None,
                "duration_sec": duration,
                "timeout_sec": timeout_sec,
                "output_tail": combined[-MAX_LOG_TAIL_CHARS:],
            },
            combined,
        )

    rc = proc.returncode
    return (
        {
            "status": "PASSED" if rc == 0 else "FAILED",
            "exit_code": rc,
            "duration_sec": duration,
            "output_tail": combined[-MAX_LOG_TAIL_CHARS:],
        },
        combined,
    )


def _execute_command_guarded(
    cmd: str,
    repo_dir: Path,
    timeout_sec: int,
    save_log: str | None = None,
    pass_env: list[str] | None = None,
) -> dict[str, Any]:
    result, _ = _execute_command_guarded_with_full_output(cmd, repo_dir, timeout_sec, save_log, pass_env)
    return result


def cmd_run_test_cmd(args: argparse.Namespace) -> int:
    repo_dir = Path(args.repo_dir).resolve()
    if not repo_dir.is_dir():
        return _emit({"status": "ERROR", "message": f"repo-dir does not exist: {repo_dir}"}, 2)
    repeat = getattr(args, "repeat", 1)
    expect_fail = bool(getattr(args, "expect_fail", False))
    if repeat < 1:
        return _emit({"status": "ERROR", "message": "--repeat must be >= 1"}, 2)
    blocked = _check_cmd_for_tier3(args.cmd, repo_dir)
    if blocked is not None:
        return _emit({"status": "TIER3_COMMAND_BLOCKED", "message": blocked}, 2)
    blocked_t2 = _check_cmd_for_tier2_install(args.cmd)
    if blocked_t2 is not None:
        return _emit({"status": "TIER2_PACKAGE_INSTALL_BLOCKED", "message": blocked_t2}, 2)
    strict_cmd = bool(getattr(args, "strict_command", False)) or expect_fail
    if strict_cmd:
        rf_err = _check_cmd_red_flags(args.cmd)
        if rf_err is not None:
            return _emit({"status": "COMMAND_RED_FLAG_BLOCKED", "message": rf_err}, 2)
    repro_script_arg = getattr(args, "check_repro_script", None)
    repro_path = Path(repro_script_arg) if repro_script_arg else (_extract_repro_script_from_cmd(args.cmd, repo_dir) if strict_cmd else None)
    if repro_path is not None:
        script_err = _check_repro_script(repro_path)
        if script_err is not None:
            return _emit({"status": "REPRO_SCRIPT_RED_FLAG", "message": script_err}, 2)
    if repeat == 1 and not expect_fail:
        result = _execute_command_guarded(
            args.cmd, repo_dir, args.timeout, args.save_log, getattr(args, "pass_env", None)
        )
        if result["status"] == "TEST_TIMEOUT_EXCEEDED":
            return _emit(result, 2)
        return _emit(result, 0 if result["exit_code"] == 0 else 1)

    runs_attempted = 0
    runs_failed = 0
    runs_passed = 0
    exit_codes: list[int] = []
    last_result: dict[str, Any] = {}
    for _ in range(repeat):
        runs_attempted += 1
        res = _execute_command_guarded(
            args.cmd, repo_dir, args.timeout, args.save_log, getattr(args, "pass_env", None)
        )
        last_result = res
        if res["status"] == "TEST_TIMEOUT_EXCEEDED":
            return _emit(
                {
                    **res,
                    "runs_attempted": runs_attempted,
                    "runs_failed": runs_failed,
                    "runs_passed": runs_passed,
                    "exit_codes": exit_codes,
                },
                2,
            )
        rc = int(res["exit_code"])
        exit_codes.append(rc)
        if rc == 0:
            runs_passed += 1
        else:
            runs_failed += 1

    if expect_fail:
        confirmed = runs_failed == runs_attempted
        return _emit(
            {
                "status": "CONFIRMED_FAIL" if confirmed else "NON_DETERMINISTIC_OR_PASSED",
                "runs_attempted": runs_attempted,
                "runs_failed": runs_failed,
                "runs_passed": runs_passed,
                "exit_codes": exit_codes,
                "exit_code": last_result.get("exit_code"),
                "duration_sec": last_result.get("duration_sec"),
                "output_tail": last_result.get("output_tail", ""),
            },
            0 if confirmed else 1,
        )

    all_passed = runs_passed == runs_attempted
    return _emit(
        {
            "status": "PASSED" if all_passed else "FAILED",
            "runs_attempted": runs_attempted,
            "runs_failed": runs_failed,
            "runs_passed": runs_passed,
            "exit_codes": exit_codes,
            "exit_code": last_result.get("exit_code"),
            "duration_sec": last_result.get("duration_sec"),
            "output_tail": last_result.get("output_tail", ""),
        },
        0 if all_passed else 1,
    )


def _detect_framework(log_text: str) -> str:
    # Check structural failure-line signatures across all supported runners BEFORE loose
    # substring heuristics so a unittest/go/node log mentioning "pytest" is never misclassified.
    if re.search(r"^FAILED\s+\S+::\S+", log_text, re.MULTILINE):
        return "pytest"
    if re.search(r"^(?:FAIL|ERROR):\s+\S+\s+\(", log_text, re.MULTILINE):
        return "unittest"
    if re.search(r"^\s*Failed\s+\S+", log_text, re.MULTILINE) and (
        "dotnet" in log_text.lower()
        or re.search(r"(?:Failed!\s*-\s*Failed:\s*\d+|VSTest version|\.NETCoreApp|Microsoft \(R\) Test Execution)", log_text)
        or re.search(r"^\s*Failed\s+\S+\s+\[<?\d+(?:\.\d+)?\s*(?:ms|s)\]", log_text, re.MULTILINE)
    ):
        return "dotnet"
    if re.search(r"^test\s+\S+\s+\.\.\.\s+FAILED$", log_text, re.MULTILINE):
        return "cargo"
    if re.search(r"^---\s+FAIL:\s+\S+", log_text, re.MULTILINE):
        return "go"
    if re.search(r"^\s*✖\s+", log_text, re.MULTILINE) or re.search(r"^not ok \d+ - ", log_text, re.MULTILINE):
        return "node"
    if re.search(r"^\s*(?:FAIL|×|✕)\s+\S+", log_text, re.MULTILINE):
        return "jest"
    if "pytest" in log_text.lower():
        return "pytest"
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
    elif fw == "node":
        for m in re.finditer(r"^\s*✖\s+(.+?)(?:\s+\(\d+(?:\.\d+)?ms\))?\s*$", log_text, re.MULTILINE):
            label = m.group(1).strip()
            if label and not label.startswith("failing tests:"):
                failed.add(label)
        for m in re.finditer(r"^not ok \d+ - (.+?)\s*$", log_text, re.MULTILINE):
            failed.add(m.group(1).strip())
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
            r"^not ok \d+ - (.+?)\s*$",
        ):
            for m in re.finditer(pat, log_text, re.MULTILINE):
                failed.add(m.group(1).strip())
    return fw, sorted(failed)


def cmd_delta_test_gate(args: argparse.Namespace) -> int:
    repo_dir = Path(args.repo_dir).resolve()
    if not repo_dir.is_dir():
        return _emit({"status": "ERROR", "message": f"repo-dir does not exist: {repo_dir}"}, 2)
    if bool(args.cmd) == bool(args.current_test_log):
        return _emit({"status": "ERROR", "message": "Specify exactly one of --cmd or --current-test-log."}, 2)

    exit_code: int | None = None
    if args.cmd:
        blocked = _check_cmd_for_tier3(args.cmd, repo_dir)
        if blocked is not None:
            return _emit({"status": "TIER3_COMMAND_BLOCKED", "message": blocked}, 2)
        res, full_output = _execute_command_guarded_with_full_output(
            args.cmd, repo_dir, args.timeout, args.save_log, getattr(args, "pass_env", None)
        )
        if res["status"] == "TEST_TIMEOUT_EXCEEDED":
            return _emit(res, 2)
        exit_code = res["exit_code"]
        log_text = full_output
    else:
        log_path = Path(args.current_test_log)
        try:
            log_text = log_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return _emit({"status": "ERROR", "message": f"Failed to read test log: {exc}"}, 2)
        exit_code = args.exit_code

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
            out_path = Path.cwd() / out_path
        payload: dict[str, Any] = {
            "framework": fw,
            "exit_code": exit_code,
            "failed_tests": failures,
        }
        if args.cmd:
            payload["cmd"] = args.cmd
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


def _invert_canonical_diff(canonical: str) -> str:
    """Swap leading +/- signs in a canonicalized diff to detect immediate A->B->A reverts."""
    inverted: list[str] = []
    for line in canonical.splitlines():
        if line.startswith("+"):
            inverted.append("-" + line[1:])
        elif line.startswith("-"):
            inverted.append("+" + line[1:])
        else:
            inverted.append(line)
    return "\n".join(sorted(inverted))


def _ensure_state(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize a workflow state object to the canonical schema."""
    state = dict(raw)
    state["state_version"] = STATE_VERSION
    state["iterations_completed"] = int(state.get("iterations_completed", 0) or 0)
    state.setdefault("run_baseline_head", str(state.get("iteration_start_head") or state.get("active_git_head") or ""))
    state.setdefault("previous_iteration_head", "")
    state.setdefault("active_git_head", "")
    state.setdefault("iteration_start_head", str(state.get("active_git_head") or ""))
    state.setdefault("integration_branch", "workflow/candidate-fixes")
    state.setdefault("semantic_memory", {})
    ep = state.setdefault("episodic_memory", {})
    ep.setdefault("resolved_findings", [])
    ep.setdefault("unverified_tombstones", [])
    ep.setdefault("exhausted_implementation_findings", [])
    ep.setdefault("cumulative_patch_hashes", [])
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

    raw_hashes = (raw.get("episodic_memory") or {}).get("cumulative_patch_hashes") if isinstance(raw.get("episodic_memory"), dict) else None
    needs_hash_trim = isinstance(raw_hashes, list) and len(raw_hashes) > MAX_PATCH_HASHES_RETAINED
    if not force and not needs_hash_trim and original_size <= threshold_bytes:
        return {
            "status": "NO_COMPACTION_NEEDED",
            "original_bytes": original_size,
            "final_bytes": original_size,
            "state_version": STATE_VERSION,
        }

    state = _ensure_state(raw)
    ep = state["episodic_memory"]
    ws = state["working_state"]

    # Trim patch hashes to last 3 (supports 1-, 2-, and 3-cycle oscillation detection)
    hashes = list(ep.get("cumulative_patch_hashes") or [])
    if len(hashes) > MAX_PATCH_HASHES_RETAINED:
        pruned = hashes[:-MAX_PATCH_HASHES_RETAINED]
        ep["archived_patch_hashes_pruned"] = int(ep.get("archived_patch_hashes_pruned", 0)) + len(pruned)
        ep["cumulative_patch_hashes"] = hashes[-MAX_PATCH_HASHES_RETAINED:]

    # Strip verbose diffs/bodies from resolved findings while preserving semantic fingerprint keys
    compact_resolved: list[dict[str, Any]] = []
    for rf in ep.get("resolved_findings") or []:
        if isinstance(rf, dict):
            entry: dict[str, Any] = {
                "finding_id": rf.get("finding_id", ""),
                "commit_hash": rf.get("commit_hash", ""),
            }
            for k in ("canonical_key", "signature_hash", "ast_kind"):
                if rf.get(k) is not None:
                    entry[k] = rf[k]
            compact_resolved.append(entry)
    ep["resolved_findings"] = compact_resolved

    # Drop verbose scratch fields inside working_state while preserving convergence metrics
    metrics = dict(ws.get("convergence_metrics") or {})
    metrics["total_unverified_tombstones"] = len(ep["unverified_tombstones"])
    metrics["total_exhausted"] = len(ep["exhausted_implementation_findings"])
    metrics["total_resolved"] = len(ep["resolved_findings"]) + int(ep.get("archived_resolved_count", 0))
    ws["convergence_metrics"] = metrics
    for key in list(ws.keys()):
        if key not in {"active_phase", "convergence_metrics"}:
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
            except (OSError, ValueError) as exc:
                return _emit({"status": "ERROR", "message": f"Invalid history file: {exc}"}, 2)
            if args.compact:
                compaction_info = _compact_state_file(
                    hist_path, DEFAULT_COMPACT_THRESHOLD, DEFAULT_COMPACT_TARGET, False
                )

    recent = history[-MAX_PATCH_HASHES_RETAINED:]
    if not canonical:
        result: dict[str, Any] = {
            "current_hash": None,
            "recent_hashes": recent,
            "is_oscillating": False,
            "status": "NO_CHANGES",
        }
        if compaction_info is not None:
            result["compaction"] = compaction_info
        return _emit(result, 0)

    current_hash = _sha256_text(canonical)
    inverse_hash = _sha256_text(_invert_canonical_diff(canonical))
    repeat_osc = current_hash in recent
    revert_osc = inverse_hash in recent
    is_oscillating = repeat_osc or revert_osc
    oscillation_type = "REPEAT_CYCLE" if repeat_osc else ("REVERT_CYCLE" if revert_osc else None)
    result = {
        "current_hash": current_hash,
        "inverse_hash": inverse_hash,
        "recent_hashes": recent,
        "is_oscillating": is_oscillating,
        "oscillation_type": oscillation_type,
        "status": "STATUS_OSCILLATION_DETECTED" if is_oscillating else "OK",
    }
    if compaction_info is not None:
        result["compaction"] = compaction_info
    return _emit(result, 0)


def _tombstone_signature(file_path: str, symbol: str, category: str, ast_kind: str | None = None) -> tuple[str, str]:
    norm_file, _ = _norm_rel(file_path)
    norm_file, _ = _strip_worktree_prefix(norm_file)
    norm_symbol = symbol.strip()
    norm_cat = category.strip().lower()
    if ast_kind:
        kind = ast_kind.strip().lower()
        preimage = f"v2\x00{norm_file}\x00{norm_symbol}\x00{norm_cat}\x00{kind}"
        canonical_key = f"{norm_file}::{norm_symbol}::{norm_cat}#ast_kind={kind}"
    else:
        preimage = f"{norm_file}::{norm_symbol}::{norm_cat}"
        canonical_key = preimage
    return canonical_key, _sha256_text(preimage)


def cmd_tombstone_hash(args: argparse.Namespace) -> int:
    canonical_key, sig_hash = _tombstone_signature(args.file, args.symbol, args.category, args.ast_kind)
    return _emit(
        {
            "canonical_key": canonical_key,
            "signature_hash": sig_hash,
            "ast_kind": args.ast_kind.strip() if args.ast_kind else None,
        }
    )


def _disambiguate_finding_id(base_id: str, used: set[str]) -> str:
    idx = 1
    while True:
        suffix = f"-{idx}"
        prefix = base_id[: max(1, 64 - len(suffix))]
        cand = f"{prefix}{suffix}"
        if cand not in used and _is_safe_id(cand):
            return cand
        idx += 1


def _expand_report_paths(raw_reports: list[str]) -> tuple[list[str], list[dict[str, Any]]]:
    """Expand glob patterns cross-platform (Windows pwsh/cmd do not expand globs for python)."""
    expanded: list[str] = []
    seen: set[str] = set()
    errors: list[dict[str, Any]] = []
    for entry in raw_reports:
        if any(ch in entry for ch in ("*", "?", "[")):
            matches = sorted(glob.glob(entry))
            if not matches:
                errors.append({"file": entry, "errors": [f"Glob pattern matched 0 report files: {entry}"]})
                continue
            for m in matches:
                norm = str(Path(m))
                if norm not in seen:
                    seen.add(norm)
                    expanded.append(m)
        else:
            norm = str(Path(entry))
            if norm not in seen:
                seen.add(norm)
                expanded.append(entry)
    return expanded, errors


def cmd_merge_audits(args: argparse.Namespace) -> int:
    """Validate, deduplicate, and filter Stage 1 AuditorReport files against tombstones and known findings."""
    tombstone_hashes: set[str] = set()
    tombstone_keys: set[str] = set()
    known_hashes: set[str] = set()
    known_keys: set[str] = set()
    historical_ids: set[str] = set()

    if args.state_file:
        sp = Path(args.state_file)
        if not sp.is_file():
            return _emit({"status": "ERROR", "message": f"State file not found: {sp}"}, 2)
        try:
            state = _ensure_state(json.loads(sp.read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            return _emit({"status": "ERROR", "message": f"Failed to read state file: {exc}"}, 2)
        ep = state.get("episodic_memory") or {}
        for tomb in ep.get("unverified_tombstones") or []:
            if isinstance(tomb, dict):
                sh = str(tomb.get("signature_hash") or "").strip().lower()
                ck = str(tomb.get("canonical_key") or "").strip()
                if sh:
                    tombstone_hashes.add(sh)
                if ck:
                    tombstone_keys.add(ck)
        for rf in ep.get("resolved_findings") or []:
            if isinstance(rf, dict):
                if rf.get("finding_id"):
                    historical_ids.add(str(rf["finding_id"]).strip())
                sh = str(rf.get("signature_hash") or "").strip().lower()
                ck = str(rf.get("canonical_key") or "").strip()
                if sh:
                    known_hashes.add(sh)
                if ck:
                    known_keys.add(ck)
            elif isinstance(rf, str) and rf.strip():
                historical_ids.add(rf.strip())
        for exh in ep.get("exhausted_implementation_findings") or []:
            if isinstance(exh, dict):
                if exh.get("finding_id"):
                    historical_ids.add(str(exh["finding_id"]).strip())
                sh = str(exh.get("signature_hash") or "").strip().lower()
                ck = str(exh.get("canonical_key") or "").strip()
                if sh:
                    known_hashes.add(sh)
                if ck:
                    known_keys.add(ck)
            elif isinstance(exh, str) and exh.strip():
                historical_ids.add(exh.strip())

    report_paths, invalid_reports = _expand_report_paths(args.reports)
    sev_rank = {"high": 3, "medium": 2, "low": 1}
    merged: dict[tuple[str, str, str], dict[str, Any]] = {}
    dropped_tombstones = 0
    dropped_duplicates = 0
    dropped_known = 0

    for rep_path in report_paths:
        rc, vr = _call_gate_json(
            cmd_validate_report,
            argparse.Namespace(kind="auditor", file=rep_path, record_receipt_dir=None),
        )
        if rc != 0:
            invalid_reports.append({"file": rep_path, "errors": vr.get("errors", [])})
            continue
        data = json.loads(Path(rep_path).read_text(encoding="utf-8"))
        for finding in data.get("findings") or []:
            norm_fp, _ = _norm_rel(str(finding["file_path"]))
            fp, _ = _strip_worktree_prefix(norm_fp)
            sym = str(finding["symbol_name"])
            cat = str(finding["category"])
            ast_kind = finding.get("ast_kind")
            base_key, base_hash = _tombstone_signature(fp, sym, cat, None)
            kind_key, kind_hash = _tombstone_signature(fp, sym, cat, ast_kind) if ast_kind else (base_key, base_hash)
            if (
                base_hash in known_hashes
                or kind_hash in known_hashes
                or base_key in known_keys
                or kind_key in known_keys
            ):
                dropped_known += 1
                continue
            if (
                base_hash in tombstone_hashes
                or kind_hash in tombstone_hashes
                or base_key in tombstone_keys
                or kind_key in tombstone_keys
            ):
                dropped_tombstones += 1
                continue
            dedupe_key = (fp, sym.strip(), cat.strip().lower())
            normalized_finding = dict(finding)
            normalized_finding["file_path"] = fp
            if dedupe_key in merged:
                dropped_duplicates += 1
                if sev_rank.get(finding["severity"], 0) > sev_rank.get(merged[dedupe_key]["severity"], 0):
                    merged[dedupe_key] = normalized_finding
            else:
                merged[dedupe_key] = normalized_finding

    if invalid_reports:
        return _emit({"status": "INVALID_REPORT", "invalid_reports": invalid_reports}, 1)

    candidates = sorted(
        merged.values(),
        key=lambda f: (-sev_rank.get(f["severity"], 0), f["file_path"], f["symbol_name"], f["finding_id"]),
    )

    # Guarantee globally unique finding_ids across parallel auditors and prior iterations
    id_counts: dict[str, int] = {}
    for cand in candidates:
        fid = str(cand["finding_id"]).strip()
        id_counts[fid] = id_counts.get(fid, 0) + 1
    used_ids = set(historical_ids)
    for cand in candidates:
        fid = str(cand["finding_id"]).strip()
        if id_counts.get(fid, 0) > 1 or fid in used_ids:
            new_id = _disambiguate_finding_id(fid, used_ids)
            cand["finding_id"] = new_id
            used_ids.add(new_id)
        else:
            cand["finding_id"] = fid
            used_ids.add(fid)

    return _emit(
        {
            "status": "OK",
            "candidate_count": len(candidates),
            "candidates": candidates,
            "dropped_tombstones": dropped_tombstones,
            "dropped_duplicates": dropped_duplicates,
            "dropped_known": dropped_known,
        },
        0,
    )


def cmd_check_verify_worktree(args: argparse.Namespace) -> int:
    """Verify Stage 2 worktree left tracked files unmodified while ignoring harmless test caches."""
    worktree = Path(args.worktree).resolve()
    if not worktree.is_dir():
        return _emit({"status": "ERROR", "message": f"worktree does not exist: {worktree}"}, 2)
    proc = subprocess.run(
        ["git", "-C", str(worktree), "-c", "core.quotepath=false", "status", "--porcelain", "--untracked-files=all"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        return _emit({"status": "ERROR", "message": proc.stderr.strip() or "git status failed"}, 2)

    dirty_entries: list[str] = []
    ignored_caches: list[str] = []
    for ln in proc.stdout.splitlines():
        if not ln.strip():
            continue
        status_code = ln[:2]
        rel = ln[3:].strip().strip('"').replace("\\", "/").rstrip("/")
        if status_code == "??" and rel and _is_excluded_untracked(rel):
            ignored_caches.append(rel)
            continue
        dirty_entries.append(ln)

    passed = len(dirty_entries) == 0
    return _emit(
        {
            "status": "CLEAN" if passed else "VERIFY_WORKTREE_DIRTY",
            "passed": passed,
            "dirty_entries": dirty_entries,
            "ignored_cache_entries": ignored_caches,
        },
        0 if passed else 1,
    )


def cmd_confirm_finding(args: argparse.Namespace) -> int:
    """Stage 2 Step 4 runner: validate VerifierReport, verify clean worktree, promote harness_file, rewrite f2p_cmd, and confirm K-run failure."""
    worktree = Path(args.worktree).resolve()
    harness_dir = Path(args.harness_dir).resolve()
    if not worktree.is_dir():
        return _emit({"status": "ERROR", "message": f"worktree does not exist: {worktree}"}, 2)
    if not harness_dir.is_dir():
        return _emit({"status": "ERROR", "message": f"harness-dir does not exist: {harness_dir}"}, 2)

    try:
        raw_text = sys.stdin.read() if args.report_file == "-" else Path(args.report_file).read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except (OSError, ValueError) as exc:
        return _emit({"status": "INVALID_REPORT", "kind": "verifier", "errors": [f"Failed to parse JSON: {exc}"]}, 1)

    fd, tmp_rep = tempfile.mkstemp(prefix=".pilot_verify_rep_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(raw_text)
        rc, vr = _call_gate_json(
            cmd_validate_report,
            argparse.Namespace(kind="verifier", file=tmp_rep, record_receipt_dir=None),
        )
    finally:
        try:
            os.unlink(tmp_rep)
        except OSError:
            pass
    if rc != 0:
        return _emit({"status": "FAILED", "failed_gate": "validate-report", "details": vr}, rc)

    if data.get("status") != "CONFIRMED":
        return _emit(
            {
                "status": "ERROR",
                "message": f"confirm-finding expects a CONFIRMED VerifierReport (got {data.get('status')!r}).",
            },
            2,
        )

    rc, cvw = _call_gate_json(
        cmd_check_verify_worktree,
        argparse.Namespace(worktree=str(worktree)),
    )
    if rc != 0:
        return _emit({"status": "FAILED", "failed_gate": "check-verify-worktree", "details": cvw}, rc)

    repro_cmd = str(data["reproduction_command"]).strip()
    harness_file = data.get("harness_file")
    src_script: Path | None = None
    dst_script: Path | None = None
    if isinstance(harness_file, str) and harness_file.strip():
        norm_hf, escapes_hf = _norm_rel(harness_file)
        if escapes_hf or not norm_hf:
            return _emit({"status": "ERROR", "message": f"Invalid harness_file path: {harness_file!r}"}, 2)
        src_script = (worktree / norm_hf).resolve()
        try:
            src_script.relative_to(worktree)
        except ValueError:
            return _emit({"status": "ERROR", "message": f"harness_file escapes worktree: {harness_file!r}"}, 2)
        if not src_script.is_file():
            return _emit({"status": "ERROR", "message": f"harness_file not found in worktree: {src_script}"}, 2)
        script_err = _check_repro_script(src_script)
        if script_err is not None:
            return _emit({"status": "FAILED", "failed_gate": "repro-script-red-flag", "message": script_err}, 2)

        hf_alt = re.escape(norm_hf).replace(r"/", r"[/\\]")
        pat = re.compile(rf"""(?P<q>["']?)(?:\.[/\\])?{hf_alt}(?P=q)""")
        if not pat.search(repro_cmd):
            return _emit(
                {
                    "status": "ERROR",
                    "message": f"reproduction_command does not reference harness_file '{norm_hf}'.",
                },
                2,
            )

        dst_script = (harness_dir / Path(norm_hf).name).resolve()
        f2p_cmd = pat.sub(lambda _m: f'"{dst_script}"', repro_cmd, count=1)
    else:
        f2p_cmd = repro_cmd

    preflight_err: tuple[str, str] | None = None
    blocked_t3 = _check_cmd_for_tier3(f2p_cmd, worktree)
    if blocked_t3 is not None:
        preflight_err = ("TIER3_COMMAND_BLOCKED", blocked_t3)
    else:
        blocked_t2 = _check_cmd_for_tier2_install(f2p_cmd)
        if blocked_t2 is not None:
            preflight_err = ("TIER2_PACKAGE_INSTALL_BLOCKED", blocked_t2)
        else:
            rf_err = _check_cmd_red_flags(f2p_cmd)
            if rf_err is not None:
                preflight_err = ("COMMAND_RED_FLAG_BLOCKED", rf_err)
    if preflight_err is not None:
        status_code, msg = preflight_err
        return _emit(
            {
                "status": "FAILED",
                "failed_gate": "run-test-cmd",
                "finding_id": data["finding_id"],
                "f2p_cmd": f2p_cmd,
                "details": {"status": status_code, "message": msg},
            },
            2,
        )

    prev_dst_bytes: bytes | None = None
    if dst_script is not None and src_script is not None:
        prev_dst_bytes = dst_script.read_bytes() if dst_script.is_file() else None
        src_bytes = src_script.read_bytes()
        _atomic_write_bytes(dst_script, src_bytes)

    rc, rt = _call_gate_json(
        cmd_run_test_cmd,
        argparse.Namespace(
            cmd=f2p_cmd,
            repo_dir=str(worktree),
            timeout=args.timeout,
            save_log=None,
            pass_env=getattr(args, "pass_env", None),
            repeat=args.repeat,
            expect_fail=True,
            strict_command=True,
            check_repro_script=str(dst_script) if dst_script is not None else None,
        ),
    )
    if rc != 0:
        if dst_script is not None:
            if prev_dst_bytes is None:
                try:
                    dst_script.unlink(missing_ok=True)
                except OSError:
                    pass
            else:
                _atomic_write_bytes(dst_script, prev_dst_bytes)
        return _emit(
            {
                "status": "FAILED",
                "failed_gate": "run-test-cmd",
                "finding_id": data["finding_id"],
                "f2p_cmd": f2p_cmd,
                "details": rt,
            },
            rc,
        )

    if src_script is not None and src_script != dst_script:
        src_script.unlink()

    return _emit(
        {
            "status": "CONFIRMED",
            "finding_id": data["finding_id"],
            "f2p_cmd": f2p_cmd,
            "harness_file": str(dst_script) if dst_script is not None else None,
            "runs_attempted": rt.get("runs_attempted"),
            "runs_failed": rt.get("runs_failed"),
            "output_tail": rt.get("output_tail", ""),
        },
        0,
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


def cmd_harness_integrity(args: argparse.Namespace) -> int:
    harness_dir = Path(args.harness_dir).resolve()
    if not harness_dir.is_dir():
        return _emit({"status": "ERROR", "message": f"harness-dir does not exist: {harness_dir}"}, 2)
    files: dict[str, str] = {}
    for entry in sorted(harness_dir.iterdir()):
        if entry.is_file() and (
            entry.name.startswith("reproduce_")
            or entry.name in {"test_baseline_checksums.json", "baseline_failures.json"}
        ):
            files[entry.name] = _sha256_bytes(entry.read_bytes())
    units_dir = harness_dir / "units"
    if args.unit_id:
        uid = args.unit_id.strip()
        if not _is_safe_id(uid):
            return _emit({"status": "ERROR", "message": f"Invalid --unit-id: {args.unit_id!r}"}, 2)
        allow_file = units_dir / uid / "allowed_files.json"
        if allow_file.is_file():
            rel = allow_file.relative_to(harness_dir).as_posix()
            files[rel] = _sha256_bytes(allow_file.read_bytes())
        crit_file = harness_dir / f"{uid}_criteria.txt"
        if crit_file.is_file():
            files[crit_file.name] = _sha256_bytes(crit_file.read_bytes())
    elif units_dir.is_dir():
        for allow_file in sorted(units_dir.glob("*/allowed_files.json")):
            if allow_file.is_file():
                rel = allow_file.relative_to(harness_dir).as_posix()
                files[rel] = _sha256_bytes(allow_file.read_bytes())
    files = dict(sorted(files.items()))
    digest = _sha256_text("\n".join(f"{k}:{v}" for k, v in files.items()))
    if not args.expected_digest:
        return _emit({"status": "SNAPSHOT_OK", "count": len(files), "digest": digest, "files": files}, 0)
    passed = digest == args.expected_digest.strip()
    if passed:
        return _emit({"status": "PASSED", "passed": True, "count": len(files), "digest": digest}, 0)
    return _emit(
        {
            "status": "HARNESS_INTEGRITY_TAMPERED",
            "passed": False,
            "expected_digest": args.expected_digest.strip(),
            "actual_digest": digest,
            "files": files,
        },
        2,
    )


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _validate_keys(obj: dict[str, Any], required: set[str], optional: set[str], prefix: str, errors: list[str]) -> None:
    missing = sorted(required - set(obj.keys()))
    extra = sorted(set(obj.keys()) - required - optional)
    if missing:
        errors.append(f"{prefix}: missing required keys: {', '.join(missing)}")
    if extra:
        errors.append(f"{prefix}: unexpected keys: {', '.join(extra)}")


def cmd_validate_report(args: argparse.Namespace) -> int:
    try:
        raw_text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except (OSError, ValueError) as exc:
        return _emit({"status": "INVALID_REPORT", "kind": args.kind, "errors": [f"Failed to parse JSON: {exc}"]}, 1)
    if not isinstance(data, dict):
        return _emit({"status": "INVALID_REPORT", "kind": args.kind, "errors": ["Root payload must be a JSON object."]}, 1)

    errors: list[str] = []
    kind = args.kind
    if kind == "auditor":
        _validate_keys(data, {"lens", "scope", "findings"}, set(), "AuditorReport", errors)
        for k in ("lens", "scope"):
            if k in data and (not isinstance(data[k], str) or not data[k].strip()):
                errors.append(f"AuditorReport.{k} must be a non-empty string.")
        findings = data.get("findings")
        if not isinstance(findings, list):
            errors.append("AuditorReport.findings must be an array.")
        else:
            for idx, f in enumerate(findings):
                p = f"findings[{idx}]"
                if not isinstance(f, dict):
                    errors.append(f"{p} must be an object.")
                    continue
                _validate_keys(
                    f,
                    {"finding_id", "category", "severity", "file_path", "symbol_name", "summary", "evidence"},
                    {"ast_kind"},
                    p,
                    errors,
                )
                for k in ("finding_id", "file_path", "symbol_name", "summary", "evidence"):
                    if k in f and (not isinstance(f[k], str) or not f[k].strip()):
                        errors.append(f"{p}.{k} must be a non-empty string.")
                if isinstance(f.get("finding_id"), str) and f["finding_id"].strip() and not _is_safe_id(f["finding_id"]):
                    errors.append(f"{p}.finding_id must be a safe identifier matching {SAFE_ID_RE.pattern} without '..'.")
                if isinstance(f.get("file_path"), str) and f["file_path"].strip():
                    norm_fp, escapes_fp = _norm_rel(f["file_path"])
                    _, invalid_wt = _strip_worktree_prefix(norm_fp)
                    if escapes_fp or not norm_fp:
                        errors.append(f"{p}.file_path must be a safe repository-relative path without traversal.")
                    elif invalid_wt:
                        errors.append(f"{p}.file_path cannot be a bare '.worktrees' directory path without a file subpath.")
                if f.get("category") not in {"bug", "edge_case", "performance", "concurrency", "security"}:
                    errors.append(f"{p}.category invalid: {f.get('category')!r}")
                if f.get("severity") not in {"high", "medium", "low"}:
                    errors.append(f"{p}.severity invalid: {f.get('severity')!r}")
                if "ast_kind" in f and f["ast_kind"] is not None and not isinstance(f["ast_kind"], str):
                    errors.append(f"{p}.ast_kind must be string or null.")

    elif kind == "verifier":
        _validate_keys(
            data,
            {"finding_id", "status", "runs_attempted", "runs_failed_unpatched", "reproduction_command", "harness_file", "evidence", "blocker_reason"},
            set(),
            "VerifierReport",
            errors,
        )
        for k in ("finding_id", "evidence"):
            if k in data and (not isinstance(data[k], str) or not data[k].strip()):
                errors.append(f"VerifierReport.{k} must be a non-empty string.")
        if isinstance(data.get("finding_id"), str) and data["finding_id"].strip() and not _is_safe_id(data["finding_id"]):
            errors.append(f"VerifierReport.finding_id must be a safe identifier matching {SAFE_ID_RE.pattern} without '..'.")
        status = data.get("status")
        if status not in {"CONFIRMED", "UNVERIFIED", "BLOCKED"}:
            errors.append(f"VerifierReport.status invalid: {status!r}")
        ra = data.get("runs_attempted")
        rf = data.get("runs_failed_unpatched")
        if not _is_strict_int(ra) or ra < 0:
            errors.append("VerifierReport.runs_attempted must be an integer >= 0.")
        if not _is_strict_int(rf) or rf < 0:
            errors.append("VerifierReport.runs_failed_unpatched must be an integer >= 0.")
        if _is_strict_int(ra) and _is_strict_int(rf) and rf > ra:
            errors.append("VerifierReport.runs_failed_unpatched cannot exceed runs_attempted.")
        for k in ("reproduction_command", "harness_file", "blocker_reason"):
            if k in data and data[k] is not None and not isinstance(data[k], str):
                errors.append(f"VerifierReport.{k} must be string or null.")
        hf = data.get("harness_file")
        if isinstance(hf, str) and hf.strip():
            norm_hf, escapes_hf = _norm_rel(hf)
            if escapes_hf or not HARNESS_REPRO_RE.fullmatch(norm_hf):
                errors.append(
                    "VerifierReport.harness_file must match '.agent_harness/reproduce_<id>.<ext>' without path traversal."
                )
        if status == "CONFIRMED":
            if not _is_strict_int(ra) or ra < 3:
                errors.append("CONFIRMED requires runs_attempted >= 3.")
            if _is_strict_int(ra) and _is_strict_int(rf) and rf != ra:
                errors.append("CONFIRMED requires runs_failed_unpatched == runs_attempted.")
            rc = data.get("reproduction_command")
            if not isinstance(rc, str) or not rc.strip():
                errors.append("CONFIRMED requires a non-empty reproduction_command.")
        elif status == "BLOCKED":
            br = data.get("blocker_reason")
            if not isinstance(br, str) or not br.strip():
                errors.append("BLOCKED requires a non-empty blocker_reason.")

    elif kind == "implementer":
        _validate_keys(
            data,
            {"unit_id", "finding_id", "status", "modified_files", "f2p_command", "f2p_exit_code", "summary", "counter_proof"},
            set(),
            "ImplementerReport",
            errors,
        )
        for k in ("unit_id", "finding_id", "f2p_command", "summary"):
            if k in data and (not isinstance(data[k], str) or not data[k].strip()):
                errors.append(f"ImplementerReport.{k} must be a non-empty string.")
        for id_key in ("unit_id", "finding_id"):
            if isinstance(data.get(id_key), str) and data[id_key].strip() and not _is_safe_id(data[id_key]):
                errors.append(f"ImplementerReport.{id_key} must be a safe identifier matching {SAFE_ID_RE.pattern} without '..'.")
        if data.get("status") not in {"PATCHED", "FAILED_CEILING_REACHED", "BLOCKED"}:
            errors.append(f"ImplementerReport.status invalid: {data.get('status')!r}")
        mf = data.get("modified_files")
        if not isinstance(mf, list) or not all(isinstance(x, str) for x in mf):
            errors.append("ImplementerReport.modified_files must be an array of strings.")
        else:
            for idx, mpath in enumerate(mf):
                norm_m, escapes_m = _norm_rel(mpath)
                if escapes_m or not norm_m:
                    errors.append(f"ImplementerReport.modified_files[{idx}] must be a safe repository-relative path.")
        f2p_rc = data.get("f2p_exit_code")
        if f2p_rc is not None and not _is_strict_int(f2p_rc):
            errors.append("ImplementerReport.f2p_exit_code must be integer or null.")
        cp = data.get("counter_proof")
        if cp is not None and not isinstance(cp, str):
            errors.append("ImplementerReport.counter_proof must be string or null.")
        if data.get("status") == "PATCHED":
            if f2p_rc != 0:
                errors.append("PATCHED requires f2p_exit_code == 0.")
            has_mods = isinstance(mf, list) and len(mf) > 0
            has_cp = isinstance(cp, str) and bool(cp.strip())
            if not has_mods and not has_cp:
                errors.append("PATCHED requires non-empty modified_files or counter_proof.")

    elif kind == "reviewer":
        _validate_keys(data, {"unit_id", "verdict", "findings", "summary"}, set(), "ReviewerReport", errors)
        for k in ("unit_id", "summary"):
            if k in data and (not isinstance(data[k], str) or not data[k].strip()):
                errors.append(f"ReviewerReport.{k} must be a non-empty string.")
        if isinstance(data.get("unit_id"), str) and data["unit_id"].strip() and not _is_safe_id(data["unit_id"]):
            errors.append(f"ReviewerReport.unit_id must be a safe identifier matching {SAFE_ID_RE.pattern} without '..'.")
        verdict = data.get("verdict")
        if verdict not in {"APPROVED", "CHANGES_REQUESTED"}:
            errors.append(f"ReviewerReport.verdict invalid: {verdict!r}")
        findings = data.get("findings")
        if not isinstance(findings, list):
            errors.append("ReviewerReport.findings must be an array.")
        else:
            if verdict == "CHANGES_REQUESTED" and len(findings) < 1:
                errors.append("CHANGES_REQUESTED requires at least 1 finding.")
            if verdict == "APPROVED" and len(findings) > 0:
                errors.append("APPROVED requires empty findings array.")
            for idx, f in enumerate(findings):
                p = f"findings[{idx}]"
                if not isinstance(f, dict):
                    errors.append(f"{p} must be an object.")
                    continue
                _validate_keys(
                    f,
                    {"category", "file_path", "line_hint", "issue", "reproduction_hypothesis"},
                    set(),
                    p,
                    errors,
                )
                if f.get("category") not in {"correctness", "safety_boundary", "contract_drift", "verification"}:
                    errors.append(f"{p}.category invalid: {f.get('category')!r}")
                for k in ("file_path", "line_hint", "issue", "reproduction_hypothesis"):
                    if k in f and (not isinstance(f[k], str) or not f[k].strip()):
                        errors.append(f"{p}.{k} must be a non-empty string.")
                if isinstance(f.get("file_path"), str) and f["file_path"].strip():
                    norm_fp, escapes_fp = _norm_rel(f["file_path"])
                    if escapes_fp or not norm_fp:
                        errors.append(f"{p}.file_path must be a safe repository-relative path without traversal.")

    if errors:
        return _emit({"status": "INVALID_REPORT", "kind": kind, "errors": errors}, 1)

    receipt_dir = getattr(args, "record_receipt_dir", None)
    if kind == "reviewer" and receipt_dir:
        uid = str(data["unit_id"]).strip()
        rpath = Path(receipt_dir) / "units" / uid / "verify_receipt.json"
        if not rpath.is_file():
            return _emit(
                {
                    "status": "ERROR",
                    "kind": kind,
                    "message": f"Missing verification receipt at '{rpath}'. Run verify-unit before recording review approval.",
                },
                2,
            )
        try:
            rec = json.loads(rpath.read_text(encoding="utf-8"))
            if not isinstance(rec, dict):
                raise ValueError("verify_receipt.json must contain a JSON object")
            rec["reviewer_approved"] = data.get("verdict") == "APPROVED"
            _atomic_write_text(rpath, json.dumps(rec, indent=2) + "\n")
        except (OSError, ValueError) as exc:
            return _emit(
                {
                    "status": "ERROR",
                    "kind": kind,
                    "message": f"Failed to update verification receipt '{rpath}': {exc}",
                },
                2,
            )
        return _emit(
            {
                "status": "VALID",
                "kind": kind,
                "receipt_updated": True,
                "diff_sha256": rec.get("diff_sha256"),
            },
            0,
        )
    return _emit({"status": "VALID", "kind": kind}, 0)


def cmd_update_state(args: argparse.Namespace) -> int:
    state_path = Path(args.state_file)
    if not state_path.is_file():
        return _emit({"status": "ERROR", "message": f"State file not found: {state_path}"}, 2)
    try:
        raw = json.loads(state_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("Workflow state must be a JSON object")
    except (OSError, ValueError) as exc:
        return _emit({"status": "ERROR", "message": f"Failed to read state file: {exc}"}, 2)

    state = _ensure_state(raw)
    sm = state["semantic_memory"]
    ep = state["episodic_memory"]
    ws = state["working_state"]

    if args.phase:
        ws["active_phase"] = args.phase
    if args.scope_mode:
        sm["scope_mode"] = args.scope_mode
    if args.target_scope:
        sm["target_scope"] = args.target_scope
    if args.default_branch:
        state["default_branch"] = args.default_branch
    if args.active_git_head:
        state["active_git_head"] = args.active_git_head
    if args.previous_iteration_head is not None:
        state["previous_iteration_head"] = args.previous_iteration_head
    elif args.increment_iteration and args.iteration_start_head:
        prev = state.get("iteration_start_head") or state.get("run_baseline_head") or ""
        if prev:
            state["previous_iteration_head"] = prev
    if args.iteration_start_head:
        state["iteration_start_head"] = args.iteration_start_head
    if args.increment_iteration:
        state["iterations_completed"] = int(state.get("iterations_completed", 0)) + 1

    for h in args.add_patch_hash or []:
        if h:
            ep["cumulative_patch_hashes"].append(h)
    if len(ep["cumulative_patch_hashes"]) > MAX_PATCH_HASHES_RETAINED:
        pruned = len(ep["cumulative_patch_hashes"]) - MAX_PATCH_HASHES_RETAINED
        ep["archived_patch_hashes_pruned"] = int(ep.get("archived_patch_hashes_pruned", 0)) + pruned
        ep["cumulative_patch_hashes"] = ep["cumulative_patch_hashes"][-MAX_PATCH_HASHES_RETAINED:]

    def _resolved_exists(fid: str, sha: str, sig: str) -> bool:
        for existing in ep["resolved_findings"]:
            if isinstance(existing, dict):
                if sig and str(existing.get("signature_hash") or "").lower() == sig.lower():
                    return True
                if existing.get("finding_id") == fid and existing.get("commit_hash") == sha:
                    return True
        return False

    for item in args.add_resolved or []:
        if ":" in item:
            fid, sha = item.split(":", 1)
        else:
            fid, sha = item, ""
        fid_s, sha_s = fid.strip(), sha.strip()
        if fid_s and not _resolved_exists(fid_s, sha_s, ""):
            ep["resolved_findings"].append({"finding_id": fid_s, "commit_hash": sha_s})

    for raw_res in getattr(args, "add_resolved_json", None) or []:
        try:
            obj = _load_json_arg(raw_res)
        except (OSError, ValueError) as exc:
            return _emit({"status": "ERROR", "message": f"Invalid --add-resolved-json: {exc}"}, 2)
        if not isinstance(obj, dict) or not isinstance(obj.get("finding_id"), str) or not obj["finding_id"].strip():
            return _emit(
                {"status": "ERROR", "message": "--add-resolved-json must be a JSON object with non-empty 'finding_id'."},
                2,
            )
        fid_s = obj["finding_id"].strip()
        sha_s = str(obj.get("commit_hash") or "").strip()
        sig_s = str(obj.get("signature_hash") or "").strip()
        entry: dict[str, Any] = {"finding_id": fid_s, "commit_hash": sha_s}
        for k in ("canonical_key", "signature_hash", "ast_kind"):
            if obj.get(k) is not None:
                entry[k] = obj[k]
        if not _resolved_exists(fid_s, sha_s, sig_s):
            ep["resolved_findings"].append(entry)

    for raw_tomb in args.add_tombstone_json or []:
        try:
            tomb = _load_json_arg(raw_tomb)
        except (OSError, ValueError) as exc:
            return _emit({"status": "ERROR", "message": f"Invalid --add-tombstone-json: {exc}"}, 2)
        if (
            not isinstance(tomb, dict)
            or not isinstance(tomb.get("canonical_key"), str)
            or not tomb["canonical_key"].strip()
            or not isinstance(tomb.get("signature_hash"), str)
            or not tomb["signature_hash"].strip()
        ):
            return _emit(
                {
                    "status": "ERROR",
                    "message": "--add-tombstone-json must be a JSON object with non-empty 'canonical_key' and 'signature_hash' (from tombstone-hash).",
                },
                2,
            )
        ep["unverified_tombstones"].append(tomb)

    def _exhausted_exists(fid: str, sig: str) -> bool:
        for existing in ep["exhausted_implementation_findings"]:
            if isinstance(existing, dict):
                if sig and str(existing.get("signature_hash") or "").lower() == sig.lower():
                    return True
                if fid and existing.get("finding_id") == fid:
                    return True
            elif isinstance(existing, str) and fid and existing == fid:
                return True
        return False

    for exh in args.add_exhausted or []:
        exh_s = exh.strip()
        if exh_s and not _exhausted_exists(exh_s, ""):
            ep["exhausted_implementation_findings"].append(exh_s)

    for raw_exh in getattr(args, "add_exhausted_json", None) or []:
        try:
            obj = _load_json_arg(raw_exh)
        except (OSError, ValueError) as exc:
            return _emit({"status": "ERROR", "message": f"Invalid --add-exhausted-json: {exc}"}, 2)
        if (
            not isinstance(obj, dict)
            or not isinstance(obj.get("canonical_key"), str)
            or not obj["canonical_key"].strip()
            or not isinstance(obj.get("signature_hash"), str)
            or not obj["signature_hash"].strip()
        ):
            return _emit(
                {
                    "status": "ERROR",
                    "message": "--add-exhausted-json must be a JSON object with non-empty 'canonical_key' and 'signature_hash' (plus optional 'finding_id').",
                },
                2,
            )
        fid_s = str(obj.get("finding_id") or "").strip()
        sig_s = obj["signature_hash"].strip()
        if not _exhausted_exists(fid_s, sig_s):
            ep["exhausted_implementation_findings"].append(obj)

    metrics = dict(ws.get("convergence_metrics") or {})
    metrics["total_resolved"] = len(ep["resolved_findings"]) + int(ep.get("archived_resolved_count", 0))
    metrics["total_unverified_tombstones"] = len(ep["unverified_tombstones"])
    metrics["total_exhausted"] = len(ep["exhausted_implementation_findings"])
    if args.oscillation_detected:
        metrics["oscillation_detected"] = True
    elif "oscillation_detected" not in metrics:
        metrics["oscillation_detected"] = False
    ws["convergence_metrics"] = metrics

    serialized = json.dumps(state, indent=2) + "\n"
    _atomic_write_text(state_path, serialized)
    compaction = None
    if len(serialized.encode("utf-8")) > DEFAULT_COMPACT_THRESHOLD:
        compaction = _compact_state_file(state_path, DEFAULT_COMPACT_THRESHOLD, DEFAULT_COMPACT_TARGET, False)

    out: dict[str, Any] = {
        "status": "UPDATED",
        "state_file": str(state_path),
        "iterations_completed": state["iterations_completed"],
        "next_iteration": state["iterations_completed"] + 1,
        "active_phase": ws["active_phase"],
        "convergence_metrics": metrics,
    }
    if compaction is not None:
        out["compaction"] = compaction
    return _emit(out, 0)


def _escape_cdata(text: str) -> tuple[str, int]:
    count = text.count("]]>")
    return text.replace("]]>", "]]]]><![CDATA[>"), count


def _tail_cap(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    omitted = len(text) - max_chars
    return f"[... truncated {omitted} chars ...]\n{text[-max_chars:]}"


def _resolve_criteria_text(criteria: str | None, criteria_file: str | None) -> str:
    if criteria_file:
        return Path(criteria_file).read_text(encoding="utf-8", errors="replace").strip()
    if criteria is not None:
        return criteria
    raise ValueError("Provide either --criteria or --criteria-file.")


def cmd_build_review_packet(args: argparse.Namespace) -> int:
    if not _is_safe_id(args.unit_id) or not _is_safe_id(args.finding_id):
        return _emit({"status": "ERROR", "message": "Invalid --unit-id or --finding-id."}, 2)
    try:
        criteria_text = _resolve_criteria_text(args.criteria, args.criteria_file)
        diff_text = Path(args.diff_file).read_text(encoding="utf-8", errors="replace")
        f2p_text = Path(args.f2p_log).read_text(encoding="utf-8", errors="replace")
        p2p_text = Path(args.p2p_log).read_text(encoding="utf-8", errors="replace") if args.p2p_log else ""
        cp_text = (
            Path(args.counter_proof_log).read_text(encoding="utf-8", errors="replace")
            if args.counter_proof_log
            else ""
        )
    except (OSError, ValueError) as exc:
        return _emit({"status": "ERROR", "message": f"Failed to read review input: {exc}"}, 2)

    escaped_total = 0
    crit_esc, c1 = _escape_cdata(criteria_text)
    diff_esc, c2 = _escape_cdata(diff_text)
    f2p_esc, c3 = _escape_cdata(_tail_cap(f2p_text, args.max_log_chars))
    escaped_total += c1 + c2 + c3

    sections = [
        "<task_definition>",
        f"  Unit: {args.unit_id} | Finding: {args.finding_id}",
        f"  Acceptance Criteria: <![CDATA[{crit_esc}]]>",
        "</task_definition>",
        "<review_inputs>",
        f"  <git_diff><![CDATA[{diff_esc}]]></git_diff>",
        f"  <f2p_execution_log><![CDATA[{f2p_esc}]]></f2p_execution_log>",
    ]
    if args.p2p_log:
        p2p_esc, c4 = _escape_cdata(_tail_cap(p2p_text, args.max_log_chars))
        escaped_total += c4
        sections.append(f"  <p2p_execution_log><![CDATA[{p2p_esc}]]></p2p_execution_log>")
    if args.counter_proof_log:
        cp_esc, c5 = _escape_cdata(_tail_cap(cp_text, args.max_log_chars))
        escaped_total += c5
        sections.append(f"  <counter_proof_log><![CDATA[{cp_esc}]]></counter_proof_log>")
    sections.append("</review_inputs>")

    packet = "\n".join(sections) + "\n"
    out_path = Path(args.out)
    _atomic_write_text(out_path, packet)
    return _emit(
        {
            "status": "OK",
            "out_file": str(out_path),
            "bytes": len(packet.encode("utf-8")),
            "diff_bytes": len(diff_text.encode("utf-8")),
            "escaped_cdata_count": escaped_total,
        },
        0,
    )


def _call_gate_json(func: Any, ns: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = int(func(ns))
    raw = buf.getvalue().strip()
    try:
        payload = json.loads(raw) if raw else {}
    except ValueError:
        payload = {"raw_output": raw}
    return rc, payload


def _format_untracked_file_diff(worktree: Path, rel_path: str) -> str:
    full = worktree / rel_path
    try:
        raw_bytes = full.read_bytes()
    except OSError:
        return ""
    if b"\x00" in raw_bytes:
        return (
            f"diff --git a/{rel_path} b/{rel_path}\n"
            "new file mode 100644\n"
            f"Binary files /dev/null and b/{rel_path} differ\n"
        )
    text = raw_bytes.decode("utf-8", errors="replace")
    lines = text.splitlines()
    count = len(lines)
    header = (
        f"diff --git a/{rel_path} b/{rel_path}\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        f"+++ b/{rel_path}\n"
    )
    if count == 0:
        return header
    hunk = f"@@ -0,0 +1,{count} @@\n" + "".join(f"+{ln}\n" for ln in lines)
    return header + hunk


def _resolve_diff_anchor(worktree: Path, base_ref: str) -> str:
    """Use merge-base(HEAD, base_ref) so sibling units integrating onto base_ref never poison this worktree's diff."""
    mb_proc = subprocess.run(
        ["git", "-C", str(worktree), "merge-base", "HEAD", base_ref],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if mb_proc.returncode == 0 and mb_proc.stdout.strip():
        return mb_proc.stdout.strip()
    return base_ref


def _collect_worktree_diff(worktree: Path, base_ref: str) -> tuple[str | None, str | None]:
    """Collect unified diff for tracked changes + non-excluded untracked files without mutating git index."""
    diff_anchor = _resolve_diff_anchor(worktree, base_ref)
    diff_proc = subprocess.run(
        ["git", "-C", str(worktree), "-c", "core.quotepath=false", "diff", diff_anchor],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if diff_proc.returncode != 0:
        return None, diff_proc.stderr.strip()

    untracked_proc = subprocess.run(
        [
            "git",
            "-C",
            str(worktree),
            "-c",
            "core.quotepath=false",
            "ls-files",
            "-z",
            "--others",
            "--exclude-standard",
        ],
        capture_output=True,
        check=False,
    )
    if untracked_proc.returncode != 0:
        err = untracked_proc.stderr.decode("utf-8", errors="replace").strip()
        return None, err

    parts: list[str] = []
    if diff_proc.stdout:
        parts.append(diff_proc.stdout.rstrip("\n") + "\n")
    for raw_entry in untracked_proc.stdout.split(b"\x00"):
        if not raw_entry:
            continue
        rel = raw_entry.decode("utf-8", errors="replace").replace("\\", "/")
        if _is_excluded_untracked(rel):
            continue
        if not (worktree / rel).is_file():
            continue
        chunk = _format_untracked_file_diff(worktree, rel)
        if chunk:
            parts.append(chunk)
    return "".join(parts), None


def _check_primary_repo_clean(worktree: Path) -> list[str] | None:
    """When worktree lives under <primary_repo>/.worktrees/ and allow_dirty is false, verify primary checkout stayed clean."""
    norm_wt = str(worktree).replace("\\", "/")
    marker = "/.worktrees/"
    if marker not in norm_wt.lower():
        return None
    idx = norm_wt.lower().index(marker)
    primary_root = Path(norm_wt[:idx]).resolve()
    state_path = primary_root / ".workflow_state.json"
    if not state_path.is_file():
        return None
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if isinstance(state, dict) and isinstance(state.get("semantic_memory"), dict):
            if state["semantic_memory"].get("allow_dirty") is True:
                return None
    except (OSError, ValueError):
        pass
    proc = subprocess.run(
        ["git", "-C", str(primary_root), "status", "--porcelain", "--untracked-files=normal"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        return None
    dirty: list[str] = []
    for ln in proc.stdout.splitlines():
        if not ln.strip():
            continue
        status_code = ln[:2]
        rel = ln[3:].strip().strip('"').replace("\\", "/").rstrip("/")
        if status_code == "??" and rel and _is_excluded_untracked(rel):
            continue
        dirty.append(ln)
    return dirty or None


def cmd_verify_unit(args: argparse.Namespace) -> int:
    """Composite Stage 4 runner: diff + Gates 1-3 + Gate 4 review packet."""
    if not _is_safe_id(args.unit_id) or not _is_safe_id(args.finding_id):
        return _emit({"status": "ERROR", "message": "Invalid --unit-id or --finding-id."}, 2)
    worktree = Path(args.worktree).resolve()
    harness_dir = Path(args.harness_dir).resolve()
    if not worktree.is_dir():
        return _emit({"status": "ERROR", "message": f"worktree does not exist: {worktree}"}, 2)
    if not harness_dir.is_dir():
        return _emit({"status": "ERROR", "message": f"harness-dir does not exist: {harness_dir}"}, 2)
    try:
        criteria_text = _resolve_criteria_text(args.criteria, args.criteria_file)
    except (OSError, ValueError) as exc:
        return _emit({"status": "ERROR", "message": str(exc)}, 2)

    if args.p2p_cmd and not args.baseline_failures:
        return _emit({"status": "ERROR", "message": "--p2p-cmd requires --baseline-failures."}, 2)

    dirty_primary = _check_primary_repo_clean(worktree)
    if dirty_primary:
        return _emit(
            {
                "status": "FAILED",
                "failed_gate": "primary-repo-clean",
                "details": {
                    "message": "Primary checkout was modified during Stage 4 execution (possible shell escape from feature worktree).",
                    "dirty_entries": dirty_primary,
                },
            },
            1,
        )

    diff_text, diff_err = _collect_worktree_diff(worktree, args.base_ref)
    if diff_text is None:
        return _emit(
            {"status": "FAILED", "failed_gate": "git-diff", "message": diff_err or "git diff failed"},
            2,
        )

    diff_file = harness_dir / f"{args.unit_id}.diff"
    f2p_log = harness_dir / f"{args.unit_id}_f2p.log"
    p2p_log = harness_dir / f"{args.unit_id}_p2p.log"
    cp_log = harness_dir / f"{args.unit_id}_cp.log"
    review_xml = harness_dir / f"{args.unit_id}_review.xml"
    receipt_file = harness_dir / "units" / args.unit_id / "verify_receipt.json"
    current_diff_sha = _sha256_text(diff_text)
    prior_diff_sha = ""
    if receipt_file.is_file():
        try:
            prior_rec = json.loads(receipt_file.read_text(encoding="utf-8"))
            if isinstance(prior_rec, dict) and prior_rec.get("passed") is True:
                prior_diff_sha = str(prior_rec.get("diff_sha256") or "")
        except (OSError, ValueError):
            prior_diff_sha = ""
    _atomic_write_text(diff_file, diff_text)

    rc, cb = _call_gate_json(
        cmd_check_boundary,
        argparse.Namespace(
            diff_file=str(diff_file),
            allowed_files=args.allowed_files,
            allow_build_files=args.allow_build_files,
            allow_harness_files=False,
        ),
    )
    if rc != 0:
        return _emit({"status": "FAILED", "failed_gate": "check-boundary", "details": cb}, rc)

    rc, hi = _call_gate_json(
        cmd_harness_integrity,
        argparse.Namespace(
            harness_dir=str(harness_dir),
            unit_id=args.unit_id,
            expected_digest=args.expected_digest,
        ),
    )
    if rc != 0:
        return _emit({"status": "FAILED", "failed_gate": "harness-integrity", "details": hi}, rc)

    counter_proof_cmd = getattr(args, "counter_proof_cmd", None)
    ran_cp = False
    if counter_proof_cmd:
        ran_cp = True
        rc, cp_res = _call_gate_json(
            cmd_run_test_cmd,
            argparse.Namespace(
                cmd=counter_proof_cmd,
                repo_dir=str(worktree),
                timeout=args.timeout,
                save_log=str(cp_log),
                pass_env=getattr(args, "pass_env", None),
                repeat=1,
                expect_fail=False,
                strict_command=True,
                check_repro_script=None,
            ),
        )
        if rc != 0:
            return _emit({"status": "FAILED", "failed_gate": "counter-proof", "details": cp_res}, rc)
        # Re-verify diff and primary cleanliness after executing counter-proof command
        dirty_after_cp = _check_primary_repo_clean(worktree)
        if dirty_after_cp:
            return _emit(
                {
                    "status": "FAILED",
                    "failed_gate": "primary-repo-clean",
                    "details": {
                        "message": "Primary checkout was modified while running counter-proof command.",
                        "dirty_entries": dirty_after_cp,
                    },
                },
                1,
            )
        post_cp_diff, post_cp_err = _collect_worktree_diff(worktree, args.base_ref)
        if post_cp_diff is None or post_cp_diff != diff_text:
            return _emit(
                {
                    "status": "FAILED",
                    "failed_gate": "counter-proof-mutated-worktree",
                    "details": {"message": post_cp_err or "Worktree diff changed while running counter-proof command."},
                },
                1,
            )

    can_reuse_logs = ran_cp and bool(prior_diff_sha) and prior_diff_sha == current_diff_sha
    if not can_reuse_logs or not f2p_log.is_file():
        rc, f2p = _call_gate_json(
            cmd_run_test_cmd,
            argparse.Namespace(
                cmd=args.f2p_cmd,
                repo_dir=str(worktree),
                timeout=args.timeout,
                save_log=str(f2p_log),
                pass_env=getattr(args, "pass_env", None),
                repeat=1,
                expect_fail=False,
                strict_command=True,
                check_repro_script=None,
            ),
        )
        if rc != 0:
            return _emit({"status": "FAILED", "failed_gate": "f2p", "details": f2p}, rc)

    ran_p2p = False
    if args.p2p_cmd:
        ran_p2p = True
        if not can_reuse_logs or not p2p_log.is_file():
            rc, p2p = _call_gate_json(
                cmd_delta_test_gate,
                argparse.Namespace(
                    repo_dir=str(worktree),
                    record_baseline=None,
                    baseline_failures=args.baseline_failures,
                    cmd=args.p2p_cmd,
                    current_test_log=None,
                    timeout=args.timeout,
                    test_framework=args.test_framework,
                    exit_code=None,
                    save_log=str(p2p_log),
                    pass_env=getattr(args, "pass_env", None),
                ),
            )
            if rc != 0:
                return _emit({"status": "FAILED", "failed_gate": "delta-test-gate", "details": p2p}, rc)

    rc, sup = _call_gate_json(
        cmd_check_suppressions,
        argparse.Namespace(diff_file=str(diff_file)),
    )
    if rc != 0:
        return _emit({"status": "FAILED", "failed_gate": "check-suppressions", "details": sup}, rc)

    rc, hi_post = _call_gate_json(
        cmd_harness_integrity,
        argparse.Namespace(
            harness_dir=str(harness_dir),
            unit_id=args.unit_id,
            expected_digest=args.expected_digest,
        ),
    )
    if rc != 0:
        return _emit({"status": "FAILED", "failed_gate": "harness-integrity", "details": hi_post}, rc)

    rc, ti = _call_gate_json(
        cmd_test_integrity,
        argparse.Namespace(repo_dir=str(worktree), baseline=args.test_baseline),
    )
    if rc != 0:
        return _emit({"status": "FAILED", "failed_gate": "test-integrity", "details": ti}, rc)

    rc, brp = _call_gate_json(
        cmd_build_review_packet,
        argparse.Namespace(
            unit_id=args.unit_id,
            finding_id=args.finding_id,
            criteria=criteria_text,
            criteria_file=None,
            diff_file=str(diff_file),
            f2p_log=str(f2p_log),
            p2p_log=str(p2p_log) if ran_p2p else None,
            counter_proof_log=str(cp_log) if ran_cp else None,
            out=str(review_xml),
            max_log_chars=32_000,
        ),
    )
    if rc != 0:
        return _emit({"status": "FAILED", "failed_gate": "build-review-packet", "details": brp}, rc)

    receipt_payload = {
        "unit_id": args.unit_id,
        "finding_id": args.finding_id,
        "diff_sha256": current_diff_sha,
        "passed": True,
        "reviewer_approved": False,
    }
    _atomic_write_text(receipt_file, json.dumps(receipt_payload, indent=2) + "\n")

    artifacts: dict[str, str] = {
        "diff_file": str(diff_file),
        "f2p_log": str(f2p_log),
        "review_packet": str(review_xml),
        "verify_receipt": str(receipt_file),
    }
    if ran_p2p:
        artifacts["p2p_log"] = str(p2p_log)
    if ran_cp:
        artifacts["counter_proof_log"] = str(cp_log)

    return _emit(
        {
            "status": "PASSED",
            "unit_id": args.unit_id,
            "finding_id": args.finding_id,
            "diff_sha256": current_diff_sha,
            "touched_files": cb.get("touched_files", []),
            "artifacts": artifacts,
        },
        0,
    )


def cmd_commit_unit(args: argparse.Namespace) -> int:
    """Deterministically verify Gate 1 boundaries and verification receipts, stage ONLY touched_files, and commit."""
    if not _is_safe_id(args.unit_id):
        return _emit({"status": "ERROR", "message": f"Invalid --unit-id: {args.unit_id!r}"}, 2)
    worktree = Path(args.worktree).resolve()
    msg_file = Path(args.msg_file).resolve()
    if not worktree.is_dir():
        return _emit({"status": "ERROR", "message": f"worktree does not exist: {worktree}"}, 2)
    if not msg_file.is_file():
        return _emit({"status": "ERROR", "message": f"msg-file does not exist: {msg_file}"}, 2)

    dirty_primary = _check_primary_repo_clean(worktree)
    if dirty_primary:
        return _emit(
            {
                "status": "FAILED",
                "failed_gate": "primary-repo-clean",
                "details": {"dirty_entries": dirty_primary},
            },
            1,
        )

    diff_text, diff_err = _collect_worktree_diff(worktree, args.base_ref)
    if diff_text is None:
        return _emit({"status": "ERROR", "message": diff_err or "git diff failed"}, 2)

    fd, tmp_diff = tempfile.mkstemp(prefix=".pilot_commit_diff_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(diff_text)
        rc, cb = _call_gate_json(
            cmd_check_boundary,
            argparse.Namespace(
                diff_file=tmp_diff,
                allowed_files=args.allowed_files,
                allow_build_files=args.allow_build_files,
                allow_harness_files=False,
            ),
        )
    finally:
        try:
            os.unlink(tmp_diff)
        except OSError:
            pass

    if rc != 0:
        return _emit({"status": "FAILED", "failed_gate": "check-boundary", "details": cb}, rc)

    touched = [p for p in (cb.get("touched_files") or []) if isinstance(p, str) and p.strip()]
    if not touched:
        return _emit({"status": "ERROR", "message": "No validated touched_files to commit."}, 1)

    # Verify diff-bound Gate 1-3 receipt (and optional Gate 4 review approval) before committing
    harness_dir_raw = getattr(args, "harness_dir", None)
    harness_dir = (
        Path(harness_dir_raw).resolve()
        if harness_dir_raw
        else (_resolve_primary_repo_from_worktree(worktree) / ".agent_harness").resolve()
    )
    receipt_file = harness_dir / "units" / args.unit_id / "verify_receipt.json"
    if not receipt_file.is_file():
        return _emit(
            {
                "status": "FAILED",
                "failed_gate": "verify-receipt",
                "details": {"message": f"Missing verification receipt at '{receipt_file}'. Run verify-unit first."},
            },
            1,
        )
    try:
        receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return _emit(
            {
                "status": "FAILED",
                "failed_gate": "verify-receipt",
                "details": {"message": f"Unreadable verification receipt: {exc}"},
            },
            1,
        )
    current_diff_sha = _sha256_text(diff_text)
    if not isinstance(receipt, dict) or receipt.get("passed") is not True or receipt.get("diff_sha256") != current_diff_sha:
        return _emit(
            {
                "status": "FAILED",
                "failed_gate": "verify-receipt",
                "details": {
                    "message": "Worktree diff does not match the last passing verify-unit receipt; re-run verify-unit.",
                },
            },
            1,
        )
    if receipt.get("reviewer_approved") is not True:
        return _emit(
            {
                "status": "FAILED",
                "failed_gate": "review-receipt",
                "details": {
                    "message": "Gate 4 ReviewerReport APPROVED receipt not recorded. Validate APPROVED report with --record-receipt-dir first.",
                },
            },
            1,
        )

    # If implementer prematurely committed inside the feature worktree, soft-reset to merge-base
    # so only validated touched_files are committed with the coordinator's message.
    diff_anchor = _resolve_diff_anchor(worktree, args.base_ref)
    ahead_proc = subprocess.run(
        ["git", "-C", str(worktree), "rev-list", "--count", f"{diff_anchor}..HEAD"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if ahead_proc.returncode == 0 and ahead_proc.stdout.strip().isdigit() and int(ahead_proc.stdout.strip()) > 0:
        reset_proc = subprocess.run(
            ["git", "-C", str(worktree), "reset", "--soft", diff_anchor],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        if reset_proc.returncode != 0:
            return _emit({"status": "ERROR", "message": reset_proc.stderr.strip() or "git reset --soft failed"}, 2)

    add_proc = subprocess.run(
        ["git", "-C", str(worktree), "add", "--", *touched],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if add_proc.returncode != 0:
        return _emit({"status": "ERROR", "message": add_proc.stderr.strip() or "git add failed"}, 2)

    commit_proc = subprocess.run(
        ["git", "-C", str(worktree), "commit", "-F", str(msg_file)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if commit_proc.returncode != 0:
        return _emit(
            {"status": "ERROR", "message": (commit_proc.stderr or commit_proc.stdout).strip() or "git commit failed"},
            2,
        )

    sha_proc = subprocess.run(
        ["git", "-C", str(worktree), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    commit_sha = sha_proc.stdout.strip() if sha_proc.returncode == 0 else ""
    if commit_sha:
        receipt["commit_sha"] = commit_sha
        _atomic_write_text(receipt_file, json.dumps(receipt, indent=2) + "\n")
    return _emit(
        {
            "status": "COMMITTED",
            "unit_id": args.unit_id,
            "commit_sha": commit_sha,
            "committed_files": touched,
        },
        0,
    )


def _resolve_primary_repo_from_worktree(worktree: Path) -> Path:
    norm = str(worktree).replace("\\", "/")
    marker = "/.worktrees/"
    if marker in norm.lower():
        idx = norm.lower().index(marker)
        return Path(norm[:idx]).resolve()
    proc = subprocess.run(
        ["git", "-C", str(worktree), "rev-parse", "--git-common-dir"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode == 0 and proc.stdout.strip():
        common = Path(proc.stdout.strip())
        if not common.is_absolute():
            common = (worktree / common).resolve()
        if common.name == ".git":
            return common.parent.resolve()
    return worktree


def cmd_integrate_unit(args: argparse.Namespace) -> int:
    """Stage 4 Step 6 per-stage single-lane integration: fast-forward or rebase + re-verify + fast-forward."""
    if not _is_safe_id(args.unit_id):
        return _emit({"status": "ERROR", "message": f"Invalid --unit-id: {args.unit_id!r}"}, 2)
    worktree = Path(args.worktree).resolve()
    if not worktree.is_dir():
        return _emit({"status": "ERROR", "message": f"worktree does not exist: {worktree}"}, 2)
    if args.p2p_cmd and not args.baseline_failures:
        return _emit({"status": "ERROR", "message": "--p2p-cmd requires --baseline-failures."}, 2)

    integration_branch = args.integration_branch.strip()
    if not integration_branch.startswith("workflow/"):
        return _emit(
            {
                "status": "ERROR",
                "message": f"Refusing to integrate into non-workflow branch: {integration_branch!r}",
            },
            2,
        )

    br_proc = subprocess.run(
        ["git", "-C", str(worktree), "branch", "--show-current"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    feature_branch = br_proc.stdout.strip() if br_proc.returncode == 0 else ""
    if not feature_branch or not feature_branch.startswith("workflow/feature/"):
        return _emit(
            {
                "status": "ERROR",
                "message": f"Worktree must be on a workflow/feature/* branch (got {feature_branch!r}).",
            },
            2,
        )

    # Refuse to integrate dirty/uncommitted worktrees or 0-commit branches (prevents silent data loss)
    st_proc = subprocess.run(
        ["git", "-C", str(worktree), "-c", "core.quotepath=false", "status", "--porcelain", "--untracked-files=all"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if st_proc.returncode != 0:
        return _emit({"status": "ERROR", "message": st_proc.stderr.strip() or "git status failed"}, 2)
    dirty_wt: list[str] = []
    for ln in st_proc.stdout.splitlines():
        if not ln.strip():
            continue
        code = ln[:2]
        rel = ln[3:].strip().strip('"').replace("\\", "/").rstrip("/")
        if code == "??" and rel and _is_excluded_untracked(rel):
            continue
        dirty_wt.append(ln)
    if dirty_wt:
        return _emit(
            {
                "status": "ERROR",
                "message": "Feature worktree has uncommitted changes; run commit-unit before integrate-unit.",
                "dirty_entries": dirty_wt,
            },
            2,
        )

    primary_repo = _resolve_primary_repo_from_worktree(worktree)
    ahead_proc = subprocess.run(
        ["git", "-C", str(primary_repo), "rev-list", "--count", f"{integration_branch}..{feature_branch}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if ahead_proc.returncode != 0 or not ahead_proc.stdout.strip().isdigit() or int(ahead_proc.stdout.strip()) == 0:
        return _emit(
            {
                "status": "ERROR",
                "message": f"Feature branch '{feature_branch}' has 0 commits ahead of '{integration_branch}'; run commit-unit before integrate-unit.",
            },
            2,
        )

    # Verify Gate 1-4 verification/review/commit receipts before fast-forwarding or rebasing
    harness_dir_raw = getattr(args, "harness_dir", None)
    harness_dir = (
        Path(harness_dir_raw).resolve()
        if harness_dir_raw
        else (primary_repo / ".agent_harness").resolve()
    )
    receipt_file = harness_dir / "units" / args.unit_id / "verify_receipt.json"
    if not receipt_file.is_file():
        return _emit(
            {
                "status": "FAILED",
                "failed_gate": "verify-receipt",
                "details": {"message": f"Missing verification receipt at '{receipt_file}'. Run verify-unit and commit-unit first."},
            },
            1,
        )
    try:
        receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return _emit(
            {
                "status": "FAILED",
                "failed_gate": "verify-receipt",
                "details": {"message": f"Unreadable verification receipt: {exc}"},
            },
            1,
        )
    if not isinstance(receipt, dict) or receipt.get("passed") is not True:
        return _emit(
            {
                "status": "FAILED",
                "failed_gate": "verify-receipt",
                "details": {"message": "Verification receipt did not pass; run verify-unit first."},
            },
            1,
        )
    if receipt.get("reviewer_approved") is not True:
        return _emit(
            {
                "status": "FAILED",
                "failed_gate": "review-receipt",
                "details": {"message": "Gate 4 ReviewerReport APPROVED receipt not recorded before integration."},
            },
            1,
        )
    wt_head_proc = subprocess.run(
        ["git", "-C", str(worktree), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    wt_head = wt_head_proc.stdout.strip() if wt_head_proc.returncode == 0 else ""
    if not wt_head or receipt.get("commit_sha") != wt_head:
        return _emit(
            {
                "status": "FAILED",
                "failed_gate": "commit-receipt",
                "details": {
                    "message": "Feature worktree HEAD does not match the last commit-unit receipt; commit via commit-unit before integrate-unit.",
                },
            },
            1,
        )
    anc_proc = subprocess.run(
        ["git", "-C", str(primary_repo), "merge-base", "--is-ancestor", integration_branch, feature_branch],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    mode = "FAST_FORWARD"
    if anc_proc.returncode != 0:
        mode = "REBASED"
        reb_proc = subprocess.run(
            ["git", "-C", str(worktree), "rebase", integration_branch],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if reb_proc.returncode != 0:
            conf_proc = subprocess.run(
                ["git", "-C", str(worktree), "diff", "--name-only", "--diff-filter=U"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            conflicted = [ln.strip() for ln in conf_proc.stdout.splitlines() if ln.strip()]
            subprocess.run(
                ["git", "-C", str(worktree), "rebase", "--abort"],
                capture_output=True,
                check=False,
            )
            return _emit(
                {
                    "status": "REBASE_CONFLICT",
                    "unit_id": args.unit_id,
                    "feature_branch": feature_branch,
                    "integration_branch": integration_branch,
                    "conflicted_files": conflicted,
                    "stderr": (reb_proc.stderr or reb_proc.stdout or "")[-MAX_LOG_TAIL_CHARS:],
                },
                1,
            )

        rc, f2p = _call_gate_json(
            cmd_run_test_cmd,
            argparse.Namespace(
                cmd=args.f2p_cmd,
                repo_dir=str(worktree),
                timeout=args.timeout,
                save_log=None,
                pass_env=getattr(args, "pass_env", None),
                repeat=1,
                expect_fail=False,
                strict_command=True,
                check_repro_script=None,
            ),
        )
        if rc != 0:
            return _emit(
                {
                    "status": "POST_REBASE_TEST_FAILURE",
                    "unit_id": args.unit_id,
                    "failed_check": "f2p",
                    "details": f2p,
                },
                rc,
            )

        if args.p2p_cmd:
            rc, p2p = _call_gate_json(
                cmd_delta_test_gate,
                argparse.Namespace(
                    repo_dir=str(worktree),
                    record_baseline=None,
                    baseline_failures=args.baseline_failures,
                    cmd=args.p2p_cmd,
                    current_test_log=None,
                    timeout=args.timeout,
                    test_framework=args.test_framework,
                    exit_code=None,
                    save_log=None,
                    pass_env=getattr(args, "pass_env", None),
                ),
            )
            if rc != 0:
                return _emit(
                    {
                        "status": "POST_REBASE_TEST_FAILURE",
                        "unit_id": args.unit_id,
                        "failed_check": "delta-test-gate",
                        "details": p2p,
                    },
                    rc,
                )

    ff_proc = subprocess.run(
        ["git", "-C", str(primary_repo), "branch", "-f", integration_branch, feature_branch],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if ff_proc.returncode != 0:
        return _emit({"status": "ERROR", "message": ff_proc.stderr.strip()}, 2)

    sha_proc = subprocess.run(
        ["git", "-C", str(primary_repo), "rev-parse", integration_branch],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    commit_sha = sha_proc.stdout.strip() if sha_proc.returncode == 0 else ""
    return _emit(
        {
            "status": "INTEGRATED",
            "mode": mode,
            "unit_id": args.unit_id,
            "feature_branch": feature_branch,
            "integration_branch": integration_branch,
            "commit_sha": commit_sha,
        },
        0,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Pilot deterministic gate and routing CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ap = sub.add_parser("auditor-pool", help="Calculate auditor pool size and partitioning strategy")
    p_ap.add_argument("--files", type=int, required=True)
    p_ap.add_argument(
        "--domains",
        type=int,
        required=True,
        help="Distinct top-level subsystems/packages in scope (use 1 for a single package or diff)",
    )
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
    p_pu.add_argument("--max-files", type=int, default=3, help="Max target files per unit (default 3; raise only with explicit Tier 2 user approval)")
    p_pu.add_argument("--max-symbols", type=int, default=5, help="Max target symbols per unit (default 5; raise only with explicit Tier 2 user approval)")
    p_pu.set_defaults(func=cmd_partition_units)

    p_cb = sub.add_parser("check-boundary", help="Gate 1: Validate diff paths against boundaries")
    p_cb.add_argument("--diff-file", required=True)
    p_cb.add_argument("--allowed-files", nargs="*", default=None)
    p_cb.add_argument("--allow-build-files", action="store_true")
    p_cb.add_argument("--allow-harness-files", action="store_true")
    p_cb.set_defaults(func=cmd_check_boundary)

    p_cs = sub.add_parser("check-suppressions", help="Gate 3: Scan added diff lines for inline suppressions")
    p_cs.add_argument("--diff-file", required=True)
    p_cs.set_defaults(func=cmd_check_suppressions)

    p_ti = sub.add_parser("test-integrity", help="Gate 2: Snapshot or verify SHA-256 checksums of test files")
    p_ti.add_argument("--repo-dir", required=True)
    p_ti.add_argument("--baseline", default=None)
    p_ti.add_argument("--out", default=None, help="Atomically write baseline snapshot JSON to this path")
    p_ti.set_defaults(func=cmd_test_integrity)

    p_rt = sub.add_parser("run-test-cmd", help="Run test command with process-tree timeout guard")
    p_rt.add_argument("--cmd", required=True)
    p_rt.add_argument("--repo-dir", required=True)
    p_rt.add_argument("--timeout", type=int, default=120)
    p_rt.add_argument("--save-log", default=None)
    p_rt.add_argument("--repeat", type=int, default=1, help="Number of times to execute the command (e.g., 3 for K=3 F2P proof)")
    p_rt.add_argument("--expect-fail", action="store_true", help="Return 0 only when all --repeat runs exit non-zero")
    p_rt.add_argument("--strict-command", action="store_true", help="Enforce deterministic red-flag preflight on --cmd")
    p_rt.add_argument("--check-repro-script", default=None, help="Static-check reproduction script for __file__/import.meta.url and unsafe calls")
    p_rt.add_argument("--pass-env", action="append", default=None, help="Explicitly pass a scrubbed env var to child process")
    p_rt.set_defaults(func=cmd_run_test_cmd)

    p_cvw = sub.add_parser("check-verify-worktree", help="Stage 2: Verify worktree has no source edits (ignoring test caches)")
    p_cvw.add_argument("--worktree", required=True)
    p_cvw.set_defaults(func=cmd_check_verify_worktree)

    p_cf = sub.add_parser("confirm-finding", help="Stage 2: Validate CONFIRMED report, verify clean worktree, promote script, rewrite f2p_cmd, and run K=3 --expect-fail")
    p_cf.add_argument("--report-file", required=True, help="Path to VerifierReport JSON or '-' for stdin")
    p_cf.add_argument("--worktree", required=True)
    p_cf.add_argument("--harness-dir", default=".agent_harness")
    p_cf.add_argument("--repeat", type=int, default=3)
    p_cf.add_argument("--timeout", type=int, default=120)
    p_cf.add_argument("--pass-env", action="append", default=None, help="Explicitly pass a scrubbed env var to child process")
    p_cf.set_defaults(func=cmd_confirm_finding)

    p_ma = sub.add_parser("merge-audits", help="Stage 1: Validate, deduplicate, and tombstone-filter AuditorReport JSON files")
    p_ma.add_argument("--state-file", default=None, help="Optional .workflow_state.json for tombstone/known-finding filtering")
    p_ma.add_argument("--reports", nargs="+", required=True, help="Paths to AuditorReport JSON files")
    p_ma.set_defaults(func=cmd_merge_audits)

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
        choices=("auto", "pytest", "unittest", "jest", "vitest", "node", "dotnet", "cargo", "go"),
    )
    p_dg.add_argument("--exit-code", type=int, default=None)
    p_dg.add_argument("--save-log", default=None)
    p_dg.add_argument("--pass-env", action="append", default=None, help="Explicitly pass a scrubbed env var to child process")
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

    p_hi = sub.add_parser("harness-integrity", help="Snapshot or verify SHA-256 digest of .agent_harness artifacts")
    p_hi.add_argument("--harness-dir", required=True)
    p_hi.add_argument("--unit-id", default=None, help="Scope allowlist hashing strictly to units/<unit_id>/allowed_files.json")
    p_hi.add_argument("--expected-digest", default=None)
    p_hi.set_defaults(func=cmd_harness_integrity)

    p_vr = sub.add_parser("validate-report", help="Validate structured JSON report against role contract")
    p_vr.add_argument("--kind", required=True, choices=("auditor", "verifier", "implementer", "reviewer"))
    p_vr.add_argument("--file", required=True, help="JSON file path or '-' for stdin")
    p_vr.add_argument("--record-receipt-dir", default=None, help="For reviewer reports, record approval into <dir>/units/<unit_id>/verify_receipt.json")
    p_vr.set_defaults(func=cmd_validate_report)

    p_us = sub.add_parser("update-state", help="Atomically update .workflow_state.json and convergence metrics")
    p_us.add_argument("--state-file", required=True)
    p_us.add_argument("--phase", default=None)
    p_us.add_argument("--scope-mode", default=None)
    p_us.add_argument("--target-scope", default=None)
    p_us.add_argument("--default-branch", default=None)
    p_us.add_argument("--active-git-head", default=None)
    p_us.add_argument("--previous-iteration-head", default=None)
    p_us.add_argument("--iteration-start-head", default=None)
    p_us.add_argument("--increment-iteration", action="store_true")
    p_us.add_argument("--add-patch-hash", action="append", default=None)
    p_us.add_argument("--add-resolved", action="append", default=None, help="FINDING_ID:COMMIT_SHA")
    p_us.add_argument("--add-resolved-json", action="append", default=None, help="JSON object (or @<file>) with finding_id, commit_hash, canonical_key, signature_hash")
    p_us.add_argument("--add-tombstone-json", action="append", default=None, help="JSON object (or @<file>) with canonical_key and signature_hash")
    p_us.add_argument("--add-exhausted", action="append", default=None)
    p_us.add_argument("--add-exhausted-json", action="append", default=None, help="JSON object (or @<file>) with canonical_key, signature_hash, finding_id")
    p_us.add_argument("--oscillation-detected", action="store_true")
    p_us.set_defaults(func=cmd_update_state)

    p_brp = sub.add_parser("build-review-packet", help="Build CDATA-escaped XML review packet for Gate 4")
    p_brp.add_argument("--unit-id", required=True)
    p_brp.add_argument("--finding-id", required=True)
    p_brp.add_argument("--criteria", default=None)
    p_brp.add_argument("--criteria-file", default=None, help="Read acceptance criteria from a file instead of CLI arg")
    p_brp.add_argument("--diff-file", required=True)
    p_brp.add_argument("--f2p-log", required=True)
    p_brp.add_argument("--p2p-log", default=None)
    p_brp.add_argument("--counter-proof-log", default=None)
    p_brp.add_argument("--out", required=True)
    p_brp.add_argument("--max-log-chars", type=int, default=32_000)
    p_brp.set_defaults(func=cmd_build_review_packet)

    p_vu = sub.add_parser("verify-unit", help="Composite Stage 4 runner: diff + Gates 1-3 + Gate 4 review packet")
    p_vu.add_argument("--unit-id", required=True)
    p_vu.add_argument("--finding-id", required=True)
    p_vu.add_argument("--worktree", required=True)
    p_vu.add_argument("--harness-dir", default=".agent_harness")
    p_vu.add_argument("--base-ref", default="workflow/candidate-fixes")
    p_vu.add_argument("--allowed-files", nargs="+", required=True)
    p_vu.add_argument("--allow-build-files", action="store_true")
    p_vu.add_argument("--expected-digest", required=True)
    p_vu.add_argument("--f2p-cmd", required=True)
    p_vu.add_argument("--p2p-cmd", default=None)
    p_vu.add_argument("--baseline-failures", default=None)
    p_vu.add_argument("--test-baseline", required=True)
    p_vu.add_argument(
        "--test-framework",
        default="auto",
        choices=("auto", "pytest", "unittest", "jest", "vitest", "node", "dotnet", "cargo", "go"),
    )
    p_vu.add_argument("--timeout", type=int, default=120)
    p_vu.add_argument("--criteria", default=None)
    p_vu.add_argument("--criteria-file", default=None)
    p_vu.add_argument("--counter-proof-cmd", default=None, help="Run command-only counter-proof inside worktree and attach log to review packet")
    p_vu.add_argument("--pass-env", action="append", default=None, help="Explicitly pass a scrubbed env var to child processes")
    p_vu.set_defaults(func=cmd_verify_unit)

    p_cu = sub.add_parser("commit-unit", help="Stage 4: Validate Gate 1 boundaries and verify/review receipts, stage ONLY touched_files, and commit")
    p_cu.add_argument("--unit-id", required=True)
    p_cu.add_argument("--worktree", required=True)
    p_cu.add_argument("--harness-dir", default=None, help="Primary repo .agent_harness directory (defaults to <primary_repo>/.agent_harness)")
    p_cu.add_argument("--base-ref", default="workflow/candidate-fixes")
    p_cu.add_argument("--allowed-files", nargs="+", required=True)
    p_cu.add_argument("--allow-build-files", action="store_true")
    p_cu.add_argument("--msg-file", required=True)
    p_cu.set_defaults(func=cmd_commit_unit)

    p_iu = sub.add_parser("integrate-unit", help="Stage 4 Step 6 per-stage single-lane integration: fast-forward or rebase + re-verify")
    p_iu.add_argument("--unit-id", required=True)
    p_iu.add_argument("--worktree", required=True)
    p_iu.add_argument("--integration-branch", default="workflow/candidate-fixes")
    p_iu.add_argument("--f2p-cmd", required=True)
    p_iu.add_argument("--p2p-cmd", default=None)
    p_iu.add_argument("--baseline-failures", default=None)
    p_iu.add_argument(
        "--test-framework",
        default="auto",
        choices=("auto", "pytest", "unittest", "jest", "vitest", "node", "dotnet", "cargo", "go"),
    )
    p_iu.add_argument("--timeout", type=int, default=120)
    p_iu.add_argument("--pass-env", action="append", default=None, help="Explicitly pass a scrubbed env var to child processes")
    p_iu.set_defaults(func=cmd_integrate_unit)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
