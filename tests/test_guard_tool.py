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

            # Without allowed_files.json: test edits denied, .agent_harness allowed
            _, out = invoke_guard(
                "claude",
                {"cwd": str(wt), "tool_name": "Edit", "tool_input": {"file_path": "tests/test_app.py"}},
            )
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(wt), "toolCall": {"name": "write_file", "args": {"Path": str(wt / ".agent_harness" / "reproduce_1.py")}}},
            )
            self.assertEqual(json.loads(out), {})

            # Codex apply_patch parsing
            patch = "*** Begin Patch\n*** Update File: tests/test_app.py\n@@\n-assert True\n+assert 1\n*** End Patch"
            _, out = invoke_guard(
                "codex",
                {"cwd": str(wt), "tool_name": "apply_patch", "tool_input": {"command": patch}},
            )
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

            # allowed_files.json restricts exact paths
            harness = wt / ".agent_harness"
            harness.mkdir(exist_ok=True)
            (harness / "allowed_files.json").write_text(json.dumps(["src/app.py"]), encoding="utf-8")

            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(wt), "toolCall": {"name": "edit_file", "args": {"Path": "src/app.py"}}},
            )
            self.assertEqual(json.loads(out), {})

            _, out = invoke_guard(
                "antigravity",
                {"cwd": str(wt), "toolCall": {"name": "edit_file", "args": {"Path": "src/other.py"}}},
            )
            self.assertEqual(json.loads(out)["decision"], "deny")

            subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(wt)], check=True)

    def test_malformed_stdin_fails_closed(self) -> None:
        _, out = invoke_guard("antigravity", "{not-json")
        self.assertEqual(json.loads(out)["decision"], "deny")
        _, out = invoke_guard("codex", "")
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")


if __name__ == "__main__":
    unittest.main()
