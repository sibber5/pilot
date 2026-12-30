import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import packagePlugin, {
  evaluatePermissionGuard as packageEvaluatePermissionGuard,
  loadPluginAgents as packageLoadPluginAgents,
  loadPluginSkills as packageLoadPluginSkills,
  parseFrontmatter as packageParseFrontmatter,
} from '../index.js';
import plugin, {
  evaluatePermissionGuard,
  loadPluginAgents,
  loadPluginSkills,
  parseFrontmatter,
} from '../.opencode/plugins/pilot.js';

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

test('published package root index.js re-exports the OpenCode V2 plugin entrypoint', async () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(REPO_ROOT, 'package.json'), 'utf8'));
  assert.equal(pkg.main, './index.js');
  assert.equal(pkg.exports['.'], './index.js');
  assert.strictEqual(packagePlugin, plugin);
  assert.equal(packagePlugin.id, 'pilot');
  assert.equal(typeof packagePlugin.setup, 'function');
  assert.strictEqual(packageEvaluatePermissionGuard, evaluatePermissionGuard);
  assert.strictEqual(packageLoadPluginAgents, loadPluginAgents);
  assert.strictEqual(packageLoadPluginSkills, loadPluginSkills);
  assert.strictEqual(packageParseFrontmatter, parseFrontmatter);
});

test('parseFrontmatter parses folded description and nested permissions', () => {
  const sample = `---
name: auditor
description: >-
  Read-only auditor
  for Pilot.
mode: subagent
permissions:
  - action: edit
    resource: "*"
    effect: deny
---

Body text.`;
  const parsed = parseFrontmatter(sample);
  assert.equal(parsed.frontmatter.name, 'auditor');
  assert.equal(parsed.frontmatter.description, 'Read-only auditor for Pilot.');
  assert.equal(parsed.frontmatter.mode, 'subagent');
  assert.deepEqual(parsed.frontmatter.permissions, [
    { action: 'edit', resource: '*', effect: 'deny' },
  ]);
  assert.equal(parsed.content, 'Body text.');
});

test('loadPluginSkills resolves <SKILL_ROOT> and legacy <PLUGIN_ROOT> placeholders for loaded skills', () => {
  const tmpSkillsDir = fs.mkdtempSync(path.join(os.tmpdir(), 'pilot-skills-'));
  try {
    const sampleDir = path.join(tmpSkillsDir, 'sample-skill');
    fs.mkdirSync(sampleDir);
    fs.writeFileSync(
      path.join(sampleDir, 'SKILL.md'),
      '---\nname: sample-skill\ndescription: Sample skill.\n---\nRun python "<SKILL_ROOT>/scripts/tool.py" and "<PLUGIN_ROOT>/scripts/legacy.py".\n',
      'utf8'
    );

    const synthetic = loadPluginSkills(tmpSkillsDir, tmpSkillsDir);
    assert.equal(synthetic.length, 1);
    assert.equal(synthetic[0].name, 'sample-skill');
    assert.ok(synthetic[0].content.includes(sampleDir));
    assert.ok(!synthetic[0].content.includes('<SKILL_ROOT>'));
    assert.ok(!synthetic[0].content.includes('<PLUGIN_ROOT>'));
  } finally {
    fs.rmSync(tmpSkillsDir, { recursive: true, force: true });
  }

  const repoSkills = loadPluginSkills();
  assert.ok(repoSkills.length >= 1);
  for (const skill of repoSkills) {
    assert.ok(skill.name);
    assert.ok(skill.content);
    assert.ok(!skill.content.includes('<SKILL_ROOT>'));
    assert.ok(!skill.content.includes('<PLUGIN_ROOT>'));
    assert.ok(skill.content.includes('Pilot OpenCode Tool Mapping'));
  }
});

