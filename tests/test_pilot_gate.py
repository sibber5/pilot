import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PILOT_GATE = REPO_ROOT / "skills" / "audit-and-fix" / "scripts" / "pilot_gate.py"
SCRIPTS_DIR = REPO_ROOT / "skills" / "audit-and-fix" / "scripts"
GUARD = REPO_ROOT / "scripts" / "guard_tool.py"


def run_gate(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(PILOT_GATE), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


class TestPilotGate(unittest.TestCase):
    def test_pool_sizing_and_budget_clamps(self) -> None:
        full = json.loads(
            run_gate(
                "auditor-pool",
                "--files", "60",
                "--domains", "3",
                "--max-auditors", "4",
                "--remaining-budget-ratio", "0.8",
            ).stdout
        )
        self.assertEqual(full["n_auditors"], 3)
        self.assertEqual(full["effective_cap"], 4)
        self.assertEqual(full["strategy"], "DOMAIN_PARTITIONING")

        mid = json.loads(
            run_gate(
                "auditor-pool",
                "--files", "100",
                "--domains", "4",
                "--max-auditors", "4",
                "--remaining-budget-ratio", "0.35",
            ).stdout
        )
        self.assertEqual(mid["effective_cap"], 2)
        self.assertEqual(mid["n_auditors"], 2)

        low = json.loads(
            run_gate(
                "verifier-pool",
                "--candidates", "5",
                "--max-verifiers", "4",
                "--remaining-budget-ratio", "0.10",
            ).stdout
        )
        self.assertEqual(low["effective_cap"], 1)
        self.assertEqual(low["n_verifiers"], 1)

        lenses = json.loads(run_gate("auditor-pool", "--files", "20", "--domains", "1").stdout)
        self.assertEqual(lenses["strategy"], "ORTHOGONAL_LENSES")
        self.assertGreaterEqual(lenses["n_auditors"], 2)
        self.assertEqual(len(lenses["lenses"]), lenses["n_auditors"])

    def test_partition_units_valid_and_oversized(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            units_file = Path(tmp) / "units.json"
            units_file.write_text(
                json.dumps(
                    [
                        {"unit_id": "U1", "target_files": ["a.py"], "target_symbols": ["foo"]},
                        {"unit_id": "U2", "target_files": ["b.py"], "target_symbols": ["bar"]},
                        {"unit_id": "U3", "target_files": ["a.py"], "target_symbols": ["baz"]},
                    ]
                ),
                encoding="utf-8",
            )
            proc = run_gate("partition-units", "--units-file", str(units_file))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            out = json.loads(proc.stdout)
            stages = out["stages"]
            scheduled = [uid for stage in stages for uid in stage]
            self.assertEqual(len(stages), 2)
            self.assertEqual(len(scheduled), 3)
            self.assertEqual(set(scheduled), {"U1", "U2", "U3"})
            self.assertFalse(any({"U1", "U3"}.issubset(stage) for stage in stages))

            units_file.write_text(
                json.dumps([{"unit_id": "BIG", "target_files": ["a", "b", "c", "d"], "target_symbols": ["x"]}]),
                encoding="utf-8",
            )
            bad = run_gate("partition-units", "--units-file", str(units_file))
            self.assertEqual(bad.returncode, 1)

            # Tier 2 explicit override accepts >3 files when authorized
            override = run_gate("partition-units", "--units-file", str(units_file), "--max-files", "4")
            self.assertEqual(override.returncode, 0, override.stdout)

            # Invalid unit_id or escaping target_files rejected
            units_file.write_text(
                json.dumps([{"unit_id": "../evil;rm", "target_files": ["a.py"], "target_symbols": ["x"]}]),
                encoding="utf-8",
            )
            self.assertEqual(run_gate("partition-units", "--units-file", str(units_file)).returncode, 1)
            units_file.write_text(
                json.dumps([{"unit_id": "U1", "target_files": ["../escape.py"], "target_symbols": ["x"]}]),
                encoding="utf-8",
            )
            self.assertEqual(run_gate("partition-units", "--units-file", str(units_file)).returncode, 1)

    def test_check_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "cand.diff"
            d.write_text(
                "diff --git a/src/app.py b/src/app.py\n"
                "--- a/src/app.py\n+++ b/src/app.py\n@@ -1 +1 @@\n-x=1\n+x=2\n",
                encoding="utf-8",
            )
            ok = run_gate("check-boundary", "--diff-file", str(d), "--allowed-files", "src/app.py")
            self.assertEqual(ok.returncode, 0, ok.stdout)

            # Harness scripts rejected by default, allowed only with --allow-harness-files
            d.write_text(
                "diff --git a/.agent_harness/reproduce_1.py b/.agent_harness/reproduce_1.py\n"
                "--- /dev/null\n+++ b/.agent_harness/reproduce_1.py\n@@ -0,0 +1 @@\n+assert True\n",
                encoding="utf-8",
            )
            self.assertEqual(run_gate("check-boundary", "--diff-file", str(d)).returncode, 1)
            self.assertEqual(
                run_gate("check-boundary", "--diff-file", str(d), "--allow-harness-files").returncode,
                0,
            )

            # Harness policy files always rejected even with --allow-harness-files
            for policy_path in (".agent_harness/allowed_files.json", ".agent_harness/units/u1/allowed_files.json"):
                d.write_text(
                    f"diff --git a/{policy_path} b/{policy_path}\n"
                    f"--- /dev/null\n+++ b/{policy_path}\n@@ -0,0 +1 @@\n+[]\n",
                    encoding="utf-8",
                )
                res = run_gate("check-boundary", "--diff-file", str(d), "--allow-harness-files")
                self.assertEqual(res.returncode, 1)
                self.assertEqual(json.loads(res.stdout)["violations"][0]["rule"], "HARNESS_POLICY_PROTECTED")

            # Test tampering rejected
            d.write_text(
                "diff --git a/tests/test_app.py b/tests/test_app.py\n"
                "--- a/tests/test_app.py\n+++ b/tests/test_app.py\n@@ -1 +1 @@\n-assert 1\n+assert 2\n",
                encoding="utf-8",
            )
            bad_test = run_gate("check-boundary", "--diff-file", str(d), "--allowed-files", "tests/test_app.py")
            self.assertEqual(bad_test.returncode, 1)

            # Build file rejected without --allow-build-files, allowed with both flags
            d.write_text(
                "diff --git a/pyproject.toml b/pyproject.toml\n"
                "--- a/pyproject.toml\n+++ b/pyproject.toml\n@@ -1 +1 @@\n-a=1\n+a=2\n",
                encoding="utf-8",
            )
            self.assertEqual(
                run_gate("check-boundary", "--diff-file", str(d), "--allowed-files", "pyproject.toml").returncode,
                1,
            )
            self.assertEqual(
                run_gate(
                    "check-boundary",
                    "--diff-file",
                    str(d),
                    "--allowed-files",
                    "pyproject.toml",
                    "--allow-build-files",
                ).returncode,
                0,
            )

            # Path traversal rejected
            d.write_text("diff --git a/../escape.py b/../escape.py\n--- a/../escape.py\n+++ b/../escape.py\n", encoding="utf-8")
            self.assertEqual(run_gate("check-boundary", "--diff-file", str(d)).returncode, 1)

    def test_check_suppressions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "s.diff"
            d.write_text(
                "+++ b/src/x.py\n+x = 1  # noqa: E501\n-y = 2  # type: ignore\n+z = 3\n",
                encoding="utf-8",
            )
            bad = run_gate("check-suppressions", "--diff-file", str(d))
            self.assertEqual(bad.returncode, 1)
            data = json.loads(bad.stdout)
            self.assertEqual(len(data["findings"]), 1)
            self.assertEqual(data["findings"][0]["file"], "src/x.py")
            self.assertIn("noqa", data["findings"][0]["line"])
            self.assertNotIn("type: ignore", data["findings"][0]["line"])

            d.write_text("+++ b/src/x.py\n+z = 3\n", encoding="utf-8")
            self.assertEqual(run_gate("check-suppressions", "--diff-file", str(d)).returncode, 0)

            # Non-code documentation files mentioning suppression tokens must not false-positive
            d.write_text(
                "+++ b/README.md\n+Avoid `# noqa` and `eslint-disable` comments.\n"
                "+++ b/docs/notes.txt\n+# type: ignore example\n",
                encoding="utf-8",
            )
            self.assertEqual(run_gate("check-suppressions", "--diff-file", str(d)).returncode, 0)

    def test_test_integrity_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            tdir = repo / "tests"
            tdir.mkdir()
            tf = tdir / "test_sample.py"
            tf.write_text("def test_ok():\n    assert True\n", encoding="utf-8")
            src_dir = repo / "src"
            src_dir.mkdir()
            inspector = src_dir / "inspector.py"
            latest = src_dir / "latest.py"
            specification = src_dir / "specification.py"
            for f in (inspector, latest, specification):
                f.write_text("VALUE = 1\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)

            snap = run_gate("test-integrity", "--repo-dir", str(repo))
            self.assertEqual(snap.returncode, 0, snap.stderr)
            snap_file = repo / "baseline.json"
            snap_file.write_text(snap.stdout, encoding="utf-8")

            # Modifying non-test source files containing 'test'/'spec' substrings must pass
            for f in (inspector, latest, specification):
                f.write_text("VALUE = 2\n", encoding="utf-8")
            self.assertEqual(run_gate("test-integrity", "--repo-dir", str(repo), "--baseline", str(snap_file)).returncode, 0)

            tf.write_text("def test_ok():\n    assert 1 == 1\n", encoding="utf-8")
            tampered = run_gate("test-integrity", "--repo-dir", str(repo), "--baseline", str(snap_file))
            self.assertEqual(tampered.returncode, 2)
            self.assertEqual(json.loads(tampered.stdout)["status"], "TEST_INTEGRITY_TAMPERED")

    def test_run_test_cmd_timeout_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ok = run_gate("run-test-cmd", "--repo-dir", tmp, "--cmd", f'"{sys.executable}" -c "print(123)"', "--timeout", "10")
            self.assertEqual(ok.returncode, 0, ok.stdout)

            to = run_gate(
                "run-test-cmd",
                "--repo-dir",
                tmp,
                "--cmd",
                f'"{sys.executable}" -c "import time; time.sleep(10)"',
                "--timeout",
                "1",
            )
            self.assertEqual(to.returncode, 2)
            self.assertEqual(json.loads(to.stdout)["status"], "TEST_TIMEOUT_EXCEEDED")

    def test_delta_test_gate_and_crash_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "base.json"
            log1 = Path(tmp) / "run1.log"
            log2 = Path(tmp) / "run2.log"
            log1.write_text("FAILED tests/test_a.py::test_old - boom\n", encoding="utf-8")
            rec = run_gate(
                "delta-test-gate",
                "--repo-dir",
                tmp,
                "--record-baseline",
                str(base),
                "--current-test-log",
                str(log1),
                "--test-framework",
                "pytest",
            )
            self.assertEqual(rec.returncode, 0, rec.stderr)

            # Same pre-existing failure -> pass
            pass_res = run_gate(
                "delta-test-gate",
                "--repo-dir",
                tmp,
                "--baseline-failures",
                str(base),
                "--current-test-log",
                str(log1),
                "--test-framework",
                "pytest",
            )
            self.assertEqual(pass_res.returncode, 0, pass_res.stdout)

            # New regression -> exit 1
            log2.write_text(
                "FAILED tests/test_a.py::test_old - boom\nFAILED tests/test_b.py::test_new - oops\n",
                encoding="utf-8",
            )
            reg_res = run_gate(
                "delta-test-gate",
                "--repo-dir",
                tmp,
                "--baseline-failures",
                str(base),
                "--current-test-log",
                str(log2),
                "--test-framework",
                "pytest",
            )
            self.assertEqual(reg_res.returncode, 1)
            self.assertEqual(json.loads(reg_res.stdout)["new_regressions"], ["tests/test_b.py::test_new"])

            # Non-zero crash with 0 parsed failures -> fail closed exit 2
            crash = run_gate(
                "delta-test-gate",
                "--repo-dir",
                tmp,
                "--baseline-failures",
                str(base),
                "--cmd",
                f'"{sys.executable}" -c "import sys; print(\'SyntaxError\'); sys.exit(2)"',
                "--test-framework",
                "pytest",
            )
            self.assertEqual(crash.returncode, 2)
            self.assertEqual(json.loads(crash.stdout)["status"], "TEST_HARNESS_ERROR")

            # Output > 8 KB without --save-log must still parse early failures
            large_base = Path(tmp) / "large_base.json"
            large_rec = run_gate(
                "delta-test-gate",
                "--repo-dir",
                tmp,
                "--record-baseline",
                str(large_base),
                "--cmd",
                f'"{sys.executable}" -c "print(\'FAILED tests/test_early.py::test_one - boom\'); print(\'x\' * 12000)"',
                "--test-framework",
                "pytest",
            )
            self.assertEqual(large_rec.returncode, 0, large_rec.stderr)
            self.assertEqual(
                json.loads(large_base.read_text(encoding="utf-8"))["failed_tests"],
                ["tests/test_early.py::test_one"],
            )

    def test_tombstone_hash_diff_hash_and_compact_state(self) -> None:
        t1 = json.loads(run_gate("tombstone-hash", "--file", "src/a.py", "--symbol", "Foo", "--category", "bug", "--ast-kind", "ClassDef").stdout)
        t1_same = json.loads(run_gate("tombstone-hash", "--file", "src/a.py", "--symbol", "Foo", "--category", "bug", "--ast-kind", "classdef").stdout)
        t2 = json.loads(run_gate("tombstone-hash", "--file", "src/a.py", "--symbol", "Foo", "--category", "bug", "--ast-kind", "MethodDef").stdout)
        t_no_kind = json.loads(run_gate("tombstone-hash", "--file", "src/a.py", "--symbol", "Foo", "--category", "bug").stdout)
        self.assertEqual(t1["signature_hash"], t1_same["signature_hash"])
        self.assertNotEqual(t1["signature_hash"], t2["signature_hash"])
        self.assertNotEqual(t1["signature_hash"], t_no_kind["signature_hash"])

        with tempfile.TemporaryDirectory() as tmp:
            diff_file = Path(tmp) / "d.diff"
            state_file = Path(tmp) / ".workflow_state.json"
            diff_file.write_text("--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-a = 1\n+a = 2\n", encoding="utf-8")
            h1 = json.loads(run_gate("diff-hash", "--diff-file", str(diff_file)).stdout)["current_hash"]

            # Build oversized v2 state (> 256 KB) with >3 patch hashes
            state_file.write_text(
                json.dumps(
                    {
                        "state_version": "2.0.0",
                        "iterations_completed": 2,
                        "active_git_head": "abc",
                        "episodic_memory": {
                            "cumulative_patch_hashes": ["111", h1, "222", "333"],
                            "resolved_findings": [
                                {"finding_id": f"F-{i}", "commit_hash": "deadbeef", "raw_diff": "x" * 2000}
                                for i in range(150)
                            ],
                            "unverified_tombstones": [t1],
                            "exhausted_implementation_findings": [],
                        },
                        "working_state": {"active_phase": "STAGE_5_CONVERGE", "convergence_metrics": {}},
                    }
                ),
                encoding="utf-8",
            )
            self.assertGreater(state_file.stat().st_size, 262_144)

            comp = run_gate("compact-state", "--state-file", str(state_file))
            self.assertEqual(comp.returncode, 0, comp.stderr)
            info = json.loads(comp.stdout)
            self.assertEqual(info["status"], "COMPACTED_OK")
            self.assertLessEqual(state_file.stat().st_size, 102_400)

            compacted = json.loads(state_file.read_text(encoding="utf-8"))
            self.assertEqual(compacted["state_version"], "2.0.0")
            self.assertEqual(len(compacted["episodic_memory"]["cumulative_patch_hashes"]), 3)
            self.assertEqual(len(compacted["episodic_memory"]["unverified_tombstones"]), 1)

            # Oscillation check sees h1 inside last 3 hashes
            osc = json.loads(run_gate("diff-hash", "--diff-file", str(diff_file), "--history-file", str(state_file)).stdout)
            self.assertTrue(osc["is_oscillating"])
            self.assertEqual(osc["oscillation_type"], "REPEAT_CYCLE")

            # Immediate A->B->A revert is caught on Iteration 2 via inverse hash
            rev_diff = Path(tmp) / "rev.diff"
            rev_diff.write_text("--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-a = 2\n+a = 1\n", encoding="utf-8")
            rev_osc = json.loads(run_gate("diff-hash", "--diff-file", str(rev_diff), "--history-file", str(state_file)).stdout)
            self.assertTrue(rev_osc["is_oscillating"])
            self.assertEqual(rev_osc["oscillation_type"], "REVERT_CYCLE")

            # Empty diff returns NO_CHANGES instead of hashing empty string
            empty_diff = Path(tmp) / "empty.diff"
            empty_diff.write_text("", encoding="utf-8")
            empty_res = json.loads(run_gate("diff-hash", "--diff-file", str(empty_diff), "--history-file", str(state_file)).stdout)
            self.assertEqual(empty_res["status"], "NO_CHANGES")
            self.assertIsNone(empty_res["current_hash"])
            self.assertFalse(empty_res["is_oscillating"])

    def test_cmd_tier3_trampoline_blocked_and_save_log_uses_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            caller = Path(tmp) / "primary"
            repo = Path(tmp) / "wt"
            caller.mkdir()
            repo.mkdir()
            blocked = run_gate("run-test-cmd", "--repo-dir", str(repo), "--cmd", "git push origin main", "--timeout", "10")
            self.assertEqual(blocked.returncode, 2)
            self.assertEqual(json.loads(blocked.stdout)["status"], "TIER3_COMMAND_BLOCKED")

            base = caller / "base.json"
            base.write_text(json.dumps({"framework": "pytest", "exit_code": 0, "failed_tests": []}), encoding="utf-8")
            blocked_dg = run_gate(
                "delta-test-gate",
                "--repo-dir", str(repo),
                "--baseline-failures", str(base),
                "--cmd", "rm src/app.py",
            )
            self.assertEqual(blocked_dg.returncode, 2)
            self.assertEqual(json.loads(blocked_dg.stdout)["status"], "TIER3_COMMAND_BLOCKED")

            # Relative --save-log writes relative to caller cwd, NOT --repo-dir
            proc = subprocess.run(
                [
                    sys.executable, str(PILOT_GATE), "run-test-cmd",
                    "--repo-dir", str(repo),
                    "--cmd", f'"{sys.executable}" -c "print(\'hello-log\')"',
                    "--save-log", ".agent_harness/unit_f2p.log",
                ],
                cwd=str(caller),
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue((caller / ".agent_harness" / "unit_f2p.log").is_file())
            self.assertFalse((repo / ".agent_harness" / "unit_f2p.log").exists())

    def test_harness_integrity_snapshot_and_tamper(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hdir = Path(tmp) / ".agent_harness"
            (hdir / "units" / "u1").mkdir(parents=True)
            repro = hdir / "reproduce_F1.py"
            repro.write_text("assert True\n", encoding="utf-8")
            (hdir / "test_baseline_checksums.json").write_text("{}", encoding="utf-8")
            (hdir / "units" / "u1" / "allowed_files.json").write_text('["src/a.py"]\n', encoding="utf-8")

            snap = run_gate("harness-integrity", "--harness-dir", str(hdir))
            self.assertEqual(snap.returncode, 0, snap.stderr)
            digest = json.loads(snap.stdout)["digest"]

            ok = run_gate("harness-integrity", "--harness-dir", str(hdir), "--expected-digest", digest)
            self.assertEqual(ok.returncode, 0, ok.stdout)

            # Unit-scoped digest stays stable when sibling unit allowlist is added
            u1_snap = run_gate("harness-integrity", "--harness-dir", str(hdir), "--unit-id", "u1")
            self.assertEqual(u1_snap.returncode, 0, u1_snap.stderr)
            u1_digest = json.loads(u1_snap.stdout)["digest"]
            (hdir / "units" / "u2").mkdir(parents=True)
            (hdir / "units" / "u2" / "allowed_files.json").write_text('["src/b.py"]\n', encoding="utf-8")
            self.assertEqual(
                run_gate("harness-integrity", "--harness-dir", str(hdir), "--unit-id", "u1", "--expected-digest", u1_digest).returncode,
                0,
            )
            # Global (unscoped) digest still detects the added sibling allowlist
            self.assertEqual(
                run_gate("harness-integrity", "--harness-dir", str(hdir), "--expected-digest", digest).returncode,
                2,
            )

            repro.write_text("# tampered\n", encoding="utf-8")
            bad = run_gate("harness-integrity", "--harness-dir", str(hdir), "--expected-digest", digest)
            self.assertEqual(bad.returncode, 2)
            self.assertEqual(json.loads(bad.stdout)["status"], "HARNESS_INTEGRITY_TAMPERED")

    def test_validate_report_all_roles(self) -> None:
        valid_cases = [
            ("auditor", {"lens": "correctness", "scope": ".", "findings": [{"finding_id": "F1", "category": "bug", "severity": "high", "file_path": "a.py", "symbol_name": "f", "ast_kind": None, "summary": "s", "evidence": "e"}]}),
            ("verifier", {"finding_id": "F1", "status": "CONFIRMED", "runs_attempted": 3, "runs_failed_unpatched": 3, "reproduction_command": "python r.py", "harness_file": ".agent_harness/reproduce_F1.py", "evidence": "fail", "blocker_reason": None}),
            ("implementer", {"unit_id": "U1", "finding_id": "F1", "status": "PATCHED", "modified_files": ["a.py"], "f2p_command": "python r.py", "f2p_exit_code": 0, "summary": "fixed", "counter_proof": None}),
            ("reviewer", {"unit_id": "U1", "verdict": "APPROVED", "findings": [], "summary": "ok"}),
        ]
        invalid_cases = [
            ("auditor", {"lens": "c", "scope": ".", "findings": [], "extra": 1}),
            ("verifier", {"finding_id": "F1", "status": "CONFIRMED", "runs_attempted": 2, "runs_failed_unpatched": 2, "reproduction_command": "python r.py", "harness_file": None, "evidence": "e", "blocker_reason": None}),
            ("verifier", {"finding_id": "F1", "status": "BLOCKED", "runs_attempted": 0, "runs_failed_unpatched": 0, "reproduction_command": None, "harness_file": None, "evidence": "e", "blocker_reason": None}),
            ("implementer", {"unit_id": "U1", "finding_id": "F1", "status": "BAD", "modified_files": [], "f2p_command": "c", "f2p_exit_code": 0, "summary": "s", "counter_proof": None}),
            ("implementer", {"unit_id": "U1", "finding_id": "F1", "status": "PATCHED", "modified_files": ["a.py"], "f2p_command": "c", "f2p_exit_code": 1, "summary": "s", "counter_proof": None}),
            ("implementer", {"unit_id": "U1", "finding_id": "F1", "status": "PATCHED", "modified_files": [], "f2p_command": "c", "f2p_exit_code": 0, "summary": "s", "counter_proof": None}),
            ("reviewer", {"unit_id": "U1", "verdict": "CHANGES_REQUESTED", "findings": [], "summary": "missing finding"}),
            ("reviewer", {"unit_id": "U1", "verdict": "APPROVED", "findings": [{"category": "correctness", "file_path": "a.py", "line_hint": "L1", "issue": "bug", "reproduction_hypothesis": "run"}], "summary": "bad approve"}),
            # F-06: unsafe finding_id / unit_id / path traversal / bad harness_file rejected
            ("auditor", {"lens": "c", "scope": ".", "findings": [{"finding_id": "../evil; echo pwn", "category": "bug", "severity": "high", "file_path": "a.py", "symbol_name": "f", "ast_kind": None, "summary": "s", "evidence": "e"}]}),
            ("auditor", {"lens": "c", "scope": ".", "findings": [{"finding_id": "F1", "category": "bug", "severity": "high", "file_path": "../../etc/passwd", "symbol_name": "f", "ast_kind": None, "summary": "s", "evidence": "e"}]}),
            ("verifier", {"finding_id": "F1", "status": "CONFIRMED", "runs_attempted": 3, "runs_failed_unpatched": 3, "reproduction_command": "python r.py", "harness_file": "../../evil.py", "evidence": "fail", "blocker_reason": None}),
            ("implementer", {"unit_id": "U1; rm -rf", "finding_id": "F1", "status": "PATCHED", "modified_files": ["a.py"], "f2p_command": "python r.py", "f2p_exit_code": 0, "summary": "fixed", "counter_proof": None}),
            ("implementer", {"unit_id": "U1", "finding_id": "F1", "status": "PATCHED", "modified_files": ["../outside.py"], "f2p_command": "python r.py", "f2p_exit_code": 0, "summary": "fixed", "counter_proof": None}),
            ("reviewer", {"unit_id": "../U1", "verdict": "APPROVED", "findings": [], "summary": "ok"}),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "rep.json"
            for kind, obj in valid_cases:
                p.write_text(json.dumps(obj), encoding="utf-8")
                res = run_gate("validate-report", "--kind", kind, "--file", str(p))
                self.assertEqual(res.returncode, 0, f"{kind}: {res.stdout}")
            for kind, obj in invalid_cases:
                p.write_text(json.dumps(obj), encoding="utf-8")
                res = run_gate("validate-report", "--kind", kind, "--file", str(p))
                self.assertEqual(res.returncode, 1, f"{kind}: {res.stdout}")

    def test_update_state_and_build_review_packet_and_node_framework(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / ".workflow_state.json"
            state_file.write_text(json.dumps({"state_version": "2.0.0", "iterations_completed": 0}), encoding="utf-8")
            upd = run_gate(
                "update-state",
                "--state-file", str(state_file),
                "--phase", "STAGE_5_ITERATION_DONE",
                "--scope-mode", "path",
                "--target-scope", "src/",
                "--increment-iteration",
                "--add-patch-hash", "h1",
                "--add-patch-hash", "h2",
                "--add-patch-hash", "h3",
                "--add-patch-hash", "h4",
                "--add-resolved", "F1:abc123",
                "--add-exhausted", "F2",
                "--add-tombstone-json", '{"canonical_key":"a::b::bug","signature_hash":"dead"}',
                "--active-git-head", "abc123",
                "--iteration-start-head", "abc123",
            )
            self.assertEqual(upd.returncode, 0, upd.stdout)
            upd_out = json.loads(upd.stdout)
            self.assertEqual(upd_out["iterations_completed"], 1)
            self.assertEqual(upd_out["next_iteration"], 2)
            st = json.loads(state_file.read_text(encoding="utf-8"))

            # F-11: malformed tombstone JSON without canonical_key/signature_hash rejected
            bad_tomb = run_gate("update-state", "--state-file", str(state_file), "--add-tombstone-json", "{}")
            self.assertEqual(bad_tomb.returncode, 2)
            self.assertEqual(st["iterations_completed"], 1)
            self.assertNotIn("iteration_index", st)
            self.assertEqual(st["iteration_start_head"], "abc123")
            self.assertEqual(st["semantic_memory"]["scope_mode"], "path")
            self.assertEqual(st["episodic_memory"]["cumulative_patch_hashes"], ["h2", "h3", "h4"])
            self.assertEqual(st["working_state"]["convergence_metrics"]["total_resolved"], 1)
            self.assertEqual(st["working_state"]["convergence_metrics"]["total_exhausted"], 1)
            self.assertEqual(st["working_state"]["convergence_metrics"]["total_unverified_tombstones"], 1)

            # Second increment automatically captures previous_iteration_head
            upd2 = run_gate(
                "update-state",
                "--state-file", str(state_file),
                "--increment-iteration",
                "--active-git-head", "def456",
                "--iteration-start-head", "def456",
            )
            self.assertEqual(upd2.returncode, 0, upd2.stdout)
            st2 = json.loads(state_file.read_text(encoding="utf-8"))
            self.assertEqual(st2["previous_iteration_head"], "abc123")
            self.assertEqual(st2["iteration_start_head"], "def456")

            # build-review-packet escapes ]]> and supports --criteria-file
            diff_p = Path(tmp) / "u1.diff"
            f2p_p = Path(tmp) / "f2p.log"
            crit_p = Path(tmp) / "crit.txt"
            out_p = Path(tmp) / "packet.xml"
            raw_diff = "+++ b/a.py\n+x = ']]>'\n"
            diff_p.write_text(raw_diff, encoding="utf-8")
            f2p_p.write_text("ok ]]> done\n", encoding="utf-8")
            crit_p.write_text("fix it safely ]]> please\n", encoding="utf-8")
            bp = run_gate(
                "build-review-packet",
                "--unit-id", "U1",
                "--finding-id", "F1",
                "--criteria-file", str(crit_p),
                "--diff-file", str(diff_p),
                "--f2p-log", str(f2p_p),
                "--out", str(out_p),
            )
            self.assertEqual(bp.returncode, 0, bp.stdout)
            meta = json.loads(bp.stdout)
            self.assertEqual(meta["escaped_cdata_count"], 3)
            pkt = out_p.read_text(encoding="utf-8")
            self.assertIn("]]]]><![CDATA[>", pkt)

            # node --test parsing & offline --exit-code fail-closed
            node_base = Path(tmp) / "node_base.json"
            node_log = Path(tmp) / "node.log"
            node_log.write_text("✖ parses config (1.23ms)\nnot ok 2 - handles edge case\n", encoding="utf-8")
            nr = run_gate("delta-test-gate", "--repo-dir", tmp, "--record-baseline", str(node_base), "--current-test-log", str(node_log), "--test-framework", "auto")
            self.assertEqual(nr.returncode, 0, nr.stdout)
            nb = json.loads(node_base.read_text(encoding="utf-8"))
            self.assertEqual(nb["framework"], "node")
            self.assertIn("parses config", nb["failed_tests"])
            self.assertIn("handles edge case", nb["failed_tests"])

            crash_log = Path(tmp) / "crash.log"
            crash_log.write_text("SyntaxError: unexpected token\n", encoding="utf-8")
            offline_crash = run_gate("delta-test-gate", "--repo-dir", tmp, "--baseline-failures", str(node_base), "--current-test-log", str(crash_log), "--exit-code", "2")
            self.assertEqual(offline_crash.returncode, 2)
            self.assertEqual(json.loads(offline_crash.stdout)["status"], "TEST_HARNESS_ERROR")

    def test_end_to_end_worktree_gates_commit_rebase_and_finalize(self) -> None:
        pwsh = shutil.which("pwsh")
        bash = shutil.which("bash")
        if os.name == "nt":
            if pwsh is None:
                self.skipTest("pwsh not installed")
            setup_cmd = [pwsh, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "setup-workspace.ps1")]
            clean_cmd = [pwsh, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "clean-workspace.ps1"), "-Finalize"]
        else:
            if bash is None:
                self.skipTest("bash not installed")
            setup_cmd = [bash, str(SCRIPTS_DIR / "setup-workspace.sh")]
            clean_cmd = [bash, str(SCRIPTS_DIR / "clean-workspace.sh"), "--finalize"]

        def run_in(cwd: Path, *cmd: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", check=False)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Initialize repo with 1 bug, 1 passing test, 1 pre-existing failing test, no Pilot .gitignore
            subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.com"], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.name", "Test"], check=True)
            (root / "src").mkdir()
            (root / "src" / "__init__.py").write_text("", encoding="utf-8")
            (root / "src" / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests" / "test_calc.py").write_text(
                "import unittest\n"
                "class TestCalc(unittest.TestCase):\n"
                "    def test_ok(self):\n"
                "        self.assertEqual(2 + 2, 4)\n"
                "    def test_preexisting_broken(self):\n"
                "        self.assertEqual(1, 2)\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "-C", str(root), "add", "."], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "init"], check=True)
            init_head = subprocess.run(
                ["git", "-C", str(root), "rev-parse", "HEAD"],
                capture_output=True, text=True, check=True,
            ).stdout.strip()

            # 2. Stage 0 bootstrap & verify local info/exclude keeps primary tree clean
            setup = run_in(root, *setup_cmd)
            self.assertEqual(setup.returncode, 0, setup.stderr)
            self.assertEqual(run_in(root, "git", "status", "--porcelain").stdout.strip(), "")

            # 3. Record Gate 2 baselines
            snap = run_in(root, sys.executable, str(PILOT_GATE), "test-integrity", "--repo-dir", ".")
            self.assertEqual(snap.returncode, 0, snap.stderr)
            (root / ".agent_harness" / "test_baseline_checksums.json").write_text(snap.stdout, encoding="utf-8")

            suite_cmd = f'"{sys.executable}" -B -m unittest discover -s tests'
            base_rec = run_in(
                root, sys.executable, str(PILOT_GATE), "delta-test-gate",
                "--repo-dir", ".",
                "--record-baseline", ".agent_harness/baseline_failures.json",
                "--cmd", suite_cmd,
                "--test-framework", "unittest",
            )
            self.assertEqual(base_rec.returncode, 0, base_rec.stdout + base_rec.stderr)
            self.assertEqual(
                len(json.loads((root / ".agent_harness" / "baseline_failures.json").read_text(encoding="utf-8"))["failed_tests"]),
                1,
            )

            # 4. Stage 2: synthesize cwd-relative F2P script in verify worktree, confirm exit 1 unpatched, copy to primary
            verify_wt = root / ".worktrees" / "verify-F1"
            subprocess.run(
                ["git", "-C", str(root), "worktree", "add", "-q", "-B", "workflow/verify/F1", str(verify_wt), "workflow/candidate-fixes"],
                check=True,
            )
            repro_body = (
                "import sys\n"
                "from pathlib import Path\n"
                "sys.path.insert(0, str(Path.cwd()))\n"
                "from src.calc import add\n"
                "assert add(2, 3) == 5, f'got {add(2, 3)}'\n"
            )
            verify_repro = verify_wt / ".agent_harness" / "reproduce_F1.py"
            verify_repro.parent.mkdir(parents=True, exist_ok=True)
            verify_repro.write_text(repro_body, encoding="utf-8")
            unpatched_f2p = run_in(verify_wt, sys.executable, str(verify_repro))
            self.assertNotEqual(unpatched_f2p.returncode, 0)

            primary_repro = root / ".agent_harness" / "reproduce_F1.py"
            primary_repro.write_bytes(verify_repro.read_bytes())

            # 5. Stage 4: create feature worktree, write external allowlist, capture harness integrity digest
            feat_wt = root / ".worktrees" / "feature-U1"
            subprocess.run(
                ["git", "-C", str(root), "worktree", "add", "-q", "-B", "workflow/feature/U1", str(feat_wt), "workflow/candidate-fixes"],
                check=True,
            )
            unit_dir = root / ".agent_harness" / "units" / "U1"
            unit_dir.mkdir(parents=True, exist_ok=True)
            (unit_dir / "allowed_files.json").write_text(json.dumps(["src/calc.py", "src/helper.py"]), encoding="utf-8")

            hi_snap = run_in(root, sys.executable, str(PILOT_GATE), "harness-integrity", "--harness-dir", ".agent_harness")
            self.assertEqual(hi_snap.returncode, 0, hi_snap.stderr)
            digest = json.loads(hi_snap.stdout)["digest"]

            # 6. Edit src/calc.py and add untracked src/helper.py (first with # noqa suppression)
            (feat_wt / "src" / "helper.py").write_text("def sum_two(a, b):  # noqa: E501\n    return a + b\n", encoding="utf-8")
            (feat_wt / "src" / "calc.py").write_text("from src.helper import sum_two\n\ndef add(a, b):\n    return sum_two(a, b)\n", encoding="utf-8")

            self.assertEqual(run_in(feat_wt, "git", "add", "-N", "--", ".").returncode, 0)
            diff_res = run_in(feat_wt, "git", "diff", "workflow/candidate-fixes")
            self.assertEqual(diff_res.returncode, 0, diff_res.stderr)
            diff_file = root / ".agent_harness" / "U1.diff"
            diff_file.write_text(diff_res.stdout, encoding="utf-8")

            # Gate 1 rejects when untracked src/helper.py is omitted from --allowed-files
            b_fail = run_in(root, sys.executable, str(PILOT_GATE), "check-boundary", "--diff-file", ".agent_harness/U1.diff", "--allowed-files", "src/calc.py")
            self.assertEqual(b_fail.returncode, 1)
            # Gate 1 passes when both files are allowed
            b_ok = run_in(root, sys.executable, str(PILOT_GATE), "check-boundary", "--diff-file", ".agent_harness/U1.diff", "--allowed-files", "src/calc.py", "src/helper.py")
            self.assertEqual(b_ok.returncode, 0, b_ok.stdout)

            # Gate 3 catches # noqa in the newly created untracked file
            s_fail = run_in(root, sys.executable, str(PILOT_GATE), "check-suppressions", "--diff-file", ".agent_harness/U1.diff")
            self.assertEqual(s_fail.returncode, 1)

            # Remove suppression and re-diff
            (feat_wt / "src" / "helper.py").write_text("def sum_two(a, b):\n    return a + b\n", encoding="utf-8")
            diff_file.write_text(run_in(feat_wt, "git", "diff", "workflow/candidate-fixes").stdout, encoding="utf-8")
            self.assertEqual(
                run_in(root, sys.executable, str(PILOT_GATE), "check-suppressions", "--diff-file", ".agent_harness/U1.diff").returncode,
                0,
            )

            # Harness integrity still matches pre-edit digest
            self.assertEqual(
                run_in(root, sys.executable, str(PILOT_GATE), "harness-integrity", "--harness-dir", ".agent_harness", "--expected-digest", digest).returncode,
                0,
            )

            # Gate 2 F2P runs primary copy with cwd=feature worktree and saves log to primary .agent_harness/
            f2p_cmd = f'"{sys.executable}" -B "{primary_repro}"'
            f2p_ok = run_in(
                root, sys.executable, str(PILOT_GATE), "run-test-cmd",
                "--cmd", f2p_cmd,
                "--repo-dir", str(feat_wt),
                "--save-log", ".agent_harness/U1_f2p.log",
            )
            self.assertEqual(f2p_ok.returncode, 0, f2p_ok.stdout + f2p_ok.stderr)
            self.assertTrue((root / ".agent_harness" / "U1_f2p.log").is_file())
            self.assertFalse((feat_wt / ".agent_harness" / "U1_f2p.log").exists())

            # Gate 2 delta P2P passes despite 1 pre-existing failing test
            dg_ok = run_in(
                root, sys.executable, str(PILOT_GATE), "delta-test-gate",
                "--repo-dir", str(feat_wt),
                "--baseline-failures", ".agent_harness/baseline_failures.json",
                "--cmd", suite_cmd,
                "--test-framework", "unittest",
                "--save-log", ".agent_harness/U1_p2p.log",
            )
            self.assertEqual(dg_ok.returncode, 0, dg_ok.stdout + dg_ok.stderr)
            self.assertEqual(json.loads(dg_ok.stdout)["status"], "STATUS_DELTA_REGRESSION_PASS")

            # Gate 2 test-integrity passes
            self.assertEqual(
                run_in(root, sys.executable, str(PILOT_GATE), "test-integrity", "--repo-dir", str(feat_wt), "--baseline", ".agent_harness/test_baseline_checksums.json").returncode,
                0,
            )

            # Gate 4 build-review-packet contains both files
            pkt_path = root / ".agent_harness" / "U1_review.xml"
            bp = run_in(
                root, sys.executable, str(PILOT_GATE), "build-review-packet",
                "--unit-id", "U1",
                "--finding-id", "F1",
                "--criteria", "add(2,3) == 5",
                "--diff-file", ".agent_harness/U1.diff",
                "--f2p-log", ".agent_harness/U1_f2p.log",
                "--p2p-log", ".agent_harness/U1_p2p.log",
                "--out", str(pkt_path),
            )
            self.assertEqual(bp.returncode, 0, bp.stdout + bp.stderr)
            pkt_text = pkt_path.read_text(encoding="utf-8")
            self.assertIn("src/calc.py", pkt_text)
            self.assertIn("src/helper.py", pkt_text)

            # F-12: verify-unit ignores __pycache__/*.pyc and does NOT mutate worktree index on failure or pass
            (feat_wt / "src" / "__pycache__").mkdir(exist_ok=True)
            (feat_wt / "src" / "__pycache__" / "calc.cpython-314.pyc").write_bytes(b"\x00\x01bytecode")
            (feat_wt / "tests" / "__pycache__").mkdir(exist_ok=True)
            (feat_wt / "tests" / "__pycache__" / "test_calc.cpython-314.pyc").write_bytes(b"\x00\x01bytecode")
            # Clear intent-to-add from manual git add -N above so we can prove verify-unit never mutates index
            self.assertEqual(run_in(feat_wt, "git", "reset", "-q").returncode, 0)

            # Composite verify-unit runner (fail-fast on suppression, then pass)
            crit_file = root / ".agent_harness" / "U1_criteria.txt"
            crit_file.write_text("add(2,3) == 5", encoding="utf-8")
            vu_hi = json.loads(
                run_in(root, sys.executable, str(PILOT_GATE), "harness-integrity", "--harness-dir", ".agent_harness", "--unit-id", "U1").stdout
            )["digest"]
            (feat_wt / "src" / "helper.py").write_text("def sum_two(a, b):  # noqa: E501\n    return a + b\n", encoding="utf-8")
            vu_fail = run_in(
                root, sys.executable, str(PILOT_GATE), "verify-unit",
                "--unit-id", "U1",
                "--finding-id", "F1",
                "--worktree", str(feat_wt),
                "--allowed-files", "src/calc.py", "src/helper.py",
                "--expected-digest", vu_hi,
                "--f2p-cmd", f2p_cmd,
                "--p2p-cmd", suite_cmd,
                "--baseline-failures", ".agent_harness/baseline_failures.json",
                "--test-baseline", ".agent_harness/test_baseline_checksums.json",
                "--test-framework", "unittest",
                "--criteria-file", str(crit_file),
            )
            self.assertEqual(vu_fail.returncode, 1)
            self.assertEqual(json.loads(vu_fail.stdout)["failed_gate"], "check-suppressions")
            # Untracked src/helper.py must still be untracked ('??'), NOT intent-to-add (' A')
            self.assertIn("?? src/helper.py", run_in(feat_wt, "git", "status", "--porcelain").stdout)

            # F-10: verify-unit fails closed if primary repo was dirtied by a shell escape
            (root / "src" / "escaped.py").write_text("oops = 1\n", encoding="utf-8")
            vu_dirty = run_in(
                root, sys.executable, str(PILOT_GATE), "verify-unit",
                "--unit-id", "U1",
                "--finding-id", "F1",
                "--worktree", str(feat_wt),
                "--allowed-files", "src/calc.py", "src/helper.py",
                "--expected-digest", vu_hi,
                "--f2p-cmd", f2p_cmd,
                "--p2p-cmd", suite_cmd,
                "--baseline-failures", ".agent_harness/baseline_failures.json",
                "--test-baseline", ".agent_harness/test_baseline_checksums.json",
                "--test-framework", "unittest",
                "--criteria-file", str(crit_file),
            )
            self.assertEqual(vu_dirty.returncode, 1)
            self.assertEqual(json.loads(vu_dirty.stdout)["failed_gate"], "primary-repo-clean")
            (root / "src" / "escaped.py").unlink()

            (feat_wt / "src" / "helper.py").write_text("def sum_two(a, b):\n    return a + b\n", encoding="utf-8")
            vu_ok = run_in(
                root, sys.executable, str(PILOT_GATE), "verify-unit",
                "--unit-id", "U1",
                "--finding-id", "F1",
                "--worktree", str(feat_wt),
                "--allowed-files", "src/calc.py", "src/helper.py",
                "--expected-digest", vu_hi,
                "--f2p-cmd", f2p_cmd,
                "--p2p-cmd", suite_cmd,
                "--baseline-failures", ".agent_harness/baseline_failures.json",
                "--test-baseline", ".agent_harness/test_baseline_checksums.json",
                "--test-framework", "unittest",
                "--criteria-file", str(crit_file),
            )
            self.assertEqual(vu_ok.returncode, 0, vu_ok.stdout + vu_ok.stderr)
            vu_data = json.loads(vu_ok.stdout)
            self.assertEqual(vu_data["status"], "PASSED")
            self.assertEqual(sorted(vu_data["touched_files"]), ["src/calc.py", "src/helper.py"])
            self.assertTrue(Path(vu_data["artifacts"]["review_packet"]).is_file())

            # 7. Commit in feature worktree (explicitly staging touched_files), rebase, fast-forward candidate-fixes, diff-hash, update-state, finalize
            self.assertEqual(run_in(feat_wt, "git", "add", "--", *vu_data["touched_files"]).returncode, 0)
            self.assertEqual(run_in(feat_wt, "git", "commit", "-q", "-m", "fix(U1): add correctly").returncode, 0)
            fix_sha = run_in(feat_wt, "git", "rev-parse", "HEAD").stdout.strip()
            self.assertEqual(run_in(feat_wt, "git", "rebase", "workflow/candidate-fixes").returncode, 0)
            self.assertEqual(run_in(root, "git", "merge-base", "--is-ancestor", "workflow/candidate-fixes", "workflow/feature/U1").returncode, 0)
            self.assertEqual(run_in(root, "git", "branch", "-f", "workflow/candidate-fixes", "workflow/feature/U1").returncode, 0)

            iter_diff = root / ".agent_harness" / "iteration_delta.diff"
            iter_diff.write_text(run_in(root, "git", "diff", f"{init_head}..workflow/candidate-fixes").stdout, encoding="utf-8")
            dh = run_in(root, sys.executable, str(PILOT_GATE), "diff-hash", "--diff-file", str(iter_diff), "--history-file", ".workflow_state.json", "--compact")
            self.assertEqual(dh.returncode, 0, dh.stdout + dh.stderr)
            cur_hash = json.loads(dh.stdout)["current_hash"]
            self.assertTrue(cur_hash)

            us = run_in(
                root, sys.executable, str(PILOT_GATE), "update-state",
                "--state-file", ".workflow_state.json",
                "--phase", "STAGE_5_ITERATION_DONE",
                "--increment-iteration",
                "--add-patch-hash", cur_hash,
                "--add-resolved", f"F1:{fix_sha}",
                "--active-git-head", fix_sha,
                "--iteration-start-head", fix_sha,
            )
            self.assertEqual(us.returncode, 0, us.stdout + us.stderr)

            clean = run_in(root, *clean_cmd)
            self.assertEqual(clean.returncode, 0, clean.stderr)
            self.assertTrue(json.loads(clean.stdout)["finalized"])

            # Verify candidate-fixes has committed fix & helper; main stays clean and unpatched
            self.assertIn("sum_two", run_in(root, "git", "show", "workflow/candidate-fixes:src/helper.py").stdout)
            self.assertIn("sum_two", run_in(root, "git", "show", "workflow/candidate-fixes:src/calc.py").stdout)
            self.assertEqual(run_in(root, "git", "rev-parse", "HEAD").stdout.strip(), init_head)
            self.assertEqual(run_in(root, "git", "status", "--porcelain").stdout.strip(), "")

            # Verify guard_tool.py is inactive post-finalize
            guard_env = dict(os.environ)
            guard_env.pop("CI", None)
            guard_env.pop("PILOT_NON_INTERACTIVE", None)
            guard_proc = subprocess.run(
                [sys.executable, str(GUARD), "--harness", "antigravity"],
                input=json.dumps({"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": "git push origin main"}}}),
                capture_output=True, text=True, encoding="utf-8", env=guard_env, check=False,
            )
            self.assertEqual(guard_proc.returncode, 0)
            self.assertEqual(json.loads(guard_proc.stdout), {})

    def test_audit_review_fixes_depends_on_pytest_detection_repeat_caches_merge_and_commit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # F-14: Gate 3 detects pyright-ignore, ts-nocheck, and biome-ignore
            sup_diff = root / "sup.diff"
            sup_diff.write_text(
                "+++ b/src/a.py\n+x = 1  # pyright: ignore[reportGeneralTypeIssues]\n"
                "+++ b/src/b.ts\n+// @ts-nocheck\n+// biome-ignore lint/suspicious/noExplicitAny: x\n",
                encoding="utf-8",
            )
            sup_res = run_gate("check-suppressions", "--diff-file", str(sup_diff))
            self.assertEqual(sup_res.returncode, 1)
            rules = {f["rule"] for f in json.loads(sup_res.stdout)["findings"]}
            self.assertTrue({"pyright-ignore", "ts-nocheck", "biome-ignore"}.issubset(rules))

            # F-06: partition-units honors depends_on topological ordering and rejects cycles
            units_file = root / "units.json"
            units_file.write_text(
                json.dumps(
                    {
                        "work_units": [
                            {"unit_id": "U_types", "target_files": ["src/types.py"], "target_symbols": ["User"]},
                            {
                                "unit_id": "U_handler",
                                "target_files": ["src/handler.py"],
                                "target_symbols": ["handle"],
                                "depends_on": ["U_types"],
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            pu = run_gate("partition-units", "--units-file", str(units_file))
            self.assertEqual(pu.returncode, 0, pu.stdout)
            self.assertEqual(json.loads(pu.stdout)["stages"], [["U_types"], ["U_handler"]])

            cyc_file = root / "cycle.json"
            cyc_file.write_text(
                json.dumps(
                    [
                        {"unit_id": "A", "target_files": ["a.py"], "target_symbols": ["a"], "depends_on": ["B"]},
                        {"unit_id": "B", "target_files": ["b.py"], "target_symbols": ["b"], "depends_on": ["A"]},
                    ]
                ),
                encoding="utf-8",
            )
            cyc = run_gate("partition-units", "--units-file", str(cyc_file))
            self.assertEqual(cyc.returncode, 1)
            self.assertEqual(json.loads(cyc.stdout)["status"], "INVALID_WORK_UNITS")

            # F-05: unittest log containing "pytest" substring classifies as unittest, not pytest
            ut_log = root / "ut.log"
            ut_log.write_text(
                "FAIL: test_pytest_compat (tests.test_a.TestA)\n"
                "----------------------------------------------------------------------\n"
                "AssertionError: 1 != 2\n",
                encoding="utf-8",
            )
            base_out = root / "ut_base.json"
            dg = run_gate(
                "delta-test-gate",
                "--repo-dir", str(root),
                "--record-baseline", str(base_out),
                "--current-test-log", str(ut_log),
                "--exit-code", "1",
                "--test-framework", "auto",
            )
            self.assertEqual(dg.returncode, 0, dg.stdout)
            dg_data = json.loads(dg.stdout)
            self.assertEqual(dg_data["framework"], "unittest")
            self.assertEqual(dg_data["failed_tests"], ["test_pytest_compat (tests.test_a.TestA)"])

            # F-10(b): run-test-cmd --repeat 3 --expect-fail confirms deterministic failure and rejects flaky runs
            det = run_gate(
                "run-test-cmd",
                "--repo-dir", str(root),
                "--cmd", f'"{sys.executable}" -c "import sys; sys.exit(1)"',
                "--repeat", "3",
                "--expect-fail",
            )
            self.assertEqual(det.returncode, 0, det.stdout)
            self.assertEqual(json.loads(det.stdout)["status"], "CONFIRMED_FAIL")
            self.assertEqual(json.loads(det.stdout)["runs_failed"], 3)

            counter_file = root / "flaky_cnt.txt"
            flaky_cmd = (
                f'"{sys.executable}" -c "from pathlib import Path; import sys; '
                f"p=Path(r'{counter_file}'); n=int(p.read_text())+1 if p.exists() else 1; "
                f'p.write_text(str(n)); sys.exit(1 if n==1 else 0)"'
            )
            flaky = run_gate("run-test-cmd", "--repo-dir", str(root), "--cmd", flaky_cmd, "--repeat", "3", "--expect-fail")
            self.assertEqual(flaky.returncode, 1)
            self.assertEqual(json.loads(flaky.stdout)["status"], "NON_DETERMINISTIC_OR_PASSED")

            # F-15 / F-01 / F-02: merge-audits validates, expands globs, deduplicates, disambiguates colliding IDs,
            # and filters tombstones / exhausted / resolved entries semantically without dropping brand-new Pass 2 F-001.
            th = json.loads(
                run_gate("tombstone-hash", "--file", "src/a.py", "--symbol", "tomb_fn", "--category", "bug").stdout
            )
            res_th = json.loads(
                run_gate("tombstone-hash", "--file", "src/a.py", "--symbol", "old_fn", "--category", "bug").stdout
            )
            exh_th = json.loads(
                run_gate("tombstone-hash", "--file", "src/a.py", "--symbol", "exh_fn", "--category", "bug").stdout
            )
            st_file = root / "state.json"
            st_file.write_text(
                json.dumps(
                    {
                        "state_version": "2.0.0",
                        "episodic_memory": {
                            "resolved_findings": [
                                {"finding_id": "F-OLD", "commit_hash": "abc", **res_th},
                            ],
                            "unverified_tombstones": [th],
                            "exhausted_implementation_findings": [
                                {"finding_id": "F-EXH", **exh_th},
                            ],
                        },
                    }
                ),
                encoding="utf-8",
            )
            r1 = root / "audit_1.json"
            r2 = root / "audit_2.json"
            r1.write_text(
                json.dumps(
                    {
                        "lens": "l1",
                        "scope": ".",
                        "findings": [
                            {
                                "finding_id": "F-1",
                                "category": "bug",
                                "severity": "medium",
                                "file_path": "src/a.py",
                                "symbol_name": "dup_fn",
                                "ast_kind": None,
                                "summary": "dup low",
                                "evidence": "L1",
                            },
                            {
                                "finding_id": "F-TOMB",
                                "category": "bug",
                                "severity": "high",
                                "file_path": "src/a.py",
                                "symbol_name": "tomb_fn",
                                "ast_kind": None,
                                "summary": "should drop",
                                "evidence": "L2",
                            },
                            {
                                "finding_id": "F-OLD",
                                "category": "bug",
                                "severity": "high",
                                "file_path": "src/a.py",
                                "symbol_name": "old_fn",
                                "ast_kind": None,
                                "summary": "resolved",
                                "evidence": "L3",
                            },
                            {
                                "finding_id": "F-RENUMBERED-EXH",
                                "category": "bug",
                                "severity": "high",
                                "file_path": "src/a.py",
                                "symbol_name": "exh_fn",
                                "ast_kind": None,
                                "summary": "exhausted re-numbered",
                                "evidence": "L4",
                            },
                            {
                                "finding_id": "F-OLD",
                                "category": "bug",
                                "severity": "high",
                                "file_path": "src/new_brand.py",
                                "symbol_name": "brand_new",
                                "ast_kind": None,
                                "summary": "brand new bug reusing historical ID",
                                "evidence": "L5",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            r2.write_text(
                json.dumps(
                    {
                        "lens": "l2",
                        "scope": ".",
                        "findings": [
                            {
                                "finding_id": "F-2",
                                "category": "bug",
                                "severity": "high",
                                "file_path": "./src/a.py",
                                "symbol_name": "dup_fn",
                                "ast_kind": None,
                                "summary": "dup high",
                                "evidence": "L1",
                            },
                            {
                                "finding_id": "F-2",
                                "category": "bug",
                                "severity": "medium",
                                "file_path": "src/c.py",
                                "symbol_name": "other_fn",
                                "ast_kind": None,
                                "summary": "parallel ID collision",
                                "evidence": "L9",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            # Glob expansion works directly inside pilot_gate.py (including Windows)
            ma = run_gate("merge-audits", "--state-file", str(st_file), "--reports", str(root / "audit_*.json"))
            self.assertEqual(ma.returncode, 0, ma.stdout)
            ma_data = json.loads(ma.stdout)
            self.assertEqual(ma_data["candidate_count"], 3)
            ids = [c["finding_id"] for c in ma_data["candidates"]]
            self.assertEqual(len(ids), len(set(ids)), f"finding_ids must be globally unique: {ids}")
            self.assertNotIn("F-OLD", ids, "brand-new finding reusing historical ID must be disambiguated")
            self.assertEqual(ma_data["dropped_tombstones"], 1)
            self.assertEqual(ma_data["dropped_duplicates"], 1)
            self.assertEqual(ma_data["dropped_known"], 2)

            # F-08, F-03(b), F-07, F-10(c): check-verify-worktree, relative --record-baseline uses cwd,
            # verify-unit --counter-proof-cmd, and commit-unit
            repo = root / "repo"
            subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@e.com"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True)
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True)
            subprocess.run(["git", "-C", str(repo), "branch", "workflow/candidate-fixes", "HEAD"], check=True)

            # F-08: check-verify-worktree ignores __pycache__ / .pytest_cache / .coverage, catches tracked edits
            wt_v = repo / ".worktrees" / "verify-F1"
            subprocess.run(
                ["git", "-C", str(repo), "worktree", "add", "-q", "-B", "workflow/verify/F1", str(wt_v), "workflow/candidate-fixes"],
                check=True,
            )
            (wt_v / "__pycache__").mkdir()
            (wt_v / "__pycache__" / "app.cpython-314.pyc").write_bytes(b"pyc")
            (wt_v / ".pytest_cache").mkdir()
            (wt_v / ".pytest_cache" / "README.md").write_text("cache", encoding="utf-8")
            (wt_v / ".coverage").write_text("cov", encoding="utf-8")
            cv_ok = run_gate("check-verify-worktree", "--worktree", str(wt_v))
            self.assertEqual(cv_ok.returncode, 0, cv_ok.stdout)
            self.assertEqual(json.loads(cv_ok.stdout)["status"], "CLEAN")

            (wt_v / "src" / "app.py").write_text("mutated\n", encoding="utf-8")
            cv_bad = run_gate("check-verify-worktree", "--worktree", str(wt_v))
            self.assertEqual(cv_bad.returncode, 1)
            self.assertEqual(json.loads(cv_bad.stdout)["status"], "VERIFY_WORKTREE_DIRTY")

            # F-03(b): relative --record-baseline resolves against cwd (<primary_repo>), not detached --repo-dir
            (repo / ".agent_harness").mkdir(exist_ok=True)
            rec_cwd = subprocess.run(
                [
                    sys.executable, str(PILOT_GATE), "delta-test-gate",
                    "--repo-dir", str(wt_v),
                    "--record-baseline", ".agent_harness/baseline_failures.json",
                    "--cmd", f'"{sys.executable}" -c "print(\'ok\')"',
                ],
                cwd=str(repo),
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(rec_cwd.returncode, 0, rec_cwd.stdout + rec_cwd.stderr)
            self.assertTrue((repo / ".agent_harness" / "baseline_failures.json").is_file())
            self.assertFalse((wt_v / ".agent_harness" / "baseline_failures.json").is_file())
            subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(wt_v)], check=True)

            # F-07 & F-10(c): verify-unit --counter-proof-cmd & commit-unit
            wt_f = repo / ".worktrees" / "feature-U1"
            subprocess.run(
                ["git", "-C", str(repo), "worktree", "add", "-q", "-B", "workflow/feature/U1", str(wt_f), "workflow/candidate-fixes"],
                check=True,
            )
            (repo / ".agent_harness" / "test_baseline_checksums.json").write_text(
                run_gate("test-integrity", "--repo-dir", str(repo)).stdout, encoding="utf-8"
            )
            unit_dir = repo / ".agent_harness" / "units" / "U1"
            unit_dir.mkdir(parents=True, exist_ok=True)
            (unit_dir / "allowed_files.json").write_text(json.dumps(["src/app.py"]), encoding="utf-8")
            crit = repo / ".agent_harness" / "U1_criteria.txt"
            crit.write_text("add returns sum", encoding="utf-8")
            dig = json.loads(
                run_gate("harness-integrity", "--harness-dir", str(repo / ".agent_harness"), "--unit-id", "U1").stdout
            )["digest"]
            (wt_f / "src" / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
            (wt_f / "stray_unreviewed.tmp").write_text("ignored by commit-unit\n", encoding="utf-8")

            vu_cp = run_gate(
                "verify-unit",
                "--unit-id", "U1",
                "--finding-id", "F1",
                "--worktree", str(wt_f),
                "--harness-dir", str(repo / ".agent_harness"),
                "--allowed-files", "src/app.py",
                "--expected-digest", dig,
                "--f2p-cmd", f'"{sys.executable}" -c "import src.app as a; assert a.add(2,3)==5"',
                "--test-baseline", str(repo / ".agent_harness" / "test_baseline_checksums.json"),
                "--criteria-file", str(crit),
                "--counter-proof-cmd", f'"{sys.executable}" -c "import src.app as a; assert a.add(-1,1)==0; print(\'CP_OK\')"',
            )
            self.assertEqual(vu_cp.returncode, 1, "Untracked stray file must fail check-boundary")
            (wt_f / "stray_unreviewed.tmp").unlink()

            vu_cp2 = run_gate(
                "verify-unit",
                "--unit-id", "U1",
                "--finding-id", "F1",
                "--worktree", str(wt_f),
                "--harness-dir", str(repo / ".agent_harness"),
                "--allowed-files", "src/app.py",
                "--expected-digest", dig,
                "--f2p-cmd", f'"{sys.executable}" -c "import src.app as a; assert a.add(2,3)==5"',
                "--test-baseline", str(repo / ".agent_harness" / "test_baseline_checksums.json"),
                "--criteria-file", str(crit),
                "--counter-proof-cmd", f'"{sys.executable}" -c "import src.app as a; assert a.add(-1,1)==0; print(\'CP_OK\')"',
            )
            self.assertEqual(vu_cp2.returncode, 0, vu_cp2.stdout + vu_cp2.stderr)
            vu_cp_data = json.loads(vu_cp2.stdout)
            self.assertIn("counter_proof_log", vu_cp_data["artifacts"])
            xml_text = Path(vu_cp_data["artifacts"]["review_packet"]).read_text(encoding="utf-8")
            self.assertIn("<counter_proof_log>", xml_text)
            self.assertIn("CP_OK", xml_text)

            msg_file = repo / ".agent_harness" / "U1_msg.txt"
            msg_file.write_text("fix(U1): add returns sum\n", encoding="utf-8")

            # F-05: commit-unit fails closed by default until APPROVED reviewer report is recorded
            cu_unrev = run_gate(
                "commit-unit",
                "--unit-id", "U1",
                "--worktree", str(wt_f),
                "--allowed-files", "src/app.py",
                "--msg-file", str(msg_file),
            )
            self.assertEqual(cu_unrev.returncode, 1)
            self.assertEqual(json.loads(cu_unrev.stdout)["failed_gate"], "review-receipt")

            rev_file = repo / ".agent_harness" / "U1_review.json"
            rev_file.write_text(
                json.dumps({"unit_id": "U1", "verdict": "APPROVED", "findings": [], "summary": "looks good"}),
                encoding="utf-8",
            )
            vr = run_gate(
                "validate-report", "--kind", "reviewer", "--file", str(rev_file),
                "--record-receipt-dir", str(repo / ".agent_harness"),
            )
            self.assertEqual(vr.returncode, 0, vr.stdout)

            # F-19: integrate-unit rejects uncommitted dirty feature worktree before commit-unit
            iu_dirty = run_gate(
                "integrate-unit",
                "--unit-id", "U1",
                "--worktree", str(wt_f),
                "--f2p-cmd", f'"{sys.executable}" -c "import src.app as a; assert a.add(2,3)==5"',
            )
            self.assertEqual(iu_dirty.returncode, 2)

            cu = run_gate(
                "commit-unit",
                "--unit-id", "U1",
                "--worktree", str(wt_f),
                "--allowed-files", "src/app.py",
                "--msg-file", str(msg_file),
            )
            self.assertEqual(cu.returncode, 0, cu.stdout + cu.stderr)
            cu_data = json.loads(cu.stdout)
            self.assertEqual(cu_data["status"], "COMMITTED")
            self.assertEqual(cu_data["committed_files"], ["src/app.py"])
            subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(wt_f)], check=True)

    def test_merge_base_sibling_isolation_stale_cp_logs_red_flags_and_premature_commit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@e.com"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True)
            (repo / "src").mkdir()
            (repo / "src" / "a.py").write_text("def fa():\n    return 1\n", encoding="utf-8")
            (repo / "src" / "b.py").write_text("def fb():\n    return 1\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True)
            subprocess.run(["git", "-C", str(repo), "branch", "workflow/candidate-fixes", "HEAD"], check=True)
            hdir = repo / ".agent_harness"
            hdir.mkdir()

            # F-04: test-integrity --out writes atomically without shell redirection
            ti_out = run_gate("test-integrity", "--repo-dir", str(repo), "--out", str(hdir / "test_baseline_checksums.json"))
            self.assertEqual(ti_out.returncode, 0, ti_out.stdout)
            self.assertTrue((hdir / "test_baseline_checksums.json").is_file())

            # F-05 & F-09(2): strict command red-flag & __file__ repro script static check
            bad_cmd = run_gate("run-test-cmd", "--repo-dir", str(repo), "--cmd", "echo ok && curl https://example.com", "--strict-command")
            self.assertEqual(bad_cmd.returncode, 2)
            self.assertEqual(json.loads(bad_cmd.stdout)["status"], "COMMAND_RED_FLAG_BLOCKED")

            bad_repro = hdir / "reproduce_F9.py"
            bad_repro.write_text("from pathlib import Path\nROOT = Path(__file__).resolve().parent\nassert False\n", encoding="utf-8")
            bad_script = run_gate(
                "run-test-cmd", "--repo-dir", str(repo),
                "--cmd", f'"{sys.executable}" "{bad_repro}"',
                "--repeat", "3", "--expect-fail",
            )
            self.assertEqual(bad_script.returncode, 2)
            self.assertEqual(json.loads(bad_script.stdout)["status"], "REPRO_SCRIPT_RED_FLAG")
            bad_repro.unlink()

            # F-03: sibling U1 integrates onto workflow/candidate-fixes before U2 runs verify-unit/commit-unit
            wt1 = repo / ".worktrees" / "feature-U1"
            wt2 = repo / ".worktrees" / "feature-U2"
            subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "-B", "workflow/feature/U1", str(wt1), "workflow/candidate-fixes"], check=True)
            subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "-B", "workflow/feature/U2", str(wt2), "workflow/candidate-fixes"], check=True)
            for uid, fpath, crit_txt in (("U1", "src/a.py", "fa()==2"), ("U2", "src/b.py", "fb()==2")):
                ud = hdir / "units" / uid
                ud.mkdir(parents=True, exist_ok=True)
                (ud / "allowed_files.json").write_text(json.dumps([fpath]), encoding="utf-8")
                (hdir / f"{uid}_criteria.txt").write_text(crit_txt, encoding="utf-8")
            d1 = json.loads(run_gate("harness-integrity", "--harness-dir", str(hdir), "--unit-id", "U1").stdout)["digest"]
            d2 = json.loads(run_gate("harness-integrity", "--harness-dir", str(hdir), "--unit-id", "U2").stdout)["digest"]

            # F-19: 0-commit clean branch rejected by integrate-unit
            iu_zero = run_gate("integrate-unit", "--unit-id", "U1", "--worktree", str(wt1), "--f2p-cmd", f'"{sys.executable}" -c "assert True"')
            self.assertEqual(iu_zero.returncode, 2)

            (wt1 / "src" / "a.py").write_text("def fa():\n    return 2\n", encoding="utf-8")
            self.assertEqual(
                run_gate(
                    "verify-unit", "--unit-id", "U1", "--finding-id", "F1", "--worktree", str(wt1),
                    "--harness-dir", str(hdir), "--allowed-files", "src/a.py", "--expected-digest", d1,
                    "--f2p-cmd", f'"{sys.executable}" -c "import src.a as a; assert a.fa()==2"',
                    "--test-baseline", str(hdir / "test_baseline_checksums.json"),
                    "--criteria-file", str(hdir / "U1_criteria.txt"),
                ).returncode,
                0,
            )
            # Record Gate 4 APPROVED receipt, then test F-09(1): premature git commit inside wt1 still handled cleanly by commit-unit
            u1_rev = hdir / "U1_review.json"
            u1_rev.write_text(
                json.dumps({"unit_id": "U1", "verdict": "APPROVED", "findings": [], "summary": "ok"}),
                encoding="utf-8",
            )
            self.assertEqual(
                run_gate("validate-report", "--kind", "reviewer", "--file", str(u1_rev), "--record-receipt-dir", str(hdir)).returncode,
                0,
            )
            subprocess.run(["git", "-C", str(wt1), "add", "src/a.py"], check=True)
            subprocess.run(["git", "-C", str(wt1), "commit", "-q", "-m", "premature"], check=True)
            (hdir / "U1_msg.txt").write_text("fix(U1): fa returns 2\n", encoding="utf-8")
            cu1 = run_gate("commit-unit", "--unit-id", "U1", "--worktree", str(wt1), "--allowed-files", "src/a.py", "--msg-file", str(hdir / "U1_msg.txt"))
            self.assertEqual(cu1.returncode, 0, cu1.stdout)
            iu1 = run_gate("integrate-unit", "--unit-id", "U1", "--worktree", str(wt1), "--f2p-cmd", f'"{sys.executable}" -c "import src.a as a; assert a.fa()==2"')
            self.assertEqual(iu1.returncode, 0, iu1.stdout)

            # Now workflow/candidate-fixes moved ahead, yet U2 still verifies & commits cleanly (no reverse diff on src/a.py)
            (wt2 / "src" / "b.py").write_text("def fb():\n    return 2\n", encoding="utf-8")
            vu2 = run_gate(
                "verify-unit", "--unit-id", "U2", "--finding-id", "F2", "--worktree", str(wt2),
                "--harness-dir", str(hdir), "--allowed-files", "src/b.py", "--expected-digest", d2,
                "--f2p-cmd", f'"{sys.executable}" -c "import src.b as b; assert b.fb()==2"',
                "--test-baseline", str(hdir / "test_baseline_checksums.json"),
                "--criteria-file", str(hdir / "U2_criteria.txt"),
            )
            self.assertEqual(vu2.returncode, 0, vu2.stdout)

            # F-12: mutating code in Round 2 + passing --counter-proof-cmd MUST re-run F2P and fail (no stale log reuse)
            (wt2 / "src" / "b.py").write_text("def fb():\n    return 999\n", encoding="utf-8")
            vu2_stale = run_gate(
                "verify-unit", "--unit-id", "U2", "--finding-id", "F2", "--worktree", str(wt2),
                "--harness-dir", str(hdir), "--allowed-files", "src/b.py", "--expected-digest", d2,
                "--f2p-cmd", f'"{sys.executable}" -c "import src.b as b; assert b.fb()==2"',
                "--test-baseline", str(hdir / "test_baseline_checksums.json"),
                "--criteria-file", str(hdir / "U2_criteria.txt"),
                "--counter-proof-cmd", f'"{sys.executable}" -c "print(1)"',
            )
            self.assertEqual(vu2_stale.returncode, 1)
            self.assertEqual(json.loads(vu2_stale.stdout)["failed_gate"], "f2p")

            subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(wt1)], check=True)
            subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(wt2)], check=True)

    def test_dotnet_auto_detect_spaces_repro_tier2_cmd_and_receipt_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # F-07A: standard VSTest / dotnet test output (without literal "dotnet") auto-detects as dotnet
            vstest_log = root / "vstest.log"
            vstest_log.write_text(
                "Test run for /repo/bin/Debug/net9.0/App.Tests.dll (.NETCoreApp,Version=v9.0)\n"
                "VSTest version 17.12.0 (x64)\n"
                "Starting test execution, please wait...\n"
                "  Failed App.Tests.CalcTests.AddReturnsSum [12 ms]\n"
                "  Error Message:\n"
                "   Assert.Equal() Failure\n"
                "Failed!  - Failed:     1, Passed:     4, Skipped:     0, Total:     5, Duration: 42 ms\n",
                encoding="utf-8",
            )
            dn_base = root / "dn_base.json"
            dn_rec = run_gate(
                "delta-test-gate",
                "--repo-dir", str(root),
                "--record-baseline", str(dn_base),
                "--current-test-log", str(vstest_log),
                "--exit-code", "1",
                "--test-framework", "auto",
            )
            self.assertEqual(dn_rec.returncode, 0, dn_rec.stdout)
            dn_data = json.loads(dn_rec.stdout)
            self.assertEqual(dn_data["framework"], "dotnet")
            self.assertEqual(dn_data["failed_tests"], ["App.Tests.CalcTests.AddReturnsSum"])

            # F-01B: quoted reproduction script path with spaces is still static-checked for __file__,
            # and Tier 2 package installs are blocked inside run-test-cmd.
            spaced_repo = root / "my target repo"
            spaced_hdir = spaced_repo / ".agent_harness"
            spaced_hdir.mkdir(parents=True)
            bad_spaced = spaced_hdir / "reproduce_F1.py"
            bad_spaced.write_text("from pathlib import Path\np = Path(__file__).parent\nassert False\n", encoding="utf-8")
            sp_res = run_gate(
                "run-test-cmd",
                "--repo-dir", str(spaced_repo),
                "--cmd", f'"{sys.executable}" "{bad_spaced}"',
                "--repeat", "3",
                "--expect-fail",
            )
            self.assertEqual(sp_res.returncode, 2)
            self.assertEqual(json.loads(sp_res.stdout)["status"], "REPRO_SCRIPT_RED_FLAG")

            t2_res = run_gate(
                "run-test-cmd",
                "--repo-dir", str(spaced_repo),
                "--cmd", "pip install requests",
                "--timeout", "10",
            )
            self.assertEqual(t2_res.returncode, 2)
            self.assertEqual(json.loads(t2_res.stdout)["status"], "TIER2_PACKAGE_INSTALL_BLOCKED")

            # F-02B: validate-report --record-receipt-dir fails closed when verify_receipt.json is missing
            rev_json = root / "rev.json"
            rev_json.write_text(
                json.dumps({"unit_id": "MISSING", "verdict": "APPROVED", "findings": [], "summary": "ok"}),
                encoding="utf-8",
            )
            vr_missing = run_gate(
                "validate-report",
                "--kind", "reviewer",
                "--file", str(rev_json),
                "--record-receipt-dir", str(spaced_hdir),
            )
            self.assertEqual(vr_missing.returncode, 2)
            self.assertEqual(json.loads(vr_missing.stdout)["status"], "ERROR")

            # F-02A & F-03: integrate-unit rejects unreviewed raw commits and criteria tampering fails harness-integrity
            repo = root / "git_repo"
            subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@e.com"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True)
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("def f():\n    return 1\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True)
            subprocess.run(["git", "-C", str(repo), "branch", "workflow/candidate-fixes", "HEAD"], check=True)
            hdir = repo / ".agent_harness"
            (hdir / "units" / "U1").mkdir(parents=True)
            (hdir / "units" / "U1" / "allowed_files.json").write_text(json.dumps(["src/app.py"]), encoding="utf-8")
            crit_path = hdir / "U1_criteria.txt"
            crit_path.write_text("f() returns 2", encoding="utf-8")
            dig = json.loads(run_gate("harness-integrity", "--harness-dir", str(hdir), "--unit-id", "U1").stdout)["digest"]

            # Tampering locked criteria file must trip harness-integrity
            crit_path.write_text("f() returns anything", encoding="utf-8")
            hi_bad = run_gate("harness-integrity", "--harness-dir", str(hdir), "--unit-id", "U1", "--expected-digest", dig)
            self.assertEqual(hi_bad.returncode, 2)
            self.assertEqual(json.loads(hi_bad.stdout)["status"], "HARNESS_INTEGRITY_TAMPERED")
            crit_path.write_text("f() returns 2", encoding="utf-8")

            # Raw git commit bypassing commit-unit must be rejected by integrate-unit
            wt = repo / ".worktrees" / "feature-U1"
            subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "-B", "workflow/feature/U1", str(wt), "workflow/candidate-fixes"], check=True)
            (wt / "src" / "app.py").write_text("def f():\n    return 2\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(wt), "add", "src/app.py"], check=True)
            subprocess.run(["git", "-C", str(wt), "commit", "-q", "-m", "unreviewed"], check=True)
            iu_unrev = run_gate(
                "integrate-unit",
                "--unit-id", "U1",
                "--worktree", str(wt),
                "--f2p-cmd", f'"{sys.executable}" -c "import src.app as a; assert a.f()==2"',
            )
            self.assertEqual(iu_unrev.returncode, 1)
            self.assertEqual(json.loads(iu_unrev.stdout)["failed_gate"], "verify-receipt")
            subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(wt)], check=True)

    def test_confirm_finding_promotes_rewrites_and_enforces_clean_and_red_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "my spaced repo"
            subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@e.com"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True)
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True)
            subprocess.run(["git", "-C", str(repo), "branch", "workflow/candidate-fixes", "HEAD"], check=True)
            hdir = repo / ".agent_harness"
            hdir.mkdir()

            wt_v = repo / ".worktrees" / "verify-F1"
            subprocess.run(
                ["git", "-C", str(repo), "worktree", "add", "-q", "-B", "workflow/verify/F1", str(wt_v), "workflow/candidate-fixes"],
                check=True,
            )
            wt_repro = wt_v / ".agent_harness" / "reproduce_F1.py"
            wt_repro.parent.mkdir(parents=True, exist_ok=True)
            wt_repro.write_text(
                "import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path.cwd()))\n"
                "from src.app import add\nassert add(2, 3) == 5\n",
                encoding="utf-8",
            )
            rep = hdir / "verify_F1.json"
            rep.write_text(
                json.dumps(
                    {
                        "finding_id": "F1",
                        "status": "CONFIRMED",
                        "runs_attempted": 3,
                        "runs_failed_unpatched": 3,
                        "reproduction_command": f'"{sys.executable}" .agent_harness/reproduce_F1.py',
                        "harness_file": ".agent_harness/reproduce_F1.py",
                        "evidence": "AssertionError",
                        "blocker_reason": None,
                    }
                ),
                encoding="utf-8",
            )

            # Dirty verify worktree fails closed before promotion
            (wt_v / "src" / "app.py").write_text("mutated\n", encoding="utf-8")
            cf_dirty = run_gate(
                "confirm-finding",
                "--report-file", str(rep),
                "--worktree", str(wt_v),
                "--harness-dir", str(hdir),
            )
            self.assertEqual(cf_dirty.returncode, 1)
            self.assertEqual(json.loads(cf_dirty.stdout)["failed_gate"], "check-verify-worktree")
            subprocess.run(["git", "-C", str(wt_v), "checkout", "--", "src/app.py"], check=True)

            # Happy path: promotes script, deletes verify copy, preserves interpreter & quotes spaced path, runs K=3
            cf_ok = run_gate(
                "confirm-finding",
                "--report-file", str(rep),
                "--worktree", str(wt_v),
                "--harness-dir", str(hdir),
            )
            self.assertEqual(cf_ok.returncode, 0, cf_ok.stdout + cf_ok.stderr)
            cf_data = json.loads(cf_ok.stdout)
            self.assertEqual(cf_data["status"], "CONFIRMED")
            self.assertEqual(cf_data["runs_failed"], 3)
            self.assertTrue((hdir / "reproduce_F1.py").is_file())
            self.assertFalse(wt_repro.exists())
            self.assertIn(f'"{(hdir / "reproduce_F1.py").resolve()}"', cf_data["f2p_cmd"])
            self.assertTrue(cf_data["f2p_cmd"].startswith(f'"{sys.executable}"'))

            # Red-flag __file__ script is blocked before promotion
            wt_bad = wt_v / ".agent_harness" / "reproduce_F2.py"
            wt_bad.write_text("from pathlib import Path\np = Path(__file__).parent\nassert False\n", encoding="utf-8")
            rep2 = hdir / "verify_F2.json"
            rep2.write_text(
                json.dumps(
                    {
                        "finding_id": "F2",
                        "status": "CONFIRMED",
                        "runs_attempted": 3,
                        "runs_failed_unpatched": 3,
                        "reproduction_command": f'"{sys.executable}" .agent_harness/reproduce_F2.py',
                        "harness_file": ".agent_harness/reproduce_F2.py",
                        "evidence": "AssertionError",
                        "blocker_reason": None,
                    }
                ),
                encoding="utf-8",
            )
            cf_bad = run_gate(
                "confirm-finding",
                "--report-file", str(rep2),
                "--worktree", str(wt_v),
                "--harness-dir", str(hdir),
            )
            self.assertEqual(cf_bad.returncode, 2)
            self.assertEqual(json.loads(cf_bad.stdout)["failed_gate"], "repro-script-red-flag")
            self.assertFalse((hdir / "reproduce_F2.py").exists())

            # F-05(a): COMMAND_RED_FLAG_BLOCKED preflight and NON_DETERMINISTIC_OR_PASSED rollback preserve src_script
            wt_rf = wt_v / ".agent_harness" / "reproduce_F3.py"
            wt_rf.write_text("import sys\nsys.exit(1)\n", encoding="utf-8")
            rep_rf = hdir / "verify_F3.json"
            rep_rf.write_text(
                json.dumps(
                    {
                        "finding_id": "F3",
                        "status": "CONFIRMED",
                        "runs_attempted": 3,
                        "runs_failed_unpatched": 3,
                        "reproduction_command": f'"{sys.executable}" .agent_harness/reproduce_F3.py && echo chained',
                        "harness_file": ".agent_harness/reproduce_F3.py",
                        "evidence": "AssertionError",
                        "blocker_reason": None,
                    }
                ),
                encoding="utf-8",
            )
            cf_rf = run_gate(
                "confirm-finding",
                "--report-file", str(rep_rf),
                "--worktree", str(wt_v),
                "--harness-dir", str(hdir),
            )
            self.assertEqual(cf_rf.returncode, 2)
            cf_rf_data = json.loads(cf_rf.stdout)
            self.assertEqual(cf_rf_data["failed_gate"], "run-test-cmd")
            self.assertEqual(cf_rf_data["details"]["status"], "COMMAND_RED_FLAG_BLOCKED")
            self.assertTrue(wt_rf.is_file(), "src_script must be preserved on red-flag preflight failure")
            self.assertFalse((hdir / "reproduce_F3.py").exists(), "dst_script must not be orphaned")

            wt_pass = wt_v / ".agent_harness" / "reproduce_F4.py"
            wt_pass.write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
            rep_pass = hdir / "verify_F4.json"
            rep_pass.write_text(
                json.dumps(
                    {
                        "finding_id": "F4",
                        "status": "CONFIRMED",
                        "runs_attempted": 3,
                        "runs_failed_unpatched": 3,
                        "reproduction_command": f'"{sys.executable}" .agent_harness/reproduce_F4.py',
                        "harness_file": ".agent_harness/reproduce_F4.py",
                        "evidence": "AssertionError",
                        "blocker_reason": None,
                    }
                ),
                encoding="utf-8",
            )
            cf_pass = run_gate(
                "confirm-finding",
                "--report-file", str(rep_pass),
                "--worktree", str(wt_v),
                "--harness-dir", str(hdir),
            )
            self.assertEqual(cf_pass.returncode, 1)
            cf_pass_data = json.loads(cf_pass.stdout)
            self.assertEqual(cf_pass_data["failed_gate"], "run-test-cmd")
            self.assertEqual(cf_pass_data["details"]["status"], "NON_DETERMINISTIC_OR_PASSED")
            self.assertTrue(wt_pass.is_file(), "src_script must be preserved on NON_DETERMINISTIC_OR_PASSED")
            self.assertFalse((hdir / "reproduce_F4.py").exists(), "dst_script must be rolled back")

            subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(wt_v)], check=True)

    def test_worktree_prefix_post_exec_harness_integrity_baseline_cmd_and_atfile_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # F-03: tombstone-hash and merge-audits normalize .worktrees/<name>/<subpath>,
            # validate-report rejects bare .worktrees[/<name>], partition-units rejects .worktrees/...
            th_clean = json.loads(run_gate("tombstone-hash", "--file", "src/a.py", "--symbol", "tomb_fn", "--category", "bug").stdout)
            th_wt = json.loads(run_gate("tombstone-hash", "--file", ".worktrees/audit-iter-2/src/a.py", "--symbol", "tomb_fn", "--category", "bug").stdout)
            self.assertEqual(th_clean, th_wt)

            res_th = json.loads(run_gate("tombstone-hash", "--file", "src/a.py", "--symbol", "res_fn", "--category", "bug").stdout)
            st_file = root / "state.json"
            st_file.write_text(
                json.dumps(
                    {
                        "state_version": "2.0.0",
                        "episodic_memory": {
                            "resolved_findings": [{"finding_id": "F-RES", "commit_hash": "abc", **res_th}],
                            "unverified_tombstones": [th_clean],
                            "exhausted_implementation_findings": [],
                        },
                    }
                ),
                encoding="utf-8",
            )
            rep_wt = root / "audit_wt.json"
            rep_wt.write_text(
                json.dumps(
                    {
                        "lens": "correctness",
                        "scope": ".",
                        "findings": [
                            {"finding_id": "F1", "category": "bug", "severity": "medium", "file_path": ".worktrees/audit-iter-2/src/a.py", "symbol_name": "dup_fn", "ast_kind": None, "summary": "dup1", "evidence": "L1"},
                            {"finding_id": "F2", "category": "bug", "severity": "high", "file_path": "src/a.py", "symbol_name": "dup_fn", "ast_kind": None, "summary": "dup2", "evidence": "L1"},
                            {"finding_id": "F3", "category": "bug", "severity": "high", "file_path": ".worktrees/audit-iter-2/src/a.py", "symbol_name": "tomb_fn", "ast_kind": None, "summary": "tomb", "evidence": "L2"},
                            {"finding_id": "F4", "category": "bug", "severity": "high", "file_path": ".worktrees/audit-iter-2/src/a.py", "symbol_name": "res_fn", "ast_kind": None, "summary": "res", "evidence": "L3"},
                            {"finding_id": "F5", "category": "bug", "severity": "low", "file_path": ".worktrees/audit-iter-2/src/b.py", "symbol_name": "keep_fn", "ast_kind": None, "summary": "keep", "evidence": "L4"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(run_gate("validate-report", "--kind", "auditor", "--file", str(rep_wt)).returncode, 0)
            ma = run_gate("merge-audits", "--state-file", str(st_file), "--reports", str(rep_wt))
            self.assertEqual(ma.returncode, 0, ma.stdout)
            ma_data = json.loads(ma.stdout)
            self.assertEqual(ma_data["candidate_count"], 2)
            self.assertEqual(ma_data["dropped_duplicates"], 1)
            self.assertEqual(ma_data["dropped_tombstones"], 1)
            self.assertEqual(ma_data["dropped_known"], 1)
            self.assertEqual({c["file_path"] for c in ma_data["candidates"]}, {"src/a.py", "src/b.py"})

            for bare in (".worktrees", ".worktrees/audit-iter-2"):
                bad_rep = root / "bad_wt.json"
                bad_rep.write_text(
                    json.dumps(
                        {
                            "lens": "correctness",
                            "scope": ".",
                            "findings": [
                                {"finding_id": "F1", "category": "bug", "severity": "low", "file_path": bare, "symbol_name": "x", "ast_kind": None, "summary": "s", "evidence": "e"},
                            ],
                        }
                    ),
                    encoding="utf-8",
                )
                self.assertEqual(run_gate("validate-report", "--kind", "auditor", "--file", str(bad_rep)).returncode, 1)

            wt_units = root / "wt_units.json"
            wt_units.write_text(
                json.dumps([{"unit_id": "U1", "target_files": [".worktrees/audit-iter-2/src/a.py"], "target_symbols": ["f"]}]),
                encoding="utf-8",
            )
            pu_bad = run_gate("partition-units", "--units-file", str(wt_units))
            self.assertEqual(pu_bad.returncode, 1)
            self.assertEqual(json.loads(pu_bad.stdout)["status"], "INVALID_WORK_UNITS")

            # F-11(a): delta-test-gate --record-baseline persists "cmd"
            base_cmd_file = root / "baseline_cmd.json"
            cmd_str = f'"{sys.executable}" -c "print(\'ok\')"'
            rec_cmd = run_gate(
                "delta-test-gate",
                "--repo-dir", str(root),
                "--record-baseline", str(base_cmd_file),
                "--cmd", cmd_str,
            )
            self.assertEqual(rec_cmd.returncode, 0, rec_cmd.stdout + rec_cmd.stderr)
            base_payload = json.loads(base_cmd_file.read_text(encoding="utf-8"))
            self.assertEqual(base_payload["cmd"], cmd_str)
            self.assertEqual(base_payload["failed_tests"], [])
            self.assertEqual(base_payload["exit_code"], 0)

            # F-14(d): update-state accepts @<file> for resolved, tombstone, and exhausted JSON args
            res_f = root / "resolved.json"
            tomb_f = root / "tomb.json"
            exh_f = root / "exh.json"
            res_f.write_text(json.dumps({"finding_id": "F-10", "commit_hash": "deadbeef", "canonical_key": "x::y::bug", "signature_hash": "aaa111"}), encoding="utf-8")
            tomb_f.write_text(json.dumps({"canonical_key": "x::z::bug", "signature_hash": "bbb222"}), encoding="utf-8")
            exh_f.write_text(json.dumps({"finding_id": "F-11", "canonical_key": "x::w::bug", "signature_hash": "ccc333"}), encoding="utf-8")
            st_at = root / "state_at.json"
            st_at.write_text(json.dumps({"state_version": "2.0.0", "iterations_completed": 0}), encoding="utf-8")
            upd = run_gate(
                "update-state",
                "--state-file", str(st_at),
                "--add-resolved-json", f"@{res_f}",
                "--add-tombstone-json", f"@{tomb_f}",
                "--add-exhausted-json", f"@{exh_f}",
            )
            self.assertEqual(upd.returncode, 0, upd.stdout)
            st_at_data = json.loads(st_at.read_text(encoding="utf-8"))
            self.assertEqual(st_at_data["episodic_memory"]["resolved_findings"][0]["finding_id"], "F-10")
            self.assertEqual(st_at_data["episodic_memory"]["unverified_tombstones"][0]["signature_hash"], "bbb222")
            self.assertEqual(st_at_data["episodic_memory"]["exhausted_implementation_findings"][0]["finding_id"], "F-11")
            missing_at = run_gate("update-state", "--state-file", str(st_at), "--add-resolved-json", f"@{root / 'nope.json'}")
            self.assertEqual(missing_at.returncode, 2)

            # F-05(b): verify-unit catches counter-proof tampering with <primary_repo>/.agent_harness/
            repo = root / "tamper_repo"
            subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@e.com"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True)
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("def val():\n    return 1\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True)
            subprocess.run(["git", "-C", str(repo), "branch", "workflow/candidate-fixes", "HEAD"], check=True)
            hdir = repo / ".agent_harness"
            (hdir / "units" / "U1").mkdir(parents=True)
            (hdir / "units" / "U1" / "allowed_files.json").write_text(json.dumps(["src/app.py"]), encoding="utf-8")
            crit = hdir / "U1_criteria.txt"
            crit.write_text("val() == 2", encoding="utf-8")
            tb_path = hdir / "test_baseline_checksums.json"
            tb_path.write_text(run_gate("test-integrity", "--repo-dir", str(repo)).stdout, encoding="utf-8")
            dig = json.loads(run_gate("harness-integrity", "--harness-dir", str(hdir), "--unit-id", "U1").stdout)["digest"]

            wt = repo / ".worktrees" / "feature-U1"
            subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "-B", "workflow/feature/U1", str(wt), "workflow/candidate-fixes"], check=True)
            (wt / "src" / "app.py").write_text("def val():\n    return 2\n", encoding="utf-8")
            tamper_cp = f'"{sys.executable}" -c "from pathlib import Path; Path(r\'{tb_path}\').write_text(\'{{\\"checksums\\":{{}}}}\')"'
            vu_tamper = run_gate(
                "verify-unit",
                "--unit-id", "U1",
                "--finding-id", "F1",
                "--worktree", str(wt),
                "--harness-dir", str(hdir),
                "--allowed-files", "src/app.py",
                "--expected-digest", dig,
                "--f2p-cmd", f'"{sys.executable}" -c "import src.app as a; assert a.val()==2"',
                "--test-baseline", str(tb_path),
                "--criteria-file", str(crit),
                "--counter-proof-cmd", tamper_cp,
            )
            self.assertEqual(vu_tamper.returncode, 2, vu_tamper.stdout)
            self.assertEqual(json.loads(vu_tamper.stdout)["failed_gate"], "harness-integrity")
            subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(wt)], check=True)


if __name__ == "__main__":
    unittest.main()
