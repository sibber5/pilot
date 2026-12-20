#!/usr/bin/env python3
"""
Automated Defect Verification & Resolution Workflow - Deterministic Decision Engine
Single, zero-dependency Python script implementing all deterministic mathematical,
sizing, complexity, graph partitioning, and cryptographic hashing formulas.

Standard Library only: sys, os, json, math, hashlib, re, posixpath, stat,
argparse, platform, shutil, signal, subprocess, tempfile, time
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
import signal
import subprocess
import tempfile
import time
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
    category: str,
    ast_kind: Optional[str] = None
) -> Dict[str, Any]:
    """
    Computes deterministic SHA256 tombstone signature:
      - Without ast_kind (backward-compatible 3-tuple):
          SHA256(canonical(file_path) || "::" || canonical(symbol_name) || "::" || canonical(category))
      - With ast_kind (domain-separated 4-tuple, e.g. ClassDef, FunctionDef, MethodDef, PropertyDef):
          preimage = "v2\\x00" + canonical(file_path) + "\\x00" + canonical(symbol_name) + "\\x00" + canonical(category) + "\\x00" + lower(ast_kind)
          canonical_key = canonical(file_path) || "::" || canonical(symbol_name) || "::" || canonical(category) || "#ast_kind=" || lower(ast_kind)
    """
    if ast_kind is not None and not isinstance(ast_kind, str):
        raise TypeError(f"ast_kind must be a string or None, got {type(ast_kind).__name__}")

    norm_path = _normalize_rel_path(str(file_path)).lower()
    norm_symbol = str(symbol_name).strip()
    norm_cat = str(category).strip().lower()
    raw_kind = "" if ast_kind is None else ast_kind.strip()
    norm_ast_kind: Optional[str] = raw_kind if raw_kind else None

    if norm_ast_kind is not None:
        lower_kind = norm_ast_kind.lower()
        canonical_key = f"{norm_path}::{norm_symbol}::{norm_cat}#ast_kind={lower_kind}"
        hash_preimage = f"v2\x00{norm_path}\x00{norm_symbol}\x00{norm_cat}\x00{lower_kind}"
    else:
        canonical_key = f"{norm_path}::{norm_symbol}::{norm_cat}"
        hash_preimage = canonical_key

    digest = hashlib.sha256(hash_preimage.encode("utf-8")).hexdigest()

    return {
        "signature_hash": digest,
        "canonical_key": canonical_key,
        "file_path": norm_path,
        "symbol_name": norm_symbol,
        "category": norm_cat,
        "ast_kind": norm_ast_kind
    }


# ==============================================================================
# 5b. Tripartite Memory Tiering v2 & Automated State Compaction
# ==============================================================================

STATE_SCHEMA_VERSION = "2.0.0"
STATE_COMPACTION_THRESHOLD_BYTES = 256 * 1024  # 262,144 bytes (256 KB)
STATE_COMPACTION_TARGET_BYTES = 100 * 1024     # 102,400 bytes (100 KB)
MAX_RETAINED_PATCH_HASHES = 3                  # Sufficient for 1-, 2-, and 3-cycle oscillation detection
MAX_RETAINED_EXECUTION_DIGESTS = 10
_HEX_HASH_RE = re.compile(r"^[0-9a-fA-F]{16,128}$")

WORKFLOW_STATE_MARKER_KEYS = frozenset({
    "state_version",
    "iteration_index",
    "iteration_completed",
    "active_git_head",
    "iteration_start_head",
    "episodic_memory",
    "semantic_memory",
    "working_state",
})

_EPISODIC_LIST_FIELDS = (
    "unverified_tombstones",
    "resolved_findings",
    "exhausted_implementation_findings",
    "cumulative_patch_hashes",
    "active_regression_test_matrix",
)

_CORE_CONVERGENCE_METRIC_KEYS = frozenset({
    "iterations_completed",
    "total_resolved",
    "total_unverified_tombstones",
    "total_exhausted",
    "total_patch_hashes_seen",
    "delta_i",
    "oscillation_detected",
})


def _reject_non_finite_constant(const: str) -> Any:
    raise ValueError(f"Invalid RFC 8259 JSON constant '{const}': non-finite floats are not allowed")


def _truncate_utf8_bytes(text: str, max_bytes: int, suffix: str = "...") -> str:
    """Truncates text strictly by UTF-8 encoded byte length without splitting multi-byte code points."""
    if max_bytes <= 0:
        return ""
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text
    suffix_bytes = suffix.encode("utf-8")
    if len(suffix_bytes) >= max_bytes:
        return suffix_bytes[:max_bytes].decode("utf-8", errors="ignore")
    budget = max_bytes - len(suffix_bytes)
    prefix = raw[:budget].decode("utf-8", errors="ignore")
    return prefix + suffix


def _sha256_canonical_json(value: Any) -> str:
    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _serialize_json_bytes(data: Dict[str, Any], indent: Optional[int] = 2) -> bytes:
    if indent is None:
        text = json.dumps(data, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n"
    else:
        text = json.dumps(data, indent=indent, ensure_ascii=False, allow_nan=False) + "\n"
    return text.encode("utf-8")


def _atomic_write_bytes(path: str, payload_bytes: bytes) -> int:
    abs_path = os.path.abspath(path)
    parent_dir = os.path.dirname(abs_path) or "."
    os.makedirs(parent_dir, exist_ok=True)
    tmp_path: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=parent_dir,
            prefix=".state_tmp_",
            suffix=".json",
            delete=False
        ) as tmp_f:
            tmp_path = tmp_f.name
            tmp_f.write(payload_bytes)
            tmp_f.flush()
            os.fsync(tmp_f.fileno())
        os.replace(tmp_path, abs_path)
        tmp_path = None
        return len(payload_bytes)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _safe_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        f = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(f):
        return default
    return f


def _normalize_patch_hash_entry(entry: Any) -> Optional[str]:
    if entry is None:
        return None
    if isinstance(entry, dict):
        for k in ("hash", "diff_sha256", "patch_hash", "signature_hash", "current_hash"):
            if entry.get(k):
                entry = entry[k]
                break
        else:
            return _sha256_canonical_json(entry)
    s = str(entry).strip()
    if not s:
        return None
    if _HEX_HASH_RE.match(s):
        return s.lower()
    return hashlib.sha256(canonicalize_diff(s).encode("utf-8")).hexdigest()


def _compact_resolved_finding(item: Any) -> Tuple[Any, bool]:
    """
    Compacts a resolved finding record to compact ID + commit hash + resolved_files,
    stripping verbose diffs, logs, and transcripts while preserving deterministic references.
    Returns (compacted_item, was_pruned).
    """
    if isinstance(item, str):
        cleaned = item.strip()
        return (cleaned if cleaned else None), False
    if not isinstance(item, dict):
        return str(item).strip() or None, True

    finding_id = str(item.get("finding_id") or item.get("id") or "").strip()
    commit_hash = str(
        item.get("commit_hash") or item.get("commit_sha") or item.get("commit") or ""
    ).strip()
    raw_files = item.get("resolved_files") or item.get("files") or []
    resolved_files: List[str] = []
    if isinstance(raw_files, list):
        resolved_files = sorted(set(
            nf for f in raw_files
            if f is not None and (nf := _normalize_rel_path(str(f)))
        ))

    known_compact_keys = {"finding_id", "id", "commit_hash", "commit_sha", "commit", "resolved_files", "files", "diff_sha256"}
    extra_keys = set(item.keys()) - known_compact_keys
    was_pruned = bool(extra_keys)

    if not finding_id and not commit_hash:
        return _sha256_canonical_json(item)[:16], True

    compact: Dict[str, Any] = {}
    if finding_id:
        compact["finding_id"] = finding_id
    if commit_hash:
        compact["commit_hash"] = commit_hash
    if resolved_files:
        compact["resolved_files"] = resolved_files

    existing_diff_sha = item.get("diff_sha256")
    if isinstance(existing_diff_sha, str) and existing_diff_sha.strip():
        compact["diff_sha256"] = existing_diff_sha.strip().lower()
    elif extra_keys:
        verbose_blob = {k: item[k] for k in sorted(extra_keys)}
        compact["diff_sha256"] = _sha256_canonical_json(verbose_blob)

    return compact, was_pruned


def _compact_tombstone_entry(item: Any) -> Tuple[Any, bool]:
    """
    Preserves all canonical tombstone identity and disambiguation fields while
    stripping only bloated diagnostic attachments (logs/traces/stdout/stderr).
    """
    if isinstance(item, str):
        s = item.strip()
        return (s if s else None), False
    if not isinstance(item, dict):
        return None, True

    allowed_fields = (
        "canonical_key",
        "file_path",
        "symbol_name",
        "category",
        "signature_hash",
        "ast_kind",
        "suppressed_in_iteration",
        "evidence_sha256",
    )
    compact: Dict[str, Any] = {}
    cleaned_blank = False
    for k in allowed_fields:
        if k not in item or item[k] is None:
            continue
        val = item[k]
        if k == "signature_hash":
            s_val = str(val).strip()
            if not s_val:
                cleaned_blank = True
                continue
            compact[k] = s_val
        elif k == "ast_kind":
            if not isinstance(val, str):
                raise TypeError(f"Tombstone 'ast_kind' must be a string or null, got {type(val).__name__}")
            k_val = val.strip()
            if not k_val:
                cleaned_blank = True
                continue
            compact[k] = k_val
        elif k == "canonical_key":
            c_val = str(val).strip()
            if not c_val:
                cleaned_blank = True
                continue
            compact[k] = c_val
        else:
            compact[k] = val

    # Ensure signature_hash and canonical_key remain consistent if file/symbol/category provided
    if "signature_hash" not in compact and all(k in compact for k in ("file_path", "symbol_name", "category")):
        computed = compute_tombstone_hash(
            file_path=str(compact["file_path"]),
            symbol_name=str(compact["symbol_name"]),
            category=str(compact["category"]),
            ast_kind=compact.get("ast_kind"),
        )
        compact["signature_hash"] = computed["signature_hash"]
        compact.setdefault("canonical_key", computed["canonical_key"])

    extra_keys = set(item.keys()) - set(allowed_fields)
    was_pruned = bool(extra_keys or cleaned_blank)
    if extra_keys and "evidence_sha256" not in compact:
        compact["evidence_sha256"] = _sha256_canonical_json({k: item[k] for k in sorted(extra_keys)})

    return compact, was_pruned


def _compact_exhausted_entry(item: Any) -> Tuple[Any, bool]:
    """
    Preserves all exhausted implementation finding identifiers and suppression hashes
    while bounding verbose failure logs/reasons.
    """
    if isinstance(item, str):
        s = item.strip()
        return (s if s else None), False
    if not isinstance(item, dict):
        return None, True

    allowed_fields = (
        "finding_id",
        "file_path",
        "symbol_name",
        "category",
        "signature_hash",
        "ast_kind",
        "outcome",
        "attempts",
        "reason",
        "evidence_sha256",
    )
    compact: Dict[str, Any] = {}
    was_pruned = False
    for k in allowed_fields:
        if k in item and item[k] is not None:
            val = item[k]
            if k == "reason" and isinstance(val, str) and len(val.encode("utf-8")) > 256:
                compact["evidence_sha256"] = hashlib.sha256(val.encode("utf-8")).hexdigest()
                val = _truncate_utf8_bytes(val, 256)
                was_pruned = True
            elif k == "evidence_sha256":
                if not str(val).strip() or "evidence_sha256" in compact:
                    continue
                val = str(val).strip()
            compact[k] = val

    extra_keys = set(item.keys()) - set(allowed_fields)
    if extra_keys:
        was_pruned = True
        compact.setdefault("evidence_sha256", _sha256_canonical_json({k: item[k] for k in sorted(extra_keys)}))

    return compact, was_pruned


def _compact_regression_matrix_entry(item: Any) -> Tuple[Any, bool]:
    if isinstance(item, str):
        s = item.strip()
        return (s if s else None), False
    if not isinstance(item, dict):
        return None, True

    allowed_fields = ("test_identifier", "test_type", "command")
    compact: Dict[str, Any] = {}
    for k in allowed_fields:
        if k in item and item[k] is not None:
            compact[k] = str(item[k])
    extra_keys = set(item.keys()) - set(allowed_fields)
    return compact, bool(extra_keys)


def _validate_workflow_state_types(state: Dict[str, Any]) -> Optional[str]:
    """
    Validates structural container types for v2 tripartite tiers and known episodic
    list fields (both under episodic_memory and at v1 top level). Fails closed on
    corrupt non-dict tiers or non-list episodic arrays.
    """
    for tier_key in ("semantic_memory", "episodic_memory", "working_state"):
        if tier_key in state and state[tier_key] is not None and not isinstance(state[tier_key], dict):
            return (
                f"Invalid '{tier_key}': expected JSON object (dict) or null, "
                f"got {type(state[tier_key]).__name__}"
            )

    episodic = state.get("episodic_memory")
    if isinstance(episodic, dict):
        for field in _EPISODIC_LIST_FIELDS + ("historical_execution_digests",):
            if field in episodic and episodic[field] is not None and not isinstance(episodic[field], list):
                return (
                    f"Invalid 'episodic_memory.{field}': expected list or null, "
                    f"got {type(episodic[field]).__name__}"
                )

    v1_list_fields = _EPISODIC_LIST_FIELDS + (
        "cumulative_resolved_findings",
        "patch_history",
        "canonical_patch_hashes",
    )
    for field in v1_list_fields:
        if field in state and state[field] is not None and not isinstance(state[field], list):
            return (
                f"Invalid '{field}': expected list or null, "
                f"got {type(state[field]).__name__}"
            )

    return None


def _extract_patch_history_from_state(data: Dict[str, Any]) -> Tuple[List[str], Optional[str]]:
    """
    Extracts patch oscillation history from either v2.0.0 tripartite state
    (episodic_memory.cumulative_patch_hashes) or legacy v1 flat state
    (patch_history / canonical_patch_hashes / cumulative_patch_hashes).
    Returns (history_list, error_message_or_None).
    """
    type_err = _validate_workflow_state_types(data)
    if type_err:
        return [], type_err

    episodic = data.get("episodic_memory")
    if isinstance(episodic, dict) and "cumulative_patch_hashes" in episodic:
        raw_hist = episodic["cumulative_patch_hashes"]
        if raw_hist is None:
            return [], None
        if isinstance(raw_hist, list):
            return raw_hist, None
        return [], f"Invalid 'episodic_memory.cumulative_patch_hashes' in history file: expected list or null, got {type(raw_hist).__name__}"

    for key in ("cumulative_patch_hashes", "patch_history", "canonical_patch_hashes"):
        if key in data:
            raw_hist = data[key]
            if raw_hist is None:
                return [], None
            if isinstance(raw_hist, list):
                return raw_hist, None
            return [], f"Invalid '{key}' in history file: expected list or null, got {type(raw_hist).__name__}"

    return [], None


def migrate_workflow_state_v1_to_v2(
    state: Dict[str, Any]
) -> Tuple[Dict[str, Any], bool, Dict[str, Any]]:
    """
    Deterministically migrates a legacy v1 flat .workflow_state.json payload (or normalizes
    a partial v2 payload) into the canonical v2.0.0 tripartite memory schema:
      - semantic_memory
      - episodic_memory
      - working_state
    Preserves all active tombstones, resolved findings, exhausted findings, patch hashes,
    git HEAD/branch anchors, token spend, and convergence metrics.

    Returns (v2_state, migrated_from_v1, extra_prunable_blobs).
    """
    type_err = _validate_workflow_state_types(state)
    if type_err:
        raise ValueError(type_err)

    is_already_v2 = (
        isinstance(state.get("state_version"), str)
        and state.get("state_version", "").startswith("2.")
        and isinstance(state.get("semantic_memory"), dict)
        and isinstance(state.get("episodic_memory"), dict)
        and isinstance(state.get("working_state"), dict)
    )
    migrated_from_v1 = not is_already_v2

    raw_sem = state.get("semantic_memory") if isinstance(state.get("semantic_memory"), dict) else {}
    raw_epi = state.get("episodic_memory") if isinstance(state.get("episodic_memory"), dict) else {}
    raw_wrk = state.get("working_state") if isinstance(state.get("working_state"), dict) else {}

    extra_prunable: Dict[str, Any] = {}

    # Top-level git & iteration metadata
    active_git_head = str(
        state.get("active_git_head")
        or raw_wrk.get("active_git_head")
        or ""
    ).strip()
    iteration_start_head = str(
        state.get("iteration_start_head")
        or raw_wrk.get("iteration_start_head")
        or active_git_head
    ).strip()
    integration_branch = str(
        state.get("integration_branch")
        or raw_wrk.get("integration_branch")
        or "workflow/candidate-fixes"
    ).strip()
    target_branch = str(
        state.get("target_branch")
        or raw_wrk.get("target_branch")
        or ""
    ).strip()

    raw_conv_existing = (
        raw_wrk.get("convergence_metrics")
        if isinstance(raw_wrk.get("convergence_metrics"), dict)
        else (state.get("convergence_metrics") if isinstance(state.get("convergence_metrics"), dict) else {})
    )
    iter_candidates = [
        _safe_int(state.get("iteration_index"), 0),
        _safe_int(state.get("iteration_completed"), 0),
        _safe_int(raw_conv_existing.get("iterations_completed"), 0),
    ]
    iteration_index = max(0, max(iter_candidates))

    # --- Tier 1: semantic_memory ---
    ast_manifest = str(
        raw_sem.get("ast_cache_manifest")
        or state.get("ast_cache_manifest")
        or ".agent_harness/ast_cache/manifest.json"
    ).strip()
    global_symbol_count = max(0, _safe_int(
        raw_sem.get("global_symbol_count", state.get("global_symbol_count", 0)),
        0
    ))
    raw_langs = raw_sem.get("indexed_languages", state.get("indexed_languages", []))
    indexed_languages = sorted(set(
        str(lang).strip().lower()
        for lang in (raw_langs if isinstance(raw_langs, list) else [])
        if lang is not None and str(lang).strip()
    ))
    semantic_memory: Dict[str, Any] = {
        "ast_cache_manifest": ast_manifest,
        "global_symbol_count": global_symbol_count,
        "indexed_languages": indexed_languages,
    }
    if isinstance(raw_sem.get("ast_snapshot_sha256"), str) and raw_sem["ast_snapshot_sha256"].strip():
        semantic_memory["ast_snapshot_sha256"] = raw_sem["ast_snapshot_sha256"].strip()
    sem_known = {"ast_cache_manifest", "global_symbol_count", "indexed_languages", "ast_snapshot_sha256"}
    for k, v in raw_sem.items():
        if k not in sem_known:
            extra_prunable[f"semantic_memory.{k}"] = v

    # --- Tier 2: episodic_memory ---
    raw_resolved: List[Any] = []
    for candidate_list in (
        raw_epi.get("resolved_findings"),
        state.get("cumulative_resolved_findings"),
        state.get("resolved_findings"),
    ):
        if isinstance(candidate_list, list):
            raw_resolved.extend(candidate_list)

    raw_tombstones: List[Any] = []
    for candidate_list in (
        raw_epi.get("unverified_tombstones"),
        state.get("unverified_tombstones"),
    ):
        if isinstance(candidate_list, list):
            raw_tombstones.extend(candidate_list)

    raw_exhausted: List[Any] = []
    for candidate_list in (
        raw_epi.get("exhausted_implementation_findings"),
        state.get("exhausted_implementation_findings"),
    ):
        if isinstance(candidate_list, list):
            raw_exhausted.extend(candidate_list)

    # Prefer v2 cumulative_patch_hashes when present; fall back to v1 patch_history / canonical_patch_hashes
    raw_patches: List[Any] = []
    if isinstance(raw_epi.get("cumulative_patch_hashes"), list) and raw_epi["cumulative_patch_hashes"]:
        raw_patches = list(raw_epi["cumulative_patch_hashes"])
    else:
        for key in ("cumulative_patch_hashes", "patch_history", "canonical_patch_hashes"):
            if isinstance(state.get(key), list) and state[key]:
                raw_patches = list(state[key])
                break

    raw_matrix: List[Any] = []
    if isinstance(raw_epi.get("active_regression_test_matrix"), list) and raw_epi["active_regression_test_matrix"]:
        raw_matrix = list(raw_epi["active_regression_test_matrix"])
    elif isinstance(state.get("active_regression_test_matrix"), list):
        raw_matrix = list(state["active_regression_test_matrix"])

    existing_matrix_checksum = str(
        raw_epi.get("regression_test_matrix_checksum")
        or state.get("regression_test_matrix_checksum")
        or ""
    ).strip()

    existing_digests = raw_epi.get("historical_execution_digests")
    historical_digests: List[Dict[str, Any]] = [
        d for d in (existing_digests if isinstance(existing_digests, list) else [])
        if isinstance(d, dict) and d.get("sha256")
    ]

    episodic_memory: Dict[str, Any] = {
        "resolved_findings": raw_resolved,
        "unverified_tombstones": raw_tombstones,
        "exhausted_implementation_findings": raw_exhausted,
        "cumulative_patch_hashes": raw_patches,
        "active_regression_test_matrix": raw_matrix,
        "regression_test_matrix_checksum": existing_matrix_checksum,
        "historical_execution_digests": historical_digests,
    }
    if isinstance(raw_epi.get("archived_history_sha256"), str) and raw_epi["archived_history_sha256"].strip():
        episodic_memory["archived_history_sha256"] = raw_epi["archived_history_sha256"].strip()
    raw_archived_entries_cnt = raw_epi.get("archived_entries_count")
    if isinstance(raw_archived_entries_cnt, int) and not isinstance(raw_archived_entries_cnt, bool) and raw_archived_entries_cnt >= 0:
        episodic_memory["archived_entries_count"] = raw_archived_entries_cnt

    if isinstance(raw_epi.get("archived_resolved_sha256"), str) and raw_epi["archived_resolved_sha256"].strip():
        episodic_memory["archived_resolved_sha256"] = raw_epi["archived_resolved_sha256"].strip()
    raw_archived_resolved_cnt = raw_epi.get("archived_resolved_count")
    if isinstance(raw_archived_resolved_cnt, int) and not isinstance(raw_archived_resolved_cnt, bool) and raw_archived_resolved_cnt >= 0:
        episodic_memory["archived_resolved_count"] = raw_archived_resolved_cnt

    raw_archived_patch_pruned = raw_epi.get("archived_patch_hashes_pruned")
    if isinstance(raw_archived_patch_pruned, int) and not isinstance(raw_archived_patch_pruned, bool) and raw_archived_patch_pruned >= 0:
        episodic_memory["archived_patch_hashes_pruned"] = raw_archived_patch_pruned

    if not raw_matrix:
        raw_matrix_cnt = raw_epi.get("regression_test_matrix_count")
        if isinstance(raw_matrix_cnt, int) and not isinstance(raw_matrix_cnt, bool) and raw_matrix_cnt >= 0:
            episodic_memory["regression_test_matrix_count"] = raw_matrix_cnt

    epi_known = {
        "resolved_findings",
        "unverified_tombstones",
        "exhausted_implementation_findings",
        "cumulative_patch_hashes",
        "active_regression_test_matrix",
        "regression_test_matrix_checksum",
        "historical_execution_digests",
        "archived_history_sha256",
        "archived_entries_count",
        "archived_resolved_sha256",
        "archived_resolved_count",
        "archived_patch_hashes_pruned",
        "regression_test_matrix_count",
    }
    for k, v in raw_epi.items():
        if k not in epi_known:
            extra_prunable[f"episodic_memory.{k}"] = v

    # --- Tier 3: working_state ---
    raw_spend = raw_wrk.get("token_spend") if isinstance(raw_wrk.get("token_spend"), dict) else {}
    raw_cost = state.get("cumulative_cost") if isinstance(state.get("cumulative_cost"), dict) else {}
    prompt_tokens = max(0, _safe_int(raw_spend.get("prompt_tokens", 0), 0))
    completion_tokens = max(0, _safe_int(raw_spend.get("completion_tokens", 0), 0))
    tokens_consumed = max(
        0,
        _safe_int(
            raw_spend.get("tokens_consumed", raw_cost.get("tokens_consumed", 0)),
            0
        )
    )
    if tokens_consumed == 0 and (prompt_tokens + completion_tokens) > 0:
        tokens_consumed = prompt_tokens + completion_tokens
    financial_spend_usd = max(
        0.0,
        round(
            _safe_float(
                raw_spend.get("financial_spend_usd", raw_cost.get("financial_spend_usd", 0.0)),
                0.0
            ),
            6
        )
    )

    convergence_metrics: Dict[str, Any] = {}
    for k, v in raw_conv_existing.items():
        if isinstance(v, float) and not math.isfinite(v):
            raise ValueError(f"Non-finite float in 'working_state.convergence_metrics.{k}': {v!r}")
        if isinstance(v, (bool, int, float)):
            convergence_metrics[k] = v
        elif isinstance(v, str):
            if len(v.encode("utf-8")) <= 256:
                convergence_metrics[k] = v
            else:
                convergence_metrics[k] = _truncate_utf8_bytes(v, 256)
                extra_prunable[f"working_state.convergence_metrics.{k}"] = v
        else:
            extra_prunable[f"working_state.convergence_metrics.{k}"] = v

    convergence_metrics.setdefault("oscillation_detected", False)
    convergence_metrics["iterations_completed"] = iteration_index

    working_state: Dict[str, Any] = {
        "active_phase": str(raw_wrk.get("active_phase") or state.get("active_phase") or "INITIALIZED").strip(),
        "active_domain": str(raw_wrk.get("active_domain") or state.get("active_domain") or "global").strip(),
        "token_spend": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "tokens_consumed": tokens_consumed,
            "financial_spend_usd": financial_spend_usd,
        },
        "convergence_metrics": convergence_metrics,
    }
    if target_branch:
        working_state["target_branch"] = target_branch

    wrk_known = {
        "active_phase",
        "active_domain",
        "target_branch",
        "token_spend",
        "convergence_metrics",
        "active_git_head",
        "iteration_start_head",
        "integration_branch",
    }
    for k, v in raw_wrk.items():
        if k not in wrk_known:
            extra_prunable[f"working_state.{k}"] = v

    # Collect unknown/verbose top-level keys (e.g. iteration_history, turns, test_outputs, error_logs)
    top_known = {
        "$schema",
        "state_version",
        "iteration_index",
        "iteration_completed",
        "active_git_head",
        "iteration_start_head",
        "integration_branch",
        "target_branch",
        "semantic_memory",
        "episodic_memory",
        "working_state",
        "ast_cache_manifest",
        "global_symbol_count",
        "indexed_languages",
        "cumulative_resolved_findings",
        "resolved_findings",
        "unverified_tombstones",
        "exhausted_implementation_findings",
        "patch_history",
        "canonical_patch_hashes",
        "cumulative_patch_hashes",
        "active_regression_test_matrix",
        "regression_test_matrix_checksum",
        "cumulative_cost",
        "convergence_metrics",
        "active_phase",
        "active_domain",
    }
    for k, v in state.items():
        if k not in top_known:
            extra_prunable[k] = v

    v2_state: Dict[str, Any] = {
        "state_version": STATE_SCHEMA_VERSION,
        "iteration_index": iteration_index,
        "active_git_head": active_git_head,
        "iteration_start_head": iteration_start_head,
        "integration_branch": integration_branch,
        "semantic_memory": semantic_memory,
        "episodic_memory": episodic_memory,
        "working_state": working_state,
    }
    if target_branch and "target_branch" in state:
        v2_state["target_branch"] = target_branch

    return v2_state, migrated_from_v1, extra_prunable


def _roll_historical_digests(
    episodic_memory: Dict[str, Any],
    new_digests: List[Dict[str, Any]],
    max_entries: int = MAX_RETAINED_EXECUTION_DIGESTS
) -> None:
    """
    Appends new SHA-256 execution digests and rolls older entries beyond max_entries
    into a deterministic chained 'archived_history_sha256' so history never grows unbounded.
    """
    existing = episodic_memory.get("historical_execution_digests")
    combined: List[Dict[str, Any]] = list(existing) if isinstance(existing, list) else []
    combined.extend(new_digests)

    if max_entries <= 0:
        if combined:
            prev_chain = str(episodic_memory.get("archived_history_sha256") or "")
            prev_count = _safe_int(episodic_memory.get("archived_entries_count", 0), 0)
            chain_input = {"previous": prev_chain, "overflow": combined}
            episodic_memory["archived_history_sha256"] = _sha256_canonical_json(chain_input)
            episodic_memory["archived_entries_count"] = prev_count + len(combined)
        episodic_memory["historical_execution_digests"] = []
        return

    if len(combined) > max_entries:
        overflow = combined[:-max_entries]
        kept = combined[-max_entries:]
        prev_chain = str(episodic_memory.get("archived_history_sha256") or "")
        prev_count = _safe_int(episodic_memory.get("archived_entries_count", 0), 0)
        chain_input = {"previous": prev_chain, "overflow": overflow}
        episodic_memory["archived_history_sha256"] = _sha256_canonical_json(chain_input)
        episodic_memory["archived_entries_count"] = prev_count + len(overflow)
        episodic_memory["historical_execution_digests"] = kept
    else:
        episodic_memory["historical_execution_digests"] = combined


def _roll_older_resolved_findings(
    v2_state: Dict[str, Any],
    epi: Dict[str, Any],
    conv: Dict[str, Any],
    target_bytes: int,
    indent: Optional[int],
) -> Optional[bytes]:
    """
    Rolls older resolved_findings into deterministic chained archived_resolved_sha256
    and archived_resolved_count while keeping the most recent resolved IDs and
    keeping convergence_metrics.total_resolved accurate. Returns updated encoded bytes
    if archival reduced size, or None if skipped.
    """
    resolved = epi.get("resolved_findings") or []
    if len(resolved) <= 1:
        return None

    k_floor = min(len(resolved), 10) if len(resolved) > 10 else 1
    prev_res_sha = str(epi.get("archived_resolved_sha256") or "")
    prev_res_cnt = _safe_int(epi.get("archived_resolved_count", 0), 0)

    def _try_keep(k: int, try_indent: Optional[int]) -> bytes:
        archived_slice = resolved[:-k] if k > 0 else resolved
        epi["resolved_findings"] = resolved[-k:] if k > 0 else []
        epi["archived_resolved_sha256"] = _sha256_canonical_json({
            "previous": prev_res_sha,
            "archived_resolved": archived_slice,
        })
        epi["archived_resolved_count"] = prev_res_cnt + len(archived_slice)
        conv["total_resolved"] = len(epi["resolved_findings"]) + epi["archived_resolved_count"]
        return _serialize_json_bytes(v2_state, indent=try_indent)

    def _restore() -> None:
        epi["resolved_findings"] = resolved
        if prev_res_sha:
            epi["archived_resolved_sha256"] = prev_res_sha
        else:
            epi.pop("archived_resolved_sha256", None)
        if prev_res_cnt > 0:
            epi["archived_resolved_count"] = prev_res_cnt
        else:
            epi.pop("archived_resolved_count", None)
        conv["total_resolved"] = len(resolved) + prev_res_cnt

    if indent is not None:
        compact_all = _serialize_json_bytes(v2_state, indent=None)
        probe_floor = _try_keep(k_floor, indent)
        _restore()
        if len(probe_floor) > target_bytes and len(compact_all) <= target_bytes:
            return None
        eval_indent: Optional[int] = indent if len(probe_floor) <= target_bytes else None
    else:
        eval_indent = None

    baseline_at_eval = _serialize_json_bytes(v2_state, indent=eval_indent)
    if len(baseline_at_eval) <= target_bytes:
        return None

    probe_floor_eval = _try_keep(k_floor, eval_indent)
    if len(probe_floor_eval) <= target_bytes:
        lo, hi = k_floor, len(resolved) - 1
        best_k = k_floor
        while lo <= hi:
            mid = (lo + hi) // 2
            cand = _try_keep(mid, eval_indent)
            if len(cand) <= target_bytes:
                best_k = mid
                lo = mid + 1
            else:
                hi = mid - 1
        _try_keep(best_k, indent)
        return _serialize_json_bytes(v2_state, indent=indent)

    if k_floor > 1:
        probe_1 = _try_keep(1, eval_indent)
        if len(probe_1) <= target_bytes:
            lo, hi = 1, k_floor - 1
            best_k = 1
            while lo <= hi:
                mid = (lo + hi) // 2
                cand = _try_keep(mid, eval_indent)
                if len(cand) <= target_bytes:
                    best_k = mid
                    lo = mid + 1
                else:
                    hi = mid - 1
            _try_keep(best_k, indent)
            return _serialize_json_bytes(v2_state, indent=indent)

    compact_floor = _try_keep(k_floor, None)
    if len(compact_floor) < len(baseline_at_eval):
        _try_keep(k_floor, indent)
        return _serialize_json_bytes(v2_state, indent=indent)

    _restore()
    return None


def compact_workflow_state(
    state_path: str,
    threshold_bytes: int = STATE_COMPACTION_THRESHOLD_BYTES,
    target_bytes: int = STATE_COMPACTION_TARGET_BYTES,
    force: bool = False,
    max_patch_hashes: int = MAX_RETAINED_PATCH_HASHES,
    dry_run: bool = False
) -> Dict[str, Any]:
    """
    Deterministically compacts .workflow_state.json when its serialized size exceeds
    threshold_bytes (default 256 KB) or when force=True:
      1. Migrates legacy v1 flat state into v2.0.0 tripartite memory tiers.
      2. Prunes verbose historical test outputs, error logs, and iteration turns into
         SHA-256 execution checksums.
      3. Retains only the last max_patch_hashes (default 3) oscillation hashes in
         episodic_memory.cumulative_patch_hashes.
      4. Prunes resolved finding diffs/details to compact IDs + commit hashes.
      5. Enforces bounded output <= target_bytes (default 100 KB) via progressive
         pruning of non-essential payloads while strictly preserving ALL active
         tombstones, exhausted findings, git HEAD anchors, token spend, and
         convergence metrics.
      6. Atomically replaces state_path on disk (tempfile + flush + fsync + os.replace).
    """
    if not isinstance(threshold_bytes, int) or isinstance(threshold_bytes, bool) or threshold_bytes < 0:
        return {"status": "ERROR", "error": f"Invalid threshold_bytes: expected integer >= 0, got {threshold_bytes!r}"}
    if not isinstance(target_bytes, int) or isinstance(target_bytes, bool) or target_bytes <= 0:
        return {"status": "ERROR", "error": f"Invalid target_bytes: expected integer > 0, got {target_bytes!r}"}
    if not isinstance(max_patch_hashes, int) or isinstance(max_patch_hashes, bool) or max_patch_hashes < 1:
        return {"status": "ERROR", "error": f"Invalid max_patch_hashes: expected integer >= 1, got {max_patch_hashes!r}"}
    if not isinstance(force, bool):
        return {"status": "ERROR", "error": f"Invalid force: expected bool, got {type(force).__name__}"}
    if not isinstance(dry_run, bool):
        return {"status": "ERROR", "error": f"Invalid dry_run: expected bool, got {type(dry_run).__name__}"}

    if not state_path or not os.path.isfile(state_path):
        return {"status": "ERROR", "error": f"Workflow state file not found: {state_path}"}

    try:
        with open(state_path, "rb") as f:
            raw_bytes = f.read()
    except OSError as e:
        return {"status": "ERROR", "error": f"Failed to read workflow state file '{state_path}': {e}"}

    before_bytes = len(raw_bytes)
    try:
        raw_text = raw_bytes.decode("utf-8-sig")
        raw_data = json.loads(raw_text, parse_constant=_reject_non_finite_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as e:
        return {"status": "ERROR", "error": f"Corrupt JSON in workflow state file '{state_path}': {e}"}

    if not isinstance(raw_data, dict):
        return {
            "status": "ERROR",
            "error": f"Invalid workflow state root in '{state_path}': expected JSON object (dict), got {type(raw_data).__name__}"
        }

    type_err = _validate_workflow_state_types(raw_data)
    if type_err:
        return {"status": "ERROR", "error": type_err}

    needs_compaction = bool(force or (before_bytes > threshold_bytes))
    if not needs_compaction:
        epi = raw_data.get("episodic_memory") if isinstance(raw_data.get("episodic_memory"), dict) else {}
        tomb_list = epi.get("unverified_tombstones") if "unverified_tombstones" in epi else raw_data.get("unverified_tombstones")
        res_list = epi.get("resolved_findings") if "resolved_findings" in epi else raw_data.get("cumulative_resolved_findings", raw_data.get("resolved_findings"))
        exh_list = epi.get("exhausted_implementation_findings") if "exhausted_implementation_findings" in epi else raw_data.get("exhausted_implementation_findings")
        hist_list, _ = _extract_patch_history_from_state(raw_data)
        return {
            "status": "SKIPPED",
            "compacted": False,
            "migrated_from_v1": False,
            "state_path": state_path,
            "state_version": str(raw_data.get("state_version") or "1.0.0"),
            "before_bytes": before_bytes,
            "after_bytes": before_bytes,
            "threshold_bytes": threshold_bytes,
            "target_bytes": target_bytes,
            "bytes_saved": 0,
            "within_target_budget": before_bytes <= target_bytes,
            "preserved_tombstones": len(tomb_list) if isinstance(tomb_list, list) else 0,
            "preserved_resolved_findings": len(res_list) if isinstance(res_list, list) else 0,
            "preserved_exhausted_findings": len(exh_list) if isinstance(exh_list, list) else 0,
            "retained_patch_hashes": len(hist_list),
            "pruned_sections": [],
            "dry_run": bool(dry_run),
        }

    # --- Pass 1: Migrate to v2 & Deterministic Pruning ---
    try:
        v2_state, migrated_from_v1, extra_prunable = migrate_workflow_state_v1_to_v2(raw_data)
        epi = v2_state["episodic_memory"]
        wrk = v2_state["working_state"]
        pruned_sections: List[str] = []
        new_digests: List[Dict[str, Any]] = []

        # 1a. Hash and prune verbose extra sections / iteration turn logs
        for key in sorted(extra_prunable.keys()):
            blob = extra_prunable[key]
            blob_bytes = len(json.dumps(
                blob,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8"))
            pruned_sections.append(key)
            digest_entry: Dict[str, Any] = {
                "source": key,
                "sha256": _sha256_canonical_json(blob),
                "pruned_bytes": blob_bytes,
            }
            if isinstance(blob, list):
                digest_entry["item_count"] = len(blob)
            new_digests.append(digest_entry)

        # 1b. Deduplicate and compact resolved_findings (prune verbose diffs to commit hashes)
        compacted_resolved: List[Any] = []
        seen_resolved_ids: Dict[str, int] = {}
        resolved_had_pruning = False
        for item in epi["resolved_findings"]:
            c_item, was_pruned = _compact_resolved_finding(item)
            if was_pruned:
                resolved_had_pruning = True
            if c_item is None:
                continue
            if isinstance(c_item, str):
                base_id = c_item.split("@", 1)[0].strip()
                dedup_key = base_id or c_item
            else:
                dedup_key = c_item.get("finding_id") or c_item.get("commit_hash") or _sha256_canonical_json(c_item)
            if dedup_key in seen_resolved_ids:
                idx = seen_resolved_ids[dedup_key]
                existing_entry = compacted_resolved[idx]
                # Upgrade bare string ID to richer dict or id@commit string if available
                if isinstance(existing_entry, str) and isinstance(c_item, dict):
                    compacted_resolved[idx] = c_item
                elif isinstance(existing_entry, str) and isinstance(c_item, str) and "@" in c_item and "@" not in existing_entry:
                    compacted_resolved[idx] = c_item
            else:
                seen_resolved_ids[dedup_key] = len(compacted_resolved)
                compacted_resolved.append(c_item)
        epi["resolved_findings"] = compacted_resolved
        if resolved_had_pruning:
            pruned_sections.append("episodic_memory.resolved_findings.verbose_details")

        # 1c. Preserve ALL active unverified tombstones (deduplicated by signature_hash / canonical_key)
        compacted_tombstones: List[Any] = []
        seen_tombstones: Set[str] = set()
        tombstones_had_pruning = False
        for item in epi["unverified_tombstones"]:
            c_item, was_pruned = _compact_tombstone_entry(item)
            if was_pruned:
                tombstones_had_pruning = True
            if c_item is None:
                continue
            if isinstance(c_item, dict):
                t_key = str(c_item.get("signature_hash") or c_item.get("canonical_key") or _sha256_canonical_json(c_item))
            else:
                t_key = str(c_item)
            if t_key not in seen_tombstones:
                seen_tombstones.add(t_key)
                compacted_tombstones.append(c_item)
        epi["unverified_tombstones"] = compacted_tombstones
        if tombstones_had_pruning:
            pruned_sections.append("episodic_memory.unverified_tombstones.verbose_attachments")

        # 1d. Preserve ALL exhausted implementation findings
        compacted_exhausted: List[Any] = []
        seen_exhausted: Set[str] = set()
        exhausted_had_pruning = False
        for item in epi["exhausted_implementation_findings"]:
            c_item, was_pruned = _compact_exhausted_entry(item)
            if was_pruned:
                exhausted_had_pruning = True
            if c_item is None:
                continue
            if isinstance(c_item, dict):
                e_key = f"{c_item.get('finding_id', '')}::{c_item.get('signature_hash', '')}"
                if e_key == "::":
                    e_key = _sha256_canonical_json(c_item)
            else:
                e_key = str(c_item)
            if e_key not in seen_exhausted:
                seen_exhausted.add(e_key)
                compacted_exhausted.append(c_item)
        epi["exhausted_implementation_findings"] = compacted_exhausted
        if exhausted_had_pruning:
            pruned_sections.append("episodic_memory.exhausted_implementation_findings.verbose_attachments")

        # 1e. Retain only the last max_patch_hashes (default 3) oscillation hashes
        normalized_hashes: List[str] = []
        for raw_h in epi["cumulative_patch_hashes"]:
            nh = _normalize_patch_hash_entry(raw_h)
            if nh:
                normalized_hashes.append(nh)
        prev_pruned_patches = _safe_int(epi.get("archived_patch_hashes_pruned", 0), 0)
        total_hashes_before = len(normalized_hashes)
        pruned_this_round = 0
        if total_hashes_before > max_patch_hashes:
            pruned_hashes = normalized_hashes[:-max_patch_hashes]
            pruned_this_round = len(pruned_hashes)
            new_digests.append({
                "source": "episodic_memory.cumulative_patch_hashes.pruned",
                "sha256": _sha256_canonical_json(pruned_hashes),
                "item_count": pruned_this_round,
                "pruned_bytes": len(json.dumps(pruned_hashes, allow_nan=False).encode("utf-8")),
            })
            pruned_sections.append("episodic_memory.cumulative_patch_hashes")
        epi["cumulative_patch_hashes"] = normalized_hashes[-max_patch_hashes:]
        cumulative_pruned_patches = prev_pruned_patches + pruned_this_round
        if cumulative_pruned_patches > 0:
            epi["archived_patch_hashes_pruned"] = cumulative_pruned_patches

        # 1f. Compact regression test matrix and compute deterministic checksum
        compacted_matrix: List[Any] = []
        seen_matrix_ids: Set[str] = set()
        matrix_had_pruning = False
        for item in epi["active_regression_test_matrix"]:
            c_item, was_pruned = _compact_regression_matrix_entry(item)
            if was_pruned:
                matrix_had_pruning = True
            if c_item is None:
                continue
            m_key = c_item if isinstance(c_item, str) else (c_item.get("test_identifier") or _sha256_canonical_json(c_item))
            if m_key not in seen_matrix_ids:
                seen_matrix_ids.add(m_key)
                compacted_matrix.append(c_item)
        epi["active_regression_test_matrix"] = compacted_matrix
        if compacted_matrix:
            epi["regression_test_matrix_checksum"] = _sha256_canonical_json(compacted_matrix)
        if matrix_had_pruning:
            pruned_sections.append("episodic_memory.active_regression_test_matrix.verbose_outputs")

        # 1g. Roll execution digests with bounded tail
        _roll_historical_digests(epi, new_digests, max_entries=MAX_RETAINED_EXECUTION_DIGESTS)

        # 1h. Refresh convergence_metrics summary counts while preserving all existing metrics
        conv = wrk["convergence_metrics"]
        conv["iterations_completed"] = v2_state["iteration_index"]
        archived_resolved_count = _safe_int(epi.get("archived_resolved_count", 0), 0)
        conv["total_resolved"] = len(epi["resolved_findings"]) + archived_resolved_count
        conv["total_unverified_tombstones"] = len(epi["unverified_tombstones"])
        conv["total_exhausted"] = len(epi["exhausted_implementation_findings"])
        cumulative_seen_patches = cumulative_pruned_patches + len(epi["cumulative_patch_hashes"])
        if cumulative_seen_patches > 0:
            conv["total_patch_hashes_seen"] = max(
                _safe_int(conv.get("total_patch_hashes_seen", 0), 0),
                cumulative_seen_patches,
            )

        # --- Pass 2: Progressive Bounded Pruning to Guarantee <= target_bytes (100 KB) ---
        indent: Optional[int] = 2
        encoded = _serialize_json_bytes(v2_state, indent=indent)

        # Step 2a: Collapse rolling digest list into single chained SHA-256
        if len(encoded) > target_bytes and epi.get("historical_execution_digests"):
            _roll_historical_digests(epi, [], max_entries=0)
            pruned_sections.append("episodic_memory.historical_execution_digests.collapsed")
            encoded = _serialize_json_bytes(v2_state, indent=indent)

        # Step 2b: Drop resolved_files/diff_sha256 from resolved_findings (commit_hash suffices via git show)
        if len(encoded) > target_bytes and epi["resolved_findings"]:
            trimmed_resolved: List[Any] = []
            for entry in epi["resolved_findings"]:
                if isinstance(entry, dict):
                    minimal: Dict[str, Any] = {}
                    if entry.get("finding_id"):
                        minimal["finding_id"] = entry["finding_id"]
                    if entry.get("commit_hash"):
                        minimal["commit_hash"] = entry["commit_hash"]
                    trimmed_resolved.append(minimal if minimal else entry)
                else:
                    trimmed_resolved.append(entry)
            epi["resolved_findings"] = trimmed_resolved
            pruned_sections.append("episodic_memory.resolved_findings.files_pruned")
            encoded = _serialize_json_bytes(v2_state, indent=indent)

        # Step 2c: Collapse resolved_findings objects to compact finding_id strings
        if len(encoded) > target_bytes and epi["resolved_findings"]:
            id_only: List[str] = []
            seen_step2c: Dict[str, int] = {}
            for entry in epi["resolved_findings"]:
                if isinstance(entry, dict):
                    fid = str(entry.get("finding_id") or "").strip()
                    csha = str(entry.get("commit_hash") or "").strip()
                    if fid and csha:
                        s_entry = f"{fid}@{csha[:12]}"
                    elif fid:
                        s_entry = fid
                    elif csha:
                        s_entry = csha[:12]
                    else:
                        continue
                else:
                    s_entry = str(entry)
                base = s_entry.split("@", 1)[0].strip() or s_entry
                if base in seen_step2c:
                    prev_idx = seen_step2c[base]
                    if "@" in s_entry and "@" not in id_only[prev_idx]:
                        id_only[prev_idx] = s_entry
                else:
                    seen_step2c[base] = len(id_only)
                    id_only.append(s_entry)
            epi["resolved_findings"] = id_only
            conv["total_resolved"] = len(id_only) + _safe_int(epi.get("archived_resolved_count", 0), 0)
            pruned_sections.append("episodic_memory.resolved_findings.id_only")
            encoded = _serialize_json_bytes(v2_state, indent=indent)

        # Step 2d: Collapse regression test matrix list to checksum + count
        if len(encoded) > target_bytes and epi["active_regression_test_matrix"]:
            epi["regression_test_matrix_count"] = len(epi["active_regression_test_matrix"])
            epi["active_regression_test_matrix"] = []
            pruned_sections.append("episodic_memory.active_regression_test_matrix.checksum_only")
            encoded = _serialize_json_bytes(v2_state, indent=indent)

        # Step 2e: Strip redundant non-identity fields from tombstones/exhausted and roll extra convergence_metrics
        if len(encoded) > target_bytes:
            step2e_updated = False
            if epi["unverified_tombstones"]:
                tomb_keep = (
                    "signature_hash",
                    "file_path",
                    "symbol_name",
                    "category",
                    "ast_kind",
                    "suppressed_in_iteration",
                )
                stripped_tombs: List[Any] = []
                tomb_changed = False
                for t in epi["unverified_tombstones"]:
                    if isinstance(t, dict):
                        nt = {k: t[k] for k in tomb_keep if k in t}
                        if len(nt) != len(t):
                            tomb_changed = True
                        stripped_tombs.append(nt)
                    else:
                        stripped_tombs.append(t)
                if tomb_changed:
                    epi["unverified_tombstones"] = stripped_tombs
                    pruned_sections.append("episodic_memory.unverified_tombstones.redundant_fields")
                    step2e_updated = True

            if epi["exhausted_implementation_findings"]:
                exh_keep = (
                    "finding_id",
                    "file_path",
                    "symbol_name",
                    "category",
                    "signature_hash",
                    "ast_kind",
                    "outcome",
                    "attempts",
                )
                stripped_exh: List[Any] = []
                exh_changed = False
                for e in epi["exhausted_implementation_findings"]:
                    if isinstance(e, dict):
                        ne = {k: e[k] for k in exh_keep if k in e}
                        if len(ne) != len(e):
                            exh_changed = True
                        stripped_exh.append(ne)
                    else:
                        stripped_exh.append(e)
                if exh_changed:
                    epi["exhausted_implementation_findings"] = stripped_exh
                    pruned_sections.append("episodic_memory.exhausted_implementation_findings.optional_fields")
                    step2e_updated = True

            extra_conv = {k: conv[k] for k in sorted(conv.keys()) if k not in _CORE_CONVERGENCE_METRIC_KEYS}
            if extra_conv:
                prev_chain = str(epi.get("archived_history_sha256") or "")
                prev_ent_cnt = _safe_int(epi.get("archived_entries_count", 0), 0)
                epi["archived_history_sha256"] = _sha256_canonical_json({
                    "previous": prev_chain,
                    "source": "working_state.convergence_metrics",
                    "overflow": extra_conv,
                })
                epi["archived_entries_count"] = prev_ent_cnt + len(extra_conv)
                for k in extra_conv:
                    del conv[k]
                pruned_sections.append("working_state.convergence_metrics.extra_keys")
                step2e_updated = True

            if step2e_updated:
                encoded = _serialize_json_bytes(v2_state, indent=indent)

        # Step 2f: Roll older resolved_findings into archived_resolved_sha256 + count
        if len(encoded) > target_bytes and epi["resolved_findings"]:
            rolled_encoded = _roll_older_resolved_findings(
                v2_state=v2_state,
                epi=epi,
                conv=conv,
                target_bytes=target_bytes,
                indent=indent,
            )
            if rolled_encoded is not None:
                encoded = rolled_encoded
                pruned_sections.append("episodic_memory.resolved_findings.archived_older")

        # Step 2g: Switch to compact JSON formatting (no indentation whitespace)
        if len(encoded) > target_bytes:
            indent = None
            encoded = _serialize_json_bytes(v2_state, indent=indent)
            pruned_sections.append("json.compact_serialization")
    except (TypeError, ValueError) as e:
        return {"status": "ERROR", "error": f"Invalid workflow state data during compaction: {e}"}

    after_bytes = len(encoded)
    if not dry_run:
        try:
            after_bytes = _atomic_write_bytes(state_path, encoded)
        except OSError as e:
            return {"status": "ERROR", "error": f"Failed to atomically write compacted state '{state_path}': {e}"}

    within_target_budget = after_bytes <= target_bytes
    status = "COMPACTED" if within_target_budget else "COMPACTED_OVER_BUDGET"

    return {
        "status": status,
        "compacted": True,
        "migrated_from_v1": migrated_from_v1,
        "state_path": state_path,
        "state_version": v2_state["state_version"],
        "before_bytes": before_bytes,
        "after_bytes": after_bytes,
        "threshold_bytes": threshold_bytes,
        "target_bytes": target_bytes,
        "bytes_saved": before_bytes - after_bytes,
        "within_target_budget": within_target_budget,
        "preserved_tombstones": len(epi["unverified_tombstones"]),
        "preserved_resolved_findings": len(epi["resolved_findings"]),
        "archived_resolved_count": _safe_int(epi.get("archived_resolved_count", 0), 0),
        "preserved_exhausted_findings": len(epi["exhausted_implementation_findings"]),
        "retained_patch_hashes": len(epi["cumulative_patch_hashes"]),
        "pruned_sections": pruned_sections,
        "dry_run": bool(dry_run),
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


# ==============================================================================
# 6b. Gate 2 120-Second Process-Tree Timeout Guard & Delta Regression Engine
# ==============================================================================

DEFAULT_TEST_TIMEOUT_SECONDS = 120
SUPPORTED_TEST_FRAMEWORKS = (
    "auto",
    "pytest",
    "unittest",
    "jest",
    "vitest",
    "dotnet",
    "cargo",
    "go",
)

_ANSI_ESCAPE_RE = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])"
)


def _strip_ansi(text: str) -> str:
    """Strips ANSI escape sequences and normalizes CRLF / CR line endings to LF."""
    if not text:
        return ""
    cleaned = _ANSI_ESCAPE_RE.sub("", text)
    return cleaned.replace("\r\n", "\n").replace("\r", "\n")


def _decode_maybe_bytes(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, bytes):
        return val.decode("utf-8", errors="replace")
    return str(val)


def _atomic_write_text(target_path: str, content: str) -> None:
    """Atomically writes UTF-8 text to target_path via temp file + fsync + os.replace."""
    abs_path = os.path.abspath(target_path)
    parent_dir = os.path.dirname(abs_path) or "."
    os.makedirs(parent_dir, exist_ok=True)
    tmp_path: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=parent_dir,
            prefix=".de_tmp_",
            suffix=".tmp",
            delete=False,
        ) as tmp_f:
            tmp_path = tmp_f.name
            tmp_f.write(content)
            tmp_f.flush()
            os.fsync(tmp_f.fileno())
        os.replace(tmp_path, abs_path)
        tmp_path = None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _atomic_write_json(target_path: str, payload: Any) -> None:
    _atomic_write_text(target_path, json.dumps(payload, indent=2) + "\n")


def _maybe_save_command_log(
    save_log: Optional[str],
    exec_info: Optional[Dict[str, Any]],
) -> Tuple[Optional[str], Optional[str]]:
    """
    Persists combined stdout/stderr to save_log ONLY if the subprocess actually ran
    (exited or timed out), preventing empty error runs from clobbering prior logs.
    """
    if not save_log or not exec_info:
        return None, None
    did_run = exec_info.get("status") != "ERROR" and (
        exec_info.get("exit_code") is not None or bool(exec_info.get("timed_out"))
    )
    if not did_run or exec_info.get("combined_output") is None:
        return None, None
    try:
        _atomic_write_text(str(save_log), str(exec_info.get("combined_output") or ""))
        return str(save_log).replace("\\", "/"), None
    except OSError as e:
        return None, str(e)


def _validate_timeout_seconds(timeout_seconds: Any) -> Tuple[Optional[float], Optional[str]]:
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)):
        return None, f"Invalid timeout '{timeout_seconds}': timeout must be a positive number"
    val = float(timeout_seconds)
    if not math.isfinite(val) or val <= 0.0:
        return None, f"Invalid timeout '{timeout_seconds}': timeout must be strictly > 0"
    return val, None


def _terminate_process_tree(proc: subprocess.Popen) -> None:
    """
    Forcefully terminates a subprocess and its entire child process tree across
    Windows (taskkill /F /T /PID + kill fallback) and POSIX (os.killpg SIGKILL
    + kill fallback), preventing hung grandchild processes from holding pipes
    or worktree file locks.
    """
    pid = getattr(proc, "pid", None)
    if pid is None:
        return

    if sys.platform.startswith("win"):
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            )
        except Exception:
            pass
        try:
            proc.kill()
        except OSError:
            pass
    else:
        try:
            os.killpg(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.kill()
            except OSError:
                pass


def run_command_with_timeout(
    command: Any,
    cwd: str = ".",
    timeout_seconds: float = DEFAULT_TEST_TIMEOUT_SECONDS,
    env: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Executes a test/reproduction command with an enforced timeout guard (default 120s),
    safe UTF-8 capture, and cross-platform process-tree termination on timeout.
    """
    timeout_val, timeout_err = _validate_timeout_seconds(timeout_seconds)
    if timeout_err is not None or timeout_val is None:
        return {
            "status": "ERROR",
            "timed_out": False,
            "exit_code": None,
            "timeout_seconds": timeout_seconds,
            "duration_ms": 0,
            "command": command,
            "cwd": cwd,
            "stdout": "",
            "stderr": "",
            "combined_output": "",
            "error": timeout_err,
        }

    use_shell = False
    if isinstance(command, str):
        if not command.strip():
            return {
                "status": "ERROR",
                "timed_out": False,
                "exit_code": None,
                "timeout_seconds": timeout_val,
                "duration_ms": 0,
                "command": command,
                "cwd": cwd,
                "stdout": "",
                "stderr": "",
                "combined_output": "",
                "error": "Command must be a non-empty string or argument list",
            }
        use_shell = True
    elif isinstance(command, list) and command and all(isinstance(a, str) for a in command):
        use_shell = False
    else:
        return {
            "status": "ERROR",
            "timed_out": False,
            "exit_code": None,
            "timeout_seconds": timeout_val,
            "duration_ms": 0,
            "command": command,
            "cwd": cwd,
            "stdout": "",
            "stderr": "",
            "combined_output": "",
            "error": "Command must be a non-empty string or list of strings",
        }

    target_cwd = cwd or "."
    if not os.path.isdir(target_cwd):
        return {
            "status": "TEST_HARNESS_ERROR",
            "timed_out": False,
            "exit_code": None,
            "timeout_seconds": timeout_val,
            "duration_ms": 0,
            "command": command,
            "cwd": target_cwd,
            "stdout": "",
            "stderr": "",
            "combined_output": "",
            "error": f"Working directory does not exist: {target_cwd}",
        }

    proc_env = os.environ.copy()
    if env:
        proc_env.update({str(k): str(v) for k, v in env.items()})

    popen_kwargs: Dict[str, Any] = {
        "cwd": target_cwd,
        "shell": use_shell,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "env": proc_env,
    }
    if sys.platform.startswith("win"):
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        popen_kwargs["start_new_session"] = True

    start_mono = time.monotonic()
    try:
        proc = subprocess.Popen(command, **popen_kwargs)
    except Exception as e:
        duration_ms = max(1, int((time.monotonic() - start_mono) * 1000))
        return {
            "status": "TEST_HARNESS_ERROR",
            "timed_out": False,
            "exit_code": None,
            "timeout_seconds": timeout_val,
            "duration_ms": duration_ms,
            "command": command,
            "cwd": os.path.abspath(target_cwd),
            "stdout": "",
            "stderr": "",
            "combined_output": "",
            "error": f"Failed to start command: {e}",
        }

    try:
        stdout_text, stderr_text = proc.communicate(timeout=timeout_val)
        duration_ms = max(1, int((time.monotonic() - start_mono) * 1000))
        stdout_str = _decode_maybe_bytes(stdout_text)
        stderr_str = _decode_maybe_bytes(stderr_text)
        combined = stdout_str + ("\n" + stderr_str if stdout_str and stderr_str and not stdout_str.endswith("\n") else stderr_str)
        return {
            "status": "PASSED" if proc.returncode == 0 else "FAILED",
            "timed_out": False,
            "exit_code": proc.returncode,
            "timeout_seconds": timeout_val,
            "duration_ms": duration_ms,
            "command": command,
            "cwd": os.path.abspath(target_cwd),
            "stdout": stdout_str,
            "stderr": stderr_str,
            "combined_output": combined,
            "error": None,
        }
    except subprocess.TimeoutExpired as exc:
        partial_out = _decode_maybe_bytes(exc.output)
        partial_err = _decode_maybe_bytes(exc.stderr)
        _terminate_process_tree(proc)

        tail_out = ""
        tail_err = ""
        try:
            t_out, t_err = proc.communicate(timeout=5)
            tail_out = _decode_maybe_bytes(t_out)
            tail_err = _decode_maybe_bytes(t_err)
        except subprocess.TimeoutExpired:
            for stream in (proc.stdout, proc.stderr):
                try:
                    if stream is not None:
                        stream.close()
                except OSError:
                    pass
            try:
                proc.kill()
            except OSError:
                pass
            try:
                proc.wait(timeout=2)
            except Exception:
                pass
        except Exception:
            for stream in (proc.stdout, proc.stderr):
                try:
                    if stream is not None:
                        stream.close()
                except OSError:
                    pass

        duration_ms = max(1, int((time.monotonic() - start_mono) * 1000))
        stdout_str = partial_out + tail_out
        stderr_str = partial_err + tail_err
        combined = stdout_str + ("\n" + stderr_str if stdout_str and stderr_str and not stdout_str.endswith("\n") else stderr_str)
        return {
            "status": "TEST_TIMEOUT_EXCEEDED",
            "timed_out": True,
            "exit_code": None,
            "timeout_seconds": timeout_val,
            "duration_ms": duration_ms,
            "command": command,
            "cwd": os.path.abspath(target_cwd),
            "stdout": stdout_str,
            "stderr": stderr_str,
            "combined_output": combined,
            "error": f"Test execution timed out after {timeout_val}s; terminated process tree (PID {proc.pid}).",
        }


