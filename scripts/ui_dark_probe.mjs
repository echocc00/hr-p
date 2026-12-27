#!/usr/bin/env node
/**
 * 暗色模式实测探针：确认浏览器切到 prefers-color-scheme: dark 时，
 * 工作台暗色 semantic token 真正生效，且 Unfold 管理后台挂上 html.dark。
 *
 * design-audit 默认只按 light 跑；本脚本与临时注入 colorScheme:'dark' 的
 * design-audit 副本配合，把「暗色确实生效」这件事从假设变成可核对的数据。
 *
 * 用法：
 *   node scripts/ui_dark_probe.mjs --base-url http://127.0.0.1:PORT --out probe.json
 */

import { createRequire } from 'node:module';
import { execSync } from 'node:child_process';
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { argv } from 'node:process';

const WORKBENCH_PAGES = [
  'login',
  'home',
  'case_list',
  'case_detail',
  'first_call',
  'interview',
  'rubric_list',
  'case_detail_expanded',
  'first_call_expanded',
];
const ADMIN_PAGES = ['admin_login', 'admin_index', 'admin_case_list', 'admin_case_change'];
const VIEWPORTS = [
  { name: 'desktop-1440', width: 1440, height: 900 },
  { name: 'mobile-390', width: 390, height: 844 },
];
// tokens.css 暗色 semantic：--color-bg -> --palette-ink-850 (#1a1918)
const EXPECTED_DARK_BODY_BG = 'rgb(26, 25, 24)';
const EXPECTED_DARK_BG_TOKEN = '#1a1918';
const EXPECTED_DARK_ACCENT_TOKEN = '#e08a6b';
// admin.css html.dark：--hrp-admin-paper #262624
const EXPECTED_ADMIN_DARK_PAPER = '#262624';

function parseArgs() {
  let baseUrl = '';
  let out = '';
  for (let i = 2; i < argv.length; i += 1) {
    if (argv[i] === '--base-url' && argv[i + 1]) baseUrl = argv[++i];
    else if (argv[i] === '--out' && argv[i + 1]) out = argv[++i];
  }
  if (!baseUrl) {
    console.error('Usage: node scripts/ui_dark_probe.mjs --base-url <http://...> --out <json>');
    process.exit(2);
  }
  return { baseUrl: baseUrl.replace(/\/$/, ''), out };
}

function loadPlaywright() {
  const req = createRequire(import.meta.url);
  const candidates = ['playwright'];
  try {
    const g = execSync('npm root -g', { encoding: 'utf-8', stdio: ['ignore', 'pipe', 'ignore'] }).trim();
    if (g) candidates.push(join(g, 'playwright'), join(g, 'playwright', 'index.js'), g);
  } catch {
    /* npm may be absent */
  }
  if (process.env.NODE_PATH) {
    for (const p of process.env.NODE_PATH.split(':').filter(Boolean)) {
      candidates.push(join(p, 'playwright'), join(p, 'playwright', 'index.js'));
    }
  }
  for (const spec of candidates) {
    try {
      const mod = req(spec);
      if (mod && mod.chromium) return mod;
    } catch {
      /* try next */
    }
  }
  return null;
}

const args = parseArgs();
const pw = loadPlaywright();
if (!pw) {
  console.error('Playwright not found; set NODE_PATH to the global node_modules or install playwright.');
  process.exit(3);
}

