import json
import re
import struct
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

ROLE_DEFINITIONS = [
    ("orchestrator", "orchestrator.md", "orchestrator.agent.md", "orchestrator.md", "DirectImplementationManifest"),
    ("sub-orchestrator", "sub_orchestrator.md", "sub-orchestrator.agent.md", "sub-orchestrator.md", "DomainRollupReport"),
    ("auditor", "auditor.md", "auditor.agent.md", "auditor.md", "IndividualAuditReport"),
    ("auditor-synthesizer", "auditor_synthesizer.md", "auditor-synthesizer.agent.md", "auditor-synthesizer.md", "RawAuditReport"),
    ("verifier", "verifier.md", "verifier.agent.md", "verifier.md", "VerifierHandoffPayload"),
    ("planner", "planner.md", "planner.agent.md", "planner.md", "ImplementationPlanDAG"),
    ("implementer", "implementer.md", "implementer.agent.md", "implementer.md", "ImplementerOutputContract"),
    ("reviewer", "reviewer.md", "reviewer.agent.md", "reviewer.md", "ReviewerReport"),
]

SHARED_ARTIFACTS = {
    "ast-indexer-java.jar",
    "ast-indexer-kotlin.jar",
    "ast-indexer-ts.cjs",
    "ast-indexer-python.py",
}

PLATFORM_DIRS = [
    "windows-amd64",
    "windows-arm64",
    "linux-amd64",
    "linux-arm64",
    "darwin-amd64",
    "darwin-arm64",
]


def _extract_draft07_schema(md_path):
    text = md_path.read_text(encoding="utf-8")
    blocks = re.findall(r"```json\s*(\{.*?\})\s*```", text, re.S)
    schemas = []
    for block in blocks:
        obj = json.loads(block)
        if isinstance(obj, dict) and obj.get("$schema") == "http://json-schema.org/draft-07/schema#":
            schemas.append(obj)
    return schemas


def _git_ls_files(*patterns):
    cmd = ["git", "-C", str(REPO_ROOT), "ls-files", *patterns]
    out = subprocess.check_output(cmd, text=True, encoding="utf-8", errors="replace")
    return [line.strip() for line in out.splitlines() if line.strip()]


def _git_ls_files_stage():
    cmd = ["git", "-C", str(REPO_ROOT), "ls-files", "-s"]
    out = subprocess.check_output(cmd, text=True, encoding="utf-8", errors="replace")
    entries = []
    for line in out.splitlines():
        if not line.strip():
            continue
        meta, path = line.split("\t", 1)
        mode = meta.split()[0]
        entries.append((mode, path))
    return entries


class TestSchemaAndManifestParity(unittest.TestCase):
    def test_recursive_json_schema_parity_across_all_agent_trees(self):
        self.maxDiff = None
        for role_name, role_file, ag_file, oc_file, expected_title in ROLE_DEFINITIONS:
            canonical_path = REPO_ROOT / "workflow" / "roles" / role_file
            canonical_schemas = _extract_draft07_schema(canonical_path)
            self.assertEqual(
                len(canonical_schemas),
                1,
                msg=f"Expected exactly 1 Draft-07 schema in {canonical_path}, got {len(canonical_schemas)}",
            )
            canonical_schema = canonical_schemas[0]
            self.assertEqual(canonical_schema.get("title"), expected_title)

            targets = [
                REPO_ROOT / "agents" / ag_file,
                REPO_ROOT / ".opencode" / "agents" / oc_file,
                REPO_ROOT / ".claude-plugin" / "agents" / oc_file,
                REPO_ROOT / ".codex-plugin" / "agents" / oc_file,
                REPO_ROOT / ".cursor-plugin" / "agents" / oc_file,
            ]
            for target_path in targets:
                self.assertTrue(target_path.is_file(), msg=f"Missing agent file: {target_path}")
                target_schemas = _extract_draft07_schema(target_path)
                self.assertEqual(
                    len(target_schemas),
                    1,
                    msg=f"Expected 1 Draft-07 schema in {target_path}, got {len(target_schemas)}",
                )
                self.assertEqual(
                    target_schemas[0],
                    canonical_schema,
                    msg=f"Schema drift for role '{role_name}' between {canonical_path} and {target_path}",
                )

    def test_domain_rollup_execution_receipt_and_raw_audit_contract(self):
        sub_orch_schema = _extract_draft07_schema(REPO_ROOT / "workflow" / "roles" / "sub_orchestrator.md")[0]
        resolved_item = sub_orch_schema["properties"]["resolved_units"]["items"]
        self.assertIn("execution_receipt", resolved_item["properties"])
        self.assertIn("execution_receipt", resolved_item["required"])

        receipt = resolved_item["properties"]["execution_receipt"]
        self.assertFalse(receipt.get("additionalProperties", True))
        expected_fields = {
            "diff_sha256",
            "gate1_passed",
            "gate2_passed",
            "gate3_passed",
            "reviewer_verdict",
            "test_exit_code",
        }
        self.assertEqual(set(receipt["properties"].keys()), expected_fields)
        self.assertEqual(set(receipt["required"]), expected_fields)
        self.assertEqual(receipt["properties"]["reviewer_verdict"].get("enum"), ["APPROVED"])

        raw_audit = _extract_draft07_schema(REPO_ROOT / "workflow" / "roles" / "auditor_synthesizer.md")[0]
        self.assertIn("auditors_reporting", raw_audit["properties"])
        self.assertIn("findings", raw_audit["properties"])
        self.assertNotIn("raw_findings", raw_audit["properties"])
        self.assertNotIn("synthesis_metadata", raw_audit["properties"])

    def test_license_file_and_manifest_license_fields(self):
        license_file = REPO_ROOT / "LICENSE"
        self.assertTrue(license_file.is_file(), msg="Root LICENSE file is missing")
        self.assertIn("MIT", license_file.read_text(encoding="utf-8"))

        manifest_paths = [
            REPO_ROOT / "package.json",
            REPO_ROOT / "plugin.json",
            REPO_ROOT / ".antigravity-plugin" / "plugin.json",
            REPO_ROOT / ".claude-plugin" / "plugin.json",
            REPO_ROOT / ".codex-plugin" / "plugin.json",
            REPO_ROOT / ".cursor-plugin" / "plugin.json",
        ]
        for mp in manifest_paths:
            self.assertTrue(mp.is_file(), msg=f"Missing manifest: {mp}")
            data = json.loads(mp.read_text(encoding="utf-8"))
            self.assertEqual(data.get("name"), "pilot", msg=f"{mp} expected 'name': 'pilot'")
            self.assertEqual(data.get("license"), "MIT", msg=f"{mp} missing 'license': 'MIT'")


