import test from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import plugin, { OPENCODE_TOOL_MAPPING } from '../index.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRootDir = path.resolve(__dirname, '..');
const expectedSkillRoot = path.resolve(repoRootDir, 'skills', 'verify-and-fix');

const REQUIRED_AGENTS = [
  'orchestrator',
  'sub-orchestrator',
  'auditor',
  'auditor-synthesizer',
  'verifier',
  'planner',
  'implementer',
  'reviewer',
];

test('exports plugin metadata and setup function via root index.js', () => {
  assert.equal(plugin.id, 'verify-and-fix');
  assert.equal(typeof plugin.setup, 'function');
  assert.equal(typeof OPENCODE_TOOL_MAPPING, 'string');
});

test('OPENCODE_TOOL_MAPPING injects pluginRootDir, skill root, and all 8 agents', () => {
  assert.ok(
    OPENCODE_TOOL_MAPPING.includes(repoRootDir),
    `Expected OPENCODE_TOOL_MAPPING to include pluginRootDir (${repoRootDir})`
  );
  assert.ok(
    OPENCODE_TOOL_MAPPING.includes(expectedSkillRoot),
    `Expected OPENCODE_TOOL_MAPPING to include skillPluginRoot (${expectedSkillRoot})`
  );

  // Extract the agent list from the subagent dispatch line and check all 8 agents are listed individually.
  const dispatchLine = OPENCODE_TOOL_MAPPING.split(/\r?\n/).find((line) =>
    line.includes('subagent') && line.includes('agent:')
  );
  assert.ok(dispatchLine, 'Expected subagent dispatch line in OPENCODE_TOOL_MAPPING');

  const parenMatch = dispatchLine.match(/\(([^)]+)\)\s*$/);
  assert.ok(parenMatch, `Expected parenthesized agent list in: ${dispatchLine}`);
  const listedAgents = parenMatch[1].split(',').map((s) => s.trim());

  for (const agentName of REQUIRED_AGENTS) {
    assert.ok(
      listedAgents.includes(agentName),
      `Expected agent "${agentName}" in OPENCODE_TOOL_MAPPING agent list: ${JSON.stringify(listedAgents)}`
    );
  }
  assert.equal(listedAgents.length, REQUIRED_AGENTS.length);
});

test('setup(ctx) registers context hook and injects pluginRootDir when ctx.skill.register succeeds', async () => {
  const registeredSkills = [];
  const registeredHooks = [];

  const ctx = {
    skill: {
      async register(skill) {
        registeredSkills.push(skill);
      },
    },
    session: {
      hook(eventName, handler) {
        registeredHooks.push({ eventName, handler });
      },
    },
  };

  await plugin.setup(ctx);

  assert.ok(registeredSkills.length >= 1, 'Expected at least one skill registered');
  const vafSkill = registeredSkills.find((s) => s.id === 'verify-and-fix');
  assert.ok(vafSkill, 'Expected verify-and-fix skill to be registered');
  assert.equal(vafSkill.pluginRootDir, repoRootDir);
  assert.ok(
    vafSkill.content.includes(`pluginRootDir: ${repoRootDir}`),
    'Expected pluginRootDir HTML comment in injected skill content'
  );
  assert.ok(
    vafSkill.content.includes(expectedSkillRoot),
    'Expected resolved skill root in injected skill content'
  );
  assert.equal(
    vafSkill.content.includes('<PLUGIN_ROOT>'),
    false,
    'Expected all <PLUGIN_ROOT> placeholders to be replaced in skill content'
  );

  assert.equal(registeredHooks.length, 1);
  assert.equal(registeredHooks[0].eventName, 'context');
  assert.equal(await registeredHooks[0].handler({}), OPENCODE_TOOL_MAPPING);
  assert.equal(await registeredHooks[0].handler({ parentSessionId: 'child-1' }), null);
});

test('setup(ctx) registers context hook when ctx.skill.transform succeeds', async () => {
  const transformedSkills = [];
  const registeredHooks = [];

  const ctx = {
    skill: {
      async transform(fn) {
        const draft = {
          add(skill) {
            transformedSkills.push(skill);
          },
        };
        fn(draft);
      },
    },
    session: {
      hook(eventName, handler) {
        registeredHooks.push({ eventName, handler });
      },
    },
  };

  await plugin.setup(ctx);

  assert.ok(transformedSkills.length >= 1, 'Expected at least one skill added via transform');
  const vafSkill = transformedSkills.find((s) => s.id === 'verify-and-fix');
  assert.ok(vafSkill);
  assert.equal(vafSkill.pluginRootDir, repoRootDir);
  assert.equal(registeredHooks.length, 1);
  assert.equal(registeredHooks[0].eventName, 'context');
  assert.equal(await registeredHooks[0].handler(undefined), OPENCODE_TOOL_MAPPING);
});

test('setup(ctx) registers context hook when ctx.skill is absent (undefined)', async () => {
  const registeredHooks = [];

  const ctx = {
    skill: undefined,
    session: {
      hook(eventName, handler) {
        registeredHooks.push({ eventName, handler });
      },
    },
  };

  await plugin.setup(ctx);

  assert.equal(registeredHooks.length, 1);
  assert.equal(registeredHooks[0].eventName, 'context');
  assert.equal(await registeredHooks[0].handler({ parentSessionId: null }), OPENCODE_TOOL_MAPPING);
  assert.equal(await registeredHooks[0].handler({ parentSessionId: 'parent-123' }), null);
});

test('setup(ctx) still registers context hook when ctx.skill.register() throws', async () => {
  const registeredHooks = [];
  const origConsoleError = console.error;
  console.error = () => {};

  try {
    const ctx = {
      skill: {
        async register() {
          throw new Error('simulated host register failure');
        },
      },
      session: {
        hook(eventName, handler) {
          registeredHooks.push({ eventName, handler });
        },
      },
    };

    await plugin.setup(ctx);
  } finally {
    console.error = origConsoleError;
  }

  assert.equal(registeredHooks.length, 1);
  assert.equal(registeredHooks[0].eventName, 'context');
  assert.equal(await registeredHooks[0].handler({}), OPENCODE_TOOL_MAPPING);
  assert.equal(await registeredHooks[0].handler({ parentSessionId: 'sub-1' }), null);
});

test('setup(ctx) handles null/missing session gracefully', async () => {
  await plugin.setup(null);
  await plugin.setup({});
});
