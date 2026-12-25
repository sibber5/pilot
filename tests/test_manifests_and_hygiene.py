import json
import re
import tomllib
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".worktrees", ".agent_harness"}
PROMPT_DIRS = {"skills", "agents", "claude-agents", "rules"}

# Portable Agent Plugins 1.0.0 top-level manifest keys (agent-plugins.org/schemas/1.0.0/plugin.schema.json).
AGENT_PLUGINS_ALLOWED_KEYS = {
    "$schema", "name", "version", "description", "author",
    "homepage", "repository", "license", "keywords", "extensions",
}

# Verified Antigravity built-in tool names (agy plugin validate does not currently reject unknown tool names).
ANTIGRAVITY_VALID_TOOLS = {
    "read_file", "edit_file", "write_file", "run_command", "send_message",
    "search_web", "ask_question", "manage_task", "schedule",
    "invoke_subagent", "define_subagent", "manage_subagents",
    "update_steps", "run_workflow", "swarm",
    "call_mcp_tool", "list_resources", "read_resource",
}

FENCED_CODE_RE = re.compile(r"(?m)^[ \t]*(`{3,}|~{3,}).*?\n[\s\S]*?^[ \t]*\1[ \t]*$")
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")


def iter_active_files():
    for path in REPO_ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(REPO_ROOT).parts
        if any(p in SKIP_DIRS for p in rel_parts):
            continue
        yield path


def split_frontmatter(text: str) -> tuple[str, str]:
    match = re.match(r"^---\r?\n([\s\S]*?)\r?\n---\r?\n?([\s\S]*)$", text)
    if not match:
        raise AssertionError("Missing YAML frontmatter delimiters")
    return match.group(1), match.group(2)


def extract_yaml_scalar(fm: str, key: str) -> str:
    lines = fm.splitlines()
    for idx, line in enumerate(lines):
        m = re.match(rf"^{re.escape(key)}:\s*(.*)$", line)
        if not m:
            continue
        val = m.group(1).strip()
        if val in (">", ">-", ">+", "|", "|-", "|+") or val == "":
            collected: list[str] = []
            for cont in lines[idx + 1:]:
                if re.match(r"^[A-Za-z0-9_-]+:", cont):
                    break
                if cont.strip():
                    collected.append(cont.strip())
            return " ".join(collected)
        return val.strip("\"'")
    return ""


def extract_yaml_list(fm: str, key: str) -> list[str]:
    lines = fm.splitlines()
    for idx, line in enumerate(lines):
        m = re.match(rf"^{re.escape(key)}:\s*(.*)$", line)
        if not m:
            continue
        inline = m.group(1).strip()
        if inline.startswith("[") and inline.endswith("]"):
            inner = inline[1:-1].strip()
            if not inner:
                return []
            return [item.strip().strip("\"'") for item in inner.split(",") if item.strip()]
        items: list[str] = []
        for cont in lines[idx + 1:]:
            if re.match(r"^[A-Za-z0-9_-]+:", cont):
                break
            item_match = re.match(r"^\s*-\s*(.+?)\s*$", cont)
            if item_match:
                items.append(item_match.group(1).strip("\"'"))
        return items
    return []


