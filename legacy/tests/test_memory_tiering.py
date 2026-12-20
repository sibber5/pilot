import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DECISION_ENGINE_PATH = REPO_ROOT / "skills" / "verify-and-fix" / "scripts" / "decision_engine.py"

_SPEC = importlib.util.spec_from_file_location("decision_engine_memory_tiering", str(DECISION_ENGINE_PATH))
assert _SPEC is not None and _SPEC.loader is not None
de = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(de)


def _run_cli(args, cwd=None, stdin_text=None):
    return subprocess.run(
        [sys.executable, str(DECISION_ENGINE_PATH), *args],
        cwd=str(cwd or REPO_ROOT),
        input=stdin_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )


def _build_50_turn_bloated_state():
    """Constructs a realistic >256 KB .workflow_state.json with 50 simulated iteration turns."""
    tombstones = [
        de.compute_tombstone_hash("src/core/auth.py", "verify_token", "bug", ast_kind="FunctionDef"),
        de.compute_tombstone_hash("src/core/auth.py", "verify_token", "bug", ast_kind="MethodDef"),
        de.compute_tombstone_hash("src/core/user.py", "email", "bug", ast_kind="PropertyDef"),
        de.compute_tombstone_hash("src/core/user.py", "email", "bug", ast_kind="ClassDef"),
        de.compute_tombstone_hash("src/legacy/io.py", "flush", "performance_bottleneck"),
    ]
    for idx, t in enumerate(tombstones, 1):
        t["suppressed_in_iteration"] = idx
        t["verbose_trace"] = ("STACK_TRACE_LINE_" + str(idx) + " " * 20) * 120

    exhausted = [
        {
            "finding_id": "AUD-099",
            "file_path": "src/core/worker.py",
            "symbol_name": "WorkerPool.drain",
            "category": "concurrency",
            "ast_kind": "MethodDef",
            "signature_hash": de.compute_tombstone_hash(
                "src/core/worker.py", "WorkerPool.drain", "concurrency", ast_kind="MethodDef"
            )["signature_hash"],
            "reason": "FAILED_CEILING_REACHED: " + ("long diagnostic detail " * 30),
            "raw_stderr": "ERROR_LOG\n" * 400,
        }
    ]

    patch_hashes = [hashlib.sha256(f"patch-round-{i}".encode("utf-8")).hexdigest() for i in range(1, 51)]

    resolved = [
        {
            "finding_id": f"AUD-{i:03d}",
            "commit_hash": hashlib.sha1(f"commit-{i}".encode("utf-8")).hexdigest(),
            "resolved_files": [f"src/module_{i % 5}/handler.py"],
            "raw_diff": f"--- a/src/module_{i % 5}/handler.py\n+++ b/src/module_{i % 5}/handler.py\n"
                        + ("+    # verbose diff body line\n" * 80),
            "test_output": f"pytest output for round {i}: " + ("PASSED " * 300),
        }
        for i in range(1, 21)
    ]

    iteration_turns = [
        {
            "turn": i,
            "stage": f"STAGE_{(i % 6) + 1}",
            "stdout": f"[turn {i}] " + ("test_runner_stdout_line_abcdefghijklmnopqrstuvwxyz\n" * 120),
            "stderr": f"[turn {i}] " + ("warning_or_trace_line_0123456789\n" * 40),
            "raw_diff": f"diff --git a/src/f{i}.py b/src/f{i}.py\n" + ("+x = 1\n" * 100),
        }
        for i in range(1, 51)
    ]

    state = {
        "state_version": "2.0.0",
        "iteration_index": 50,
        "active_git_head": "deadbeef" * 5,
        "iteration_start_head": "cafebabe" * 5,
        "integration_branch": "workflow/candidate-fixes",
        "semantic_memory": {
            "ast_cache_manifest": ".agent_harness/ast_cache/manifest.json",
            "global_symbol_count": 1420,
            "indexed_languages": ["python", "typescript", "go"],
            "inline_ast_dump": [{"symbol": f"sym_{i}", "body": "x" * 200} for i in range(80)],
        },
        "episodic_memory": {
            "resolved_findings": resolved,
            "unverified_tombstones": tombstones,
            "exhausted_implementation_findings": exhausted,
            "cumulative_patch_hashes": patch_hashes,
            "active_regression_test_matrix": [
                {
                    "test_identifier": "tests/test_core.py::test_auth",
                    "test_type": "EXISTING_P2P",
                    "command": "pytest tests/test_core.py",
                    "raw_log": "OK " * 500,
                },
                {
                    "test_identifier": ".agent_harness/reproduce_AUD-001.py",
                    "test_type": "SYNTHESIZED_HARNESS",
                    "command": "python .agent_harness/reproduce_AUD-001.py",
                },
            ],
            "regression_test_matrix_checksum": "",
            "historical_execution_digests": [],
        },
        "working_state": {
            "active_phase": "STAGE_6_INTEGRATION",
            "active_domain": "core",
            "target_branch": "main",
            "token_spend": {
                "prompt_tokens": 125000,
                "completion_tokens": 24500,
                "tokens_consumed": 149500,
                "financial_spend_usd": 1.85,
            },
            "convergence_metrics": {
                "iterations_completed": 50,
                "delta_i": 0,
                "oscillation_detected": False,
                "convergence_status": "CONVERGING",
            },
            "transient_debug_log": "DEBUG " * 2000,
        },
        "iteration_turns": iteration_turns,
    }
    return state, tombstones, patch_hashes