const browser = await pw.chromium.launch({ headless: true });
const results = [];
const failures = [];
try {
  for (const pageName of [...WORKBENCH_PAGES, ...ADMIN_PAGES]) {
    const isAdmin = ADMIN_PAGES.includes(pageName);
    for (const vp of VIEWPORTS) {
      const ctx = await browser.newContext({
        viewport: { width: vp.width, height: vp.height },
        colorScheme: 'dark',
      });
      const page = await ctx.newPage();
      await page.goto(`${args.baseUrl}/${pageName}.html`, {
        waitUntil: 'networkidle',
        timeout: 45000,
      });
      await page.waitForTimeout(800);
      const measured = await page.evaluate(() => {
        const root = document.documentElement;
        const rootStyle = getComputedStyle(root);
        const bodyStyle = getComputedStyle(document.body);
        const vars = {};
        for (const name of [
          '--color-bg',
          '--color-surface',
          '--color-text',
          '--color-accent',
          '--hrp-admin-paper',
          '--hrp-admin-ink',
          '--hrp-admin-accent',
        ]) {
          vars[name] = rootStyle.getPropertyValue(name).trim();
        }
        return {
          prefersDark: window.matchMedia('(prefers-color-scheme: dark)').matches,
          htmlClass: String(root.className || ''),
          hasDarkClass: root.classList.contains('dark'),
          bodyBg: bodyStyle.backgroundColor,
          bodyColor: bodyStyle.color,
          vars,
        };
      });
      await ctx.close();
      const problems = [];
      if (!measured.prefersDark) problems.push('prefers-color-scheme: dark 未生效');
      if (isAdmin) {
        if (!measured.hasDarkClass) problems.push('管理后台未挂上 html.dark');
        if (measured.bodyBg !== EXPECTED_DARK_BODY_BG) {
          problems.push(`body 背景 ${measured.bodyBg} ≠ ${EXPECTED_DARK_BODY_BG}`);
        }
        if (measured.vars['--hrp-admin-paper'] !== EXPECTED_ADMIN_DARK_PAPER) {
          problems.push(
            `--hrp-admin-paper ${measured.vars['--hrp-admin-paper']} ≠ ${EXPECTED_ADMIN_DARK_PAPER}`,
          );
        }
      } else {
        if (measured.bodyBg !== EXPECTED_DARK_BODY_BG) {
          problems.push(`body 背景 ${measured.bodyBg} ≠ ${EXPECTED_DARK_BODY_BG}`);
        }
        if (measured.vars['--color-bg'] !== EXPECTED_DARK_BG_TOKEN) {
          problems.push(`--color-bg ${measured.vars['--color-bg']} ≠ ${EXPECTED_DARK_BG_TOKEN}`);
        }
        if (measured.vars['--color-accent'] !== EXPECTED_DARK_ACCENT_TOKEN) {
          problems.push(
            `--color-accent ${measured.vars['--color-accent']} ≠ ${EXPECTED_DARK_ACCENT_TOKEN}`,
          );
        }
      }
      const entry = {
        page: pageName,
        kind: isAdmin ? 'admin' : 'workbench',
        viewport: vp.name,
        ...measured,
        ok: problems.length === 0,
        problems,
      };
      results.push(entry);
      if (problems.length) failures.push(`${pageName}@${vp.name}: ${problems.join('; ')}`);
      console.log(
        `${problems.length ? 'FAIL' : 'PASS'} dark-probe ${pageName}@${vp.name}: ` +
          `prefersDark=${measured.prefersDark} htmlClass="${measured.htmlClass}" ` +
          `bodyBg=${measured.bodyBg}` +
          (isAdmin ? ` adminPaper=${measured.vars['--hrp-admin-paper']}` : ''),
      );
    }
  }
} finally {
  await browser.close();
}

const report = {
  tool: 'ui_dark_probe.mjs',
  version: 1,
  createdAt: new Date().toISOString(),
  baseUrl: args.baseUrl,
  expected: {
    bodyBg: EXPECTED_DARK_BODY_BG,
    workbenchBg: EXPECTED_DARK_BG_TOKEN,
    workbenchAccent: EXPECTED_DARK_ACCENT_TOKEN,
    adminDarkPaper: EXPECTED_ADMIN_DARK_PAPER,
  },
  summary: {
    checks: results.length,
    passed: results.filter((r) => r.ok).length,
    failed: failures.length,
  },
  pages: results,
};
if (args.out) {
  const outPath = resolve(args.out);
  mkdirSync(dirname(outPath), { recursive: true });
  writeFileSync(outPath, `${JSON.stringify(report, null, 2)}\n`, 'utf-8');
  console.log(`dark-probe report -> ${outPath}`);
}
if (failures.length) {
  console.error(`FAIL dark-probe (${failures.length}):`);
  for (const f of failures) console.error(`  · ${f}`);
  process.exit(1);
}
console.log(`PASS dark-probe (${results.length} checks)`);
