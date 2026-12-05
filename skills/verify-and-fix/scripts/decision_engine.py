#!/usr/bin/env python3
"""
Automated Defect Verification & Resolution Workflow - Deterministic Decision Engine
Single, zero-dependency Python script implementing all deterministic mathematical,
sizing, complexity, graph partitioning, and cryptographic hashing formulas.

Standard Library only: sys, os, json, math, hashlib, re, posixpath, stat,
argparse, platform, shutil, subprocess, tempfile
Compatible with Python 3.8+ across Windows, Linux, and macOS.
"""

import sys
import os
import json
import math
import hashlib
import re
import posixpath
import stat
import argparse
import platform
import shutil
import subprocess
import tempfile
from typing import Dict, List, Any, Optional, Set, Tuple


# ==============================================================================
# 0. Shared Path, Diff Parsing, POSIX Execution, & CLI Error Helpers
# ==============================================================================

def _normalize_rel_path(path: str) -> str:
    """
    Normalizes a repository-relative path using POSIX separators without
    corrupting leading dot-directories such as '.agent_harness/'.
    """
    raw = str(path).strip().replace("\\", "/")
    if not raw:
        return ""
    cleaned = re.sub(r"^(?:\./)+", "", raw)
    if not cleaned:
        return ""
    norm = posixpath.normpath(cleaned)
    if norm == ".":
        return ""
    norm = re.sub(r"^(?:\./)+", "", norm)
    return norm


def _is_traversal_or_absolute(norm_path: str) -> bool:
    if not norm_path:
        return True
    if norm_path == ".." or norm_path.startswith("../"):
        return True
    if norm_path.startswith("/"):
        return True
    if re.match(r"^[A-Za-z]:/", norm_path):
        return True
    return False


def _unquote_git_path(raw: str) -> str:
    """
    Decodes a Git C-quoted path (e.g. '"a/caf\\303\\251_test.py"') into a UTF-8 string.
    Returns unquoted strings trimmed as-is.
    """
    s = raw.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        inner = s[1:-1]
        out = bytearray()
        i = 0
        n = len(inner)
        escape_map = {
            "a": 7,
            "b": 8,
            "t": 9,
            "n": 10,
            "v": 11,
            "f": 12,
            "r": 13,
            '"': ord('"'),
            "\\": ord("\\"),
        }
        while i < n:
            ch = inner[i]
            if ch == "\\" and i + 1 < n:
                nxt = inner[i + 1]
                if nxt in escape_map:
                    out.append(escape_map[nxt])
                    i += 2
                    continue
                if i + 3 < n and all(c in "01234567" for c in inner[i + 1:i + 4]):
                    out.append(int(inner[i + 1:i + 4], 8))
                    i += 4
                    continue
                out.extend(nxt.encode("utf-8"))
                i += 2
                continue
            out.extend(ch.encode("utf-8"))
            i += 1
        return out.decode("utf-8", errors="replace")
    return s


def _consume_quoted_token(text: str, start: int) -> Optional[int]:
    """
    Given text[start] == '"', returns index immediately after closing unescaped '"',
    or None if unterminated.
    """
    if start >= len(text) or text[start] != '"':
        return None
    i = start + 1
    n = len(text)
    while i < n:
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == '"':
            return i + 1
        i += 1
    return None


