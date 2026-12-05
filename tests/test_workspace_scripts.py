import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "verify-and-fix" / "scripts"
SETUP_PS1 = SCRIPTS_DIR / "setup-workspace.ps1"
CLEAN_PS1 = SCRIPTS_DIR / "clean-workspace.ps1"
SETUP_SH = SCRIPTS_DIR / "setup-workspace.sh"
CLEAN_SH = SCRIPTS_DIR / "clean-workspace.sh"


def _find_pwsh():
    return shutil.which("pwsh")


def _find_usable_bash():
    candidates = []
    if sys.platform.startswith("win"):
        candidates.extend([
            r"C:\Program Files\Git\bin\bash.exe",
            r"C:\Program Files (x86)\Git\bin\bash.exe",
        ])
    which_bash = shutil.which("bash")
    if which_bash:
        if not (sys.platform.startswith("win") and which_bash.lower().endswith(r"\system32\bash.exe")):
            candidates.append(which_bash)
    for cand in candidates:
        if cand and os.path.isfile(cand):
            try:
                probe = subprocess.run(
                    [cand, "-c", "command -v git >/dev/null 2>&1"],
                    capture_output=True,
                    timeout=10,
                )
                if probe.returncode == 0:
                    return cand
            except Exception:
                continue
    return None


PWSH_EXE = _find_pwsh()
BASH_EXE = _find_usable_bash()


def _git(repo_dir, *args, check=True):
    return subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=check,
        timeout=30,
    )


def _init_repo(repo_dir):
    _git(repo_dir, "init", "-b", "main")
    _git(repo_dir, "config", "user.email", "test@example.com")
    _git(repo_dir, "config", "user.name", "Test User")
    _git(repo_dir, "config", "core.autocrlf", "false")
    (repo_dir / ".gitignore").write_text(".env\n", encoding="utf-8")
    (repo_dir / "src").mkdir(exist_ok=True)
    (repo_dir / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo_dir, "add", ".gitignore", "src/app.py")
    _git(repo_dir, "commit", "-m", "initial commit")