class TestTombstoneAstKindDisambiguation(unittest.TestCase):
    """--ast-kind tombstone disambiguation & backward compatibility."""

    def test_backward_compatibility_when_ast_kind_omitted_or_blank(self):
        expected_key = "src/core/auth.py::verify_token::bug"
        expected_hash = hashlib.sha256(expected_key.encode("utf-8")).hexdigest()

        res_default = de.compute_tombstone_hash("./src/core/auth.py", "verify_token", "BUG")
        res_none = de.compute_tombstone_hash("src/core/auth.py", "verify_token", "bug", ast_kind=None)
        res_empty = de.compute_tombstone_hash("src/core/auth.py", "verify_token", "bug", ast_kind="   ")

        for res in (res_default, res_none, res_empty):
            self.assertEqual(res["canonical_key"], expected_key)
            self.assertEqual(res["signature_hash"], expected_hash)
            self.assertIsNone(res["ast_kind"])

    def test_ast_kind_disambiguates_same_identifier_across_node_kinds(self):
        kinds = ["ClassDef", "FunctionDef", "MethodDef", "PropertyDef"]
        results = {
            k: de.compute_tombstone_hash("src/models/user.py", "email", "bug", ast_kind=k)
            for k in kinds
        }
        bare = de.compute_tombstone_hash("src/models/user.py", "email", "bug")

        all_hashes = [r["signature_hash"] for r in results.values()] + [bare["signature_hash"]]
        self.assertEqual(len(set(all_hashes)), len(kinds) + 1)

        for k, r in results.items():
            self.assertEqual(r["ast_kind"], k)
            self.assertTrue(r["canonical_key"].endswith(f"#ast_kind={k.lower()}"))

        # Normalization consistency across case and whitespace
        r_trimmed = de.compute_tombstone_hash("src/models/user.py", "email", "bug", ast_kind="  methoddef  ")
        self.assertEqual(r_trimmed["signature_hash"], results["MethodDef"]["signature_hash"])
        self.assertEqual(r_trimmed["canonical_key"], results["MethodDef"]["canonical_key"])

    def test_tombstone_cli_and_eval_support_ast_kind(self):
        proc_method = _run_cli([
            "tombstone-hash",
            "--file", "src/user.py",
            "--symbol", "email",
            "--category", "bug",
            "--ast-kind", "MethodDef",
        ])
        self.assertEqual(proc_method.returncode, 0, msg=proc_method.stderr)
        out_method = json.loads(proc_method.stdout)
        self.assertEqual(out_method["ast_kind"], "MethodDef")

        proc_prop = _run_cli([
            "tombstone-hash",
            "--file", "src/user.py",
            "--symbol", "email",
            "--category", "bug",
            "--ast-kind", "PropertyDef",
        ])
        self.assertEqual(proc_prop.returncode, 0, msg=proc_prop.stderr)
        out_prop = json.loads(proc_prop.stdout)
        self.assertEqual(out_prop["ast_kind"], "PropertyDef")
        self.assertNotEqual(out_method["signature_hash"], out_prop["signature_hash"])

        eval_payload = json.dumps({
            "command": "tombstone-hash",
            "file": "src/user.py",
            "symbol": "email",
            "category": "bug",
            "ast_kind": "MethodDef",
        })
        proc_eval = _run_cli(["eval", "--payload", eval_payload])
        self.assertEqual(proc_eval.returncode, 0, msg=proc_eval.stderr)
        out_eval = json.loads(proc_eval.stdout)
        self.assertEqual(out_eval["signature_hash"], out_method["signature_hash"])
        self.assertEqual(out_eval["ast_kind"], "MethodDef")


