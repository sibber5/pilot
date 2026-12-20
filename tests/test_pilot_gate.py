import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PILOT_GATE = REPO_ROOT / "skills" / "audit-and-fix" / "scripts" / "pilot_gate.py"


def run_gate(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(PILOT_GATE), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


class TestPilotGate(unittest.TestCase):
    def test_tc_routing(self) -> None:
        low = run_gate("tc", "--files", "1", "--symbols", "1", "--depth", "1", "--coupling", "0.2")
        self.assertEqual(low.returncode, 0, low.stderr)
        data = json.loads(low.stdout)
        self.assertEqual(data["route"], "DIRECT_IMPLEMENTATION")
        self.assertFalse(data["requires_planning"])

        high = run_gate("tc", "--files", "3", "--symbols", "4", "--depth", "2", "--coupling", "0.8")
        self.assertEqual(high.returncode, 0, high.stderr)
        data = json.loads(high.stdout)
        self.assertEqual(data["route"], "PLANNER_DAG")
        self.assertTrue(data["requires_planning"])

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

    def test_check_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "cand.diff"
            d.write_text(
                "diff --git a/src/app.py b/src/app.py\n"
                "--- a/src/app.py\n+++ b/src/app.py\n@@ -1 +1 @@\n-x=1\n+x=2\n"
                "diff --git a/.agent_harness/reproduce_1.py b/.agent_harness/reproduce_1.py\n"
                "--- /dev/null\n+++ b/.agent_harness/reproduce_1.py\n@@ -0,0 +1 @@\n+assert True\n",
                encoding="utf-8",
            )
            ok = run_gate("check-boundary", "--diff-file", str(d), "--allowed-files", "src/app.py")
            self.assertEqual(ok.returncode, 0, ok.stdout)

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

    def test_test_integrity_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            tdir = repo / "tests"
            tdir.mkdir()
            tf = tdir / "test_sample.py"
            tf.write_text("def test_ok():\n    assert True\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)

            snap = run_gate("test-integrity", "--repo-dir", str(repo))
            self.assertEqual(snap.returncode, 0, snap.stderr)
            snap_file = repo / "baseline.json"
            snap_file.write_text(snap.stdout, encoding="utf-8")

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

            # Build oversized legacy v1 state (> 256 KB)
            state_file.write_text(
                json.dumps(
                    {
                        "iteration_completed": 2,
                        "active_git_head": "abc",
                        "patch_history": ["111", h1, "222", "333"],
                        "cumulative_resolved_findings": [{"finding_id": f"F-{i}", "commit_hash": "deadbeef", "raw_diff": "x" * 2000} for i in range(150)],
                        "unverified_tombstones": [t1],
                        "historical_execution_digests": ["log-entry-" + ("y" * 5000) for _ in range(5)],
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


if __name__ == "__main__":
    unittest.main()
