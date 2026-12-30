/**
 * Pilot plugin for OpenCode (V2 server plugin API).
 *
 * Registers:
 * - Skills from skills/<name>/SKILL.md via ctx.skill.transform()
 * - Specialist subagents loaded from agents/<name>.md via ctx.agent.transform() with OpenCode V2 permissions
 * - Root-session tool/path context via ctx.session.hook("context")
 * - Tier 3 & Gate 1 active-worktree guards via ctx.permission.hook("evaluate"), delegating active
 *   evaluations to the single canonical scripts/guard_tool.py (--harness opencode) with a zero-subprocess
 *   fast path for inactive non-Pilot sessions.
 */

import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const pluginRootDir = path.resolve(__dirname, '../..');
const skillsDir = path.join(pluginRootDir, 'skills');
const agentsDir = path.join(pluginRootDir, 'agents');
const skillRootDir = path.join(skillsDir, 'audit-and-fix');
const guardScriptPath = path.join(pluginRootDir, 'scripts', 'guard_tool.py');

const WORKER_AGENT_IDS = new Set(['auditor', 'verifier', 'implementer', 'reviewer']);

const POLICY = JSON.parse(
  fs.readFileSync(path.join(pluginRootDir, 'scripts', 'policy.json'), 'utf8')
);
const TERMINAL_WORKFLOW_PHASES = new Set(POLICY.terminal_workflow_phases);

function buildAuditorReadonlyShellResources(policy) {
  const resources = [];
  const addCommand = (cmd) => {
    const clean = String(cmd || '').trim();
    if (!clean) return;
    resources.push(clean, `${clean} *`);
  };
  for (const sub of policy.readonly_git_subcommands || []) {
    addCommand(`git ${sub}`);
  }
  addCommand('git branch');
  addCommand('git tag');
  addCommand('git worktree list');
  // Allow git -C <dir> <readonly-subcmd>; permission.hook("evaluate") -> guard_tool.py enforces subcommand & flag safety.
  resources.push('git -C *');
  for (const cmd of policy.readonly_shell_commands || []) {
    addCommand(cmd);
  }
  return resources;
}

export const AUDITOR_READONLY_SHELL_RESOURCES = buildAuditorReadonlyShellResources(POLICY);

// OpenCode V2 evaluates permission rules sequentially (last matching rule wins).
const OPENCODE_AGENT_PERMISSIONS = {
  auditor: [
    { action: 'edit', resource: '*', effect: 'deny' },
    { action: 'write', resource: '*', effect: 'deny' },
    { action: 'patch', resource: '*', effect: 'deny' },
    { action: 'shell', resource: '*', effect: 'deny' },
    { action: 'bash', resource: '*', effect: 'deny' },
    ...AUDITOR_READONLY_SHELL_RESOURCES.map((resource) => ({ action: 'shell', resource, effect: 'allow' })),
    ...AUDITOR_READONLY_SHELL_RESOURCES.map((resource) => ({ action: 'bash', resource, effect: 'allow' })),
  ],
  reviewer: [
    { action: 'edit', resource: '*', effect: 'deny' },
    { action: 'write', resource: '*', effect: 'deny' },
    { action: 'patch', resource: '*', effect: 'deny' },
    { action: 'shell', resource: '*', effect: 'deny' },
    { action: 'bash', resource: '*', effect: 'deny' },
  ],
};

const OPENCODE_AGENT_STEPS = {
  auditor: 15,
  verifier: 10,
  implementer: 8,
  reviewer: 6,
};

let cachedPythonBin = null;

export const OPENCODE_CONTEXT_BLOCK = [
  `Pilot active workflow detected; skill script root: \`${skillRootDir}\`.`,
  'Delegate roles with `subagent` and run `pilot_gate.py` via `shell`/`bash`.',
].join('\n');