def _split_diff_git_tokens(rest: str) -> Tuple[str, str]:
    """
    Splits the '<left> <right>' portion of a 'diff --git <left> <right>' header,
    supporting C-quoted paths, spaces in paths, standard a/b prefixes, and --no-prefix.
    """
    s = rest.strip()
    if not s:
        return "", ""

    if s.startswith('"'):
        end = _consume_quoted_token(s, 0)
        if end is not None:
            left = s[:end]
            right = s[end:].strip()
            return left, right

    if s.endswith('"'):
        for i in range(len(s) - 1):
            if s[i] == " " and s[i + 1] == '"':
                end = _consume_quoted_token(s, i + 1)
                if end == len(s):
                    return s[:i].strip(), s[i + 1:]

    # Exact midpoint check for identical paths (including paths with spaces)
    if len(s) % 2 == 1 and s[len(s) // 2] == " ":
        mid = len(s) // 2
        t1 = s[:mid]
        t2 = s[mid + 1:]
        if t1 == t2:
            return t1, t2
        if len(t1) >= 2 and len(t2) >= 2 and t1[1] == "/" and t2[1] == "/" and t1[2:] == t2[2:]:
            return t1, t2

    # Standard a/... b/... split (including renames with spaces)
    if s.startswith("a/") and " b/" in s:
        idx = s.find(" b/")
        return s[:idx], s[idx + 1:]

    if " " in s:
        left, right = s.split(" ", 1)
        return left, right.strip()
    return s, s


def _parse_diff_git_header(rest: str) -> Tuple[str, str, str, str]:
    """
    Parses 'diff --git <rest>' into (left_path, right_path, src_prefix, dst_prefix).
    """
    raw_left, raw_right = _split_diff_git_tokens(rest)
    u1 = _unquote_git_path(raw_left).replace("\\", "/")
    u2 = _unquote_git_path(raw_right).replace("\\", "/")

    if u1.startswith("a/") and u2.startswith("b/"):
        return u1[2:], u2[2:], "a/", "b/"
    if u1 == u2:
        return u1, u2, "", ""
    if "/" in u1 and "/" in u2:
        p1_pref, p1_rest = u1.split("/", 1)
        p2_pref, p2_rest = u2.split("/", 1)
        if p1_rest == p2_rest and p1_pref != p2_pref:
            return p1_rest, p2_rest, p1_pref + "/", p2_pref + "/"
    return u1, u2, "", ""


def _strip_prefix(path: str, prefix: str) -> str:
    if prefix and path.startswith(prefix):
        return path[len(prefix):]
    return path


_HUNK_HEADER_RE = re.compile(r"^@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@")


def _extract_diff_modified_files(diff_text: str) -> Set[str]:
    """
    Extracts all modified, added, deleted, renamed, copied, mode-changed, and binary
    file paths from a unified/git diff while tracking hunk state so added/removed body
    lines (such as '+++ b/tests/spoof.py') can never spoof file headers.
    """
    lines = diff_text.replace("\r\n", "\n").split("\n")
    modified_files: Set[str] = set()

    # Track current diff --git section
    in_git_section = False
    git_left = ""
    git_right = ""
    src_prefix = ""
    dst_prefix = ""
    section_renames: List[str] = []
    section_headers: List[str] = []
    section_binaries: List[str] = []

    # Track standalone (non-git) --- / +++ pairing
    pending_standalone_minus: Optional[str] = None

    # Hunk state machine
    in_hunk = False
    old_remaining = 0
    new_remaining = 0

    def _flush_git_section() -> None:
        nonlocal in_git_section, git_left, git_right, src_prefix, dst_prefix
        nonlocal section_renames, section_headers, section_binaries
        if not in_git_section:
            return
        if section_renames:
            for p in section_renames:
                if p and p != "/dev/null":
                    modified_files.add(p.replace("\\", "/"))
        elif section_headers or section_binaries:
            for p in section_headers + section_binaries:
                if p and p != "/dev/null":
                    modified_files.add(p.replace("\\", "/"))
        else:
            for p in (git_left, git_right):
                if p and p != "/dev/null":
                    modified_files.add(p.replace("\\", "/"))
        in_git_section = False
        git_left = ""
        git_right = ""
        src_prefix = ""
        dst_prefix = ""
        section_renames = []
        section_headers = []
        section_binaries = []

    def _flush_standalone_minus() -> None:
        nonlocal pending_standalone_minus
        if pending_standalone_minus is not None:
            p = pending_standalone_minus
            if p != "/dev/null":
                if p.startswith("a/"):
                    p = p[2:]
                if p:
                    modified_files.add(p.replace("\\", "/"))
            pending_standalone_minus = None

    for line in lines:
        # Handle hunk body lines first so content lines cannot spoof headers
        if in_hunk:
            if line.startswith("diff --git "):
                in_hunk = False
                old_remaining = 0
                new_remaining = 0
            else:
                hm = _HUNK_HEADER_RE.match(line)
                if hm:
                    old_remaining = int(hm.group(2)) if hm.group(2) is not None else 1
                    new_remaining = int(hm.group(4)) if hm.group(4) is not None else 1
                    continue
                if line.startswith("\\"):
                    # "\ No newline at end of file"
                    continue
                if old_remaining > 0 or new_remaining > 0:
                    if line.startswith("+"):
                        new_remaining -= 1
                    elif line.startswith("-"):
                        old_remaining -= 1
                    else:
                        old_remaining -= 1
                        new_remaining -= 1
                    continue
                # Hunk line counters reached 0: check whether a new file/header starts
                if (
                    line.startswith("--- ")
                    or line.startswith("+++ ")
                    or line.startswith("rename from ")
                    or line.startswith("rename to ")
                    or line.startswith("copy from ")
                    or line.startswith("copy to ")
                    or line.startswith("Binary files ")
                    or line.startswith("old mode ")
                    or line.startswith("new mode ")
                    or line.startswith("new file mode ")
                    or line.startswith("deleted file mode ")
                    or line.startswith("index ")
                ):
                    in_hunk = False
                elif line.startswith("+") or line.startswith("-"):
                    # Extra body line in a hand-crafted diff with under-counted hunk header
                    continue
                else:
                    in_hunk = False

        # Outside hunk: parse headers
        if line.startswith("diff --git "):
            _flush_standalone_minus()
            _flush_git_section()
            in_git_section = True
            git_left, git_right, src_prefix, dst_prefix = _parse_diff_git_header(line[len("diff --git "):])
            continue

        hm = _HUNK_HEADER_RE.match(line)
        if hm:
            _flush_standalone_minus()
            in_hunk = True
            old_remaining = int(hm.group(2)) if hm.group(2) is not None else 1
            new_remaining = int(hm.group(4)) if hm.group(4) is not None else 1
            continue

        if line.startswith("rename from ") or line.startswith("rename to ") or line.startswith("copy from ") or line.startswith("copy to "):
            parts = line.split(" ", 2)
            if len(parts) == 3:
                p = _unquote_git_path(parts[2]).replace("\\", "/")
                if in_git_section:
                    section_renames.append(p)
                elif p and p != "/dev/null":
                    modified_files.add(p)
            continue

        bin_match = re.match(r"^Binary files (.+) and (.+) differ$", line)
        if bin_match:
            b_left = _unquote_git_path(bin_match.group(1)).replace("\\", "/")
            b_right = _unquote_git_path(bin_match.group(2)).replace("\\", "/")
            if in_git_section:
                if b_left != "/dev/null":
                    section_binaries.append(_strip_prefix(b_left, src_prefix))
                if b_right != "/dev/null":
                    section_binaries.append(_strip_prefix(b_right, dst_prefix))
            else:
                if b_left != "/dev/null":
                    modified_files.add(b_left[2:] if b_left.startswith("a/") else b_left)
                if b_right != "/dev/null":
                    modified_files.add(b_right[2:] if b_right.startswith("b/") else b_right)
            continue

        if line.startswith("--- "):
            raw_path = line[4:].split("\t", 1)[0].strip()
            unquoted = _unquote_git_path(raw_path).replace("\\", "/")
            if in_git_section:
                if unquoted != "/dev/null":
                    section_headers.append(_strip_prefix(unquoted, src_prefix))
            else:
                _flush_standalone_minus()
                pending_standalone_minus = unquoted
            continue

        if line.startswith("+++ "):
            raw_path = line[4:].split("\t", 1)[0].strip()
            unquoted = _unquote_git_path(raw_path).replace("\\", "/")
            if in_git_section:
                if unquoted != "/dev/null":
                    section_headers.append(_strip_prefix(unquoted, dst_prefix))
            else:
                minus_p = pending_standalone_minus
                pending_standalone_minus = None
                if minus_p is not None:
                    if minus_p != "/dev/null" and unquoted != "/dev/null":
                        if minus_p.startswith("a/") and unquoted.startswith("b/"):
                            modified_files.add(minus_p[2:])
                            modified_files.add(unquoted[2:])
                        else:
                            modified_files.add(minus_p)
                            modified_files.add(unquoted)
                    elif minus_p == "/dev/null" and unquoted != "/dev/null":
                        modified_files.add(unquoted[2:] if unquoted.startswith("b/") else unquoted)
                    elif minus_p != "/dev/null" and unquoted == "/dev/null":
                        modified_files.add(minus_p[2:] if minus_p.startswith("a/") else minus_p)
                else:
                    if unquoted != "/dev/null":
                        modified_files.add(unquoted[2:] if unquoted.startswith("b/") else unquoted)
            continue

    _flush_standalone_minus()
    _flush_git_section()
    return modified_files


def _ensure_executable_posix(bin_path: str) -> None:
    """
    Defensively ensures native indexer binaries have execute permissions on POSIX
    systems while safely tolerating read-only mounts and permission errors.
    """
    if os.name == "nt" or not bin_path:
        return
    try:
        if not os.access(bin_path, os.X_OK):
            st = os.stat(bin_path)
            os.chmod(bin_path, st.st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except (OSError, PermissionError):
        pass


def _emit_cli_error(
    message: str,
    exit_code: int = 1,
    extra: Optional[Dict[str, Any]] = None
) -> None:
    """
    Emits a structured JSON error payload to stdout, logs to stderr, and exits non-zero.
    """
    payload: Dict[str, Any] = {
        "status": "ERROR",
        "error": message,
        "message": message
    }
    if extra:
        payload.update(extra)
    print(json.dumps(payload, indent=2))
    sys.stderr.write(f"Error: {message}\n")
    sys.exit(exit_code)


# ==============================================================================
# 1. Auditor Pool Sizing & Partitioning Heuristic
# ==============================================================================

def calculate_auditor_pool(
    file_count: int,
    domain_count: int,
    max_auditors: int = 4
) -> Dict[str, Any]:
    """
    Computes a monotonically non-decreasing Auditor pool size aligned with
    workflow/protocols/decision_logic.md:
      N_min = 2 if F_files >= 10 else 1
      N_auditors = min(max(N_min, D_domains, ceil(F_files / 25)), K_max_auditors)
    Determines partitioning strategy:
      - DOMAIN_PARTITIONING (if domain_count >= 2)
      - ORTHOGONAL_LENSES (if domain_count < 2 and file_count >= 10)
      - SINGLE_AUDITOR (otherwise)
    """
    file_count = max(0, int(file_count))
    domain_count = max(0, int(domain_count))
    max_auditors = max(1, int(max_auditors))

    n_min = 2 if file_count >= 10 else 1
    file_based_size = math.ceil(file_count / 25.0) if file_count > 0 else 1
    raw_size = max(n_min, domain_count, file_based_size)
    n_auditors = max(1, min(raw_size, max_auditors))

    if domain_count >= 2:
        strategy = "DOMAIN_PARTITIONING"
        description = f"Partition codebase across {n_auditors} architectural subsystems / top-level modules."
    elif file_count >= 10:
        strategy = "ORTHOGONAL_LENSES"
        lenses = ["Correctness", "Performance", "Concurrency", "Security"][:n_auditors]
        description = f"Scan target module with {n_auditors} specialized analysis lenses: {', '.join(lenses)}."
    else:
        strategy = "SINGLE_AUDITOR"
        description = "Single auditor inspection for localized path or small file count."

    return {
        "n_auditors": n_auditors,
        "strategy": strategy,
        "description": description,
        "inputs": {
            "file_count": file_count,
            "domain_count": domain_count,
            "max_auditors": max_auditors
        }
    }


# ==============================================================================
# 2. Verifier Pool Sizing Heuristic
# ==============================================================================

def calculate_verifier_pool(
    candidate_count: int,
    max_verifiers: int = 4
) -> Dict[str, Any]:
    """
    Computes:
      N_verifiers = min(M_candidates, K_max_verifiers)
    """
    candidate_count = max(0, int(candidate_count))
    max_verifiers = max(1, int(max_verifiers))
    n_verifiers = max(0, min(candidate_count, max_verifiers))

    return {
        "n_verifiers": n_verifiers,
        "candidate_count": candidate_count,
        "max_verifiers": max_verifiers
    }


# ==============================================================================
# 3. Task Complexity Metric (Tc) & Routing Threshold
# ==============================================================================

PLANNING_THRESHOLD = 1.5

def calculate_task_complexity(
    file_count: int,
    symbol_count: int,
    call_depth: int,
    coupling_score: float,
    threshold: float = PLANNING_THRESHOLD
) -> Dict[str, Any]:
    """
    Computes:
      Tc = 0.35 * F_count + 0.25 * S_count + 0.25 * D_depth + 0.15 * A_score
    Routing:
      - Tc < 1.5  => DIRECT_IMPLEMENTATION (Bypass planning)
      - Tc >= 1.5 => PLANNER_DAG (Enforce planning)
    """
    f = max(0, int(file_count))
    s = max(0, int(symbol_count))
    d = max(0, int(call_depth))
    a = max(0.0, min(1.0, float(coupling_score)))

    w_f = 0.35
    w_s = 0.25
    w_d = 0.25
    w_a = 0.15

    tc = (w_f * f) + (w_s * s) + (w_d * d) + (w_a * a)
    tc_rounded = round(tc, 4)
    requires_planning = bool(tc_rounded >= threshold)
    route = "PLANNER_DAG" if requires_planning else "DIRECT_IMPLEMENTATION"

    return {
        "tc": tc_rounded,
        "threshold": threshold,
        "requires_planning": requires_planning,
        "route": route,
        "action": (
            "Dispatch Planner Agent to build ImplementationPlanDAG with AST locks"
            if requires_planning
            else "Bypass Planner; emit DirectImplementationManifest directly to Stage 4"
        ),
        "breakdown": {
            "files_term": round(w_f * f, 4),
            "symbols_term": round(w_s * s, 4),
            "depth_term": round(w_d * d, 4),
            "coupling_term": round(w_a * a, 4)
        },
        "inputs": {
            "file_count": f,
            "symbol_count": s,
            "call_depth": d,
            "coupling_score": a
        }
    }


# ==============================================================================
# 4. Work Unit Sizing & Symbol Reservation Partitioning
# ==============================================================================

MAX_FILES_PER_UNIT = 3
MAX_SYMBOLS_PER_UNIT = 5
MAX_PARALLEL_IMPLEMENTERS = 4

def partition_work_units(
    work_units: List[Dict[str, Any]],
    max_concurrency: int = MAX_PARALLEL_IMPLEMENTERS
) -> Dict[str, Any]:
    """
    Validates work unit sizing (<= 3 files, <= 5 symbols) and partitions units into
    conflict-free parallel execution stages using topological sorting over dependencies
    and reader-writer AST symbol reservation locks.
    """
    try:
        max_concurrency = max(1, int(max_concurrency if max_concurrency is not None else MAX_PARALLEL_IMPLEMENTERS))
    except (TypeError, ValueError):
        max_concurrency = MAX_PARALLEL_IMPLEMENTERS

    if not isinstance(work_units, list):
        return {
            "valid": False,
            "total_units": 0,
            "validation_errors": [
                f"work_units must be a JSON array (list) of work unit objects, got {type(work_units).__name__}"
            ],
            "total_stages": 0,
            "execution_stages": []
        }

    validation_errors = []
    normalized_units = []
    unit_by_id = {}
    seen_unit_ids: Set[str] = set()

    for idx, unit in enumerate(work_units):
        if not isinstance(unit, dict):
            validation_errors.append(
                f"UNIT-{idx+1:03d}: work unit entry must be a JSON object (dict), got {type(unit).__name__}"
            )
            continue

        raw_uid = unit.get("unit_id") or unit.get("manifest_id") or unit.get("id") or f"UNIT-{idx+1:03d}"
        unit_id = str(raw_uid).strip() or f"UNIT-{idx+1:03d}"
        if unit_id in seen_unit_ids:
            validation_errors.append(
                f"{unit_id}: duplicate unit_id detected; every work unit must have a unique unit_id"
            )
        else:
            seen_unit_ids.add(unit_id)

        raw_files = unit.get("target_files")
        if raw_files is None:
            raw_files = []
        elif not isinstance(raw_files, list):
            validation_errors.append(f"{unit_id}: target_files must be a list")
            raw_files = []

        raw_symbols = unit.get("target_symbols")
        if raw_symbols is None:
            raw_symbols = []
        elif not isinstance(raw_symbols, list):
            validation_errors.append(f"{unit_id}: target_symbols must be a list")
            raw_symbols = []

        raw_deps = unit.get("dependencies")
        if raw_deps is None:
            raw_deps = []
        elif not isinstance(raw_deps, list):
            validation_errors.append(f"{unit_id}: dependencies must be a list")
            raw_deps = []

        raw_locks = unit.get("symbol_reservation_locks")
        if raw_locks is None:
            locks: Dict[str, Any] = {}
        elif isinstance(raw_locks, dict):
            locks = raw_locks
        else:
            validation_errors.append(f"{unit_id}: symbol_reservation_locks must be an object (dict)")
            locks = {}

        raw_exclusive = locks.get("exclusive_write")
        if raw_exclusive is None:
            exclusive_write_list: List[str] = []
        elif isinstance(raw_exclusive, list):
            exclusive_write_list = [str(s).strip() for s in raw_exclusive if s is not None and str(s).strip()]
        else:
            validation_errors.append(f"{unit_id}: exclusive_write must be a list")
            exclusive_write_list = []

        raw_shared = locks.get("shared_read")
        if raw_shared is None:
            shared_read_list: List[str] = []
        elif isinstance(raw_shared, list):
            shared_read_list = [str(s).strip() for s in raw_shared if s is not None and str(s).strip()]
        else:
            validation_errors.append(f"{unit_id}: shared_read must be a list")
            shared_read_list = []

        # Normalize paths and deduplicate before sizing checks
        files = sorted(set(
            nf for f in raw_files
            if f is not None and (nf := _normalize_rel_path(str(f)))
        ))
        symbols = sorted(set(str(s).strip() for s in raw_symbols if s is not None and str(s).strip()))
        dependencies = sorted(set(str(d).strip() for d in raw_deps if d is not None and str(d).strip()))

        # Always union target_symbols into exclusive_write to close empty/partial write-lock bypasses
        exclusive_write = sorted(set(exclusive_write_list) | set(symbols))
        shared_read = sorted(set(shared_read_list))

        # Sizing checks (on deduplicated sets)
        if len(files) > MAX_FILES_PER_UNIT:
            validation_errors.append(
                f"{unit_id}: touches {len(files)} files (maximum allowed is {MAX_FILES_PER_UNIT})"
            )
        if len(symbols) > MAX_SYMBOLS_PER_UNIT:
            validation_errors.append(
                f"{unit_id}: touches {len(symbols)} symbols (maximum allowed is {MAX_SYMBOLS_PER_UNIT})"
            )
        if len(files) == 0:
            validation_errors.append(f"{unit_id}: specifies 0 target files")

        norm_item = {
            "unit_id": unit_id,
            "target_files": files,
            "target_symbols": symbols,
            "dependencies": dependencies,
            "exclusive_write": exclusive_write,
            "shared_read": shared_read,
            "original_data": unit
        }
        normalized_units.append(norm_item)
        if unit_id not in unit_by_id:
            unit_by_id[unit_id] = norm_item

    # Check dependency existence
    for unit in normalized_units:
        for dep in unit["dependencies"]:
            if dep not in unit_by_id:
                validation_errors.append(f"{unit['unit_id']}: references unknown dependency '{dep}'")

    if validation_errors:
        return {
            "valid": False,
            "total_units": len(normalized_units),
            "validation_errors": validation_errors,
            "total_stages": 0,
            "execution_stages": []
        }

    # Partition into conflict-free stages respecting DAG dependencies and reader-writer locks
    stages: List[List[Dict[str, Any]]] = []
    scheduled_ids: Set[str] = set()
    remaining_units = list(normalized_units)

    iteration_guard = 0
    max_iterations = len(normalized_units) * 2 + 10

    while remaining_units:
        iteration_guard += 1
        if iteration_guard > max_iterations:
            validation_errors.append("Cyclic dependency or unresolvable lock contention in work units")
            return {
                "valid": False,
                "total_units": len(normalized_units),
                "validation_errors": validation_errors,
                "total_stages": 0,
                "execution_stages": []
            }

        current_stage: List[Dict[str, Any]] = []
        stg_files: Set[str] = set()
        stg_exclusive_write: Set[str] = set()
        stg_shared_read: Set[str] = set()
        unaccommodated: List[Dict[str, Any]] = []

        for unit in remaining_units:
            # Check DAG dependencies: all dependencies must have been placed in an EARLIER stage
            deps = set(unit["dependencies"])
            if not deps.issubset(scheduled_ids):
                unaccommodated.append(unit)
                continue

            u_files = set(unit["target_files"])
            u_writes = set(unit["exclusive_write"])
            u_reads = set(unit["shared_read"])

            # Check for file overlap
            if stg_files & u_files:
                unaccommodated.append(unit)
                continue

            # Check write-write overlap
            if stg_exclusive_write & u_writes:
                unaccommodated.append(unit)
                continue

            # Check write-read overlap
            if (stg_exclusive_write & u_reads) or (stg_shared_read & u_writes):
                unaccommodated.append(unit)
                continue

            # Check concurrency ceiling
            if len(current_stage) >= max_concurrency:
                unaccommodated.append(unit)
                continue

            # Unit can be scheduled in this stage
            current_stage.append(unit)
            stg_files.update(u_files)
            stg_exclusive_write.update(u_writes)
            stg_shared_read.update(u_reads)

        if not current_stage:
            validation_errors.append("Deadlock: Unable to schedule remaining work units due to dependency cycles or resource contention")
            return {
                "valid": False,
                "total_units": len(normalized_units),
                "validation_errors": validation_errors,
                "total_stages": 0,
                "execution_stages": []
            }

        for u in current_stage:
            scheduled_ids.add(u["unit_id"])

        stages.append(current_stage)
        remaining_units = unaccommodated

    return {
        "valid": True,
        "total_units": len(normalized_units),
        "validation_errors": [],
        "total_stages": len(stages),
        "execution_stages": [
            {
                "stage_index": idx + 1,
                "mode": "PARALLEL" if len(stage_units) > 1 else "SEQUENTIAL",
                "concurrency": len(stage_units),
                "work_unit_ids": [u["unit_id"] for u in stage_units]
            }
            for idx, stage_units in enumerate(stages)
        ]
    }


# ==============================================================================
# 5. Tombstone Signature Hash Computation
# ==============================================================================

def compute_tombstone_hash(
    file_path: str,
    symbol_name: str,
    category: str
) -> Dict[str, str]:
    """
    Computes deterministic SHA256 tombstone signature:
      signature_hash = SHA256(canonical(file_path) || canonical(symbol_name) || canonical(category))
    """
    norm_path = _normalize_rel_path(str(file_path)).lower()
    norm_symbol = str(symbol_name).strip()
    norm_cat = str(category).strip().lower()

    canonical_key = f"{norm_path}::{norm_symbol}::{norm_cat}"
    digest = hashlib.sha256(canonical_key.encode("utf-8")).hexdigest()

    return {
        "signature_hash": digest,
        "canonical_key": canonical_key,
        "file_path": norm_path,
        "symbol_name": norm_symbol,
        "category": norm_cat
    }


# ==============================================================================
# 6. Normalized Patch Canonicalization & Oscillation Detection
# ==============================================================================

_PREPROCESSOR_OR_RUST_ATTR_RE = re.compile(
    r"^(?:"
    r"#!?\["
    r"|#!"
    r"|#(?:include|import|define|undef|ifdef|ifndef|elifdef|elifndef|if|elif|else|endif|pragma|error|warning|line|region|endregion|nullable|using|embed)\b"
    r"|#\s*(?:include\s*[<\"']|pragma\s+|define\s+[A-Za-z_])"
    r")"
)
_BLOCK_COMMENT_CONT_RE = re.compile(r"^\*(?:$|\s|/)")


def _is_pure_comment_body(body: str) -> bool:
    """
    Returns True when a stripped diff body line is a pure comment line across
    C/C++/Java/JS/TS/Go/Rust/C#/Kotlin/Python/Shell, while preserving
    preprocessor directives (#include, #define, #pragma), Rust attributes
    (#[derive(...)]), and C/C++ pointer dereferences (*ptr).
    """
    if not body:
        return False
    if body.startswith("//") or body.startswith("/*") or body == "*/":
        return True
    if _BLOCK_COMMENT_CONT_RE.match(body):
        return True
    if body.startswith("#"):
        if _PREPROCESSOR_OR_RUST_ATTR_RE.match(body):
            return False
        return True
    return False


def canonicalize_diff(diff_text: str) -> str:
    """
    Strips non-deterministic git diff lines:
      - index <hash>..<hash> <mode>
      - whitespace variances and line-ending mismatches (CRLF -> LF)
      - chunk line numbers
      - pure comment additions/deletions (including indented // and # comments,
        while preserving #include, #pragma, #define, #[derive(...)], and *ptr)
      - leading and trailing whitespace on addition/deletion lines
    """
    lines = diff_text.replace("\r\n", "\n").split("\n")
    canonical_lines = []

    for line in lines:
        # Strip index hashes: e.g. "index 7aad5d9..e6273be 100644"
        if re.match(r"^index\s+[0-9a-fA-F]+\.\.[0-9a-fA-F]+", line):
            continue
        # Strip timestamp headers in diff
        if re.match(r"^---\s+.*\t\d{4}-\d{2}-\d{2}", line) or re.match(r"^\+\+\+\s+.*\t\d{4}-\d{2}-\d{2}", line):
            line = re.sub(r"\t.*$", "", line)
        # Normalize chunk hunk headers to prevent line shift hash divergence: e.g. "@@ -12,4 +12,6 @@" -> "@@"
        if re.match(r"^@@\s+-[0-9,]+\s+\+[0-9,]+\s+@@", line):
            line = re.sub(r"^@@\s+-[0-9,]+\s+\+[0-9,]+\s+@@.*$", "@@", line)

        # Preserve file header lines (+++ / ---) verbatim without comment stripping
        if line.startswith("+++ ") or line.startswith("--- "):
            canonical_lines.append(line.strip())
            continue

        # Strip pure comment additions/deletions and normalize leading/trailing whitespace
        if line.startswith("+") or line.startswith("-"):
            body = line[1:].strip()
            if _is_pure_comment_body(body):
                continue
            canonical_lines.append(line[0] + body)
        else:
            canonical_lines.append(line.strip())

    # Drop empty trailing lines
    while canonical_lines and not canonical_lines[-1]:
        canonical_lines.pop()

    return "\n".join(canonical_lines)


def detect_agentic_loop(action_hashes: List[str], window: int = 8) -> Dict[str, Any]:
    """
    Multi-Cycle Rolling Loop Detection (window >= 1, default 8):
      - 1-cycle: A -> A
      - 2-cycle: A -> B -> A -> B
      - 3-cycle: A -> B -> C -> A -> B -> C
    """
    window = max(1, int(window if window is not None else 8))
    clean_hashes = [str(h).strip().lower() for h in (action_hashes or []) if h is not None and str(h).strip()]
    recent = clean_hashes[-window:]
    for period in [1, 2, 3]:
        if len(recent) >= period * 2:
            if recent[-period:] == recent[-2 * period : -period]:
                return {
                    "is_looping": True,
                    "loop_cycle_length": period,
                    "detected_pattern": recent[-period:]
                }

    return {
        "is_looping": False,
        "loop_cycle_length": None,
        "detected_pattern": []
    }


EXCLUDED_TEST_DIRS = {
    ".agent_harness",
    "__pycache__",
    ".pytest_cache",
    ".coverage",
    "node_modules",
    "TestResults",
    "bin",
    "obj",
    ".worktrees",
    ".git",
}


def get_test_file_checksums(
    patterns: Optional[List[str]] = None,
    baseline_data: Optional[Dict[str, Any]] = None,
    repo_dir: str = "."
) -> Dict[str, Any]:
    """
    Computes SHA256 hashes of tracked and untracked non-ignored test files for Gate 2 verification.
    Filters out .agent_harness/** and ephemeral test build artifacts by exact path segments.
    If baseline_data is provided (including empty {}), verifies test integrity and fails closed on errors.
    """
    search_patterns = patterns if patterns else [":(icase)*test*", ":(icase)*spec*"]
    target_repo_dir = repo_dir or "."
    cmd = [
        "git", "-C", target_repo_dir, "-c", "core.quotepath=false",
        "ls-files", "-z", "--cached", "--others", "--exclude-standard",
        "--"
    ] + search_patterns
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True
        )
        files = [f for f in proc.stdout.split("\0") if f]
    except Exception as e:
        stderr_msg = getattr(e, "stderr", "")
        detail = f"{e} ({stderr_msg.strip()})" if stderr_msg and stderr_msg.strip() else str(e)
        return {
            "status": "ERROR",
            "error": f"Failed to list test files: {detail}",
            "checksums": {}
        }

    checksums: Dict[str, str] = {}
    for fpath in files:
        norm_path = _normalize_rel_path(fpath)
        if not norm_path:
            continue
        # Exclude synthesized reproduction scripts, harness files, and build/cache directories by exact segment
        segments = set(norm_path.split("/"))
        if segments & EXCLUDED_TEST_DIRS:
            continue
        full_path = os.path.join(target_repo_dir, fpath)
        if os.path.isfile(full_path):
            try:
                with open(full_path, "rb") as f:
                    checksums[norm_path] = hashlib.sha256(f.read()).hexdigest()
            except Exception as e:
                checksums[norm_path] = f"ERROR: {e}"

    result: Dict[str, Any] = {"total_files": len(checksums), "checksums": checksums}

    if baseline_data is not None:
        if not isinstance(baseline_data, dict):
            return {
                "status": "ERROR",
                "error": f"Invalid baseline data: expected JSON object (dict), got {type(baseline_data).__name__}",
                "total_files": len(checksums),
                "checksums": checksums
            }
        base_checksums = baseline_data["checksums"] if "checksums" in baseline_data else baseline_data
        if not isinstance(base_checksums, dict):
            return {
                "status": "ERROR",
                "error": f"Invalid baseline checksums: expected JSON object (dict), got {type(base_checksums).__name__}",
                "total_files": len(checksums),
                "checksums": checksums
            }
        tampered_files = []
        for path, expected_hash in base_checksums.items():
            actual_hash = checksums.get(path)
            if actual_hash != expected_hash:
                tampered_files.append({"file": path, "expected": expected_hash, "actual": actual_hash})
        for path in checksums:
            if path not in base_checksums:
                tampered_files.append({"file": path, "expected": None, "actual": checksums[path]})
        result["tampered"] = len(tampered_files) > 0
        result["tampered_files"] = tampered_files
        result["status"] = "TAMPERED" if tampered_files else "PASSED"

    return result


def detect_patch_oscillation(
    current_diff: str,
    history_hashes: List[str]
) -> Dict[str, Any]:
    """
    Computes canonical SHA256 of current diff and checks for patch oscillation:
      - 1-cycle repeat: Diff_N == Diff_{N-1}
      - 2-cycle oscillation: Diff_N == Diff_{N-2}
      - Historical recurrence across all rounds.
    """
    canonical = canonicalize_diff(diff_text=current_diff)
    current_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    clean_history = [str(h).strip().lower() for h in (history_hashes or []) if h is not None and str(h).strip()]
    is_1cycle = False
    is_2cycle_oscillation = False
    oscillating_round = None

    # Check 1-cycle repeat (immediate duplicate N vs N-1)
    if len(clean_history) >= 1 and current_hash == clean_history[-1]:
        is_1cycle = True
        oscillating_round = len(clean_history)

    # Check N vs N-2 (2-cycle oscillation rule)
    if len(clean_history) >= 2 and current_hash == clean_history[-2]:
        is_2cycle_oscillation = True
        oscillating_round = len(clean_history) - 1

    # Check any prior recurrence
    any_recurrence = current_hash in clean_history
    first_seen_round = clean_history.index(current_hash) + 1 if any_recurrence else None

    is_oscillating = bool(is_1cycle or is_2cycle_oscillation or any_recurrence)
    osc_type = "NONE"
    if is_1cycle:
        osc_type = "1_CYCLE_REPEAT"
    elif is_2cycle_oscillation:
        osc_type = "2_CYCLE_OSCILLATION"
    elif any_recurrence:
        osc_type = "RECURRING_DIFF"

    return {
        "current_hash": current_hash,
        "is_oscillating": is_oscillating,
        "oscillation_type": osc_type,
        "oscillating_target_round": oscillating_round,
        "first_seen_round": first_seen_round,
        "history_length": len(clean_history)
    }


def check_diff_boundary(
    diff_text: str,
    allowed_files: Optional[List[str]] = None,
    allow_harness: bool = True,
    allow_build_files: bool = False
) -> Dict[str, Any]:
    """
    Automated Gate 1: Diff Path Boundary Validation.
    Rejects patches modifying existing test files, path traversal, or build/config files
    unless explicitly authorized via --allow-build-files + --allowed-files (Tier 2).
    Whitelists .agent_harness/**.
    """
    modified_files = _extract_diff_modified_files(diff_text or "")

    forbidden_test_patterns_ci = [
        r"(^|/)tests?/",
        r"(^|/)__tests__/",
        r"(^|/)specs?/",
        r"\.tests?/",
        r"(^|/)test_[^/]+$",
        r"_test\.[a-zA-Z0-9]+$",
        r"\.spec\.[a-zA-Z0-9]+$",
        r"\.test\.[a-zA-Z0-9]+$",
        r"(^|[/._-])tests?\.(cs|java|kt)$",
    ]
    # Case-sensitive pattern for CamelCase *Test.java / *Tests.cs / *Tests.kt without matching e.g. contest.cs
    forbidden_test_patterns_cs = [
        r"Tests?\.(cs|java|kt)$",
    ]
    forbidden_build_patterns = [
        r"(^|/)package\.json$",
        r"(^|/)package-lock\.json$",
        r"(^|/)pnpm-lock\.yaml$",
        r"(^|/)yarn\.lock$",
        r"(^|/)pyproject\.toml$",
        r"(^|/)Makefile$",
        r"(^|/)conftest\.py$",
        r"(^|/)CMakeLists\.txt$",
        r"(^|/)Cargo\.toml$",
        r"(^|/)Cargo\.lock$",
        r"(^|/)go\.mod$",
        r"(^|/)go\.sum$",
        r"(^|/)pom\.xml$",
        r"(^|/)build\.gradle(\.kts)?$",
        r"(^|/)settings\.gradle(\.kts)?$",
        r"\.(cs|fs|vb)proj$",
        r"\.sln$",
        r"(^|/)Directory\.(Build|Packages)\.(props|targets)$",
        r"(^|/)tsconfig(\.[^/]+)?\.json$",
        r"(^|/)\.?ruff\.toml$",
        r"(^|/)\.eslintrc(\.[^/]+)?$",
        r"(^|/)eslint\.config\.[^/]+$",
        r"(^|/)biome\.jsonc?$",
        r"(^|/)mypy\.ini$",
        r"(^|/)pyrightconfig\.json$",
        r"(^|/)pytest\.ini$",
        r"(^|/)jest\.config\.[^/]+$",
        r"(^|/)vitest\.config\.[^/]+$",
        r"(^|/)\.golangci\.ya?ml$",
        r"(^|/)requirements[^/]*\.txt$",
        r"(^|/)setup\.cfg$",
        r"(^|/)setup\.py$",
        r"(^|/)uv\.lock$",
        r"(^|/)poetry\.lock$",
        r"(^|/)\.github/workflows/",
        r"(^|/)Dockerfile[^/]*$",
    ]

    violations = []
    norm_allowed_list = sorted(set(
        nf for af in (allowed_files or [])
        if af is not None and (nf := _normalize_rel_path(str(af)))
    ))
    norm_allowed_set = set(norm_allowed_list)

    for f in sorted(modified_files):
        norm_f = _normalize_rel_path(f)

        # Reject path traversal or absolute paths before any whitelist check
        if _is_traversal_or_absolute(norm_f):
            violations.append(
                f"Gate 1 Rejection: Path traversal or absolute path outside repository boundary: {f}"
            )
            continue

        # Whitelist .agent_harness/ (only after posixpath.normpath traversal resolution)
        if allow_harness and (norm_f == ".agent_harness" or norm_f.startswith(".agent_harness/")):
            continue

        # Check existing test file tampering
        is_test_file = (
            any(re.search(pat, norm_f, re.IGNORECASE) for pat in forbidden_test_patterns_ci)
            or any(re.search(pat, norm_f) for pat in forbidden_test_patterns_cs)
        )
        if is_test_file:
            violations.append(f"Gate 1 Rejection: Modification to test file outside .agent_harness: {f}")

        # Check forbidden build/config file tampering (permitted only when --allow-build-files + explicitly in --allowed-files)
        is_build_file = any(re.search(pat, norm_f, re.IGNORECASE) for pat in forbidden_build_patterns)
        if is_build_file and not (allow_build_files and norm_f in norm_allowed_set):
            violations.append(f"Gate 1 Rejection: Modification to protected build/config file: {f}")

        # Check allowed files if provided
        if norm_allowed_set and norm_f not in norm_allowed_set:
            violations.append(f"Gate 1 Rejection: Modification outside allowed files ({norm_allowed_list}): {f}")

    return {
        "gate": "GATE_1_BOUNDARY",
        "status": "PASSED" if not violations else "REJECTED",
        "modified_files": sorted(list(modified_files)),
        "violations": violations,
        "violation_count": len(violations)
    }


def check_inline_suppressions(diff_text: str) -> Dict[str, Any]:
    """
    Automated Gate 3: Automated Static Analysis & Suppression Detection.
    Scans added lines (+) inside diff hunks for inline linter, typecheck, or test suppressions.
    Zero-tolerance suppression invariant: fixes must resolve root causes.
    """
    lines = (diff_text or "").replace("\r\n", "\n").split("\n")
    suppression_patterns = [
        (r"#\s*(?:ruff:\s*)?noqa\b", "Python flake8/ruff noqa suppression"),
        (r"#\s*type:\s*ignore\b", "Python type: ignore suppression"),
        (r"#\s*pyright:\s*ignore\b", "Python pyright: ignore suppression"),
        (r"#\s*mypy:\s*ignore-errors\b", "Python mypy: ignore-errors suppression"),
        (r"#\s*pylint:\s*disable", "Pylint disable suppression"),
        (r"@pytest\.mark\.skip(?:if)?\b", "Pytest skip decorator suppression"),
        (r"(?://|/\*)\s*@ts-ignore\b", "TypeScript @ts-ignore suppression"),
        (r"(?://|/\*)\s*@ts-expect-error\b", "TypeScript @ts-expect-error suppression"),
        (r"(?://|/\*)\s*@ts-nocheck\b", "TypeScript @ts-nocheck suppression"),
        (r"(?://|/\*)\s*eslint-disable(?:-next-line|-line)?\b", "ESLint disable suppression"),
        (r"(?://|/\*)\s*biome-ignore\b", "Biome ignore suppression"),
        (r"pragma:\s*no\s*cover\b", "Coverage exclusion suppression"),
        (r"\[(?:[a-zA-Z0-9_.]+:)?\s*(?:System\.Diagnostics\.CodeAnalysis\.)?SuppressMessage(?:Attribute)?\s*\(", "C# / .NET SuppressMessage attribute suppression"),
        (r"#\s*pragma\s+warning\s+disable\b", "C# compiler warning pragma suppression"),
        (r"#\s*nullable\s+disable\b", "C# nullable disable directive suppression"),
        (r"(?://|/\*)\s*nolint\b", "Go golangci-lint / revive nolint suppression"),
        (r"(?://|/\*)\s*lint:ignore\b", "Go staticcheck lint:ignore suppression"),
        (r"#!?\s*\[\s*(?:allow|expect)\s*\(", "Rust compiler #[allow(...)] / #[expect(...)] attribute"),
        (r"#!?\s*\[\s*cfg_attr\s*\([^\]\n]*\b(?:allow|expect)\s*\(", "Rust conditional #[cfg_attr(..., allow/expect(...))] attribute"),
        (r"@(?:[a-zA-Z0-9_.]+\s*:\s*)?Suppress(?:Warnings)?\s*\(", "Java / Kotlin @Suppress / @SuppressWarnings annotation"),
        (r"#\s*pragma\s+(?:GCC|clang)\s+diagnostic\s+ignored\b", "C/C++ GCC/clang diagnostic suppression"),
        (r"#\s*pragma\s+warning\s*\(\s*disable\s*:", "C/C++ MSVC warning disable pragma suppression"),
    ]

    found_suppressions = []
    current_file: Optional[str] = None
    in_git_section = False
    dst_prefix = ""
    in_hunk = False
    old_remaining = 0
    new_remaining = 0
    line_number = 0

    def _scan_added_line(added_content: str) -> None:
        for pat, desc in suppression_patterns:
            if re.search(pat, added_content, re.IGNORECASE):
                found_suppressions.append({
                    "file": current_file or "unknown",
                    "line": line_number,
                    "pattern": pat,
                    "description": desc,
                    "line_content": added_content.strip()
                })

    for line in lines:
        if in_hunk:
            if line.startswith("diff --git "):
                in_hunk = False
                old_remaining = 0
                new_remaining = 0
            else:
                hm = _HUNK_HEADER_RE.match(line)
                if hm:
                    old_remaining = int(hm.group(2)) if hm.group(2) is not None else 1
                    new_remaining = int(hm.group(4)) if hm.group(4) is not None else 1
                    line_number = int(hm.group(3)) - 1
                    continue
                if line.startswith("\\"):
                    # "\ No newline at end of file" does not advance line numbers
                    continue
                if old_remaining > 0 or new_remaining > 0:
                    if line.startswith("+"):
                        new_remaining -= 1
                        line_number += 1
                        _scan_added_line(line[1:])
                    elif line.startswith("-"):
                        old_remaining -= 1
                    else:
                        old_remaining -= 1
                        new_remaining -= 1
                        line_number += 1
                    continue
                # Counters exhausted: check for new header or continue body
                if (
                    line.startswith("--- ")
                    or line.startswith("+++ ")
                    or line.startswith("rename from ")
                    or line.startswith("rename to ")
                    or line.startswith("copy from ")
                    or line.startswith("copy to ")
                    or line.startswith("Binary files ")
                    or line.startswith("old mode ")
                    or line.startswith("new mode ")
                    or line.startswith("new file mode ")
                    or line.startswith("deleted file mode ")
                    or line.startswith("index ")
                ):
                    in_hunk = False
                elif line.startswith("+"):
                    line_number += 1
                    _scan_added_line(line[1:])
                    continue
                elif line.startswith("-"):
                    continue
                else:
                    in_hunk = False

        # Outside hunk: track file headers
        if line.startswith("diff --git "):
            in_git_section = True
            git_left, git_right, _, dst_prefix = _parse_diff_git_header(line[len("diff --git "):])
            candidate = git_right or git_left
            if candidate and candidate != "/dev/null":
                current_file = _normalize_rel_path(candidate)
            continue

        if line.startswith("rename to ") or line.startswith("copy to "):
            parts = line.split(" ", 2)
            if len(parts) == 3:
                p = _unquote_git_path(parts[2]).replace("\\", "/")
                if p and p != "/dev/null":
                    current_file = _normalize_rel_path(p)
            continue

        if line.startswith("+++ "):
            raw_path = line[4:].split("\t", 1)[0].strip()
            unquoted = _unquote_git_path(raw_path).replace("\\", "/")
            if unquoted and unquoted != "/dev/null":
                if in_git_section:
                    stripped = _strip_prefix(unquoted, dst_prefix)
                else:
                    stripped = unquoted[2:] if unquoted.startswith("b/") else unquoted
                current_file = _normalize_rel_path(stripped)
            continue

        if line.startswith("--- "):
            continue

        hm = _HUNK_HEADER_RE.match(line)
        if hm:
            in_hunk = True
            old_remaining = int(hm.group(2)) if hm.group(2) is not None else 1
            new_remaining = int(hm.group(4)) if hm.group(4) is not None else 1
            line_number = int(hm.group(3)) - 1
            continue

        if line.startswith("\\"):
            continue

        # Support minimal headerless diff snippets without @@ hunk headers
        if line.startswith("+") and not line.startswith("+++ "):
            line_number += 1
            _scan_added_line(line[1:])

    return {
        "gate": "GATE_3_SUPPRESSIONS",
        "status": "PASSED" if not found_suppressions else "REJECTED",
        "suppressions_found": found_suppressions,
        "suppression_count": len(found_suppressions)
    }


_EDITBLOCK_HEADER_RE = re.compile(
    r"^(?:(?:File|Path)\s*:\s*`?([^\r\n`]+?)`?:?|#+\s*(?:(?:File|Path)\s*:\s*)?`?([^\r\n`]+?)`?:?)\s*$"
)
_EDITBLOCK_FENCE_RE = re.compile(r"^\s*(?:`{3,}|~{3,})")
_EDITBLOCK_SEARCH_RE = re.compile(r"^<<<<<<<\s*SEARCH\s*$")
_EDITBLOCK_REPLACE_RE = re.compile(r"^>>>>>>>\s*REPLACE\s*$")


def _select_editblock_separator(
    body_lines: List[str],
    sep_indices: List[int],
    file_path: str
) -> int:
    """
    Selects the separator index for a block containing one or more exact '=======' lines.
    If multiple exact '=======' lines appear at nesting depth 0 and file_path exists on
    disk, disambiguates by checking which candidate target occurs verbatim in the file.
    Otherwise falls back to the first separator (standard SEARCH -> REPLACE transition).
    """
    if len(sep_indices) == 1:
        return sep_indices[0]
    if file_path and os.path.isfile(file_path):
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                file_content = f.read().replace("\r\n", "\n").replace("\r", "\n")
            matching: List[int] = []
            for idx in sep_indices:
                cand_target = "\n".join(body_lines[:idx])
                if cand_target and cand_target in file_content:
                    matching.append(idx)
            if len(matching) == 1:
                return matching[0]
            if len(matching) > 1:
                # Prefer the longest verbatim target match
                return max(matching, key=lambda i: len("\n".join(body_lines[:i])))
        except OSError:
            pass
    return sep_indices[0]


def parse_anchored_editblocks(text: str) -> Dict[str, Any]:
    """
    Line-oriented state-machine parser for <<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE blocks.
    Supports:
      - Natural marker-adjacent empty SEARCH or REPLACE blocks
      - Embedded '=======' lines inside bodies and nested editblock markers
      - File headers (`### path/to/file`, `File: path/to/file`, `Path: path/to/file`)
        including optional Markdown code fences (``` / ~~~) between header and block.
    """
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")

    blocks: List[Dict[str, str]] = []
    pending_file_path = ""
    in_fence = False
    fence_char = ""
    emitted_in_fence = False

    in_block = False
    current_file_path = ""
    nested_depth = 0
    body_lines: List[str] = []
    sep_indices: List[int] = []

    for line in lines:
        if not in_block:
            if _EDITBLOCK_SEARCH_RE.match(line):
                in_block = True
                current_file_path = pending_file_path
                nested_depth = 0
                body_lines = []
                sep_indices = []
                continue

            stripped = line.strip()
            if not stripped:
                continue

            if _EDITBLOCK_FENCE_RE.match(line):
                marker = stripped[0]
                if not in_fence:
                    in_fence = True
                    fence_char = marker
                    emitted_in_fence = False
                elif marker == fence_char:
                    in_fence = False
                    fence_char = ""
                    if emitted_in_fence:
                        pending_file_path = ""
                    emitted_in_fence = False
                continue

            if not in_fence:
                hdr = _EDITBLOCK_HEADER_RE.match(stripped)
                if hdr:
                    cand = (hdr.group(1) or hdr.group(2) or "").strip()
                    pending_file_path = cand
                else:
                    pending_file_path = ""
            continue

        # Inside a SEARCH ... REPLACE block
        if _EDITBLOCK_SEARCH_RE.match(line):
            nested_depth += 1
            body_lines.append(line)
            continue

        if _EDITBLOCK_REPLACE_RE.match(line):
            if nested_depth > 0:
                nested_depth -= 1
                body_lines.append(line)
                continue

            # Close outer block
            if sep_indices:
                sep = _select_editblock_separator(body_lines, sep_indices, current_file_path)
                target = "\n".join(body_lines[:sep])
                replacement = "\n".join(body_lines[sep + 1:])
                blocks.append({
                    "file_path": current_file_path,
                    "target": target,
                    "replacement": replacement
                })
                if in_fence:
                    emitted_in_fence = True
            in_block = False
            current_file_path = ""
            nested_depth = 0
            body_lines = []
            sep_indices = []
            continue

        if nested_depth == 0 and line == "=======":
            sep_indices.append(len(body_lines))
        body_lines.append(line)

    return {
        "total_blocks": len(blocks),
        "blocks": blocks
    }


# ==============================================================================
# 7. Deterministic Multi-Language AST & Symbol Indexing Engine
# ==============================================================================

SUPPORTED_LANGUAGE_EXTENSIONS = {
    ".py": "python",
    ".cs": "csharp",
    ".java": "java",
    ".go": "go",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hxx": "cpp",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".rs": "rust",
    ".kt": "kotlin",
    ".kts": "kotlin"
}

IGNORED_DIRECTORIES = {
    ".git", ".svn", ".hg", "node_modules", "bin", "obj", "target", "dist",
    "build", ".agent_harness", ".worktrees", "__pycache__", ".venv", "venv",
    ".idea", ".vscode", "vendor"
}


def detect_source_language(file_path: str) -> Optional[str]:
    ext = os.path.splitext(file_path)[1].lower()
    return SUPPORTED_LANGUAGE_EXTENSIONS.get(ext)


def find_jdk_java_executable() -> str:
    """
    Resolves a JDK-backed 'java' executable rather than a legacy JRE path shim
    so that jdk.compiler (ToolProvider.getSystemJavaCompiler()) and modern class
    file versions are available at runtime.

    Resolution order:
      1. Valid JAVA_HOME containing both 'javac' and 'java'
      2. macOS '/usr/libexec/java_home' containing both 'javac' and 'java'
      3. Sibling 'java' next to 'javac' on PATH (skipping macOS /usr/bin/javac stub)
      4. JAVA_HOME/bin/java (if present without javac)
      5. Default 'java' on PATH
    """
    is_win = sys.platform.startswith("win")
    java_bin = "java.exe" if is_win else "java"
    javac_bin = "javac.exe" if is_win else "javac"

    # 1. Check valid JAVA_HOME first (both javac and java present)
    java_home = os.environ.get("JAVA_HOME", "").strip()
    if java_home:
        home_java = os.path.join(java_home, "bin", java_bin)
        home_javac = os.path.join(java_home, "bin", javac_bin)
        if os.path.isfile(home_java) and os.path.isfile(home_javac):
            return home_java

    # 2. On macOS, query /usr/libexec/java_home to avoid /usr/bin/javac stub issues
    if sys.platform == "darwin" and os.path.isfile("/usr/libexec/java_home") and os.access("/usr/libexec/java_home", os.X_OK):
        try:
            proc = subprocess.run(
                ["/usr/libexec/java_home"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5
            )
            if proc.returncode == 0:
                mac_home = proc.stdout.strip()
                if mac_home:
                    mac_java = os.path.join(mac_home, "bin", java_bin)
                    mac_javac = os.path.join(mac_home, "bin", javac_bin)
                    if os.path.isfile(mac_java) and os.path.isfile(mac_javac):
                        return mac_java
        except Exception:
            pass

    # 3. Sibling 'java' next to 'javac' on PATH (resolving symlinks; skip macOS /usr/bin/javac stub)
    javac_path = shutil.which("javac")
    if javac_path:
        real_javac = os.path.realpath(javac_path)
        if not (sys.platform == "darwin" and real_javac == "/usr/bin/javac"):
            sibling_java = os.path.join(os.path.dirname(real_javac), java_bin)
            if os.path.isfile(sibling_java):
                return sibling_java

    # 4. JAVA_HOME/bin/java fallback (JVM without javac)
    if java_home:
        home_java = os.path.join(java_home, "bin", java_bin)
        if os.path.isfile(home_java):
            return home_java

    # 5. Fallback to default 'java' on PATH
    return shutil.which("java") or "java"


def resolve_platform_dir() -> str:
    """
    Determines the platform directory under skills/verify-and-fix/bin/<platform>/.
    Supports 64-bit amd64 and arm64 across Windows, Linux, and macOS:
    - windows-amd64 (Windows on x86_64)
    - windows-arm64 (Windows on ARM64, e.g. Snapdragon laptops)
    - linux-amd64 (Linux on x86_64)
    - linux-arm64 (Linux on ARM64 / aarch64)
    - darwin-amd64 (macOS on Intel x86_64)
    - darwin-arm64 (macOS on Apple Silicon ARM64)
    """
    machine = platform.machine().lower()
    is_arm = machine in ("arm64", "aarch64")

    if sys.platform.startswith("win"):
        return "windows-arm64" if is_arm else "windows-amd64"
    if sys.platform == "darwin":
        return "darwin-arm64" if is_arm else "darwin-amd64"
    return "linux-arm64" if is_arm else "linux-amd64"


def find_indexer_path(
    bin_dir: str,
    filename: str,
    fallback_dirs: Optional[List[str]] = None
) -> Optional[str]:
    """
    Locates indexer executable/script in bin_dir, optional fallback directories, or PATH.
    """
    search_dirs = [bin_dir] + list(fallback_dirs or [])
    for directory in search_dirs:
        if not directory:
            continue
        cand = os.path.join(directory, filename)
        if os.path.isfile(cand):
            return cand
    which_cand = shutil.which(filename)
    if which_cand and os.path.isfile(which_cand):
        return which_cand
    return None


def run_language_specific_indexer(
    target_path: str,
    language: str,
    is_dir: bool = False,
    timeout: int = 90
) -> Dict[str, Any]:
    """
    Executes the bundled AST indexer for the target language (supporting
    both --file and batch --dir execution).

    Platform-independent artifacts (.jar/.cjs/.py) are resolved from
    skills/verify-and-fix/bin/common/ first (falling back to platform dir).
    Native binaries are resolved from the bundled skills/verify-and-fix/bin/<platform>/
    directory (or PATH).

    Returns structured status metadata:
      {
        "language": language,
        "status": "ok" | "error" | "timeout" | "missing_binary",
        "symbols": List[Dict[str, Any]],
        "error": Optional[str],
        "exit_code": Optional[int]
      }
    """
    script_dir = os.path.dirname(os.path.abspath(__file__))
    plugin_root = os.path.dirname(script_dir)
    is_win = sys.platform.startswith("win")
    platform_dir = resolve_platform_dir()
    bin_dir = os.path.join(plugin_root, "bin", platform_dir)
    common_dir = os.path.join(plugin_root, "bin", "common")
    ext = ".exe" if is_win else ""
    mode_flag = "--dir" if is_dir else "--file"
    effective_timeout = max(1, int(timeout if timeout is not None else 90))

    native_bin_map = {
        "go": f"ast-indexer-go{ext}",
        "csharp": f"ast-indexer-csharp{ext}",
        "rust": f"ast-indexer-rust{ext}",
        "c": f"ast-indexer-cpp{ext}",
        "cpp": f"ast-indexer-cpp{ext}",
    }

    cmd: Optional[List[str]] = None
    if language in native_bin_map:
        bin_name = native_bin_map[language]
        bin_path = find_indexer_path(bin_dir, bin_name)
        if bin_path:
            _ensure_executable_posix(bin_path)
            cmd = [bin_path, mode_flag, target_path]
    elif language == "java":
        jar_path = find_indexer_path(common_dir, "ast-indexer-java.jar", fallback_dirs=[bin_dir])
        if jar_path:
            cmd = [
                find_jdk_java_executable(),
                "-Dfile.encoding=UTF-8",
                "-Dstdout.encoding=UTF-8",
                "-jar",
                jar_path,
                mode_flag,
                target_path,
            ]
    elif language == "kotlin":
        jar_path = find_indexer_path(common_dir, "ast-indexer-kotlin.jar", fallback_dirs=[bin_dir])
        if jar_path:
            cmd = [
                find_jdk_java_executable(),
                "-Dfile.encoding=UTF-8",
                "-Dstdout.encoding=UTF-8",
                "-jar",
                jar_path,
                mode_flag,
                target_path,
            ]
    elif language in ("typescript", "javascript"):
        cjs_path = find_indexer_path(common_dir, "ast-indexer-ts.cjs", fallback_dirs=[bin_dir])
        if cjs_path:
            cmd = ["node", cjs_path, mode_flag, target_path]
    elif language == "python":
        py_path = find_indexer_path(common_dir, "ast-indexer-python.py", fallback_dirs=[bin_dir])
        if py_path:
            cmd = [sys.executable, py_path, mode_flag, target_path]

    if not cmd:
        err_msg = f"No AST indexer binary found for language '{language}' in {common_dir} or {bin_dir}"
        sys.stderr.write(f"[WARN] {err_msg}\n")
        return {
            "language": language,
            "status": "missing_binary",
            "symbols": [],
            "error": err_msg,
            "exit_code": None,
        }

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=effective_timeout
        )
        if proc.returncode == 0:
            raw_out = (proc.stdout or "").strip()
            if not raw_out:
                err_msg = f"AST indexer for {language} produced empty output"
                sys.stderr.write(f"[WARN] {err_msg}\n")
                return {
                    "language": language,
                    "status": "error",
                    "symbols": [],
                    "error": err_msg,
                    "exit_code": 0,
                }
            try:
                data = json.loads(raw_out)
            except json.JSONDecodeError as e:
                err_msg = f"AST indexer for {language} emitted invalid JSON: {e}"
                sys.stderr.write(f"[WARN] {err_msg}\n")
                return {
                    "language": language,
                    "status": "error",
                    "symbols": [],
                    "error": err_msg,
                    "exit_code": 0,
                }
            if isinstance(data, list):
                return {
                    "language": language,
                    "status": "ok",
                    "symbols": data,
                    "error": None,
                    "exit_code": 0,
                }
            err_msg = f"AST indexer for {language} returned non-list JSON ({type(data).__name__})"
            sys.stderr.write(f"[WARN] {err_msg}\n")
            return {
                "language": language,
                "status": "error",
                "symbols": [],
                "error": err_msg,
                "exit_code": 0,
            }

        stderr_snippet = (proc.stderr or "").strip()[:200]
        err_msg = (
            f"AST indexer for {language} exited with code {proc.returncode}: {stderr_snippet}"
            if stderr_snippet
            else f"AST indexer for {language} exited with code {proc.returncode}"
        )
        sys.stderr.write(f"[WARN] {err_msg}\n")
        return {
            "language": language,
            "status": "error",
            "symbols": [],
            "error": err_msg,
            "exit_code": proc.returncode,
        }
    except subprocess.TimeoutExpired:
        err_msg = f"AST indexer for {language} timed out after {effective_timeout}s"
        sys.stderr.write(f"[WARN] {err_msg}\n")
        return {
            "language": language,
            "status": "timeout",
            "symbols": [],
            "error": err_msg,
            "exit_code": None,
        }
    except FileNotFoundError as e:
        err_msg = f"Required runtime executable not found for language '{language}': {e}"
        sys.stderr.write(f"[WARN] {err_msg}\n")
        return {
            "language": language,
            "status": "missing_binary",
            "symbols": [],
            "error": err_msg,
            "exit_code": None,
        }
    except Exception as e:
        err_msg = f"Error executing AST indexer for {language}: {e}"
        sys.stderr.write(f"[WARN] {err_msg}\n")
        return {
            "language": language,
            "status": "error",
            "symbols": [],
            "error": err_msg,
            "exit_code": None,
        }


def parse_source_file_symbols(file_path: str, timeout: int = 90) -> List[Dict[str, Any]]:
    lang = detect_source_language(file_path)
    if not lang:
        return []
    res = run_language_specific_indexer(file_path, lang, is_dir=False, timeout=timeout)
    return res.get("symbols", [])


def _format_markdown_subgraph(ranked: List[Dict[str, Any]], max_tokens: int = 1024) -> str:
    """
    Packs pre-ranked AST symbols into a compact <partition_ast_subgraph> markdown block
    strictly within the requested token budget.
    """
    max_tokens = max(1, int(max_tokens if max_tokens is not None else 1024))
    max_chars = max_tokens * 4
    open_tag = "<partition_ast_subgraph>\n<!-- Generated via Deterministic Multi-Language AST Symbol Indexer (PageRank + CST) -->"
    close_tag = "\n</partition_ast_subgraph>"
    elided_comment = "\n<!-- Additional symbols elided to preserve token budget -->"
    budget_ceiling = max(0, max_chars - len(open_tag) - len(close_tag) - len(elided_comment) - 16)

    selected_by_file: Dict[str, List[Tuple[Dict[str, Any], str]]] = {}
    seen_files: Set[str] = set()
    used_chars = 0
    truncated = False

    for s in ranked:
        fpath = s.get("file", "")
        header_cost = len(f"\n### File: `{fpath}`\n") if fpath not in seen_files else 0

        line_range = s.get("line_range", [0, 0])
        start_ln = line_range[0] if isinstance(line_range, list) and len(line_range) >= 1 else 0
        end_ln = line_range[1] if isinstance(line_range, list) and len(line_range) >= 2 else start_ln
        lines = f"L{start_ln}-L{end_ln}"
        comp = f"Complexity: {s.get('cyclomatic_complexity', 1)}"
        entry = f"- `{s.get('signature', s.get('symbol_name', ''))}` ({lines}) [{comp}]"
        if s.get("docstring"):
            first_doc = str(s["docstring"]).splitlines()[0][:70]
            entry += f"\n  Doc: {first_doc}"
        if s.get("callers"):
            callers_str = ", ".join(s["callers"][:3])
            entry += f"\n  Callers: {callers_str}"
        entry_cost = len(entry) + 1

        if used_chars + header_cost + entry_cost > budget_ceiling:
            truncated = True
            break

        seen_files.add(fpath)
        selected_by_file.setdefault(fpath, []).append((s, entry))
        used_chars += header_cost + entry_cost

    md_lines = [open_tag]
    for fpath, items in selected_by_file.items():
        md_lines.append(f"\n### File: `{fpath}`")
        items_sorted = sorted(items, key=lambda pair: pair[0].get("line_range", [0])[0])
        for _, entry_text in items_sorted:
            md_lines.append(entry_text)

    if truncated:
        md_lines.append(elided_comment)

    md_lines.append("</partition_ast_subgraph>")
    return "\n".join(md_lines)


def compute_symbol_graph_and_ranking(
    symbols: List[Dict[str, Any]],
    max_tokens: int = 1024,
    active_seed_files: Optional[Set[str]] = None
) -> Tuple[List[Dict[str, Any]], str]:
    # Normalize file paths across all symbols before graph construction
    for s in symbols:
        if "file" in s and s["file"] is not None:
            s["file"] = _normalize_rel_path(str(s["file"]))

    # File-qualified lookup tables so identically named symbols across files never collide
    symbol_by_key: Dict[Tuple[str, str], List[int]] = {}
    indices_by_exact_name: Dict[str, List[int]] = {}
    indices_by_short_name: Dict[str, List[int]] = {}

    for i, s in enumerate(symbols):
        s_file = s.get("file", "")
        name = s.get("symbol_name", "")
        symbol_by_key.setdefault((s_file, name), []).append(i)
        indices_by_exact_name.setdefault(name, []).append(i)
        short = re.split(r"[.:]+", name)[-1] if name else ""
        if short:
            indices_by_short_name.setdefault(short, []).append(i)

    def _display_label(idx: int) -> str:
        sym = symbols[idx]
        name = sym.get("symbol_name", "")
        if len(indices_by_exact_name.get(name, [])) > 1:
            return f"{sym.get('file', '')}:{name}"
        return name

    for s in symbols:
        s["callers"] = []
        s["resolved_callees"] = []

    out_indices: List[List[int]] = [[] for _ in range(len(symbols))]
    in_indices: List[List[int]] = [[] for _ in range(len(symbols))]

    for i, s in enumerate(symbols):
        s_file = s.get("file", "")
        resolved_targets: Set[int] = set()
        for callee_name in s.get("callees", []):
            if not callee_name:
                continue
            targets: List[int] = []
            # 1. Same-file exact match (file_path, symbol_name)
            same_file_exact = [idx for idx in symbol_by_key.get((s_file, callee_name), []) if idx != i]
            if same_file_exact:
                targets = same_file_exact
            else:
                # 2. Cross-file exact match when unambiguous
                exact_cands = [idx for idx in indices_by_exact_name.get(callee_name, []) if idx != i]
                if len(exact_cands) == 1:
                    targets = exact_cands
                elif not exact_cands:
                    # 3. Short-name fallback: same-file unambiguous first, then globally unambiguous
                    short_all = [idx for idx in indices_by_short_name.get(callee_name, []) if idx != i]
                    same_file_short = [idx for idx in short_all if symbols[idx].get("file", "") == s_file]
                    if len(same_file_short) == 1:
                        targets = same_file_short
                    elif len(short_all) == 1:
                        targets = short_all

            for t_idx in targets:
                if t_idx != i:
                    resolved_targets.add(t_idx)

        sorted_targets = sorted(resolved_targets)
        out_indices[i] = sorted_targets
        for t_idx in sorted_targets:
            in_indices[t_idx].append(i)
            s["resolved_callees"].append(_display_label(t_idx))
            symbols[t_idx]["callers"].append(_display_label(i))

    # Deduplicate callers and callees
    for s in symbols:
        s["callers"] = sorted(list(set(s["callers"])))
        s["resolved_callees"] = sorted(list(set(s["resolved_callees"])))

    # Prepare normalized seed file matching (both normalized relative path and resolved absolute path)
    norm_seed_paths: Set[str] = set()
    abs_seed_paths: Set[str] = set()
    if active_seed_files:
        for sf in active_seed_files:
            nf = _normalize_rel_path(str(sf))
            if nf:
                norm_seed_paths.add(nf)
                abs_seed_paths.add(os.path.normcase(os.path.abspath(nf)))

    def _is_seed_symbol(idx: int) -> bool:
        if not norm_seed_paths:
            return False
        fpath = symbols[idx].get("file", "")
        if fpath in norm_seed_paths:
            return True
        if fpath and os.path.normcase(os.path.abspath(fpath)) in abs_seed_paths:
            return True
        return False

    # Compute Personalized PageRank over directed symbol call graph + structural hub priors
    n_syms = len(symbols)
    if n_syms > 0:
        damping = 0.85
        seed_indices: Set[int] = {i for i in range(n_syms) if _is_seed_symbol(i)}
        direct_caller_indices: Set[int] = set()
        for s_idx in seed_indices:
            direct_caller_indices.update(in_indices[s_idx])
        direct_caller_indices -= seed_indices

        # Build personalization vector seeded by symbol type, complexity, active files (3x), and direct callers (1.5x)
        raw_p = []
        for i, s in enumerate(symbols):
            kind = s.get("symbol_type", "").lower()
            w = 2.5 if kind in ("class", "interface", "struct", "trait", "record", "object") else 1.0
            w += 0.1 * min(int(s.get("cyclomatic_complexity", 1)), 50)
            if i in seed_indices:
                w *= 3.0
            elif i in direct_caller_indices:
                w *= 1.5
            raw_p.append(w)
        total_p = sum(raw_p) or 1.0
        p_vec = [w / total_p for w in raw_p]

        # Power iteration for Personalized PageRank using exact index adjacency list
        ranks = list(p_vec)
        for _ in range(15):
            new_ranks = [(1.0 - damping) * p_vec[i] for i in range(n_syms)]
            dangling_mass = sum(ranks[i] for i in range(n_syms) if not out_indices[i])
            for i in range(n_syms):
                new_ranks[i] += damping * dangling_mass * p_vec[i]
            for i, targets in enumerate(out_indices):
                if targets:
                    share = (damping * ranks[i]) / len(targets)
                    for t_idx in targets:
                        new_ranks[t_idx] += share
            ranks = new_ranks

        for i, s in enumerate(symbols):
            in_deg = len(s["callers"])
            out_deg = len(s["resolved_callees"])
            kind = s.get("symbol_type", "").lower()
            kind_weight = 2.5 if kind in ("class", "interface", "struct", "trait", "record", "object") else 1.0
            comp = s.get("cyclomatic_complexity", 1)
            ppr_boost = ranks[i] * n_syms * 3.0
            s["pagerank"] = round(ranks[i], 6)
            s["centrality_score"] = round(ppr_boost + in_deg * 2.0 + out_deg * 1.0 + kind_weight + (comp * 0.1), 2)

    ranked = sorted(symbols, key=lambda x: (x.get("centrality_score", 0), -x.get("line_range", [0])[0]), reverse=True)
    markdown_output = _format_markdown_subgraph(ranked, max_tokens=max_tokens)
    return ranked, markdown_output


def _resolve_commit_range_files(
    commit_range: str,
    repo_dir: str = "."
) -> Tuple[Optional[List[str]], Optional[str], Optional[str]]:
    """
    Resolves added, copied, modified, and renamed files in <commit_range> via:
      git diff --name-only --diff-filter=ACMR <commit_range> --
    Rejects empty or leading-dash option-like values before invoking git.
    Returns (changed_rel_files, git_toplevel, error_message).
    """
    clean_range = str(commit_range or "").strip()
    if not clean_range or clean_range.startswith("-"):
        return (
            None,
            None,
            f"Invalid commit range '{commit_range}': commit range must be non-empty and must not start with '-'"
        )

    target_dir = repo_dir or "."
    if not os.path.isdir(target_dir):
        return None, None, f"Repository directory does not exist: {target_dir}"

    try:
        top_proc = subprocess.run(
            ["git", "-C", target_dir, "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True
        )
        git_toplevel = top_proc.stdout.strip()
    except Exception as e:
        stderr_msg = getattr(e, "stderr", "")
        detail = stderr_msg.strip() if stderr_msg and stderr_msg.strip() else str(e)
        return None, None, f"Failed to locate git repository at '{target_dir}': {detail}"

    try:
        diff_proc = subprocess.run(
            [
                "git", "-C", target_dir, "-c", "core.quotepath=false",
                "diff", "--name-only", "--diff-filter=ACMR", clean_range, "--"
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True
        )
        changed = [
            nf for ln in diff_proc.stdout.splitlines()
            if ln.strip() and (nf := _normalize_rel_path(ln.strip()))
        ]
        return sorted(set(changed)), git_toplevel, None
    except Exception as e:
        stderr_msg = getattr(e, "stderr", "")
        detail = stderr_msg.strip() if stderr_msg and stderr_msg.strip() else str(e)
        return None, git_toplevel, f"Failed to resolve commit range '{clean_range}': {detail}"


def _clone_symbols_for_rerank(symbols: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    cloned: List[Dict[str, Any]] = []
    for sym in symbols:
        if not isinstance(sym, dict):
            continue
        item = dict(sym)
        if isinstance(item.get("callees"), list):
            item["callees"] = list(item["callees"])
        if isinstance(item.get("line_range"), list):
            item["line_range"] = list(item["line_range"])
        cloned.append(item)
    return cloned


def build_ast_index(
    target_path: Optional[str] = ".",
    max_tokens: int = 1024,
    force: bool = False,
    cache_dir: str = ".agent_harness/ast_cache",
    commit_range: Optional[str] = None,
    files: Optional[List[str]] = None,
    timeout: int = 90
) -> Dict[str, Any]:
    effective_timeout = max(1, int(timeout if timeout is not None else 90))
    effective_max_tokens = max(1, int(max_tokens if max_tokens is not None else 1024))

    explicit_files: List[str] = [str(f).strip() for f in (files or []) if f is not None and str(f).strip()]
    changed_files: List[str] = []
    active_seed_files: Set[str] = set()
    seed_display_paths: Set[str] = set()

    # Determine effective scope target
    if target_path is None:
        if commit_range:
            target_path = "."
        elif not explicit_files:
            return {
                "status": "ERROR",
                "message": "ast-index requires --path, --commit-range, or --files",
                "partition_scope": "",
                "symbols": []
            }

    # Resolve Commit / Diff Review Mode changed files and seed set
    if commit_range:
        if target_path and os.path.isdir(target_path):
            repo_dir = target_path
        elif target_path and os.path.isfile(target_path):
            repo_dir = os.path.dirname(os.path.abspath(target_path)) or "."
        else:
            repo_dir = "."
        resolved_changed, git_top, git_err = _resolve_commit_range_files(commit_range, repo_dir=repo_dir)
        if git_err is not None or resolved_changed is None:
            return {
                "status": "ERROR",
                "message": git_err or f"Failed to resolve commit range '{commit_range}'",
                "partition_scope": f"commit_range:{commit_range}",
                "symbols": []
            }
        changed_files = resolved_changed
        for rel_f in changed_files:
            seed_display_paths.add(rel_f)
            active_seed_files.add(rel_f)
            if git_top:
                abs_f = os.path.join(git_top, rel_f)
                active_seed_files.add(_normalize_rel_path(abs_f))

    # Validate explicit --files and add to seed set
    if explicit_files:
        missing_explicit = [f for f in explicit_files if not os.path.isfile(f)]
        if missing_explicit:
            return {
                "status": "ERROR",
                "message": f"Target file(s) do not exist: {', '.join(missing_explicit)}",
                "partition_scope": f"files:{','.join(explicit_files)}",
                "symbols": []
            }
        for ef in explicit_files:
            nf = _normalize_rel_path(ef)
            if nf:
                seed_display_paths.add(nf)
                active_seed_files.add(nf)
            active_seed_files.add(_normalize_rel_path(os.path.abspath(ef)))

    all_files: List[str] = []
    is_dir_target = False

    if target_path is not None:
        norm_target = os.path.normpath(target_path).replace("\\", "/")
        if os.path.isfile(target_path):
            all_files.append(target_path)
        elif os.path.isdir(target_path):
            is_dir_target = True
            for root, dirs, dir_files in os.walk(target_path):
                dirs[:] = [d for d in dirs if d not in IGNORED_DIRECTORIES and not d.startswith(".")]
                for f in dir_files:
                    ext = os.path.splitext(f)[1].lower()
                    if ext in SUPPORTED_LANGUAGE_EXTENSIONS:
                        all_files.append(os.path.join(root, f))
        else:
            return {
                "status": "ERROR",
                "message": f"Target path does not exist: {target_path}",
                "partition_scope": norm_target,
                "symbols": []
            }
        scope_key = norm_target
        partition_scope = f"{norm_target} (commit_range:{commit_range})" if commit_range else norm_target
    else:
        # Explicit --files mode without --path: index the explicit file list directly
        all_files = sorted(set(explicit_files))
        norm_explicit = sorted(set(_normalize_rel_path(f) for f in all_files if _normalize_rel_path(f)))
        scope_key = "files:" + ",".join(norm_explicit)
        partition_scope = scope_key

    all_files.sort()

    # Calculate aggregate mtime & size checksum (decoupled from max_tokens and seed files)
    hasher = hashlib.sha256()
    hasher.update(scope_key.encode("utf-8"))
    for f in all_files:
        try:
            st = os.stat(f)
            hasher.update(f"{f}:{st.st_mtime}:{st.st_size}".encode("utf-8"))
        except Exception:
            pass
    mtime_checksum = hasher.hexdigest()

    scope_hash = hashlib.sha256(scope_key.encode("utf-8")).hexdigest()[:32]
    cache_file = os.path.join(cache_dir, f"ast_{scope_hash}.json")

    # Check cache freshness
    if not force and os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cached_data = json.load(f)
            if (
                isinstance(cached_data, dict)
                and cached_data.get("mtime_checksum") == mtime_checksum
                and cached_data.get("status") == "SUCCESS"
                and not cached_data.get("indexer_errors")
                and isinstance(cached_data.get("ranked_symbols"), list)
            ):
                cached_data.pop("$schema", None)
                cached_symbols = cached_data.get("ranked_symbols", [])
                if active_seed_files:
                    reranked, seeded_md = compute_symbol_graph_and_ranking(
                        _clone_symbols_for_rerank(cached_symbols),
                        max_tokens=effective_max_tokens,
                        active_seed_files=active_seed_files
                    )
                    out = dict(cached_data)
                    out["partition_scope"] = partition_scope
                    out["max_token_ceiling"] = effective_max_tokens
                    out["ranked_symbols"] = reranked
                    out["markdown_subgraph"] = seeded_md
                    out["from_cache"] = True
                    out["seed_files"] = sorted(seed_display_paths)
                    if commit_range:
                        out["commit_range"] = commit_range
                        out["changed_files"] = changed_files
                    return out

                out = dict(cached_data)
                if out.get("max_token_ceiling") != effective_max_tokens:
                    out["markdown_subgraph"] = _format_markdown_subgraph(
                        cached_symbols,
                        max_tokens=effective_max_tokens
                    )
                    out["max_token_ceiling"] = effective_max_tokens
                out["from_cache"] = True
                return out
        except Exception:
            pass

    # Recompute index: group by language and invoke each indexer once in batch mode when indexing a directory
    all_symbols: List[Dict[str, Any]] = []
    lang_counts: Dict[str, int] = {}
    for f in all_files:
        lang = detect_source_language(f)
        if lang:
            lang_counts[lang] = lang_counts.get(lang, 0) + 1

    indexer_status: Dict[str, Dict[str, Any]] = {}
    indexer_errors: List[Dict[str, Any]] = []

    def _record_indexer_result(lang_name: str, res_dict: Dict[str, Any]) -> None:
        st_val = res_dict.get("status", "error")
        err_val = res_dict.get("error")
        prev = indexer_status.get(lang_name)
        if prev is None or (prev.get("status") == "ok" and st_val != "ok"):
            indexer_status[lang_name] = {
                "status": st_val,
                "error": err_val,
                "exit_code": res_dict.get("exit_code"),
            }
        if st_val != "ok":
            indexer_errors.append({
                "language": lang_name,
                "status": st_val,
                "error": err_val,
                "exit_code": res_dict.get("exit_code"),
            })

    if is_dir_target and target_path is not None:
        dispatched_engines: Set[str] = set()
        for lang in sorted(lang_counts.keys()):
            engine_key = (
                "cpp_shared" if lang in ("c", "cpp")
                else ("ts_shared" if lang in ("typescript", "javascript") else lang)
            )
            if engine_key in dispatched_engines:
                continue
            dispatched_engines.add(engine_key)
            idx_res = run_language_specific_indexer(
                target_path,
                lang,
                is_dir=True,
                timeout=effective_timeout
            )
            _record_indexer_result(lang, idx_res)
            all_symbols.extend(idx_res.get("symbols", []))
    else:
        for f in all_files:
            lang = detect_source_language(f)
            if not lang:
                continue
            idx_res = run_language_specific_indexer(
                f,
                lang,
                is_dir=False,
                timeout=effective_timeout
            )
            _record_indexer_result(lang, idx_res)
            all_symbols.extend(idx_res.get("symbols", []))

    # Normalize file paths on every emitted symbol before graph construction
    for sym in all_symbols:
        if isinstance(sym, dict) and "file" in sym and sym["file"] is not None:
            sym["file"] = _normalize_rel_path(str(sym["file"]))

    # Compute baseline unseeded ranking (for cache storage) and seeded ranking if active_seed_files is set
    base_ranked, base_markdown = compute_symbol_graph_and_ranking(
        _clone_symbols_for_rerank(all_symbols),
        max_tokens=effective_max_tokens,
        active_seed_files=None
    )

    if active_seed_files:
        ranked_symbols, markdown_output = compute_symbol_graph_and_ranking(
            _clone_symbols_for_rerank(all_symbols),
            max_tokens=effective_max_tokens,
            active_seed_files=active_seed_files
        )
    else:
        ranked_symbols, markdown_output = base_ranked, base_markdown

    overall_status = "PARTIAL" if indexer_errors else "SUCCESS"

    result: Dict[str, Any] = {
        "title": "DeterministicPartitionASTMap",
        "status": overall_status,
        "partition_scope": partition_scope,
        "mtime_checksum": mtime_checksum,
        "total_files": len(all_files),
        "total_symbols": len(all_symbols),
        "languages": lang_counts,
        "indexer_status": indexer_status,
        "indexer_errors": indexer_errors,
        "max_token_ceiling": effective_max_tokens,
        "ranked_symbols": ranked_symbols,
        "markdown_subgraph": markdown_output,
        "from_cache": False
    }
    if seed_display_paths:
        result["seed_files"] = sorted(seed_display_paths)
    if commit_range:
        result["commit_range"] = commit_range
        result["changed_files"] = changed_files

    # Atomically write baseline cache ONLY when every detected language indexer succeeded (no cache poisoning)
    if not indexer_errors:
        cache_payload: Dict[str, Any] = {
            "title": "DeterministicPartitionASTMap",
            "status": "SUCCESS",
            "partition_scope": scope_key,
            "mtime_checksum": mtime_checksum,
            "total_files": len(all_files),
            "total_symbols": len(all_symbols),
            "languages": lang_counts,
            "indexer_status": indexer_status,
            "indexer_errors": [],
            "max_token_ceiling": effective_max_tokens,
            "ranked_symbols": base_ranked,
            "markdown_subgraph": base_markdown,
            "from_cache": False
        }
        tmp_path: Optional[str] = None
        try:
            os.makedirs(cache_dir, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=cache_dir,
                prefix=".ast_tmp_",
                suffix=".json",
                delete=False
            ) as tmp_f:
                tmp_path = tmp_f.name
                json.dump(cache_payload, tmp_f, indent=2)
                tmp_f.flush()
                os.fsync(tmp_f.fileno())
            os.replace(tmp_path, cache_file)
            tmp_path = None
            result["cache_file"] = cache_file.replace("\\", "/")
            result["cache_written"] = True
        except Exception as e:
            result["cache_written"] = False
            sys.stderr.write(f"[WARN] Failed to atomically write AST cache '{cache_file}': {e}\n")
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
    else:
        result["cache_written"] = False
        result["cache_skipped"] = True

    return result

def query_ast_index(
    cache_or_path: str,
    symbol_name: Optional[str] = None,
    file_name: Optional[str] = None,
    callers: bool = False,
    callees: bool = False
) -> Dict[str, Any]:
    data = None
    if os.path.isfile(cache_or_path) and cache_or_path.endswith(".json"):
        try:
            with open(cache_or_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            return {"status": "ERROR", "message": f"Failed to load cache file: {e}"}
    else:
        data = build_ast_index(cache_or_path)

    if not isinstance(data, dict):
        return {
            "status": "ERROR",
            "message": f"Invalid AST index payload: expected JSON object (dict), got {type(data).__name__}"
        }
    if data.get("status") == "ERROR":
        return {
            "status": "ERROR",
            "message": data.get("message", "AST indexing failed")
        }

    symbols = data.get("ranked_symbols")
    if symbols is None:
        symbols = data.get("symbols")
    if symbols is None:
        symbols = []
    if not isinstance(symbols, list):
        return {
            "status": "ERROR",
            "message": f"Invalid symbols list in AST index: expected list, got {type(symbols).__name__}"
        }
    matched = []

    s_lower = symbol_name.lower() if symbol_name else None
    f_lower = file_name.lower().replace("\\", "/") if file_name else None

    for s in symbols:
        if not isinstance(s, dict):
            continue
        sym_match = True
        if s_lower:
            sym_match = s_lower in str(s.get("symbol_name", "")).lower()
        file_match = True
        if f_lower:
            file_match = f_lower in str(s.get("file", "")).lower()
        if sym_match and file_match:
            record = dict(s)
            if not callers:
                record.pop("callers", None)
            if not callees:
                record.pop("resolved_callees", None)
                record.pop("callees", None)
            matched.append(record)

    return {
        "status": "SUCCESS",
        "query": {
            "symbol": symbol_name,
            "file": file_name,
            "include_callers": callers,
            "include_callees": callees
        },
        "match_count": len(matched),
        "matches": matched
    }


# ==============================================================================
# 8. Unified CLI Router
# ==============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Automated Defect Verification & Resolution Workflow - Deterministic Decision Engine",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    subparsers = parser.add_subparsers(dest="command", help="Available subcommands")

    # Subcommand: tc
    p_tc = subparsers.add_parser("tc", help="Calculate Task Complexity (Tc) and planning route")
    p_tc.add_argument("--files", "-f", type=int, required=True, help="Number of files touched")
    p_tc.add_argument("--symbols", "-s", type=int, required=True, help="Number of AST symbols touched")
    p_tc.add_argument("--depth", "-d", type=int, required=True, help="Maximum call-graph depth")
    p_tc.add_argument("--coupling", "--ambiguity", "-a", type=float, default=0.0, help="Architectural coupling / ambiguity score (0.0 to 1.0)")
    p_tc.add_argument("--threshold", "-t", type=float, default=PLANNING_THRESHOLD, help="Planning bypass threshold (default: 1.5)")

    # Subcommand: auditor-pool
    p_audit = subparsers.add_parser("auditor-pool", help="Calculate Auditor pool size and partitioning strategy")
    p_audit.add_argument("--files", "-f", type=int, required=True, help="Total source files in target scope")
    p_audit.add_argument("--domains", "-d", type=int, default=1, help="Count of decoupled top-level domains/modules")
    p_audit.add_argument("--max-auditors", "-m", type=int, default=4, help="Maximum concurrent auditors ceiling (default: 4)")

    # Subcommand: verifier-pool
    p_ver = subparsers.add_parser("verifier-pool", help="Calculate Verifier pool size")
    p_ver.add_argument("--candidates", "-c", type=int, required=True, help="Count of candidate findings")
    p_ver.add_argument("--max-verifiers", "-m", type=int, default=4, help="Maximum concurrent verifiers ceiling (default: 4)")

    # Subcommand: tombstone-hash
    p_tomb = subparsers.add_parser("tombstone-hash", help="Calculate deterministic tombstone signature hash")
    p_tomb.add_argument("--file", "-f", type=str, required=True, help="File path of unverified finding")
    p_tomb.add_argument("--symbol", "-s", type=str, required=True, help="Symbol name")
    p_tomb.add_argument("--category", "-c", type=str, required=True, help="Finding category (e.g. bug, performance_bottleneck)")

    # Subcommand: diff-hash
    p_diff = subparsers.add_parser("diff-hash", help="Canonicalize diff and check for patch oscillation")
    p_diff.add_argument("--diff-file", type=str, help="Path to git diff file")
    p_diff.add_argument("--diff-text", type=str, help="Raw git diff text")
    p_diff.add_argument("--history-file", type=str, help="Path to .workflow_state.json or JSON file containing patch_history list")
    p_diff.add_argument("--history-hashes", type=str, nargs="*", default=[], help="List of prior patch hashes in chronological order")

    # Subcommand: partition-units
    p_part = subparsers.add_parser("partition-units", help="Validate work unit sizing and partition into disjoint concurrency stages")
    p_part.add_argument("--units-file", type=str, help="Path to JSON file containing array of work units")
    p_part.add_argument("--units-json", type=str, help="Inline JSON string containing array of work units")
    p_part.add_argument("--max-concurrency", "-m", type=int, default=MAX_PARALLEL_IMPLEMENTERS, help="Max parallel implementers (default: 4)")

    # Subcommand: loop-detect
    p_loop = subparsers.add_parser("loop-detect", help="Detect cyclic tool-call or action oscillation")
    p_loop.add_argument("--hashes", type=str, nargs="+", default=[], help="Ordered list of action hashes")
    p_loop.add_argument("--window", "-w", type=int, default=8, help="Sliding window size (default: 8)")

    # Subcommand: test-integrity
    p_integ = subparsers.add_parser("test-integrity", help="Calculate SHA256 checksums of test files for Gate 2 verification")
    p_integ.add_argument("--patterns", type=str, nargs="*", default=None, help="Git pathspec patterns for test files (default: ':(icase)*test*' ':(icase)*spec*')")
    p_integ.add_argument("--baseline", type=str, help="Path to baseline test checksums JSON snapshot to verify test integrity")
    p_integ.add_argument("--repo-dir", "--cwd", dest="repo_dir", type=str, default=".", help="Target repository or worktree directory (default: '.')")

    # Subcommand: check-boundary (Gate 1)
    p_bound = subparsers.add_parser("check-boundary", help="Automated Gate 1: Validate diff file paths against test tampering and bounds")
    p_bound.add_argument("--diff-file", type=str, help="Path to git diff file")
    p_bound.add_argument("--diff-text", type=str, help="Raw git diff text")
    p_bound.add_argument("--allowed-files", type=str, nargs="*", default=[], help="Allowed file paths for active work unit")
    p_bound.add_argument("--allow-build-files", action="store_true", help="Permit modifications to protected build/config files explicitly listed in --allowed-files (Tier 2)")

    # Subcommand: check-suppressions (Gate 3)
    p_supp = subparsers.add_parser("check-suppressions", help="Automated Gate 3: Scan diff for inline linter/type suppressions")
    p_supp.add_argument("--diff-file", type=str, help="Path to git diff file")
    p_supp.add_argument("--diff-text", type=str, help="Raw git diff text")

    # Subcommand: parse-editblocks
    p_edit = subparsers.add_parser("parse-editblocks", help="Parse anchored search/replace editblocks into Target and Replacement pairs")
    p_edit.add_argument("--file", "-f", type=str, help="File containing anchored search/replace blocks")
    p_edit.add_argument("--text", "-t", type=str, help="Raw text containing anchored blocks")

    # Subcommand: ast-index
    p_ast_idx = subparsers.add_parser("ast-index", help="Deterministic AST symbol indexer across Python, C#, Java, Go, C/C++, TS/JS, Rust, Kotlin")
    p_ast_idx.add_argument("--path", "-p", type=str, default=None, help="Directory, partition, or file to index (optional when --commit-range or --files is supplied)")
    p_ast_idx.add_argument("--commit-range", type=str, default=None, help="Git commit range (e.g. main..HEAD or HEAD~1..HEAD) for Commit / Diff Review Mode")
    p_ast_idx.add_argument("--files", type=str, nargs="+", default=None, help="Explicit file list to index and seed for Personalized PageRank")
    p_ast_idx.add_argument("--timeout", type=int, default=90, help="Per-language indexer timeout in seconds (default: 90)")
    p_ast_idx.add_argument("--max-tokens", "-m", type=int, default=1024, help="Token ceiling for ranked symbol map (default: 1024)")
    p_ast_idx.add_argument("--format", "-f", type=str, choices=["json", "markdown"], default="json", help="Output format: 'json' schema or 'markdown' subgraph")
    p_ast_idx.add_argument("--force", action="store_true", help="Force recomputation ignoring mtime cache")
    p_ast_idx.add_argument("--output", "-o", type=str, help="Optional output file to write result to")

    # Subcommand: ast-query
    p_ast_qry = subparsers.add_parser("ast-query", help="Instant symbol and dependency queries from indexed partition")
    p_ast_qry.add_argument("--path", "-p", type=str, required=True, help="Target partition path or cache JSON file")
    p_ast_qry.add_argument("--symbol", "-s", type=str, help="Symbol name or substring to search")
    p_ast_qry.add_argument("--file", type=str, help="File path or substring filter")
    p_ast_qry.add_argument("--callers", action="store_true", help="Include resolved callers in output")
    p_ast_qry.add_argument("--callees", action="store_true", help="Include resolved callees in output")

    # Subcommand: eval (unified JSON evaluation)
    p_eval = subparsers.add_parser("eval", help="Evaluate any decision via unified JSON payload from argument or stdin")
    p_eval.add_argument("--payload", type=str, help="Inline JSON object with 'command' and arguments")

    # Parse arguments
    args = parser.parse_args()

    if not args.command:
        parser.print_help(sys.stderr)
        sys.exit(1)

    result = {}

    if args.command == "tc":
        result = calculate_task_complexity(
            file_count=args.files,
            symbol_count=args.symbols,
            call_depth=args.depth,
            coupling_score=args.coupling,
            threshold=args.threshold
        )

    elif args.command == "auditor-pool":
        result = calculate_auditor_pool(
            file_count=args.files,
            domain_count=args.domains,
            max_auditors=args.max_auditors
        )

    elif args.command == "verifier-pool":
        result = calculate_verifier_pool(
            candidate_count=args.candidates,
            max_verifiers=args.max_verifiers
        )

    elif args.command == "tombstone-hash":
        result = compute_tombstone_hash(
            file_path=args.file,
            symbol_name=args.symbol,
            category=args.category
        )

    elif args.command == "diff-hash":
        diff_text = ""
        if args.diff_file:
            if not os.path.exists(args.diff_file):
                _emit_cli_error(f"diff file not found: {args.diff_file}", exit_code=1)
            try:
                with open(args.diff_file, "r", encoding="utf-8", errors="replace") as f:
                    diff_text = f.read()
            except (OSError, UnicodeDecodeError) as e:
                _emit_cli_error(f"Failed to read diff file: {e}", exit_code=1)
        elif args.diff_text is not None:
            diff_text = args.diff_text
        else:
            diff_text = sys.stdin.read()

        history = list(args.history_hashes or [])
        if args.history_file is not None:
            if not os.path.isfile(args.history_file):
                _emit_cli_error(f"history file not found: {args.history_file}", exit_code=1)
            try:
                with open(args.history_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
                _emit_cli_error(f"Failed to parse history file '{args.history_file}': {e}", exit_code=1)

            if isinstance(data, dict):
                if "patch_history" in data:
                    raw_hist = data["patch_history"]
                    if raw_hist is None:
                        history = []
                    elif isinstance(raw_hist, list):
                        history = raw_hist
                    else:
                        _emit_cli_error(
                            f"Invalid 'patch_history' in history file: expected list or null, got {type(raw_hist).__name__}",
                            exit_code=1
                        )
                elif "canonical_patch_hashes" in data:
                    raw_hist = data["canonical_patch_hashes"]
                    if raw_hist is None:
                        history = []
                    elif isinstance(raw_hist, list):
                        history = raw_hist
                    else:
                        _emit_cli_error(
                            f"Invalid 'canonical_patch_hashes' in history file: expected list or null, got {type(raw_hist).__name__}",
                            exit_code=1
                        )
            elif isinstance(data, list):
                history = data
            else:
                _emit_cli_error(
                    f"Invalid history file structure: expected JSON object or array, got {type(data).__name__}",
                    exit_code=1
                )

        result = detect_patch_oscillation(diff_text, history)

    elif args.command == "partition-units":
        units: Any = []
        raw_data: Any = []
        has_input = False
        if args.units_file:
            if not os.path.exists(args.units_file):
                _emit_cli_error(f"units file not found: {args.units_file}", exit_code=1)
            try:
                with open(args.units_file, "r", encoding="utf-8") as f:
                    raw_data = json.load(f)
                has_input = True
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
                _emit_cli_error(f"Failed to parse units file '{args.units_file}': {e}", exit_code=1)
        elif args.units_json is not None:
            try:
                raw_data = json.loads(args.units_json)
                has_input = True
            except json.JSONDecodeError as e:
                _emit_cli_error(f"Failed to parse --units-json: {e}", exit_code=1)
        else:
            raw_input = sys.stdin.read().strip()
            if raw_input:
                try:
                    raw_data = json.loads(raw_input)
                    has_input = True
                except json.JSONDecodeError as e:
                    _emit_cli_error(f"Failed to parse stdin JSON for partition-units: {e}", exit_code=1)

        if has_input:
            if isinstance(raw_data, dict):
                if "work_units" in raw_data:
                    units = [] if raw_data["work_units"] is None else raw_data["work_units"]
                else:
                    units = raw_data
            else:
                units = raw_data

        result = partition_work_units(units, max_concurrency=args.max_concurrency)
        print(json.dumps(result, indent=2))
        if not result.get("valid", True):
            sys.exit(2)
        sys.exit(0)

    elif args.command == "loop-detect":
        result = detect_agentic_loop(action_hashes=args.hashes, window=args.window)

    elif args.command == "test-integrity":
        baseline: Any = None
        if args.baseline is not None:
            if not os.path.isfile(args.baseline):
                _emit_cli_error(
                    f"Baseline file not found: {args.baseline}",
                    exit_code=2,
                    extra={"checksums": {}}
                )
            try:
                with open(args.baseline, "r", encoding="utf-8") as f:
                    baseline = json.load(f)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
                _emit_cli_error(
                    f"Failed to parse baseline file '{args.baseline}': {e}",
                    exit_code=2,
                    extra={"checksums": {}}
                )
            if not isinstance(baseline, dict):
                _emit_cli_error(
                    f"Invalid baseline file '{args.baseline}': expected JSON object (dict), got {type(baseline).__name__}",
                    exit_code=2,
                    extra={"checksums": {}}
                )
        result = get_test_file_checksums(
            patterns=args.patterns,
            baseline_data=baseline,
            repo_dir=args.repo_dir
        )
        print(json.dumps(result, indent=2))
        if result.get("error") or result.get("status") in ("ERROR", "TAMPERED") or result.get("tampered"):
            if result.get("error"):
                sys.stderr.write(f"Error: {result['error']}\n")
            sys.exit(2)
        sys.exit(0)

    elif args.command == "check-boundary":
        diff_text = ""
        if args.diff_file:
            if not os.path.exists(args.diff_file):
                _emit_cli_error(f"diff file not found: {args.diff_file}", exit_code=1)
            try:
                with open(args.diff_file, "r", encoding="utf-8", errors="replace") as f:
                    diff_text = f.read()
            except (OSError, UnicodeDecodeError) as e:
                _emit_cli_error(f"Failed to read diff file: {e}", exit_code=1)
        elif args.diff_text is not None:
            diff_text = args.diff_text
        else:
            diff_text = sys.stdin.read()
        result = check_diff_boundary(
            diff_text=diff_text,
            allowed_files=args.allowed_files,
            allow_build_files=args.allow_build_files
        )
        print(json.dumps(result, indent=2))
        if result.get("status") != "PASSED":
            sys.exit(2)
        sys.exit(0)

    elif args.command == "check-suppressions":
        diff_text = ""
        if args.diff_file:
            if not os.path.exists(args.diff_file):
                _emit_cli_error(f"diff file not found: {args.diff_file}", exit_code=1)
            try:
                with open(args.diff_file, "r", encoding="utf-8", errors="replace") as f:
                    diff_text = f.read()
            except (OSError, UnicodeDecodeError) as e:
                _emit_cli_error(f"Failed to read diff file: {e}", exit_code=1)
        elif args.diff_text is not None:
            diff_text = args.diff_text
        else:
            diff_text = sys.stdin.read()
        result = check_inline_suppressions(diff_text=diff_text)
        print(json.dumps(result, indent=2))
        if result.get("status") != "PASSED":
            sys.exit(2)
        sys.exit(0)

    elif args.command == "parse-editblocks":
        text = ""
        if args.file:
            if not os.path.exists(args.file):
                _emit_cli_error(f"file not found: {args.file}", exit_code=1)
            try:
                with open(args.file, "r", encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except (OSError, UnicodeDecodeError) as e:
                _emit_cli_error(f"Failed to read file: {e}", exit_code=1)
        elif args.text is not None:
            text = args.text
        else:
            text = sys.stdin.read()
        result = parse_anchored_editblocks(text=text)

    elif args.command == "ast-index":
        if args.path is None and not args.commit_range and not args.files:
            _emit_cli_error(
                "ast-index requires at least one of --path, --commit-range, or --files",
                exit_code=1
            )
        index_res = build_ast_index(
            target_path=args.path,
            max_tokens=args.max_tokens,
            force=args.force,
            commit_range=args.commit_range,
            files=args.files,
            timeout=args.timeout
        )
        if index_res.get("status") == "ERROR":
            err_msg = index_res.get("message", "AST indexing failed")
            if args.format == "json":
                print(json.dumps(index_res, indent=2))
            sys.stderr.write(f"Error: {err_msg}\n")
            sys.exit(1)

        if args.format == "markdown":
            out_str = index_res.get("markdown_subgraph", "")
        else:
            out_str = json.dumps(index_res, indent=2)

        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(out_str)
            print(f"Indexed AST map written to: {args.output}")
            sys.exit(0)
        else:
            print(out_str)
            sys.exit(0)

    elif args.command == "ast-query":
        query_res = query_ast_index(
            cache_or_path=args.path,
            symbol_name=args.symbol,
            file_name=args.file,
            callers=args.callers,
            callees=args.callees
        )
        print(json.dumps(query_res, indent=2))
        if query_res.get("status") == "ERROR":
            sys.stderr.write(f"Error: {query_res.get('message', 'AST query failed')}\n")
            sys.exit(1)
        sys.exit(0)

    elif args.command == "eval":
        if args.payload is not None:
            payload_raw = args.payload.strip()
        else:
            payload_raw = sys.stdin.read().strip()
        if not payload_raw:
            _emit_cli_error("eval requires a non-empty JSON payload via --payload or stdin", exit_code=1)

        try:
            payload = json.loads(payload_raw)
        except json.JSONDecodeError as e:
            _emit_cli_error(f"Invalid JSON payload for eval: {e}", exit_code=1)

        if not isinstance(payload, dict):
            _emit_cli_error(
                f"eval payload must be a JSON object (dict), got {type(payload).__name__}",
                exit_code=1
            )

        action = payload.get("command") or payload.get("action")

        try:
            if action in ("tc", "task-complexity"):
                result = calculate_task_complexity(
                    file_count=payload.get("files", 0),
                    symbol_count=payload.get("symbols", 0),
                    call_depth=payload.get("depth", 0),
                    coupling_score=payload.get("coupling", payload.get("ambiguity", 0.0)),
                    threshold=payload.get("threshold", PLANNING_THRESHOLD)
                )
            elif action in ("auditor-pool", "auditors"):
                result = calculate_auditor_pool(
                    file_count=payload.get("files", 0),
                    domain_count=payload.get("domains", 1),
                    max_auditors=payload.get("max_auditors", 4)
                )
            elif action in ("verifier-pool", "verifiers"):
                result = calculate_verifier_pool(
                    candidate_count=payload.get("candidates", 0),
                    max_verifiers=payload.get("max_verifiers", 4)
                )
            elif action in ("tombstone-hash", "tombstone"):
                result = compute_tombstone_hash(
                    file_path=payload.get("file") or "",
                    symbol_name=payload.get("symbol") or "",
                    category=payload.get("category") or ""
                )
            elif action in ("diff-hash", "oscillation"):
                raw_history = payload.get("history")
                if raw_history is None:
                    raw_history = []
                elif not isinstance(raw_history, list):
                    _emit_cli_error(
                        f"eval 'history' must be a list or null, got {type(raw_history).__name__}",
                        exit_code=1
                    )
                raw_diff = payload.get("diff")
                result = detect_patch_oscillation(
                    current_diff="" if raw_diff is None else str(raw_diff),
                    history_hashes=raw_history
                )
            elif action in ("partition-units", "partition"):
                raw_units = payload.get("work_units")
                if raw_units is None:
                    raw_units = []
                result = partition_work_units(
                    work_units=raw_units,
                    max_concurrency=payload.get("max_concurrency", MAX_PARALLEL_IMPLEMENTERS)
                )
                print(json.dumps(result, indent=2))
                if not result.get("valid", True):
                    sys.exit(2)
                sys.exit(0)
            elif action in ("loop-detect", "loop"):
                raw_hashes = payload.get("hashes")
                if raw_hashes is None:
                    raw_hashes = []
                elif not isinstance(raw_hashes, list):
                    _emit_cli_error(
                        f"eval 'hashes' must be a list or null, got {type(raw_hashes).__name__}",
                        exit_code=1
                    )
                raw_window = payload.get("window", 8)
                result = detect_agentic_loop(
                    action_hashes=raw_hashes,
                    window=8 if raw_window is None else raw_window
                )
            elif action in ("test-integrity", "integrity"):
                raw_patterns = payload.get("patterns")
                if raw_patterns is not None and not isinstance(raw_patterns, list):
                    _emit_cli_error(
                        f"eval 'patterns' must be a list or null, got {type(raw_patterns).__name__}",
                        exit_code=2,
                        extra={"checksums": {}}
                    )
                result = get_test_file_checksums(
                    patterns=raw_patterns,
                    baseline_data=payload.get("baseline"),
                    repo_dir=payload.get("repo_dir") or "."
                )
                print(json.dumps(result, indent=2))
                if result.get("error") or result.get("status") in ("ERROR", "TAMPERED") or result.get("tampered"):
                    if result.get("error"):
                        sys.stderr.write(f"Error: {result['error']}\n")
                    sys.exit(2)
                sys.exit(0)
            elif action in ("check-boundary", "boundary"):
                raw_diff = payload.get("diff")
                raw_allowed = payload.get("allowed_files")
                if raw_allowed is not None and not isinstance(raw_allowed, list):
                    _emit_cli_error(
                        f"eval 'allowed_files' must be a list or null, got {type(raw_allowed).__name__}",
                        exit_code=1
                    )
                result = check_diff_boundary(
                    diff_text="" if raw_diff is None else str(raw_diff),
                    allowed_files=raw_allowed,
                    allow_build_files=bool(payload.get("allow_build_files", False))
                )
                print(json.dumps(result, indent=2))
                if result.get("status") != "PASSED":
                    sys.exit(2)
                sys.exit(0)
            elif action in ("check-suppressions", "suppressions"):
                raw_diff = payload.get("diff")
                result = check_inline_suppressions(
                    diff_text="" if raw_diff is None else str(raw_diff)
                )
                print(json.dumps(result, indent=2))
                if result.get("status") != "PASSED":
                    sys.exit(2)
                sys.exit(0)
            elif action in ("parse-editblocks", "editblocks"):
                raw_text = payload.get("text")
                result = parse_anchored_editblocks(
                    text="" if raw_text is None else str(raw_text)
                )
            elif action in ("ast-index", "index"):
                raw_files = payload.get("files")
                if raw_files is not None and not isinstance(raw_files, list):
                    _emit_cli_error(
                        f"eval 'files' must be a list or null, got {type(raw_files).__name__}",
                        exit_code=1
                    )
                has_explicit_path = "path" in payload or "target_path" in payload
                eval_target_path = (
                    payload.get("path", payload.get("target_path"))
                    if has_explicit_path
                    else (None if (payload.get("commit_range") or raw_files) else ".")
                )
                result = build_ast_index(
                    target_path=eval_target_path,
                    max_tokens=payload.get("max_tokens", 1024),
                    force=bool(payload.get("force", False)),
                    commit_range=payload.get("commit_range"),
                    files=raw_files,
                    timeout=payload.get("timeout", 90)
                )
                if result.get("status") == "ERROR":
                    err_msg = result.get("message", "AST indexing failed")
                    if payload.get("format") != "markdown":
                        print(json.dumps(result, indent=2))
                    sys.stderr.write(f"Error: {err_msg}\n")
                    sys.exit(1)
                if payload.get("format") == "markdown":
                    print(result.get("markdown_subgraph", ""))
                    sys.exit(0)
            elif action in ("ast-query", "query"):
                result = query_ast_index(
                    cache_or_path=payload.get("path", payload.get("cache_file", ".")),
                    symbol_name=payload.get("symbol"),
                    file_name=payload.get("file"),
                    callers=bool(payload.get("callers", False)),
                    callees=bool(payload.get("callees", False))
                )
                print(json.dumps(result, indent=2))
                if result.get("status") == "ERROR":
                    sys.stderr.write(f"Error: {result.get('message', 'AST query failed')}\n")
                    sys.exit(1)
                sys.exit(0)
            else:
                _emit_cli_error(f"Unknown eval action '{action}'", exit_code=1)
        except (TypeError, ValueError) as e:
            _emit_cli_error(f"Invalid parameter type in eval payload: {e}", exit_code=1)

    # Output clean JSON to stdout
    print(json.dumps(result, indent=2))
    sys.exit(0)


if __name__ == "__main__":
    main()