class TestManifestsAndHygiene(unittest.TestCase):
    """Cross-harness invariants and checks not enforced by official CLI validators.

    Antigravity manifest/skill/rule/hook schema checks are delegated to `agy plugin validate`.
    Claude Code manifest/marketplace/agent/hook schema checks are delegated to `claude plugin validate --strict`.
    """

    def test_cross_harness_identity_and_versions_in_sync(self) -> None:
        plugin_manifests = {
            "plugin.json": json.loads((REPO_ROOT / "plugin.json").read_text(encoding="utf-8")),
            ".antigravity-plugin/plugin.json": json.loads(
                (REPO_ROOT / ".antigravity-plugin" / "plugin.json").read_text(encoding="utf-8")
            ),
            ".claude-plugin/plugin.json": json.loads(
                (REPO_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
            ),
        }
        names = {rel: data.get("name") for rel, data in plugin_manifests.items()}
        self.assertEqual(len(set(names.values())), 1, f"Plugin names out of sync: {names}")

        pkg = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))
        versions = {rel: data.get("version") for rel, data in plugin_manifests.items()}
        versions["package.json"] = pkg.get("version")
        for rel, ver in versions.items():
            self.assertIsInstance(ver, str, f"{rel} must define a string version")
            self.assertRegex(ver, r"^\d+\.\d+\.\d+$", f"{rel} version must be MAJOR.MINOR.PATCH: {ver!r}")
        self.assertEqual(len(set(versions.values())), 1, f"Manifest versions out of sync: {versions}")

    def test_codex_manifest_marketplace_and_profiles(self) -> None:
        manifest = json.loads((REPO_ROOT / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["$schema"], "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json")
        self.assertRegex(manifest["name"], r"^(?!.*(?:--|\.\.))[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$")
        self.assertTrue(set(manifest.keys()).issubset(AGENT_PLUGINS_ALLOWED_KEYS))

        codex_ext = manifest["extensions"]["com.openai"]
        hooks_path = codex_ext["hooks"]
        self.assertTrue(hooks_path.startswith("./"), f"Codex hooks path must start with './': {hooks_path}")
        self.assertTrue((REPO_ROOT / hooks_path).is_file(), f"Missing Codex hooks file: {hooks_path}")

        interface = codex_ext.get("interface", {})
        for asset_key in ("logo", "composerIcon"):
            if asset_key in interface:
                rel = interface[asset_key]
                self.assertTrue(rel.startswith("./"), f"Codex {asset_key} must start with './': {rel}")
                self.assertTrue((REPO_ROOT / rel).is_file(), f"Missing Codex {asset_key} file: {rel}")

        mp_path = REPO_ROOT / ".agents" / "plugins" / "marketplace.json"
        self.assertTrue(mp_path.is_file(), "Missing .agents/plugins/marketplace.json")
        mp = json.loads(mp_path.read_text(encoding="utf-8"))
        self.assertRegex(mp["name"], r"^[a-z0-9][a-z0-9._-]*$")
        self.assertTrue(mp.get("interface", {}).get("displayName"), "Codex marketplace must set interface.displayName")

        plugins = mp.get("plugins")
        self.assertIsInstance(plugins, list)
        matching = [entry for entry in plugins if entry.get("name") == manifest["name"]]
        self.assertEqual(len(matching), 1, "Codex marketplace must list a single entry matching plugin.json name")
        entry = matching[0]
        source = entry.get("source", {})
        self.assertEqual(source.get("source"), "local")
        self.assertEqual(source.get("path"), "./")
        self.assertIn(entry.get("policy", {}).get("installation"), {"AVAILABLE", "INSTALLED_BY_DEFAULT", "NOT_AVAILABLE"})
        self.assertTrue(entry.get("policy", {}).get("authentication"))
        self.assertTrue(entry.get("category"))

        toml_examples = sorted((REPO_ROOT / "skills").glob("*/references/codex-agents.toml.example"))
        self.assertTrue(toml_examples, "Expected at least one codex-agents.toml.example reference")
        for toml_path in toml_examples:
            raw = toml_path.read_text(encoding="utf-8")
            parsed_active = tomllib.loads(raw)
            self.assertIn("name", parsed_active, f"{toml_path.name} active profile must define 'name'")

            # Also validate each commented-out per-agent profile block.
            sections = re.split(r"(?m)^# --- \.codex/agents/[^\n]+ ---\s*$", raw)[1:]
            self.assertGreaterEqual(len(sections), 1, f"{toml_path.name} must contain labeled agent sections")
            for idx, section in enumerate(sections):
                uncommented = "\n".join(
                    line[2:] if line.startswith("# ") else ("" if line == "#" else line)
                    for line in section.splitlines()
                )
                profile = tomllib.loads(uncommented)
                self.assertIn("name", profile, f"{toml_path.name} section {idx} missing 'name'")
                self.assertIn("description", profile, f"{toml_path.name} section {idx} missing 'description'")

    def test_package_json_publish_metadata(self) -> None:
        pkg = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertRegex(
            pkg["name"],
            r"^@[a-z0-9][a-z0-9._-]*/[a-z0-9][a-z0-9._-]*$",
            "package.json name must be a scoped npm package name to avoid registry collisions",
        )
        self.assertEqual(pkg.get("publishConfig", {}).get("access"), "public")
        self.assertEqual(pkg.get("main"), "./index.js")
        self.assertEqual(pkg.get("exports", {}).get("."), "./index.js")
        self.assertTrue(pkg.get("homepage"), "package.json must declare homepage")
        self.assertTrue(pkg.get("repository"), "package.json must declare repository")
        self.assertNotIn("AGENTS.md", pkg.get("files", []), "Contributor-only AGENTS.md must not ship in npm tarball")

    def test_antigravity_agents_use_only_verified_tools(self) -> None:
        agent_files = sorted((REPO_ROOT / "agents").glob("*.md"))
        self.assertTrue(agent_files, "agents/ must contain at least one agent definition")
        for path in agent_files:
            fm, _ = split_frontmatter(path.read_text(encoding="utf-8"))
            tools = extract_yaml_list(fm, "tools")
            self.assertTrue(tools, f"{path.name} must declare tools")
            self.assertTrue(
                set(tools).issubset(ANTIGRAVITY_VALID_TOOLS),
                f"Invalid Antigravity tools in {path.name}: {sorted(set(tools) - ANTIGRAVITY_VALID_TOOLS)}",
            )

    def test_agent_bodies_in_sync(self) -> None:
        ag_files = {p.name: p for p in (REPO_ROOT / "agents").glob("*.md")}
        cl_files = {p.name: p for p in (REPO_ROOT / "claude-agents").glob("*.md")}
        self.assertTrue(ag_files, "agents/ must contain at least one agent definition")
        self.assertEqual(
            set(ag_files.keys()),
            set(cl_files.keys()),
            "agents/ and claude-agents/ must define the same set of agent files",
        )
        for name in sorted(ag_files):
            _, ag_body = split_frontmatter(ag_files[name].read_text(encoding="utf-8"))
            _, cl_body = split_frontmatter(cl_files[name].read_text(encoding="utf-8"))
            self.assertEqual(
                ag_body.strip(),
                cl_body.strip(),
                f"Body drift between agents/{name} and claude-agents/{name}",
            )

    def test_hook_commands_and_harness_conventions(self) -> None:
        ag = json.loads((REPO_ROOT / "hooks.json").read_text(encoding="utf-8"))
        ag_entries = [
            entry
            for group in ag.values()
            if isinstance(group, dict) and group.get("enabled", True)
            for entry in group.get("PreToolUse", [])
        ]
        cl = json.loads((REPO_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        cl_entries = cl.get("hooks", {}).get("PreToolUse", [])

        root_manifest = json.loads((REPO_ROOT / "plugin.json").read_text(encoding="utf-8"))
        codex_hooks_path = REPO_ROOT / root_manifest["extensions"]["com.openai"]["hooks"]
        cx = json.loads(codex_hooks_path.read_text(encoding="utf-8"))
        cx_entries = cx.get("hooks", {}).get("PreToolUse", [])

        specs = [
            ("antigravity", ag_entries, "./scripts/guard_tool.py"),
            ("claude", cl_entries, "${CLAUDE_PLUGIN_ROOT}/scripts/guard_tool.py"),
            ("codex", cx_entries, "${PLUGIN_ROOT}/scripts/guard_tool.py"),
        ]
        self.assertTrue((REPO_ROOT / "scripts" / "guard_tool.py").is_file())
        for entry in cl_entries:
            self.assertIn("NotebookEdit", entry.get("matcher", ""), "Claude PreToolUse matcher must cover NotebookEdit")
            for hook in entry.get("hooks", []):
                self.assertEqual(hook.get("onFailure"), "block", "Claude PreToolUse hook must set onFailure='block'")
        for harness, entries, expected_script_ref in specs:
            self.assertTrue(entries, f"No PreToolUse entries found for {harness}")
            for entry in entries:
                self.assertTrue(entry.get("matcher"), f"{harness} PreToolUse entry missing matcher")
                hooks = entry.get("hooks", [])
                self.assertTrue(hooks, f"{harness} PreToolUse entry missing hooks list")
                for hook in hooks:
                    self.assertEqual(hook.get("type"), "command", f"{harness} hook must be type=command")
                    cmd = hook.get("command", "")
                    self.assertIn(expected_script_ref, cmd, f"{harness} hook must invoke {expected_script_ref}")
                    self.assertIn("python3", cmd, f"{harness} hook must include python3 fallback")
                    self.assertIn(f"--harness {harness}", cmd, f"{harness} hook must pass --harness {harness}")

    def test_prompt_hygiene_and_markdown_links(self) -> None:
        for skill_path in sorted((REPO_ROOT / "skills").glob("*/SKILL.md")):
            fm, _ = split_frontmatter(skill_path.read_text(encoding="utf-8"))
            desc = extract_yaml_scalar(fm, "description")
            rel = skill_path.relative_to(REPO_ROOT).as_posix()
            self.assertNotIn("<", desc, f"{rel} description must not contain '<'")
            self.assertNotIn(">", desc, f"{rel} description must not contain '>'")

        for path in iter_active_files():
            if path.suffix.lower() != ".md":
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            rel_parts = path.relative_to(REPO_ROOT).parts
            rel = path.relative_to(REPO_ROOT).as_posix()

            if rel_parts[0] in PROMPT_DIRS:
                self.assertNotIn("<scratchpad>", text.lower(), f"Legacy <scratchpad> prompt in {rel}")

            stripped = INLINE_CODE_RE.sub("", FENCED_CODE_RE.sub("", text))
            for match in re.finditer(r"\]\((\.[^)#]+)(?:#[^)]+)?\)", stripped):
                target = (path.parent / match.group(1)).resolve()
                self.assertTrue(target.exists(), f"Broken relative link in {rel}: {match.group(1)}")


if __name__ == "__main__":
    unittest.main()