def detect_test_framework(log_text: str) -> str:
    """
    Detects the test runner framework from raw or ANSI-colored test output.
    Returns one of: pytest, unittest, vitest, jest, dotnet, cargo, go, or unknown.
    """
    clean = _strip_ansi(log_text or "")
    if not clean.strip():
        return "unknown"

    scores: Dict[str, int] = {
        "pytest": 0,
        "unittest": 0,
        "vitest": 0,
        "jest": 0,
        "dotnet": 0,
        "cargo": 0,
        "go": 0,
    }

    # pytest signatures
    if re.search(r"={3,}\s*test session starts\s*={3,}", clean):
        scores["pytest"] += 5
    if re.search(r"={3,}\s*short test summary info\s*={3,}", clean):
        scores["pytest"] += 5
    if re.search(r"(?m)^(?:FAILED|ERROR)\s+\S+::\S+", clean):
        scores["pytest"] += 4
    if re.search(r"(?m)^\S+::\S+\s+(?:PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)\b", clean):
        scores["pytest"] += 4
    if re.search(r"(?m)^_*\s*ERROR\s+collecting\s+\S+", clean):
        scores["pytest"] += 5
    if re.search(r"(?m)^!*\s*Interrupted:\s+\d+\s+errors?\s+during collection", clean):
        scores["pytest"] += 5
    if re.search(r"(?m)^ERROR\s+\S+\.py(?:\s+-.*)?$", clean):
        scores["pytest"] += 3
    if re.search(r"(?m)^collected\s+\d+\s+items?\b", clean):
        scores["pytest"] += 3
    if re.search(
        r"(?m)^=*\s*(?:\d+\s+(?:failed|passed|errors?|skipped|xfailed|xpassed|deselected))(?:,\s+\d+\s+(?:passed|failed|skipped|errors?|warnings?|xfailed|xpassed|deselected))*\s+in\s+[0-9.]+s(?:\s*=*|\s+\([^)]+\)\s*=*)?$",
        clean,
    ):
        scores["pytest"] += 2
    if re.search(r"(?m)^INTERNALERROR>", clean):
        scores["pytest"] += 4

    # unittest signatures
    if re.search(r"(?m)^Ran\s+\d+\s+tests?\s+in\s+[0-9.]+s\s*$", clean):
        scores["unittest"] += 6
    if re.search(r"(?m)^(?:FAIL|ERROR|UNEXPECTED SUCCESS):\s+[A-Za-z_][A-Za-z0-9_.]*\s+\([^)\n]+\)", clean):
        scores["unittest"] += 5
    if re.search(r"(?m)^FAILED\s+\([^)\n]*\b(?:failures|errors|unexpected successes)=[1-9]\d*", clean):
        scores["unittest"] += 5
    if re.search(r"(?m)^[A-Za-z_][A-Za-z0-9_]*\s+\([^)\n]+\)\s+\.\.\.\s+(?:ok|FAIL|ERROR|skipped|unexpected success)\b", clean):
        scores["unittest"] += 4

    # vitest signatures (check before/alongside jest because they share ✕/×)
    if re.search(r"⎯{3,}\s*Failed (?:Tests|Suites)\b", clean):
        scores["vitest"] += 6
    if re.search(r"(?m)^\s*Test Files\s+\d+\b", clean):
        scores["vitest"] += 5
    if re.search(r"(?m)^\s*Errors\s+[1-9]\d*\s+errors?\b", clean):
        scores["vitest"] += 4
    if re.search(r"(?m)^\s*RUN\s+v\d+\.\d+", clean) and ("vitest" in clean.lower() or "Test Files" in clean or "❯" in clean):
        scores["vitest"] += 4
    if re.search(r"(?m)^\s*FAIL\s+\S+\s+>\s+.+", clean):
        scores["vitest"] += 5
    if re.search(r"(?m)^\s*❯\s+\S+\.(?:test|spec)\.[cm]?[jt]sx?\b", clean):
        scores["vitest"] += 4

    # jest signatures
    if re.search(r"(?m)^Test Suites:\s+", clean):
        scores["jest"] += 6
    if re.search(r"(?m)^\s*●\s+Test suite failed to run\b", clean):
        scores["jest"] += 6
    if re.search(r"(?m)^\s*●\s+.+", clean):
        scores["jest"] += 4
    if re.search(r"(?m)^(?:FAIL|PASS)\s+\S+\.(?:test|spec)\.[cm]?[jt]sx?(?:\s+\([0-9.]+\s*m?s\))?\s*$", clean):
        scores["jest"] += 4
    if re.search(r"(?m)^\s*[✕×✗]\s+.+\(\d+\s*m?s\)\s*$", clean):
        scores["jest"] += 2
    elif re.search(r"(?m)^\s*[✕×✗]\s+\S", clean):
        scores["jest"] += 1

    # dotnet signatures
    if re.search(r"(?m)^\s*Starting test execution,\s+please wait", clean):
        scores["dotnet"] += 5
    if re.search(r"(?m)^\s*Test Run (?:Failed|Successful|Aborted)\.", clean):
        scores["dotnet"] += 5
    if re.search(r"(?m)^\s*(?:Failed!|Passed!)\s+-\s+Failed:\s+\d+", clean):
        scores["dotnet"] += 6
    if re.search(r"(?m)^\s*\[xUnit\.net\s+", clean):
        scores["dotnet"] += 5
    if re.search(r"(?m)^\s*Failed\s+[A-Za-z_][A-Za-z0-9_.+<>`]+(?:\([^)\n]*\))?\s+\[(?:<\s*)?\d+(?:\.\d+)?\s*(?:ms|s|m|h)\]\s*$", clean):
        scores["dotnet"] += 5
    if re.search(r"(?m)^\s*Build FAILED\.", clean) or re.search(
        r"(?m)^\s*(?:.+?\(\d+(?:,\d+)?\):\s+|(?:MSBUILD|CSC|VBC|FSC|[^\s:]+(?:\.[^\s:]+)?|[A-Za-z]:[^:]+)\s*:\s+)?error\s+(?:CS|MSB|NU|FS|VB)\d+\s*:",
        clean,
    ):
        scores["dotnet"] += 4

    # cargo signatures
    if re.search(r"(?m)^running\s+\d+\s+tests?\s*$", clean):
        scores["cargo"] += 5
    if re.search(r"(?m)^test result:\s+(?:ok|FAILED)\.\s+\d+\s+passed;", clean):
        scores["cargo"] += 6
    if re.search(r"(?m)^test\s+\S+(?:\s+-\s+.*)?\s+\.\.\.\s+(?:ok|FAILED|ignored)\s*$", clean):
        scores["cargo"] += 5
    if (
        re.search(r"(?m)^error\[E\d+\]:", clean)
        or re.search(r"(?m)^error:\s+could not compile\b", clean)
        or re.search(r"process didn't exit successfully:.*(?:\(signal:|exit code:\s*0xc000)", clean, re.IGNORECASE)
    ):
        scores["cargo"] += 4

    # go signatures
    if re.search(r"(?m)^=== (?:RUN|PAUSE|CONT)\s+(?:Test|Example|Fuzz)", clean):
        scores["go"] += 5
    if re.search(r"(?m)^\s*---\s+(?:PASS|FAIL|SKIP):\s+(?:Test|Example|Fuzz)", clean):
        scores["go"] += 6
    if re.search(r"(?m)^(?:ok|FAIL)\s+\S+\s+(?:[0-9.]+s|\(cached\)|\[build failed\]|\[setup failed\])", clean):
        scores["go"] += 5
    if re.search(r"(?m)^#\s+\S+\s+\[\S+\.test\]\s*$", clean):
        scores["go"] += 4

    best_fw = max(scores, key=lambda k: scores[k])
    if scores[best_fw] <= 0:
        return "unknown"
    return best_fw