def _run_ps1(script_path, cwd, *args):
    return subprocess.run(
        [PWSH_EXE, "-NoProfile", "-NonInteractive", "-File", str(script_path), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )


def _run_sh(script_path, cwd, *args, env_overrides=None):
    env = os.environ.copy()
    if env_overrides:
        env.update(env_overrides)
    script_posix = str(script_path).replace("\\", "/")
    return subprocess.run(
        [BASH_EXE, script_posix, *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=60,
    )


class _WorkspaceScriptMixin:
    """Shared behavioral contract assertions for both .ps1 and .sh workspace scripts."""

    def _exec_setup(self, cwd, allow_dirty=False, resume=False, fresh=False):
        raise NotImplementedError

    def _exec_clean(self, cwd, worktree_path=None, reset_root=False):
        raise NotImplementedError

    def test_no_arg_clean_preserves_env_and_allow_dirty_while_pruning_workflow_worktrees(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            _init_repo(repo)
            (repo / ".env").write_text("SECRET=123\n", encoding="utf-8")
            (repo / "src" / "app.py").write_text("x = 2  # uncommitted dirty edit\n", encoding="utf-8")

            res_setup = self._exec_setup(repo, allow_dirty=True)
            self.assertEqual(res_setup.returncode, 0, msg=res_setup.stdout + res_setup.stderr)

            wt_feat = repo / ".worktrees" / "feature-1"
            wt_ver = repo / ".worktrees" / "verify-1"
            _git(repo, "worktree", "add", "-b", "workflow/feature/1", str(wt_feat), "workflow/candidate-fixes")
            _git(repo, "worktree", "add", "-b", "workflow/verify/1", str(wt_ver), "workflow/candidate-fixes")

            res_clean = self._exec_clean(repo)
            self.assertEqual(res_clean.returncode, 0, msg=res_clean.stdout + res_clean.stderr)

            self.assertTrue((repo / ".env").is_file())
            self.assertEqual((repo / ".env").read_text(encoding="utf-8"), "SECRET=123\n")
            self.assertEqual((repo / "src" / "app.py").read_text(encoding="utf-8"), "x = 2  # uncommitted dirty edit\n")
            self.assertFalse(wt_feat.exists())
            self.assertFalse(wt_ver.exists())

            branches = _git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads/").stdout.splitlines()
            self.assertNotIn("workflow/feature/1", branches)
            self.assertNotIn("workflow/verify/1", branches)
            self.assertIn("workflow/candidate-fixes", branches)

    def test_targeted_clean_rejects_src_dot_and_nonexistent(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            _init_repo(repo)
            (repo / ".env").write_text("KEEP=1\n", encoding="utf-8")

            for bad_target in ["src", ".", "nonexistent"]:
                res = self._exec_clean(repo, worktree_path=bad_target)
                self.assertNotEqual(res.returncode, 0, msg=f"Expected failure for {bad_target}: {res.stdout}")
                self.assertTrue((repo / "src" / "app.py").is_file(), msg=f"src/app.py damaged by {bad_target}")
                self.assertTrue((repo / ".env").is_file())

    def test_unrelated_external_worktree_and_user_feature_branch_survive(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "repo"
            repo.mkdir()
            _init_repo(repo)
            _git(repo, "branch", "feature/user-branch")

            ext_wt = base / "external-wt"
            _git(repo, "worktree", "add", "-b", "other-topic", str(ext_wt), "HEAD")
            try:
                wf_wt = repo / ".worktrees" / "feature-2"
                _git(repo, "worktree", "add", "-b", "workflow/feature/2", str(wf_wt), "HEAD")

                res_clean = self._exec_clean(repo)
                self.assertEqual(res_clean.returncode, 0, msg=res_clean.stdout + res_clean.stderr)

                self.assertTrue(ext_wt.is_dir())
                self.assertFalse(wf_wt.exists())

                branches = _git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads/").stdout.splitlines()
                self.assertIn("feature/user-branch", branches)
                self.assertIn("other-topic", branches)
                self.assertNotIn("workflow/feature/2", branches)
            finally:
                _git(repo, "worktree", "remove", "--force", str(ext_wt), check=False)

    def test_subdirectory_setup_anchors_to_root_and_handles_advancing_main_and_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            _init_repo(repo)
            sub = repo / "src"

            # Run from src/ subdirectory
            res1 = self._exec_setup(sub)
            self.assertEqual(res1.returncode, 0, msg=res1.stdout + res1.stderr)
            self.assertTrue((repo / ".agent_harness" / "ast_cache").is_dir())
            self.assertTrue((repo / ".workflow_state.json").is_file())
            self.assertFalse((sub / ".agent_harness").exists())
            self.assertFalse((sub / ".workflow_state.json").exists())

            cand_sha1 = _git(repo, "rev-parse", "workflow/candidate-fixes").stdout.strip()
            state1 = json.loads((repo / ".workflow_state.json").read_text(encoding="utf-8"))
            self.assertNotIn("$schema", state1)
            self.assertEqual(state1["iteration_start_head"], cand_sha1)
            self.assertEqual(state1["active_git_head"], cand_sha1)

            # Advance main; stale workflow/candidate-fixes is strict ancestor and fast-forwards
            (repo / "src" / "app.py").write_text("x = 10\n", encoding="utf-8")
            _git(repo, "add", "src/app.py")
            _git(repo, "commit", "-m", "advance main")
            main_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()

            # Inject legacy "$schema" to verify Update-WorkflowStateHeads strips it
            state1["$schema"] = "http://json-schema.org/draft-07/schema#"
            (repo / ".workflow_state.json").write_text(json.dumps(state1), encoding="utf-8")

            res2 = self._exec_setup(sub)
            self.assertEqual(res2.returncode, 0, msg=res2.stdout + res2.stderr)
            cand_sha2 = _git(repo, "rev-parse", "workflow/candidate-fixes").stdout.strip()
            self.assertEqual(cand_sha2, main_sha)

            state2 = json.loads((repo / ".workflow_state.json").read_text(encoding="utf-8"))
            self.assertNotIn("$schema", state2)
            self.assertEqual(state2["iteration_start_head"], main_sha)

            # Create an unmerged commit on workflow/candidate-fixes and verify safe refusal vs --resume
            _git(repo, "checkout", "workflow/candidate-fixes")
            (repo / "src" / "app.py").write_text("x = 20\n", encoding="utf-8")
            _git(repo, "add", "src/app.py")
            _git(repo, "commit", "-m", "candidate fix")
            unmerged_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
            _git(repo, "checkout", "main")

            res_refuse = self._exec_setup(repo)
            self.assertNotEqual(res_refuse.returncode, 0)

            res_resume = self._exec_setup(repo, resume=True)
            self.assertEqual(res_resume.returncode, 0, msg=res_resume.stdout + res_resume.stderr)
            state3 = json.loads((repo / ".workflow_state.json").read_text(encoding="utf-8"))
            self.assertEqual(state3["iteration_start_head"], unmerged_sha)

            res_fresh = self._exec_setup(repo, fresh=True)
            self.assertEqual(res_fresh.returncode, 0, msg=res_fresh.stdout + res_fresh.stderr)
            self.assertEqual(_git(repo, "rev-parse", "workflow/candidate-fixes").stdout.strip(), main_sha)


@unittest.skipUnless(PWSH_EXE, "PowerShell (pwsh) not available")
class TestPowerShellWorkspaceScripts(_WorkspaceScriptMixin, unittest.TestCase):
    def _exec_setup(self, cwd, allow_dirty=False, resume=False, fresh=False):
        args = []
        if allow_dirty:
            args.append("-AllowDirty")
        if resume:
            args.append("-Resume")
        if fresh:
            args.append("-Fresh")
        return _run_ps1(SETUP_PS1, cwd, *args)

    def _exec_clean(self, cwd, worktree_path=None, reset_root=False):
        args = []
        if worktree_path is not None:
            args.extend(["-WorktreePath", worktree_path])
        if reset_root:
            args.append("-ResetRoot")
        return _run_ps1(CLEAN_PS1, cwd, *args)


@unittest.skipUnless(BASH_EXE, "POSIX bash with git not available")
class TestBashWorkspaceScripts(_WorkspaceScriptMixin, unittest.TestCase):
    def _exec_setup(self, cwd, allow_dirty=False, resume=False, fresh=False):
        args = []
        if allow_dirty:
            args.append("--allow-dirty")
        if resume:
            args.append("--resume")
        if fresh:
            args.append("--fresh")
        return _run_sh(SETUP_SH, cwd, *args)

    def _exec_clean(self, cwd, worktree_path=None, reset_root=False):
        args = []
        if worktree_path is not None:
            args.extend(["--worktree", worktree_path])
        if reset_root:
            args.append("--reset-root")
        return _run_sh(CLEAN_SH, cwd, *args)

    def test_allow_dirty_env_var_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            _init_repo(repo)
            (repo / "src" / "app.py").write_text("x = 99\n", encoding="utf-8")
            res = _run_sh(SETUP_SH, repo, env_overrides={"ALLOW_DIRTY": "true"})
            self.assertEqual(res.returncode, 0, msg=res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main()
