#!/usr/bin/env python3
"""
Automated Defect Verification & Resolution Workflow - Deterministic Decision Engine
Single, zero-dependency Python script implementing all deterministic mathematical,
sizing, complexity, graph partitioning, and cryptographic hashing formulas.

Standard Library only: sys, os, json, math, hashlib, re, argparse
Compatible with Python 3.8+ across Windows, Linux, and macOS.
"""

import sys
import os
import json
import math
import hashlib
import re
import ast
import argparse
import shutil
import subprocess
from typing import Dict, List, Any, Optional, Set, Tuple


# ==============================================================================
# 1. Auditor Pool Sizing & Partitioning Heuristic
# ==============================================================================

def calculate_auditor_pool(
    file_count: int,
    domain_count: int,
    max_auditors: int = 4
) -> Dict[str, Any]:
    """
    Computes:
      N_auditors = clamp(1, max(D_domains, ceil(F_files / 25)), K_max_auditors)
    Determines partitioning strategy:
      - DOMAIN_PARTITIONING (if domain_count >= 2)
      - ORTHOGONAL_LENSES (if domain_count < 2 and file_count >= 10)
      - SINGLE_AUDITOR (otherwise)
    """
    file_count = max(0, int(file_count))
    domain_count = max(0, int(domain_count))
    max_auditors = max(1, int(max_auditors))

    file_based_size = math.ceil(file_count / 25.0) if file_count > 0 else 1
    raw_size = max(domain_count, file_based_size)
    n_auditors = max(1, min(raw_size, max_auditors))

    if domain_count >= 2:
        strategy = "DOMAIN_PARTITIONING"
        description = f"Partition codebase across {n_auditors} architectural subsystems / top-level modules."
    elif file_count >= 10:
        strategy = "ORTHOGONAL_LENSES"
        n_auditors = min(4, max_auditors)
        description = f"Scan target module with {n_auditors} specialized analysis lenses: Correctness, Performance, Concurrency, Security."
    else:
        strategy = "SINGLE_AUDITOR"
        n_auditors = 1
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
    validation_errors = []
    normalized_units = []
    unit_by_id = {}

    for idx, unit in enumerate(work_units):
        unit_id = unit.get("unit_id") or unit.get("manifest_id") or unit.get("id") or f"UNIT-{idx+1:03d}"
        files = [str(f).strip().replace("\\", "/") for f in unit.get("target_files", []) if str(f).strip()]
        symbols = [str(s).strip() for s in unit.get("target_symbols", []) if str(s).strip()]
        dependencies = [str(d).strip() for d in unit.get("dependencies", []) if str(d).strip()]

        locks = unit.get("symbol_reservation_locks", {})
        exclusive_write = locks.get("exclusive_write")
        if exclusive_write is None:
            exclusive_write = list(symbols)
        else:
            exclusive_write = [str(s).strip() for s in exclusive_write if str(s).strip()]

        shared_read = locks.get("shared_read", [])
        shared_read = [str(s).strip() for s in shared_read if str(s).strip()]

        # Sizing checks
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
            "target_files": sorted(list(set(files))),
            "target_symbols": sorted(list(set(symbols))),
            "dependencies": sorted(list(set(dependencies))),
            "exclusive_write": sorted(list(set(exclusive_write))),
            "shared_read": sorted(list(set(shared_read))),
            "original_data": unit
        }
        normalized_units.append(norm_item)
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
    norm_path = str(file_path).strip().replace("\\", "/").lower()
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