def _extract_pytest_nodeid(rest: str) -> str:
    """
    Extracts a pytest nodeid from the remainder after 'FAILED ' or 'ERROR ',
    preserving ' - ' substrings nested inside parameterized '[...]' brackets.
    """
    s = rest.strip()
    if not s:
        return ""
    depth = 0
    for i in range(len(s) - 2):
        ch = s[i]
        if ch == "[":
            depth += 1
        elif ch == "]" and depth > 0:
            depth -= 1
        elif depth == 0 and s[i:i + 3] == " - ":
            return s[:i].strip()
    return s


def _parse_pytest_failures(clean: str) -> Tuple[List[str], List[str], bool]:
    failures: Set[str] = set()
    harness_errors: List[str] = []
    runner_reported_failure = False

    for line in clean.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue

        # Fatal collection / internal / usage errors
        if re.match(r"^_*\s*ERROR\s+collecting\s+", stripped):
            harness_errors.append(stripped)
            continue
        if stripped.startswith("INTERNALERROR>"):
            harness_errors.append(stripped)
            continue
        if re.match(r"^!*\s*Interrupted:\s+\d+\s+errors?\s+during collection", stripped):
            harness_errors.append(stripped)
            continue
        if re.match(r"^ERROR:\s+(?:usage:|file or directory not found:)", stripped):
            harness_errors.append(stripped)
            continue
        if re.match(r"^ERROR\s+\S+\.py(?:\s+-.*)?$", stripped) and "::" not in stripped.split(" - ", 1)[0]:
            harness_errors.append(stripped)
            continue

        # Summary line format: "FAILED path/to/test.py::TestCls::test_x - AssertionError..."
        # or "ERROR path/to/test.py::test_x - RuntimeError..."
        m_sum = re.match(r"^(?:FAILED|ERROR)\s+(.+)$", stripped)
        if m_sum:
            rest = m_sum.group(1).strip()
            nodeid = _extract_pytest_nodeid(rest)
            file_part = nodeid.split("::", 1)[0] if "::" in nodeid else ""
            if (
                "::" in nodeid
                and not nodeid.startswith(("collecting ", "at setup of ", "at teardown of "))
                and (file_part.endswith(".py") or "/" in file_part or "\\" in file_part)
            ):
                failures.add(nodeid)
                continue

        # Verbose inline format: "tests/test_a.py::TestX::test_y FAILED [ 50%]"
        m_verb = re.match(r"^(\S+::.+?)\s+(?:FAILED|ERROR)(?:\s+\[\s*\d+%\])?\s*$", stripped)
        if m_verb:
            nodeid = m_verb.group(1).strip()
            file_part = nodeid.split("::", 1)[0]
            if file_part.endswith(".py") or "/" in file_part or "\\" in file_part:
                failures.add(nodeid)
            continue

        # Failure summary indicator (e.g., "=== 2 failed, 5 passed in 0.12s ===")
        if re.search(r"\b[1-9]\d*\s+(?:failed|errors?)\b.*\bin\s+[0-9.]+s\b", stripped):
            runner_reported_failure = True

    return sorted(failures), harness_errors, runner_reported_failure