test('loadPluginAgents loads shared agents with role-appropriate OpenCode V2 permissions', () => {
  const tmpAgentsDir = fs.mkdtempSync(path.join(os.tmpdir(), 'pilot-agents-'));
  try {
    fs.writeFileSync(
      path.join(tmpAgentsDir, 'custom-file.md'),
      '---\nname: auditor\ndescription: Read-only auditor.\n---\nAudit body.\n',
      'utf8'
    );
    fs.writeFileSync(
      path.join(tmpAgentsDir, 'reviewer.md'),
      '---\nname: reviewer\ndescription: Clean-context reviewer.\n---\nReview body.\n',
      'utf8'
    );
    fs.writeFileSync(
      path.join(tmpAgentsDir, 'implementer.md'),
      '---\nname: implementer\ndescription: Scoped implementer.\n---\nImplement body.\n',
      'utf8'
    );
    fs.writeFileSync(
      path.join(tmpAgentsDir, 'explicit-perms.md'),
      '---\ndescription: Explicit perms agent.\npermissions:\n  - action: shell\n    resource: "*"\n    effect: deny\n---\nBody.\n',
      'utf8'
    );

    const synthetic = loadPluginAgents(tmpAgentsDir);
    const synById = Object.fromEntries(synthetic.map((a) => [a.id, a]));
    assert.deepEqual(
      Object.keys(synById).sort(),
      ['auditor', 'explicit-perms', 'implementer', 'reviewer']
    );
    assert.ok(synById.auditor.permissions?.some((p) => p.action === 'edit' && p.effect === 'deny'));
    assert.ok(synById.reviewer.permissions?.some((p) => p.action === 'edit' && p.effect === 'deny'));
    assert.ok(synById.reviewer.permissions?.some((p) => p.action === 'shell' && p.effect === 'deny'));
    assert.ok(
      !(synById.implementer.permissions ?? []).some(
        (p) => ['edit', 'write', 'patch'].includes(p.action) && p.effect === 'deny'
      )
    );
    assert.ok(
      synById['explicit-perms'].permissions?.some((p) => p.action === 'shell' && p.effect === 'deny')
    );
  } finally {
    fs.rmSync(tmpAgentsDir, { recursive: true, force: true });
  }

  const agentFileCount = fs
    .readdirSync(path.join(REPO_ROOT, 'agents'))
    .filter((f) => f.endsWith('.md')).length;

  const agents = loadPluginAgents();
  assert.ok(agents.length >= 1);
  assert.equal(agents.length, agentFileCount);
  const byId = Object.fromEntries(agents.map((a) => [a.id, a]));
  assert.equal(Object.keys(byId).length, agents.length);
  for (const agent of agents) {
    assert.ok(agent.id);
    assert.equal(agent.mode, 'subagent');
    assert.ok(agent.system);
  }

  if (byId.auditor) {
    assert.equal(byId.auditor.steps, 15);
    assert.ok(byId.auditor.permissions?.some((p) => p.action === 'edit' && p.effect === 'deny'));
    assert.ok(byId.auditor.permissions?.some((p) => p.action === 'shell' && p.resource === '*' && p.effect === 'deny'));
    assert.ok(byId.auditor.permissions?.some((p) => p.action === 'shell' && p.resource === 'git diff *' && p.effect === 'allow'));
    assert.ok(byId.auditor.permissions?.some((p) => p.action === 'shell' && p.resource === 'diff *' && p.effect === 'allow'));
    assert.ok(byId.auditor.permissions?.some((p) => p.action === 'shell' && p.resource === 'jq *' && p.effect === 'allow'));
    assert.ok(byId.auditor.permissions?.some((p) => p.action === 'shell' && p.resource === 'git check-ignore *' && p.effect === 'allow'));
    assert.ok(byId.auditor.permissions?.some((p) => p.action === 'shell' && p.resource === 'git -C *' && p.effect === 'allow'));
    assert.ok(!byId.auditor.permissions?.some((p) => p.action === 'shell' && p.resource === 'rg*' && p.effect === 'allow'));
  }
  if (byId.verifier) {
    assert.equal(byId.verifier.steps, 10);
  }
  if (byId.reviewer) {
    assert.equal(byId.reviewer.steps, 6);
    assert.ok(byId.reviewer.permissions?.some((p) => p.action === 'edit' && p.effect === 'deny'));
    assert.ok(byId.reviewer.permissions?.some((p) => p.action === 'shell' && p.effect === 'deny'));
  }
  if (byId.implementer) {
    assert.equal(byId.implementer.steps, 8);
    assert.ok(
      !(byId.implementer.permissions ?? []).some(
        (p) => ['edit', 'write', 'patch'].includes(p.action) && p.effect === 'deny'
      )
    );
  }
});

