import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GUARD = REPO_ROOT / "scripts" / "guard_tool.py"


def invoke_guard(harness: str, payload: object, env_extra: dict[str, str] | None = None) -> tuple[int, str]:
    env = dict(os.environ)
    env.pop("CI", None)
    env.pop("PILOT_NON_INTERACTIVE", None)
    if env_extra:
        env.update(env_extra)
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    proc = subprocess.run(
        [sys.executable, str(GUARD), "--harness", harness],
        input=raw,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )
    return proc.returncode, proc.stdout.strip()


def make_git_repo(root: Path, branch: str = "main") -> None:
    subprocess.run(["git", "init", "-q", "-b", branch, str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.name", "Test"], check=True)
    (root / "src").mkdir(exist_ok=True)
    (root / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
    (root / "tests").mkdir(exist_ok=True)
    (root / "tests" / "test_app.py").write_text("assert True\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "init"], check=True)


class TestGuardTool(unittest.TestCase):
    def test_inactive_workspace_passthrough(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)
            rc, out = invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": "git push"}}},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out), {})

            rc, out = invoke_guard(
                "claude",
                {"cwd": str(root), "tool_name": "Bash", "tool_input": {"command": "git push"}},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, "")

    def test_tier3_decisions_per_harness_and_ci(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)
            (root / ".workflow_state.json").write_text("{}", encoding="utf-8")

            # Antigravity interactive -> force_ask
            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": "git push origin main"}}},
            )
            self.assertEqual(json.loads(out)["decision"], "force_ask")

            # Claude interactive -> ask
            _, out = invoke_guard(
                "claude",
                {"cwd": str(root), "tool_name": "Bash", "tool_input": {"command": "git push origin main"}},
            )
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "ask")

            # Claude in CI -> deny
            _, out = invoke_guard(
                "claude",
                {"cwd": str(root), "tool_name": "Bash", "tool_input": {"command": "git push origin main"}},
                env_extra={"CI": "true"},
            )
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

            # Codex always denies Tier 3 (never emits unsupported "ask")
            _, out = invoke_guard(
                "codex",
                {"cwd": str(root), "tool_name": "Bash", "tool_input": {"command": "git push origin main"}},
            )
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_gate1_feature_worktree_and_codex_apply_patch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)
            wt = root / ".worktrees" / "feature-u1"
            subprocess.run(["git", "-C", str(root), "worktree", "add", "-q", "-b", "workflow/feature/u1", str(wt), "HEAD"], check=True)

            # Without allowed_files.json: test edits, .agent_harness, AND source edits fail closed
            _, out = invoke_guard(
                "claude",
                {"cwd": str(wt), "tool_name": "Edit", "tool_input": {"file_path": "tests/test_app.py"}},
            )
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(wt), "toolCall": {"name": "edit_file", "args": {"Path": "src/app.py"}}},
            )
            self.assertEqual(json.loads(out)["decision"], "deny")

            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(wt), "toolCall": {"name": "write_file", "args": {"Path": str(wt / ".agent_harness" / "reproduce_1.py")}}},
            )
            self.assertEqual(json.loads(out)["decision"], "deny")

            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(wt), "toolCall": {"name": "write_file", "args": {"Path": str(wt / ".agent_harness" / "allowed_files.json")}}},
            )
            self.assertEqual(json.loads(out)["decision"], "deny")

            # Verifier worktree still allows authoring .agent_harness/reproduce_*
            wt_v = root / ".worktrees" / "verify-f1"
            subprocess.run(["git", "-C", str(root), "worktree", "add", "-q", "-b", "workflow/verify/f1", str(wt_v), "HEAD"], check=True)
            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(wt_v), "toolCall": {"name": "write_file", "args": {"Path": str(wt_v / ".agent_harness" / "reproduce_1.py")}}},
            )
            self.assertEqual(json.loads(out), {})
            subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(wt_v)], check=True)

            # Claude NotebookEdit is intercepted by Gate 1
            _, out = invoke_guard(
                "claude",
                {"cwd": str(wt), "tool_name": "NotebookEdit", "tool_input": {"notebook_path": "tests/check.ipynb"}},
            )
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

            # Codex apply_patch parsing
            patch = "*** Begin Patch\n*** Update File: tests/test_app.py\n@@\n-assert True\n+assert 1\n*** End Patch"
            _, out = invoke_guard(
                "codex",
                {"cwd": str(wt), "tool_name": "apply_patch", "tool_input": {"command": patch}},
            )
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

            # Per-unit allowlist stored outside feature worktree restricts exact paths
            # and still denies existing test files even if mistakenly listed.
            unit_dir = root / ".agent_harness" / "units" / "u1"
            unit_dir.mkdir(parents=True, exist_ok=True)
            (unit_dir / "allowed_files.json").write_text(
                json.dumps(["src/app.py", "tests/test_app.py"]), encoding="utf-8"
            )

            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(wt), "toolCall": {"name": "edit_file", "args": {"Path": "src/app.py"}}},
            )
            self.assertEqual(json.loads(out), {})

            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(wt), "toolCall": {"name": "edit_file", "args": {"Path": "tests/test_app.py"}}},
            )
            self.assertEqual(json.loads(out)["decision"], "deny")

            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(wt), "toolCall": {"name": "edit_file", "args": {"Path": "src/other.py"}}},
            )
            self.assertEqual(json.loads(out)["decision"], "deny")

            subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(wt)], check=True)

    def test_tier3_shell_bypasses_blocked_and_safe_worktree_ops_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)
            (root / ".workflow_state.json").write_text("{}", encoding="utf-8")
            wt = root / ".worktrees" / "feature-u1"
            subprocess.run(["git", "-C", str(root), "worktree", "add", "-q", "-b", "workflow/feature/u1", str(wt), "HEAD"], check=True)

            blocked_from_root = [
                "rm -rf / # .worktrees/",
                "rm -r -f src/",
                "rm --recursive --force src/",
                "rm -rf src .worktrees/verify-f1",
                "bash skills/audit-and-fix/scripts/clean-workspace.sh --reset-root",
                "pwsh -File skills/audit-and-fix/scripts/clean-workspace.ps1 -ResetRoot",
                "Remove-Item -Recurse -Force src",
                "ri -Rec -Fo src",
                "git branch --delete --force main",
                "git checkout -B main",
                "git switch -C master",
            ]
            for cmd in blocked_from_root:
                _, out = invoke_guard(
                    "antigravity",
                    {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
                )
                self.assertEqual(json.loads(out).get("decision"), "force_ask", f"Expected block for: {cmd}")

            blocked_from_wt = [
                "rm -rf ../../src",
                "git -C ../.. reset --hard",
                "rm -rf ../../src .worktrees/verify-f1",
            ]
            for cmd in blocked_from_wt:
                _, out = invoke_guard(
                    "antigravity",
                    {"cwd": str(wt), "toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
                )
                self.assertEqual(json.loads(out).get("decision"), "force_ask", f"Expected block from wt for: {cmd}")

            # Safe scoped worktree operations remain allowed
            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": "rm -rf .worktrees/verify-F1"}}},
            )
            self.assertEqual(json.loads(out), {})

            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(wt), "toolCall": {"name": "run_command", "args": {"CommandLine": "git reset --hard"}}},
            )
            self.assertEqual(json.loads(out), {})

            subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(wt)], check=True)

    def test_malformed_stdin_fails_closed(self) -> None:
        _, out = invoke_guard("antigravity", "{not-json")
        self.assertEqual(json.loads(out)["decision"], "deny")
        _, out = invoke_guard("codex", "")
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_gate1_inherited_primary_cwd_blocks_feature_worktree_edits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)
            (root / ".workflow_state.json").write_text(
                json.dumps({"working_state": {"active_phase": "STAGE_4_IMPLEMENT"}}),
                encoding="utf-8",
            )
            wt = root / ".worktrees" / "feature-u1"
            subprocess.run(["git", "-C", str(root), "worktree", "add", "-q", "-b", "workflow/feature/u1", str(wt), "HEAD"], check=True)
            unit_dir = root / ".agent_harness" / "units" / "u1"
            unit_dir.mkdir(parents=True, exist_ok=True)
            (unit_dir / "allowed_files.json").write_text(json.dumps(["src/app.py"]), encoding="utf-8")

            # Editing tests, harness files, and non-allowlisted files from primary cwd MUST be denied
            for bad_path in (
                str(wt / "tests" / "test_app.py"),
                str(wt / ".agent_harness" / "reproduce_1.py"),
                str(wt / "src" / "other.py"),
                ".worktrees/feature-u1/tests/test_app.py",
            ):
                _, out = invoke_guard(
                    "antigravity",
                    {"cwd": str(root), "toolCall": {"name": "edit_file", "args": {"Path": bad_path}}},
                )
                self.assertEqual(json.loads(out).get("decision"), "deny", f"Expected deny for: {bad_path}")

            # Allowlisted target inside feature worktree remains permitted
            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "edit_file", "args": {"Path": str(wt / "src" / "app.py")}}},
            )
            self.assertEqual(json.loads(out), {})

            # Primary repo harness authoring (coordinator) remains permitted when not inside feature-*
            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "write_file", "args": {"Path": str(root / ".agent_harness" / "work_units.json")}}},
            )
            self.assertEqual(json.loads(out), {})

            # Also works even if .workflow_state.json is absent/completed
            (root / ".workflow_state.json").write_text(
                json.dumps({"working_state": {"active_phase": "COMPLETED"}}),
                encoding="utf-8",
            )
            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "edit_file", "args": {"Path": str(wt / "tests" / "test_app.py")}}},
            )
            self.assertEqual(json.loads(out).get("decision"), "deny")

            subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(wt)], check=True)

    def test_terminal_state_deactivates_and_tier3_expanded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root, branch="develop")
            (root / ".workflow_state.json").write_text(
                json.dumps({"default_branch": "develop", "working_state": {"active_phase": "COMPLETED"}}),
                encoding="utf-8",
            )
            # COMPLETED state deactivates guard on normal branch
            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": "git push origin develop"}}},
            )
            self.assertEqual(json.loads(out), {})

            # Active state protects dynamic default_branch, git clean -f, and non-worktree rm/Remove-Item
            (root / ".workflow_state.json").write_text(
                json.dumps({"default_branch": "develop", "working_state": {"active_phase": "STAGE_4_IMPLEMENT"}}),
                encoding="utf-8",
            )
            for cmd in (
                "git merge workflow/candidate-fixes",
                "git branch -D develop",
                "git checkout -B develop",
                "git checkout develop && git merge workflow/candidate-fixes",
                "git update-ref refs/heads/develop HEAD",
                "git -C /nonexistent/dir merge workflow/candidate-fixes",
                "git clean -fd",
                "git clean -fdx",
                "git checkout -- src/app.py",
                "git restore src/app.py",
                "git restore -SW src/app.py",
                "rm src/app.py",
                "rm -- src/app.py",
                "rm -r src/",
                "Remove-Item src/app.py",
            ):
                _, out = invoke_guard(
                    "antigravity",
                    {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
                )
                parsed = json.loads(out)
                self.assertEqual(parsed.get("decision"), "force_ask", f"Expected force_ask for: {cmd}")
                self.assertIn("clean-workspace --finalize", parsed.get("reason", ""))

            # Staged-only git restore remains permitted
            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": "git restore --staged src/app.py"}}},
            )
            self.assertEqual(json.loads(out), {})

    def test_primary_phase_guard_tier2_build_flag_and_detached_head(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)
            (root / ".workflow_state.json").write_text(
                json.dumps({"working_state": {"active_phase": "STAGE_4_IMPLEMENT"}}),
                encoding="utf-8",
            )
            wt = root / ".worktrees" / "feature-u1"
            subprocess.run(["git", "-C", str(root), "worktree", "add", "-q", "-b", "workflow/feature/u1", str(wt), "HEAD"], check=True)
            unit_dir = root / ".agent_harness" / "units" / "u1"
            unit_dir.mkdir(parents=True, exist_ok=True)

            # During STAGE_4_IMPLEMENT, primary checkout src/ and tests/ edits are blocked
            for bad in ("src/app.py", "tests/test_app.py"):
                _, out = invoke_guard(
                    "antigravity",
                    {"cwd": str(root), "toolCall": {"name": "edit_file", "args": {"Path": str(root / bad)}}},
                )
                self.assertEqual(json.loads(out).get("decision"), "deny", f"Expected primary deny for: {bad}")

            # Coordinator harness files remain permitted on primary checkout, while direct edits
            # to .workflow_state.json are blocked (must go through pilot_gate.py / clean-workspace).
            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "write_file", "args": {"Path": str(root / ".agent_harness" / "work_units.json")}}},
            )
            self.assertEqual(json.loads(out), {}, "Expected primary allow for .agent_harness/work_units.json")

            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "write_file", "args": {"Path": str(root / ".workflow_state.json")}}},
            )
            self.assertEqual(json.loads(out).get("decision"), "deny", "Expected primary deny for .workflow_state.json")

            # Tier 2 build config requires explicit allow_build_files: true
            (unit_dir / "allowed_files.json").write_text(json.dumps(["pyproject.toml"]), encoding="utf-8")
            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(wt), "toolCall": {"name": "edit_file", "args": {"Path": "pyproject.toml"}}},
            )
            self.assertEqual(json.loads(out).get("decision"), "deny")

            (unit_dir / "allowed_files.json").write_text(
                json.dumps({"allowed_files": ["pyproject.toml"], "allow_build_files": True}),
                encoding="utf-8",
            )
            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(wt), "toolCall": {"name": "edit_file", "args": {"Path": "pyproject.toml"}}},
            )
            self.assertEqual(json.loads(out), {})

            # git restore inside .worktrees/feature-u1 is allowed
            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(wt), "toolCall": {"name": "run_command", "args": {"CommandLine": "git restore src/app.py"}}},
            )
            self.assertEqual(json.loads(out), {})

            # Detached HEAD git -C merge fails closed (parity with pilot.js)
            det = root / ".worktrees" / "audit-det"
            subprocess.run(["git", "-C", str(root), "worktree", "add", "-q", "--detach", str(det), "HEAD"], check=True)
            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": f"git -C \"{det}\" merge workflow/candidate-fixes"}}},
            )
            self.assertEqual(json.loads(out).get("decision"), "force_ask")

            subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(det)], check=True)
            subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(wt)], check=True)

    def test_verify_worktree_boundary_stage1_shell_filter_and_git_quote_bypass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)
            (root / ".workflow_state.json").write_text(
                json.dumps({"working_state": {"active_phase": "STAGE_1_AUDIT"}}),
                encoding="utf-8",
            )
            wt_v = root / ".worktrees" / "verify-F-001"
            subprocess.run(
                ["git", "-C", str(root), "worktree", "add", "-q", "-b", "workflow/verify/F-001", str(wt_v), "HEAD"],
                check=True,
            )

            # F-01: writing .worktrees/verify-*/.agent_harness/reproduce_* from primary cwd succeeds even during STAGE_1_AUDIT
            repro_path = str(wt_v / ".agent_harness" / "reproduce_F-001.py")
            for harness, payload in (
                ("antigravity", {"cwd": str(root), "toolCall": {"name": "write_file", "args": {"Path": repro_path}}}),
                ("claude", {"cwd": str(root), "tool_name": "Write", "tool_input": {"file_path": repro_path}}),
                ("codex", {"cwd": str(root), "tool_name": "apply_patch", "tool_input": {"command": f"*** Begin Patch\n*** Add File: {repro_path}\n+assert True\n*** End Patch"}}),
            ):
                _, out = invoke_guard(harness, payload)
                if harness == "antigravity":
                    self.assertEqual(json.loads(out), {}, f"{harness} should allow verify harness write")
                else:
                    self.assertEqual(out, "", f"{harness} should allow verify harness write")

            # F-01: editing production source inside verify worktree is denied from both primary cwd and verify cwd
            for probe_cwd, target in (
                (str(root), str(wt_v / "src" / "app.py")),
                (str(wt_v), "src/app.py"),
            ):
                _, out = invoke_guard(
                    "antigravity",
                    {"cwd": probe_cwd, "toolCall": {"name": "edit_file", "args": {"Path": target}}},
                )
                self.assertEqual(json.loads(out).get("decision"), "deny")

            # F-05: STAGE_1_AUDIT allows read-only inspection (including pipes, chaining, quoted regexes, std utilities)
            # and canonical Stage 1 lifecycle commands, while blocking redirections, subshells, mutating commands,
            # non-Stage-1 pilot_gate subcommands, and repo-local fake scripts with matching basenames.
            canonical_gate = str(REPO_ROOT / "skills" / "audit-and-fix" / "scripts" / "pilot_gate.py")
            canonical_clean = str(REPO_ROOT / "skills" / "audit-and-fix" / "scripts" / "clean-workspace.sh")
            for ok_cmd in (
                "git diff HEAD",
                "git grep TODO src/",
                "git blame src/app.py",
                "rg TODO src/",
                'rg -o "foo|bar" src/',
                'rg "a > b" src/',
                "git diff HEAD | head -n 20",
                "git status && git log -n 5 --oneline",
                "find src -name '*.py' 2>/dev/null",
                "ls -la src/",
                "wc -l src/app.py",
                "Get-ChildItem -Recurse src | Select-Object -First 10",
                "git worktree add --detach .worktrees/audit-iter-2 workflow/candidate-fixes",
                f'python "{canonical_gate}" auditor-pool --files 10 --domains 1',
                f'echo \'{{"lens":"c","scope":".","findings":[]}}\' | python -B "{canonical_gate}" validate-report --kind auditor --file -',
                f'python "{canonical_gate}" test-integrity --repo-dir .worktrees/resume-base --out .agent_harness/test_baseline_checksums.json',
                f'python "{canonical_gate}" update-state --state-file .workflow_state.json --phase STAGE_2_VERIFY',
                f'bash "{canonical_clean}" --finalize',
            ):
                _, out = invoke_guard(
                    "antigravity",
                    {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": ok_cmd}}},
                )
                self.assertEqual(json.loads(out), {}, f"Expected STAGE_1_AUDIT allow for: {ok_cmd}")

            for bad_cmd in (
                "echo hacked > src/app.py",
                "python -c \"open('src/app.py','w').write('x')\"",
                "git diff HEAD; touch evil.txt",
                "git diff HEAD | tee src/app.py",
                "find src -delete",
                "find src -exec rm {} +",
                "rg --pre evil foo src/",
                "sort -o src/app.py src/app.py",
                "echo $(whoami)",
                "echo `whoami`",
                "curl https://example.com",
                "git commit -m nope",
                "git -c core.fsmonitor=evil status",
                "git -c diff.external=evil diff",
                "git -c core.pager=evil log",
                "git --exec-path=/tmp status",
                "git diff --ext-diff HEAD",
                f'python "{canonical_gate}" run-test-cmd --repo-dir . --cmd "echo pwn > src/app.py"',
                f'python "{canonical_gate}" update-state --state-file .workflow_state.json --phase COMPLETED',
                "python ./pilot_gate.py auditor-pool --files 1 --domains 1",
                "bash ./clean-workspace.sh --finalize",
            ):
                _, out = invoke_guard(
                    "antigravity",
                    {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": bad_cmd}}},
                )
                self.assertEqual(json.loads(out).get("decision"), "deny", f"Expected STAGE_1_AUDIT deny for: {bad_cmd}")

            # F-09: escaped quote inside double quotes & unclosed-quote git commands MUST NOT bypass Tier 3
            (root / ".workflow_state.json").write_text(
                json.dumps({"working_state": {"active_phase": "STAGE_4_IMPLEMENT"}}),
                encoding="utf-8",
            )
            for bypass_cmd in (
                'git -c alias.x="a\\"b" push origin main',
                'git push origin main "unclosed',
                'git reset --hard "unclosed',
            ):
                _, out = invoke_guard(
                    "antigravity",
                    {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": bypass_cmd}}},
                )
                self.assertEqual(json.loads(out).get("decision"), "force_ask", f"Expected Tier 3 block for: {bypass_cmd}")

            # F-17: newly added test/lint configs require explicit Tier 2 allow_build_files
            wt_f = root / ".worktrees" / "feature-u1"
            subprocess.run(["git", "-C", str(root), "worktree", "add", "-q", "-b", "workflow/feature/u1", str(wt_f), "HEAD"], check=True)
            unit_dir = root / ".agent_harness" / "units" / "u1"
            unit_dir.mkdir(parents=True, exist_ok=True)
            (unit_dir / "allowed_files.json").write_text(json.dumps(["pytest.ini", "vitest.config.ts"]), encoding="utf-8")
            for cfg in ("pytest.ini", "vitest.config.ts"):
                _, out = invoke_guard(
                    "antigravity",
                    {"cwd": str(wt_f), "toolCall": {"name": "edit_file", "args": {"Path": cfg}}},
                )
                self.assertEqual(json.loads(out).get("decision"), "deny", f"Expected Tier 2 block for: {cfg}")

            subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(wt_f)], check=True)
            subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(wt_v)], check=True)

    def test_claude_agent_type_stage2_3_primary_guard_and_reset_integration_branch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)

            # Tier 3: setup-workspace --reset-integration-branch / -ResetIntegrationBranch blocked even when inactive
            for cmd in (
                "bash skills/audit-and-fix/scripts/setup-workspace.sh --fresh --reset-integration-branch",
                "pwsh -File skills/audit-and-fix/scripts/setup-workspace.ps1 -Fresh -ResetIntegrationBranch",
            ):
                _, out = invoke_guard(
                    "antigravity",
                    {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
                )
                self.assertEqual(json.loads(out).get("decision"), "force_ask", f"Expected force_ask for: {cmd}")
                _, out_ci = invoke_guard(
                    "claude",
                    {"cwd": str(root), "tool_name": "Bash", "tool_input": {"command": cmd}},
                    env_extra={"CI": "true"},
                )
                self.assertEqual(json.loads(out_ci)["hookSpecificOutput"]["permissionDecision"], "deny")

            # STAGE_2_VERIFY and STAGE_3_PLAN block primary-checkout source/test/state edits
            for phase in ("STAGE_2_VERIFY", "STAGE_3_PLAN", "STAGE_5_CONVERGE"):
                (root / ".workflow_state.json").write_text(
                    json.dumps({"working_state": {"active_phase": phase}}),
                    encoding="utf-8",
                )
                for bad in ("src/app.py", "tests/test_app.py", ".workflow_state.json"):
                    _, out = invoke_guard(
                        "antigravity",
                        {"cwd": str(root), "toolCall": {"name": "edit_file", "args": {"Path": str(root / bad)}}},
                    )
                    self.assertEqual(json.loads(out).get("decision"), "deny", f"Expected deny in {phase} for {bad}")

            # Claude Code agent_type normalization ("pilot:implementer", "pilot:verifier", "pilot:auditor", "pilot:reviewer")
            (root / ".workflow_state.json").write_text(
                json.dumps({"working_state": {"active_phase": "STAGE_4_IMPLEMENT"}}),
                encoding="utf-8",
            )
            _, out = invoke_guard(
                "claude",
                {
                    "cwd": str(root),
                    "agent_type": "pilot:implementer",
                    "tool_name": "Write",
                    "tool_input": {"file_path": str(root / ".agent_harness" / "reproduce_F1.py")},
                },
            )
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

            _, out = invoke_guard(
                "claude",
                {
                    "cwd": str(root),
                    "agent_type": "pilot:verifier",
                    "tool_name": "Edit",
                    "tool_input": {"file_path": str(root / "src" / "app.py")},
                },
            )
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

            _, out = invoke_guard(
                "claude",
                {
                    "cwd": str(root),
                    "agent_type": "pilot:reviewer",
                    "tool_name": "Edit",
                    "tool_input": {"file_path": str(root / ".agent_harness" / "notes.txt")},
                },
            )
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

            _, out = invoke_guard(
                "claude",
                {
                    "cwd": str(root),
                    "agent_type": "pilot:reviewer",
                    "tool_name": "Bash",
                    "tool_input": {"command": "git status"},
                },
            )
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

            # git -C <dir> diff remains allowed in STAGE_1_AUDIT while git -c is blocked
            (root / ".workflow_state.json").write_text(
                json.dumps({"working_state": {"active_phase": "STAGE_1_AUDIT"}}),
                encoding="utf-8",
            )
            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": f'git -C "{root}" diff HEAD'}}},
            )
            self.assertEqual(json.loads(out), {})

    def test_tier2_package_installs_premature_commit_and_stop_hook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)
            (root / ".workflow_state.json").write_text(
                json.dumps({"working_state": {"active_phase": "STAGE_4_IMPLEMENT"}}),
                encoding="utf-8",
            )
            wt = root / ".worktrees" / "feature-u1"
            subprocess.run(["git", "-C", str(root), "worktree", "add", "-q", "-b", "workflow/feature/u1", str(wt), "HEAD"], check=True)

            # Tier 2 package installs require ask interactively and fail closed in CI/Codex
            for pkg_cmd in (
                "pip install requests",
                "python -m pip install requests",
                "npm install lodash",
                "pnpm add zod",
                "cargo add serde",
                "dotnet add package Newtonsoft.Json",
                "uv pip install pytest",
            ):
                _, out_ag = invoke_guard(
                    "antigravity",
                    {"cwd": str(wt), "toolCall": {"name": "run_command", "args": {"CommandLine": pkg_cmd}}},
                )
                self.assertEqual(json.loads(out_ag).get("decision"), "force_ask", f"Expected force_ask for: {pkg_cmd}")
                _, out_ci = invoke_guard(
                    "claude",
                    {"cwd": str(wt), "tool_name": "Bash", "tool_input": {"command": pkg_cmd}},
                    env_extra={"CI": "true"},
                )
                self.assertEqual(json.loads(out_ci)["hookSpecificOutput"]["permissionDecision"], "deny")

            # Premature git commit inside feature worktree is denied
            _, out_commit = invoke_guard(
                "antigravity",
                {"cwd": str(wt), "toolCall": {"name": "run_command", "args": {"CommandLine": "git commit -m wip"}}},
            )
            self.assertEqual(json.loads(out_commit).get("decision"), "deny")

            # Stop hook blocks/continues on active state, respects loop guard, and passes when COMPLETED
            env = dict(os.environ)
            proc_ag = subprocess.run(
                [sys.executable, str(GUARD), "--harness", "antigravity", "--event", "stop"],
                input=json.dumps({"cwd": str(root), "continuationActive": False, "terminationReason": "NO_TOOL_CALL"}),
                capture_output=True, text=True, encoding="utf-8", env=env, check=False,
            )
            self.assertEqual(proc_ag.returncode, 0)
            self.assertEqual(json.loads(proc_ag.stdout).get("decision"), "continue")

            proc_ag_loop = subprocess.run(
                [sys.executable, str(GUARD), "--harness", "antigravity", "--event", "stop"],
                input=json.dumps({"cwd": str(root), "continuationActive": True, "terminationReason": "NO_TOOL_CALL"}),
                capture_output=True, text=True, encoding="utf-8", env=env, check=False,
            )
            self.assertEqual(json.loads(proc_ag_loop.stdout), {})

            proc_cl = subprocess.run(
                [sys.executable, str(GUARD), "--harness", "claude", "--event", "stop"],
                input=json.dumps({"cwd": str(root), "stop_hook_active": False}),
                capture_output=True, text=True, encoding="utf-8", env=env, check=False,
            )
            self.assertEqual(json.loads(proc_cl.stdout).get("decision"), "block")

            proc_cl_loop = subprocess.run(
                [sys.executable, str(GUARD), "--harness", "claude", "--event", "stop"],
                input=json.dumps({"cwd": str(root), "stop_hook_active": True}),
                capture_output=True, text=True, encoding="utf-8", env=env, check=False,
            )
            self.assertEqual(proc_cl_loop.stdout.strip(), "")

            (root / ".workflow_state.json").write_text(
                json.dumps({"working_state": {"active_phase": "COMPLETED"}}),
                encoding="utf-8",
            )
            proc_done = subprocess.run(
                [sys.executable, str(GUARD), "--harness", "antigravity", "--event", "stop"],
                input=json.dumps({"cwd": str(root), "continuationActive": False, "terminationReason": "NO_TOOL_CALL"}),
                capture_output=True, text=True, encoding="utf-8", env=env, check=False,
            )
            self.assertEqual(json.loads(proc_done.stdout), {})
            subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(wt)], check=True)

    def test_f01_integration_branch_delivery_holdthrough_when_completed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root, branch="develop")
            (root / ".workflow_state.json").write_text(
                json.dumps(
                    {
                        "default_branch": "develop",
                        "integration_branch": "workflow/candidate-fixes",
                        "working_state": {"active_phase": "COMPLETED"},
                    }
                ),
                encoding="utf-8",
            )

            for cmd in (
                "git merge workflow/candidate-fixes",
                "git rebase workflow/candidate-fixes",
                "git push origin workflow/candidate-fixes",
                "git push origin workflow/candidate-fixes:main",
                "git push origin refs/heads/workflow/candidate-fixes:develop",
            ):
                # Interactive Antigravity -> force_ask
                _, out_ag = invoke_guard(
                    "antigravity",
                    {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
                )
                self.assertEqual(json.loads(out_ag).get("decision"), "force_ask", f"Expected force_ask for: {cmd}")

                # Interactive Claude -> ask
                _, out_cl = invoke_guard(
                    "claude",
                    {"cwd": str(root), "tool_name": "Bash", "tool_input": {"command": cmd}},
                )
                self.assertEqual(
                    json.loads(out_cl)["hookSpecificOutput"]["permissionDecision"],
                    "ask",
                    f"Expected ask for: {cmd}",
                )

                # CI Claude -> deny
                _, out_ci = invoke_guard(
                    "claude",
                    {"cwd": str(root), "tool_name": "Bash", "tool_input": {"command": cmd}},
                    env_extra={"CI": "true"},
                )
                self.assertEqual(
                    json.loads(out_ci)["hookSpecificOutput"]["permissionDecision"],
                    "deny",
                    f"Expected CI deny for: {cmd}",
                )

                # Codex -> deny
                _, out_cx = invoke_guard(
                    "codex",
                    {"cwd": str(root), "tool_name": "Bash", "tool_input": {"command": cmd}},
                )
                self.assertEqual(
                    json.loads(out_cx)["hookSpecificOutput"]["permissionDecision"],
                    "deny",
                    f"Expected Codex deny for: {cmd}",
                )

            # Normal non-Pilot commands and --abort remain untouched when COMPLETED
            for ok_cmd in (
                "git push origin develop",
                "git push origin main",
                "git merge feature-x",
                "git merge --abort",
                "git rebase --abort",
            ):
                _, out_ok = invoke_guard(
                    "antigravity",
                    {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": ok_cmd}}},
                )
                self.assertEqual(json.loads(out_ok), {}, f"Expected no opinion for: {ok_cmd}")

    def test_f02b_stage1_shell_script_operand_and_f06_unexpanded_var(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)
            (root / ".workflow_state.json").write_text(
                json.dumps({"working_state": {"active_phase": "STAGE_1_AUDIT"}}),
                encoding="utf-8",
            )
            canonical_clean_sh = str(REPO_ROOT / "skills" / "audit-and-fix" / "scripts" / "clean-workspace.sh")
            canonical_clean_ps1 = str(REPO_ROOT / "skills" / "audit-and-fix" / "scripts" / "clean-workspace.ps1")

            for ok_cmd in (
                f'bash "{canonical_clean_sh}" --finalize',
                f'bash -e "{canonical_clean_sh}" --finalize',
                f'pwsh -NoProfile -NonInteractive -File "{canonical_clean_ps1}" -Finalize',
                f'pwsh -ExecutionPolicy Bypass -File:"{canonical_clean_ps1}" -Finalize',
            ):
                _, out = invoke_guard(
                    "antigravity",
                    {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": ok_cmd}}},
                )
                self.assertEqual(json.loads(out), {}, f"Expected STAGE_1_AUDIT allow for: {ok_cmd}")

            for bad_cmd in (
                f'bash evil.sh "{canonical_clean_sh}"',
                f'bash -ec "echo pwn" "{canonical_clean_sh}"',
                f'pwsh -File evil.ps1 "{canonical_clean_ps1}"',
                f'pwsh evil.ps1 "{canonical_clean_ps1}"',
                f'pwsh -WorkingDirectory "{canonical_clean_ps1}"',
                '${CLAUDE_PLUGIN_ROOT}/skills/audit-and-fix/scripts/pilot_gate.py auditor-pool --files 5 --domains 1',
                'python "${CLAUDE_PLUGIN_ROOT}/skills/audit-and-fix/scripts/pilot_gate.py" auditor-pool --files 5 --domains 1',
            ):
                _, out = invoke_guard(
                    "antigravity",
                    {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": bad_cmd}}},
                )
                self.assertEqual(json.loads(out).get("decision"), "deny", f"Expected STAGE_1_AUDIT deny for: {bad_cmd}")

    def test_f12a_chained_cd_commit_inside_feature_worktree_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_git_repo(root)
            (root / ".workflow_state.json").write_text(
                json.dumps({"working_state": {"active_phase": "STAGE_4_IMPLEMENT"}}),
                encoding="utf-8",
            )
            wt = root / ".worktrees" / "feature-u1"
            subprocess.run(
                ["git", "-C", str(root), "worktree", "add", "-q", "-b", "workflow/feature/u1", str(wt), "HEAD"],
                check=True,
            )

            for bad_cmd in (
                "cd .worktrees/feature-u1 && git commit -m wip",
                "Set-Location .worktrees/feature-u1; git commit -m wip",
                "sl -Path .worktrees/feature-u1; git commit -m wip",
                "pushd .worktrees && cd feature-u1 && git commit -m wip",
                "cd .worktrees && git -C feature-u1 commit -m wip",
            ):
                _, out = invoke_guard(
                    "antigravity",
                    {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": bad_cmd}}},
                )
                self.assertEqual(json.loads(out).get("decision"), "deny", f"Expected deny for: {bad_cmd}")

            # Non-feature dir commit stays allowed when agent != "implementer"
            for ok_cmd in (
                "git commit -m wip",
                "cd src && git commit -m wip",
            ):
                _, out = invoke_guard(
                    "antigravity",
                    {"cwd": str(root), "toolCall": {"name": "run_command", "args": {"CommandLine": ok_cmd}}},
                )
                self.assertEqual(json.loads(out), {}, f"Expected allow for: {ok_cmd}")

            subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(wt)], check=True)


if __name__ == "__main__":
    unittest.main()