def canonicalize_diff(diff_text: str) -> str:
    """
    Strips non-deterministic git diff lines:
      - index <hash>..<hash> <mode>
      - whitespace variances and line-ending mismatches (CRLF -> LF)
      - chunk line numbers
      - pure comment additions/deletions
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

        trimmed = line.strip()
        # Drop pure comment additions/deletions
        if trimmed.startswith(("+#", "+//", "+/*", "+*", "-#", "-//", "-/*", "-*")):
            continue

        # Strip leading whitespace on addition/deletion lines
        if line.startswith("+") or line.startswith("-"):
            canonical_lines.append(line[0] + line[1:].strip())
        else:
            canonical_lines.append(trimmed)

    # Drop empty trailing lines
    while canonical_lines and not canonical_lines[-1]:
        canonical_lines.pop()

    return "\n".join(canonical_lines)


def detect_agentic_loop(action_hashes: List[str], window: int = 8) -> Dict[str, Any]:
    """
    Multi-Cycle Rolling Loop Detection (window <= 8):
      - 1-cycle: A -> A
      - 2-cycle: A -> B -> A -> B
      - 3-cycle: A -> B -> C -> A -> B -> C
    """
    clean_hashes = [str(h).strip().lower() for h in action_hashes if str(h).strip()]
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


def get_test_file_checksums(
    patterns: Optional[List[str]] = None,
    baseline_data: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Computes SHA256 hashes of tracked test files for Gate 2 verification.
    Filters out .agent_harness/** and ephemeral test build artifacts.
    If baseline_data is provided, checks for test tampering.
    """
    search_patterns = patterns if patterns else ["*test*", "*spec*"]
    cmd = ["git", "ls-files", "--"] + search_patterns
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
        files = [f.strip() for f in proc.stdout.splitlines() if f.strip()]
    except Exception as e:
        return {"error": f"Failed to list test files: {e}", "checksums": {}}

    checksums = {}
    for fpath in files:
        norm_path = fpath.replace("\\", "/")
        # Exclude synthesized reproduction scripts and harness files
        if norm_path.startswith(".agent_harness/") or norm_path == ".agent_harness":
            continue
        # Exclude temporary cache directories
        if any(skip in norm_path for skip in ["__pycache__", ".pytest_cache", ".coverage", "node_modules", "TestResults", "bin/", "obj/"]):
            continue
        if os.path.isfile(fpath):
            try:
                with open(fpath, "rb") as f:
                    checksums[norm_path] = hashlib.sha256(f.read()).hexdigest()
            except Exception as e:
                checksums[norm_path] = f"ERROR: {e}"

    result: Dict[str, Any] = {"total_files": len(checksums), "checksums": checksums}

    if baseline_data:
        base_checksums = baseline_data.get("checksums", baseline_data)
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
        result["status"] = "REJECTED_TEST_INTEGRITY_TAMPERED" if tampered_files else "PASSED"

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

    clean_history = [str(h).strip().lower() for h in history_hashes if str(h).strip()]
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
    allow_harness: bool = True
) -> Dict[str, Any]:
    """
    Automated Gate 1: Diff AST & Path Boundary Validation.
    Rejects patches modifying existing test files or build/config files without explicit task authorization.
    Whitelists .agent_harness/**.
    """
    lines = diff_text.replace("\r\n", "\n").split("\n")
    modified_files: Set[str] = set()
    for line in lines:
        if line.startswith("--- a/") or line.startswith("+++ b/"):
            path = line[6:].strip()
            if path and path != "/dev/null":
                modified_files.add(path.replace("\\", "/"))

    forbidden_test_patterns = [
        r"(^|/)tests?/",
        r"(^|/)specs?/",
        r"_test\.[a-zA-Z0-9]+$",
        r"\.spec\.[a-zA-Z0-9]+$",
        r"\.test\.[a-zA-Z0-9]+$"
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
        r"\.(cs|fs)proj$",
        r"(^|/)Directory\.(Build|Packages)\.(props|targets)$"
    ]

    violations = []
    norm_allowed = [f.replace("\\", "/").lstrip("./") for f in (allowed_files or []) if f.strip()]

    for f in sorted(modified_files):
        norm_f = f.lstrip("./")
        # Whitelist .agent_harness/
        if allow_harness and norm_f.startswith(".agent_harness/"):
            continue

        # Check existing test file tampering
        for pat in forbidden_test_patterns:
            if re.search(pat, norm_f, re.IGNORECASE):
                violations.append(f"Gate 1 Rejection: Modification to test file outside .agent_harness: {f}")
                break

        # Check forbidden build file tampering
        for pat in forbidden_build_patterns:
            if re.search(pat, norm_f, re.IGNORECASE):
                violations.append(f"Gate 1 Rejection: Modification to protected build/config file: {f}")
                break

        # Check allowed files if provided
        if norm_allowed and norm_f not in norm_allowed:
            violations.append(f"Gate 1 Rejection: Modification outside allowed files ({norm_allowed}): {f}")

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
    Scans added lines (+) for inline linter, typecheck, or test suppressions.
    Zero-tolerance suppression invariant: fixes must resolve root causes.
    """
    lines = diff_text.replace("\r\n", "\n").split("\n")
    suppression_patterns = [
        (r"#\s*noqa", "Python flake8/ruff noqa suppression"),
        (r"#\s*type:\s*ignore", "Python type: ignore suppression"),
        (r"//\s*@ts-ignore", "TypeScript @ts-ignore suppression"),
        (r"//\s*@ts-nocheck", "TypeScript @ts-nocheck suppression"),
        (r"/\*\s*eslint-disable", "ESLint block disable suppression"),
        (r"//\s*eslint-disable-next-line", "ESLint line disable suppression"),
        (r"#\s*pylint:\s*disable", "Pylint disable suppression"),
        (r"pragma:\s*no\s*cover", "Coverage exclusion suppression"),
        (r"\[(?:[a-zA-Z0-9_.]+:)?\s*(?:System\.Diagnostics\.CodeAnalysis\.)?SuppressMessage(?:Attribute)?\s*\(", "C# / .NET SuppressMessage attribute suppression"),
        (r"#pragma\s+warning\s+disable", "C# compiler warning pragma suppression"),
        (r"//\s*nolint", "Go golangci-lint / revive nolint suppression"),
        (r"//\s*lint:ignore", "Go staticcheck lint:ignore suppression"),
        (r"#\[allow\(", "Rust compiler #[allow(...)] attribute"),
        (r"@SuppressWarnings\(", "Java / Kotlin @SuppressWarnings annotation"),
        (r"#pragma\s+(GCC|clang)\s+diagnostic\s+ignored", "C/C++ compiler diagnostic suppression")
    ]

    found_suppressions = []
    current_file = None
    line_number = 0

    for line in lines:
        if line.startswith("+++ b/"):
            current_file = line[6:].strip().replace("\\", "/")
            continue
        if line.startswith("@@"):
            m = re.match(r"^@@\s+-[0-9,]+\s+\+([0-9]+)", line)
            if m:
                line_number = int(m.group(1)) - 1
            continue
        if line.startswith("+") and not line.startswith("+++"):
            line_number += 1
            added_content = line[1:]
            for pat, desc in suppression_patterns:
                if re.search(pat, added_content, re.IGNORECASE):
                    found_suppressions.append({
                        "file": current_file or "unknown",
                        "line": line_number,
                        "pattern": pat,
                        "description": desc,
                        "line_content": added_content.strip()
                    })
        elif not line.startswith("-"):
            line_number += 1

    return {
        "gate": "GATE_3_SUPPRESSIONS",
        "status": "PASSED" if not found_suppressions else "REJECTED",
        "suppressions_found": found_suppressions,
        "suppression_count": len(found_suppressions)
    }


def parse_anchored_editblocks(text: str) -> Dict[str, Any]:
    """
    Parses <<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE blocks.
    Can extract target file path if preceded by a file indicator (e.g. `### path/to/file` or `File: path/to/file`).
    Returns structured block list with Target and Replacement for tool consumption.
    """
    pattern = re.compile(
        r"(?:(?:File|Path|#+)\s*[:`]?\s*([^\r\n`]+?)[`:]?(?:\r?\n)+\s*)?"
        r"<<<<<<<\s*SEARCH\r?\n(.*?)\r?\n=======\r?\n(.*?)\r?\n>>>>>>>\s*REPLACE",
        re.DOTALL
    )
    blocks = []
    for match in pattern.finditer(text):
        fpath = match.group(1).strip() if match.group(1) else ""
        target = match.group(2)
        replacement = match.group(3)
        blocks.append({
            "file_path": fpath,
            "target": target,
            "replacement": replacement
        })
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
    ".idea", ".vscode", "vendor", "packages"
}

def detect_source_language(file_path: str) -> Optional[str]:
    ext = os.path.splitext(file_path)[1].lower()
    return SUPPORTED_LANGUAGE_EXTENSIONS.get(ext)

def find_jdk_java_executable() -> str:
    """
    Resolves a JDK-backed 'java' executable rather than a legacy JRE path shim
    so that jdk.compiler (ToolProvider.getSystemJavaCompiler()) and modern class
    file versions are available at runtime.
    """
    is_win = sys.platform.startswith("win")
    java_bin = "java.exe" if is_win else "java"

    # 1. Prefer sibling 'java' next to 'javac' on PATH (resolving symlinks on Linux/macOS)
    javac_path = shutil.which("javac")
    if javac_path:
        real_javac = os.path.realpath(javac_path)
        sibling_java = os.path.join(os.path.dirname(real_javac), java_bin)
        if os.path.isfile(sibling_java):
            return sibling_java

    # 2. Check JAVA_HOME environment variable
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        home_java = os.path.join(java_home, "bin", java_bin)
        if os.path.isfile(home_java):
            return home_java

    # 3. Fallback to default 'java' on PATH
    return shutil.which("java") or "java"

def resolve_platform_dir() -> str:
    """
    Determines the platform directory under skills/verify-and-fix/bin/<platform>/.
    Supports both amd64 and arm across Windows, Linux, and macOS:
    - windows-amd64 (Windows on x86_64)
    - windows-arm64 (Windows on ARM64, e.g. Snapdragon laptops)
    - linux-amd64 (Linux on x86_64)
    - linux-arm64 (Linux on ARM64 / aarch64)
    - darwin-amd64 (macOS on Intel x86_64)
    - darwin-arm64 (macOS on Apple Silicon ARM64)
    """
    import platform
    machine = platform.machine().lower()
    is_arm = machine in ("arm64", "aarch64", "armv8b", "armv8l", "arm")

    if sys.platform.startswith("win"):
        return "windows-arm64" if is_arm else "windows-amd64"
    if sys.platform == "darwin":
        return "darwin-arm64" if is_arm else "darwin-amd64"
    return "linux-arm64" if is_arm else "linux-amd64"

def find_indexer_path(bin_dir: str, filename: str) -> Optional[str]:
    """
    Locates indexer executable/script in the active platform binary directory or PATH.
    """
    cand = os.path.join(bin_dir, filename)
    if os.path.isfile(cand):
        return cand
    which_cand = shutil.which(filename)
    if which_cand and os.path.isfile(which_cand):
        return which_cand
    return None


def run_language_specific_indexer(
    target_path: str,
    language: str,
    is_dir: bool = False
) -> List[Dict[str, Any]]:
    """
    Executes the distributed AST indexer in skills/verify-and-fix/bin/<platform>/
    for the target language (supporting both --file and batch --dir execution).
    """
    script_dir = os.path.dirname(os.path.abspath(__file__))
    plugin_root = os.path.dirname(script_dir)
    is_win = sys.platform.startswith("win")
    platform_dir = resolve_platform_dir()
    bin_dir = os.path.join(plugin_root, "bin", platform_dir)
    ext = ".exe" if is_win else ""
    mode_flag = "--dir" if is_dir else "--file"

    native_bin_map = {
        "go": f"ast-indexer-go{ext}",
        "csharp": f"ast-indexer-csharp{ext}",
        "rust": f"ast-indexer-rust{ext}",
        "c": f"ast-indexer-cpp{ext}",
        "cpp": f"ast-indexer-cpp{ext}",
    }

    cmd: Optional[List[str]] = None
    if language in native_bin_map:
        bin_path = find_indexer_path(bin_dir, native_bin_map[language])
        if bin_path:
            cmd = [bin_path, mode_flag, target_path]
    elif language == "java":
        jar_path = find_indexer_path(bin_dir, "ast-indexer-java.jar")
        if jar_path:
            cmd = [find_jdk_java_executable(), "-jar", jar_path, mode_flag, target_path]
    elif language == "kotlin":
        jar_path = find_indexer_path(bin_dir, "ast-indexer-kotlin.jar")
        if jar_path:
            cmd = [find_jdk_java_executable(), "-jar", jar_path, mode_flag, target_path]
    elif language in ("typescript", "javascript"):
        cjs_path = find_indexer_path(bin_dir, "ast-indexer-ts.cjs")
        if cjs_path:
            cmd = ["node", cjs_path, mode_flag, target_path]
    elif language == "python":
        py_path = find_indexer_path(bin_dir, "ast-indexer-python.py")
        if py_path:
            cmd = [sys.executable, py_path, mode_flag, target_path]

    if cmd:
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if proc.returncode == 0 and proc.stdout.strip():
                data = json.loads(proc.stdout)
                if isinstance(data, list):
                    return data
            elif proc.returncode != 0 and proc.stderr:
                sys.stderr.write(f"[WARN] AST indexer for {language} exited with code {proc.returncode}: {proc.stderr.strip()[:200]}\n")
        except Exception as e:
            sys.stderr.write(f"[WARN] Error executing AST indexer for {language}: {e}\n")
    else:
        sys.stderr.write(f"[WARN] No AST indexer binary found for language '{language}' in {bin_dir}\n")

    return []

def parse_source_file_symbols(file_path: str) -> List[Dict[str, Any]]:
    lang = detect_source_language(file_path)
    if not lang:
        return []
    return run_language_specific_indexer(file_path, lang, is_dir=False)

def compute_symbol_graph_and_ranking(
    symbols: List[Dict[str, Any]],
    max_tokens: int = 1024,
    active_seed_files: Optional[Set[str]] = None
) -> Tuple[List[Dict[str, Any]], str]:
    symbol_by_name = {s["symbol_name"]: s for s in symbols}
    short_names: Dict[str, List[Dict[str, Any]]] = {}
    for s in symbols:
        name = s["symbol_name"]
        short = re.split(r"[.:]+", name)[-1]
        short_names.setdefault(short, []).append(s)

    for s in symbols:
        s["callers"] = []
        s["resolved_callees"] = []

    for s in symbols:
        for callee_name in s.get("callees", []):
            if callee_name in symbol_by_name:
                target = symbol_by_name[callee_name]
                if target["symbol_name"] != s["symbol_name"]:
                    s["resolved_callees"].append(target["symbol_name"])
                    target["callers"].append(s["symbol_name"])
            elif callee_name in short_names:
                for target in short_names[callee_name]:
                    if target["symbol_name"] != s["symbol_name"]:
                        s["resolved_callees"].append(target["symbol_name"])
                        target["callers"].append(s["symbol_name"])

    # Deduplicate callers and callees
    for s in symbols:
        s["callers"] = sorted(list(set(s["callers"])))
        s["resolved_callees"] = sorted(list(set(s["resolved_callees"])))

    # Compute Personalized PageRank over directed symbol call graph + structural hub priors
    n_syms = len(symbols)
    if n_syms > 0:
        damping = 0.85
        idx_by_name = {s["symbol_name"]: i for i, s in enumerate(symbols)}

        # Build personalization vector seeded by symbol type, complexity, and active task files
        raw_p = []
        for s in symbols:
            kind = s.get("symbol_type", "").lower()
            w = 2.5 if kind in ("class", "interface", "struct", "trait", "record", "object") else 1.0
            w += 0.1 * min(int(s.get("cyclomatic_complexity", 1)), 50)
            if active_seed_files and s.get("file") in active_seed_files:
                w *= 3.0
            raw_p.append(w)
        total_p = sum(raw_p) or 1.0
        p_vec = [w / total_p for w in raw_p]

        # Power iteration for Personalized PageRank
        ranks = list(p_vec)
        out_indices: List[List[int]] = []
        for s in symbols:
            targets = [idx_by_name[c] for c in s["resolved_callees"] if c in idx_by_name]
            out_indices.append(targets)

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

    max_chars = max_tokens * 4
    open_tag = "<partition_ast_subgraph>\n<!-- Generated via Deterministic Multi-Language AST Symbol Indexer (PageRank + CST) -->"
    close_tag = "\n</partition_ast_subgraph>"
    elided_comment = "\n<!-- Additional symbols elided to preserve token budget -->"
    budget_ceiling = max(0, max_chars - len(open_tag) - len(close_tag) - len(elided_comment) - 16)

    # First select the top-ranked symbols that fit strictly within the token budget
    selected_by_file: Dict[str, List[Dict[str, Any]]] = {}
    seen_files: Set[str] = set()
    used_chars = 0
    truncated = False

    for s in ranked:
        fpath = s["file"]
        header_cost = len(f"\n### File: `{fpath}`\n") if fpath not in seen_files else 0

        lines = f"L{s['line_range'][0]}-L{s['line_range'][1]}"
        comp = f"Complexity: {s.get('cyclomatic_complexity', 1)}"
        entry = f"- `{s['signature']}` ({lines}) [{comp}]"
        if s.get("docstring"):
            first_doc = s["docstring"].splitlines()[0][:70]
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

    # Render selected symbols grouped by file (ordered by highest symbol centrality in each file)
    md_lines = [open_tag]
    for fpath, items in selected_by_file.items():
        md_lines.append(f"\n### File: `{fpath}`")
        # Sort symbols within the file by line number for natural reading order
        items_sorted = sorted(items, key=lambda pair: pair[0].get("line_range", [0])[0])
        for _, entry_text in items_sorted:
            md_lines.append(entry_text)

    if truncated:
        md_lines.append(elided_comment)

    md_lines.append("</partition_ast_subgraph>")
    markdown_output = "\n".join(md_lines)
    return ranked, markdown_output

def build_ast_index(
    target_path: str,
    max_tokens: int = 1024,
    force: bool = False,
    cache_dir: str = ".agent_harness/ast_cache"
) -> Dict[str, Any]:
    norm_target = os.path.normpath(target_path).replace("\\", "/")
    all_files = []
    is_dir_target = False

    if os.path.isfile(target_path):
        all_files.append(target_path)
    elif os.path.isdir(target_path):
        is_dir_target = True
        for root, dirs, files in os.walk(target_path):
            dirs[:] = [d for d in dirs if d not in IGNORED_DIRECTORIES and not d.startswith(".")]
            for f in files:
                ext = os.path.splitext(f)[1].lower()
                if ext in SUPPORTED_LANGUAGE_EXTENSIONS:
                    all_files.append(os.path.join(root, f))
    else:
        # Path does not exist or empty
        return {
            "status": "ERROR",
            "message": f"Target path does not exist: {target_path}",
            "partition_scope": norm_target,
            "symbols": []
        }

    all_files.sort()

    # Calculate aggregate mtime, size, and max_tokens checksum
    hasher = hashlib.sha256()
    hasher.update(f"{norm_target}:max_tokens={max_tokens}".encode("utf-8"))
    for f in all_files:
        try:
            stat = os.stat(f)
            hasher.update(f"{f}:{stat.st_mtime}:{stat.st_size}".encode("utf-8"))
        except Exception:
            pass
    mtime_checksum = hasher.hexdigest()

    scope_hash = hashlib.md5(f"{norm_target}:{max_tokens}".encode("utf-8")).hexdigest()
    cache_file = os.path.join(cache_dir, f"ast_{scope_hash}.json")

    # Check cache freshness
    if not force and os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cached_data = json.load(f)
                if cached_data.get("mtime_checksum") == mtime_checksum:
                    cached_data["from_cache"] = True
                    return cached_data
        except Exception:
            pass

    # Recompute index: group by language and invoke each indexer once in batch mode when indexing a directory
    all_symbols = []
    lang_counts: Dict[str, int] = {}
    for f in all_files:
        lang = detect_source_language(f)
        if lang:
            lang_counts[lang] = lang_counts.get(lang, 0) + 1

    if is_dir_target:
        # Dispatch once per language using --dir for fast single-JVM/Node/native batch execution
        dispatched_engines: Set[str] = set()
        for lang in sorted(lang_counts.keys()):
            # C and C++ share the same ast-indexer-cpp binary; TypeScript and JavaScript share ast-indexer-ts.cjs
            engine_key = (
                "cpp_shared" if lang in ("c", "cpp")
                else ("ts_shared" if lang in ("typescript", "javascript") else lang)
            )
            if engine_key in dispatched_engines:
                continue
            dispatched_engines.add(engine_key)
            batch_symbols = run_language_specific_indexer(target_path, lang, is_dir=True)
            all_symbols.extend(batch_symbols)
    else:
        for f in all_files:
            file_symbols = parse_source_file_symbols(f)
            all_symbols.extend(file_symbols)

    ranked_symbols, markdown_output = compute_symbol_graph_and_ranking(all_symbols, max_tokens=max_tokens)

    result = {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "DeterministicPartitionASTMap",
        "status": "SUCCESS",
        "partition_scope": norm_target,
        "mtime_checksum": mtime_checksum,
        "total_files": len(all_files),
        "total_symbols": len(all_symbols),
        "languages": lang_counts,
        "max_token_ceiling": max_tokens,
        "ranked_symbols": ranked_symbols,
        "markdown_subgraph": markdown_output,
        "from_cache": False
    }

    # Atomically write to cache_dir
    try:
        os.makedirs(cache_dir, exist_ok=True)
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
        result["cache_file"] = cache_file.replace("\\", "/")
    except Exception:
        pass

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

    symbols = data.get("ranked_symbols", data.get("symbols", []))
    matched = []

    s_lower = symbol_name.lower() if symbol_name else None
    f_lower = file_name.lower().replace("\\", "/") if file_name else None

    for s in symbols:
        sym_match = True
        if s_lower:
            sym_match = s_lower in s.get("symbol_name", "").lower()
        file_match = True
        if f_lower:
            file_match = f_lower in s.get("file", "").lower()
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
    p_integ.add_argument("--patterns", type=str, nargs="*", default=["*test*", "*spec*"], help="Glob patterns for test files")
    p_integ.add_argument("--baseline", type=str, help="Path to baseline test checksums JSON snapshot to verify test integrity")

    # Subcommand: check-boundary (Gate 1)
    p_bound = subparsers.add_parser("check-boundary", help="Automated Gate 1: Validate diff file paths against test tampering and bounds")
    p_bound.add_argument("--diff-file", type=str, help="Path to git diff file")
    p_bound.add_argument("--diff-text", type=str, help="Raw git diff text")
    p_bound.add_argument("--allowed-files", type=str, nargs="*", default=[], help="Allowed file paths for active work unit")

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
    p_ast_idx.add_argument("--path", "-p", type=str, required=True, help="Directory, partition, or file to index")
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
                sys.stderr.write(f"Error: diff file not found: {args.diff_file}\n")
                sys.exit(1)
            with open(args.diff_file, "r", encoding="utf-8", errors="replace") as f:
                diff_text = f.read()
        elif args.diff_text:
            diff_text = args.diff_text
        else:
            diff_text = sys.stdin.read()

        history = list(args.history_hashes or [])
        if args.history_file and os.path.exists(args.history_file):
            try:
                with open(args.history_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        history = data.get("patch_history", data.get("canonical_patch_hashes", history))
                    elif isinstance(data, list):
                        history = data
            except Exception as e:
                sys.stderr.write(f"Warning: Failed to parse history file: {e}\n")

        result = detect_patch_oscillation(diff_text, history)

    elif args.command == "partition-units":
        units = []
        if args.units_file:
            if not os.path.exists(args.units_file):
                sys.stderr.write(f"Error: units file not found: {args.units_file}\n")
                sys.exit(1)
            with open(args.units_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                units = data.get("work_units", data) if isinstance(data, dict) else data
        elif args.units_json:
            data = json.loads(args.units_json)
            units = data.get("work_units", data) if isinstance(data, dict) else data
        else:
            raw_input = sys.stdin.read().strip()
            if raw_input:
                data = json.loads(raw_input)
                units = data.get("work_units", data) if isinstance(data, dict) else data

        result = partition_work_units(units, max_concurrency=args.max_concurrency)
        print(json.dumps(result, indent=2))
        if not result.get("valid", True):
            sys.exit(2)
        sys.exit(0)

    elif args.command == "loop-detect":
        result = detect_agentic_loop(action_hashes=args.hashes, window=args.window)

    elif args.command == "test-integrity":
        baseline = None
        if args.baseline:
            if not os.path.exists(args.baseline):
                sys.stderr.write(f"Error: baseline file not found: {args.baseline}\n")
                sys.exit(1)
            with open(args.baseline, "r", encoding="utf-8") as f:
                baseline = json.load(f)
        result = get_test_file_checksums(patterns=args.patterns, baseline_data=baseline)
        if baseline and result.get("tampered"):
            print(json.dumps(result, indent=2))
            sys.exit(2)

    elif args.command == "check-boundary":
        diff_text = ""
        if args.diff_file:
            if not os.path.exists(args.diff_file):
                sys.stderr.write(f"Error: diff file not found: {args.diff_file}\n")
                sys.exit(1)
            with open(args.diff_file, "r", encoding="utf-8", errors="replace") as f:
                diff_text = f.read()
        elif args.diff_text:
            diff_text = args.diff_text
        else:
            diff_text = sys.stdin.read()
        result = check_diff_boundary(diff_text=diff_text, allowed_files=args.allowed_files)
        print(json.dumps(result, indent=2))
        if result.get("status") != "PASSED":
            sys.exit(2)
        sys.exit(0)

    elif args.command == "check-suppressions":
        diff_text = ""
        if args.diff_file:
            if not os.path.exists(args.diff_file):
                sys.stderr.write(f"Error: diff file not found: {args.diff_file}\n")
                sys.exit(1)
            with open(args.diff_file, "r", encoding="utf-8", errors="replace") as f:
                diff_text = f.read()
        elif args.diff_text:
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
                sys.stderr.write(f"Error: file not found: {args.file}\n")
                sys.exit(1)
            with open(args.file, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        elif args.text:
            text = args.text
        else:
            text = sys.stdin.read()
        result = parse_anchored_editblocks(text=text)

    elif args.command == "ast-index":
        index_res = build_ast_index(
            target_path=args.path,
            max_tokens=args.max_tokens,
            force=args.force
        )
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
        sys.exit(0)

    elif args.command == "eval":
        payload_raw = args.payload
        if not payload_raw:
            payload_raw = sys.stdin.read().strip()
        if not payload_raw:
            sys.stderr.write("Error: eval requires a JSON payload via --payload or stdin\n")
            sys.exit(1)

        payload = json.loads(payload_raw)
        action = payload.get("command") or payload.get("action")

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
                file_path=payload.get("file", ""),
                symbol_name=payload.get("symbol", ""),
                category=payload.get("category", "")
            )
        elif action in ("diff-hash", "oscillation"):
            result = detect_patch_oscillation(
                current_diff=payload.get("diff", ""),
                history_hashes=payload.get("history", [])
            )
        elif action in ("partition-units", "partition"):
            result = partition_work_units(
                work_units=payload.get("work_units", []),
                max_concurrency=payload.get("max_concurrency", MAX_PARALLEL_IMPLEMENTERS)
            )
            print(json.dumps(result, indent=2))
            if not result.get("valid", True):
                sys.exit(2)
            sys.exit(0)
        elif action in ("loop-detect", "loop"):
            result = detect_agentic_loop(
                action_hashes=payload.get("hashes", []),
                window=payload.get("window", 8)
            )
        elif action in ("test-integrity", "integrity"):
            result = get_test_file_checksums(
                patterns=payload.get("patterns"),
                baseline_data=payload.get("baseline")
            )
        elif action in ("check-boundary", "boundary"):
            result = check_diff_boundary(
                diff_text=payload.get("diff", ""),
                allowed_files=payload.get("allowed_files")
            )
            print(json.dumps(result, indent=2))
            if result.get("status") != "PASSED":
                sys.exit(2)
            sys.exit(0)
        elif action in ("check-suppressions", "suppressions"):
            result = check_inline_suppressions(
                diff_text=payload.get("diff", "")
            )
            print(json.dumps(result, indent=2))
            if result.get("status") != "PASSED":
                sys.exit(2)
            sys.exit(0)
        elif action in ("parse-editblocks", "editblocks"):
            result = parse_anchored_editblocks(
                text=payload.get("text", "")
            )
        elif action in ("ast-index", "index"):
            result = build_ast_index(
                target_path=payload.get("path", payload.get("target_path", ".")),
                max_tokens=payload.get("max_tokens", 1024),
                force=payload.get("force", False)
            )
            if payload.get("format") == "markdown":
                print(result.get("markdown_subgraph", ""))
                sys.exit(0)
        elif action in ("ast-query", "query"):
            result = query_ast_index(
                cache_or_path=payload.get("path", payload.get("cache_file", ".")),
                symbol_name=payload.get("symbol"),
                file_name=payload.get("file"),
                callers=payload.get("callers", False),
                callees=payload.get("callees", False)
            )
        else:
            sys.stderr.write(f"Error: Unknown eval action '{action}'\n")
            sys.exit(1)

    # Output clean JSON to stdout
    print(json.dumps(result, indent=2))
    sys.exit(0)


if __name__ == "__main__":
    main()