test('setup registers skills, agents, context hook, and permission hook', async () => {
  const addedSkills = [];
  const updatedAgents = [];
  const hooks = {};

  const ctx = {
    skill: {
      async transform(cb) {
        cb({ add: (s) => addedSkills.push(s) });
      },
    },
    agent: {
      async transform(cb) {
        cb({
          update: (id, fn) => {
            const target = {};
            fn(target);
            updatedAgents.push({ id, ...target });
          },
        });
      },
    },
    session: {
      async hook(name, fn) {
        hooks[`session:${name}`] = fn;
      },
    },
    permission: {
      async hook(name, fn) {
        hooks[`permission:${name}`] = fn;
      },
    },
  };

  await plugin.setup(ctx);
  const expectedSkills = loadPluginSkills();
  const expectedAgents = loadPluginAgents();
  assert.deepEqual(
    addedSkills.map((s) => s.id).sort(),
    expectedSkills.map((s) => s.id).sort()
  );
  assert.deepEqual(
    updatedAgents.map((a) => a.id).sort(),
    expectedAgents.map((a) => a.id).sort()
  );

  const inactiveRootEvent = { system: [], cwd: os.tmpdir() };
  hooks['session:context'](inactiveRootEvent);
  assert.equal(inactiveRootEvent.system.length, 0);

  const tmpActive = fs.mkdtempSync(path.join(os.tmpdir(), 'pilot-ctx-'));
  try {
    fs.writeFileSync(
      path.join(tmpActive, '.workflow_state.json'),
      JSON.stringify({ working_state: { active_phase: 'STAGE_1_AUDIT' } }),
      'utf8'
    );
    const activeRootEvent = { system: [], cwd: tmpActive };
    hooks['session:context'](activeRootEvent);
    assert.ok(activeRootEvent.system.length >= 1);
    assert.ok(activeRootEvent.system.every((block) => block.type === 'text' && Boolean(block.text)));

    const workerEvent = { system: [], agent: 'reviewer', cwd: tmpActive };
    hooks['session:context'](workerEvent);
    assert.equal(workerEvent.system.length, 0);
  } finally {
    fs.rmSync(tmpActive, { recursive: true, force: true });
  }
  assert.equal(typeof hooks['permission:evaluate'], 'function');
});

