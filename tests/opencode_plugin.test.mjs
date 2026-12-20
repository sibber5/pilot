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

test('loadPluginSkills resolves <PLUGIN_ROOT> placeholder for loaded skills', () => {
  const tmpSkillsDir = fs.mkdtempSync(path.join(os.tmpdir(), 'pilot-skills-'));
  try {
    const sampleDir = path.join(tmpSkillsDir, 'sample-skill');
    fs.mkdirSync(sampleDir);
    fs.writeFileSync(
      path.join(sampleDir, 'SKILL.md'),
      '---\nname: sample-skill\ndescription: Sample skill.\n---\nRun python "<PLUGIN_ROOT>/scripts/tool.py".\n',
      'utf8'
    );

    const synthetic = loadPluginSkills(tmpSkillsDir, tmpSkillsDir);
    assert.equal(synthetic.length, 1);
    assert.equal(synthetic[0].name, 'sample-skill');
    assert.ok(synthetic[0].content.includes(sampleDir));
    assert.ok(!synthetic[0].content.includes('<PLUGIN_ROOT>'));
  } finally {
    fs.rmSync(tmpSkillsDir, { recursive: true, force: true });
  }

  const repoSkills = loadPluginSkills();
  assert.ok(repoSkills.length >= 1);
  for (const skill of repoSkills) {
    assert.ok(skill.name);
    assert.ok(skill.content);
    assert.ok(!skill.content.includes('<PLUGIN_ROOT>'));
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
    assert.ok(byId.auditor.permissions?.some((p) => p.action === 'edit' && p.effect === 'deny'));
  }
  if (byId.reviewer) {
    assert.ok(byId.reviewer.permissions?.some((p) => p.action === 'edit' && p.effect === 'deny'));
    assert.ok(byId.reviewer.permissions?.some((p) => p.action === 'shell' && p.effect === 'deny'));
  }
  if (byId.implementer) {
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

  const rootEvent = { system: [] };
  hooks['session:context'](rootEvent);
  assert.ok(rootEvent.system.length >= 1);
  assert.ok(rootEvent.system.every((block) => block.type === 'text' && Boolean(block.text)));

  const workerEvent = { system: [], agent: 'reviewer' };
  hooks['session:context'](workerEvent);
  assert.equal(workerEvent.system.length, 0);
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
    assert.equal(harnessEdit, null);

    const inactive = evaluatePermissionGuard(
      { action: 'shell', resources: ['git push origin main'] },
      { ...activeCtx, active: false }
    );
    assert.equal(inactive, null);
  } finally {
    fs.rmSync(tmpRepo, { recursive: true, force: true });
    if (prevCI !== undefined) process.env.CI = prevCI;
    if (prevNonInteractive !== undefined) process.env.PILOT_NON_INTERACTIVE = prevNonInteractive;
  }
});
