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
import argparse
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
        unit_id = unit.get("unit_id") or unit.get("id") or f"UNIT-{idx+1:03d}"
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


def get_test_file_checksums(patterns: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    Computes SHA256 hashes of tracked test files for Gate 2 verification.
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
        if os.path.isfile(fpath):
            try:
                with open(fpath, "rb") as f:
                    checksums[fpath.replace("\\", "/")] = hashlib.sha256(f.read()).hexdigest()
            except Exception as e:
                checksums[fpath.replace("\\", "/")] = f"ERROR: {e}"

    return {"total_files": len(checksums), "checksums": checksums}


def detect_patch_oscillation(
    current_diff: str,
    history_hashes: List[str]
) -> Dict[str, Any]:
    """
    Computes canonical SHA256 of current diff and checks for 2-cycle oscillation:
      SHA256(Canonical(Diff_N)) == SHA256(Canonical(Diff_{N-2}))
    Also checks general recurring oscillation across all history.
    """
    canonical = canonicalize_diff(diff_text=current_diff)
    current_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    clean_history = [str(h).strip().lower() for h in history_hashes if str(h).strip()]
    is_2cycle_oscillation = False
    oscillating_round = None

    # Check N vs N-2 (2-cycle oscillation rule)
    if len(clean_history) >= 2 and current_hash == clean_history[-2]:
        is_2cycle_oscillation = True
        oscillating_round = len(clean_history) - 1

    # Check any prior recurrence
    any_recurrence = current_hash in clean_history
    first_seen_round = clean_history.index(current_hash) + 1 if any_recurrence else None

    return {
        "current_hash": current_hash,
        "is_oscillating": is_2cycle_oscillation,
        "oscillation_type": "2_CYCLE_OSCILLATION" if is_2cycle_oscillation else ("RECURRING_DIFF" if any_recurrence else "NONE"),
        "oscillating_target_round": oscillating_round,
        "first_seen_round": first_seen_round,
        "history_length": len(clean_history)
    }


# ==============================================================================
# 7. Unified CLI Router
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
        result = get_test_file_checksums(patterns=args.patterns)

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
            result = get_test_file_checksums(patterns=payload.get("patterns"))
        else:
            sys.stderr.write(f"Error: Unknown eval action '{action}'\n")
            sys.exit(1)

    # Output clean JSON to stdout
    print(json.dumps(result, indent=2))
    sys.exit(0)


if __name__ == "__main__":
    main()