export function parseFrontmatter(raw) {
  const match = raw.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n?([\s\S]*)$/);
  if (!match) return { frontmatter: {}, content: raw };

  const lines = match[1].split(/\r?\n/);
  const frontmatter = {};
  let currentKey = null;
  let currentPerm = null;

  for (const line of lines) {
    if (/^\s*$/.test(line)) continue;

    if (currentKey === 'permissions') {
      const itemStart = line.match(/^\s*-\s+([A-Za-z0-9_-]+):\s*(.*)$/);
      if (itemStart) {
        currentPerm = {};
        currentPerm[itemStart[1]] = stripQuotes(itemStart[2].trim());
        frontmatter.permissions.push(currentPerm);
        continue;
      }
      const itemProp = line.match(/^\s+([A-Za-z0-9_-]+):\s*(.*)$/);
      if (itemProp && currentPerm) {
        currentPerm[itemProp[1]] = stripQuotes(itemProp[2].trim());
        continue;
      }
    }

    const kv = line.match(/^([A-Za-z0-9_-]+):\s*(.*)$/);
    if (kv) {
      const key = kv[1];
      const val = kv[2].trim();
      currentKey = key;
      currentPerm = null;
      if (key === 'permissions' && val === '') {
        frontmatter.permissions = [];
      } else if (/^(>[+-]?|\|[+-]?)$/.test(val)) {
        frontmatter[key] = '';
      } else {
        frontmatter[key] = stripQuotes(val);
      }
    } else if (currentKey && typeof frontmatter[currentKey] === 'string') {
      frontmatter[currentKey] = `${frontmatter[currentKey]} ${line.trim()}`.trim();
    }
  }

  return { frontmatter, content: match[2].trimStart() };
}

