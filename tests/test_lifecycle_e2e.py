import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "audit-and-fix" / "scripts"
PILOT_GATE = SCRIPTS_DIR / "pilot_gate.py"
GUARD = REPO_ROOT / "scripts" / "guard_tool.py"


def _run_in(cwd: Path, *cmd: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )


def _invoke_guard(harness: str, payload: dict) -> tuple[int, str]:
    env = dict(os.environ)
    env.pop("CI", None)
    env.pop("PILOT_NON_INTERACTIVE", None)
    proc = subprocess.run(
        [sys.executable, str(GUARD), "--harness", harness],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )
    return proc.returncode, proc.stdout.strip()


class TestLifecycleE2E(unittest.TestCase):
    def _workspace_cmds(self) -> tuple[list[str], list[str]]:
        if os.name == "nt":
            pwsh = shutil.which("pwsh")
            if pwsh is None:
                self.skipTest("pwsh not installed")
            return (
                [pwsh, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "setup-workspace.ps1")],
                [pwsh, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "clean-workspace.ps1")],
            )
        bash = shutil.which("bash")
        if bash is None:
            self.skipTest("bash not installed")
        return (
            [bash, str(SCRIPTS_DIR / "setup-workspace.sh")],
            [bash, str(SCRIPTS_DIR / "clean-workspace.sh")],
        )

    def test_multi_pass_lifecycle_with_guards_rebase_retry_and_second_fresh_run(self) -> None:
        setup_base, clean_base = self._workspace_cmds()
        finalize_flag = "-Finalize" if os.name == "nt" else "--finalize"
        reset_int_flag = "-ResetIntegrationBranch" if os.name == "nt" else "--reset-integration-branch"
        fresh_flag = "-Fresh" if os.name == "nt" else "--fresh"

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.com"], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.name", "Test"], check=True)
            (root / "src").mkdir()
            (root / "src" / "__init__.py").write_text("", encoding="utf-8")
            (root / "src" / "app.py").write_text(
                "def compute(a, b):\n    return a - b  # BUG1 & BUG2\n",
                encoding="utf-8",
            )
            (root / "tests").mkdir()
            (root / "tests" / "test_app.py").write_text(
                "import unittest\n"
                "class T(unittest.TestCase):\n"
                "    def test_smoke(self):\n"
                "        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "-C", str(root), "add", "."], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "init"], check=True)
            init_head = _run_in(root, "git", "rev-parse", "HEAD").stdout.strip()

            # Stage 0: Bootstrap & baselines
            self.assertEqual(_run_in(root, *setup_base).returncode, 0)
            snap = _run_in(root, sys.executable, str(PILOT_GATE), "test-integrity", "--repo-dir", ".")
            self.assertEqual(snap.returncode, 0, snap.stderr)
            (root / ".agent_harness" / "test_baseline_checksums.json").write_text(snap.stdout, encoding="utf-8")
            suite_cmd = f'"{sys.executable}" -m unittest discover -s tests'
            rec = _run_in(
                root,
                sys.executable,
                str(PILOT_GATE),
                "delta-test-gate",
                "--repo-dir",
                ".",
                "--record-baseline",
                ".agent_harness/baseline_failures.json",
                "--cmd",
                suite_cmd,
                "--test-framework",
                "unittest",
            )
            self.assertEqual(rec.returncode, 0, rec.stdout + rec.stderr)

            # Stage 1: STAGE_1_AUDIT + live guard checks across all 4 harnesses
            self.assertEqual(
                _run_in(
                    root,
                    sys.executable,
                    str(PILOT_GATE),
                    "update-state",
                    "--state-file",
                    ".workflow_state.json",
                    "--phase",
                    "STAGE_1_AUDIT",
                ).returncode,
                0,
            )
            _, ag_ok = _invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": "git diff HEAD"}}},
            )
            self.assertEqual(json.loads(ag_ok), {})
            _, ag_bad = _invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": "echo x > src/app.py"}}},
            )
            self.assertEqual(json.loads(ag_bad)["decision"], "deny")
            _, oc_bad = _invoke_guard(
                "opencode",
                {"cwd": str(root), "agent": "auditor", "action": "shell", "resources": ["git diff HEAD; rm -rf src"]},
            )
            self.assertEqual(json.loads(oc_bad)["effect"], "deny")

            # Stage 2: STAGE_2_VERIFY + verify-worktree guard checks from primary cwd
            self.assertEqual(
                _run_in(
                    root,
                    sys.executable,
                    str(PILOT_GATE),
                    "update-state",
                    "--state-file",
                    ".workflow_state.json",
                    "--phase",
                    "STAGE_2_VERIFY",
                ).returncode,
                0,
            )
            wt_v1 = root / ".worktrees" / "verify-F1"
            subprocess.run(
                ["git", "-C", str(root), "worktree", "add", "-q", "-B", "workflow/verify/F1", str(wt_v1), "workflow/candidate-fixes"],
                check=True,
            )
            repro1_wt = wt_v1 / ".agent_harness" / "reproduce_F1.py"
            for harness, payload in (
                ("antigravity", {"cwd": str(root), "toolCall": {"name": "write_file", "args": {"Path": str(repro1_wt)}}}),
                ("claude", {"cwd": str(root), "tool_name": "Write", "tool_input": {"file_path": str(repro1_wt)}}),
                ("codex", {"cwd": str(root), "tool_name": "apply_patch", "tool_input": {"command": f"*** Begin Patch\n*** Add File: {repro1_wt}\n+assert True\n*** End Patch"}}),
                ("opencode", {"cwd": str(root), "agent": "verifier", "action": "write", "resources": [str(repro1_wt)]}),
            ):
                _, out = _invoke_guard(harness, payload)
                if harness in {"antigravity", "opencode"}:
                    self.assertEqual(json.loads(out), {}, f"{harness} blocked verify harness write")
                else:
                    self.assertEqual(out, "", f"{harness} blocked verify harness write")

            _, v_prod_deny = _invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "edit_file", "args": {"Path": str(wt_v1 / "src" / "app.py")}}},
            )
            self.assertEqual(json.loads(v_prod_deny)["decision"], "deny")

            # Write F1 & F2 F2P proofs to primary .agent_harness/ and tombstone F3
            repro1 = root / ".agent_harness" / "reproduce_F1.py"
            repro1.write_text(
                "import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path.cwd()))\n"
                "from src.app import compute\nassert compute(2, 3) == 5\n",
                encoding="utf-8",
            )
            repro2 = root / ".agent_harness" / "reproduce_F2.py"
            repro2.write_text(
                "import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path.cwd()))\n"
                "from src.app import compute\nassert compute(2, None) == 2\n",
                encoding="utf-8",
            )
            tomb = _run_in(
                root, sys.executable, str(PILOT_GATE), "tombstone-hash",
                "--file", "src/app.py", "--symbol", "dead", "--category", "bug",
            ).stdout.strip()
            self.assertEqual(
                _run_in(
                    root, sys.executable, str(PILOT_GATE), "update-state",
                    "--state-file", ".workflow_state.json", "--add-tombstone-json", tomb,
                ).returncode,
                0,
            )
            self.assertEqual(_run_in(root, *clean_base).returncode, 0)

            # Stage 3 & Stage 4: Create two overlapping feature units from same base to force a Stage 5 rebase conflict
            self.assertEqual(
                _run_in(
                    root, sys.executable, str(PILOT_GATE), "update-state",
                    "--state-file", ".workflow_state.json", "--phase", "STAGE_4_IMPLEMENT",
                ).returncode,
                0,
            )
            wt_u1 = root / ".worktrees" / "feature-U1"
            wt_u2 = root / ".worktrees" / "feature-U2"
            for uid, wt in (("U1", wt_u1), ("U2", wt_u2)):
                subprocess.run(
                    ["git", "-C", str(root), "worktree", "add", "-q", "-B", f"workflow/feature/{uid}", str(wt), "workflow/candidate-fixes"],
                    check=True,
                )
                udir = root / ".agent_harness" / "units" / uid
                udir.mkdir(parents=True, exist_ok=True)
                (udir / "allowed_files.json").write_text(json.dumps(["src/app.py"]), encoding="utf-8")

            # Guard allows U1 target, denies test file and primary checkout
            _, g_ok = _invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "edit_file", "args": {"Path": str(wt_u1 / "src" / "app.py")}}},
            )
            self.assertEqual(json.loads(g_ok), {})
            _, g_prim = _invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "edit_file", "args": {"Path": str(root / "src" / "app.py")}}},
            )
            self.assertEqual(json.loads(g_prim)["decision"], "deny")

            # Patch, verify, review-approve & commit-unit U1
            (root / ".agent_harness" / "U1_criteria.txt").write_text("compute(2,3) == 5", encoding="utf-8")
            d1 = json.loads(
                _run_in(root, sys.executable, str(PILOT_GATE), "harness-integrity", "--harness-dir", ".agent_harness", "--unit-id", "U1").stdout
            )["digest"]
            (wt_u1 / "src" / "app.py").write_text("def compute(a, b):\n    return a + b\n", encoding="utf-8")
            f2p1 = f'"{sys.executable}" "{repro1}"'
            vu1 = _run_in(
                root, sys.executable, str(PILOT_GATE), "verify-unit",
                "--unit-id", "U1", "--finding-id", "F1", "--worktree", str(wt_u1),
                "--allowed-files", "src/app.py", "--expected-digest", d1,
                "--f2p-cmd", f2p1, "--p2p-cmd", suite_cmd,
                "--baseline-failures", ".agent_harness/baseline_failures.json",
                "--test-baseline", ".agent_harness/test_baseline_checksums.json",
                "--test-framework", "unittest", "--criteria-file", ".agent_harness/U1_criteria.txt",
            )
            self.assertEqual(vu1.returncode, 0, vu1.stdout + vu1.stderr)
            (root / ".agent_harness" / "U1_review.json").write_text(
                json.dumps({"unit_id": "U1", "verdict": "APPROVED", "findings": [], "summary": "ok"}),
                encoding="utf-8",
            )
            self.assertEqual(
                _run_in(
                    root, sys.executable, str(PILOT_GATE), "validate-report",
                    "--kind", "reviewer", "--file", ".agent_harness/U1_review.json",
                    "--record-receipt-dir", ".agent_harness",
                ).returncode,
                0,
            )
            (root / ".agent_harness" / "U1_msg.txt").write_text("fix U1\n", encoding="utf-8")
            cu1 = _run_in(
                root, sys.executable, str(PILOT_GATE), "commit-unit",
                "--unit-id", "U1", "--worktree", str(wt_u1),
                "--allowed-files", "src/app.py", "--msg-file", ".agent_harness/U1_msg.txt",
            )
            self.assertEqual(cu1.returncode, 0, cu1.stdout + cu1.stderr)

            # Patch, verify, review-approve & commit-unit U2 (conflicting line in src/app.py)
            (root / ".agent_harness" / "U2_criteria.txt").write_text("compute(2,None) == 2", encoding="utf-8")
            d2 = json.loads(
                _run_in(root, sys.executable, str(PILOT_GATE), "harness-integrity", "--harness-dir", ".agent_harness", "--unit-id", "U2").stdout
            )["digest"]
            (wt_u2 / "src" / "app.py").write_text(
                "def compute(a, b):\n    return a if b is None else a - b\n", encoding="utf-8"
            )
            f2p2 = f'"{sys.executable}" "{repro2}"'
            vu2 = _run_in(
                root, sys.executable, str(PILOT_GATE), "verify-unit",
                "--unit-id", "U2", "--finding-id", "F2", "--worktree", str(wt_u2),
                "--allowed-files", "src/app.py", "--expected-digest", d2,
                "--f2p-cmd", f2p2, "--p2p-cmd", suite_cmd,
                "--baseline-failures", ".agent_harness/baseline_failures.json",
                "--test-baseline", ".agent_harness/test_baseline_checksums.json",
                "--test-framework", "unittest", "--criteria-file", ".agent_harness/U2_criteria.txt",
            )
            self.assertEqual(vu2.returncode, 0, vu2.stdout + vu2.stderr)
            (root / ".agent_harness" / "U2_review.json").write_text(
                json.dumps({"unit_id": "U2", "verdict": "APPROVED", "findings": [], "summary": "ok"}),
                encoding="utf-8",
            )
            self.assertEqual(
                _run_in(
                    root, sys.executable, str(PILOT_GATE), "validate-report",
                    "--kind", "reviewer", "--file", ".agent_harness/U2_review.json",
                    "--record-receipt-dir", ".agent_harness",
                ).returncode,
                0,
            )
            (root / ".agent_harness" / "U2_msg.txt").write_text("fix U2\n", encoding="utf-8")
            cu2 = _run_in(
                root, sys.executable, str(PILOT_GATE), "commit-unit",
                "--unit-id", "U2", "--worktree", str(wt_u2),
                "--allowed-files", "src/app.py", "--msg-file", ".agent_harness/U2_msg.txt",
            )
            self.assertEqual(cu2.returncode, 0, cu2.stdout + cu2.stderr)

            # Stage 5: integrate-unit fast-forwards U1, hits REBASE_CONFLICT on U2, then succeeds on clean retry
            i1 = _run_in(
                root, sys.executable, str(PILOT_GATE), "integrate-unit",
                "--unit-id", "U1", "--worktree", str(wt_u1),
                "--f2p-cmd", f2p1, "--p2p-cmd", suite_cmd,
                "--baseline-failures", ".agent_harness/baseline_failures.json",
                "--test-framework", "unittest",
            )
            self.assertEqual(i1.returncode, 0, i1.stdout + i1.stderr)
            i1_data = json.loads(i1.stdout)
            self.assertEqual(i1_data["status"], "INTEGRATED")
            self.assertEqual(i1_data["mode"], "FAST_FORWARD")

            i2_conf = _run_in(
                root, sys.executable, str(PILOT_GATE), "integrate-unit",
                "--unit-id", "U2", "--worktree", str(wt_u2),
                "--f2p-cmd", f2p2, "--p2p-cmd", suite_cmd,
                "--baseline-failures", ".agent_harness/baseline_failures.json",
                "--test-framework", "unittest",
            )
            self.assertEqual(i2_conf.returncode, 1, i2_conf.stdout + i2_conf.stderr)
            i2_conf_data = json.loads(i2_conf.stdout)
            self.assertEqual(i2_conf_data["status"], "REBASE_CONFLICT")
            self.assertIn("src/app.py", i2_conf_data["conflicted_files"])

            # Stage 5 retry: remove worktree via clean-workspace <path>, recreate at updated candidate-fixes, re-verify, integrate
            self.assertEqual(_run_in(root, *clean_base, str(wt_u2)).returncode, 0)
            subprocess.run(
                ["git", "-C", str(root), "worktree", "add", "-q", "-B", "workflow/feature/U2", str(wt_u2), "workflow/candidate-fixes"],
                check=True,
            )
            (wt_u2 / "src" / "app.py").write_text(
                "def compute(a, b):\n    return a if b is None else a + b\n", encoding="utf-8"
            )
            vu2_retry = _run_in(
                root, sys.executable, str(PILOT_GATE), "verify-unit",
                "--unit-id", "U2", "--finding-id", "F2", "--worktree", str(wt_u2),
                "--allowed-files", "src/app.py", "--expected-digest", d2,
                "--f2p-cmd", f2p2, "--p2p-cmd", suite_cmd,
                "--baseline-failures", ".agent_harness/baseline_failures.json",
                "--test-baseline", ".agent_harness/test_baseline_checksums.json",
                "--test-framework", "unittest", "--criteria-file", ".agent_harness/U2_criteria.txt",
            )
            self.assertEqual(vu2_retry.returncode, 0, vu2_retry.stdout + vu2_retry.stderr)
            self.assertEqual(
                _run_in(
                    root, sys.executable, str(PILOT_GATE), "validate-report",
                    "--kind", "reviewer", "--file", ".agent_harness/U2_review.json",
                    "--record-receipt-dir", ".agent_harness",
                ).returncode,
                0,
            )
            (root / ".agent_harness" / "U2_msg.txt").write_text("fix U2 on top of U1\n", encoding="utf-8")
            cu2_retry = _run_in(
                root, sys.executable, str(PILOT_GATE), "commit-unit",
                "--unit-id", "U2", "--worktree", str(wt_u2),
                "--allowed-files", "src/app.py", "--msg-file", ".agent_harness/U2_msg.txt",
            )
            self.assertEqual(cu2_retry.returncode, 0, cu2_retry.stdout + cu2_retry.stderr)

            i2_ok = _run_in(
                root, sys.executable, str(PILOT_GATE), "integrate-unit",
                "--unit-id", "U2", "--worktree", str(wt_u2),
                "--f2p-cmd", f2p2, "--p2p-cmd", suite_cmd,
                "--baseline-failures", ".agent_harness/baseline_failures.json",
                "--test-framework", "unittest",
            )
            self.assertEqual(i2_ok.returncode, 0, i2_ok.stdout + i2_ok.stderr)
            i2_data = json.loads(i2_ok.stdout)
            self.assertEqual(i2_data["status"], "INTEGRATED")
            new_head = i2_data["commit_sha"]

            # Clean temp worktrees, compute diff-hash, advance state to Pass 2
            clean_mid = _run_in(root, *clean_base)
            self.assertEqual(clean_mid.returncode, 0, clean_mid.stdout + clean_mid.stderr)
            delta = _run_in(root, "git", "diff", f"{init_head}..workflow/candidate-fixes").stdout
            (root / ".agent_harness" / "iteration_delta.diff").write_text(delta, encoding="utf-8")
            dh = json.loads(
                _run_in(
                    root, sys.executable, str(PILOT_GATE), "diff-hash",
                    "--diff-file", ".agent_harness/iteration_delta.diff",
                    "--history-file", ".workflow_state.json", "--compact",
                ).stdout
            )
            self.assertFalse(dh["is_oscillating"])
            upd = json.loads(
                _run_in(
                    root, sys.executable, str(PILOT_GATE), "update-state",
                    "--state-file", ".workflow_state.json",
                    "--phase", "STAGE_5_ITERATION_DONE",
                    "--increment-iteration",
                    "--add-patch-hash", dh["current_hash"],
                    "--add-resolved", f"F1:{i1_data['commit_sha']}",
                    "--add-resolved", f"F2:{new_head}",
                    "--active-git-head", new_head,
                    "--iteration-start-head", new_head,
                ).stdout
            )
            self.assertEqual(upd["iterations_completed"], 1)
            self.assertEqual(upd["next_iteration"], 2)

            # Pass 2 diff-scoping sees src/app.py; clean finalize deactivates guard
            st = json.loads((root / ".workflow_state.json").read_text(encoding="utf-8"))
            self.assertEqual(st["previous_iteration_head"], init_head)
            diff_names = _run_in(
                root, "git", "diff", "--name-only", f"{st['previous_iteration_head']}..workflow/candidate-fixes"
            ).stdout.splitlines()
            self.assertEqual(diff_names, ["src/app.py"])

            clean_fin = _run_in(root, *clean_base, finalize_flag)
            self.assertEqual(clean_fin.returncode, 0, clean_fin.stdout + clean_fin.stderr)
            _, post_fin = _invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": "git push origin main"}}},
            )
            self.assertEqual(json.loads(post_fin), {})

            # Run 2: Advance main (including test file), verify unmerged candidate-fixes fails closed,
            # and --reset-integration-branch cleanly resets branch + wipes stale .agent_harness/
            shutil.rmtree(root / "tests" / "__pycache__", ignore_errors=True)
            (root / "tests" / "test_app.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_smoke(self):\n        self.assertEqual(1, 1)\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "-C", str(root), "add", "tests/test_app.py"], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "update test on main"], check=True)
            main_head2 = _run_in(root, "git", "rev-parse", "HEAD").stdout.strip()

            blocked_run2 = _run_in(root, *setup_base, fresh_flag)
            self.assertNotEqual(blocked_run2.returncode, 0)
            self.assertIn("unmerged commits", blocked_run2.stderr)

            reset_run2 = _run_in(root, *setup_base, fresh_flag, reset_int_flag)
            self.assertEqual(reset_run2.returncode, 0, reset_run2.stderr)
            self.assertEqual(json.loads(reset_run2.stdout)["integration_sha"], main_head2)
            self.assertFalse(repro1.exists())
            self.assertFalse((root / ".agent_harness" / "units").exists())

    def test_secret_env_scrubbing_and_pass_env_opt_in(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ)
            env["ANTHROPIC_API_KEY"] = "sk-ant-secret-test"
            env["GITHUB_TOKEN"] = "ghp_secret_test"
            env["PILOT_SAFE_VAR"] = "visible-ok"
            probe = (
                f'"{sys.executable}" -c '
                '"import os; print(os.environ.get(\'ANTHROPIC_API_KEY\', \'SCRUBBED\'), '
                'os.environ.get(\'GITHUB_TOKEN\', \'SCRUBBED\'), os.environ.get(\'PILOT_SAFE_VAR\', \'MISSING\'))"'
            )
            res = _run_in(
                Path(tmp),
                sys.executable,
                str(PILOT_GATE),
                "run-test-cmd",
                "--repo-dir",
                tmp,
                "--cmd",
                probe,
                env=env,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            tail = json.loads(res.stdout)["output_tail"]
            self.assertIn("SCRUBBED SCRUBBED visible-ok", tail)
            self.assertNotIn("sk-ant-secret-test", tail)

            res_pass = _run_in(
                Path(tmp),
                sys.executable,
                str(PILOT_GATE),
                "run-test-cmd",
                "--repo-dir",
                tmp,
                "--cmd",
                probe,
                "--pass-env",
                "ANTHROPIC_API_KEY",
                env=env,
            )
            self.assertEqual(res_pass.returncode, 0, res_pass.stdout + res_pass.stderr)
            tail_pass = json.loads(res_pass.stdout)["output_tail"]
            self.assertIn("sk-ant-secret-test SCRUBBED visible-ok", tail_pass)


if __name__ == "__main__":
    unittest.main()
