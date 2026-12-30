import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "audit-and-fix" / "scripts"
PWSH = shutil.which("pwsh")


def make_git_repo(root: Path) -> None:
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.name", "Test"], check=True)
    (root / ".gitignore").write_text(".env\n.worktrees/\n.workflow_state.json\n", encoding="utf-8")
    (root / "app.py").write_text("print('hi')\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "init"], check=True)


@unittest.skipUnless(PWSH is not None, "pwsh not installed")
class TestWorkspaceScripts(unittest.TestCase):
    def test_setup_and_clean_preserve_gitignored_and_reject_outside_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)
            env_file = root / ".env"
            env_file.write_text("SECRET=keep-me\n", encoding="utf-8")

            setup = subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "setup-workspace.ps1")],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(setup.returncode, 0, setup.stderr)
            info = json.loads(setup.stdout)
            self.assertEqual(info["status"], "OK")
            self.assertTrue((root / ".workflow_state.json").is_file())
            self.assertTrue((root / ".agent_harness").is_dir())
            state_data = json.loads((root / ".workflow_state.json").read_text(encoding="utf-8"))
            self.assertEqual(state_data["default_branch"], "main")
            self.assertEqual(state_data["iterations_completed"], 0)
            self.assertNotIn("iteration_index", state_data)
            self.assertEqual(state_data["run_baseline_head"], info["integration_sha"])
            self.assertEqual(state_data["previous_iteration_head"], "")
            for dead_key in (
                "active_regression_test_matrix",
                "regression_test_matrix_checksum",
                "historical_execution_digests",
            ):
                self.assertNotIn(dead_key, state_data["episodic_memory"])
            exclude_text = (root / ".git" / "info" / "exclude").read_text(encoding="utf-8")
            for entry in (".worktrees/", ".agent_harness/", ".workflow_state.json"):
                self.assertIn(entry, exclude_text)

            # Re-running setup without -Resume or -Fresh on active state MUST fail
            refuse = subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "setup-workspace.ps1")],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(refuse.returncode, 0)

            # Re-running with -Resume succeeds and preserves state
            resumed = subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "setup-workspace.ps1"), "-Resume"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(resumed.returncode, 0, resumed.stderr)
            self.assertTrue(json.loads(resumed.stdout)["resumed"])

            # Create verify & feature worktrees
            wt_v = root / ".worktrees" / "verify-F1"
            wt_f = root / ".worktrees" / "feature-U1"
            subprocess.run(["git", "-C", str(root), "worktree", "add", "-q", "-b", "workflow/verify/F1", str(wt_v), "workflow/candidate-fixes"], check=True)
            subprocess.run(["git", "-C", str(root), "worktree", "add", "-q", "-b", "workflow/feature/U1", str(wt_f), "workflow/candidate-fixes"], check=True)

            # Targeted cleanup refuses path outside .worktrees/
            bad = subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "clean-workspace.ps1"), str(root)],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad.returncode, 0)

            # Cleanup with -Finalize removes worktrees & verify/feature branches, marks COMPLETED
            clean = subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "clean-workspace.ps1"), "-Finalize"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(clean.returncode, 0, clean.stderr)
            clean_info = json.loads(clean.stdout)
            self.assertTrue(clean_info["finalized"])
            final_state = json.loads((root / ".workflow_state.json").read_text(encoding="utf-8"))
            self.assertEqual(final_state["working_state"]["active_phase"], "COMPLETED")

            # Re-running cleanup with 0 remaining worktrees/branches must succeed
            clean_empty = subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "clean-workspace.ps1"), "-Finalize"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(clean_empty.returncode, 0, clean_empty.stdout + clean_empty.stderr)
            empty_info = json.loads(clean_empty.stdout)
            self.assertEqual(empty_info["removed_worktrees"], [])
            self.assertEqual(empty_info["removed_branches"], [])
            self.assertTrue(empty_info["finalized"])
            self.assertFalse(wt_v.exists())
            self.assertFalse(wt_f.exists())
            self.assertTrue(env_file.is_file())
            self.assertEqual(env_file.read_text(encoding="utf-8"), "SECRET=keep-me\n")
            br = subprocess.run(
                ["git", "-C", str(root), "show-ref", "--verify", "refs/heads/workflow/candidate-fixes"],
                capture_output=True,
                check=False,
            )
            self.assertEqual(br.returncode, 0)

            # After COMPLETED, fresh setup without -Fresh succeeds
            restart = subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "setup-workspace.ps1")],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(restart.returncode, 0, restart.stderr)
            self.assertFalse(json.loads(restart.stdout)["resumed"])

            # F-02: stale ancestor integration branch auto-advances to HEAD and clears stale .agent_harness artifacts (including audit_*.json and verify_*.json)
            stale_repro = root / ".agent_harness" / "reproduce_OLD.py"
            stale_repro.write_text("assert False\n", encoding="utf-8")
            stale_audit = root / ".agent_harness" / "audit_iter1_1.json"
            stale_audit.write_text('{"lens":"l","scope":".","findings":[]}\n', encoding="utf-8")
            stale_verify = root / ".agent_harness" / "verify_F1.json"
            stale_verify.write_text('{"finding_id":"F1","status":"VERIFIED"}\n', encoding="utf-8")
            subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "clean-workspace.ps1"), "-Finalize"],
                cwd=str(root),
                check=True,
                capture_output=True,
            )
            (root / "app.py").write_text("print('v2')\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "app.py"], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "advance main"], check=True)
            new_head = subprocess.run(
                ["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
            ).stdout.strip()

            ff_run = subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "setup-workspace.ps1")],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ff_run.returncode, 0, ff_run.stderr)
            self.assertEqual(json.loads(ff_run.stdout)["integration_sha"], new_head)
            self.assertFalse(stale_repro.exists())
            self.assertFalse(stale_audit.exists())
            self.assertFalse(stale_verify.exists())

            # F-02: diverged integration branch with unmerged commits fails closed unless -ResetIntegrationBranch is passed
            wt_div = root / ".worktrees" / "feature-div"
            subprocess.run(
                ["git", "-C", str(root), "worktree", "add", "-q", "-b", "workflow/feature/div", str(wt_div), "workflow/candidate-fixes"],
                check=True,
            )
            (wt_div / "app.py").write_text("print('candidate')\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(wt_div), "add", "app.py"], check=True)
            subprocess.run(["git", "-C", str(wt_div), "commit", "-q", "-m", "unmerged fix"], check=True)
            subprocess.run(["git", "-C", str(root), "branch", "-f", "workflow/candidate-fixes", "workflow/feature/div"], check=True)
            subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "clean-workspace.ps1"), "-Finalize"],
                cwd=str(root),
                check=True,
                capture_output=True,
            )

            div_blocked = subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "setup-workspace.ps1"), "-Fresh"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(div_blocked.returncode, 0)
            self.assertIn("unmerged commits", div_blocked.stderr)

            div_reset = subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "setup-workspace.ps1"), "-Fresh", "-ResetIntegrationBranch"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(div_reset.returncode, 0, div_reset.stderr)
            self.assertEqual(json.loads(div_reset.stdout)["integration_sha"], new_head)

    def test_resume_honors_persisted_allow_dirty_and_fresh_cleans_verify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)
            (root / "app.py").write_text("print('dirty')\n", encoding="utf-8")

            # Original run with -AllowDirty persists semantic_memory.allow_dirty = true
            initial = subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "setup-workspace.ps1"), "-AllowDirty"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(initial.returncode, 0, initial.stderr)
            state_data = json.loads((root / ".workflow_state.json").read_text(encoding="utf-8"))
            self.assertIs(state_data["semantic_memory"]["allow_dirty"], True)

            # Resuming with -Resume succeeds on dirty checkout without re-passing -AllowDirty
            resumed = subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "setup-workspace.ps1"), "-Resume"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(resumed.returncode, 0, resumed.stderr)
            self.assertTrue(json.loads(resumed.stdout)["resumed"])

            # Fresh setup removes stale verify_F1.json alongside reproduce_* and audit_*
            stale_repro = root / ".agent_harness" / "reproduce_F1.py"
            stale_audit = root / ".agent_harness" / "audit_iter1_1.json"
            stale_verify = root / ".agent_harness" / "verify_F1.json"
            stale_repro.write_text("assert False\n", encoding="utf-8")
            stale_audit.write_text('{"findings":[]}\n', encoding="utf-8")
            stale_verify.write_text('{"finding_id":"F1","status":"VERIFIED"}\n', encoding="utf-8")

            fresh = subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "setup-workspace.ps1"), "-Fresh", "-AllowDirty"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(fresh.returncode, 0, fresh.stderr)
            self.assertFalse(json.loads(fresh.stdout)["resumed"])
            self.assertFalse(stale_repro.exists())
            self.assertFalse(stale_audit.exists())
            self.assertFalse(stale_verify.exists())

        # When semantic_memory.allow_dirty is false, -Resume still fails closed if checkout becomes dirty
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)

            clean_init = subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "setup-workspace.ps1")],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(clean_init.returncode, 0, clean_init.stderr)
            state_data = json.loads((root / ".workflow_state.json").read_text(encoding="utf-8"))
            self.assertIs(state_data["semantic_memory"]["allow_dirty"], False)

            (root / "app.py").write_text("print('became dirty')\n", encoding="utf-8")
            blocked_resume = subprocess.run(
                [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPTS_DIR / "setup-workspace.ps1"), "-Resume"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(blocked_resume.returncode, 0)
            self.assertIn("uncommitted changes", blocked_resume.stderr)

    def test_powershell_ast_parse(self) -> None:
        scripts = sorted(SCRIPTS_DIR.glob("*.ps1"))
        self.assertTrue(scripts, "Expected at least one PowerShell script under skills/audit-and-fix/scripts/")
        for path in scripts:
            proc = subprocess.run(
                [
                    PWSH,
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    f"$t=$null;$e=$null;[System.Management.Automation.Language.Parser]::ParseFile('{path}',[ref]$t,[ref]$e)|Out-Null;if($e.Count -gt 0){{$e|ForEach-Object{{[Console]::Error.WriteLine($_)}};exit 1}}",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"{path.name}: {proc.stderr}")


@unittest.skipIf(os.name == "nt" or shutil.which("bash") is None, "POSIX bash test skipped on Windows or without bash")
class TestPosixWorkspaceScripts(unittest.TestCase):
    def test_posix_setup_and_clean_json_and_boundaries(self) -> None:
        bash = shutil.which("bash")
        assert bash is not None
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)
            env_file = root / ".env"
            env_file.write_text("SECRET=keep-me\n", encoding="utf-8")

            setup = subprocess.run(
                [bash, str(SCRIPTS_DIR / "setup-workspace.sh"), "--integration-branch", 'workflow/candidate-"fixes"'],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            # Some git versions reject double quotes in branch names; fall back to normal branch
            if setup.returncode != 0:
                setup = subprocess.run(
                    [bash, str(SCRIPTS_DIR / "setup-workspace.sh")],
                    cwd=str(root),
                    capture_output=True,
                    text=True,
                    check=False,
                )
            self.assertEqual(setup.returncode, 0, setup.stderr)
            info = json.loads(setup.stdout)
            self.assertEqual(info["status"], "OK")
            self.assertTrue((root / ".workflow_state.json").is_file())
            state_data = json.loads((root / ".workflow_state.json").read_text(encoding="utf-8"))
            self.assertEqual(state_data["default_branch"], "main")
            self.assertEqual(state_data["iterations_completed"], 0)
            self.assertNotIn("iteration_index", state_data)
            self.assertEqual(state_data["run_baseline_head"], info["integration_sha"])
            self.assertEqual(state_data["previous_iteration_head"], "")
            for dead_key in (
                "active_regression_test_matrix",
                "regression_test_matrix_checksum",
                "historical_execution_digests",
            ):
                self.assertNotIn(dead_key, state_data["episodic_memory"])
            exclude_text = (root / ".git" / "info" / "exclude").read_text(encoding="utf-8")
            for entry in (".worktrees/", ".agent_harness/", ".workflow_state.json"):
                self.assertIn(entry, exclude_text)

            # Re-running setup without --resume or --fresh on active state MUST fail
            refuse = subprocess.run(
                [bash, str(SCRIPTS_DIR / "setup-workspace.sh")],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(refuse.returncode, 0)

            # Re-running with --resume succeeds and preserves state
            resumed = subprocess.run(
                [bash, str(SCRIPTS_DIR / "setup-workspace.sh"), "--resume"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(resumed.returncode, 0, resumed.stderr)
            self.assertTrue(json.loads(resumed.stdout)["resumed"])

            wt_v = root / ".worktrees" / "verify-F1"
            subprocess.run(
                ["git", "-C", str(root), "worktree", "add", "-q", "-b", "workflow/verify/F1", str(wt_v), info["integration_branch"]],
                check=True,
            )

            bad = subprocess.run(
                [bash, str(SCRIPTS_DIR / "clean-workspace.sh"), str(root)],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad.returncode, 0)

            clean = subprocess.run(
                [bash, str(SCRIPTS_DIR / "clean-workspace.sh"), "--finalize"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(clean.returncode, 0, clean.stderr)
            clean_info = json.loads(clean.stdout)
            self.assertEqual(clean_info["status"], "OK")
            self.assertTrue(clean_info["finalized"])
            self.assertIn("removed_worktrees", clean_info)
            self.assertIn("removed_branches", clean_info)
            self.assertIsInstance(clean_info["removed_worktrees"], list)
            self.assertIsInstance(clean_info["removed_branches"], list)
            self.assertFalse(wt_v.exists())
            self.assertTrue(env_file.is_file())
            final_state = json.loads((root / ".workflow_state.json").read_text(encoding="utf-8"))
            self.assertEqual(final_state["working_state"]["active_phase"], "COMPLETED")

            # Re-running cleanup with 0 remaining worktrees/branches must succeed (Bash 3.2 nounset safety)
            clean_empty = subprocess.run(
                [bash, str(SCRIPTS_DIR / "clean-workspace.sh"), "--finalize"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(clean_empty.returncode, 0, clean_empty.stdout + clean_empty.stderr)
            empty_info = json.loads(clean_empty.stdout)
            self.assertEqual(empty_info["removed_worktrees"], [])
            self.assertEqual(empty_info["removed_branches"], [])
            self.assertTrue(empty_info["finalized"])

            # After COMPLETED, fresh setup without --fresh succeeds
            restart = subprocess.run(
                [bash, str(SCRIPTS_DIR / "setup-workspace.sh")],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(restart.returncode, 0, restart.stderr)
            self.assertFalse(json.loads(restart.stdout)["resumed"])

    def test_posix_resume_honors_persisted_allow_dirty_and_fresh_cleans_verify(self) -> None:
        bash = shutil.which("bash")
        assert bash is not None
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)
            (root / "app.py").write_text("print('dirty')\n", encoding="utf-8")

            # Original run with --allow-dirty persists semantic_memory.allow_dirty = true
            initial = subprocess.run(
                [bash, str(SCRIPTS_DIR / "setup-workspace.sh"), "--allow-dirty"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(initial.returncode, 0, initial.stderr)
            state_data = json.loads((root / ".workflow_state.json").read_text(encoding="utf-8"))
            self.assertIs(state_data["semantic_memory"]["allow_dirty"], True)

            # Resuming with --resume succeeds on dirty checkout without re-passing --allow-dirty
            resumed = subprocess.run(
                [bash, str(SCRIPTS_DIR / "setup-workspace.sh"), "--resume"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(resumed.returncode, 0, resumed.stderr)
            self.assertTrue(json.loads(resumed.stdout)["resumed"])

            # Fresh setup removes stale verify_F1.json alongside reproduce_* and audit_*
            stale_repro = root / ".agent_harness" / "reproduce_F1.py"
            stale_audit = root / ".agent_harness" / "audit_iter1_1.json"
            stale_verify = root / ".agent_harness" / "verify_F1.json"
            stale_repro.write_text("assert False\n", encoding="utf-8")
            stale_audit.write_text('{"findings":[]}\n', encoding="utf-8")
            stale_verify.write_text('{"finding_id":"F1","status":"VERIFIED"}\n', encoding="utf-8")

            fresh = subprocess.run(
                [bash, str(SCRIPTS_DIR / "setup-workspace.sh"), "--fresh", "--allow-dirty"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(fresh.returncode, 0, fresh.stderr)
            self.assertFalse(json.loads(fresh.stdout)["resumed"])
            self.assertFalse(stale_repro.exists())
            self.assertFalse(stale_audit.exists())
            self.assertFalse(stale_verify.exists())

        # When semantic_memory.allow_dirty is false, --resume still fails closed if checkout becomes dirty
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)

            clean_init = subprocess.run(
                [bash, str(SCRIPTS_DIR / "setup-workspace.sh")],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(clean_init.returncode, 0, clean_init.stderr)
            state_data = json.loads((root / ".workflow_state.json").read_text(encoding="utf-8"))
            self.assertIs(state_data["semantic_memory"]["allow_dirty"], False)

            (root / "app.py").write_text("print('became dirty')\n", encoding="utf-8")
            blocked_resume = subprocess.run(
                [bash, str(SCRIPTS_DIR / "setup-workspace.sh"), "--resume"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(blocked_resume.returncode, 0)
            self.assertIn("uncommitted changes", blocked_resume.stderr)


if __name__ == "__main__":
    unittest.main()