function stripQuotes(value) {
  return value.replace(/^(["'])([\s\S]*)\1$/, '$2');
}

function buildSkillOpenCodeContext(entryDir, rootDir) {
  return [
    '**Pilot OpenCode Tool Mapping:**',
    `- Plugin root: \`${rootDir}\``,
    `- Skill script root: \`${entryDir}\``,
    '- Delegate specialist roles with `subagent` (`auditor`, `verifier`, `implementer`, `reviewer`).',
    '- Run `pilot_gate.py` via `shell`/`bash` for deterministic routing and Gates 1-3.',
    '- Active workflow state enforces Tier 3 and Gate 1 rules via `permission.hook("evaluate")`.',
  ].join('\n');
}

export function loadPluginSkills(baseSkillsDir = skillsDir, rootDir = pluginRootDir) {
  if (!fs.existsSync(baseSkillsDir)) return [];
  const loaded = [];
  for (const entry of fs.readdirSync(baseSkillsDir, { withFileTypes: true })) {
    if (!entry.isDirectory() || entry.name.startsWith('.')) continue;
    const entryDir = path.join(baseSkillsDir, entry.name);
    const skillPath = path.join(entryDir, 'SKILL.md');
    if (!fs.existsSync(skillPath)) continue;
    const { frontmatter, content } = parseFrontmatter(fs.readFileSync(skillPath, 'utf8'));
    loaded.push({
      id: entry.name,
      name: frontmatter.name || entry.name,
      ...(frontmatter.description ? { description: frontmatter.description } : {}),
      path: skillPath,
      content: `${content.replace(/<(?:SKILL_ROOT|PLUGIN_ROOT)>/g, entryDir).trimEnd()}\n\n${buildSkillOpenCodeContext(entryDir, rootDir)}\n`,
      pluginRootDir: rootDir,
    });
  }
  return loaded;
}

export function loadPluginAgents(baseAgentsDir = agentsDir) {
  if (!fs.existsSync(baseAgentsDir)) return [];
  const loaded = [];
  for (const entry of fs.readdirSync(baseAgentsDir, { withFileTypes: true })) {
    if (!entry.isFile() || !entry.name.endsWith('.md')) continue;
    const fallbackId = path.basename(entry.name, '.md');
    const fullPath = path.join(baseAgentsDir, entry.name);
    const { frontmatter, content } = parseFrontmatter(fs.readFileSync(fullPath, 'utf8'));
    const id = frontmatter.name || fallbackId;
    const permissions = Array.isArray(frontmatter.permissions)
      ? frontmatter.permissions
      : OPENCODE_AGENT_PERMISSIONS[id];
    loaded.push({
      id,
      description: frontmatter.description || '',
      mode: 'subagent',
      ...(OPENCODE_AGENT_STEPS[id] ? { steps: OPENCODE_AGENT_STEPS[id] } : {}),
      ...(permissions ? { permissions } : {}),
      system: content,
    });
  }
  return loaded;
}

function normPosix(p) {
  return String(p || '').replace(/\\/g, '/');
}

function isWorkflowStateFileActive(statePath) {
  try {
    const data = JSON.parse(fs.readFileSync(statePath, 'utf8'));
    if (!data || typeof data !== 'object' || Array.isArray(data)) return true;
    const phase = String(data?.working_state?.active_phase || '').trim().toUpperCase();
    return !TERMINAL_WORKFLOW_PHASES.has(phase);
  } catch {
    return true;
  }
}

function isHeadOnWorkflowBranch(gitEntry) {
  try {
    const stat = fs.statSync(gitEntry);
    let gitDir = gitEntry;
    if (stat.isFile()) {
      const m = fs.readFileSync(gitEntry, 'utf8').match(/^gitdir:\s*(.+)$/m);
      if (!m) return false;
      gitDir = path.resolve(path.dirname(gitEntry), m[1].trim());
    }
    const head = fs.readFileSync(path.join(gitDir, 'HEAD'), 'utf8').trim();
    return head.startsWith('ref: refs/heads/workflow/');
  } catch {
    return false;
  }
}

/**
 * Zero-subprocess fast check to determine whether Pilot workflow state is active for cwd.
 */
function isPilotActiveFast(cwd) {
  const effectiveCwd = cwd && fs.existsSync(cwd) ? cwd : process.cwd();
  const normCwd = normPosix(path.resolve(effectiveCwd)).toLowerCase();
  if (normCwd.includes('/.worktrees/')) {
    return true;
  }
  let cur = path.resolve(effectiveCwd);
  while (true) {
    const statePath = path.join(cur, '.workflow_state.json');
    if (fs.existsSync(statePath) && isWorkflowStateFileActive(statePath)) {
      return true;
    }
    const gitEntry = path.join(cur, '.git');
    if (fs.existsSync(gitEntry)) {
      if (isHeadOnWorkflowBranch(gitEntry)) return true;
      if (fs.statSync(gitEntry).isDirectory()) break;
    }
    const parent = path.dirname(cur);
    if (parent === cur) break;
    cur = parent;
  }
  return false;
}

function resolvePythonBin() {
  if (cachedPythonBin) return cachedPythonBin;
  const candidates = process.platform === 'win32' ? ['python', 'python3'] : ['python3', 'python'];
  for (const bin of candidates) {
    try {
      execFileSync(bin, ['--version'], { stdio: 'ignore', timeout: 3000 });
      cachedPythonBin = bin;
      return bin;
    } catch {
      // Try next candidate
    }
  }
  return null;
}

function serializeOverrideCtx(overrideCtx) {
  if (!overrideCtx) return undefined;
  return {
    ...overrideCtx,
    ...(overrideCtx.protectedBranches instanceof Set
      ? { protectedBranches: [...overrideCtx.protectedBranches] }
      : {}),
  };
}

function invokeGuardTool(payload) {
  const pythonBin = resolvePythonBin();
  if (!pythonBin) {
    return {
      effect: 'deny',
      message: 'Pilot safety guard error (fail-closed): Python 3.10+ not found on PATH.',
    };
  }
  try {
    const stdout = execFileSync(pythonBin, [guardScriptPath, '--harness', 'opencode'], {
      input: JSON.stringify(payload),
      encoding: 'utf8',
      stdio: ['pipe', 'pipe', 'pipe'],
      timeout: 5000,
    }).trim();
    if (!stdout) return null;
    const parsed = JSON.parse(stdout);
    if (parsed && typeof parsed.effect === 'string') {
      return { effect: parsed.effect, message: String(parsed.message || '') };
    }
    return null;
  } catch (err) {
    return {
      effect: 'deny',
      message: `Pilot safety guard error (fail-closed): ${err?.message || String(err)}`,
    };
  }
}

export function evaluatePermissionGuard(event, overrideCtx) {
  if (!event || !event.action) return null;
  const action = String(event.action).toLowerCase();
  if (!['shell', 'bash', 'edit', 'write', 'patch'].includes(action)) return null;

  const resources = Array.isArray(event.resources) ? event.resources.map(String) : [];
  const cwd = event.metadata?.cwd || process.cwd();
  const agent = String(event.agent || '').toLowerCase();

  // Zero-subprocess fast path for normal non-Pilot sessions.
  if (!overrideCtx) {
    const isAuditorShell = (action === 'shell' || action === 'bash') && agent === 'auditor';
    const isResetIntegrationBranch =
      (action === 'shell' || action === 'bash') &&
      resources.some(
        (r) =>
          /setup-workspace\.(?:sh|ps1)/i.test(r) &&
          /(?:--reset-integration-branch|-ResetIntegrationBranch)\b/i.test(r)
      );
    const isIntegrationBranchDelivery =
      (action === 'shell' || action === 'bash') &&
      resources.some(
        (r) =>
          /\bgit(?:\.exe)?\b/i.test(r) &&
          /\b(?:merge|rebase|push)\b/i.test(r) &&
          /\bworkflow\//i.test(r)
      );
    const touchesWorktree =
      ['edit', 'write', 'patch'].includes(action) &&
      resources.some((r) => /(?:\.worktrees[/\\](?:feature|verify)-)/i.test(r));
    if (
      !isAuditorShell &&
      !isResetIntegrationBranch &&
      !isIntegrationBranchDelivery &&
      !touchesWorktree &&
      !isPilotActiveFast(cwd)
    ) {
      return null;
    }
  }

  return invokeGuardTool({
    cwd,
    agent,
    action,
    resources,
    ...(overrideCtx ? { override_ctx: serializeOverrideCtx(overrideCtx) } : {}),
  });
}

export async function setup(ctx) {
  if (!ctx) return;

  if (ctx.skill && typeof ctx.skill.transform === 'function') {
    const skills = loadPluginSkills();
    await ctx.skill.transform((editor) => {
      for (const skill of skills) {
        editor.add(skill);
      }
    });
  }

  if (ctx.agent && typeof ctx.agent.transform === 'function') {
    const agents = loadPluginAgents();
    await ctx.agent.transform((editor) => {
      for (const agent of agents) {
        editor.update(agent.id, (target) => {
          target.description = agent.description;
          target.mode = agent.mode;
          target.system = agent.system;
          if (agent.steps) target.steps = agent.steps;
          if (agent.permissions) target.permissions = agent.permissions;
        });
      }
    });
  }

  if (ctx.session && typeof ctx.session.hook === 'function') {
    await ctx.session.hook('context', (event) => {
      if (!event || !Array.isArray(event.system)) return;
      if (event.agent && WORKER_AGENT_IDS.has(String(event.agent))) return;
      const cwd = event.cwd || event.metadata?.cwd || process.cwd();
      if (!isPilotActiveFast(cwd)) return;
      event.system.push({ type: 'text', text: OPENCODE_CONTEXT_BLOCK });
    });
  }

  if (ctx.permission && typeof ctx.permission.hook === 'function') {
    await ctx.permission.hook('evaluate', async (event) => {
      const verdict = evaluatePermissionGuard(event);
      if (verdict) {
        event.effect = verdict.effect;
        event.message = verdict.message;
      }
    });
  }
}

export default {
  id: 'pilot',
  setup,
};