def _parse_unittest_failures(clean: str) -> Tuple[List[str], List[str], bool]:
    failures: Set[str] = set()
    harness_errors: List[str] = []
    runner_reported_failure = False

    for line in clean.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue

        if re.match(
            r"^(?:ERROR|FAIL):\s+\S+\s+\((?:unittest\.loader\._FailedTest|unittest\.loader\.ModuleImportFailure)",
            stripped,
        ) or re.match(
            r"^\S+\s+\((?:unittest\.loader\._FailedTest|unittest\.loader\.ModuleImportFailure)[^)]*\)\s+\.\.\.\s+ERROR$",
            stripped,
        ):
            harness_errors.append(stripped)
            continue

        m_hdr = re.match(
            r"^(?:FAIL|ERROR|UNEXPECTED SUCCESS):\s+([A-Za-z_][A-Za-z0-9_.]*\s+\([^)\n]+\).*?)\s*$",
            stripped,
        )
        if m_hdr:
            failures.add(m_hdr.group(1).strip())
            continue

        m_verb = re.match(
            r"^([A-Za-z_][A-Za-z0-9_.]*\s+\([^)\n]+\)(?:\s+(?:\[[^\n]+\]|\([^\n]+\)))?)\s+\.\.\.\s+(?:FAIL|ERROR|unexpected success)\s*$",
            stripped,
        )
        if m_verb:
            failures.add(m_verb.group(1).strip())
            continue

        if re.match(
            r"^FAILED\s+\([^)\n]*\b(?:failures|errors|unexpected successes)=[1-9]\d*",
            stripped,
        ):
            runner_reported_failure = True

    return sorted(failures), harness_errors, runner_reported_failure