class TestLinksPathsAndBinariesParity(unittest.TestCase):
    def test_zero_windows_user_absolute_paths_in_tracked_markdown(self):
        tracked_md = _git_ls_files("*.md")
        offenders = []
        for rel in tracked_md:
            text = (REPO_ROOT / rel).read_text(encoding="utf-8", errors="replace")
            if "file:///C:/Users" in text or "file:///c:/Users" in text:
                offenders.append(rel)
        self.assertEqual(offenders, [], msg=f"Found hardcoded local file:///C:/Users paths in: {offenders}")

    def test_zero_broken_relative_markdown_links_in_tracked_markdown(self):
        tracked_md = _git_ls_files("*.md")
        link_re = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
        broken = []

        for rel in tracked_md:
            md_path = REPO_ROOT / rel
            text = md_path.read_text(encoding="utf-8", errors="replace")
            in_fence = False
            for idx, line in enumerate(text.splitlines(), 1):
                if re.match(r"^\s*(?:```|~~~)", line):
                    in_fence = not in_fence
                    continue
                if in_fence:
                    continue
                for m in link_re.finditer(line):
                    target = m.group(1).strip()
                    if not target or target.startswith(("http://", "https://", "#", "mailto:")):
                        continue
                    path_part = target.split("#", 1)[0].split("?", 1)[0]
                    if not path_part:
                        continue
                    resolved = (md_path.parent / path_part).resolve()
                    if not resolved.exists():
                        broken.append(f"{rel}:{idx} -> {target}")

        self.assertEqual(broken, [], msg=f"Broken relative markdown links found: {broken}")

    def test_zero_hardcoded_cwd_relative_script_cli_calls_in_operational_files(self):
        ops_prefixes = (
            "skills/",
            "agents/",
            ".opencode/",
            ".claude-plugin/",
            ".codex-plugin/",
            ".cursor-plugin/",
            "workflow/",
            "rules/",
        )
        cli_call_re = re.compile(
            r"(?:python3?|pwsh|powershell|bash|sh)\b[^\n`]*skills/verify-and-fix/scripts/",
            re.IGNORECASE,
        )
        tracked_files = _git_ls_files()
        offenders = []
        for rel in tracked_files:
            if not (rel.startswith(ops_prefixes) or rel in ("workflow.md", "README.md", "AGENTS.md")):
                continue
            if not rel.endswith((".md", ".js", ".mjs", ".ps1", ".sh")):
                continue
            text = (REPO_ROOT / rel).read_text(encoding="utf-8", errors="replace")
            for idx, line in enumerate(text.splitlines(), 1):
                if rel.startswith(ops_prefixes) and "skills/verify-and-fix/scripts/" in line:
                    offenders.append(f"{rel}:{idx}: {line.strip()}")
                elif cli_call_re.search(line):
                    offenders.append(f"{rel}:{idx}: {line.strip()}")

        self.assertEqual(offenders, [], msg=f"Hardcoded CWD-relative script CLI calls found: {offenders}")

    def test_git_executable_mode_100755_on_sh_and_unix_native_binaries(self):
        entries = _git_ls_files_stage()
        non_exec = []
        checked_count = 0

        for mode, rel in entries:
            is_sh = rel.endswith(".sh")
            is_unix_bin = (
                rel.startswith("skills/verify-and-fix/bin/")
                and any(f"/{plat}/" in rel for plat in ("linux-amd64", "linux-arm64", "darwin-amd64", "darwin-arm64"))
                and not rel.endswith((".jar", ".cjs", ".py", ".json"))
            )
            if is_sh or is_unix_bin:
                checked_count += 1
                if mode != "100755":
                    non_exec.append((mode, rel))

        self.assertGreater(checked_count, 0)
        self.assertEqual(non_exec, [], msg=f"Files missing Git mode 100755: {non_exec}")

    def test_shared_bin_common_dedup_and_windows_arm64_pe_architecture(self):
        common_dir = REPO_ROOT / "skills" / "verify-and-fix" / "bin" / "common"
        self.assertTrue(common_dir.is_dir(), msg="bin/common directory missing")
        for artifact in SHARED_ARTIFACTS:
            self.assertTrue((common_dir / artifact).is_file(), msg=f"Missing shared artifact: {artifact}")

        duplicates = []
        for plat in PLATFORM_DIRS:
            plat_dir = REPO_ROOT / "skills" / "verify-and-fix" / "bin" / plat
            if not plat_dir.is_dir():
                continue
            for item in plat_dir.iterdir():
                if item.name in SHARED_ARTIFACTS:
                    duplicates.append(f"{plat}/{item.name}")
        self.assertEqual(duplicates, [], msg=f"Duplicated shared artifacts in platform dirs: {duplicates}")

        win_arm64_dir = REPO_ROOT / "skills" / "verify-and-fix" / "bin" / "windows-arm64"
        self.assertTrue(win_arm64_dir.is_dir())
        arm64_exes = list(win_arm64_dir.glob("*.exe"))
        self.assertGreater(len(arm64_exes), 0)
        for exe_path in arm64_exes:
            data = exe_path.read_bytes()
            pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
            pe_sig = data[pe_offset : pe_offset + 4]
            self.assertEqual(pe_sig, b"PE\x00\x00", msg=f"Invalid PE signature in {exe_path}")
            machine = struct.unpack_from("<H", data, pe_offset + 4)[0]
            self.assertNotEqual(machine, 0x8664, msg=f"x86_64 PE binary found under windows-arm64: {exe_path.name}")
            self.assertEqual(machine, 0xAA64, msg=f"Expected ARM64 PE (0xAA64) in {exe_path.name}, got {hex(machine)}")

    def test_all_harness_manifests_bundle_skills_and_bin(self):
        pkg = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg.get("main"), ".opencode/plugins/pilot.js")
        self.assertTrue((REPO_ROOT / pkg["main"]).is_file(), msg=f"Missing package.json main entrypoint: {pkg['main']}")
        files = pkg.get("files")
        self.assertIsInstance(files, list, msg="package.json must declare explicit 'files' array for OpenCode/npm bundling")
        for required_entry in ("index.js", ".opencode/", "skills/", "!skills/**/__pycache__/**", "!skills/**/*.pyc"):
            self.assertIn(required_entry, files, msg=f"package.json 'files' missing '{required_entry}'")

        cursor_manifest = json.loads((REPO_ROOT / ".cursor-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(
            cursor_manifest.get("rules"),
            ["./rules/AGENTS.md"],
            msg=".cursor-plugin/plugin.json should declare './rules/AGENTS.md'",
        )

        for manifest_rel in (
            "plugin.json",
            ".antigravity-plugin/plugin.json",
            ".claude-plugin/plugin.json",
            ".codex-plugin/plugin.json",
            ".cursor-plugin/plugin.json",
        ):
            data = json.loads((REPO_ROOT / manifest_rel).read_text(encoding="utf-8"))
            skills_val = data.get("skills")
            if isinstance(skills_val, list):
                self.assertIn("./skills/", skills_val, msg=f"{manifest_rel} missing './skills/'")
            else:
                self.assertEqual(skills_val, "./skills/", msg=f"{manifest_rel} must point 'skills' to './skills/'")

    def test_orchestrator_step7_receipts_and_step8_iteration_head_parity(self):
        receipt_docs = (
            "skills/verify-and-fix/SKILL.md",
            "agents/orchestrator.agent.md",
            ".opencode/agents/orchestrator.md",
            ".claude-plugin/agents/orchestrator.md",
            ".codex-plugin/agents/orchestrator.md",
            ".cursor-plugin/agents/orchestrator.md",
            "workflow/roles/orchestrator.md",
        )
        for rel in receipt_docs:
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("execution_receipt", text, msg=f"{rel} missing execution_receipt verification")
            self.assertIn("TAMPERED_RECEIPT_ERROR", text, msg=f"{rel} missing TAMPERED_RECEIPT_ERROR")

        for rel in (
            "skills/verify-and-fix/SKILL.md",
            "agents/orchestrator.agent.md",
            ".opencode/agents/orchestrator.md",
            ".claude-plugin/agents/orchestrator.md",
            ".codex-plugin/agents/orchestrator.md",
            ".cursor-plugin/agents/orchestrator.md",
        ):
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertRegex(
                text,
                re.compile(r"update[^\n]*`iteration_start_head`[^\n]*workflow/candidate-fixes", re.IGNORECASE),
                msg=f"{rel} must advance iteration_start_head from workflow/candidate-fixes before next round",
            )

    def test_verifier_harness_authoring_invariants_parity_across_all_harnesses(self):
        verifier_docs = (
            "workflow/roles/verifier.md",
            "scripts/agent_templates/verifier.md",
            "agents/verifier.agent.md",
            ".opencode/agents/verifier.md",
            ".claude-plugin/agents/verifier.md",
            ".codex-plugin/agents/verifier.md",
            ".cursor-plugin/agents/verifier.md",
        )
        for rel in verifier_docs:
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("<harness_authoring_invariants>", text, msg=f"{rel} missing <harness_authoring_invariants>")
            self.assertIn("</harness_authoring_invariants>", text, msg=f"{rel} missing </harness_authoring_invariants>")
            self.assertNotIn("verify-mutant", text, msg=f"{rel} must not reference unimplemented verify-mutant CLI")

    def test_reviewer_implementer_and_skill_docs_alignment_parity(self):
        reviewer_docs = (
            "workflow/roles/reviewer.md",
            "scripts/agent_templates/reviewer.md",
            "agents/reviewer.agent.md",
            ".opencode/agents/reviewer.md",
            ".claude-plugin/agents/reviewer.md",
            ".codex-plugin/agents/reviewer.md",
            ".cursor-plugin/agents/reviewer.md",
        )
        for rel in reviewer_docs:
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("STATUS_DELTA_REGRESSION_PASS", text, msg=f"{rel} missing STATUS_DELTA_REGRESSION_PASS")
            self.assertNotIn("100% pass across F2P and P2P", text, msg=f"{rel} retains stale 100% P2P wording")
            self.assertNotIn("Do NOT penalize", text, msg=f"{rel} retains legacy ALL-CAPS negative directive")

        implementer_docs = (
            "workflow/roles/implementer.md",
            "scripts/agent_templates/implementer.md",
            "agents/implementer.agent.md",
            ".opencode/agents/implementer.md",
            ".claude-plugin/agents/implementer.md",
            ".codex-plugin/agents/implementer.md",
            ".cursor-plugin/agents/implementer.md",
        )
        for rel in implementer_docs:
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertIn(
                "execute and pass the Reviewer's stated edge-case test case",
                text,
                msg=f"{rel} missing empirical counter-proof execution requirement",
            )

        skill_text = (REPO_ROOT / "skills" / "verify-and-fix" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn(
            "max_work_units_per_agent = 1",
            skill_text,
            msg="skills/verify-and-fix/SKILL.md must document max_work_units_per_agent = 1",
        )

    def test_generated_agents_match_single_source_of_truth_and_have_no_cross_harness_leaks(self):
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "generate_agents.py"), "--check"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"scripts/generate_agents.py --check failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )

        antigravity_only_tokens = (
            "user-invokable",
            "disable-model-invocation",
            "enable_write_tools",
            "enable_subagent_tools",
            "enable_mcp_tools",
            "invoke_subagent",
            "send_message",
            "define_subagent",
            "manage_subagents",
            "ask_question",
            "antigravity-tools.md",
        )
        for harness_dir in (
            ".opencode/agents",
            ".claude-plugin/agents",
            ".codex-plugin/agents",
            ".cursor-plugin/agents",
        ):
            for md_path in sorted((REPO_ROOT / harness_dir).glob("*.md")):
                text = md_path.read_text(encoding="utf-8")
                leaks = [tok for tok in antigravity_only_tokens if tok in text]
                self.assertEqual(
                    leaks,
                    [],
                    msg=f"Antigravity-only tokens leaked into {md_path.relative_to(REPO_ROOT)}: {leaks}",
                )


if __name__ == "__main__":
    unittest.main()
