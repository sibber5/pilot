/**
 * Pilot plugin for OpenCode (V2 server plugin API).
 *
 * Registers:
 * - Skills from skills/<name>/SKILL.md via ctx.skill.transform()
 * - Specialist subagents loaded from agents/<name>.md via ctx.agent.transform() with OpenCode V2 permissions
 * - Root-session tool/path context via ctx.session.hook("context")
 * - Tier 3 & Gate 1 active-worktree guards via ctx.permission.hook("evaluate")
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

const WORKER_AGENT_IDS = new Set(['auditor', 'verifier', 'implementer', 'reviewer']);

const OPENCODE_AGENT_PERMISSIONS = {
  auditor: [
    { action: 'edit', resource: '*', effect: 'deny' },
    { action: 'write', resource: '*', effect: 'deny' },
    { action: 'patch', resource: '*', effect: 'deny' },
  ],
  reviewer: [
    { action: 'edit', resource: '*', effect: 'deny' },
    { action: 'write', resource: '*', effect: 'deny' },
    { action: 'patch', resource: '*', effect: 'deny' },
    { action: 'shell', resource: '*', effect: 'deny' },
    { action: 'bash', resource: '*', effect: 'deny' },
  ],
};

const TEST_FILE_PATTERNS = [
  /(^|\/)tests?\//i,
  /(^|\/)__tests__\//i,
  /(^|\/)test_[^/]+\.py$/i,
  /_test\.[^/]+$/i,
  /\.spec\.[^/]+$/i,
  /\.test\.[^/]+$/i,
  /Tests?\.[^/]+$/,
];

const BUILD_CONFIG_PATTERNS = [
  /(^|\/)pyproject\.toml$/i,
  /(^|\/)package\.json$/i,
  /(^|\/)package-lock\.json$/i,
  /(^|\/)pnpm-lock\.yaml$/i,
  /(^|\/)yarn\.lock$/i,
  /(^|\/)Cargo\.toml$/i,
  /(^|\/)Cargo\.lock$/i,
  /(^|\/)go\.mod$/i,
  /(^|\/)go\.sum$/i,
  /(^|\/)Makefile$/i,
  /(^|\/)CMakeLists\.txt$/i,
  /(^|\/)conftest\.py$/i,
  /(^|\/)tsconfig(\.[^/]+)?\.json$/i,
  /(^|\/)ruff\.toml$/i,
  /(^|\/)\.eslintrc(\.[^/]+)?$/i,
  /(^|\/)eslint\.config\.[^/]+$/i,
  /(^|\/)\.github\/workflows\//i,
  /(^|\/)Dockerfile(\.[^/]+)?$/i,
  /\.csproj$/i,
  /(^|\/)Directory\.Packages\.props$/i,
  /(^|\/)Directory\.Build\.(props|targets)$/i,
];

export const OPENCODE_CONTEXT_BLOCK = [
  '**Pilot OpenCode Tool Mapping:**',
  `- Plugin root: \`${pluginRootDir}\``,
  `- Skill script root (\`<PLUGIN_ROOT>\`): \`${skillRootDir}\``,
  '- Delegate specialist roles with `subagent` (`auditor`, `verifier`, `implementer`, `reviewer`).',
  '- Run `pilot_gate.py` via `shell`/`bash` for deterministic routing and Gates 1-3.',
  '- Active workflow state enforces Tier 3 and Gate 1 rules via `permission.hook("evaluate")`.',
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

    // Nested permissions list items:
    //   - action: edit
    //     resource: "*"
    //     effect: deny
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
      content: content.replace(/<PLUGIN_ROOT>/g, entryDir),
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
      ...(permissions ? { permissions } : {}),
      system: content,
    });
  }
  return loaded;
}

function normPosix(p) {
  return p.replace(/\\/g, '/');
}

function isTruthy(val) {
  return ['1', 'true', 'yes', 'on'].includes(String(val || '').trim().toLowerCase());
}

function isNonInteractive() {
  return isTruthy(process.env.CI) || isTruthy(process.env.PILOT_NON_INTERACTIVE);
}

function gitQuery(cwd, args) {
  try {
    return execFileSync('git', ['-C', cwd, ...args], {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'ignore'],
      timeout: 3000,
    }).trim();
  } catch {
    return '';
  }
}

function getPilotContext(cwd, overrideCtx) {
  if (overrideCtx) return overrideCtx;
  const effectiveCwd = cwd && fs.existsSync(cwd) ? cwd : process.cwd();
  const normCwd = normPosix(path.resolve(effectiveCwd)).toLowerCase();
  const inWorktree = normCwd.includes('/.worktrees/');
  const wtKind = normCwd.includes('/.worktrees/feature-')
    ? 'feature'
    : normCwd.includes('/.worktrees/verify-')
      ? 'verify'
      : '';
  const repoRoot = gitQuery(effectiveCwd, ['rev-parse', '--show-toplevel']) || effectiveCwd;
  const branch = gitQuery(effectiveCwd, ['branch', '--show-current']);

  let hasState = fs.existsSync(path.join(repoRoot, '.workflow_state.json'));
  const normRoot = normPosix(repoRoot);
  const wtIdx = normRoot.toLowerCase().indexOf('/.worktrees/');
  if (!hasState && wtIdx >= 0) {
    const primaryRoot = normRoot.slice(0, wtIdx);
    hasState = fs.existsSync(path.join(primaryRoot, '.workflow_state.json'));
  }

  return {
    active: hasState || branch.startsWith('workflow/') || wtKind === 'verify' || wtKind === 'feature',
    featureActive: branch.startsWith('workflow/feature/') || wtKind === 'feature',
    inWorktree,
    branch,
    repoRoot,
    cwd: effectiveCwd,
  };
}

function loadAllowedFiles(repoRoot) {
  const allowedPath = path.join(repoRoot, '.agent_harness', 'allowed_files.json');
  if (!fs.existsSync(allowedPath)) return null;
  try {
    const data = JSON.parse(fs.readFileSync(allowedPath, 'utf8'));
    const list = Array.isArray(data) ? data : Array.isArray(data?.allowed_files) ? data.allowed_files : [];
    return new Set(
      list
        .filter((x) => typeof x === 'string' && x.trim())
        .map((x) => path.posix.normalize(normPosix(x.trim())).replace(/^\.\//, ''))
    );
  } catch {
    return new Set();
  }
}

export function evaluatePermissionGuard(event, overrideCtx) {
  if (!event || !event.action) return null;
  const resources = Array.isArray(event.resources) ? event.resources.map(String) : [];
  const cwd = event.metadata?.cwd || process.cwd();
  const ctx = getPilotContext(cwd, overrideCtx);
  if (!ctx.active) return null;

  const action = String(event.action).toLowerCase();
  const tier3Effect = isNonInteractive() ? 'deny' : 'ask';

  if (action === 'shell' || action === 'bash') {
    for (const cmd of resources) {
      if (/\bgit\s+(?:-[^\n]*?\s+)*push\b/i.test(cmd)) {
        return {
          effect: tier3Effect,
          message: 'Tier 3 action blocked by Pilot: git push requires explicit human approval.',
        };
      }
      if (/\bgit\s+(?:-[^\n]*?\s+)*branch\s+-(?:D|d|f|M|m)\s+(?:refs\/heads\/)?(?:main|master)\b/.test(cmd)) {
        return {
          effect: tier3Effect,
          message: 'Tier 3 action blocked by Pilot: modifying/deleting main or master requires human approval.',
        };
      }
      if (
        (ctx.branch === 'main' || ctx.branch === 'master') &&
        /\bgit\s+(?:-[^\n]*?\s+)*(?:merge|rebase)\b(?!\s+--abort\b)/i.test(cmd)
      ) {
        return {
          effect: tier3Effect,
          message: `Tier 3 action blocked by Pilot: merging or rebasing on ${ctx.branch} requires human approval.`,
        };
      }
      if (!ctx.inWorktree && /\bgit\s+(?:-[^\n]*?\s+)*reset\s+--hard\b/i.test(cmd)) {
        return {
          effect: tier3Effect,
          message: 'Tier 3 action blocked by Pilot: git reset --hard outside .worktrees/ requires human approval.',
        };
      }
      if (
        !ctx.inWorktree &&
        /\brm\s+-(?:[a-zA-Z]*r[a-zA-Z]*f|[a-zA-Z]*f[a-zA-Z]*r)\b/.test(cmd) &&
        !normPosix(cmd).includes('.worktrees/')
      ) {
        return {
          effect: tier3Effect,
          message: 'Tier 3 action blocked by Pilot: rm -rf outside .worktrees/ requires human approval.',
        };
      }
    }
    return null;
  }

  if (ctx.featureActive && ['edit', 'write', 'patch'].includes(action)) {
    const allowed = loadAllowedFiles(ctx.repoRoot);
    const normRoot = path.resolve(ctx.repoRoot);
    for (const raw of resources) {
      const abs = path.isAbsolute(raw) ? path.resolve(raw) : path.resolve(ctx.cwd, raw);
      const rel = normPosix(path.relative(normRoot, abs));
      if (rel === '..' || rel.startsWith('../') || path.isAbsolute(rel)) {
        return {
          effect: 'deny',
          message: `Gate 1 boundary violation: '${raw}' escapes the active feature worktree.`,
        };
      }
      if (rel === '.agent_harness' || rel.startsWith('.agent_harness/')) continue;
      if (allowed !== null && !allowed.has(rel)) {
        return {
          effect: 'deny',
          message: `Gate 1 boundary violation: '${rel}' is not listed in .agent_harness/allowed_files.json.`,
        };
      }
      if (allowed === null) {
        if (TEST_FILE_PATTERNS.some((p) => p.test(rel))) {
          return {
            effect: 'deny',
            message: `Gate 1 test-integrity violation: editing existing test file '${rel}' is blocked.`,
          };
        }
        if (BUILD_CONFIG_PATTERNS.some((p) => p.test(rel))) {
          return {
            effect: 'deny',
            message: `Gate 1 build-config violation: editing '${rel}' requires explicit Tier 2 authorization.`,
          };
        }
      }
    }
  }

  return null;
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
          if (agent.permissions) target.permissions = agent.permissions;
        });
      }
    });
  }

  if (ctx.session && typeof ctx.session.hook === 'function') {
    await ctx.session.hook('context', (event) => {
      if (!event || !Array.isArray(event.system)) return;
      if (event.agent && WORKER_AGENT_IDS.has(String(event.agent))) return;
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
