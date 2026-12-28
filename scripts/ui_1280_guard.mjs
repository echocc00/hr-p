#!/usr/bin/env node
/**
 * 1280 视口回归守卫：判定表控件可读、无表内/页面横向溢出。
 *
 * 背景：ui-design 的 design-audit 视口档为 360/390/768/1024/1440/1920，
 * 不含 1280，也不检查 select 选项文本是否被压缩；曾出现 1280 下节点 4
 * 判定/强度下拉只显首字、证据框截断，但三把审计全绿。
 *
 * 用法：
 *   node scripts/ui_1280_guard.mjs --file snapshots/case_detail.html --file snapshots/first_call.html
 */

import { createRequire } from 'node:module';
import { execSync } from 'node:child_process';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { argv } from 'node:process';

const VIEWPORT = { width: 1280, height: 720 };
// 与 workbench.css 的节点 4 判定表规则保持同一阈值（16px 根字号下）。
// 桌面细指针控件走紧凑尺寸 --control-compact-size: 2rem；触屏粗指针仍是 2.75rem。
const MIN_SELECT_WIDTH = 88; // 5.5rem
const MIN_INPUT_WIDTH = 256; // 16rem
const MIN_CONTROL_HEIGHT = 32; // --control-compact-size: 2rem

function parseArgs() {
  const targets = [];
  for (let i = 2; i < argv.length; i += 1) {
    if (argv[i] === '--file' && argv[i + 1]) {
      targets.push(pathToFileURL(resolve(argv[i + 1])).href);
      i += 1;
    } else if (argv[i] === '--url' && argv[i + 1]) {
      targets.push(argv[i + 1]);
      i += 1;
    }
  }
  if (!targets.length) {
    console.error(
      'Usage: node scripts/ui_1280_guard.mjs (--file <html> | --url <http://...>) [...]',
    );
    process.exit(2);
  }
  return targets;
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

const files = parseArgs();
const pw = loadPlaywright();
if (!pw) {
  console.error('Playwright not found; set NODE_PATH to the global node_modules or install playwright.');
  process.exit(3);
}

const browser = await pw.chromium.launch({ headless: true });
const context = await browser.newContext({ viewport: VIEWPORT });
const failures = [];
let checks = 0;

for (const file of files) {
  const page = await context.newPage();
  try {
    await page.goto(file, { waitUntil: 'networkidle', timeout: 20000 });
    const result = await page.evaluate(
      ({ minSelect, minInput, minHeight, viewportWidth }) => {
        const table = document.querySelector('table.chain-points');
        if (!table) return { error: 'missing table.chain-points' };
        const wrap = table.closest('.table-wrap');
        if (!wrap) return { error: 'table.chain-points has no .table-wrap' };
        const wrapRect = wrap.getBoundingClientRect();
        const controls = [...table.querySelectorAll('select.field__select, input.field__input')].map((el) => {
          const rect = el.getBoundingClientRect();
          return {
            id: el.id,
            tag: el.tagName.toLowerCase(),
            width: Number(rect.width.toFixed(1)),
            height: Number(rect.height.toFixed(1)),
            left: Number(rect.left.toFixed(1)),
            right: Number(rect.right.toFixed(1)),
          };
        });
        const selects = controls.filter((c) => c.tag === 'select');
        const inputs = controls.filter((c) => c.tag === 'input');
        const minWidth = (list) => (list.length ? Math.min(...list.map((c) => c.width)) : 0);
        const minH = (list) => (list.length ? Math.min(...list.map((c) => c.height)) : 0);
        const outside = controls.filter((c) => c.left < wrapRect.left - 1 || c.right > wrapRect.right + 1);
        return {
          viewportWidth,
          rootScrollWidth: document.documentElement.scrollWidth,
          wrapClientWidth: wrap.clientWidth,
          wrapScrollWidth: wrap.scrollWidth,
          tableClientWidth: table.clientWidth,
          tableScrollWidth: table.scrollWidth,
          wrapLeft: Number(wrapRect.left.toFixed(1)),
          wrapRight: Number(wrapRect.right.toFixed(1)),
          selectCount: selects.length,
          inputCount: inputs.length,
          minSelectWidth: minWidth(selects),
          minInputWidth: minWidth(inputs),
          minSelectHeight: minH(selects),
          minInputHeight: minH(inputs),
          outsideCount: outside.length,
          minSelect,
          minInput,
          minHeight,
        };
      },
      {
        minSelect: MIN_SELECT_WIDTH,
        minInput: MIN_INPUT_WIDTH,
        minHeight: MIN_CONTROL_HEIGHT,
        viewportWidth: VIEWPORT.width,
      },
    );

    if (result.error) {
      failures.push(`${file}: ${result.error}`);
      continue;
    }
    const checksForFile = [
      ['页面无横向溢出', result.rootScrollWidth <= result.viewportWidth + 1],
      ['判定表不产生表内横向滚动', result.wrapScrollWidth <= result.wrapClientWidth + 1],
      ['select 最小宽 >= 5.5rem', result.minSelectWidth >= result.minSelect],
      ['input 最小宽 >= 16rem', result.minInputWidth >= result.minInput],
      ['select 最小高 >= 2rem', result.minSelectHeight >= result.minHeight],
      ['input 最小高 >= 2rem', result.minInputHeight >= result.minHeight],
      ['所有控件在表格可见区内', result.outsideCount === 0],
      ['判定表含 20 行控件（40 select + 20 input）', result.selectCount === 40 && result.inputCount === 20],
    ];
    checks += 1;
    const bad = checksForFile.filter(([, ok]) => !ok);
    if (bad.length) {
      failures.push(
        `${file}: ${bad.map(([name]) => name).join('、')} ` +
          `(root=${result.rootScrollWidth}/${result.viewportWidth}, wrap=${result.wrapScrollWidth}/${result.wrapClientWidth}, ` +
          `minSelect=${result.minSelectWidth}px, minInput=${result.minInputWidth}px, ` +
          `minH=${Math.min(result.minSelectHeight, result.minInputHeight)}px, outside=${result.outsideCount})`,
      );
    } else {
      console.log(
        `PASS ui-1280-guard [${file}]: root=${result.rootScrollWidth}/${result.viewportWidth}, ` +
          `wrap=${result.wrapScrollWidth}/${result.wrapClientWidth}, ` +
          `controls=${result.selectCount + result.inputCount}, ` +
          `minSelect=${result.minSelectWidth}px, minInput=${result.minInputWidth}px, ` +
          `minH=${Math.min(result.minSelectHeight, result.minInputHeight)}px`,
      );
    }
  } finally {
    await page.close();
  }
}

await browser.close();

if (failures.length) {
  for (const f of failures) console.error(`FAIL ui-1280-guard ${f}`);
  process.exit(1);
}
console.log(`PASS ui-1280-guard (${checks} page(s) checked at 1280x${VIEWPORT.height})`);