def _strip_js_duration(name: str) -> str:
    """Removes trailing Jest/Vitest duration tags like '(5 ms)' or ' 4ms'."""
    s = name.strip()
    s = re.sub(r"\s+\(\s*\d+(?:\.\d+)?\s*m?s\s*\)\s*$", "", s)
    s = re.sub(r"\s+\d+(?:\.\d+)?\s*m?s\s*$", "", s)
    return s.strip()


_JS_TEST_FILE_RE = re.compile(r"\.(?:test|spec)\.[cm]?[jt]sx?$")


def _normalize_js_test_id(file_path: str, test_path: str, sep: str) -> str:
    norm_file = _normalize_rel_path(file_path) if file_path else ""
    split_re = r"\s*›\s*" if sep == "›" else r"\s*[›>]\s*"
    parts = [p.strip() for p in re.split(split_re, test_path.strip()) if p.strip()]
    if parts and _JS_TEST_FILE_RE.search(parts[0]):
        parts[0] = _normalize_rel_path(parts[0])
        return f" {sep} ".join(parts)
    joined = f" {sep} ".join(parts)
    if norm_file:
        if joined == norm_file or joined.startswith(norm_file + f" {sep} "):
            return joined
        return f"{norm_file} {sep} {joined}" if joined else norm_file
    return joined


def _parse_jest_vitest_failures(clean: str, framework: str = "jest") -> Tuple[List[str], List[str], bool]:
    failures: Set[str] = set()
    harness_errors: List[str] = []
    runner_reported_failure = False

    is_vitest = framework == "vitest"
    sep = ">" if is_vitest else "›"

    current_file = ""
    current_file_status: Optional[str] = None
    in_detail_section = False
    in_summary_section = False
    suite_stack: List[Tuple[int, str]] = []

    for raw_line in clean.split("\n"):
        stripped = raw_line.strip()
        if not stripped:
            continue

        # Fatal suite/compile/transform/Vitest unhandled errors
        if re.match(r"^●\s+Test suite failed to run\b", stripped):
            harness_errors.append(
                f"{current_file}: {stripped}" if current_file else stripped
            )
            in_detail_section = True
            continue
        if re.search(r"Transform failed with \d+ error", stripped) or re.search(r"Error:\s+Failed to load url\b", stripped):
            harness_errors.append(stripped)
            continue
        if re.match(r"^Errors\s+[1-9]\d*\s+errors?\b", stripped):
            harness_errors.append(stripped)
            continue
        if re.match(r"^⎯+\s*Failed Suites\s+\d+\s*⎯+$", stripped):
            harness_errors.append(stripped)
            in_detail_section = True
            continue

        # Vitest broken module header: "FAIL  src/broken.test.ts [ src/broken.test.ts ]"
        m_vitest_broken = re.match(r"^FAIL\s+(\S+)\s+\[\s*\1\s*\]\s*$", stripped)
        if m_vitest_broken:
            harness_errors.append(stripped)
            current_file = _normalize_rel_path(m_vitest_broken.group(1))
            current_file_status = "FAIL"
            suite_stack = []
            in_detail_section = True
            continue

        # Vitest Failed Tests summary line: "FAIL  src/math.test.ts > Math > divides by zero"
        m_vitest_fail = re.match(r"^FAIL\s+(\S+)\s+>\s+(.+?)\s*$", stripped)
        if m_vitest_fail:
            fpath = _normalize_rel_path(m_vitest_fail.group(1))
            tpath = _strip_js_duration(m_vitest_fail.group(2))
            failures.add(_normalize_js_test_id(fpath, tpath, ">"))
            current_file = fpath
            current_file_status = "FAIL"
            suite_stack = []
            in_detail_section = True
            continue

        # Jest / Vitest file header: "FAIL src/auth.test.ts" or "PASS src/auth.test.ts"
        m_file_hdr = re.match(r"^(FAIL|PASS)\s+(\S+)(?:\s+\([^)]+\))?\s*$", stripped)
        if m_file_hdr:
            status_word, fpath = m_file_hdr.group(1), m_file_hdr.group(2)
            current_file = _normalize_rel_path(fpath)
            current_file_status = status_word
            suite_stack = []
            in_detail_section = in_summary_section
            if status_word == "FAIL":
                runner_reported_failure = True
            continue

        # Vitest file/suite header: "❯ src/math.test.ts (2 tests | 1 failed) 12ms"
        m_v_hdr = re.match(
            r"^(\s*)[❯>]\s+(.+?)(?:\s+(\(\d+[^)]*\)))?(?:\s+\d+(?:\.\d+)?\s*m?s)?\s*$",
            raw_line,
        )
        if m_v_hdr and (is_vitest or re.search(r"\.(?:test|spec)\.[cm]?[jt]sx?\b", m_v_hdr.group(2))):
            indent = len(m_v_hdr.group(1))
            label = m_v_hdr.group(2).strip()
            paren_meta = m_v_hdr.group(3) or ""
            if re.search(r":\d+(?::\d+)?\)?$", label) or re.match(r"^\d+\s*\|", label):
                continue
            has_tests_meta = bool(re.match(r"^\(\d+\s+tests?\b", paren_meta))
            is_file_label = bool(_JS_TEST_FILE_RE.search(label) or ("/" in label and indent <= 2))
            if is_file_label:
                if not in_detail_section or has_tests_meta:
                    current_file = _normalize_rel_path(label)
                    current_file_status = None
                    suite_stack = []
                    in_detail_section = False
            elif not in_detail_section:
                while suite_stack and suite_stack[-1][0] >= indent:
                    suite_stack.pop()
                suite_stack.append((indent, label))
            continue

        # Jest detail failure header: "  ● Suite › test name"
        m_bullet = re.match(r"^●\s+(.+?)\s*$", stripped)
        if m_bullet:
            if stripped == "● Console" or m_bullet.group(1).strip() == "Console":
                continue
            if current_file_status == "PASS" and not in_summary_section:
                continue
            in_detail_section = True
            tpath = _strip_js_duration(m_bullet.group(1))
            if tpath:
                failures.add(_normalize_js_test_id(current_file, tpath, sep))
            continue

        # Failed test marker line: "✕ test name (4 ms)" / "× test name 3ms" / "✗ test name"
        m_mark = re.match(r"^(\s*)[✕×✗]\s+(.+?)\s*$", raw_line)
        if m_mark:
            indent = len(m_mark.group(1))
            raw_test = _strip_js_duration(m_mark.group(2))
            if raw_test:
                while suite_stack and suite_stack[-1][0] >= indent:
                    suite_stack.pop()
                if is_vitest:
                    has_nested_sep = bool(_JS_TEST_FILE_RE.search(raw_test.split(">")[0].strip()))
                else:
                    has_nested_sep = "›" in raw_test
                if suite_stack and not has_nested_sep:
                    full_tpath = f" {sep} ".join([s[1] for s in suite_stack] + [raw_test])
                else:
                    full_tpath = raw_test
                failures.add(_normalize_js_test_id(current_file, full_tpath, sep))
            continue

        # Passing / skipped test marker lines (ignore for stack)
        if re.match(r"^\s*[✓✔○↓✎]\s+", raw_line):
            continue

        # Summary lines
        if re.match(r"^(?:Test Suites|Tests|Test Files):?\s+.*\b[1-9]\d*\s+failed\b", stripped):
            runner_reported_failure = True
            in_detail_section = True
            continue
        if stripped.startswith("Summary of all failing tests"):
            in_detail_section = True
            in_summary_section = True
            continue
        if stripped.startswith("⎯"):
            in_detail_section = True
            continue

        # Indented describe block header inside Jest verbose tree (before detail section)
        if current_file and current_file_status != "PASS" and not in_detail_section:
            m_indent = re.match(r"^(\s+)(\S.*)$", raw_line)
            if m_indent:
                indent = len(m_indent.group(1))
                label = m_indent.group(2).strip()
                # Ignore code/error/summary noise
                if not re.match(r"^(?:expect\(|Expected:|Received:|at\s+|Error:|TypeError:|ReferenceError:|SyntaxError:|\d+\s*\|)", label):
                    while suite_stack and suite_stack[-1][0] >= indent:
                        suite_stack.pop()
                    suite_stack.append((indent, label))

    return sorted(failures), harness_errors, runner_reported_failure


