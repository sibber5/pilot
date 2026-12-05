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
const skillPluginRoot = path.resolve(skillsDir, 'verify-and-fix');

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
- **Plugin Root Directory (\`pluginRootDir\`):** \`${pluginRootDir}\`
- **Skill Script Root (\`<PLUGIN_ROOT>\`):** \`${skillPluginRoot}\`
When the verify-and-fix workflow requests actions, use OpenCode native tools:
- Dispatch orchestrator or worker subagent → \`subagent\` with \`agent: "<name>"\` (orchestrator, sub-orchestrator, auditor, auditor-synthesizer, verifier, planner, implementer, reviewer)
- Read files → \`read\`
- Edit or patch files → \`patch\` or \`edit\`
- Run shell commands / tests → \`shell\`
- Search files → \`grep\`, \`glob\`
- Web fetch / search → \`webfetch\`, \`websearch\`
- Skills → OpenCode's native \`skill\` tool`;

const injectPluginRootContent = (rawContent, entrySkillRoot) => {
  const replaced = rawContent.replace(/<PLUGIN_ROOT>/g, entrySkillRoot);
  return `<!-- pluginRootDir: ${pluginRootDir} | PLUGIN_ROOT: ${entrySkillRoot} -->\n${replaced}`;
};

async function setup(ctx) {
  if (!ctx) {
    return;
  }

  // 1. Register skills natively via ctx.skill.transform (or ctx.skill.register fallback)
  if (
    ctx.skill &&
    (typeof ctx.skill.transform === 'function' || typeof ctx.skill.register === 'function')
  ) {
    try {
      const skills = [];
      if (fs.existsSync(skillsDir)) {
        for (const entry of fs.readdirSync(skillsDir, { withFileTypes: true })) {
          if (!entry.isDirectory() || entry.name.startsWith('.')) continue;
          const entrySkillRoot = path.join(skillsDir, entry.name);
          const skillPath = path.join(entrySkillRoot, 'SKILL.md');
          if (!fs.existsSync(skillPath)) continue;
          const { frontmatter, content } = extractAndStripFrontmatter(
            fs.readFileSync(skillPath, 'utf8')
          );
          skills.push({
            id: entry.name,
            name: frontmatter.name || entry.name,
            ...(frontmatter.description ? { description: frontmatter.description } : {}),
            path: skillPath,
            pluginRootDir,
            content: injectPluginRootContent(content, entrySkillRoot),
          });
        }
      }

      if (typeof ctx.skill.transform === 'function') {
        await ctx.skill.transform((draft) => {
          for (const skill of skills) {
            try {
              draft.add(skill);
            } catch (err) {
              console.error(`[verify-and-fix] skill "${skill.id}" rejected by host:`, err);
            }
          }
        });
      } else if (typeof ctx.skill.register === 'function') {
        for (const skill of skills) {
          await ctx.skill.register(skill);
        }
      }
    } catch (err) {
      console.error('[verify-and-fix] skill registration failed:', err);
    }
  }

  // 2. Inject bootstrap tool mapping context for root sessions (isolated from skill registration)
  try {
    if (ctx.session && typeof ctx.session.hook === 'function') {
      ctx.session.hook('context', async (session) => {
        if (session && session.parentSessionId) return null;
        return OPENCODE_TOOL_MAPPING;
      });
    }
  } catch (err) {
    console.error('[verify-and-fix] session context hook registration failed:', err);
  }
}

export default {
  id: 'verify-and-fix',
  setup,
};
