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

// OpenCode V2 evaluates permission rules sequentially (last matching rule wins).
const OPENCODE_AGENT_PERMISSIONS = {
  auditor: [
    { action: 'edit', resource: '*', effect: 'deny' },
    { action: 'write', resource: '*', effect: 'deny' },
    { action: 'patch', resource: '*', effect: 'deny' },
    { action: 'shell', resource: '*', effect: 'deny' },
    { action: 'bash', resource: '*', effect: 'deny' },
    { action: 'shell', resource: 'git diff *', effect: 'allow' },
    { action: 'shell', resource: 'git status*', effect: 'allow' },
    { action: 'shell', resource: 'git log *', effect: 'allow' },
    { action: 'shell', resource: 'git show *', effect: 'allow' },
    { action: 'shell', resource: 'git grep *', effect: 'allow' },
    { action: 'shell', resource: 'rg *', effect: 'allow' },
    { action: 'bash', resource: 'git diff *', effect: 'allow' },
    { action: 'bash', resource: 'git status*', effect: 'allow' },
    { action: 'bash', resource: 'git log *', effect: 'allow' },
    { action: 'bash', resource: 'git show *', effect: 'allow' },
    { action: 'bash', resource: 'git grep *', effect: 'allow' },
    { action: 'bash', resource: 'rg *', effect: 'allow' },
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

const POLICY = JSON.parse(
  fs.readFileSync(path.join(pluginRootDir, 'scripts', 'policy.json'), 'utf8')
);

const TEST_FILE_PATTERNS = POLICY.test_file_patterns.map(
  (entry) => new RegExp(entry.pattern, entry.ignore_case ? 'i' : '')
);

const BUILD_CONFIG_PATTERNS = POLICY.build_config_patterns.map(
  (entry) => new RegExp(entry.pattern, entry.ignore_case ? 'i' : '')
);

const POWERSHELL_RM_ALIASES = new Set(POLICY.powershell_rm_aliases);
const DEFAULT_PROTECTED_BRANCHES = new Set(POLICY.default_protected_branches);
const TERMINAL_WORKFLOW_PHASES = new Set(POLICY.terminal_workflow_phases);
const DYNAMIC_PATH_CHARS_RE = /[$`*?\[]/;
const AUDITOR_UNSAFE_SHELL_RE = /[;&|><`\r\n]|\$\(|(?:^|\s)(?:--output(?:=|\s)|-o(?:\s|$)|--pre(?:=|\s)|--exec(?:=|\s))/i;
const STALE_STATE_HINT =
  ' If no Pilot workflow is active, run clean-workspace --finalize or set working_state.active_phase to COMPLETED in .workflow_state.json.';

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
      content: `${content.replace(/<PLUGIN_ROOT>/g, entryDir).trimEnd()}\n\n${buildSkillOpenCodeContext(entryDir, rootDir)}\n`,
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

/**
 * Resolve symlinks on targetPath by walking up to the nearest existing ancestor.
 */
function canonicalizePath(targetPath) {
  let current = path.resolve(targetPath);
  const trailing = [];
  while (true) {
    if (fs.existsSync(current)) {
      try {
        const real = fs.realpathSync(current);
        return trailing.length > 0 ? path.join(real, ...trailing.reverse()) : real;
      } catch {
        break;
      }
    }
    const parent = path.dirname(current);
    if (parent === current) break;
    trailing.push(path.basename(current));
    current = parent;
  }
  return path.resolve(targetPath);
}

function isStrictlyInside(candidate, container) {
  const cand = canonicalizePath(candidate);
  const base = canonicalizePath(container);
  const rel = path.relative(base, cand);
  return Boolean(rel) && rel !== '..' && !rel.startsWith(`..${path.sep}`) && !path.isAbsolute(rel);
}

function extractUnitId(branch, cwd, repoRoot) {
  if (branch.startsWith('workflow/feature/')) {
    const raw = branch.slice('workflow/feature/'.length).trim();
    if (raw && !raw.includes('..') && !raw.includes('/') && !raw.includes('\\')) {
      return raw;
    }
  }
  for (const probe of [cwd, repoRoot]) {
    if (!probe) continue;
    const m = normPosix(probe).match(/\/\.worktrees\/feature-([^/]+)/i);
    if (m && m[1] && !m[1].includes('..')) {
      return m[1].trim();
    }
  }
  return '';
}

function findRepoRootFallback(cwd) {
  let cur = path.resolve(cwd);
  while (true) {
    if (
      fs.existsSync(path.join(cur, '.workflow_state.json')) ||
      fs.existsSync(path.join(cur, '.git'))
    ) {
      return cur;
    }
    const parent = path.dirname(cur);
    if (parent === cur) break;
    cur = parent;
  }
  return null;
}

function readWorkflowState(root) {
  const statePath = path.join(root, '.workflow_state.json');
  if (!fs.existsSync(statePath)) return { exists: false, state: null };
  try {
    const data = JSON.parse(fs.readFileSync(statePath, 'utf8'));
    return {
      exists: true,
      state: data && typeof data === 'object' && !Array.isArray(data) ? data : null,
    };
  } catch {
    return { exists: true, state: null };
  }
}

function isStateActive(state) {
  if (!state) return true;
  const phase = String(state?.working_state?.active_phase || '').trim().toUpperCase();
  return !TERMINAL_WORKFLOW_PHASES.has(phase);
}

function getPilotContext(cwd, overrideCtx) {
  if (overrideCtx) {
    return {
      ...overrideCtx,
      primaryRoot: overrideCtx.primaryRoot || overrideCtx.repoRoot,
      protectedBranches:
        overrideCtx.protectedBranches instanceof Set
          ? overrideCtx.protectedBranches
          : new Set(overrideCtx.protectedBranches || DEFAULT_PROTECTED_BRANCHES),
      unitId: overrideCtx.unitId || extractUnitId(overrideCtx.branch || '', overrideCtx.cwd || '', overrideCtx.repoRoot || ''),
    };
  }
  const effectiveCwd = cwd && fs.existsSync(cwd) ? cwd : process.cwd();
  const normCwd = normPosix(path.resolve(effectiveCwd)).toLowerCase();
  const inWorktree = normCwd.includes('/.worktrees/');
  const wtKind = normCwd.includes('/.worktrees/feature-')
    ? 'feature'
    : normCwd.includes('/.worktrees/verify-')
      ? 'verify'
      : '';
  const repoRoot =
    gitQuery(effectiveCwd, ['rev-parse', '--show-toplevel']) ||
    findRepoRootFallback(effectiveCwd) ||
    effectiveCwd;
  const branch = gitQuery(effectiveCwd, ['branch', '--show-current']);

  let primaryRoot = repoRoot;
  let hasActiveState = false;
  let activePhase = '';
  const protectedBranches = new Set(DEFAULT_PROTECTED_BRANCHES);

  const localState = readWorkflowState(repoRoot);
  if (localState.exists) {
    if (isStateActive(localState.state)) {
      hasActiveState = true;
      activePhase = String(localState.state?.working_state?.active_phase || '').trim().toUpperCase();
    }
    const db = localState.state?.default_branch;
    if (typeof db === 'string' && db.trim() && !db.trim().startsWith('workflow/')) {
      protectedBranches.add(db.trim());
    }
  }

  const normRoot = normPosix(repoRoot);
  const wtIdx = normRoot.toLowerCase().indexOf('/.worktrees/');
  if (wtIdx >= 0) {
    primaryRoot = normRoot.slice(0, wtIdx);
    const primaryState = readWorkflowState(primaryRoot);
    if (primaryState.exists) {
      if (isStateActive(primaryState.state)) {
        hasActiveState = true;
        const pPhase = String(primaryState.state?.working_state?.active_phase || '').trim().toUpperCase();
        if (pPhase) activePhase = pPhase;
      }
      const db = primaryState.state?.default_branch;
      if (typeof db === 'string' && db.trim() && !db.trim().startsWith('workflow/')) {
        protectedBranches.add(db.trim());
      }
    }
  }

  const featureActive = branch.startsWith('workflow/feature/') || wtKind === 'feature';
  const unitId = featureActive ? extractUnitId(branch, effectiveCwd, repoRoot) : '';

  return {
    active: hasActiveState || branch.startsWith('workflow/') || wtKind === 'verify' || wtKind === 'feature',
    featureActive,
    activePhase,
    inWorktree,
    wtKind,
    branch,
    repoRoot,
    primaryRoot,
    unitId,
    protectedBranches,
    cwd: effectiveCwd,
  };
}

function loadAllowedFiles(ctx) {
  const candidates = [];
  if (ctx.primaryRoot && ctx.unitId) {
    candidates.push(path.join(ctx.primaryRoot, '.agent_harness', 'units', ctx.unitId, 'allowed_files.json'));
  }
  if (ctx.repoRoot) {
    candidates.push(path.join(ctx.repoRoot, '.agent_harness', 'allowed_files.json'));
  }
  const allowedPath = candidates.find((p) => fs.existsSync(p));
  if (!allowedPath) return { allowed: null, allowBuildFiles: false };
  try {
    const data = JSON.parse(fs.readFileSync(allowedPath, 'utf8'));
    const isObj = data && typeof data === 'object' && !Array.isArray(data);
    const list = Array.isArray(data) ? data : (isObj && Array.isArray(data.allowed_files) ? data.allowed_files : []);
    const allowBuildFiles = Boolean(isObj && data.allow_build_files === true);
    const allowed = new Set(
      list
        .filter((x) => typeof x === 'string' && x.trim())
        .map((x) => path.posix.normalize(normPosix(x.trim())).replace(/^(?:\.\/)+/, ''))
    );
    return { allowed, allowBuildFiles };
  } catch {
    return { allowed: new Set(), allowBuildFiles: false };
  }
}

function splitShellSegments(cmd) {
  const segments = [];
  let buf = '';
  let quote = null;
  for (let i = 0; i < cmd.length; i++) {
    const ch = cmd[i];
    if (quote !== null) {
      buf += ch;
      if (ch === quote) {
        quote = null;
      } else if (quote === '"' && ch === '\\' && i + 1 < cmd.length) {
        i++;
        buf += cmd[i];
      }
      continue;
    }
    if (ch === "'" || ch === '"') {
      quote = ch;
      buf += ch;
      continue;
    }
    if (ch === '#' && (!buf || /\s/.test(buf[buf.length - 1]))) {
      while (i < cmd.length && cmd[i] !== '\n') i++;
      continue;
    }
    if (ch === '\n' || ch === '\r' || ch === ';') {
      if (buf.trim()) segments.push(buf.trim());
      buf = '';
      continue;
    }
    if (ch === '&' && cmd[i + 1] === '&') {
      if (buf.trim()) segments.push(buf.trim());
      buf = '';
      i++;
      continue;
    }
    if (ch === '|') {
      if (buf.trim()) segments.push(buf.trim());
      buf = '';
      if (cmd[i + 1] === '|') i++;
      continue;
    }
    buf += ch;
  }
  if (buf.trim()) segments.push(buf.trim());
  return segments;
}

function tokenizeCommand(seg, { preserveBackslash = false } = {}) {
  const tokens = [];
  let buf = '';
  let quote = null;
  let inTok = false;
  for (let i = 0; i < seg.length; i++) {
    const ch = seg[i];
    if (quote !== null) {
      if (ch === quote) {
        quote = null;
      } else if (!preserveBackslash && quote === '"' && ch === '\\' && i + 1 < seg.length) {
        i++;
        buf += seg[i];
      } else {
        buf += ch;
      }
      inTok = true;
      continue;
    }
    if (ch === "'" || ch === '"') {
      quote = ch;
      inTok = true;
      continue;
    }
    if (!preserveBackslash && ch === '\\' && i + 1 < seg.length) {
      i++;
      buf += seg[i];
      inTok = true;
      continue;
    }
    if (/\s/.test(ch)) {
      if (inTok) {
        tokens.push(buf);
        buf = '';
        inTok = false;
      }
      continue;
    }
    buf += ch;
    inTok = true;
  }
  if (quote !== null) return null;
  if (inTok) tokens.push(buf);
  return tokens;
}

function allTargetsInsideWorktrees(targets, ctx) {
  if (!ctx.primaryRoot || targets.length === 0) return false;
  const wtRoot = path.join(ctx.primaryRoot, '.worktrees');
  for (const raw of targets) {
    const cleaned = raw.trim();
    if (!cleaned || DYNAMIC_PATH_CHARS_RE.test(cleaned)) return false;
    const abs = path.isAbsolute(cleaned) || /^[A-Za-z]:[/\\]/.test(cleaned)
      ? cleaned
      : path.resolve(ctx.cwd, cleaned);
    if (!isStrictlyInside(abs, wtRoot)) return false;
  }
  return true;
}

function extractGitDirAndSubcmd(tokens) {
  if (!tokens || tokens.length === 0) return { gitDir: null, subcmd: null, args: [] };
  const cmdBase = path.posix.basename(normPosix(tokens[0])).toLowerCase();
  if (cmdBase !== 'git' && cmdBase !== 'git.exe') return { gitDir: null, subcmd: null, args: [] };
  let gitDir = null;
  let i = 1;
  while (i < tokens.length) {
    const tok = tokens[i];
    if (tok === '-C' && i + 1 < tokens.length) {
      gitDir = tokens[i + 1];
      i += 2;
    } else if (tok.startsWith('-C') && tok.length > 2) {
      gitDir = tok.slice(2);
      i++;
    } else if (['-c', '--git-dir', '--work-tree', '--namespace'].includes(tok) && i + 1 < tokens.length) {
      i += 2;
    } else if (tok.startsWith('-')) {
      i++;
    } else {
      return { gitDir, subcmd: tok.toLowerCase(), args: tokens.slice(i + 1) };
    }
  }
  return { gitDir, subcmd: null, args: [] };
}

function checkRmSegment(seg, ctx) {
  const tokens = tokenizeCommand(seg);
  if (tokens === null) {
    if (/\brm\b/.test(seg)) {
      return 'Tier 3 action blocked by Pilot: unparseable deletion command requires explicit human approval.';
    }
    return null;
  }
  let idx = 0;
  while (idx < tokens.length && /^[A-Za-z_][A-Za-z0-9_]*=/.test(tokens[idx])) idx++;
  if (idx >= tokens.length) return null;
  if (path.posix.basename(normPosix(tokens[idx])).toLowerCase() !== 'rm') return null;

  let afterDD = false;
  const targets = [];
  for (const tok of tokens.slice(idx + 1)) {
    if (!afterDD && tok === '--') {
      afterDD = true;
      continue;
    }
    if (!afterDD && tok.startsWith('-') && tok.length > 1) {
      continue;
    }
    targets.push(tok);
  }
  if (targets.length > 0 && !allTargetsInsideWorktrees(targets, ctx)) {
    return 'Tier 3 action blocked by Pilot: deleting files (rm) outside .worktrees/ requires explicit human approval.';
  }
  return null;
}

function checkPowerShellRmSegment(seg, ctx) {
  if (!/\b(?:Remove-Item|ri|del|erase|rd|rmdir)\b/i.test(seg)) return null;
  const tokens = tokenizeCommand(seg, { preserveBackslash: true });
  if (tokens === null) {
    return 'Tier 3 action blocked by Pilot: unparseable PowerShell removal command requires explicit human approval.';
  }
  if (tokens.length === 0 || !POWERSHELL_RM_ALIASES.has(tokens[0].toLowerCase())) return null;

  const targets = [];
  for (let i = 1; i < tokens.length; i++) {
    const tok = tokens[i];
    const low = tok.toLowerCase();
    if (low.startsWith('-')) {
      if ((low === '-path' || low === '-literalpath') && i + 1 < tokens.length) {
        targets.push(...tokens[++i].split(',').map((s) => s.trim()).filter(Boolean));
      } else if (low.startsWith('-path:') || low.startsWith('-literalpath:')) {
        const val = tok.slice(tok.indexOf(':') + 1);
        targets.push(...val.split(',').map((s) => s.trim()).filter(Boolean));
      }
      continue;
    }
    targets.push(...tok.split(',').map((s) => s.trim()).filter(Boolean));
  }
  if (targets.length > 0 && !allTargetsInsideWorktrees(targets, ctx)) {
    return 'Tier 3 action blocked by Pilot: PowerShell deletion outside .worktrees/ requires explicit human approval.';
  }
  return null;
}

function checkGitSegment(seg, ctx) {
  const tokens = tokenizeCommand(seg, { preserveBackslash: true });
  if (!tokens) return { reason: null, didSwitch: false };
  let idx = 0;
  while (idx < tokens.length && /^[A-Za-z_][A-Za-z0-9_]*=/.test(tokens[idx])) idx++;
  const { gitDir, subcmd, args } = extractGitDirAndSubcmd(tokens.slice(idx));
  if (!subcmd) return { reason: null, didSwitch: false };

  const protectedBranches = ctx.protectedBranches instanceof Set
    ? ctx.protectedBranches
    : new Set(ctx.protectedBranches || DEFAULT_PROTECTED_BRANCHES);
  const protectedRefs = new Set([...protectedBranches].map((b) => `refs/heads/${b}`));
  const isProtected = (name) => protectedBranches.has(name) || protectedRefs.has(name);

  if (subcmd === 'push') {
    return {
      reason: 'Tier 3 action blocked by Pilot: git push requires explicit human approval.',
      didSwitch: false,
    };
  }
  if (subcmd === 'branch') {
    const hasMut = args.some((a) => ['-D', '-d', '-f', '-M', '-m', '--delete', '--force', '--move'].includes(a) || /^-[dDfMm]+$/.test(a));
    const targetsDefault = args.some((a) => isProtected(a));
    if (hasMut && targetsDefault) {
      return {
        reason: 'Tier 3 action blocked by Pilot: modifying/deleting a protected branch requires human approval.',
        didSwitch: false,
      };
    }
  }
  if (subcmd === 'checkout') {
    if (args.includes('--')) {
      const wtRoot = ctx.primaryRoot ? path.join(ctx.primaryRoot, '.worktrees') : null;
      const rawTarget = gitDir ?? ctx.cwd;
      const effDir = DYNAMIC_PATH_CHARS_RE.test(rawTarget)
        ? null
        : (path.isAbsolute(rawTarget) || /^[A-Za-z]:[/\\]/.test(rawTarget)
            ? rawTarget
            : path.resolve(ctx.cwd, rawTarget));
      if (!effDir || !wtRoot || !isStrictlyInside(effDir, wtRoot)) {
        return {
          reason: 'Tier 3 action blocked by Pilot: git checkout -- discards uncommitted changes outside .worktrees/ and requires human approval.',
          didSwitch: false,
        };
      }
    }
    const targetsDefault = args.some((a) => protectedBranches.has(a));
    if (args.some((a) => a === '-B' || a === '--force') && targetsDefault) {
      return {
        reason: 'Tier 3 action blocked by Pilot: force-resetting a protected branch requires human approval.',
        didSwitch: false,
      };
    }
    return { reason: null, didSwitch: targetsDefault };
  }
  if (subcmd === 'restore') {
    const hasStaged = args.some((a) => a === '--staged' || (a.startsWith('-') && !a.startsWith('--') && a.slice(1).includes('S')));
    const hasWorktree = args.some((a) => a === '--worktree' || (a.startsWith('-') && !a.startsWith('--') && a.slice(1).includes('W')));
    if (!(hasStaged && !hasWorktree)) {
      const wtRoot = ctx.primaryRoot ? path.join(ctx.primaryRoot, '.worktrees') : null;
      const rawTarget = gitDir ?? ctx.cwd;
      const effDir = DYNAMIC_PATH_CHARS_RE.test(rawTarget)
        ? null
        : (path.isAbsolute(rawTarget) || /^[A-Za-z]:[/\\]/.test(rawTarget)
            ? rawTarget
            : path.resolve(ctx.cwd, rawTarget));
      if (!effDir || !wtRoot || !isStrictlyInside(effDir, wtRoot)) {
        return {
          reason: 'Tier 3 action blocked by Pilot: git restore discards working-tree changes outside .worktrees/ and requires human approval.',
          didSwitch: false,
        };
      }
    }
  }
  if (subcmd === 'switch') {
    const targetsDefault = args.some((a) => protectedBranches.has(a));
    if (args.some((a) => a === '-C' || a === '--force-create') && targetsDefault) {
      return {
        reason: 'Tier 3 action blocked by Pilot: force-resetting a protected branch requires human approval.',
        didSwitch: false,
      };
    }
    return { reason: null, didSwitch: targetsDefault };
  }
  if (subcmd === 'update-ref') {
    if (args.some((a) => protectedRefs.has(a))) {
      return {
        reason: 'Tier 3 action blocked by Pilot: updating a protected branch ref requires human approval.',
        didSwitch: false,
      };
    }
  }
  if (subcmd === 'merge' || subcmd === 'rebase') {
    if (args.includes('--abort')) return { reason: null, didSwitch: false };
    let effectiveBranch = ctx.branch;
    if (gitDir) {
      if (DYNAMIC_PATH_CHARS_RE.test(gitDir)) {
        return {
          reason: `Tier 3 action blocked by Pilot: unresolvable git -C target for ${subcmd} requires human approval.`,
          didSwitch: false,
        };
      }
      const eff = path.isAbsolute(gitDir) || /^[A-Za-z]:[/\\]/.test(gitDir)
        ? gitDir
        : path.resolve(ctx.cwd, gitDir);
      const queried = gitQuery(eff, ['branch', '--show-current']);
      if (!queried) {
        return {
          reason: `Tier 3 action blocked by Pilot: unable to verify branch for git -C ${gitDir} ${subcmd}; requires human approval.`,
          didSwitch: false,
        };
      }
      effectiveBranch = queried;
    }
    if (protectedBranches.has(effectiveBranch)) {
      return {
        reason: `Tier 3 action blocked by Pilot: merging or rebasing on ${effectiveBranch} requires human approval.`,
        didSwitch: false,
      };
    }
  }
  if (subcmd === 'reset' && args.includes('--hard')) {
    const wtRoot = ctx.primaryRoot ? path.join(ctx.primaryRoot, '.worktrees') : null;
    const rawTarget = gitDir ?? ctx.cwd;
    const effDir = DYNAMIC_PATH_CHARS_RE.test(rawTarget)
      ? null
      : (path.isAbsolute(rawTarget) || /^[A-Za-z]:[/\\]/.test(rawTarget)
          ? rawTarget
          : path.resolve(ctx.cwd, rawTarget));
    if (!effDir || !wtRoot || !isStrictlyInside(effDir, wtRoot)) {
      return {
        reason: 'Tier 3 action blocked by Pilot: git reset --hard outside .worktrees/ requires human approval.',
        didSwitch: false,
      };
    }
  }
  if (subcmd === 'clean') {
    const hasForce = args.some(
      (a) => a === '--force' || (a.startsWith('-') && !a.startsWith('--') && a.slice(1).includes('f'))
    );
    if (hasForce) {
      const wtRoot = ctx.primaryRoot ? path.join(ctx.primaryRoot, '.worktrees') : null;
      const rawTarget = gitDir ?? ctx.cwd;
      const effDir = DYNAMIC_PATH_CHARS_RE.test(rawTarget)
        ? null
        : (path.isAbsolute(rawTarget) || /^[A-Za-z]:[/\\]/.test(rawTarget)
            ? rawTarget
            : path.resolve(ctx.cwd, rawTarget));
      if (!effDir || !wtRoot || !isStrictlyInside(effDir, wtRoot)) {
        return {
          reason: 'Tier 3 action blocked by Pilot: git clean -f outside .worktrees/ requires human approval.',
          didSwitch: false,
        };
      }
    }
  }
  return { reason: null, didSwitch: false };
}

function getTier3Reason(cmd, ctx) {
  const segments = splitShellSegments(String(cmd || '').trim());
  let switchedToDefault = false;
  for (const seg of segments) {
    if (/clean-workspace\.(?:sh|ps1)/i.test(seg) && /(?:--reset-root|-ResetRoot)\b/i.test(seg)) {
      return 'Tier 3 action blocked by Pilot: clean-workspace --reset-root / -ResetRoot requires explicit human approval.';
    }
    const { reason: gitReason, didSwitch } = checkGitSegment(seg, ctx);
    if (gitReason) return gitReason;
    if (switchedToDefault) {
      const tokens = tokenizeCommand(seg, { preserveBackslash: true });
      const { subcmd, args } = extractGitDirAndSubcmd(tokens);
      if ((subcmd === 'merge' || subcmd === 'rebase') && !args.includes('--abort')) {
        return 'Tier 3 action blocked by Pilot: merging or rebasing into main or master requires human approval.';
      }
    }
    if (didSwitch) switchedToDefault = true;

    const rmReason = checkRmSegment(seg, ctx);
    if (rmReason) return rmReason;

    const psReason = checkPowerShellRmSegment(seg, ctx);
    if (psReason) return psReason;
  }
  return null;
}

function checkSingleGate1(raw, ctx) {
  const { allowed, allowBuildFiles } = loadAllowedFiles(ctx);
  const normRoot = canonicalizePath(ctx.repoRoot);
  const absCandidate = path.isAbsolute(raw) ? raw : path.resolve(ctx.cwd, raw);
  const abs = canonicalizePath(absCandidate);
  const rel = normPosix(path.relative(normRoot, abs));
  if (rel === '..' || rel.startsWith('../') || path.isAbsolute(rel)) {
    return {
      effect: 'deny',
      message: `Gate 1 boundary violation: '${raw}' escapes the active feature worktree.`,
    };
  }
  if (rel === '.agent_harness' || rel.startsWith('.agent_harness/')) {
    return {
      effect: 'deny',
      message: `Gate 1 harness-integrity violation: editing '${rel}' inside a workflow/feature/* worktree is blocked.`,
    };
  }
  if (TEST_FILE_PATTERNS.some((p) => p.test(rel))) {
    return {
      effect: 'deny',
      message: `Gate 1 test-integrity violation: editing existing test file '${rel}' is blocked.`,
    };
  }
  if (allowed !== null && !allowed.has(rel)) {
    return {
      effect: 'deny',
      message: `Gate 1 boundary violation: '${rel}' is not listed in the unit's allowed_files.json.`,
    };
  }
  if (BUILD_CONFIG_PATTERNS.some((p) => p.test(rel))) {
    if (!(allowed !== null && allowed.has(rel) && allowBuildFiles)) {
      return {
        effect: 'deny',
        message: `Gate 1 build-config violation: editing '${rel}' requires explicit Tier 2 authorization ('allow_build_files': true).`,
      };
    }
  }
  return null;
}

function isVerifyHarnessPath(raw, ctx) {
  if (!ctx.primaryRoot) return false;
  const wtRoot = canonicalizePath(path.join(ctx.primaryRoot, '.worktrees'));
  const absCandidate = path.isAbsolute(raw) ? raw : path.resolve(ctx.cwd, raw);
  const abs = canonicalizePath(absCandidate);
  const relWt = normPosix(path.relative(wtRoot, abs));
  if (!relWt || relWt === '..' || relWt.startsWith('../') || path.isAbsolute(relWt)) {
    return false;
  }
  return /^verify-[^/]+\/\.agent_harness\/.+$/i.test(relWt);
}

function primaryPhaseGuardReason(raw, ctx) {
  if (!ctx.active || ctx.featureActive || ctx.wtKind === 'verify') return null;
  const phase = String(ctx.activePhase || '');
  if (!phase.startsWith('STAGE_1') && !phase.startsWith('STAGE_4')) return null;
  if (!ctx.primaryRoot) return null;
  const primary = canonicalizePath(ctx.primaryRoot);
  const absCandidate = path.isAbsolute(raw) ? raw : path.resolve(ctx.cwd, raw);
  const abs = canonicalizePath(absCandidate);
  const rel = normPosix(path.relative(primary, abs));
  if (!rel || rel === '..' || rel.startsWith('../') || path.isAbsolute(rel)) return null;
  if (rel === '.agent_harness' || rel.startsWith('.agent_harness/') || rel === '.workflow_state.json') {
    return null;
  }
  return {
    effect: 'deny',
    message: `Gate 1 boundary violation: editing primary-checkout path '${rel}' is blocked during ${phase}. Implementers must target assigned files inside .worktrees/feature-<unit_id>/.${STALE_STATE_HINT}`,
  };
}

function targetFeatureContext(raw, ctx) {
  if (!ctx.primaryRoot) return null;
  const wtRoot = canonicalizePath(path.join(ctx.primaryRoot, '.worktrees'));
  const absCandidate = path.isAbsolute(raw) ? raw : path.resolve(ctx.cwd, raw);
  const abs = canonicalizePath(absCandidate);
  const relWt = normPosix(path.relative(wtRoot, abs));
  if (!relWt || relWt === '..' || relWt.startsWith('../') || path.isAbsolute(relWt)) {
    return null;
  }
  const m = relWt.match(/^feature-([^/]+)\//i);
  if (!m) return null;
  const wtDirName = relWt.split('/')[0];
  const unitId = m[1].trim();
  if (!unitId || unitId.includes('..')) return null;
  return {
    primaryRoot: ctx.primaryRoot,
    repoRoot: path.join(wtRoot, wtDirName),
    unitId,
    featureActive: true,
    cwd: ctx.cwd,
  };
}

export function evaluatePermissionGuard(event, overrideCtx) {
  if (!event || !event.action) return null;
  const resources = Array.isArray(event.resources) ? event.resources.map(String) : [];
  const cwd = event.metadata?.cwd || process.cwd();
  const ctx = getPilotContext(cwd, overrideCtx);
  const action = String(event.action).toLowerCase();
  const agent = String(event.agent || '').toLowerCase();

  if ((action === 'shell' || action === 'bash') && agent === 'auditor') {
    for (const cmd of resources) {
      if (AUDITOR_UNSAFE_SHELL_RE.test(String(cmd || ''))) {
        return {
          effect: 'deny',
          message: 'Auditor read-only boundary violation: shell chaining, redirection, or write/exec flags are denied.',
        };
      }
    }
  }

  if (!ctx.active) {
    if (['edit', 'write', 'patch'].includes(action)) {
      for (const raw of resources) {
        const targetCtx = targetFeatureContext(raw, ctx);
        if (targetCtx) {
          const verdict = checkSingleGate1(raw, targetCtx);
          if (verdict) return verdict;
        }
      }
    }
    return null;
  }

  const tier3Effect = isNonInteractive() ? 'deny' : 'ask';

  if (action === 'shell' || action === 'bash') {
    for (const cmd of resources) {
      const message = getTier3Reason(cmd, ctx);
      if (message) {
        return { effect: tier3Effect, message: `${message}${STALE_STATE_HINT}` };
      }
    }
    return null;
  }

  if (['edit', 'write', 'patch'].includes(action)) {
    for (const raw of resources) {
      if (agent === 'implementer') {
        const targetCtx = ctx.featureActive ? ctx : targetFeatureContext(raw, ctx);
        if (!targetCtx) {
          return {
            effect: 'deny',
            message: `Gate 1 boundary violation: implementer may only edit assigned files inside .worktrees/feature-<unit_id>/.${STALE_STATE_HINT}`,
          };
        }
        const verdict = checkSingleGate1(raw, targetCtx);
        if (verdict) return verdict;
        continue;
      }
      if (agent === 'verifier') {
        if (!isVerifyHarnessPath(raw, ctx)) {
          return {
            effect: 'deny',
            message: `Gate 1 verifier boundary violation: verifier may only write reproduction scripts under .worktrees/verify-<finding_id>/.agent_harness/.${STALE_STATE_HINT}`,
          };
        }
        continue;
      }
      const targetCtx = ctx.featureActive ? ctx : targetFeatureContext(raw, ctx);
      if (targetCtx) {
        const verdict = checkSingleGate1(raw, targetCtx);
        if (verdict) return verdict;
      } else {
        const primaryVerdict = primaryPhaseGuardReason(raw, ctx);
        if (primaryVerdict) return primaryVerdict;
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
      if (!getPilotContext(cwd).active) return;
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