test('evaluatePermissionGuard enforces Tier 3 and Gate 1 rules when active', () => {
  const prevCI = process.env.CI;
  const prevNonInteractive = process.env.PILOT_NON_INTERACTIVE;
  delete process.env.CI;
  delete process.env.PILOT_NON_INTERACTIVE;
  const tmpRepo = fs.mkdtempSync(path.join(os.tmpdir(), 'pilot-guard-'));
  try {
    const activeCtx = {
      active: true,
      featureActive: true,
      inWorktree: false,
      branch: 'workflow/feature/u1',
      repoRoot: tmpRepo,
      cwd: tmpRepo,
    };

    const push = evaluatePermissionGuard(
      { action: 'shell', resources: ['git push origin main'] },
      activeCtx
    );
    assert.equal(push.effect, 'ask');

    const testEdit = evaluatePermissionGuard(
      { action: 'edit', resources: ['tests/test_sample.py'] },
      activeCtx
    );
    assert.equal(testEdit.effect, 'deny');

    const harnessEdit = evaluatePermissionGuard(
      { action: 'write', resources: ['.agent_harness/reproduce_1.py'] },
      activeCtx
    );
    assert.equal(harnessEdit.effect, 'deny');

    const policyEdit = evaluatePermissionGuard(
      { action: 'write', resources: ['.agent_harness/allowed_files.json'] },
      activeCtx
    );
    assert.equal(policyEdit.effect, 'deny');

    const verifyHarnessEdit = evaluatePermissionGuard(
      { action: 'write', resources: ['.agent_harness/reproduce_1.py'] },
      { ...activeCtx, featureActive: false, branch: 'workflow/verify/f1' }
    );
    assert.equal(verifyHarnessEdit, null);

    // Primary-repo unit allowlist enforced and cannot override test protection
    const unitDir = path.join(tmpRepo, '.agent_harness', 'units', 'u1');
    fs.mkdirSync(unitDir, { recursive: true });
    fs.writeFileSync(
      path.join(unitDir, 'allowed_files.json'),
      JSON.stringify(['src/app.py', 'tests/test_sample.py']),
      'utf8'
    );
    assert.equal(
      evaluatePermissionGuard({ action: 'edit', resources: ['src/app.py'] }, { ...activeCtx, unitId: 'u1' }),
      null
    );
    assert.equal(
      evaluatePermissionGuard({ action: 'edit', resources: ['src/other.py'] }, { ...activeCtx, unitId: 'u1' }).effect,
      'deny'
    );
    assert.equal(
      evaluatePermissionGuard({ action: 'edit', resources: ['tests/test_sample.py'] }, { ...activeCtx, unitId: 'u1' }).effect,
      'deny'
    );

    // Tier 3 bypass checks (including setup-workspace --reset-integration-branch)
    for (const cmd of [
      'rm -rf / # .worktrees/',
      'bash skills/audit-and-fix/scripts/clean-workspace.sh --reset-root',
      'bash skills/audit-and-fix/scripts/setup-workspace.sh --fresh --reset-integration-branch',
      'Remove-Item -Recurse -Force src',
    ]) {
      assert.equal(
        evaluatePermissionGuard({ action: 'shell', resources: [cmd] }, activeCtx).effect,
        'ask',
        `Expected ask for: ${cmd}`
      );
    }

    // Symlink escape detection
    const outsideDir = fs.mkdtempSync(path.join(os.tmpdir(), 'pilot-outside-'));
    try {
      const linkPath = path.join(tmpRepo, 'escape-link');
      try {
        fs.symlinkSync(outsideDir, linkPath, 'junction');
        const escaped = evaluatePermissionGuard(
          { action: 'write', resources: [path.join(linkPath, 'evil.txt')] },
          activeCtx
        );
        assert.equal(escaped.effect, 'deny');
      } catch {
        // Skip symlink assertion only if OS denies symlink creation
      }
    } finally {
      fs.rmSync(outsideDir, { recursive: true, force: true });
    }

    // Auditor read-only pipes/quoted regexes/git -C allowed; unsafe chaining/mutations and reviewer shell blocked
    assert.equal(
      evaluatePermissionGuard(
        { action: 'shell', agent: 'auditor', resources: ['rg -o "foo|bar" src/ | head -n 20'] },
        activeCtx
      ),
      null
    );
    assert.equal(
      evaluatePermissionGuard(
        { action: 'shell', agent: 'auditor', resources: [`git -C "${tmpRepo}" diff HEAD`] },
        activeCtx
      ),
      null
    );
    assert.equal(
      evaluatePermissionGuard(
        { action: 'shell', agent: 'auditor', resources: [`git -C "${tmpRepo}" -c core.pager=evil log`] },
        activeCtx
      ).effect,
      'deny'
    );
    assert.equal(
      evaluatePermissionGuard(
        { action: 'shell', agent: 'reviewer', resources: ['git status'] },
        activeCtx
      ).effect,
      'deny'
    );
    const auditorChain = evaluatePermissionGuard(
      { action: 'shell', agent: 'auditor', resources: ['git diff HEAD; rm -rf src'] },
      activeCtx
    );
    assert.equal(auditorChain.effect, 'deny');

    // Target-path Gate 1 enforcement from primary cwd
    const primaryCtx = { ...activeCtx, featureActive: false, branch: 'main', primaryRoot: tmpRepo };
    const wtTestPath = path.join(tmpRepo, '.worktrees', 'feature-u1', 'tests', 'test_sample.py');
    assert.equal(
      evaluatePermissionGuard({ action: 'edit', resources: [wtTestPath] }, primaryCtx).effect,
      'deny'
    );

    // Dynamic protected branch + git clean -fd + plain rm + checkout -- + restore blocked
    const devCtx = { ...activeCtx, branch: 'develop', protectedBranches: new Set(['main', 'master', 'develop']) };
    for (const cmd of [
      'git merge workflow/candidate-fixes',
      'git clean -fd',
      'git checkout -- src/app.py',
      'git restore src/app.py',
      'rm src/app.py',
    ]) {
      const res = evaluatePermissionGuard({ action: 'shell', resources: [cmd] }, devCtx);
      assert.equal(res.effect, 'ask', `Expected ask for: ${cmd}`);
      assert.ok(res.message.includes('clean-workspace --finalize'), `Missing recovery hint for: ${cmd}`);
    }
    assert.equal(
      evaluatePermissionGuard({ action: 'shell', resources: ['git restore --staged src/app.py'] }, devCtx),
      null
    );

    // Agent-scoped edit boundaries for implementer & verifier
    assert.equal(
      evaluatePermissionGuard(
        { action: 'edit', agent: 'implementer', resources: [path.join(tmpRepo, 'src', 'app.py')] },
        primaryCtx
      ).effect,
      'deny'
    );
    const featSrc = path.join(tmpRepo, '.worktrees', 'feature-u1', 'src', 'app.py');
    assert.equal(
      evaluatePermissionGuard({ action: 'edit', agent: 'implementer', resources: [featSrc] }, primaryCtx),
      null
    );
    assert.equal(
      evaluatePermissionGuard(
        { action: 'edit', agent: 'verifier', resources: [path.join(tmpRepo, '.worktrees', 'verify-f1', 'src', 'app.py')] },
        primaryCtx
      ).effect,
      'deny'
    );
    assert.equal(
      evaluatePermissionGuard(
        { action: 'write', agent: 'verifier', resources: [path.join(tmpRepo, '.worktrees', 'verify-f1', '.agent_harness', 'reproduce_f1.py')] },
        primaryCtx
      ),
      null
    );

    // Tier 2 build config requires explicit allow_build_files: true
    fs.writeFileSync(path.join(unitDir, 'allowed_files.json'), JSON.stringify(['pyproject.toml']), 'utf8');
    assert.equal(
      evaluatePermissionGuard({ action: 'edit', resources: ['pyproject.toml'] }, { ...activeCtx, unitId: 'u1' }).effect,
      'deny'
    );
    fs.writeFileSync(
      path.join(unitDir, 'allowed_files.json'),
      JSON.stringify({ allowed_files: ['pyproject.toml'], allow_build_files: true }),
      'utf8'
    );
    assert.equal(
      evaluatePermissionGuard({ action: 'edit', resources: ['pyproject.toml'] }, { ...activeCtx, unitId: 'u1' }),
      null
    );

    const inactive = evaluatePermissionGuard(
      { action: 'shell', resources: ['git push origin main'] },
      { ...activeCtx, active: false }
    );
    assert.equal(inactive, null);

    // F-09: escaped quote inside double quotes & unclosed-quote git commands fail closed
    for (const bypassCmd of [
      'git -c alias.x="a\\"b" push origin main',
      'git push origin main "unclosed',
      'git reset --hard "unclosed',
    ]) {
      assert.equal(
        evaluatePermissionGuard({ action: 'shell', resources: [bypassCmd] }, activeCtx).effect,
        'ask',
        `Expected ask for: ${bypassCmd}`
      );
    }

    // F-01: verify worktree harness writes allowed even without agent tag during STAGE_1_AUDIT; prod edits denied
    const stage1Ctx = { ...primaryCtx, activePhase: 'STAGE_1_AUDIT' };
    assert.equal(
      evaluatePermissionGuard(
        { action: 'write', resources: [path.join(tmpRepo, '.worktrees', 'verify-f1', '.agent_harness', 'reproduce_f1.py')] },
        stage1Ctx
      ),
      null
    );
    assert.equal(
      evaluatePermissionGuard(
        { action: 'edit', resources: [path.join(tmpRepo, '.worktrees', 'verify-f1', 'src', 'app.py')] },
        stage1Ctx
      ).effect,
      'deny'
    );

    // F-01: OpenCode fast-path delegation (no overrideCtx) gates integration branch delivery even when COMPLETED/inactive
    fs.writeFileSync(
      path.join(tmpRepo, '.workflow_state.json'),
      JSON.stringify({
        default_branch: 'develop',
        integration_branch: 'workflow/candidate-fixes',
        working_state: { active_phase: 'COMPLETED' },
      }),
      'utf8'
    );
    assert.equal(
      evaluatePermissionGuard({
        action: 'shell',
        resources: ['git merge workflow/candidate-fixes'],
        metadata: { cwd: tmpRepo },
      }).effect,
      'ask'
    );
    assert.equal(
      evaluatePermissionGuard({
        action: 'bash',
        resources: ['git push origin workflow/candidate-fixes'],
        metadata: { cwd: tmpRepo },
      }).effect,
      'ask'
    );
    assert.equal(
      evaluatePermissionGuard({
        action: 'shell',
        resources: ['git push origin develop'],
        metadata: { cwd: tmpRepo },
      }),
      null
    );
  } finally {
    fs.rmSync(tmpRepo, { recursive: true, force: true });
    if (prevCI !== undefined) process.env.CI = prevCI;
    if (prevNonInteractive !== undefined) process.env.PILOT_NON_INTERACTIVE = prevNonInteractive;
  }
});
