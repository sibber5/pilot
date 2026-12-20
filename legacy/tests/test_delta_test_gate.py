import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DECISION_ENGINE_PATH = REPO_ROOT / "skills" / "verify-and-fix" / "scripts" / "decision_engine.py"

_SPEC = importlib.util.spec_from_file_location("decision_engine_delta_test_gate", str(DECISION_ENGINE_PATH))
assert _SPEC is not None and _SPEC.loader is not None
de = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(de)


def _run_cli(args, cwd=None, stdin_text=None, timeout=30):
    return subprocess.run(
        [sys.executable, str(DECISION_ENGINE_PATH), *args],
        cwd=str(cwd or REPO_ROOT),
        input=stdin_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform.startswith("win"):
        proc = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        return str(pid) in (proc.stdout or "")
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


class TestDeltaRegressionLogic(unittest.TestCase):
    """Core delta regression gating invariants."""

    def test_two_preexisting_failures_zero_new_regressions_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            harness = root / ".agent_harness"
            harness.mkdir()

            baseline_file = harness / "baseline_failures.json"
            baseline_file.write_text(
                json.dumps(
                    {
                        "framework": "pytest",
                        "failed_tests": [
                            "tests/test_legacy_env.py::test_requires_vpn",
                            "tests/test_legacy_env.py::test_stale_cert",
                        ],
                    }
                ),
                encoding="utf-8",
            )

            post_log = harness / "post_patch_test_run.log"
            post_log.write_text(
                "============================= test session starts ==============================\n"
                "collected 12 items\n"
                "=========================== short test summary info ============================\n"
                "FAILED tests/test_legacy_env.py::test_requires_vpn - ConnectionError: offline\n"
                "FAILED tests/test_legacy_env.py::test_stale_cert - ssl.SSLError: expired\n"
                "2 failed, 10 passed in 0.42s\n",
                encoding="utf-8",
            )

            proc = _run_cli(
                [
                    "delta-test-gate",
                    "--baseline-failures",
                    str(baseline_file),
                    "--current-test-log",
                    str(post_log),
                    "--test-framework",
                    "pytest",
                ],
                cwd=root,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["status"], "STATUS_DELTA_REGRESSION_PASS")
            self.assertTrue(out["passed"])
            self.assertEqual(out["new_regression_count"], 0)
            self.assertEqual(out["new_regressions"], [])
            self.assertEqual(
                out["preexisting_failures_remaining"],
                [
                    "tests/test_legacy_env.py::test_requires_vpn",
                    "tests/test_legacy_env.py::test_stale_cert",
                ],
            )
            self.assertEqual(out["fixed_preexisting_failures"], [])

    def test_new_regression_detected_alongside_preexisting_failures_exits_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline_file = root / "baseline.json"
            baseline_file.write_text(
                json.dumps(
                    [
                        "tests/test_legacy.py::test_old_a",
                        "tests/test_legacy.py::test_old_b",
                    ]
                ),
                encoding="utf-8",
            )
            post_log = root / "post.log"
            post_log.write_text(
                "=========================== short test summary info ============================\n"
                "FAILED tests/test_legacy.py::test_old_a - AssertionError\n"
                "FAILED tests/test_legacy.py::test_old_b - AssertionError\n"
                "FAILED tests/test_auth.py::TestAuth::test_token_refresh - ValueError: bad exp\n"
                "3 failed, 20 passed in 0.80s\n",
                encoding="utf-8",
            )

            proc = _run_cli(
                [
                    "delta-test-gate",
                    "--baseline-failures",
                    str(baseline_file),
                    "--current-test-log",
                    str(post_log),
                    "--test-framework",
                    "auto",
                ]
            )
            self.assertEqual(proc.returncode, 1, msg=proc.stdout + proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["status"], "NEW_REGRESSIONS_DETECTED")
            self.assertFalse(out["passed"])
            self.assertEqual(out["framework"], "pytest")
            self.assertEqual(out["new_regressions"], ["tests/test_auth.py::TestAuth::test_token_refresh"])
            self.assertEqual(out["new_regression_count"], 1)
            self.assertEqual(
                out["preexisting_failures_remaining"],
                ["tests/test_legacy.py::test_old_a", "tests/test_legacy.py::test_old_b"],
            )

    def test_preexisting_failure_fixed_populates_fixed_preexisting_failures(self):
        res = de.evaluate_delta_test_gate(
            baseline_failures=[
                "tests/test_a.py::test_bug_1",
                "tests/test_a.py::test_flaky_2",
            ],
            current_log_text=(
                "=========================== short test summary info ============================\n"
                "FAILED tests/test_a.py::test_flaky_2 - TimeoutError\n"
                "1 failed, 9 passed in 0.25s\n"
            ),
            framework="pytest",
        )
        self.assertEqual(res["status"], "STATUS_DELTA_REGRESSION_PASS")
        self.assertTrue(res["passed"])
        self.assertEqual(res["new_regressions"], [])
        self.assertEqual(res["preexisting_failures_remaining"], ["tests/test_a.py::test_flaky_2"])
        self.assertEqual(res["fixed_preexisting_failures"], ["tests/test_a.py::test_bug_1"])

    def test_baseline_log_direct_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            b_log = root / "base.log"
            c_log = root / "curr.log"
            b_log.write_text(
                "--- FAIL: TestLegacy (0.00s)\nFAIL\texample.com/pkg\t0.010s\n",
                encoding="utf-8",
            )
            c_log.write_text(
                "--- FAIL: TestLegacy (0.00s)\n"
                "    --- FAIL: TestAuth/expired (0.01s)\n"
                "--- FAIL: TestAuth (0.01s)\n"
                "FAIL\texample.com/pkg\t0.020s\n",
                encoding="utf-8",
            )
            proc = _run_cli(
                [
                    "delta-test-gate",
                    "--baseline-log",
                    str(b_log),
                    "--current-test-log",
                    str(c_log),
                    "--test-framework",
                    "auto",
                ]
            )
            self.assertEqual(proc.returncode, 1)
            out = json.loads(proc.stdout)
            self.assertEqual(out["status"], "NEW_REGRESSIONS_DETECTED")
            self.assertEqual(out["framework"], "go")
            self.assertEqual(
                out["new_regressions"],
                ["example.com/pkg::TestAuth", "example.com/pkg::TestAuth/expired"],
            )


class TestMultiFrameworkTestLogParsing(unittest.TestCase):
    """Multi-framework parsers, auto-detection, ANSI stripping, CRLF, Unicode, deduplication."""

    def test_pytest_ansi_crlf_unicode_parameterized_and_dedup(self):
        log = (
            "\x1b[1m============================= test session starts ==============================\x1b[0m\r\n"
            "tests/test_i18n.py::TestFmt::test_café[case 1 - α] \x1b[31mFAILED\x1b[0m [ 50%]\r\n"
            "tests/test_setup.py::test_db \x1b[31mERROR\x1b[0m [100%]\r\n"
            "\x1b[36m=========================== short test summary info ============================\x1b[0m\r\n"
            "\x1b[31mFAILED\x1b[0m tests/test_i18n.py::TestFmt::test_café[case 1 - α] - AssertionError: mismatch\r\n"
            "\x1b[31mERROR\x1b[0m tests/test_setup.py::test_db - RuntimeError: conn refused\r\n"
            "1 failed, 1 error in 0.14s\r\n"
        )
        parsed = de.parse_test_failures(log, framework="auto")
        self.assertEqual(parsed["detected_framework"], "pytest")
        self.assertEqual(parsed["harness_errors"], [])
        self.assertEqual(
            parsed["failed_tests"],
            [
                "tests/test_i18n.py::TestFmt::test_café[case 1 - α]",
                "tests/test_setup.py::test_db",
            ],
        )

    def test_unittest_verbose_and_detail_dedup_and_subtests(self):
        log = (
            "test_alpha (tests.test_calc.TestCalc.test_alpha) ... FAIL\r\n"
            "test_beta (tests.test_calc.TestCalc.test_beta) ... ERROR\r\n"
            "test_ok (tests.test_calc.TestCalc.test_ok) ... ok\r\n"
            "======================================================================\r\n"
            "FAIL: test_alpha (tests.test_calc.TestCalc.test_alpha)\r\n"
            "----------------------------------------------------------------------\r\n"
            "AssertionError: 1 != 2\r\n"
            "======================================================================\r\n"
            "ERROR: test_beta (tests.test_calc.TestCalc.test_beta)\r\n"
            "----------------------------------------------------------------------\r\n"
            "ZeroDivisionError: division by zero\r\n"
            "======================================================================\r\n"
            "FAIL: test_param (tests.test_calc.TestCalc.test_param) (x=42)\r\n"
            "----------------------------------------------------------------------\r\n"
            "Ran 4 tests in 0.005s\r\n"
            "FAILED (failures=2, errors=1)\r\n"
        )
        parsed = de.parse_test_failures(log, framework="auto")
        self.assertEqual(parsed["detected_framework"], "unittest")
        self.assertEqual(parsed["harness_errors"], [])
        self.assertEqual(
            parsed["failed_tests"],
            [
                "test_alpha (tests.test_calc.TestCalc.test_alpha)",
                "test_beta (tests.test_calc.TestCalc.test_beta)",
                "test_param (tests.test_calc.TestCalc.test_param) (x=42)",
            ],
        )

    def test_jest_verbose_tree_and_bullet_dedup(self):
        log = (
            "\x1b[41m FAIL \x1b[0m src/auth.test.ts\r\n"
            "  AuthService\r\n"
            "    login\r\n"
            "      ✓ accepts valid token (2 ms)\r\n"
            "      ✕ rejects expired token (5 ms)\r\n"
            "      × handles café unicode (3 ms)\r\n"
            "\r\n"
            "  ● AuthService › login › rejects expired token\r\n"
            "    expect(received).toBe(expected)\r\n"
            "  ● AuthService › login › handles café unicode\r\n"
            "    expect(received).toEqual(expected)\r\n"
            "\r\n"
            "Test Suites: 1 failed, 1 total\r\n"
            "Tests:       2 failed, 1 passed, 3 total\r\n"
        )
        parsed = de.parse_test_failures(log, framework="auto")
        self.assertEqual(parsed["detected_framework"], "jest")
        self.assertEqual(parsed["harness_errors"], [])
        self.assertEqual(
            parsed["failed_tests"],
            [
                "src/auth.test.ts › AuthService › login › handles café unicode",
                "src/auth.test.ts › AuthService › login › rejects expired token",
            ],
        )

    def test_vitest_tree_and_failed_summary_dedup(self):
        log = (
            " RUN  v2.1.0 /repo\r\n"
            " ❯ src/math.test.ts (2 tests | 1 failed) 12ms\r\n"
            "   ❯ Math (2)\r\n"
            "     ✓ adds numbers 1ms\r\n"
            "     × divides by zero 4ms\r\n"
            "\r\n"
            "⎯⎯⎯⎯⎯⎯⎯ Failed Tests 1 ⎯⎯⎯⎯⎯⎯⎯\r\n"
            " FAIL  src/math.test.ts > Math > divides by zero\r\n"
            "AssertionError: expected Infinity to be 0\r\n"
            " Test Files  1 failed (1)\r\n"
        )
        parsed = de.parse_test_failures(log, framework="auto")
        self.assertEqual(parsed["detected_framework"], "vitest")
        self.assertEqual(parsed["harness_errors"], [])
        self.assertEqual(
            parsed["failed_tests"],
            ["src/math.test.ts > Math > divides by zero"],
        )

    def test_dotnet_xunit_nunit_mstest_and_summary_ignored(self):
        log = (
            "Starting test execution, please wait...\r\n"
            "A total of 1 test files matched the specified pattern.\r\n"
            "[xUnit.net 00:00:00.14]     MyApp.Tests.AuthTests.ExpiredToken_IsRejected [FAIL]\r\n"
            "  Failed MyApp.Tests.AuthTests.ExpiredToken_IsRejected [14 ms]\r\n"
            "  Failed MyApp.Tests.MathTests.Divide(a: 10, b: 0) [< 1 ms]\r\n"
            "  Failed MyApp.Tests.UnicodeTests.Café_Works [2 s]\r\n"
            "\r\n"
            "Failed!  - Failed:     3, Passed:    10, Skipped:     0, Total:    13, Duration: 2 s - MyApp.Tests.dll (net8.0)\r\n"
        )
        parsed = de.parse_test_failures(log, framework="auto")
        self.assertEqual(parsed["detected_framework"], "dotnet")
        self.assertEqual(parsed["harness_errors"], [])
        self.assertEqual(
            parsed["failed_tests"],
            [
                "MyApp.Tests.AuthTests.ExpiredToken_IsRejected",
                "MyApp.Tests.MathTests.Divide(a: 10, b: 0)",
                "MyApp.Tests.UnicodeTests.Café_Works",
            ],
        )

    def test_cargo_inline_should_panic_doctest_and_failures_block_dedup(self):
        log = (
            "running 3 tests\n"
            "test auth::tests::ok_case ... ok\n"
            "test auth::tests::rejects_expired ... FAILED\n"
            "test math::tests::overflow - should panic ... FAILED\n"
            "\n"
            "failures:\n"
            "\n"
            "---- auth::tests::rejects_expired stdout ----\n"
            "thread 'auth::tests::rejects_expired' panicked at 'assertion failed'\n"
            "\n"
            "failures:\n"
            "    auth::tests::rejects_expired\n"
            "    math::tests::overflow\n"
            "    parser::tests::only_in_summary\n"
            "\n"
            "test result: FAILED. 1 passed; 3 failed; 0 ignored; 0 measured; 0 filtered out\n"
        )
        parsed = de.parse_test_failures(log, framework="auto")
        self.assertEqual(parsed["detected_framework"], "cargo")
        self.assertEqual(parsed["harness_errors"], [])
        self.assertEqual(
            parsed["failed_tests"],
            [
                "auth::tests::rejects_expired",
                "math::tests::overflow",
                "parser::tests::only_in_summary",
            ],
        )

    def test_go_subtests_delta_catches_new_subtest_regression(self):
        base_log = (
            "=== RUN   TestRouter\n"
            "=== RUN   TestRouter/legacy_route\n"
            "    --- FAIL: TestRouter/legacy_route (0.00s)\n"
            "--- FAIL: TestRouter (0.01s)\n"
            "FAIL\tgithub.com/acme/svc/router\t0.015s\n"
        )
        post_log = (
            "=== RUN   TestRouter\n"
            "=== RUN   TestRouter/legacy_route\n"
            "    --- FAIL: TestRouter/legacy_route (0.00s)\n"
            "=== RUN   TestRouter/new_broken_route\n"
            "    --- FAIL: TestRouter/new_broken_route (0.01s)\n"
            "--- FAIL: TestRouter (0.02s)\n"
            "FAIL\tgithub.com/acme/svc/router\t0.025s\n"
        )
        res = de.evaluate_delta_test_gate(
            baseline_log_text=base_log,
            current_log_text=post_log,
            framework="auto",
        )
        self.assertEqual(res["framework"], "go")
        self.assertEqual(res["status"], "NEW_REGRESSIONS_DETECTED")
        self.assertEqual(
            res["new_regressions"],
            ["github.com/acme/svc/router::TestRouter/new_broken_route"],
        )


class TestDeltaGateFailClosedInvariants(unittest.TestCase):
    """Fail-closed guarantees on build/collection crashes, vacuous non-zero exits, and bad baselines."""

    def test_fatal_harness_and_build_crashes_fail_closed_across_all_frameworks(self):
        crash_cases = [
            ("pytest", "ERROR collecting tests/test_broken.py\nSyntaxError: invalid syntax\n"),
            ("unittest", "ERROR: test_broken (unittest.loader._FailedTest.test_broken)\nImportError: bad\n"),
            ("jest", "FAIL src/app.test.ts\n  ● Test suite failed to run\n    Cannot find module './missing'\n"),
            ("vitest", " FAIL  src/app.test.ts [ src/app.test.ts ]\nError: Failed to load url ./missing\n"),
            ("dotnet", "Program.cs(10,5): error CS1002: ; expected\nBuild FAILED.\n"),
            ("cargo", "error[E0425]: cannot find value `x` in this scope\nerror: could not compile `demo`\n"),
            ("go", "FAIL\tgithub.com/acme/pkg [build failed]\n"),
        ]
        for fw, log_text in crash_cases:
            with self.subTest(framework=fw):
                res = de.evaluate_delta_test_gate(
                    baseline_failures=[],
                    current_log_text=log_text,
                    framework=fw,
                )
                self.assertEqual(res["status"], "TEST_HARNESS_ERROR", msg=f"{fw}: {res}")
                self.assertFalse(res["passed"])
                self.assertGreaterEqual(len(res.get("harness_errors", [])), 1)

    def test_nonzero_exit_code_with_zero_parsed_failures_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            b_file = root / "baseline.json"
            b_file.write_text(json.dumps({"failed_tests": []}), encoding="utf-8")
            log_file = root / "crash.log"
            log_file.write_text("Segmentation fault (core dumped)\n", encoding="utf-8")

            proc = _run_cli(
                [
                    "delta-test-gate",
                    "--baseline-failures",
                    str(b_file),
                    "--current-test-log",
                    str(log_file),
                    "--current-exit-code",
                    "139",
                    "--test-framework",
                    "auto",
                ]
            )
            self.assertEqual(proc.returncode, 2, msg=proc.stdout + proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["status"], "TEST_HARNESS_ERROR")
            self.assertFalse(out["passed"])

    def test_truncated_runner_failure_summary_without_exit_code_fails_closed(self):
        res = de.evaluate_delta_test_gate(
            baseline_failures=[],
            current_log_text="2 failed, 5 passed in 0.15s\n",
            framework="pytest",
        )
        self.assertEqual(res["status"], "TEST_HARNESS_ERROR")
        self.assertFalse(res["passed"])

    def test_empty_log_without_exit_code_fails_closed_but_exit_0_passes(self):
        res_unknown = de.evaluate_delta_test_gate(
            baseline_failures=[],
            current_log_text="   \n",
            current_exit_code=None,
            framework="auto",
        )
        self.assertEqual(res_unknown["status"], "TEST_HARNESS_ERROR")

        res_ok = de.evaluate_delta_test_gate(
            baseline_failures=[],
            current_log_text="   \n",
            current_exit_code=0,
            framework="auto",
        )
        self.assertEqual(res_ok["status"], "STATUS_DELTA_REGRESSION_PASS")

    def test_missing_or_corrupt_baseline_json_fails_closed_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good_log = root / "ok.log"
            good_log.write_text("5 passed in 0.10s\n", encoding="utf-8")

            # Missing baseline file
            p_missing = _run_cli(
                [
                    "delta-test-gate",
                    "--baseline-failures",
                    str(root / "does_not_exist.json"),
                    "--current-test-log",
                    str(good_log),
                ]
            )
            self.assertEqual(p_missing.returncode, 2)
            self.assertEqual(json.loads(p_missing.stdout)["status"], "ERROR")

            # Malformed JSON / wrong schemas
            for name, content in [
                ("bad.json", "{not valid json"),
                ("missing_key.json", "{}"),
                ("bad_type.json", '{"failed_tests": "not-a-list"}'),
                ("non_str_elem.json", "[123]"),
            ]:
                bf = root / name
                bf.write_text(content, encoding="utf-8")
                proc = _run_cli(
                    [
                        "delta-test-gate",
                        "--baseline-failures",
                        str(bf),
                        "--current-test-log",
                        str(good_log),
                    ]
                )
                self.assertEqual(proc.returncode, 2, msg=f"{name}: {proc.stdout}")
                self.assertEqual(json.loads(proc.stdout)["status"], "ERROR")


class TestBaselineRecordingAndTimeoutGuards(unittest.TestCase):
    """End-to-end --record-baseline round-trip, live --cmd execution, and process-tree timeout kills."""

    def test_default_timeout_constant_and_invalid_timeout_rejected(self):
        self.assertEqual(de.DEFAULT_TEST_TIMEOUT_SECONDS, 120)
        for bad_t in (0, -5, float("nan"), float("inf"), True):
            res = de.run_command_with_timeout("echo hi", timeout_seconds=bad_t)
            self.assertEqual(res["status"], "ERROR")

    def test_record_baseline_and_live_cmd_round_trip_with_unittest_suite(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "app.py").write_text(
                "def add(a, b):\n    return a + b\n\n"
                "def sub(a, b):\n    return a + b  # bug\n",
                encoding="utf-8",
            )
            (repo / "test_app.py").write_text(
                "import unittest\n"
                "import app\n\n"
                "class TestApp(unittest.TestCase):\n"
                "    def test_preexisting_env_1(self):\n"
                "        self.fail('preexisting env failure 1')\n"
                "    def test_preexisting_env_2(self):\n"
                "        self.fail('preexisting env failure 2')\n"
                "    def test_add_passes(self):\n"
                "        self.assertEqual(app.add(2, 3), 5)\n"
                "    def test_sub_target_bug(self):\n"
                "        self.assertEqual(app.sub(5, 2), 3)\n",
                encoding="utf-8",
            )

            baseline_json = repo / ".agent_harness" / "baseline_failures.json"
            test_cmd = f'"{sys.executable}" -B -m unittest discover -s . -v'

            # 1. Record baseline (3 pre-existing failures: 2 legacy + 1 target bug)
            p_rec = _run_cli(
                [
                    "delta-test-gate",
                    "--record-baseline",
                    str(baseline_json),
                    "--cmd",
                    test_cmd,
                    "--repo-dir",
                    str(repo),
                    "--timeout",
                    "30",
                    "--test-framework",
                    "auto",
                ]
            )
            self.assertEqual(p_rec.returncode, 0, msg=p_rec.stdout + p_rec.stderr)
            rec_out = json.loads(p_rec.stdout)
            self.assertEqual(rec_out["status"], "BASELINE_RECORDED")
            self.assertEqual(rec_out["framework"], "unittest")
            self.assertEqual(rec_out["failure_count"], 3)
            self.assertTrue(baseline_json.is_file())

            # 2. Apply valid patch fixing sub() without breaking anything else -> PASS (exit 0)
            (repo / "app.py").write_text(
                "def add(a, b):\n    return a + b\n\n"
                "def sub(a, b):\n    return a - b\n",
                encoding="utf-8",
            )
            saved_log = repo / ".agent_harness" / "post_patch_test_run.log"
            p_pass = _run_cli(
                [
                    "delta-test-gate",
                    "--baseline-failures",
                    str(baseline_json),
                    "--cmd",
                    test_cmd,
                    "--repo-dir",
                    str(repo),
                    "--timeout",
                    "30",
                    "--save-log",
                    str(saved_log),
                ]
            )
            self.assertEqual(p_pass.returncode, 0, msg=p_pass.stdout + p_pass.stderr)
            pass_out = json.loads(p_pass.stdout)
            self.assertEqual(pass_out["status"], "STATUS_DELTA_REGRESSION_PASS")
            self.assertEqual(pass_out["new_regressions"], [])
            self.assertEqual(len(pass_out["preexisting_failures_remaining"]), 2)
            self.assertEqual(len(pass_out["fixed_preexisting_failures"]), 1)
            self.assertTrue(saved_log.is_file())

            # 3. Break add() -> NEW_REGRESSIONS_DETECTED (exit 1)
            (repo / "app.py").write_text(
                "def add(a, b):\n    return a - b\n\n"
                "def sub(a, b):\n    return a - b\n",
                encoding="utf-8",
            )
            p_reg = _run_cli(
                [
                    "delta-test-gate",
                    "--baseline-failures",
                    str(baseline_json),
                    "--cmd",
                    test_cmd,
                    "--repo-dir",
                    str(repo),
                    "--timeout",
                    "30",
                ]
            )
            self.assertEqual(p_reg.returncode, 1, msg=p_reg.stdout + p_reg.stderr)
            reg_out = json.loads(p_reg.stdout)
            self.assertEqual(reg_out["status"], "NEW_REGRESSIONS_DETECTED")
            self.assertEqual(reg_out["new_regression_count"], 1)
            self.assertTrue(any("test_add_passes" in t for t in reg_out["new_regressions"]))

            # 4. Break syntax in app.py -> TEST_HARNESS_ERROR (exit 2), NEVER vacuous pass!
            (repo / "app.py").write_text("def add(:\n    pass\n", encoding="utf-8")
            p_syn = _run_cli(
                [
                    "delta-test-gate",
                    "--baseline-failures",
                    str(baseline_json),
                    "--cmd",
                    test_cmd,
                    "--repo-dir",
                    str(repo),
                    "--timeout",
                    "30",
                ]
            )
            self.assertEqual(p_syn.returncode, 2, msg=p_syn.stdout + p_syn.stderr)
            self.assertEqual(json.loads(p_syn.stdout)["status"], "TEST_HARNESS_ERROR")

    def test_record_baseline_refuses_to_write_on_harness_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_file = root / "baseline.json"
            crash_log = root / "crash.log"
            crash_log.write_text("ERROR collecting tests/test_bad.py\nSyntaxError\n", encoding="utf-8")

            proc = _run_cli(
                [
                    "delta-test-gate",
                    "--record-baseline",
                    str(out_file),
                    "--current-test-log",
                    str(crash_log),
                    "--test-framework",
                    "pytest",
                ]
            )
            self.assertEqual(proc.returncode, 2)
            out = json.loads(proc.stdout)
            self.assertEqual(out["status"], "TEST_HARNESS_ERROR")
            self.assertFalse(out["baseline_written"])
            self.assertFalse(out_file.exists())

    def test_timeout_guard_kills_entire_process_tree_without_pipe_hang(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            child_pid_file = root / "child.pid"
            saved_log = root / "timeout.log"
            baseline_file = root / "baseline.json"
            baseline_file.write_text(json.dumps({"failed_tests": []}), encoding="utf-8")

            # Parent spawns a 60s sleeping grandchild inheriting stdout/stderr pipes
            spawner = root / "hang_tree.py"
            spawner.write_text(
                "import subprocess, sys, time\n"
                f"pid_file = {str(child_pid_file)!r}\n"
                "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
                "with open(pid_file, 'w', encoding='utf-8') as f:\n"
                "    f.write(str(child.pid))\n"
                "print('SPAWNED_CHILD', flush=True)\n"
                "time.sleep(60)\n",
                encoding="utf-8",
            )
            cmd = f'"{sys.executable}" "{spawner}"'

            t0 = time.monotonic()
            proc = _run_cli(
                [
                    "delta-test-gate",
                    "--baseline-failures",
                    str(baseline_file),
                    "--cmd",
                    cmd,
                    "--repo-dir",
                    str(root),
                    "--timeout",
                    "1",
                    "--save-log",
                    str(saved_log),
                ],
                timeout=20,
            )
            elapsed = time.monotonic() - t0

            self.assertEqual(proc.returncode, 2, msg=proc.stdout + proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["status"], "TEST_TIMEOUT_EXCEEDED")
            self.assertTrue(out["timed_out"])
            self.assertLess(elapsed, 15.0, msg=f"Timeout handler hung too long: {elapsed:.2f}s")
            self.assertTrue(saved_log.is_file())

            # Wait briefly for OS process table cleanup and assert grandchild was killed
            if child_pid_file.is_file():
                child_pid = int(child_pid_file.read_text(encoding="utf-8").strip())
                time.sleep(0.3)
                self.assertFalse(
                    _is_pid_alive(child_pid),
                    msg=f"Grandchild PID {child_pid} leaked after process-tree timeout termination!",
                )

    def test_run_test_cmd_pass_fail_and_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p_ok = _run_cli(
                [
                    "run-test-cmd",
                    "--cmd",
                    f'"{sys.executable}" -c "print(\'hello café\')"',
                    "--repo-dir",
                    str(root),
                    "--timeout",
                    "10",
                ]
            )
            self.assertEqual(p_ok.returncode, 0, msg=p_ok.stdout + p_ok.stderr)
            out_ok = json.loads(p_ok.stdout)
            self.assertEqual(out_ok["status"], "PASSED")
            self.assertFalse(out_ok["timed_out"])
            self.assertIn("hello", out_ok["stdout"])

            p_fail = _run_cli(
                [
                    "run-test-cmd",
                    "--cmd",
                    f'"{sys.executable}" -c "import sys; sys.exit(1)"',
                    "--repo-dir",
                    str(root),
                    "--timeout",
                    "10",
                ]
            )
            self.assertEqual(p_fail.returncode, 1)
            self.assertEqual(json.loads(p_fail.stdout)["status"], "FAILED")

            p_to = _run_cli(
                [
                    "run-test-cmd",
                    "--cmd",
                    f'"{sys.executable}" -c "import time; time.sleep(30)"',
                    "--repo-dir",
                    str(root),
                    "--timeout",
                    "0.5",
                ]
            )
            self.assertEqual(p_to.returncode, 2)
            out_to = json.loads(p_to.stdout)
            self.assertEqual(out_to["status"], "TEST_TIMEOUT_EXCEEDED")
            self.assertTrue(out_to["timed_out"])

    def test_eval_subcommand_parity_for_delta_test_gate_and_run_test_cmd(self):
        p_pass = _run_cli(
            [
                "eval",
                "--payload",
                json.dumps(
                    {
                        "command": "delta-test-gate",
                        "baseline_failures": ["tests/test_x.py::test_old"],
                        "current_test_log_text": "FAILED tests/test_x.py::test_old - err\n1 failed, 3 passed in 0.1s\n",
                        "test_framework": "pytest",
                    }
                ),
            ]
        )
        self.assertEqual(p_pass.returncode, 0, msg=p_pass.stdout + p_pass.stderr)
        self.assertEqual(json.loads(p_pass.stdout)["status"], "STATUS_DELTA_REGRESSION_PASS")

        p_reg = _run_cli(
            [
                "eval",
                "--payload",
                json.dumps(
                    {
                        "command": "delta-test-gate",
                        "baseline_failures": [],
                        "current_test_log_text": "FAILED tests/test_x.py::test_new - err\n1 failed in 0.1s\n",
                        "test_framework": "pytest",
                    }
                ),
            ]
        )
        self.assertEqual(p_reg.returncode, 1)
        self.assertEqual(json.loads(p_reg.stdout)["status"], "NEW_REGRESSIONS_DETECTED")

        p_run = _run_cli(
            [
                "eval",
                "--payload",
                json.dumps(
                    {
                        "command": "run-test-cmd",
                        "cmd": f'"{sys.executable}" -c "print(42)"',
                        "timeout": 10,
                    }
                ),
            ]
        )
        self.assertEqual(p_run.returncode, 0)
        self.assertEqual(json.loads(p_run.stdout)["status"], "PASSED")


class TestDeltaGateEdgeCaseRegressions(unittest.TestCase):
    """Edge-case regression coverage for delta regression gating and timeout guards."""

    def test_pytest_wrapped_collection_banners_module_errors_and_fatal_exit_codes(self):
        wrapped_log = (
            "============================= test session starts ==============================\n"
            "_____________________ ERROR collecting tests/test_bad.py _______________________\n"
            "SyntaxError: invalid syntax\n"
            "!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!!\n"
            "=============================== 1 error in 0.08s ===============================\n"
        )
        parsed_wrapped = de.parse_test_failures(wrapped_log, framework="auto")
        self.assertEqual(parsed_wrapped["detected_framework"], "pytest")
        self.assertGreaterEqual(len(parsed_wrapped["harness_errors"]), 2)

        mod_err_log = (
            "=========================== short test summary info ============================\n"
            "ERROR tests/conftest.py - ImportError: missing dep\n"
            "ERROR tests/test_broken.py\n"
            "FAILED tests/test_ok_suite.py::test_case - AssertionError: bad\n"
            "1 failed, 2 errors in 0.12s\n"
        )
        parsed_mod = de.parse_test_failures(mod_err_log, framework="pytest")
        self.assertIn("ERROR tests/conftest.py - ImportError: missing dep", parsed_mod["harness_errors"])
        self.assertIn("ERROR tests/test_broken.py", parsed_mod["harness_errors"])
        self.assertEqual(parsed_mod["failed_tests"], ["tests/test_ok_suite.py::test_case"])

        # Pytest exit codes 2, 3, 4 must fail closed even when >0 failed tests are parsed
        partial_fail_log = (
            "FAILED tests/test_a.py::test_1 - AssertionError: boom\n"
            "1 failed in 0.10s\n"
        )
        for code in (2, 3, 4):
            with self.subTest(exit_code=code):
                res = de.evaluate_delta_test_gate(
                    baseline_failures=["tests/test_a.py::test_1"],
                    current_log_text=partial_fail_log,
                    current_exit_code=code,
                    framework="pytest",
                )
                self.assertEqual(res["status"], "TEST_HARNESS_ERROR")
                self.assertFalse(res["passed"])

                with tempfile.TemporaryDirectory() as tmp:
                    out_json = Path(tmp) / "baseline.json"
                    rec = de.record_baseline_failures(
                        output_path=str(out_json),
                        framework="pytest",
                        log_text=partial_fail_log,
                        exit_code=code,
                    )
                    self.assertEqual(rec["status"], "TEST_HARNESS_ERROR")
                    self.assertFalse(rec["baseline_written"])
                    self.assertFalse(out_json.exists())

    def test_go_panics_races_empty_pkg_fail_and_multipkg(self):
        # Unindented panic, fatal error, and data race fail closed; indented t.Log panic does not
        for crash_line in (
            "panic: runtime error: index out of range [3] with length 2\nFAIL\texample.com/pkg\t0.01s\n",
            "fatal error: concurrent map writes\nFAIL\texample.com/pkg\t0.01s\n",
            "WARNING: DATA RACE\nFound 1 data race(s)\nFAIL\texample.com/pkg\t0.01s\n",
        ):
            with self.subTest(crash=crash_line.splitlines()[0]):
                res = de.evaluate_delta_test_gate(
                    baseline_failures=[],
                    current_log_text=crash_line,
                    framework="go",
                )
                self.assertEqual(res["status"], "TEST_HARNESS_ERROR")
                self.assertGreaterEqual(len(res["harness_errors"]), 1)

        # FAIL\t<pkg> with zero buffered --- FAIL: records -> harness error
        empty_pkg_fail = "=== RUN   TestMainSetup\nFAIL\texample.com/pkg/crash\t0.005s\n"
        res_empty = de.evaluate_delta_test_gate(
            baseline_failures=[],
            current_log_text=empty_pkg_fail,
            framework="go",
        )
        self.assertEqual(res_empty["status"], "TEST_HARNESS_ERROR")
        self.assertTrue(any("example.com/pkg/crash" in e for e in res_empty["harness_errors"]))

        # Multi-package same-name qualification ("TestInit" in pkg/a and pkg/b)
        base_go = (
            "ok  \texample.com/pkg/healthy\t0.004s\n"
            "=== RUN   TestInit\n"
            "--- FAIL: TestInit (0.00s)\n"
            "FAIL\n"
            "FAIL\texample.com/pkg/a\t0.010s\n"
        )
        post_go = (
            "ok  \texample.com/pkg/healthy\t0.004s\n"
            "=== RUN   TestInit\n"
            "--- FAIL: TestInit (0.00s)\n"
            "FAIL\n"
            "FAIL\texample.com/pkg/a\t0.010s\n"
            "=== RUN   TestInit\n"
            "    init_test.go:9: panic: simulated error inside t.Log\n"
            "--- FAIL: TestInit (0.00s)\n"
            "FAIL\n"
            "FAIL\texample.com/pkg/b\t0.012s\n"
        )
        res_multi = de.evaluate_delta_test_gate(
            baseline_log_text=base_go,
            current_log_text=post_go,
            framework="auto",
        )
        self.assertEqual(res_multi["framework"], "go")
        self.assertEqual(res_multi["status"], "NEW_REGRESSIONS_DETECTED")
        self.assertEqual(res_multi["new_regressions"], ["example.com/pkg/b::TestInit"])

        # Single-package run without FAIL\t<pkg> trailer flushes bare names at EOF
        bare_go = "--- FAIL: TestStandalone (0.01s)\nFAIL\n"
        parsed_bare = de.parse_test_failures(bare_go, framework="go")
        self.assertEqual(parsed_bare["failed_tests"], ["TestStandalone"])
        self.assertEqual(parsed_bare["harness_errors"], [])

    def test_jest_console_and_pass_file_bullets_ignored(self):
        log = (
            "PASS src/passing.test.ts\n"
            "  ● Console\n"
            "\n"
            "    console.log\n"
            "      debug output\n"
            "\n"
            "  ● Stray bullet in passing file\n"
            "\n"
            "FAIL src/failing.test.ts\n"
            "  ● Console\n"
            "\n"
            "    console.warn\n"
            "      warning during fail\n"
            "\n"
            "  Auth\n"
            "    ✕ rejects bad input (4 ms)\n"
            "\n"
            "Summary of all failing tests\n"
            "PASS src/extra.test.ts\n"
            "  ● src/failing.test.ts › Auth › rejects bad input\n"
            "Test Suites: 1 failed, 2 passed, 3 total\n"
        )
        parsed = de.parse_test_failures(log, framework="jest")
        self.assertEqual(parsed["harness_errors"], [])
        self.assertEqual(
            parsed["failed_tests"],
            ["src/failing.test.ts › Auth › rejects bad input"],
        )

    def test_vitest_colonless_summary_and_suite_load_errors(self):
        truncated_vitest = " Test Files  1 failed (1)\n      Tests  2 failed | 3 passed (5)\n"
        res_trunc = de.evaluate_delta_test_gate(
            baseline_failures=[],
            current_log_text=truncated_vitest,
            framework="auto",
        )
        self.assertEqual(res_trunc["framework"], "vitest")
        self.assertEqual(res_trunc["status"], "TEST_HARNESS_ERROR")

        passing_vitest = " Test Files  0 failed | 1 passed (1)\n      Tests  0 failed | 5 passed (5)\n"
        parsed_pass = de.parse_test_failures(passing_vitest, framework="vitest")
        self.assertFalse(parsed_pass["runner_reported_failure"])

        for crash_log in (
            "⎯⎯⎯⎯⎯⎯ Failed Suites 1 ⎯⎯⎯⎯⎯⎯\n",
            " Errors  1 error\n",
        ):
            with self.subTest(crash=crash_log.strip()):
                res = de.evaluate_delta_test_gate(
                    baseline_failures=[],
                    current_log_text=crash_log,
                    framework="auto",
                )
                self.assertEqual(res["framework"], "vitest")
                self.assertEqual(res["status"], "TEST_HARNESS_ERROR")
                self.assertGreaterEqual(len(res["harness_errors"]), 1)

    def test_dotnet_strict_failed_matching_and_unknown_sweep(self):
        dotnet_log = (
            "Starting test execution, please wait...\n"
            "  Failed MyApp.Tests.AuthTests.ExpiredToken [14 ms]\n"
            "  Error Message:\n"
            "   Failed MyApp.Client.SendRequest\n"
            "   Failed to connect to downstream\n"
            "  Stack Trace:\n"
            "     at MyApp.Tests.AuthTests.ExpiredToken()\n"
            "  Standard Output Messages:\n"
            "   Failed MyApp.Worker.RunTask\n"
            "  Passed MyApp.Tests.HealthTests.Ping [1 ms]\n"
            "  Failed MyApp.Tests.MathTests.Divide(a: 1, b: 0)\n"
            "Failed!  - Failed:     2, Passed:     1, Skipped:     0, Total:     3\n"
        )
        parsed = de.parse_test_failures(dotnet_log, framework="auto")
        self.assertEqual(parsed["detected_framework"], "dotnet")
        self.assertEqual(parsed["harness_errors"], [])
        self.assertEqual(
            parsed["failed_tests"],
            ["MyApp.Tests.AuthTests.ExpiredToken", "MyApp.Tests.MathTests.Divide(a: 1, b: 0)"],
        )

        # Prose "Failed ..." in an unknown-framework log must NOT trigger dotnet false positives
        prose_parsed = de.parse_test_failures(
            "Failed verification check\nFailed to connect to server\n",
            framework="auto",
        )
        self.assertEqual(prose_parsed["detected_framework"], "unknown")
        self.assertEqual(prose_parsed["failed_tests"], [])

    def test_cargo_segfault_or_missing_test_result_in_second_binary(self):
        segfault_log = (
            "running 2 tests\n"
            "test unit::ok_case ... ok\n"
            "test unit::preexisting_fail ... FAILED\n"
            "\n"
            "failures:\n"
            "    unit::preexisting_fail\n"
            "\n"
            "test result: FAILED. 1 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out\n"
            "\n"
            "running 3 tests\n"
            "test integ::boot ... ok\n"
            "error: test failed, to rerun pass `--test integration`\n"
            "Caused by:\n"
            "  process didn't exit successfully: `target/debug/deps/integration-abc` (signal: 11, SIGSEGV)\n"
        )
        res = de.evaluate_delta_test_gate(
            baseline_failures=["unit::preexisting_fail"],
            current_log_text=segfault_log,
            current_exit_code=101,
            framework="cargo",
        )
        self.assertEqual(res["status"], "TEST_HARNESS_ERROR")
        self.assertFalse(res["passed"])
        self.assertGreaterEqual(len(res["harness_errors"]), 2)

        win_crash_log = (
            "running 1 test\n"
            "Caused by:\n"
            "  process didn't exit successfully: `target\\debug\\deps\\app.exe` (exit code: 0xc0000005, STATUS_ACCESS_VIOLATION)\n"
        )
        parsed_win = de.parse_test_failures(win_crash_log, framework="cargo")
        self.assertGreaterEqual(len(parsed_win["harness_errors"]), 1)

        truncated_running = "running 2 tests\ntest alpha ... ok\nrunning 1 test\ntest beta ... ok\ntest result: ok. 1 passed; 0 failed\n"
        parsed_trunc = de.parse_test_failures(truncated_running, framework="cargo")
        self.assertGreaterEqual(len(parsed_trunc["harness_errors"]), 1)

    def test_baseline_log_fails_closed_on_empty_or_truncated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            curr_log = root / "curr.log"
            curr_log.write_text("5 passed in 0.10s\n", encoding="utf-8")

            for name, content in [
                ("empty.log", "   \n"),
                ("truncated.log", "2 failed, 5 passed in 0.15s\n"),
            ]:
                with self.subTest(case=name):
                    b_log = root / name
                    b_log.write_text(content, encoding="utf-8")
                    proc = _run_cli(
                        [
                            "delta-test-gate",
                            "--baseline-log",
                            str(b_log),
                            "--current-test-log",
                            str(curr_log),
                            "--test-framework",
                            "pytest",
                        ]
                    )
                    self.assertEqual(proc.returncode, 2, msg=proc.stdout + proc.stderr)
                    self.assertEqual(json.loads(proc.stdout)["status"], "TEST_HARNESS_ERROR")

    def test_anchored_harness_error_regexes_across_dotnet_unittest_cargo(self):
        # Dotnet: error codes inside Error Message / after Starting test execution without Build FAILED ignored
        dotnet_ok = (
            "Starting test execution, please wait...\n"
            "  Failed MyApp.Tests.ParserTests.ReportsError [5 ms]\n"
            "  Error Message:\n"
            "Program.cs(10,5): error CS1002: ; expected\n"
            "  Standard Output Messages:\n"
            "   error MSB3073: logged by test\n"
            "  Failed MyApp.Tests.CompilerTests.Custom [6 ms]\n"
            "App.cs(1,1): error CS0103: printed during test run\n"
            "Failed!  - Failed:     2, Passed:     0, Total:     2\n"
        )
        p_dn = de.parse_test_failures(dotnet_ok, framework="dotnet")
        self.assertEqual(p_dn["harness_errors"], [])
        self.assertEqual(len(p_dn["failed_tests"]), 2)

        dotnet_exec_then_build_fail = (
            "Starting test execution, please wait...\n"
            "  Passed MyApp.Tests.Ok.Runs [2 ms]\n"
            "ProjectB/Broken.cs(4,2): error CS1002: ; expected\n"
            "Build FAILED.\n"
        )
        p_dn_fail = de.parse_test_failures(dotnet_exec_then_build_fail, framework="dotnet")
        self.assertIn("ProjectB/Broken.cs(4,2): error CS1002: ; expected", p_dn_fail["harness_errors"])
        self.assertIn("Build FAILED.", p_dn_fail["harness_errors"])

        # Unittest: substring mention in assertion message is NOT treated as _FailedTest harness error
        ut_ok = (
            "FAIL: test_loader_msg (tests.test_loader.TestLoader)\n"
            "----------------------------------------------------------------------\n"
            "AssertionError: expected 'unittest.loader._FailedTest' in output\n"
            "Ran 1 test in 0.001s\n"
            "FAILED (failures=1)\n"
        )
        p_ut = de.parse_test_failures(ut_ok, framework="unittest")
        self.assertEqual(p_ut["harness_errors"], [])
        self.assertEqual(p_ut["failed_tests"], ["test_loader_msg (tests.test_loader.TestLoader)"])

        ut_real_import_err = "test_bad (unittest.loader.ModuleImportFailure) ... ERROR\n"
        p_ut_err = de.parse_test_failures(ut_real_import_err, framework="unittest")
        self.assertEqual(p_ut_err["harness_errors"], ["test_bad (unittest.loader.ModuleImportFailure) ... ERROR"])

        # Cargo: error[E0425] inside ---- <test> stdout ---- across blank lines suppressed
        cargo_ok = (
            "running 1 test\n"
            "test compiler::tests::diag ... FAILED\n"
            "\n"
            "failures:\n"
            "\n"
            "---- compiler::tests::diag stdout ----\n"
            "captured stderr:\n"
            "\n"
            "error[E0425]: cannot find value `x` in this scope\n"
            "\n"
            "failures:\n"
            "    compiler::tests::diag\n"
            "\n"
            "test result: FAILED. 0 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out\n"
        )
        p_cg = de.parse_test_failures(cargo_ok, framework="cargo")
        self.assertEqual(p_cg["harness_errors"], [])
        self.assertEqual(p_cg["failed_tests"], ["compiler::tests::diag"])

    def test_unittest_unexpected_success(self):
        v1_log = (
            "u\n"
            "======================================================================\n"
            "UNEXPECTED SUCCESS: test_u (tests.test_u.TestU.test_u)\n"
            "----------------------------------------------------------------------\n"
            "Ran 1 test in 0.000s\n\n"
            "FAILED (unexpected successes=1)\n"
        )
        p_v1 = de.parse_test_failures(v1_log, framework="auto")
        self.assertEqual(p_v1["detected_framework"], "unittest")
        self.assertTrue(p_v1["runner_reported_failure"])
        self.assertEqual(p_v1["failed_tests"], ["test_u (tests.test_u.TestU.test_u)"])

        v2_log = (
            "test_u (tests.test_u.TestU.test_u) ... unexpected success\n"
            "Ran 1 test in 0.001s\n"
            "FAILED (expected failures=1, unexpected successes=1)\n"
        )
        p_v2 = de.parse_test_failures(v2_log, framework="auto")
        self.assertEqual(p_v2["detected_framework"], "unittest")
        self.assertTrue(p_v2["runner_reported_failure"])
        self.assertEqual(p_v2["failed_tests"], ["test_u (tests.test_u.TestU.test_u)"])

        # Truncated unexpected successes without test ID fails closed
        res_trunc = de.evaluate_delta_test_gate(
            baseline_failures=[],
            current_log_text="Ran 1 test in 0.001s\nFAILED (unexpected successes=1)\n",
            framework="auto",
        )
        self.assertEqual(res_trunc["status"], "TEST_HARNESS_ERROR")

    def test_jest_gt_operator_file_prefix_and_vitest_stack_frames(self):
        jest_log = (
            "FAIL src/cmp.test.ts\n"
            "  Comparator\n"
            "    nested\n"
            "      ✕ returns true when x > 0 (4 ms)\n"
            "\n"
            "  ● Comparator › nested › returns true when x > 0\n"
            "  ● src/other.test.ts › OtherSuite › independent fail\n"
            "Test Suites: 2 failed, 2 total\n"
        )
        p_jest = de.parse_test_failures(jest_log, framework="jest")
        self.assertEqual(
            p_jest["failed_tests"],
            [
                "src/cmp.test.ts › Comparator › nested › returns true when x > 0",
                "src/other.test.ts › OtherSuite › independent fail",
            ],
        )

        vitest_log = (
            " RUN  v2.1.0 /repo\n"
            " ❯ src/math.test.ts (1 test | 1 failed) 10ms\n"
            "   ❯ Math (1)\n"
            "     × divides by zero 4ms\n"
            "\n"
            "⎯⎯⎯⎯⎯⎯⎯ Failed Tests 1 ⎯⎯⎯⎯⎯⎯⎯\n"
            " FAIL  src/math.test.ts > Math > divides by zero\n"
            " ❯ src/math.ts:12:5\n"
            " ❯ Object.run (src/math.test.ts:8:12)\n"
            "    10| export function div(a, b) { return a / b; }\n"
            " ❯ src/extra.test.ts (1 test | 1 failed) 5ms\n"
            "   ❯ Extra (1)\n"
            "     × fails after detail section 2ms\n"
            " Test Files  2 failed (2)\n"
        )
        p_vitest = de.parse_test_failures(vitest_log, framework="vitest")
        self.assertEqual(
            p_vitest["failed_tests"],
            [
                "src/extra.test.ts > Extra > fails after detail section",
                "src/math.test.ts > Math > divides by zero",
            ],
        )

    def test_pytest_app_log_namespace_ignored(self):
        log = (
            "ERROR std::runtime_error - connection lost\n"
            "FAILED foo::bar - unrelated app log\n"
            "std::logic_error FAILED\n"
            "FAILED test_root.py::test_root_fn - AssertionError\n"
            "FAILED tests/test_sub.py::test_sub_fn - ValueError\n"
            "2 failed in 0.05s\n"
        )
        parsed = de.parse_test_failures(log, framework="pytest")
        self.assertEqual(
            parsed["failed_tests"],
            ["test_root.py::test_root_fn", "tests/test_sub.py::test_sub_fn"],
        )

    def test_save_log_non_destructive_eval_and_stdin_devnull(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prior_log = root / "existing.log"
            prior_log.write_text("KEEP_ME_INTACT", encoding="utf-8")
            missing_dir = root / "does_not_exist"

            # Nonexistent --repo-dir returns TEST_HARNESS_ERROR (exit 2) and MUST NOT clobber --save-log
            p_no_dir = _run_cli(
                [
                    "run-test-cmd",
                    "--cmd",
                    "echo hi",
                    "--repo-dir",
                    str(missing_dir),
                    "--save-log",
                    str(prior_log),
                ]
            )
            self.assertEqual(p_no_dir.returncode, 2)
            self.assertEqual(json.loads(p_no_dir.stdout)["status"], "TEST_HARNESS_ERROR")
            self.assertEqual(prior_log.read_text(encoding="utf-8"), "KEEP_ME_INTACT")

            # Same non-destructive behavior for evaluate_delta_test_gate & record_baseline_failures
            r_rec = de.record_baseline_failures(
                output_path=str(root / "base.json"),
                cmd="echo hi",
                cwd=str(missing_dir),
                save_log=str(prior_log),
            )
            self.assertEqual(r_rec["status"], "TEST_HARNESS_ERROR")
            self.assertEqual(prior_log.read_text(encoding="utf-8"), "KEEP_ME_INTACT")

            r_gate = de.evaluate_delta_test_gate(
                baseline_failures=[],
                cmd="echo hi",
                cwd=str(missing_dir),
                save_log=str(prior_log),
            )
            self.assertEqual(r_gate["status"], "TEST_HARNESS_ERROR")
            self.assertEqual(prior_log.read_text(encoding="utf-8"), "KEEP_ME_INTACT")

            # eval run-test-cmd wires save_log cleanly
            eval_log = root / "eval_run.log"
            p_eval = _run_cli(
                [
                    "eval",
                    "--payload",
                    json.dumps(
                        {
                            "command": "run-test-cmd",
                            "cmd": f'"{sys.executable}" -c "print(\'EVAL_SAVED\')"',
                            "repo_dir": str(root),
                            "save_log": str(eval_log),
                        }
                    ),
                ]
            )
            self.assertEqual(p_eval.returncode, 0, msg=p_eval.stdout + p_eval.stderr)
            eval_out = json.loads(p_eval.stdout)
            self.assertEqual(eval_out.get("saved_log"), str(eval_log).replace("\\", "/"))
            self.assertIn("EVAL_SAVED", eval_log.read_text(encoding="utf-8"))

            # Unwritable save_log path (pointing at an existing directory) surfaces save_log_error
            dir_target = root / "occupied_dir"
            dir_target.mkdir()
            r_err = de.evaluate_delta_test_gate(
                baseline_failures=[],
                cmd=f'"{sys.executable}" -c "print(\'5 passed in 0.01s\')"',
                cwd=str(root),
                save_log=str(dir_target),
            )
            self.assertIn("save_log_error", r_err)

            # stdin is DEVNULL so child reading stdin sees immediate EOF
            r_stdin = de.run_command_with_timeout(
                f'"{sys.executable}" -c "import sys; data = sys.stdin.read(); print(len(data))"',
                cwd=str(root),
                timeout_seconds=5,
            )
            self.assertEqual(r_stdin["status"], "PASSED")
            self.assertEqual(r_stdin["stdout"].strip(), "0")

    def test_baseline_fw_hint_detect_enhancements_and_pipe_drain(self):
        # Baseline JSON framework hint fallback when auto-detection returns unknown
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            b_json = root / "baseline.json"
            b_json.write_text(
                json.dumps({"framework": "vitest", "failed_tests": []}),
                encoding="utf-8",
            )
            res = de.evaluate_delta_test_gate(
                baseline_file=str(b_json),
                current_log_text="Tests  1 failed (2)\n",
                framework="auto",
            )
            self.assertEqual(res["status"], "TEST_HARNESS_ERROR")
            self.assertEqual(res["framework"], "vitest")
            self.assertEqual(res["requested_framework"], "auto")

        # detect_test_framework enhancements
        self.assertEqual(de.detect_test_framework("=== 1 error in 0.05s ===\n"), "pytest")
        self.assertEqual(de.detect_test_framework("=== 2 failed, 3 passed in 0.12s ===\n"), "pytest")
        self.assertEqual(de.detect_test_framework("=== RUN   ExampleSort\n--- FAIL: ExampleSort (0.00s)\n"), "go")
        self.assertEqual(de.detect_test_framework("=== RUN   FuzzParse\n--- FAIL: FuzzParse/seed#0 (0.01s)\n"), "go")

        # >64 KB stdout + >64 KB stderr pipe drain without deadlock
        script = (
            "import sys; "
            "sys.stdout.write('O' * 80000); sys.stdout.flush(); "
            "sys.stderr.write('E' * 80000); sys.stderr.flush()"
        )
        res_pipe = de.run_command_with_timeout(
            [sys.executable, "-c", script],
            cwd=str(REPO_ROOT),
            timeout_seconds=15,
        )
        self.assertEqual(res_pipe["status"], "PASSED")
        self.assertEqual(len(res_pipe["stdout"]), 80000)
        self.assertEqual(len(res_pipe["stderr"]), 80000)

        # vitest in unknown-framework sweep (no baseline hint) still catches truncated summary
        res_unk_vitest = de.evaluate_delta_test_gate(
            baseline_failures=[],
            current_log_text="Tests  1 failed (2)\n",
            framework="auto",
        )
        self.assertEqual(res_unk_vitest["framework"], "unknown")
        self.assertEqual(res_unk_vitest["status"], "TEST_HARNESS_ERROR")

    def test_docs_and_templates_align_on_gate2_exit_code_and_save_log(self):
        for rel in (
            "workflow/roles/orchestrator.md",
            "workflow/roles/sub_orchestrator.md",
            "scripts/agent_templates/orchestrator.md",
            "scripts/agent_templates/sub-orchestrator.md",
            "skills/verify-and-fix/SKILL.md",
        ):
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("delta-test-gate", text, msg=f"{rel} missing delta-test-gate")
            self.assertIn("run-test-cmd", text, msg=f"{rel} missing run-test-cmd")
            self.assertIn("Gate 2 CLI exit code", text, msg=f"{rel} missing Gate 2 CLI exit code clarification")
        for sub_rel in (
            "workflow/roles/sub_orchestrator.md",
            "scripts/agent_templates/sub-orchestrator.md",
        ):
            sub_text = (REPO_ROOT / sub_rel).read_text(encoding="utf-8")
            self.assertIn("post_patch_test_run_<id>.log", sub_text, msg=f"{sub_rel} missing parameterized save-log")


if __name__ == "__main__":
    unittest.main()
