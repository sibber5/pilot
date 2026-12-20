import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "verify-and-fix" / "scripts"
DECISION_ENGINE_PATH = SCRIPTS_DIR / "decision_engine.py"

_SPEC = importlib.util.spec_from_file_location("decision_engine", str(DECISION_ENGINE_PATH))
assert _SPEC is not None and _SPEC.loader is not None
de = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(de)


def _run_cli(args, cwd=None, stdin_text=None, env_overrides=None):
    env = os.environ.copy()
    if env_overrides:
        env.update(env_overrides)
    return subprocess.run(
        [sys.executable, str(DECISION_ENGINE_PATH), *args],
        cwd=str(cwd or REPO_ROOT),
        input=stdin_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=60,
    )


def _git(repo_dir, *args):
    return subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
        timeout=30,
    )


def _init_git_repo(repo_dir):
    _git(repo_dir, "init")
    _git(repo_dir, "config", "user.email", "test@example.com")
    _git(repo_dir, "config", "user.name", "Test User")
    _git(repo_dir, "config", "core.autocrlf", "false")


class TestEncodingHandling(unittest.TestCase):
    """[HIGH-03] Subprocess decoding under PYTHONUTF8=0 with non-ASCII symbols."""

    def test_ast_index_python_non_ascii_under_pythonutf8_0(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "sample.py"
            src.write_text(
                'def greet_cafe():\n'
                '    """Café lookup 🔍"""\n'
                '    return "Café 🔍"\n',
                encoding="utf-8",
            )
            proc = _run_cli(
                ["ast-index", "--path", str(tmp_path), "--force"],
                cwd=tmp_path,
                env_overrides={"PYTHONUTF8": "0"},
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "SUCCESS")
            self.assertGreaterEqual(payload["total_symbols"], 1)
            syms = payload["ranked_symbols"]
            self.assertTrue(any(s.get("symbol_name") == "greet_cafe" for s in syms))
            docstrings = [s.get("docstring") or "" for s in syms]
            self.assertTrue(any("Café" in d and "🔍" in d for d in docstrings), msg=docstrings)

    @unittest.skipUnless(shutil.which("node"), "Node.js not available")
    def test_ast_index_ts_non_ascii_under_pythonutf8_0(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "sample.ts"
            src.write_text(
                '/** Café handler 🔍 */\n'
                'export function handleCafe(): string { return "Café 🔍"; }\n',
                encoding="utf-8",
            )
            proc = _run_cli(
                ["ast-index", "--path", str(tmp_path), "--force"],
                cwd=tmp_path,
                env_overrides={"PYTHONUTF8": "0"},
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "SUCCESS")
            self.assertGreaterEqual(payload["total_symbols"], 1)
            syms = payload["ranked_symbols"]
            self.assertTrue(any(s.get("symbol_name") == "handleCafe" for s in syms))


class TestGate1CheckDiffBoundary(unittest.TestCase):
    """[HIGH-04], [HIGH-06], [MED-13], [MED-16] #2 Gate 1 diff boundary checks."""

    def test_agent_harness_whitelist_and_dot_slash_normalization(self):
        diff = (
            "diff --git a/.agent_harness/reproduce_F1.py b/.agent_harness/reproduce_F1.py\n"
            "new file mode 100644\n"
            "--- /dev/null\n"
            "+++ b/.agent_harness/reproduce_F1.py\n"
            "@@ -0,0 +1,2 @@\n"
            "+import sys\n"
            "+sys.exit(1)\n"
        )
        res = de.check_diff_boundary(diff, allowed_files=["src/app.py"])
        self.assertEqual(res["status"], "PASSED", msg=res)
        self.assertIn(".agent_harness/reproduce_F1.py", res["modified_files"])

        diff_dot_slash = (
            "diff --git ./src/app.py ./src/app.py\n"
            "--- ./src/app.py\n"
            "+++ ./src/app.py\n"
            "@@ -1 +1 @@\n"
            "-x = 1\n"
            "+x = 2\n"
        )
        res2 = de.check_diff_boundary(diff_dot_slash, allowed_files=["src/app.py"])
        self.assertEqual(res2["status"], "PASSED", msg=res2)

    def test_path_traversal_and_absolute_paths_rejected(self):
        for bad_path in ["../secret.py", ".agent_harness/../tests/test_auth.py", "/etc/passwd"]:
            diff = (
                f"diff --git a/{bad_path} b/{bad_path}\n"
                f"--- a/{bad_path}\n"
                f"+++ b/{bad_path}\n"
                "@@ -1 +1 @@\n"
                "-a\n"
                "+b\n"
            )
            res = de.check_diff_boundary(diff)
            self.assertEqual(res["status"], "REJECTED", msg=f"Expected rejection for {bad_path}: {res}")

    def test_no_prefix_renames_binary_and_mode_only_diffs(self):
        no_prefix_diff = (
            "diff --git tests/test_auth.py tests/test_auth.py\n"
            "--- tests/test_auth.py\n"
            "+++ tests/test_auth.py\n"
            "@@ -1 +1 @@\n"
            "-assert False\n"
            "+assert True\n"
        )
        res_np = de.check_diff_boundary(no_prefix_diff)
        self.assertEqual(res_np["status"], "REJECTED")
        self.assertIn("tests/test_auth.py", res_np["modified_files"])

        rename_diff = (
            "diff --git a/src/helper.py b/tests/test_helper.py\n"
            "similarity index 100%\n"
            "rename from src/helper.py\n"
            "rename to tests/test_helper.py\n"
        )
        res_ren = de.check_diff_boundary(rename_diff)
        self.assertEqual(res_ren["status"], "REJECTED")
        self.assertIn("tests/test_helper.py", res_ren["modified_files"])

        binary_diff = (
            "diff --git a/tests/fixture.bin b/tests/fixture.bin\n"
            "index 1111111..2222222 100644\n"
            "Binary files a/tests/fixture.bin and b/tests/fixture.bin differ\n"
        )
        res_bin = de.check_diff_boundary(binary_diff)
        self.assertEqual(res_bin["status"], "REJECTED")
        self.assertIn("tests/fixture.bin", res_bin["modified_files"])

        mode_diff = (
            "diff --git a/tests/run.sh b/tests/run.sh\n"
            "old mode 100755\n"
            "new mode 100644\n"
        )
        res_mode = de.check_diff_boundary(mode_diff)
        self.assertEqual(res_mode["status"], "REJECTED")
        self.assertIn("tests/run.sh", res_mode["modified_files"])

    def test_hunk_content_cannot_spoof_modified_files(self):
        spoof_diff = (
            "diff --git a/src/app.py b/src/app.py\n"
            "index 1111111..2222222 100644\n"
            "--- a/src/app.py\n"
            "+++ b/src/app.py\n"
            "@@ -1,2 +1,4 @@\n"
            " def show():\n"
            "+    msg = '''\n"
            "+++ b/tests/spoof.py\n"
            "+    '''\n"
            "     return 1\n"
        )
        res = de.check_diff_boundary(spoof_diff, allowed_files=["src/app.py"])
        self.assertEqual(res["status"], "PASSED", msg=res)
        self.assertEqual(res["modified_files"], ["src/app.py"])

    def test_test_file_patterns_and_contest_non_match(self):
        for test_path in [
            "test_auth.py",
            "pkg/test_auth.py",
            "MyApp.Tests/AuthTests.cs",
            "src/__tests__/auth.ts",
        ]:
            diff = (
                f"diff --git a/{test_path} b/{test_path}\n"
                f"--- a/{test_path}\n"
                f"+++ b/{test_path}\n"
                "@@ -1 +1 @@\n"
                "-x\n"
                "+y\n"
            )
            res = de.check_diff_boundary(diff)
            self.assertEqual(res["status"], "REJECTED", msg=f"Should reject {test_path}")

        contest_diff = (
            "diff --git a/src/contest.py b/src/contest.py\n"
            "--- a/src/contest.py\n"
            "+++ b/src/contest.py\n"
            "@@ -1 +1 @@\n"
            "-score = 0\n"
            "+score = 1\n"
        )
        res_ok = de.check_diff_boundary(contest_diff, allowed_files=["src/contest.py"])
        self.assertEqual(res_ok["status"], "PASSED", msg=res_ok)

    def test_protected_build_and_config_files_tier2_gate(self):
        protected = [
            "tsconfig.json",
            "ruff.toml",
            ".eslintrc.json",
            "pytest.ini",
            ".golangci.yml",
            "requirements.txt",
            ".github/workflows/ci.yml",
            "Dockerfile",
        ]
        for cfg in protected:
            diff = (
                f"diff --git a/{cfg} b/{cfg}\n"
                f"--- a/{cfg}\n"
                f"+++ b/{cfg}\n"
                "@@ -1 +1 @@\n"
                "-old\n"
                "+new\n"
            )
            res = de.check_diff_boundary(diff, allowed_files=[cfg], allow_build_files=False)
            self.assertEqual(res["status"], "REJECTED", msg=f"Should reject {cfg} without --allow-build-files")

        pkg_diff = (
            "diff --git a/package.json b/package.json\n"
            "--- a/package.json\n"
            "+++ b/package.json\n"
            "@@ -1 +1 @@\n"
            '-{"version": "1.0.0"}\n'
            '+{"version": "1.0.1"}\n'
        )
        self.assertEqual(
            de.check_diff_boundary(pkg_diff, allowed_files=["package.json"], allow_build_files=False)["status"],
            "REJECTED",
        )
        self.assertEqual(
            de.check_diff_boundary(pkg_diff, allowed_files=["src/app.py"], allow_build_files=True)["status"],
            "REJECTED",
        )
        proc = _run_cli(
            ["check-boundary", "--diff-text", pkg_diff, "--allow-build-files", "--allowed-files", "package.json"]
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["status"], "PASSED")


class TestGate2TestIntegrity(unittest.TestCase):
    """[HIGH-08], [HIGH-09], [HIGH-11], [MED-17] #2, [MED-19] #4 Gate 2 integrity checks."""

    def test_camelcase_cabin_non_ascii_and_untracked_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _init_git_repo(repo)
            (repo / "MyApp.Tests").mkdir()
            (repo / "MyApp.Tests" / "AuthTests.cs").write_text("class AuthTests {}", encoding="utf-8")
            (repo / "src" / "cabin").mkdir(parents=True)
            (repo / "src" / "cabin" / "test_seat.py").write_text("def test_seat(): pass\n", encoding="utf-8")
            (repo / "café_test.py").write_text("def test_cafe(): pass\n", encoding="utf-8")
            (repo / ".agent_harness").mkdir()
            (repo / ".agent_harness" / "reproduce_test.py").write_text("print(1)\n", encoding="utf-8")
            (repo / "bin").mkdir()
            (repo / "bin" / "test_artifact.txt").write_text("ignored bin", encoding="utf-8")

            _git(repo, "add", "MyApp.Tests/AuthTests.cs", "src/cabin/test_seat.py", "café_test.py")
            _git(repo, "commit", "-m", "initial tests")

            # Add untracked test file after commit
            (repo / "new_test.py").write_text("def test_new(): pass\n", encoding="utf-8")

            res = de.get_test_file_checksums(repo_dir=str(repo))
            checksums = res["checksums"]
            self.assertIn("MyApp.Tests/AuthTests.cs", checksums)
            self.assertIn("src/cabin/test_seat.py", checksums)
            self.assertIn("café_test.py", checksums)
            self.assertIn("new_test.py", checksums)
            self.assertNotIn(".agent_harness/reproduce_test.py", checksums)
            self.assertNotIn("bin/test_artifact.txt", checksums)

    def test_repo_dir_targeting_worktree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            _init_git_repo(repo)
            (repo / "test_core.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
            _git(repo, "add", "test_core.py")
            _git(repo, "commit", "-m", "init")

            baseline_res = de.get_test_file_checksums(repo_dir=str(repo))
            baseline_file = root / "baseline.json"
            baseline_file.write_text(json.dumps(baseline_res), encoding="utf-8")

            wt = repo / ".worktrees" / "feature-1"
            _git(repo, "worktree", "add", "-b", "workflow/feature/1", str(wt), "HEAD")
            try:
                # Modify test in worktree only; root remains clean
                (wt / "test_core.py").write_text("def test_ok(): assert False\n", encoding="utf-8")

                proc_root = _run_cli(
                    ["test-integrity", "--repo-dir", str(repo), "--baseline", str(baseline_file)]
                )
                self.assertEqual(proc_root.returncode, 0, msg=proc_root.stdout)

                proc_wt = _run_cli(
                    ["test-integrity", "--repo-dir", str(wt), "--baseline", str(baseline_file)]
                )
                self.assertEqual(proc_wt.returncode, 2)
                self.assertEqual(json.loads(proc_wt.stdout)["status"], "TAMPERED")
            finally:
                _git(repo, "worktree", "remove", "--force", str(wt))

    def test_non_git_dir_empty_dict_and_list_baseline_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            non_git = Path(tmp) / "plain"
            non_git.mkdir()
            empty_base = Path(tmp) / "empty.json"
            empty_base.write_text("{}", encoding="utf-8")

            proc_ng = _run_cli(["test-integrity", "--repo-dir", str(non_git), "--baseline", str(empty_base)])
            self.assertEqual(proc_ng.returncode, 2)
            self.assertEqual(json.loads(proc_ng.stdout)["status"], "ERROR")

            repo = Path(tmp) / "repo"
            repo.mkdir()
            _init_git_repo(repo)
            (repo / "test_one.py").write_text("def test_one(): pass\n", encoding="utf-8")
            _git(repo, "add", "test_one.py")
            _git(repo, "commit", "-m", "init")

            proc_empty = _run_cli(["test-integrity", "--repo-dir", str(repo), "--baseline", str(empty_base)])
            self.assertEqual(proc_empty.returncode, 2)
            out_empty = json.loads(proc_empty.stdout)
            self.assertEqual(out_empty["status"], "TAMPERED")
            self.assertTrue(out_empty["tampered"])

            list_base = Path(tmp) / "list.json"
            list_base.write_text("[]", encoding="utf-8")
            proc_list = _run_cli(["test-integrity", "--repo-dir", str(repo), "--baseline", str(list_base)])
            self.assertEqual(proc_list.returncode, 2)
            self.assertEqual(json.loads(proc_list.stdout)["status"], "ERROR")


class TestGate3InlineSuppressions(unittest.TestCase):
    """[HIGH-04], [LOW-08] Gate 3 suppression detection patterns and hunk tracking."""

    def test_all_newly_added_suppression_patterns_detected(self):
        # Strictly inside data string literals — never placed as comments on Python test code
        samples = [
            ("src/a.ts", "// @ts-expect-error"),
            ("src/lib.rs", "#![allow(dead_code)]"),
            ("src/lib.rs", "#[expect(dead_code)]"),
            ("src/lib.rs", "#![expect(unused_imports)]"),
            ("src/lib.rs", "#[cfg_attr(all(), allow(unused))]"),
            ("src/lib.rs", "#[ allow(unused) ]"),
            ("src/a.cs", "# pragma warning disable CS0168"),
            ("src/A.java", '@SuppressWarnings ("unchecked")'),
            ("src/a.kt", '@Suppress("UNCHECKED_CAST")'),
            ("src/a.kt", '@file:Suppress("UNUSED")'),
            ("src/a.cs", "#nullable disable"),
            ("src/a.js", "// eslint-disable"),
            ("src/a.js", "foo(); // eslint-disable-line"),
            ("src/a.ts", "// biome-ignore lint/suspicious/noExplicitAny: ok"),
            ("src/a.go", "x := 1 /* nolint */"),
            ("src/a.py", "x = 1  # ruff: noqa"),
            ("src/a.py", "x = 1  # pyright: ignore"),
            ("src/a.py", "x = 1  # mypy: ignore-errors"),
            ("src/a.cpp", "#pragma warning(disable: 4996)"),
            ("src/a.py", "@pytest.mark.skip(reason='flaky')"),
            ("src/a.ts", "++counter; // @ts-ignore"),
        ]
        for file_path, line_body in samples:
            diff = (
                f"diff --git a/{file_path} b/{file_path}\n"
                f"--- a/{file_path}\n"
                f"+++ b/{file_path}\n"
                "@@ -1,1 +1,2 @@\n"
                " existing_line\n"
                f"+{line_body}\n"
            )
            res = de.check_inline_suppressions(diff)
            self.assertEqual(res["status"], "REJECTED", msg=f"Pattern not detected: {line_body!r} -> {res}")
            self.assertGreaterEqual(res["suppression_count"], 1)
            self.assertEqual(res["suppressions_found"][0]["file"], file_path)

    def test_no_newline_at_eof_and_removed_suppressions_handled_cleanly(self):
        diff = (
            "diff --git a/src/a.py b/src/a.py\n"
            "--- a/src/a.py\n"
            "+++ b/src/a.py\n"
            "@@ -1,2 +1,2 @@\n"
            "-bad = 1  # ruff: noqa\n"
            "\\ No newline at end of file\n"
            "+good = 1\n"
            "\\ No newline at end of file\n"
            "diff --git a/src/b.ts b/src/b.ts\n"
            "--- a/src/b.ts\n"
            "+++ b/src/b.ts\n"
            "@@ -5,1 +5,2 @@\n"
            " const ok = 1;\n"
            "+// @ts-expect-error\n"
        )
        res = de.check_inline_suppressions(diff)
        self.assertEqual(res["status"], "REJECTED")
        self.assertEqual(res["suppression_count"], 1)
        self.assertEqual(res["suppressions_found"][0]["file"], "src/b.ts")
        self.assertEqual(res["suppressions_found"][0]["line"], 6)


class TestPartitionWorkUnits(unittest.TestCase):
    """[HIGH-15], [MED-05] #5, [LOW-08] Work unit partitioning and validation."""

    def test_dot_slash_path_conflict_and_partial_empty_exclusive_write(self):
        units_path_conflict = [
            {"unit_id": "U1", "target_files": ["./a.py"], "target_symbols": ["fn1"]},
            {"unit_id": "U2", "target_files": ["a.py"], "target_symbols": ["fn2"]},
        ]
        res1 = de.partition_work_units(units_path_conflict)
        self.assertTrue(res1["valid"])
        self.assertEqual(res1["total_stages"], 2)

        units_empty_lock = [
            {
                "unit_id": "U1",
                "target_files": ["a.py"],
                "target_symbols": ["shared_fn"],
                "symbol_reservation_locks": {"exclusive_write": []},
            },
            {
                "unit_id": "U2",
                "target_files": ["b.py"],
                "target_symbols": ["shared_fn"],
                "symbol_reservation_locks": {"exclusive_write": ["shared_fn"]},
            },
        ]
        res2 = de.partition_work_units(units_empty_lock)
        self.assertTrue(res2["valid"])
        self.assertEqual(res2["total_stages"], 2)

        units_partial_lock = [
            {
                "unit_id": "U1",
                "target_files": ["a.py"],
                "target_symbols": ["f", "g"],
                "symbol_reservation_locks": {"exclusive_write": ["f"]},
            },
            {
                "unit_id": "U2",
                "target_files": ["b.py"],
                "target_symbols": ["g"],
            },
        ]
        res3 = de.partition_work_units(units_partial_lock)
        self.assertTrue(res3["valid"])
        self.assertEqual(res3["total_stages"], 2)

    def test_duplicate_id_null_fields_non_list_concurrency_clamp_and_dedup(self):
        dup_res = de.partition_work_units([
            {"unit_id": "U1", "target_files": ["a.py"], "target_symbols": ["s1"]},
            {"unit_id": "U1", "target_files": ["b.py"], "target_symbols": ["s2"]},
        ])
        self.assertFalse(dup_res["valid"])
        self.assertTrue(any("duplicate unit_id" in e for e in dup_res["validation_errors"]))

        null_res = de.partition_work_units([
            {
                "unit_id": "U_NULL",
                "target_files": None,
                "target_symbols": None,
                "dependencies": None,
                "symbol_reservation_locks": None,
            }
        ])
        self.assertFalse(null_res["valid"])
        self.assertTrue(any("specifies 0 target files" in e for e in null_res["validation_errors"]))

        non_list_res = de.partition_work_units({"foo": 1})
        self.assertFalse(non_list_res["valid"])
        proc_nl = _run_cli(["partition-units", "--units-json", '{"foo": 1}'])
        self.assertEqual(proc_nl.returncode, 2)
        self.assertFalse(json.loads(proc_nl.stdout)["valid"])

        # max_concurrency=0 must clamp to 1 instead of deadlocking
        clamped = de.partition_work_units(
            [
                {"unit_id": "U1", "target_files": ["a.py"], "target_symbols": ["s1"]},
                {"unit_id": "U2", "target_files": ["b.py"], "target_symbols": ["s2"]},
            ],
            max_concurrency=0,
        )
        self.assertTrue(clamped["valid"], msg=clamped)
        self.assertEqual(clamped["total_stages"], 2)

        # Deduplication must happen BEFORE sizing checks (<=3 files, <=5 symbols)
        dedup_ok = de.partition_work_units([
            {
                "unit_id": "U_DEDUP",
                "target_files": ["a.py", "./a.py", "b.py", "c.py"],
                "target_symbols": ["s1", "s1", "s2", "s3", "s4", "s5"],
            }
        ])
        self.assertTrue(dedup_ok["valid"], msg=dedup_ok)


class TestIndexingCacheAndLogic(unittest.TestCase):
    """[HIGH-16], [MED-05], [MED-08], [MED-11], [MED-12], [MED-16], [MED-17], [MED-19], [LOW-08]."""

    def test_ast_index_commit_range_and_files_and_cache_decoupling(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _init_git_repo(repo)
            (repo / "target.py").write_text(
                "def compute(x):\n    return x + 1\n",
                encoding="utf-8",
            )
            (repo / "caller.py").write_text(
                "from target import compute\n\ndef run():\n    return compute(5)\n",
                encoding="utf-8",
            )
            _git(repo, "add", "target.py", "caller.py")
            _git(repo, "commit", "-m", "c1")

            (repo / "target.py").write_text(
                "def compute(x):\n    if x < 0:\n        return 0\n    return x + 1\n",
                encoding="utf-8",
            )
            _git(repo, "add", "target.py")
            _git(repo, "commit", "-m", "c2")

            proc_cr = _run_cli(
                ["ast-index", "--path", str(repo), "--commit-range", "HEAD~1..HEAD", "--max-tokens", "2048"],
                cwd=repo,
            )
            self.assertEqual(proc_cr.returncode, 0, msg=proc_cr.stderr)
            res_cr = json.loads(proc_cr.stdout)
            self.assertEqual(res_cr["status"], "SUCCESS")
            self.assertEqual(res_cr["changed_files"], ["target.py"])
            self.assertEqual(res_cr["seed_files"], ["target.py"])

            # max_tokens decoupled from cache key: second run with max_tokens=512 hits cache
            proc_512 = _run_cli(
                ["ast-index", "--path", str(repo), "--max-tokens", "512"],
                cwd=repo,
            )
            self.assertEqual(proc_512.returncode, 0, msg=proc_512.stderr)
            res_512 = json.loads(proc_512.stdout)
            self.assertTrue(res_512["from_cache"])
            self.assertEqual(res_512["max_token_ceiling"], 512)
            cache_files = list((repo / ".agent_harness" / "ast_cache").glob("ast_*.json"))
            self.assertEqual(len(cache_files), 1)

            # Explicit --files without --path
            proc_files = _run_cli(
                ["ast-index", "--files", "target.py", "caller.py"],
                cwd=repo,
            )
            self.assertEqual(proc_files.returncode, 0, msg=proc_files.stderr)
            res_files = json.loads(proc_files.stdout)
            self.assertEqual(res_files["status"], "SUCCESS")
            self.assertEqual(res_files["total_files"], 2)

    def test_ast_index_and_query_error_exit_codes_and_stderr(self):
        proc_md = _run_cli(["ast-index", "--path", "nonexistent_dir_xyz_999", "--format", "markdown"])
        self.assertNotEqual(proc_md.returncode, 0)
        self.assertTrue(proc_md.stderr.strip())

        proc_json = _run_cli(["ast-index", "--path", "nonexistent_dir_xyz_999", "--format", "json"])
        self.assertNotEqual(proc_json.returncode, 0)
        self.assertTrue(proc_json.stderr.strip())
        self.assertEqual(json.loads(proc_json.stdout)["status"], "ERROR")

        proc_qry = _run_cli(["ast-query", "--path", "nonexistent_dir_xyz_999", "--symbol", "foo"])
        self.assertNotEqual(proc_qry.returncode, 0)
        self.assertTrue(proc_qry.stderr.strip())
        self.assertEqual(json.loads(proc_qry.stdout)["status"], "ERROR")

    def test_cache_not_written_on_indexer_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "app.py"
            src.write_text("def ok():\n    return 1\n", encoding="utf-8")
            cache_dir = tmp_path / "cache"

            with mock.patch.object(
                de,
                "run_language_specific_indexer",
                return_value={
                    "language": "python",
                    "status": "error",
                    "symbols": [],
                    "error": "simulated failure",
                    "exit_code": 1,
                },
            ):
                res = de.build_ast_index(target_path=str(tmp_path), cache_dir=str(cache_dir))

            self.assertEqual(res["status"], "PARTIAL")
            self.assertFalse(res["cache_written"])
            self.assertTrue(res["cache_skipped"])
            self.assertFalse(any(cache_dir.glob("ast_*.json")) if cache_dir.exists() else False)

    def test_canonicalize_diff_preserves_directives_and_strips_indented_comments(self):
        diff = (
            "diff --git a/src/a.c b/src/a.c\n"
            "index 1234567..89abcdef 100644\n"
            "--- a/src/a.c\n"
            "+++ b/src/a.c\n"
            "@@ -1,2 +1,7 @@\n"
            "+    #include <stdio.h>\n"
            "+    *ptr = 42;\n"
            "+    #[derive(Debug)]\n"
            "+    // indented c comment\n"
            "+    # indented hash comment\n"
        )
        canon = de.canonicalize_diff(diff)
        self.assertIn("+#include <stdio.h>", canon)
        self.assertIn("+*ptr = 42;", canon)
        self.assertIn("+#[derive(Debug)]", canon)
        self.assertNotIn("indented c comment", canon)
        self.assertNotIn("indented hash comment", canon)

    def test_parse_anchored_editblocks_empty_embedded_and_fenced(self):
        with tempfile.TemporaryDirectory() as tmp:
            disk_file = Path(tmp) / "doc.md"
            disk_file.write_text("before\n=======\nafter\n", encoding="utf-8")

            text = (
                "### src/delete.py\n"
                "<<<<<<< SEARCH\n"
                "old_line\n"
                "=======\n"
                ">>>>>>> REPLACE\n\n"
                "### src/insert.py\n"
                "<<<<<<< SEARCH\n"
                "=======\n"
                "new_line\n"
                ">>>>>>> REPLACE\n\n"
                f"### {disk_file}\n"
                "```markdown\n"
                "<<<<<<< SEARCH\n"
                "before\n"
                "=======\n"
                "after\n"
                "=======\n"
                "updated\n"
                ">>>>>>> REPLACE\n"
                "```\n"
            )
            res = de.parse_anchored_editblocks(text)
            self.assertEqual(res["total_blocks"], 3, msg=res)
            b0, b1, b2 = res["blocks"]
            self.assertEqual(b0, {"file_path": "src/delete.py", "target": "old_line", "replacement": ""})
            self.assertEqual(b1, {"file_path": "src/insert.py", "target": "", "replacement": "new_line"})
            self.assertEqual(b2["file_path"], str(disk_file))
            self.assertEqual(b2["target"], "before\n=======\nafter")
            self.assertEqual(b2["replacement"], "updated")

    def test_tombstone_hash_normalizes_dot_slash(self):
        h1 = de.compute_tombstone_hash("./src/a.py", "fn", "bug")
        h2 = de.compute_tombstone_hash("src/a.py", "fn", "bug")
        h3 = de.compute_tombstone_hash(r".\src\a.py", "fn", "bug")
        self.assertEqual(h1["signature_hash"], h2["signature_hash"])
        self.assertEqual(h2["signature_hash"], h3["signature_hash"])

    def test_empty_inline_flags_do_not_read_stdin(self):
        poison_diff = (
            "diff --git a/tests/poison.py b/tests/poison.py\n"
            "--- a/tests/poison.py\n"
            "+++ b/tests/poison.py\n"
            "@@ -1 +1 @@\n"
            "-a\n"
            "+b\n"
        )
        proc_cb = _run_cli(["check-boundary", "--diff-text", ""], stdin_text=poison_diff)
        self.assertEqual(proc_cb.returncode, 0, msg=proc_cb.stdout)
        self.assertEqual(json.loads(proc_cb.stdout)["modified_files"], [])

        proc_eval = _run_cli(
            ["eval", "--payload", ""],
            stdin_text='{"command": "tc", "files": 1, "symbols": 1, "depth": 1}',
        )
        self.assertEqual(proc_eval.returncode, 1)
        self.assertEqual(json.loads(proc_eval.stdout)["status"], "ERROR")

    def test_diff_hash_missing_or_corrupt_history_file_exits_nonzero(self):
        proc_missing = _run_cli(
            ["diff-hash", "--diff-text", "+x = 1", "--history-file", "does_not_exist_999.json"]
        )
        self.assertNotEqual(proc_missing.returncode, 0)

        with tempfile.TemporaryDirectory() as tmp:
            bad_hist = Path(tmp) / "corrupt.json"
            bad_hist.write_text("{not valid json", encoding="utf-8")
            proc_corrupt = _run_cli(
                ["diff-hash", "--diff-text", "+x = 1", "--history-file", str(bad_hist)]
            )
            self.assertNotEqual(proc_corrupt.returncode, 0)

    def test_detect_agentic_loop_window_zero_clamped(self):
        res_w0 = de.detect_agentic_loop(["a", "a"], window=0)
        self.assertFalse(res_w0["is_looping"])
        res_w2 = de.detect_agentic_loop(["a", "a"], window=2)
        self.assertTrue(res_w2["is_looping"])

    def test_eval_exits_2_on_test_integrity_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _init_git_repo(repo)
            (repo / "test_sample.py").write_text("def test_x(): assert True\n", encoding="utf-8")
            _git(repo, "add", "test_sample.py")
            _git(repo, "commit", "-m", "init")

            payload = json.dumps({
                "command": "test-integrity",
                "repo_dir": str(repo),
                "baseline": {"test_sample.py": "0" * 64},
            })
            proc = _run_cli(["eval", "--payload", payload])
            self.assertEqual(proc.returncode, 2, msg=proc.stdout + proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["status"], "TAMPERED")


if __name__ == "__main__":
    unittest.main()