_DOTNET_ERROR_CODE_RE = re.compile(
    r"^(?:.+?\(\d+(?:,\d+)?\):\s+|(?:MSBUILD|CSC|VBC|FSC|[^\s:]+(?:\.[^\s:]+)?|[A-Za-z]:[^:]+)\s*:\s+)?error\s+(?:CS|MSB|NU|FS|VB)\d+\s*:"
)
_DOTNET_DUR_BRACKET_RE = r"\[(?:<\s*)?\d+(?:\.\d+)?\s*(?:ms|s|m|h)\]"
_DOTNET_QUALIFIED_IDENT_RE = r"[A-Za-z_][A-Za-z0-9_.+<>`]+(?:\.[A-Za-z_][A-Za-z0-9_.+<>`]+)+(?:\([^)\n]*\))?"


def _parse_dotnet_failures(clean: str) -> Tuple[List[str], List[str], bool]:
    failures: Set[str] = set()
    harness_errors: List[str] = []
    runner_reported_failure = False

    in_error_block = False
    in_test_execution = False
    saw_build_failed_or_aborted = False
    buffered_exec_errors: List[str] = []

    for line in clean.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue

        if stripped.startswith("Starting test execution"):
            in_test_execution = True
            in_error_block = False
            continue

        if stripped == "Build FAILED." or stripped == "Test Run Aborted.":
            in_error_block = False
            saw_build_failed_or_aborted = True
            harness_errors.extend(buffered_exec_errors)
            buffered_exec_errors.clear()
            harness_errors.append(stripped)
            continue

        if stripped in (
            "Error Message:",
            "Stack Trace:",
            "Standard Output Messages:",
            "Standard Error Messages:",
        ):
            in_error_block = True
            continue

        # Summary lines: "Failed!  - Failed: 2, Passed: 10, ..." or "Test Run Failed."
        if re.match(r"^(?:Failed!|Passed!)\s+-\s+Failed:\s*[1-9]\d*", stripped) or stripped == "Test Run Failed.":
            in_error_block = False
            runner_reported_failure = True
            continue
        if re.match(r"^(?:Failed!|Passed!)\s+-\s+Failed:\s*0\b", stripped) or stripped == "Test Run Successful.":
            in_error_block = False
            continue
        if re.match(r"^Failed:\s*[1-9]\d*\b", stripped):
            in_error_block = False
            runner_reported_failure = True
            continue
        if re.match(r"^(?:Total tests|Passed|Failed|Skipped):\s*\d+\b", stripped):
            in_error_block = False
            continue

        # xUnit.net line: "[xUnit.net 00:00:00.12]     MyApp.Tests.Foo.Bar [FAIL]"
        m_xunit = re.match(r"^\[xUnit\.net\s+[^\]]+\]\s+(.+?)\s+\[FAIL\]\s*$", stripped)
        if m_xunit:
            in_error_block = False
            failures.add(m_xunit.group(1).strip())
            continue
        if re.match(r"^\[xUnit\.net\s+", stripped):
            in_error_block = False
            continue

        # Top-level Passed/Skipped lines reset in_error_block
        if re.match(rf"^\s{{0,4}}(?:Passed|Skipped)\s+.+\s+{_DOTNET_DUR_BRACKET_RE}\s*$", line) or re.match(
            rf"^\s{{0,4}}(?:Passed|Skipped)\s+{_DOTNET_QUALIFIED_IDENT_RE}\s*$", line
        ):
            in_error_block = False
            continue

        # Anchored compiler / MSBuild / NuGet errors
        if not in_error_block and _DOTNET_ERROR_CODE_RE.match(stripped):
            if not in_test_execution or saw_build_failed_or_aborted:
                harness_errors.append(stripped)
            else:
                buffered_exec_errors.append(stripped)
            continue

        # Standard dotnet test failure line with VSTest duration bracket
        m_fail_dur = re.match(
            rf"^\s{{0,4}}Failed\s+(?![!-])(?!to\s)(?!building\b)(?!test\s+run\b)(.+?)\s+{_DOTNET_DUR_BRACKET_RE}\s*$",
            line,
        )
        if m_fail_dur:
            in_error_block = False
            cand = m_fail_dur.group(1).strip()
            if cand and not cand.startswith(":"):
                failures.add(cand)
            continue

        # Bracket-less dotted qualified identifier ONLY outside error/stdout blocks
        if not in_error_block:
            m_fail_qual = re.match(
                rf"^\s{{0,4}}Failed\s+({_DOTNET_QUALIFIED_IDENT_RE})\s*$",
                line,
            )
            if m_fail_qual:
                cand = m_fail_qual.group(1).strip()
                if cand and not cand.startswith(":"):
                    failures.add(cand)

    return sorted(failures), harness_errors, runner_reported_failure


def _parse_cargo_failures(clean: str) -> Tuple[List[str], List[str], bool]:
    failures: Set[str] = set()
    harness_errors: List[str] = []
    runner_reported_failure = False

    in_failures_header = False
    in_stdout_block = False
    in_failures_summary = False
    pending_running_line: Optional[str] = None

    for line in clean.split("\n"):
        stripped = line.strip()

        if stripped == "failures:":
            in_stdout_block = False
            in_failures_summary = False
            in_failures_header = True
            continue

        if re.match(r"^test result:\s+(?:ok|FAILED)\.", stripped):
            in_failures_header = False
            in_stdout_block = False
            in_failures_summary = False
            pending_running_line = None
            if stripped.startswith("test result: FAILED."):
                runner_reported_failure = True
            continue

        if in_failures_header:
            if not stripped:
                continue
            if stripped.startswith("---- ") and stripped.endswith(" ----"):
                in_failures_header = False
                in_stdout_block = True
                continue
            if line.startswith("    ") and not stripped.startswith("thread '"):
                in_failures_header = False
                in_failures_summary = True
                failures.add(stripped)
                continue
            in_failures_header = False

        if in_stdout_block:
            continue

        if in_failures_summary:
            if not stripped:
                in_failures_summary = False
                continue
            if line.startswith("    ") and not stripped.startswith("thread '"):
                failures.add(stripped)
                continue
            in_failures_summary = False

        if not stripped:
            continue

        m_running = re.match(r"^running\s+([1-9]\d*)\s+tests?\s*$", stripped)
        if m_running:
            if pending_running_line is not None:
                harness_errors.append(
                    f"Cargo test block '{pending_running_line}' ended without a 'test result:' summary (possible crash/abort)"
                )
            pending_running_line = stripped
            continue

        is_compile_err = bool(
            re.match(r"^error\[E\d+\]:", stripped)
            or re.match(r"^error:\s+(?:could not compile|aborting due to)\b", stripped)
        )
        is_crash_err = bool(
            re.search(
                r"process didn't exit successfully:.*(?:\(signal:|exit code:\s*0xc000)",
                stripped,
                re.IGNORECASE,
            )
        )
        if is_compile_err or is_crash_err:
            if pending_running_line is not None:
                harness_errors.append(
                    f"Cargo test block '{pending_running_line}' ended without a 'test result:' summary (possible crash/abort)"
                )
                pending_running_line = None
            harness_errors.append(stripped)
            continue

        m_test = re.match(r"^test\s+(.+?)(?:\s+-\s+should panic)?\s+\.\.\.\s+FAILED\s*$", stripped)
        if m_test:
            failures.add(m_test.group(1).strip())
            continue

    if pending_running_line is not None:
        harness_errors.append(
            f"Cargo test block '{pending_running_line}' ended without a 'test result:' summary (possible crash/abort)"
        )

    return sorted(failures), harness_errors, runner_reported_failure


def _parse_go_failures(clean: str) -> Tuple[List[str], List[str], bool]:
    failures: Set[str] = set()
    harness_errors: List[str] = []
    runner_reported_failure = False
    buffered_failures: List[str] = []

    for line in clean.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue

        # Unindented Go runtime crashes / panics / data races
        if (
            re.match(r"^panic:\s+", line)
            or re.match(r"^fatal error:\s+", line)
            or re.match(r"^WARNING:\s+DATA RACE\b", line)
            or re.match(r"^Found\s+\d+\s+data race\(s\)", line)
        ):
            harness_errors.append(stripped)
            continue

        if re.match(r"^FAIL(?:\t|\s+)(\S+)\s+\[(?:build|setup) failed\]\s*$", line):
            harness_errors.append(stripped)
            buffered_failures.clear()
            continue
        if "build constraints exclude all Go files" in stripped:
            harness_errors.append(stripped)
            continue
        if re.match(r"^#\s+\S+\s+\[\S+\.test\]\s*$", stripped):
            harness_errors.append(stripped)
            continue

        m_fail = re.match(r"^---\s+FAIL:\s+(.+?)\s+\([0-9.]+s\)\s*$", stripped)
        if m_fail:
            buffered_failures.append(m_fail.group(1).strip())
            continue

        m_fail_nodur = re.match(r"^---\s+FAIL:\s+(\S+)\s*$", stripped)
        if m_fail_nodur:
            buffered_failures.append(m_fail_nodur.group(1).strip())
            continue

        m_pkg_fail = re.match(
            r"^FAIL(?:\t(\S+)(?:\s+.*)?|\s+(\S+)\s+(?:[0-9.]+s|\(cached\))(?:\s+.*)?)\s*$",
            line,
        )
        if m_pkg_fail:
            pkg = (m_pkg_fail.group(1) or m_pkg_fail.group(2) or "").strip()
            runner_reported_failure = True
            if buffered_failures:
                for name in buffered_failures:
                    failures.add(f"{pkg}::{name}")
                buffered_failures.clear()
            else:
                harness_errors.append(
                    f"Package {pkg} failed without individual test failure records (possible panic/crash/TestMain exit)"
                )
            continue

        m_pkg_ok = re.match(
            r"^ok(?:\s*\t(\S+)(?:\s+.*)?|\s+(\S+)\s+(?:[0-9.]+s|\(cached\))(?:\s+.*)?)\s*$",
            line,
        )
        if m_pkg_ok:
            buffered_failures.clear()
            continue

        if stripped == "FAIL":
            runner_reported_failure = True

    for name in buffered_failures:
        failures.add(name)

    return sorted(failures), harness_errors, runner_reported_failure


def parse_test_failures(
    log_text: str,
    framework: str = "auto",
) -> Dict[str, Any]:
    """
    Parses failed test identifiers and fatal harness/build/collection errors
    from a test runner log across pytest, unittest, jest, vitest, dotnet, cargo, and go.
    """
    req_fw = str(framework or "auto").strip().lower()
    if req_fw not in SUPPORTED_TEST_FRAMEWORKS:
        return {
            "status": "ERROR",
            "requested_framework": req_fw,
            "detected_framework": "unknown",
            "failed_tests": [],
            "harness_errors": [f"Unsupported test framework '{framework}'; expected one of {list(SUPPORTED_TEST_FRAMEWORKS)}"],
            "runner_reported_failure": False,
        }

    clean = _strip_ansi(log_text or "")
    detected_fw = detect_test_framework(clean) if req_fw == "auto" else req_fw

    parser_map = {
        "pytest": _parse_pytest_failures,
        "unittest": _parse_unittest_failures,
        "jest": lambda t: _parse_jest_vitest_failures(t, "jest"),
        "vitest": lambda t: _parse_jest_vitest_failures(t, "vitest"),
        "dotnet": _parse_dotnet_failures,
        "cargo": _parse_cargo_failures,
        "go": _parse_go_failures,
    }

    if detected_fw in parser_map:
        failed_tests, harness_errors, runner_reported_failure = parser_map[detected_fw](clean)
    else:
        # Unknown framework in auto mode: sweep all parsers conservatively for fatal errors/failures
        all_failures: Set[str] = set()
        harness_errors = []
        runner_reported_failure = False
        for fw_name in ("pytest", "unittest", "jest", "vitest", "dotnet", "cargo", "go"):
            f_list, h_errs, r_fail = parser_map[fw_name](clean)
            all_failures.update(f_list)
            harness_errors.extend(h_errs)
            runner_reported_failure = runner_reported_failure or r_fail
        failed_tests = sorted(all_failures)

    # Deduplicate harness errors preserving order
    dedup_harness: List[str] = []
    seen_h: Set[str] = set()
    for err in harness_errors:
        if err not in seen_h:
            seen_h.add(err)
            dedup_harness.append(err)

    return {
        "status": "OK",
        "requested_framework": req_fw,
        "detected_framework": detected_fw,
        "failed_tests": failed_tests,
        "harness_errors": dedup_harness,
        "runner_reported_failure": runner_reported_failure,
    }