class TestMemoryTieringAndCompaction(unittest.TestCase):
    """Tripartite Memory Tiering v2, 256 KB Auto-Compaction, & <= 100 KB Invariant."""

    def test_50_turn_bloat_triggers_compaction_under_100kb_preserving_invariants(self):
        state, original_tombstones, original_patch_hashes = _build_50_turn_bloated_state()

        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / ".workflow_state.json"
            raw_text = json.dumps(state, indent=2)
            state_file.write_text(raw_text, encoding="utf-8")

            before_size = state_file.stat().st_size
            self.assertGreater(
                before_size,
                256 * 1024,
                msg=f"Test fixture must exceed 256 KB trigger threshold, got {before_size} bytes",
            )

            proc = _run_cli(["compact-state", "--state-file", str(state_file)])
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            summary = json.loads(proc.stdout)

            self.assertEqual(summary["status"], "COMPACTED")
            self.assertTrue(summary["compacted"])
            self.assertEqual(summary["state_version"], "2.0.0")
            self.assertEqual(summary["before_bytes"], before_size)
            self.assertLessEqual(summary["after_bytes"], 100 * 1024)
            self.assertTrue(summary["within_target_budget"])
            self.assertEqual(summary["preserved_tombstones"], len(original_tombstones))
            self.assertEqual(summary["preserved_resolved_findings"], 20)
            self.assertEqual(summary["preserved_exhausted_findings"], 1)
            self.assertEqual(summary["retained_patch_hashes"], 3)

            # Verify on-disk serialized file strictly <= 100 KB and clean atomic write (no temp files)
            disk_size = state_file.stat().st_size
            self.assertLessEqual(disk_size, 100 * 1024)
            self.assertEqual(disk_size, summary["after_bytes"])
            leftover_tmps = list(Path(tmp).glob(".state_tmp_*"))
            self.assertEqual(leftover_tmps, [])

            compacted = json.loads(state_file.read_text(encoding="utf-8"))
            self.assertEqual(compacted["state_version"], "2.0.0")
            self.assertEqual(compacted["iteration_index"], 50)
            self.assertEqual(compacted["active_git_head"], "deadbeef" * 5)
            self.assertEqual(compacted["iteration_start_head"], "cafebabe" * 5)
            self.assertEqual(compacted["integration_branch"], "workflow/candidate-fixes")
            self.assertNotIn("iteration_turns", compacted)

            # Semantic memory preserved, inline dump pruned
            sem = compacted["semantic_memory"]
            self.assertEqual(sem["ast_cache_manifest"], ".agent_harness/ast_cache/manifest.json")
            self.assertEqual(sem["global_symbol_count"], 1420)
            self.assertEqual(sem["indexed_languages"], ["go", "python", "typescript"])
            self.assertNotIn("inline_ast_dump", sem)

            # Episodic memory invariants
            epi = compacted["episodic_memory"]
            self.assertEqual(epi["cumulative_patch_hashes"], original_patch_hashes[-3:])
            self.assertEqual(len(epi["unverified_tombstones"]), len(original_tombstones))
            preserved_hashes = {t["signature_hash"] for t in epi["unverified_tombstones"]}
            expected_hashes = {t["signature_hash"] for t in original_tombstones}
            self.assertEqual(preserved_hashes, expected_hashes)
            for t in epi["unverified_tombstones"]:
                self.assertNotIn("verbose_trace", t)

            # Exhausted findings preserved, verbose stderr pruned
            self.assertEqual(len(epi["exhausted_implementation_findings"]), 1)
            exh = epi["exhausted_implementation_findings"][0]
            self.assertEqual(exh["finding_id"], "AUD-099")
            self.assertEqual(exh["ast_kind"], "MethodDef")
            self.assertNotIn("raw_stderr", exh)
            self.assertLessEqual(len(exh["reason"]), 256)

            # Resolved findings compacted (verbose diffs/test_output removed, commit_hash retained)
            self.assertEqual(len(epi["resolved_findings"]), 20)
            for rf in epi["resolved_findings"]:
                self.assertIn("finding_id", rf)
                self.assertIn("commit_hash", rf)
                self.assertNotIn("raw_diff", rf)
                self.assertNotIn("test_output", rf)

            # Regression test matrix checksum populated
            self.assertEqual(len(epi["regression_test_matrix_checksum"]), 64)

            # Pruned verbose logs converted to SHA-256 execution digests
            self.assertTrue(
                bool(epi.get("historical_execution_digests")) or bool(epi.get("archived_history_sha256"))
            )

            # Working state & convergence metrics preserved
            wrk = compacted["working_state"]
            self.assertEqual(wrk["active_phase"], "STAGE_6_INTEGRATION")
            self.assertEqual(wrk["active_domain"], "core")
            self.assertEqual(wrk["target_branch"], "main")
            self.assertNotIn("transient_debug_log", wrk)
            self.assertEqual(wrk["token_spend"]["prompt_tokens"], 125000)
            self.assertEqual(wrk["token_spend"]["completion_tokens"], 24500)
            self.assertEqual(wrk["token_spend"]["tokens_consumed"], 149500)
            self.assertEqual(wrk["token_spend"]["financial_spend_usd"], 1.85)
            self.assertEqual(wrk["convergence_metrics"]["delta_i"], 0)
            self.assertEqual(wrk["convergence_metrics"]["convergence_status"], "CONVERGING")
            self.assertFalse(wrk["convergence_metrics"]["oscillation_detected"])
            self.assertEqual(wrk["convergence_metrics"]["total_unverified_tombstones"], 5)

    def test_progressive_bounded_pruning_enforces_100kb_even_with_massive_resolved_and_matrix(self):
        tombstone = de.compute_tombstone_hash("src/a.py", "fn", "bug", ast_kind="FunctionDef")
        massive_state = {
            "state_version": "2.0.0",
            "iteration_index": 50,
            "active_git_head": "1" * 40,
            "iteration_start_head": "2" * 40,
            "semantic_memory": {"ast_cache_manifest": ".agent_harness/ast_cache/manifest.json", "global_symbol_count": 500, "indexed_languages": ["python"]},
            "episodic_memory": {
                "resolved_findings": [
                    {
                        "finding_id": f"AUD-{i:04d}",
                        "commit_hash": hashlib.sha1(f"c{i}".encode()).hexdigest(),
                        "resolved_files": [f"src/very/deep/nested/package/module_{i}/file_{j}.py" for j in range(5)],
                    }
                    for i in range(600)
                ],
                "unverified_tombstones": [tombstone],
                "exhausted_implementation_findings": [],
                "cumulative_patch_hashes": [hashlib.sha256(f"h{i}".encode()).hexdigest() for i in range(50)],
                "active_regression_test_matrix": [
                    {
                        "test_identifier": f"tests/suite_{i}/test_case_{i}.py::test_behavior_{i}",
                        "test_type": "EXISTING_P2P",
                        "command": f"pytest tests/suite_{i}/test_case_{i}.py -k test_behavior_{i}",
                    }
                    for i in range(400)
                ],
                "regression_test_matrix_checksum": "",
                "historical_execution_digests": [],
            },
            "working_state": {
                "active_phase": "STAGE_6_INTEGRATION",
                "active_domain": "global",
                "token_spend": {"prompt_tokens": 5000, "completion_tokens": 1000, "tokens_consumed": 6000, "financial_spend_usd": 0.1},
                "convergence_metrics": {"iterations_completed": 50, "delta_i": 1},
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / ".workflow_state.json"
            state_file.write_text(json.dumps(massive_state, indent=2), encoding="utf-8")
            self.assertGreater(state_file.stat().st_size, 256 * 1024)

            res = de.compact_workflow_state(str(state_file))
            self.assertEqual(res["status"], "COMPACTED")
            self.assertTrue(res["within_target_budget"])
            self.assertLessEqual(state_file.stat().st_size, 100 * 1024)

            compacted = json.loads(state_file.read_text(encoding="utf-8"))
            self.assertEqual(len(compacted["episodic_memory"]["unverified_tombstones"]), 1)
            self.assertEqual(
                compacted["episodic_memory"]["unverified_tombstones"][0]["signature_hash"],
                tombstone["signature_hash"],
            )
            self.assertEqual(len(compacted["episodic_memory"]["resolved_findings"]), 600)
            self.assertEqual(len(compacted["episodic_memory"]["regression_test_matrix_checksum"]), 64)
            self.assertEqual(compacted["working_state"]["convergence_metrics"]["delta_i"], 1)

    def test_below_threshold_noop_force_and_dry_run(self):
        small_v1 = {
            "iteration_completed": 1,
            "active_git_head": "a" * 40,
            "iteration_start_head": "b" * 40,
            "cumulative_resolved_findings": [{"finding_id": "AUD-001", "commit_hash": "c" * 40, "resolved_files": ["src/a.py"]}],
            "unverified_tombstones": [],
            "exhausted_implementation_findings": [],
            "active_regression_test_matrix": [],
            "cumulative_cost": {"tokens_consumed": 100, "financial_spend_usd": 0.01},
            "patch_history": ["1" * 64, "2" * 64, "3" * 64, "4" * 64],
        }
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / ".workflow_state.json"
            orig_content = json.dumps(small_v1, indent=2) + "\n"
            state_file.write_text(orig_content, encoding="utf-8")

            # Below 256 KB without --force -> SKIPPED, file untouched
            proc_skip = _run_cli(["compact-state", "--state-file", str(state_file)])
            self.assertEqual(proc_skip.returncode, 0, msg=proc_skip.stderr)
            out_skip = json.loads(proc_skip.stdout)
            self.assertEqual(out_skip["status"], "SKIPPED")
            self.assertFalse(out_skip["compacted"])
            self.assertEqual(state_file.read_text(encoding="utf-8"), orig_content)

            # --force --dry-run -> COMPACTED summary, file untouched
            proc_dry = _run_cli(["compact-state", "--state-file", str(state_file), "--force", "--dry-run"])
            self.assertEqual(proc_dry.returncode, 0, msg=proc_dry.stderr)
            out_dry = json.loads(proc_dry.stdout)
            self.assertEqual(out_dry["status"], "COMPACTED")
            self.assertTrue(out_dry["dry_run"])
            self.assertTrue(out_dry["migrated_from_v1"])
            self.assertEqual(state_file.read_text(encoding="utf-8"), orig_content)

            # --force -> migrates to v2.0.0 and trims patch history to last 3
            proc_force = _run_cli(["compact-state", "--state-file", str(state_file), "--force"])
            self.assertEqual(proc_force.returncode, 0, msg=proc_force.stderr)
            out_force = json.loads(proc_force.stdout)
            self.assertEqual(out_force["status"], "COMPACTED")
            self.assertTrue(out_force["migrated_from_v1"])
            self.assertEqual(out_force["retained_patch_hashes"], 3)

            migrated = json.loads(state_file.read_text(encoding="utf-8"))
            self.assertEqual(migrated["state_version"], "2.0.0")
            self.assertEqual(migrated["iteration_index"], 1)
            self.assertEqual(migrated["episodic_memory"]["cumulative_patch_hashes"], ["2" * 64, "3" * 64, "4" * 64])
            self.assertEqual(migrated["working_state"]["token_spend"]["tokens_consumed"], 100)

    def test_v1_to_v2_migration_fidelity_including_bom_and_schema_strip(self):
        tomb = de.compute_tombstone_hash("src/api.py", "parse", "bug")
        legacy_v1 = {
            "$schema": "http://json-schema.org/draft-07/schema#",
            "iteration_completed": 3,
            "active_git_head": "11111111" * 5,
            "iteration_start_head": "22222222" * 5,
            "target_branch": "main",
            "cumulative_resolved_findings": [
                {"finding_id": "AUD-001", "commit_hash": "abc1234", "resolved_files": ["./src/api.py"]},
                "AUD-002",
            ],
            "unverified_tombstones": [tomb],
            "exhausted_implementation_findings": [
                {
                    "finding_id": "AUD-007",
                    "file_path": "src/db.py",
                    "symbol_name": "connect",
                    "category": "bug",
                    "signature_hash": "9" * 64,
                    "reason": "FAILED_REVIEW",
                }
            ],
            "active_regression_test_matrix": [
                {"test_identifier": "test_api", "test_type": "EXISTING_P2P", "command": "pytest"}
            ],
            "cumulative_cost": {"tokens_consumed": 8500, "financial_spend_usd": 0.17},
            "patch_history": ["a" * 64, "b" * 64, "c" * 64, "d" * 64, "e" * 64],
        }
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / ".workflow_state.json"
            # Write with UTF-8 BOM to test BOM tolerance
            state_file.write_bytes(b"\xef\xbb\xbf" + json.dumps(legacy_v1, indent=2).encode("utf-8"))

            res = de.compact_workflow_state(str(state_file), force=True)
            self.assertEqual(res["status"], "COMPACTED")
            self.assertTrue(res["migrated_from_v1"])

            raw_after = state_file.read_bytes()
            self.assertFalse(raw_after.startswith(b"\xef\xbb\xbf"))
            v2 = json.loads(raw_after.decode("utf-8"))
            self.assertNotIn("$schema", v2)
            self.assertEqual(v2["state_version"], "2.0.0")
            self.assertEqual(v2["iteration_index"], 3)
            self.assertEqual(v2["active_git_head"], "11111111" * 5)
            self.assertEqual(v2["iteration_start_head"], "22222222" * 5)
            self.assertEqual(v2["working_state"]["target_branch"], "main")
            self.assertEqual(len(v2["episodic_memory"]["resolved_findings"]), 2)
            self.assertEqual(v2["episodic_memory"]["unverified_tombstones"][0]["signature_hash"], tomb["signature_hash"])
            self.assertEqual(len(v2["episodic_memory"]["exhausted_implementation_findings"]), 1)
            self.assertEqual(v2["episodic_memory"]["cumulative_patch_hashes"], ["c" * 64, "d" * 64, "e" * 64])
            self.assertEqual(len(v2["episodic_memory"]["regression_test_matrix_checksum"]), 64)
            self.assertEqual(v2["working_state"]["token_spend"]["tokens_consumed"], 8500)
            self.assertEqual(v2["working_state"]["token_spend"]["financial_spend_usd"], 0.17)

    def test_fail_closed_on_missing_corrupt_non_object_and_invalid_args(self):
        proc_missing = _run_cli(["compact-state", "--state-file", "nonexistent_workflow_state_999.json"])
        self.assertNotEqual(proc_missing.returncode, 0)
        self.assertEqual(json.loads(proc_missing.stdout)["status"], "ERROR")

        with tempfile.TemporaryDirectory() as tmp:
            corrupt = Path(tmp) / "corrupt.json"
            corrupt.write_text("{broken json", encoding="utf-8")
            proc_corrupt = _run_cli(["compact-state", "--state-file", str(corrupt)])
            self.assertNotEqual(proc_corrupt.returncode, 0)
            self.assertEqual(json.loads(proc_corrupt.stdout)["status"], "ERROR")
            self.assertEqual(corrupt.read_text(encoding="utf-8"), "{broken json")

            arr_file = Path(tmp) / "array.json"
            arr_file.write_text("[1, 2, 3]", encoding="utf-8")
            proc_arr = _run_cli(["compact-state", "--state-file", str(arr_file)])
            self.assertNotEqual(proc_arr.returncode, 0)
            self.assertEqual(json.loads(proc_arr.stdout)["status"], "ERROR")

            valid_file = Path(tmp) / "valid.json"
            valid_file.write_text("{}", encoding="utf-8")
            proc_bad_thresh = _run_cli(["compact-state", "--state-file", str(valid_file), "--threshold-bytes", "-1"])
            self.assertNotEqual(proc_bad_thresh.returncode, 0)
            proc_bad_target = _run_cli(["compact-state", "--state-file", str(valid_file), "--target-bytes", "0"])
            self.assertNotEqual(proc_bad_target.returncode, 0)

    def test_diff_hash_reads_v2_episodic_history_and_supports_auto_compact_flag(self):
        state, _, _ = _build_50_turn_bloated_state()
        sample_diff = "diff --git a/src/a.py b/src/a.py\n--- a/src/a.py\n+++ b/src/a.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n"
        diff_hash = de.detect_patch_oscillation(sample_diff, [])["current_hash"]
        # Inject diff_hash at N-2 position so 2-cycle oscillation is detected
        state["episodic_memory"]["cumulative_patch_hashes"].append(diff_hash)
        state["episodic_memory"]["cumulative_patch_hashes"].append("f" * 64)

        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / ".workflow_state.json"
            state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
            self.assertGreater(state_file.stat().st_size, 256 * 1024)

            proc = _run_cli([
                "diff-hash",
                "--diff-text", sample_diff,
                "--history-file", str(state_file),
                "--compact",
            ])
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            out = json.loads(proc.stdout)
            self.assertTrue(out["is_oscillating"])
            self.assertEqual(out["oscillation_type"], "2_CYCLE_OSCILLATION")
            self.assertIn("compaction", out)
            self.assertTrue(out["compaction"]["compacted"])
            self.assertLessEqual(state_file.stat().st_size, 100 * 1024)

            # Invalid non-list episodic_memory.cumulative_patch_hashes fails closed
            bad_v2 = Path(tmp) / "bad_v2.json"
            bad_v2.write_text(json.dumps({"episodic_memory": {"cumulative_patch_hashes": "not-a-list"}}), encoding="utf-8")
            proc_bad = _run_cli(["diff-hash", "--diff-text", "+x = 1", "--history-file", str(bad_v2)])
            self.assertNotEqual(proc_bad.returncode, 0)

    def test_eval_compact_state_action(self):
        state, _, _ = _build_50_turn_bloated_state()
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / ".workflow_state.json"
            state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
            payload = json.dumps({"command": "compact-state", "state_file": str(state_file)})
            proc = _run_cli(["eval", "--payload", payload])
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["status"], "COMPACTED")
            self.assertLessEqual(out["after_bytes"], 100 * 1024)

    def test_450_tombstones_step2e_under_100kb_and_extreme_over_budget_warning(self):
        # 450 tombstones + exhausted entries + extra convergence_metrics should compact <= 100 KB via Step 2e/2g
        tombstones = []
        for i in range(450):
            t = de.compute_tombstone_hash(f"src/mod_{i % 10}/file_{i}.py", f"sym_{i}", "bug", ast_kind="FunctionDef")
            t["suppressed_in_iteration"] = (i % 5) + 1
            t["verbose_trace"] = f"trace_{i}_" + ("X" * 120)
            tombstones.append(t)

        state_450 = {
            "state_version": "2.0.0",
            "iteration_index": 5,
            "active_git_head": "a" * 40,
            "iteration_start_head": "b" * 40,
            "semantic_memory": {"ast_cache_manifest": ".agent_harness/ast_cache/manifest.json", "global_symbol_count": 2000, "indexed_languages": ["python"]},
            "episodic_memory": {
                "resolved_findings": [{"finding_id": f"AUD-{i:03d}", "commit_hash": hashlib.sha1(f"r{i}".encode()).hexdigest()} for i in range(15)],
                "unverified_tombstones": tombstones,
                "exhausted_implementation_findings": [
                    {
                        "finding_id": "AUD-900",
                        "outcome": "FAILED_REVIEW",
                        "attempts": 2,
                        "reason": "Long failure explanation " * 30,
                        "extra_log": "noise" * 100,
                    }
                ],
                "cumulative_patch_hashes": [hashlib.sha256(f"p{i}".encode()).hexdigest() for i in range(10)],
                "active_regression_test_matrix": [],
                "regression_test_matrix_checksum": "",
                "historical_execution_digests": [],
            },
            "working_state": {
                "active_phase": "STAGE_6_INTEGRATION",
                "active_domain": "global",
                "token_spend": {"prompt_tokens": 1000, "completion_tokens": 500, "tokens_consumed": 1500, "financial_spend_usd": 0.05},
                "convergence_metrics": {
                    "iterations_completed": 5,
                    "delta_i": 0,
                    "oscillation_detected": False,
                    **{f"extra_debug_metric_{j}": f"val_{j}_" + ("Z" * 100) for j in range(120)},
                },
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / ".workflow_state.json"
            state_file.write_text(json.dumps(state_450, indent=2), encoding="utf-8")
            self.assertGreater(state_file.stat().st_size, 256 * 1024)

            proc = _run_cli(["compact-state", "--state-file", str(state_file)])
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            summary = json.loads(proc.stdout)
            self.assertEqual(summary["status"], "COMPACTED")
            self.assertTrue(summary["within_target_budget"])
            self.assertEqual(summary["preserved_tombstones"], 450)
            self.assertLessEqual(state_file.stat().st_size, 100 * 1024)

            compacted = json.loads(state_file.read_text(encoding="utf-8"))
            for t in compacted["episodic_memory"]["unverified_tombstones"]:
                self.assertNotIn("canonical_key", t)
                self.assertNotIn("evidence_sha256", t)
                self.assertIn("signature_hash", t)
            exh = compacted["episodic_memory"]["exhausted_implementation_findings"][0]
            self.assertEqual(exh["finding_id"], "AUD-900")
            self.assertEqual(exh["outcome"], "FAILED_REVIEW")
            self.assertEqual(exh["attempts"], 2)
            self.assertNotIn("reason", exh)
            self.assertNotIn("evidence_sha256", exh)
            conv = compacted["working_state"]["convergence_metrics"]
            self.assertEqual(conv["delta_i"], 0)
            self.assertNotIn("extra_debug_metric_0", conv)
            self.assertTrue(compacted["episodic_memory"].get("archived_history_sha256"))

        # Extreme active tombstone count (900 tombstones -> > 100 KB unavoidable) emits COMPACTED_OVER_BUDGET + stderr warning
        extreme_tombstones = [
            {
                **de.compute_tombstone_hash(f"src/pkg_{i % 20}/module_{i}.py", f"very_long_symbol_name_{i}", "bug", ast_kind="MethodDef"),
                "suppressed_in_iteration": 1,
            }
            for i in range(900)
        ]
        extreme_state = {
            "state_version": "2.0.0",
            "iteration_index": 2,
            "active_git_head": "c" * 40,
            "iteration_start_head": "d" * 40,
            "semantic_memory": {"ast_cache_manifest": ".agent_harness/ast_cache/manifest.json", "global_symbol_count": 100, "indexed_languages": ["python"]},
            "episodic_memory": {
                "resolved_findings": [],
                "unverified_tombstones": extreme_tombstones,
                "exhausted_implementation_findings": [],
                "cumulative_patch_hashes": [],
                "active_regression_test_matrix": [],
                "regression_test_matrix_checksum": "",
                "historical_execution_digests": [],
            },
            "working_state": {
                "active_phase": "STAGE_2_VERIFICATION",
                "active_domain": "global",
                "token_spend": {"prompt_tokens": 10, "completion_tokens": 5, "tokens_consumed": 15, "financial_spend_usd": 0.0},
                "convergence_metrics": {"iterations_completed": 2, "oscillation_detected": False},
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / ".workflow_state.json"
            state_file.write_text(json.dumps(extreme_state, indent=2), encoding="utf-8")
            proc = _run_cli(["compact-state", "--state-file", str(state_file)])
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["status"], "COMPACTED_OVER_BUDGET")
            self.assertFalse(out["within_target_budget"])
            self.assertGreater(out["after_bytes"], 100 * 1024)
            self.assertEqual(out["preserved_tombstones"], 900)
            self.assertIn("Warning:", proc.stderr)
            self.assertIn("exceeding target budget", proc.stderr)

    def test_step2f_rolls_older_resolved_findings_preserving_total_resolved(self):
        resolved_5000 = [
            {
                "finding_id": f"AUD-{i:05d}",
                "commit_hash": hashlib.sha1(f"commit-{i}".encode("utf-8")).hexdigest(),
            }
            for i in range(5000)
        ]
        state = {
            "state_version": "2.0.0",
            "iteration_index": 12,
            "active_git_head": "1" * 40,
            "iteration_start_head": "2" * 40,
            "semantic_memory": {"ast_cache_manifest": ".agent_harness/ast_cache/manifest.json", "global_symbol_count": 500, "indexed_languages": ["python"]},
            "episodic_memory": {
                "resolved_findings": resolved_5000,
                "unverified_tombstones": [],
                "exhausted_implementation_findings": [],
                "cumulative_patch_hashes": [],
                "active_regression_test_matrix": [],
                "regression_test_matrix_checksum": "",
                "historical_execution_digests": [],
            },
            "working_state": {
                "active_phase": "STAGE_6_INTEGRATION",
                "active_domain": "global",
                "token_spend": {"prompt_tokens": 100, "completion_tokens": 50, "tokens_consumed": 150, "financial_spend_usd": 0.01},
                "convergence_metrics": {"iterations_completed": 12, "oscillation_detected": False},
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / ".workflow_state.json"
            state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
            self.assertGreater(state_file.stat().st_size, 256 * 1024)

            res = de.compact_workflow_state(str(state_file))
            self.assertEqual(res["status"], "COMPACTED")
            self.assertTrue(res["within_target_budget"])
            self.assertLessEqual(state_file.stat().st_size, 100 * 1024)

            compacted = json.loads(state_file.read_text(encoding="utf-8"))
            epi = compacted["episodic_memory"]
            archived_cnt = epi.get("archived_resolved_count", 0)
            self.assertGreater(archived_cnt, 0)
            self.assertEqual(len(epi.get("archived_resolved_sha256", "")), 64)
            self.assertGreater(len(epi["resolved_findings"]), 0)
            self.assertTrue(epi["resolved_findings"][-1].startswith("AUD-04999@"))
            self.assertEqual(
                len(epi["resolved_findings"]) + archived_cnt,
                5000,
            )
            self.assertEqual(
                compacted["working_state"]["convergence_metrics"]["total_resolved"],
                5000,
            )

    def test_multibyte_utf8_byte_truncation(self):
        # Direct helper verification across 2-byte, 3-byte, and 4-byte UTF-8 sequences
        for sample in ("é" * 200, "中" * 150, "😀" * 100, "a😀é中" * 80):
            truncated = de._truncate_utf8_bytes(sample, 256)
            encoded = truncated.encode("utf-8")
            self.assertLessEqual(len(encoded), 256)
            self.assertEqual(encoded.decode("utf-8"), truncated)

        state = {
            "state_version": "2.0.0",
            "iteration_index": 2,
            "active_git_head": "a" * 40,
            "iteration_start_head": "b" * 40,
            "semantic_memory": {"ast_cache_manifest": ".agent_harness/ast_cache/manifest.json", "global_symbol_count": 10, "indexed_languages": ["python"]},
            "episodic_memory": {
                "resolved_findings": [],
                "unverified_tombstones": [],
                "exhausted_implementation_findings": [
                    {
                        "finding_id": "AUD-UTF8",
                        "file_path": "src/a.py",
                        "symbol_name": "fn",
                        "category": "bug",
                        "signature_hash": "1" * 64,
                        "reason": "🔥" * 100,  # 100 chars, 400 UTF-8 bytes
                    }
                ],
                "cumulative_patch_hashes": [],
                "active_regression_test_matrix": [],
                "regression_test_matrix_checksum": "",
                "historical_execution_digests": [],
            },
            "working_state": {
                "active_phase": "STAGE_6_INTEGRATION",
                "active_domain": "global",
                "token_spend": {"prompt_tokens": 0, "completion_tokens": 0, "tokens_consumed": 0, "financial_spend_usd": 0.0},
                "convergence_metrics": {
                    "iterations_completed": 2,
                    "oscillation_detected": False,
                    "status_note": "😀" * 100,  # 100 chars, 400 UTF-8 bytes
                },
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / ".workflow_state.json"
            state_file.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
            res = de.compact_workflow_state(str(state_file), force=True)
            self.assertEqual(res["status"], "COMPACTED")
            compacted = json.loads(state_file.read_text(encoding="utf-8"))

            exh = compacted["episodic_memory"]["exhausted_implementation_findings"][0]
            self.assertLessEqual(len(exh["reason"].encode("utf-8")), 256)
            self.assertTrue(exh["reason"].endswith("..."))
            self.assertEqual(exh["evidence_sha256"], hashlib.sha256(("🔥" * 100).encode("utf-8")).hexdigest())

            note = compacted["working_state"]["convergence_metrics"]["status_note"]
            self.assertLessEqual(len(note.encode("utf-8")), 256)
            self.assertTrue(note.endswith("..."))

    def test_recompaction_preserves_metadata_and_rejects_bool_counts(self):
        # First compaction collapses 400 matrix entries to checksum + regression_test_matrix_count
        state = {
            "state_version": "2.0.0",
            "iteration_index": 3,
            "active_git_head": "1" * 40,
            "iteration_start_head": "2" * 40,
            "semantic_memory": {"ast_cache_manifest": ".agent_harness/ast_cache/manifest.json", "global_symbol_count": 100, "indexed_languages": ["python"]},
            "episodic_memory": {
                "resolved_findings": [
                    {"finding_id": f"AUD-{i:04d}", "commit_hash": hashlib.sha1(f"x{i}".encode()).hexdigest()}
                    for i in range(4500)
                ],
                "unverified_tombstones": [],
                "exhausted_implementation_findings": [],
                "cumulative_patch_hashes": [],
                "active_regression_test_matrix": [
                    {
                        "test_identifier": f"tests/test_{i}.py::test_fn_{i}",
                        "test_type": "EXISTING_P2P",
                        "command": f"pytest tests/test_{i}.py",
                    }
                    for i in range(400)
                ],
                "regression_test_matrix_checksum": "",
                "historical_execution_digests": [],
            },
            "working_state": {
                "active_phase": "STAGE_6_INTEGRATION",
                "active_domain": "global",
                "token_spend": {"prompt_tokens": 0, "completion_tokens": 0, "tokens_consumed": 0, "financial_spend_usd": 0.0},
                "convergence_metrics": {"iterations_completed": 3, "oscillation_detected": False},
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / ".workflow_state.json"
            state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")

            res1 = de.compact_workflow_state(str(state_file))
            self.assertEqual(res1["status"], "COMPACTED")
            c1 = json.loads(state_file.read_text(encoding="utf-8"))
            self.assertEqual(c1["episodic_memory"]["regression_test_matrix_count"], 400)
            self.assertEqual(c1["episodic_memory"]["active_regression_test_matrix"], [])
            archived_sha1 = c1["episodic_memory"].get("archived_resolved_sha256")
            archived_cnt1 = c1["episodic_memory"].get("archived_resolved_count", 0)
            self.assertGreater(archived_cnt1, 0)
            self.assertTrue(archived_sha1)

            # Inject bool archived_entries_count and append a new resolved finding, then re-compact
            c1["episodic_memory"]["archived_entries_count"] = True
            c1["episodic_memory"]["resolved_findings"].append("AUD-9999@abcdef123456")
            state_file.write_text(json.dumps(c1, indent=2), encoding="utf-8")

            res2 = de.compact_workflow_state(str(state_file), force=True)
            self.assertEqual(res2["status"], "COMPACTED")
            c2 = json.loads(state_file.read_text(encoding="utf-8"))
            self.assertEqual(c2["episodic_memory"]["regression_test_matrix_count"], 400)
            self.assertGreaterEqual(c2["episodic_memory"]["archived_resolved_count"], archived_cnt1)
            self.assertEqual(c2["working_state"]["convergence_metrics"]["total_resolved"], 4501)
            self.assertNotIn("archived_entries_count", c2["episodic_memory"])

            # When active_regression_test_matrix is non-empty and fits within budget,
            # stale regression_test_matrix_count is omitted
            c2["episodic_memory"]["resolved_findings"] = c2["episodic_memory"]["resolved_findings"][-10:]
            c2["episodic_memory"]["active_regression_test_matrix"] = [
                {"test_identifier": "tests/test_new.py", "test_type": "EXISTING_P2P", "command": "pytest"}
            ]
            state_file.write_text(json.dumps(c2, indent=2), encoding="utf-8")
            res3 = de.compact_workflow_state(str(state_file), force=True)
            self.assertEqual(res3["status"], "COMPACTED")
            c3 = json.loads(state_file.read_text(encoding="utf-8"))
            self.assertNotIn("regression_test_matrix_count", c3["episodic_memory"])

    def test_tombstone_delimiter_non_collision_and_ast_kind_type_rejection(self):
        # Rust/C++ :: symbol must never collide between 3-tuple and 4-tuple
        t_3tuple_with_cat_colons = de.compute_tombstone_hash(
            "src/lib.rs", "auth::verify", "bug::methoddef", ast_kind=None
        )
        t_4tuple_rust = de.compute_tombstone_hash(
            "src/lib.rs", "auth::verify", "bug", ast_kind="MethodDef"
        )
        self.assertNotEqual(t_3tuple_with_cat_colons["signature_hash"], t_4tuple_rust["signature_hash"])
        self.assertEqual(t_4tuple_rust["canonical_key"], "src/lib.rs::auth::verify::bug#ast_kind=methoddef")

        # 3-tuple where symbol="auth" and category="verify::bug" vs 4-tuple symbol="auth", category="verify", ast_kind="bug"
        t_3tuple_split = de.compute_tombstone_hash("src/lib.rs", "auth", "verify::bug", ast_kind=None)
        t_4tuple_split = de.compute_tombstone_hash("src/lib.rs", "auth", "verify", ast_kind="bug")
        self.assertNotEqual(t_3tuple_split["signature_hash"], t_4tuple_split["signature_hash"])

        with self.assertRaises(TypeError):
            de.compute_tombstone_hash("src/lib.rs", "auth::verify", "bug", ast_kind=False)

        payload = json.dumps({
            "command": "tombstone-hash",
            "file": "src/lib.rs",
            "symbol": "auth::verify",
            "category": "bug",
            "ast_kind": False,
        })
        proc = _run_cli(["eval", "--payload", payload])
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(json.loads(proc.stdout)["status"], "ERROR")

    def test_corrupt_v2_containers_nan_infinity_and_blank_tombstone_recomputation(self):
        # Malformed v2 containers and episodic list fields fail closed in both compact-state and diff-hash
        bad_payloads = [
            {"semantic_memory": "not-a-dict"},
            {"episodic_memory": ["not-a-dict"]},
            {"working_state": 42},
            {"episodic_memory": {"unverified_tombstones": "not-a-list"}},
            {"episodic_memory": {"resolved_findings": {"a": 1}}},
            {"episodic_memory": {"exhausted_implementation_findings": "bad"}},
            {"episodic_memory": {"cumulative_patch_hashes": "bad"}},
            {"episodic_memory": {"active_regression_test_matrix": 99}},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for idx, bad in enumerate(bad_payloads):
                f_path = Path(tmp) / f"bad_{idx}.json"
                f_path.write_text(json.dumps(bad), encoding="utf-8")

                res = de.compact_workflow_state(str(f_path))
                self.assertEqual(res["status"], "ERROR", msg=f"Expected ERROR for {bad}")

                proc_c = _run_cli(["compact-state", "--state-file", str(f_path)])
                self.assertEqual(proc_c.returncode, 1, msg=proc_c.stdout)
                self.assertEqual(json.loads(proc_c.stdout)["status"], "ERROR")

                proc_d = _run_cli(["diff-hash", "--diff-text", "+x = 1", "--history-file", str(f_path)])
                self.assertEqual(proc_d.returncode, 1, msg=proc_d.stdout)
                self.assertEqual(json.loads(proc_d.stdout)["status"], "ERROR")

                with self.assertRaises(ValueError):
                    de.migrate_workflow_state_v1_to_v2(bad)

            # NaN and Infinity rejection
            self.assertEqual(de._safe_float(float("nan"), 0.0), 0.0)
            self.assertEqual(de._safe_float(float("inf"), 1.5), 1.5)
            with self.assertRaises(ValueError):
                de._serialize_json_bytes({"val": float("nan")})
            with self.assertRaises(ValueError):
                de._sha256_canonical_json({"val": float("inf")})

            for bad_const in ("NaN", "Infinity", "-Infinity"):
                nan_file = Path(tmp) / f"bad_{bad_const}.json"
                nan_file.write_text(
                    '{"state_version":"2.0.0","working_state":{"convergence_metrics":{"delta_i":' + bad_const + "}}}",
                    encoding="utf-8",
                )
                proc_nan = _run_cli(["compact-state", "--state-file", str(nan_file), "--force"])
                self.assertEqual(proc_nan.returncode, 1)
                self.assertEqual(json.loads(proc_nan.stdout)["status"], "ERROR")

            # Blank signature_hash & whitespace ast_kind recomputation
            blank_tomb_state = {
                "state_version": "2.0.0",
                "iteration_index": 1,
                "active_git_head": "a" * 40,
                "iteration_start_head": "b" * 40,
                "semantic_memory": {"ast_cache_manifest": ".agent_harness/ast_cache/manifest.json", "global_symbol_count": 1, "indexed_languages": ["python"]},
                "episodic_memory": {
                    "resolved_findings": [],
                    "unverified_tombstones": [
                        {
                            "file_path": "src/a.py",
                            "symbol_name": "fn_blank_kind",
                            "category": "bug",
                            "signature_hash": "   ",
                            "ast_kind": "   ",
                            "canonical_key": "   ",
                        },
                        {
                            "file_path": "src/a.py",
                            "symbol_name": "fn_trimmed_kind",
                            "category": "bug",
                            "signature_hash": "",
                            "ast_kind": "  MethodDef  ",
                        },
                    ],
                    "exhausted_implementation_findings": [],
                    "cumulative_patch_hashes": [],
                    "active_regression_test_matrix": [],
                    "regression_test_matrix_checksum": "",
                    "historical_execution_digests": [],
                },
                "working_state": {
                    "active_phase": "STAGE_2_VERIFICATION",
                    "active_domain": "global",
                    "token_spend": {"prompt_tokens": 0, "completion_tokens": 0, "tokens_consumed": 0, "financial_spend_usd": 0.0},
                    "convergence_metrics": {"iterations_completed": 1, "oscillation_detected": False},
                },
            }
            tomb_file = Path(tmp) / "blank_tomb.json"
            tomb_file.write_text(json.dumps(blank_tomb_state), encoding="utf-8")
            res_tomb = de.compact_workflow_state(str(tomb_file), force=True)
            self.assertEqual(res_tomb["status"], "COMPACTED")
            compacted = json.loads(tomb_file.read_text(encoding="utf-8"))
            tombs = compacted["episodic_memory"]["unverified_tombstones"]
            self.assertEqual(len(tombs), 2)

            expected_3 = de.compute_tombstone_hash("src/a.py", "fn_blank_kind", "bug")
            self.assertEqual(tombs[0]["signature_hash"], expected_3["signature_hash"])
            self.assertEqual(tombs[0]["canonical_key"], expected_3["canonical_key"])
            self.assertNotIn("ast_kind", tombs[0])

            expected_4 = de.compute_tombstone_hash("src/a.py", "fn_trimmed_kind", "bug", ast_kind="MethodDef")
            self.assertEqual(tombs[1]["signature_hash"], expected_4["signature_hash"])
            self.assertEqual(tombs[1]["ast_kind"], "MethodDef")

    def test_diff_hash_compact_skips_non_workflow_state_file(self):
        non_state = {
            "patch_history": ["a" * 64, "b" * 64],
            "notes": "X" * (270 * 1024),
        }
        with tempfile.TemporaryDirectory() as tmp:
            hist_file = Path(tmp) / "plain_history.json"
            orig_text = json.dumps(non_state)
            hist_file.write_text(orig_text, encoding="utf-8")
            self.assertGreater(hist_file.stat().st_size, 256 * 1024)

            proc = _run_cli([
                "diff-hash",
                "--diff-text", "+x = 1",
                "--history-file", str(hist_file),
                "--compact",
            ])
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out.get("compaction_skipped_reason"), "non_workflow_state_file")
            self.assertNotIn("compaction", out)
            self.assertEqual(hist_file.read_text(encoding="utf-8"), orig_text)

    def test_eval_compact_state_rejects_string_booleans(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / ".workflow_state.json"
            orig = '{"iteration_completed": 1}'
            state_file.write_text(orig, encoding="utf-8")

            for bad_field in ("force", "dry_run"):
                payload = json.dumps({
                    "command": "compact-state",
                    "state_file": str(state_file),
                    bad_field: "false",
                })
                proc = _run_cli(["eval", "--payload", payload])
                self.assertEqual(proc.returncode, 1, msg=proc.stdout)
                self.assertEqual(json.loads(proc.stdout)["status"], "ERROR")
                self.assertEqual(state_file.read_text(encoding="utf-8"), orig)

    def test_resolved_dedup_before_at_and_patch_hash_accumulation(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / ".workflow_state.json"
            h = [hashlib.sha256(f"h{i}".encode()).hexdigest() for i in range(1, 8)]
            state = {
                "state_version": "2.0.0",
                "iteration_index": 2,
                "active_git_head": "a" * 40,
                "iteration_start_head": "b" * 40,
                "semantic_memory": {"ast_cache_manifest": ".agent_harness/ast_cache/manifest.json", "global_symbol_count": 5, "indexed_languages": ["python"]},
                "episodic_memory": {
                    "resolved_findings": [
                        "AUD-001@abcdef123456",
                        "AUD-001",
                        {"finding_id": "AUD-001", "commit_hash": "abcdef1234567890", "resolved_files": ["src/a.py"]},
                        "AUD-002@111111111111",
                        "AUD-002@222222222222",
                    ],
                    "unverified_tombstones": [],
                    "exhausted_implementation_findings": [],
                    "cumulative_patch_hashes": h[:5],
                    "active_regression_test_matrix": [],
                    "regression_test_matrix_checksum": "",
                    "historical_execution_digests": [],
                },
                "working_state": {
                    "active_phase": "STAGE_6_INTEGRATION",
                    "active_domain": "global",
                    "token_spend": {"prompt_tokens": 0, "completion_tokens": 0, "tokens_consumed": 0, "financial_spend_usd": 0.0},
                    "convergence_metrics": {"iterations_completed": 2, "oscillation_detected": False},
                },
            }
            state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")

            res1 = de.compact_workflow_state(str(state_file), force=True)
            self.assertEqual(res1["status"], "COMPACTED")
            c1 = json.loads(state_file.read_text(encoding="utf-8"))
            self.assertEqual(len(c1["episodic_memory"]["resolved_findings"]), 2)
            self.assertIsInstance(c1["episodic_memory"]["resolved_findings"][0], dict)
            self.assertEqual(c1["working_state"]["convergence_metrics"]["total_resolved"], 2)
            self.assertEqual(c1["episodic_memory"]["cumulative_patch_hashes"], h[2:5])
            self.assertEqual(c1["episodic_memory"]["archived_patch_hashes_pruned"], 2)
            self.assertEqual(c1["working_state"]["convergence_metrics"]["total_patch_hashes_seen"], 5)

            # Append 2 new patch hashes (total 5 in list -> 2 pruned -> cumulative 4 pruned + 3 retained = 7)
            c1["episodic_memory"]["cumulative_patch_hashes"].extend(h[5:7])
            state_file.write_text(json.dumps(c1, indent=2), encoding="utf-8")
            res2 = de.compact_workflow_state(str(state_file), force=True)
            self.assertEqual(res2["status"], "COMPACTED")
            c2 = json.loads(state_file.read_text(encoding="utf-8"))
            self.assertEqual(c2["episodic_memory"]["cumulative_patch_hashes"], h[4:7])
            self.assertEqual(c2["episodic_memory"]["archived_patch_hashes_pruned"], 4)
            self.assertEqual(c2["working_state"]["convergence_metrics"]["total_patch_hashes_seen"], 7)

            # Idempotent re-compaction with no new hashes keeps total_patch_hashes_seen == 7
            res3 = de.compact_workflow_state(str(state_file), force=True)
            self.assertEqual(res3["status"], "COMPACTED")
            c3 = json.loads(state_file.read_text(encoding="utf-8"))
            self.assertEqual(c3["working_state"]["convergence_metrics"]["total_patch_hashes_seen"], 7)


if __name__ == "__main__":
    unittest.main()
