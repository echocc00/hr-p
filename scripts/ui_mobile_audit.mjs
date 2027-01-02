#!/usr/bin/env node
/**
 * ui_mobile_audit.mjs — 市场信号三页的移动端等价审计（AC-9）。
 *
 * 背景：外部 ui-design 技能当前未安装 `mobile-audit.mjs`（仅本地存在 design-audit /
 * ui-source-audit），按契约 #82 AC-9 做等价检查：
 *   - 390×844 竖屏、844×390 横屏、390 下 200% 根字号（32px）三个状态；
 *   - 根文档横向溢出（scrollWidth > innerWidth）与关键元素横向溢出；
 *   - 截图落盘 + report.json（findings: high/medium/low）。
 *
 * 用法：node scripts/ui_mobile_audit.mjs --base-url http://127.0.0.1:PORT \
 *         --pages signal_list,signal_new,signal_detail --out docs/reviews/...-mobile
 * 退出码：0 = 无 high/medium 发现；1 = 存在 high/medium 或参数错误。
 * Playwright 解析顺序：NODE_PATH → 全局 npm root（不新增项目依赖）。
 */

import { createRequire } from "node:module";
import { execSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { argv } from "node:process";

function parseArgs(args) {
  const out = { baseUrl: null, pages: [], out: null };
  for (let i = 2; i < args.length; i++) {
    const a = args[i];
    if (a === "--base-url") out.baseUrl = args[++i];
    else if (a === "--pages") out.pages = String(args[++i] || "").split(",").map((s) => s.trim()).filter(Boolean);
    else if (a === "--out") out.out = args[++i];
  }
  if (!out.baseUrl || !out.out || out.pages.length === 0) {
    console.error("Usage: node scripts/ui_mobile_audit.mjs --base-url <url> --pages a,b --out <dir>");
    process.exit(1);
  }
  return out;
}

function loadPlaywright() {
  const probe = createRequire(import.meta.url);
  try {
    return probe("playwright");
  } catch {
    /* 继续尝试全局路径 */
  }
  const candidates = [process.env.NODE_PATH, "/Users/mac/.local/lib/node_modules"]
    .filter(Boolean)
    .map((p) => p.split(":"))
    .flat();
  for (const base of candidates) {
    try {
      return createRequire(join(base, "/"))("playwright");
    } catch {
      /* try next */
    }
  }
  try {
    const root = execSync("npm root -g", { encoding: "utf-8" }).trim();
    return createRequire(join(root, "/"))("playwright");
  } catch {
    console.error("未找到 playwright（可设 NODE_PATH 指向含 playwright 的 node_modules）");
    process.exit(3);
  }
}

const STATES = [
  { name: "mobile-390", width: 390, height: 844, rootFont: null },
  { name: "landscape-844", width: 844, height: 390, rootFont: null },
  { name: "dynamic-type-200", width: 390, height: 844, rootFont: "32px" },
];

const { chromium } = loadPlaywright();
const args = parseArgs(argv);
const outDir = resolve(args.out);
mkdirSync(outDir, { recursive: true });

const browser = await chromium.launch();
const findings = [];
const screenshots = [];

for (const pageName of args.pages) {
  const url = `${args.baseUrl.replace(/\/$/, "")}/${pageName}.html`;
  const pageDir = join(outDir, pageName);
  mkdirSync(pageDir, { recursive: true });
  const context = await browser.newContext();
  const page = await context.newPage();

  for (const state of STATES) {
    await page.setViewportSize({ width: state.width, height: state.height });
    await page.goto(url, { waitUntil: "networkidle" });
    if (state.rootFont) {
      await page.evaluate((font) => {
        document.documentElement.style.fontSize = font;
      }, state.rootFont);
    }
    const metrics = await page.evaluate(() => {
      const doc = document.documentElement;
      const overflowX = Math.max(0, doc.scrollWidth - window.innerWidth);
      const offenders = [];
      // 视觉隐藏（sr-only：clip-path / 1px+overflow:hidden 祖先）按设计不占版面，不计入溢出
      const isVisuallyHidden = (el) => {
        let node = el;
        while (node && node !== document.body) {
          const s = getComputedStyle(node);
          if (s.clipPath && s.clipPath !== "none") return true;
          const r = node.getBoundingClientRect();
          if (s.overflow === "hidden" && (r.width <= 1 || r.height <= 1)) return true;
          node = node.parentElement;
        }
        return false;
      };
      const nodes = document.querySelectorAll("body *");
      for (const el of nodes) {
        const style = getComputedStyle(el);
        if (style.display === "none" || style.visibility === "hidden") continue;
        if (isVisuallyHidden(el)) continue;
        const rect = el.getBoundingClientRect();
        if (rect.width <= 1 || rect.height <= 1) continue;
        if (rect.right > window.innerWidth + 1 || rect.left < -1) {
          const label = `${el.tagName.toLowerCase()}${el.className ? "." + String(el.className).split(" ")[0] : ""}`;
          if (!offenders.includes(label)) offenders.push(label);
          if (offenders.length >= 6) break;
        }
      }
      return { overflowX, offenders, innerWidth: window.innerWidth, scrollWidth: doc.scrollWidth };
    });
    const shot = join(pageDir, `${state.name}.png`);
    await page.screenshot({ path: shot, fullPage: true });
    screenshots.push({ file: `${state.name}.png`, path: shot, page: pageName, state: state.name });

    if (metrics.overflowX > 1) {
      findings.push({
        severity: "high",
        check: "mobile.horizontal-overflow",
        message: `根文档横向溢出 ${metrics.overflowX}px（scrollWidth ${metrics.scrollWidth} > innerWidth ${metrics.innerWidth}）`,
        detail: metrics.offenders.join(", "),
        route: pageName,
        viewport: state.name,
      });
    } else if (metrics.offenders.length > 0) {
      findings.push({
        severity: "medium",
        check: "mobile.element-overflow",
        message: `${metrics.offenders.length} 个元素超出视口边界`,
        detail: metrics.offenders.join(", "),
        route: pageName,
        viewport: state.name,
      });
    }
  }
  await context.close();
}

await browser.close();

const counts = { high: 0, medium: 0, low: 0 };
for (const f of findings) counts[f.severity] += 1;
const report = {
  tool: "ui_mobile_audit.mjs",
  note: "外部 mobile-audit.mjs 当前不可用；本脚本按契约 #82 AC-9 做 390/844/200% 根字号的等价横溢检查与截图。",
  states: STATES.map((s) => s.name),
  pages: args.pages,
  findings,
  counts,
  screenshots,
};
writeFileSync(join(outDir, "report.json"), JSON.stringify(report, null, 2));
writeFileSync(join(outDir, "report.md"), renderMarkdown(report));

function renderMarkdown(r) {
  const lines = ["# 移动端等价审计（ui_mobile_audit.mjs）", "", `- 页面：${r.pages.join(", ")}`, `- 状态：${r.states.join(", ")}`, `- 发现：high ${r.counts.high} / medium ${r.counts.medium} / low ${r.counts.low}`, ""];
  if (r.findings.length === 0) {
    lines.push("无 high / medium / low 发现：390 与 844 视口、200% 根字号下均无横向溢出。");
  } else {
    for (const f of r.findings) {
      lines.push(`- [${f.severity}] ${f.check} · ${f.route} · ${f.viewport}：${f.message}${f.detail ? "（" + f.detail + "）" : ""}`);
    }
  }
  lines.push("", "## 截图", "");
  for (const s of r.screenshots) {
    lines.push(`- ${s.page} · ${s.state}：\`${s.path}\``);
  }
  return lines.join("\n") + "\n";
}

for (const f of findings) {
  console.log(`[${f.severity}] ${f.check} ${f.route} ${f.viewport}: ${f.message} ${f.detail || ""}`);
}
console.log(`mobile audit done: high=${counts.high} medium=${counts.medium} low=${counts.low}, screenshots=${screenshots.length}`);
process.exit(counts.high > 0 || counts.medium > 0 ? 1 : 0);