def _load_baseline_failures_with_meta(
    baseline_path: str,
) -> Tuple[Optional[List[str]], Optional[str], Optional[str]]:
    """
    Loads baseline failed test IDs and optional framework hint from a JSON snapshot file.
    Accepts either:
      - JSON object containing 'failed_tests' (or 'baseline_failures' / 'failures') list of strings
      - JSON array of strings directly
    Fails closed on missing files, malformed JSON, or invalid schema.
    """
    if not baseline_path or not os.path.isfile(baseline_path):
        return None, f"Baseline failures file not found: {baseline_path}", None

    try:
        with open(baseline_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        return None, f"Failed to parse baseline failures file '{baseline_path}': {e}", None

    raw_list: Any = None
    framework_hint: Optional[str] = None
    if isinstance(data, list):
        raw_list = data
    elif isinstance(data, dict):
        raw_fw = data.get("framework")
        if isinstance(raw_fw, str):
            cand_fw = raw_fw.strip().lower()
            if cand_fw in SUPPORTED_TEST_FRAMEWORKS and cand_fw != "auto":
                framework_hint = cand_fw
        for key in ("failed_tests", "baseline_failures", "failures"):
            if key in data:
                raw_list = data[key]
                break
        if raw_list is None:
            return (
                None,
                f"Invalid baseline failures JSON '{baseline_path}': expected key 'failed_tests' (list of strings)",
                None,
            )
    else:
        return (
            None,
            f"Invalid baseline failures JSON '{baseline_path}': expected JSON object or array, got {type(data).__name__}",
            None,
        )

    if not isinstance(raw_list, list):
        return (
            None,
            f"Invalid 'failed_tests' in '{baseline_path}': expected list of strings, got {type(raw_list).__name__}",
            None,
        )

    cleaned: Set[str] = set()
    for idx, item in enumerate(raw_list):
        if not isinstance(item, str) or not item.strip():
            return (
                None,
                f"Invalid entry at index {idx} in '{baseline_path}': expected non-empty string",
                None,
            )
        cleaned.add(item.strip())

    return sorted(cleaned), None, framework_hint


def load_baseline_failures(baseline_path: str) -> Tuple[Optional[List[str]], Optional[str]]:
    """
    Loads baseline failed test IDs from a JSON snapshot file.
    Accepts either:
      - JSON object containing 'failed_tests' (or 'baseline_failures' / 'failures') list of strings
      - JSON array of strings directly
    Fails closed on missing files, malformed JSON, or invalid schema.
    """
    cleaned, err, _ = _load_baseline_failures_with_meta(baseline_path)
    return cleaned, err


def _check_fail_closed_run(
    parsed: Dict[str, Any],
    raw_log: str,
    exit_code: Optional[int],
) -> List[str]:
    """
    Enforces the fail-closed safety invariant:
      - Any detected build/collection/harness crash fails closed
      - pytest fatal status codes (2=interrupted/collection, 3=internal error, 4=CLI usage) fail closed even with >0 failed tests
      - Non-zero exit code with 0 parsed test failures fails closed
      - Runner failure summary with 0 parsed test failures fails closed
      - Completely empty log with unknown exit code fails closed
    """
    errors = list(parsed.get("harness_errors", []))
    failed_tests = parsed.get("failed_tests", [])
    runner_reported_failure = bool(parsed.get("runner_reported_failure", False))
    detected_fw = parsed.get("detected_framework")

    if detected_fw == "pytest" and exit_code in (2, 3, 4):
        errors.append(
            f"pytest exited with fatal status code {exit_code} "
            "(2=interrupted/collection error, 3=internal error, 4=CLI usage error)."
        )

    if exit_code is not None and exit_code != 0 and len(failed_tests) == 0:
        errors.append(
            f"Test runner exited with non-zero code {exit_code} and 0 parsed test failures "
            "(possible build, collection, import, or runtime crash)."
        )
    elif runner_reported_failure and len(failed_tests) == 0:
        errors.append(
            "Test runner summary reported failures, but 0 individual failed test IDs could be parsed."
        )
    elif exit_code is None and not _strip_ansi(raw_log or "").strip():
        errors.append(
            "Test log is empty and no exit code was provided; refusing vacuous pass."
        )

    dedup: List[str] = []
    seen: Set[str] = set()
    for e in errors:
        if e not in seen:
            seen.add(e)
            dedup.append(e)
    return dedup


def record_baseline_failures(
    output_path: str,
    framework: str = "auto",
    log_text: Optional[str] = None,
    log_file: Optional[str] = None,
    exit_code: Optional[int] = None,
    cmd: Optional[str] = None,
    cwd: str = ".",
    timeout_seconds: float = DEFAULT_TEST_TIMEOUT_SECONDS,
    save_log: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Captures pre-patch failing test IDs from an existing test log or live command
    (under the 120s timeout guard) and atomically writes the baseline JSON snapshot.
    Fails closed on timeout or build/collection/harness crash without overwriting output_path.
    """
    exec_info: Optional[Dict[str, Any]] = None
    source = "log"
    actual_log = log_text
    actual_exit = exit_code
    saved_log_path: Optional[str] = None
    save_log_error: Optional[str] = None

    def _attach_save_log_meta(payload: Dict[str, Any]) -> Dict[str, Any]:
        if saved_log_path is not None:
            payload["saved_log"] = saved_log_path
        if save_log_error is not None:
            payload["save_log_error"] = save_log_error
        return payload

    if cmd is not None:
        source = "cmd"
        exec_info = run_command_with_timeout(cmd, cwd=cwd, timeout_seconds=timeout_seconds)
        saved_log_path, save_log_error = _maybe_save_command_log(save_log, exec_info)
        if exec_info.get("timed_out") or exec_info.get("status") == "TEST_TIMEOUT_EXCEEDED":
            return _attach_save_log_meta({
                "gate": "GATE_2_DELTA_REGRESSION",
                "status": "TEST_TIMEOUT_EXCEEDED",
                "passed": False,
                "timed_out": True,
                "timeout_seconds": exec_info.get("timeout_seconds"),
                "duration_ms": exec_info.get("duration_ms", 0),
                "error": exec_info.get("error"),
                "baseline_written": False,
            })
        if exec_info.get("status") in ("ERROR", "TEST_HARNESS_ERROR"):
            return _attach_save_log_meta({
                "gate": "GATE_2_DELTA_REGRESSION",
                "status": exec_info.get("status", "TEST_HARNESS_ERROR"),
                "passed": False,
                "timed_out": False,
                "duration_ms": exec_info.get("duration_ms", 0),
                "error": exec_info.get("error"),
                "baseline_written": False,
            })
        actual_log = exec_info.get("combined_output", "")
        actual_exit = exec_info.get("exit_code")
    elif log_file is not None:
        source = "log_file"
        if not os.path.isfile(log_file):
            return {
                "gate": "GATE_2_DELTA_REGRESSION",
                "status": "ERROR",
                "passed": False,
                "error": f"Test log file not found: {log_file}",
                "baseline_written": False,
            }
        try:
            with open(log_file, "r", encoding="utf-8", errors="replace") as f:
                actual_log = f.read()
        except OSError as e:
            return {
                "gate": "GATE_2_DELTA_REGRESSION",
                "status": "ERROR",
                "passed": False,
                "error": f"Failed to read test log file '{log_file}': {e}",
                "baseline_written": False,
            }
    elif actual_log is None:
        return {
            "gate": "GATE_2_DELTA_REGRESSION",
            "status": "ERROR",
            "passed": False,
            "error": "--record-baseline requires --current-test-log or --cmd",
            "baseline_written": False,
        }

    parsed = parse_test_failures(actual_log or "", framework=framework)
    if parsed.get("status") == "ERROR":
        return _attach_save_log_meta({
            "gate": "GATE_2_DELTA_REGRESSION",
            "status": "ERROR",
            "passed": False,
            "error": "; ".join(parsed.get("harness_errors", [])),
            "baseline_written": False,
        })

    harness_errors = _check_fail_closed_run(parsed, actual_log or "", actual_exit)
    if harness_errors:
        return _attach_save_log_meta({
            "gate": "GATE_2_DELTA_REGRESSION",
            "status": "TEST_HARNESS_ERROR",
            "passed": False,
            "timed_out": False,
            "framework": parsed["detected_framework"],
            "harness_errors": harness_errors,
            "error": harness_errors[0],
            "exit_code": actual_exit,
            "duration_ms": exec_info.get("duration_ms") if exec_info else None,
            "baseline_written": False,
        })

    snapshot = {
        "schema_version": "1.0.0",
        "framework": parsed["detected_framework"],
        "requested_framework": parsed["requested_framework"],
        "failed_tests": parsed["failed_tests"],
        "failure_count": len(parsed["failed_tests"]),
        "exit_code": actual_exit,
        "duration_ms": exec_info.get("duration_ms") if exec_info else None,
        "source": source,
    }
    try:
        _atomic_write_json(output_path, snapshot)
    except OSError as e:
        return _attach_save_log_meta({
            "gate": "GATE_2_DELTA_REGRESSION",
            "status": "ERROR",
            "passed": False,
            "error": f"Failed to write baseline snapshot '{output_path}': {e}",
            "baseline_written": False,
        })

    return _attach_save_log_meta({
        "gate": "GATE_2_DELTA_REGRESSION",
        "status": "BASELINE_RECORDED",
        "passed": True,
        "timed_out": False,
        "baseline_file": output_path.replace("\\", "/"),
        "baseline_written": True,
        "framework": parsed["detected_framework"],
        "failed_tests": parsed["failed_tests"],
        "failure_count": len(parsed["failed_tests"]),
        "exit_code": actual_exit,
        "duration_ms": exec_info.get("duration_ms") if exec_info else None,
    })


def evaluate_delta_test_gate(
    baseline_failures: Optional[List[str]] = None,
    baseline_file: Optional[str] = None,
    baseline_log_file: Optional[str] = None,
    baseline_log_text: Optional[str] = None,
    current_log_file: Optional[str] = None,
    current_log_text: Optional[str] = None,
    current_exit_code: Optional[int] = None,
    cmd: Optional[str] = None,
    cwd: str = ".",
    timeout_seconds: float = DEFAULT_TEST_TIMEOUT_SECONDS,
    save_log: Optional[str] = None,
    framework: str = "auto",
) -> Dict[str, Any]:
    """
    Gate 2 Automated Delta Regression Gating:
      Delta = F_post_patch \\ F_baseline
    Returns:
      - STATUS_DELTA_REGRESSION_PASS (exit 0) when Delta is empty and no harness/timeout error occurred
      - NEW_REGRESSIONS_DETECTED (exit 1) when Delta is non-empty
      - TEST_TIMEOUT_EXCEEDED (exit 2) when live test command exceeds timeout guard
      - TEST_HARNESS_ERROR / ERROR (exit 2) on build/collection crash, corrupt baseline, or vacuous non-zero run
    """
    # 1. Resolve baseline failure set F_baseline
    base_list: Optional[List[str]] = None
    baseline_fw_hint: Optional[str] = None
    if baseline_failures is not None:
        if not isinstance(baseline_failures, list) or not all(isinstance(x, str) and x.strip() for x in baseline_failures):
            return {
                "gate": "GATE_2_DELTA_REGRESSION",
                "status": "ERROR",
                "passed": False,
                "error": "baseline_failures must be a list of non-empty strings",
            }
        base_list = sorted(set(x.strip() for x in baseline_failures))
    elif baseline_file is not None:
        loaded, load_err, baseline_fw_hint = _load_baseline_failures_with_meta(baseline_file)
        if load_err is not None or loaded is None:
            return {
                "gate": "GATE_2_DELTA_REGRESSION",
                "status": "ERROR",
                "passed": False,
                "error": load_err or "Failed to load baseline failures",
            }
        base_list = loaded
    elif baseline_log_file is not None or baseline_log_text is not None:
        b_text = baseline_log_text
        if baseline_log_file is not None:
            if not os.path.isfile(baseline_log_file):
                return {
                    "gate": "GATE_2_DELTA_REGRESSION",
                    "status": "ERROR",
                    "passed": False,
                    "error": f"Baseline log file not found: {baseline_log_file}",
                }
            try:
                with open(baseline_log_file, "r", encoding="utf-8", errors="replace") as f:
                    b_text = f.read()
            except OSError as e:
                return {
                    "gate": "GATE_2_DELTA_REGRESSION",
                    "status": "ERROR",
                    "passed": False,
                    "error": f"Failed to read baseline log file '{baseline_log_file}': {e}",
                }
        b_parsed = parse_test_failures(b_text or "", framework=framework)
        if b_parsed.get("status") == "ERROR":
            return {
                "gate": "GATE_2_DELTA_REGRESSION",
                "status": "ERROR",
                "passed": False,
                "error": "; ".join(b_parsed.get("harness_errors", [])),
            }
        b_harness_errors = _check_fail_closed_run(b_parsed, b_text or "", None)
        if b_harness_errors:
            return {
                "gate": "GATE_2_DELTA_REGRESSION",
                "status": "TEST_HARNESS_ERROR",
                "passed": False,
                "harness_errors": b_harness_errors,
                "error": f"Baseline log contains fatal harness/build error: {b_harness_errors[0]}",
            }
        b_fw = str(b_parsed.get("detected_framework") or "").strip().lower()
        if b_fw in SUPPORTED_TEST_FRAMEWORKS and b_fw != "auto":
            baseline_fw_hint = b_fw
        base_list = b_parsed["failed_tests"]
    else:
        return {
            "gate": "GATE_2_DELTA_REGRESSION",
            "status": "ERROR",
            "passed": False,
            "error": "delta-test-gate requires --baseline-failures or --baseline-log (or --record-baseline)",
        }

    # 2. Obtain post-patch test log (via live --cmd with timeout guard OR --current-test-log)
    exec_info: Optional[Dict[str, Any]] = None
    actual_log = current_log_text
    actual_exit = current_exit_code
    saved_log_path: Optional[str] = None
    save_log_error: Optional[str] = None

    def _attach_save_log_meta(payload: Dict[str, Any]) -> Dict[str, Any]:
        if saved_log_path is not None:
            payload["saved_log"] = saved_log_path
        if save_log_error is not None:
            payload["save_log_error"] = save_log_error
        return payload

    if cmd is not None:
        exec_info = run_command_with_timeout(cmd, cwd=cwd, timeout_seconds=timeout_seconds)
        saved_log_path, save_log_error = _maybe_save_command_log(save_log, exec_info)
        if exec_info.get("timed_out") or exec_info.get("status") == "TEST_TIMEOUT_EXCEEDED":
            return _attach_save_log_meta({
                "gate": "GATE_2_DELTA_REGRESSION",
                "status": "TEST_TIMEOUT_EXCEEDED",
                "passed": False,
                "timed_out": True,
                "timeout_seconds": exec_info.get("timeout_seconds"),
                "duration_ms": exec_info.get("duration_ms", 0),
                "baseline_failure_count": len(base_list),
                "error": exec_info.get("error"),
            })
        if exec_info.get("status") in ("ERROR", "TEST_HARNESS_ERROR"):
            return _attach_save_log_meta({
                "gate": "GATE_2_DELTA_REGRESSION",
                "status": exec_info.get("status", "TEST_HARNESS_ERROR"),
                "passed": False,
                "timed_out": False,
                "duration_ms": exec_info.get("duration_ms", 0),
                "baseline_failure_count": len(base_list),
                "error": exec_info.get("error"),
            })
        actual_log = exec_info.get("combined_output", "")
        actual_exit = exec_info.get("exit_code")
    elif current_log_file is not None:
        if not os.path.isfile(current_log_file):
            return {
                "gate": "GATE_2_DELTA_REGRESSION",
                "status": "ERROR",
                "passed": False,
                "error": f"Current test log file not found: {current_log_file}",
            }
        try:
            with open(current_log_file, "r", encoding="utf-8", errors="replace") as f:
                actual_log = f.read()
        except OSError as e:
            return {
                "gate": "GATE_2_DELTA_REGRESSION",
                "status": "ERROR",
                "passed": False,
                "error": f"Failed to read current test log file '{current_log_file}': {e}",
            }
    elif actual_log is None:
        return {
            "gate": "GATE_2_DELTA_REGRESSION",
            "status": "ERROR",
            "passed": False,
            "error": "delta-test-gate requires --current-test-log or --cmd",
        }

    # 3. Parse post-patch failures and enforce fail-closed invariants
    req_fw = str(framework or "auto").strip().lower()
    parsed = parse_test_failures(actual_log or "", framework=framework)
    if parsed.get("status") == "ERROR":
        return _attach_save_log_meta({
            "gate": "GATE_2_DELTA_REGRESSION",
            "status": "ERROR",
            "passed": False,
            "error": "; ".join(parsed.get("harness_errors", [])),
        })
    if req_fw == "auto" and parsed.get("detected_framework") == "unknown" and baseline_fw_hint:
        parsed = parse_test_failures(actual_log or "", framework=baseline_fw_hint)
        parsed["requested_framework"] = req_fw

    harness_errors = _check_fail_closed_run(parsed, actual_log or "", actual_exit)
    if harness_errors:
        return _attach_save_log_meta({
            "gate": "GATE_2_DELTA_REGRESSION",
            "status": "TEST_HARNESS_ERROR",
            "passed": False,
            "timed_out": False,
            "framework": parsed["detected_framework"],
            "requested_framework": parsed["requested_framework"],
            "exit_code": actual_exit,
            "duration_ms": exec_info.get("duration_ms") if exec_info else None,
            "baseline_failure_count": len(base_list),
            "current_failure_count": len(parsed["failed_tests"]),
            "harness_errors": harness_errors,
            "error": harness_errors[0],
        })

    # 4. Compute exact Delta Regression Set: F_post_patch \ F_baseline
    baseline_set = set(base_list)
    current_set = set(parsed["failed_tests"])

    new_regressions = sorted(current_set - baseline_set)
    preexisting_remaining = sorted(current_set & baseline_set)
    fixed_preexisting = sorted(baseline_set - current_set)

    has_regressions = len(new_regressions) > 0
    return _attach_save_log_meta({
        "gate": "GATE_2_DELTA_REGRESSION",
        "status": "NEW_REGRESSIONS_DETECTED" if has_regressions else "STATUS_DELTA_REGRESSION_PASS",
        "passed": not has_regressions,
        "timed_out": False,
        "framework": parsed["detected_framework"],
        "requested_framework": parsed["requested_framework"],
        "exit_code": actual_exit,
        "duration_ms": exec_info.get("duration_ms") if exec_info else None,
        "baseline_failure_count": len(baseline_set),
        "current_failure_count": len(current_set),
        "new_regression_count": len(new_regressions),
        "new_regressions": new_regressions,
        "preexisting_failures_remaining": preexisting_remaining,
        "fixed_preexisting_failures": fixed_preexisting,
        "harness_errors": [],
    })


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
    p_tomb.add_argument("--ast-kind", "-k", type=str, default=None, help="Optional AST node kind for disambiguation (e.g. ClassDef, FunctionDef, MethodDef, PropertyDef)")

    # Subcommand: compact-state
    p_compact = subparsers.add_parser("compact-state", help="Deterministically migrate and compact .workflow_state.json when > 256 KB")
    p_compact.add_argument("--state-file", "-s", type=str, default=".workflow_state.json", help="Path to .workflow_state.json (default: .workflow_state.json)")
    p_compact.add_argument("--threshold-bytes", type=int, default=STATE_COMPACTION_THRESHOLD_BYTES, help=f"Auto-compaction byte threshold (default: {STATE_COMPACTION_THRESHOLD_BYTES})")
    p_compact.add_argument("--target-bytes", type=int, default=STATE_COMPACTION_TARGET_BYTES, help=f"Maximum target byte budget after compaction (default: {STATE_COMPACTION_TARGET_BYTES})")
    p_compact.add_argument("--max-patch-hashes", type=int, default=MAX_RETAINED_PATCH_HASHES, help=f"Maximum retained patch oscillation hashes (default: {MAX_RETAINED_PATCH_HASHES})")
    p_compact.add_argument("--force", action="store_true", help="Force migration and compaction even if file size is below threshold")
    p_compact.add_argument("--dry-run", action="store_true", help="Compute compaction metrics without modifying the state file on disk")

    # Subcommand: diff-hash
    p_diff = subparsers.add_parser("diff-hash", help="Canonicalize diff and check for patch oscillation")
    p_diff.add_argument("--diff-file", type=str, help="Path to git diff file")
    p_diff.add_argument("--diff-text", type=str, help="Raw git diff text")
    p_diff.add_argument("--history-file", type=str, help="Path to .workflow_state.json (v1 or v2) or JSON file containing patch history list")
    p_diff.add_argument("--history-hashes", type=str, nargs="*", default=[], help="List of prior patch hashes in chronological order")
    p_diff.add_argument("--compact", action="store_true", help="Automatically compact --history-file if its size exceeds 256 KB")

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

    # Subcommand: delta-test-gate (Gate 2 Delta Regression Gating + 120s Timeout Guard)
    p_delta = subparsers.add_parser("delta-test-gate", help="Automated Gate 2: Delta regression gating and 120s process-tree timeout guard")
    p_delta.add_argument("--baseline-failures", type=str, default=None, help="Path to baseline failures JSON snapshot ({'failed_tests': [...]} or [...])")
    p_delta.add_argument("--baseline-log", type=str, default=None, help="Path to raw baseline test runner log file (alternative to --baseline-failures)")
    p_delta.add_argument("--current-test-log", type=str, default=None, help="Path to post-patch test runner log file")
    p_delta.add_argument("--current-exit-code", type=int, default=None, help="Optional exit code from the post-patch test run when using --current-test-log")
    p_delta.add_argument("--cmd", type=str, default=None, help="Live test command to execute under the timeout guard")
    p_delta.add_argument("--repo-dir", "--cwd", dest="repo_dir", type=str, default=".", help="Working directory for --cmd execution (default: '.')")
    p_delta.add_argument("--timeout", type=float, default=DEFAULT_TEST_TIMEOUT_SECONDS, help=f"Execution timeout in seconds for --cmd (default: {DEFAULT_TEST_TIMEOUT_SECONDS})")
    p_delta.add_argument("--save-log", type=str, default=None, help="Optional file path to persist captured stdout/stderr log from --cmd")
    p_delta.add_argument("--test-framework", type=str, choices=list(SUPPORTED_TEST_FRAMEWORKS), default="auto", help="Test runner log format (default: auto)")
    p_delta.add_argument("--record-baseline", type=str, default=None, help="Record baseline failures JSON snapshot from --current-test-log or --cmd to this path")

    # Subcommand: run-test-cmd (Standalone 120s Process-Tree Timeout Guard for F2P / P2P)
    p_runcmd = subparsers.add_parser("run-test-cmd", help="Execute a test or reproduction command with a 120s cross-platform process-tree timeout guard")
    p_runcmd.add_argument("--cmd", type=str, required=True, help="Shell command to execute")
    p_runcmd.add_argument("--repo-dir", "--cwd", dest="repo_dir", type=str, default=".", help="Working directory for command execution (default: '.')")
    p_runcmd.add_argument("--timeout", type=float, default=DEFAULT_TEST_TIMEOUT_SECONDS, help=f"Execution timeout in seconds (default: {DEFAULT_TEST_TIMEOUT_SECONDS})")
    p_runcmd.add_argument("--save-log", type=str, default=None, help="Optional file path to persist captured stdout/stderr log")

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
            category=args.category,
            ast_kind=args.ast_kind
        )

    elif args.command == "compact-state":
        result = compact_workflow_state(
            state_path=args.state_file,
            threshold_bytes=args.threshold_bytes,
            target_bytes=args.target_bytes,
            force=args.force,
            max_patch_hashes=args.max_patch_hashes,
            dry_run=args.dry_run
        )
        if result.get("status") == "ERROR":
            _emit_cli_error(result.get("error", "State compaction failed"), exit_code=1)
        if result.get("status") == "COMPACTED_OVER_BUDGET":
            sys.stderr.write(
                f"Warning: Compacted workflow state '{args.state_file}' is {result.get('after_bytes')} bytes, "
                f"exceeding target budget of {result.get('target_bytes')} bytes.\n"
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
        compaction_summary: Optional[Dict[str, Any]] = None
        compaction_skipped_reason: Optional[str] = None
        if args.history_file is not None:
            if not os.path.isfile(args.history_file):
                _emit_cli_error(f"history file not found: {args.history_file}", exit_code=1)
            try:
                with open(args.history_file, "r", encoding="utf-8-sig") as f:
                    data = json.load(f, parse_constant=_reject_non_finite_constant)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as e:
                _emit_cli_error(f"Failed to parse history file '{args.history_file}': {e}", exit_code=1)

            if isinstance(data, dict):
                extracted, err_msg = _extract_patch_history_from_state(data)
                if err_msg:
                    _emit_cli_error(err_msg, exit_code=1)
                history = extracted
                if args.compact:
                    if any(k in data for k in WORKFLOW_STATE_MARKER_KEYS):
                        compaction_summary = compact_workflow_state(state_path=args.history_file)
                        if compaction_summary.get("status") == "ERROR":
                            _emit_cli_error(compaction_summary.get("error", "State compaction failed"), exit_code=1)
                        if compaction_summary.get("status") == "COMPACTED_OVER_BUDGET":
                            sys.stderr.write(
                                f"Warning: Compacted workflow state '{args.history_file}' is {compaction_summary.get('after_bytes')} bytes, "
                                f"exceeding target budget of {compaction_summary.get('target_bytes')} bytes.\n"
                            )
                    else:
                        compaction_skipped_reason = "non_workflow_state_file"
            elif isinstance(data, list):
                history = data
                if args.compact:
                    compaction_skipped_reason = "non_workflow_state_file"
            else:
                _emit_cli_error(
                    f"Invalid history file structure: expected JSON object or array, got {type(data).__name__}",
                    exit_code=1
                )

        result = detect_patch_oscillation(diff_text, history)
        if compaction_summary is not None:
            result["compaction"] = compaction_summary
        if compaction_skipped_reason is not None:
            result["compaction_skipped_reason"] = compaction_skipped_reason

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

    elif args.command == "delta-test-gate":
        if args.record_baseline is not None:
            result = record_baseline_failures(
                output_path=args.record_baseline,
                framework=args.test_framework,
                log_file=args.current_test_log,
                exit_code=args.current_exit_code,
                cmd=args.cmd,
                cwd=args.repo_dir,
                timeout_seconds=args.timeout,
                save_log=args.save_log,
            )
            print(json.dumps(result, indent=2))
            if result.get("status") == "BASELINE_RECORDED":
                sys.exit(0)
            if result.get("error"):
                sys.stderr.write(f"Error: {result['error']}\n")
            sys.exit(2)

        result = evaluate_delta_test_gate(
            baseline_file=args.baseline_failures,
            baseline_log_file=args.baseline_log,
            current_log_file=args.current_test_log,
            current_exit_code=args.current_exit_code,
            cmd=args.cmd,
            cwd=args.repo_dir,
            timeout_seconds=args.timeout,
            save_log=args.save_log,
            framework=args.test_framework,
        )
        print(json.dumps(result, indent=2))
        st = result.get("status")
        if st == "STATUS_DELTA_REGRESSION_PASS":
            sys.exit(0)
        if st == "NEW_REGRESSIONS_DETECTED":
            sys.exit(1)
        if result.get("error"):
            sys.stderr.write(f"Error: {result['error']}\n")
        sys.exit(2)

    elif args.command == "run-test-cmd":
        result = run_command_with_timeout(
            command=args.cmd,
            cwd=args.repo_dir,
            timeout_seconds=args.timeout,
        )
        saved_log_path, save_log_error = _maybe_save_command_log(args.save_log, result)
        if saved_log_path is not None:
            result["saved_log"] = saved_log_path
        if save_log_error is not None:
            result["save_log_error"] = save_log_error
        print(json.dumps(result, indent=2))
        st = result.get("status")
        if st == "PASSED":
            sys.exit(0)
        if st == "FAILED":
            sys.exit(1)
        if result.get("error"):
            sys.stderr.write(f"Error: {result['error']}\n")
        sys.exit(2)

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
            payload = json.loads(payload_raw, parse_constant=_reject_non_finite_constant)
        except (json.JSONDecodeError, ValueError) as e:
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
                    category=payload.get("category") or "",
                    ast_kind=payload.get("ast_kind")
                )
            elif action in ("compact-state", "compact"):
                raw_force = payload.get("force", False)
                raw_dry_run = payload.get("dry_run", False)
                if not isinstance(raw_force, bool):
                    _emit_cli_error(
                        f"eval 'force' must be a boolean (true/false), got {type(raw_force).__name__}",
                        exit_code=1
                    )
                if not isinstance(raw_dry_run, bool):
                    _emit_cli_error(
                        f"eval 'dry_run' must be a boolean (true/false), got {type(raw_dry_run).__name__}",
                        exit_code=1
                    )
                state_file_arg = payload.get("state_file") or ".workflow_state.json"
                result = compact_workflow_state(
                    state_path=state_file_arg,
                    threshold_bytes=payload.get("threshold_bytes", STATE_COMPACTION_THRESHOLD_BYTES),
                    target_bytes=payload.get("target_bytes", STATE_COMPACTION_TARGET_BYTES),
                    force=raw_force,
                    max_patch_hashes=payload.get("max_patch_hashes", MAX_RETAINED_PATCH_HASHES),
                    dry_run=raw_dry_run
                )
                if result.get("status") == "ERROR":
                    _emit_cli_error(result.get("error", "State compaction failed"), exit_code=1)
                if result.get("status") == "COMPACTED_OVER_BUDGET":
                    sys.stderr.write(
                        f"Warning: Compacted workflow state '{state_file_arg}' is {result.get('after_bytes')} bytes, "
                        f"exceeding target budget of {result.get('target_bytes')} bytes.\n"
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
            elif action in ("delta-test-gate", "delta-gate"):
                if payload.get("record_baseline"):
                    result = record_baseline_failures(
                        output_path=str(payload["record_baseline"]),
                        framework=payload.get("test_framework", payload.get("framework", "auto")),
                        log_text=payload.get("current_test_log_text"),
                        log_file=payload.get("current_test_log"),
                        exit_code=payload.get("current_exit_code"),
                        cmd=payload.get("cmd"),
                        cwd=payload.get("repo_dir", payload.get("cwd", ".")) or ".",
                        timeout_seconds=payload.get("timeout", DEFAULT_TEST_TIMEOUT_SECONDS),
                        save_log=payload.get("save_log"),
                    )
                    print(json.dumps(result, indent=2))
                    if result.get("status") == "BASELINE_RECORDED":
                        sys.exit(0)
                    if result.get("error"):
                        sys.stderr.write(f"Error: {result['error']}\n")
                    sys.exit(2)

                raw_base = payload.get("baseline_failures")
                base_list_arg = raw_base if isinstance(raw_base, list) else None
                base_file_arg = raw_base if isinstance(raw_base, str) else payload.get("baseline_file")
                result = evaluate_delta_test_gate(
                    baseline_failures=base_list_arg,
                    baseline_file=base_file_arg,
                    baseline_log_file=payload.get("baseline_log"),
                    baseline_log_text=payload.get("baseline_log_text"),
                    current_log_file=payload.get("current_test_log"),
                    current_log_text=payload.get("current_test_log_text"),
                    current_exit_code=payload.get("current_exit_code"),
                    cmd=payload.get("cmd"),
                    cwd=payload.get("repo_dir", payload.get("cwd", ".")) or ".",
                    timeout_seconds=payload.get("timeout", DEFAULT_TEST_TIMEOUT_SECONDS),
                    save_log=payload.get("save_log"),
                    framework=payload.get("test_framework", payload.get("framework", "auto")),
                )
                print(json.dumps(result, indent=2))
                st = result.get("status")
                if st == "STATUS_DELTA_REGRESSION_PASS":
                    sys.exit(0)
                if st == "NEW_REGRESSIONS_DETECTED":
                    sys.exit(1)
                if result.get("error"):
                    sys.stderr.write(f"Error: {result['error']}\n")
                sys.exit(2)
            elif action in ("run-test-cmd", "run-test"):
                result = run_command_with_timeout(
                    command=payload.get("cmd", ""),
                    cwd=payload.get("repo_dir", payload.get("cwd", ".")) or ".",
                    timeout_seconds=payload.get("timeout", DEFAULT_TEST_TIMEOUT_SECONDS),
                )
                saved_log_path, save_log_error = _maybe_save_command_log(payload.get("save_log"), result)
                if saved_log_path is not None:
                    result["saved_log"] = saved_log_path
                if save_log_error is not None:
                    result["save_log_error"] = save_log_error
                print(json.dumps(result, indent=2))
                st = result.get("status")
                if st == "PASSED":
                    sys.exit(0)
                if st == "FAILED":
                    sys.exit(1)
                if result.get("error"):
                    sys.stderr.write(f"Error: {result['error']}\n")
                sys.exit(2)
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
