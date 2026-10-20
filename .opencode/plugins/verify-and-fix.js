/**
 * Verify and Fix plugin for OpenCode
 *
 * Implements the native OpenCode plugin contract loaded by PluginSupervisor.
 * - setup(ctx): registers skills natively via ctx.skill.transform()
 * - Injects bootstrap workflow context via ctx.session.hook('context')
 * - Skips redundant injection into child task sessions
 */

import path from 'path';
import fs from 'fs';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const pluginRootDir = path.resolve(__dirname, '../..');
const skillsDir = path.resolve(pluginRootDir, 'skills');

const extractAndStripFrontmatter = (content) => {
  const match = content.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n?([\s\S]*)$/);
  if (!match) return { frontmatter: {}, content };

  const frontmatterStr = match[1];
  const body = match[2];
  const frontmatter = {};
  let lastKey = null;

  for (const rawLine of frontmatterStr.split('\n')) {
    const line = rawLine.replace(/\r$/, '');
    const colonIdx = line.indexOf(':');
    if (colonIdx > 0 && !/^\s/.test(line)) {
      const key = line.slice(0, colonIdx).trim();
      const value = line.slice(colonIdx + 1).trim();
      frontmatter[key] = /^(>[+-]?|\|[+-]?)$/.test(value) ? '' : value;
      lastKey = key;
    } else if (lastKey !== null && line.trim() !== '') {
      frontmatter[lastKey] = `${frontmatter[lastKey]} ${line.trim()}`.trim();
    }
  }

  for (const key of Object.keys(frontmatter)) {
    frontmatter[key] = frontmatter[key].replace(/^(["'])([\s\S]*)\1$/, '$2');
  }

  return { frontmatter, content: body };
};

export const OPENCODE_TOOL_MAPPING = `**Tool Mapping for OpenCode:**
When the verify-and-fix workflow requests actions, use OpenCode native tools:
- Dispatch worker subagent → \`subagent\` with \`agent: "<name>"\` (auditor, auditor-synthesizer, verifier, planner, implementer, reviewer)
- Read files → \`read\`
- Edit or patch files → \`patch\` or \`edit\`
- Run shell commands / tests → \`shell\`
- Search files → \`grep\`, \`glob\`
- Web fetch / search → \`webfetch\`, \`websearch\`
- Skills → OpenCode's native \`skill\` tool`;

let _bootstrapCache = null;

const getBootstrapContent = () => {
  if (_bootstrapCache) return _bootstrapCache;

  const skillPath = path.join(skillsDir, 'verify-and-fix', 'SKILL.md');
  if (!fs.existsSync(skillPath)) {
    _bootstrapCache = null;
    return null;
  }

  const fullContent = fs.readFileSync(skillPath, 'utf8');
  const { content } = extractAndStripFrontmatter(fullContent);

  _bootstrapCache = `<EXTREMELY_IMPORTANT>
You have the Verify and Fix workflow capability.

**WORKFLOW CONTRACT:**
The Automated Defect Verification & Resolution workflow is an autonomous, high-rigor engineering pipeline.
Triggering is governed strictly by the DEPTH and RIGOR of the requested verification (empirical reproduction proofs in .agent_harness/, root cause elimination, worktree isolation, adversarial review).

${content}

${OPENCODE_TOOL_MAPPING}
</EXTREMELY_IMPORTANT>`;

  return _bootstrapCache;
};

const _childSessionCache = new Map();
const isChildSession = async (fetchSession, sessionID) => {
  if (!sessionID) return false;
  if (_childSessionCache.has(sessionID)) return _childSessionCache.get(sessionID);

  let isChild = false;
  try {
    const result = await fetchSession(sessionID);
    if (!result || typeof result !== 'object') return false;
    const session = 'data' in result ? result.data : result;
    isChild = Boolean(session && session.parentID);
  } catch (err) {
    return false;
  }
  _childSessionCache.set(sessionID, isChild);
  return isChild;
};

async function setup(ctx) {
  if (!ctx || !ctx.skill || typeof ctx.skill.transform !== 'function' || !ctx.session || typeof ctx.session.hook !== 'function') {
    return;
  }

  // 1. Register skills natively via ctx.skill.transform
  try {
    const skills = [];
    if (fs.existsSync(skillsDir)) {
      for (const entry of fs.readdirSync(skillsDir, { withFileTypes: true })) {
        if (!entry.isDirectory() || entry.name.startsWith('.')) continue;
        const skillPath = path.join(skillsDir, entry.name, 'SKILL.md');
        if (!fs.existsSync(skillPath)) continue;
        const { frontmatter, content } = extractAndStripFrontmatter(fs.readFileSync(skillPath, 'utf8'));
        skills.push({
          id: entry.name,
          name: frontmatter.name || entry.name,
          ...(frontmatter.description ? { description: frontmatter.description } : {}),
          path: skillPath,
          content,
        });
      }
    }
    await ctx.skill.transform((draft) => {
      for (const skill of skills) {
        try {
          draft.add(skill);
        } catch (err) {
          console.error(`[verify-and-fix] skill "${skill.id}" rejected by host:`, err);
        }
      }
    });
  } catch (err) {
    console.error('[verify-and-fix] skill registration failed:', err);
  }

  // 2. Inject bootstrap context via ctx.session.hook('context')
  try {
    await ctx.session.hook('context', async (event) => {
      try {
        const bootstrap = getBootstrapContent();
        if (!bootstrap || !event.messages || !event.messages.length) return;
        const firstUser = event.messages.find(m => m.role === 'user');
        if (!firstUser || !firstUser.content) return;

        // Skip controller bootstrap when prompt belongs to a task subagent (child session)
        if (typeof ctx.session.get === 'function' && await isChildSession(
          (id) => ctx.session.get({ sessionID: id }),
          event.sessionID,
        )) return;

        if (typeof firstUser.content === 'string') {
          if (firstUser.content.includes('EXTREMELY_IMPORTANT')) return;
          firstUser.content = bootstrap + '\n\n' + firstUser.content;
        } else if (Array.isArray(firstUser.content)) {
          if (firstUser.content.some(p => p.type === 'text' && p.text && p.text.includes('EXTREMELY_IMPORTANT'))) return;
          firstUser.content.unshift({ type: 'text', text: bootstrap });
        }
      } catch (err) {
        console.error('[verify-and-fix] context hook failed:', err);
      }
    });
  } catch (err) {
    console.error('[verify-and-fix] session hook registration failed:', err);
  }
}

export default {
  id: 'verify-and-fix',
  setup,
};
