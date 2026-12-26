# HRP 工作台设计契约（DESIGN.md）

> 来源：`ui-design`（UI-2 surface）；设计依据见 `docs/plans/2026-12-26-django-rebuild-design.md` 的 UI-SPEC。
> 影响文件：`django/hrp/workbench/templates/**`、`django/hrp/static/workbench/css/tokens.css`、`workbench.css`。

## 方向（三行声明）

- 宏观结构：`workbench` —— 左侧导航 rail + 主工作区；≤768px 折叠为顶部条（Alpine 控制展开）。
- 视觉风格：`enterprise-dense`（Carbon/Polaris 家族）—— 浅灰底、白面、hairline 边、紧凑行、几乎无阴影；radius 0/2px。
- 配对字体：`plex-family` 目标，**偏离**为系统字体栈（离线环境不下载外网字体；见下 tokens `--font-text`）。

## Signature：首轮深度沟通转化 5 节点链路（案件主流程）

- 案件详情页 `/cases/<pk>/` 第一屏：链路总览横条（5 个节点 chip：`简历分析 → 网搜事实 → 动力/阻力分析 → 沟通要点 → 结构化话术`，`aria-current="step"` 标当前可做节点，状态徽标文字：未生成/待生成/已生成/已过期）→ 最终结果区 `data-final-result`（沟通要点摘要 + 结构化话术；未生成时为空态引导）→ 5 个节点面板。
- 每个节点面板：`data-node="<key>"`、`data-node-status="missing|ready|generated|stale"`；桌面两栏（左输入 `data-node-input` / 右输出 `data-node-output`），≤960px 单列堆叠；节点 4 沟通要点在桌面也用单列，让 7 列判定表独占整行宽度；上游来源版本列表 `data-upstream="<node>"`；过期提示条 + 重新生成按钮；输出含模板 M1–M10 / R1–R10 / C1–C4 结构化表格。
- 动作：`POST + CSRF + PRG`（成功重定向回归属页面 `#node-<key>`；失败按 400/404/502 重渲染错误横幅 `.form-errors`）；材料录入/删除、沟通要点判定回填（每点 3 个带 label 的控件：判定/强度/原话证据；`.chain-points` 控件高 44px，下拉最小宽 5.5rem、证据输入最小宽 16rem）。
- 次级入口：原 6 步面试流程移入 `/cases/<pk>/interview/`，卡片头保留「面试流程（6 步）」链接；`/cases/<pk>/first-call/` 复用同一链路聚焦页。
- 量测：1440 下 5 个节点 chip 同排可见且不重叠；1280 下节点 4 判定表与容器等宽、无表内横向滚动，判定/强度/证据三列控件完整显示；390 下页面 `scrollWidth ≤ innerWidth + 1`（宽表格包 `.table-wrap` 内滚）；每个节点区块同时含输入/输出区与动作按钮；ui-source-audit floor 0 high / 0 blocker；mobile-audit 0 high/critical/blocker。

## Signature：案件 6 步进度轨（次级入口）

- `/cases/<pk>/interview/` 常显 6 个步骤节点：`建档 → 诊断 → 提纲 → 沟通 → 判定 → 反馈`（`data-step` ×6）。
- 当前步：`aria-current="step"` + accent 左边条 + semibold + 文字「当前」；已完成步 muted 且带 ✓；未来步淡灰。
- 量测：1440 一屏 6 步同排可见；390 换行或横向内滚但**页面本身** `scrollWidth ≤ innerWidth + 1`。

## Tokens（`tokens.css` 为唯一来源）

| 类别 | token | 值 |
|---|---|---|
| 颜色 primitive | `--palette-bg` / `--palette-surface` / `--palette-text` / `--palette-accent` / `--palette-border` | `#EEEEEE` / `#FFFFFF` / `#161616` / `#0D57E0` / `#C6C6C6` |
| 语义色 | `--color-bg`、`--color-surface`、`--color-surface-hover/-active`、`--color-text(-muted)`、`--color-border(-strong/-focus)`、`--color-accent(-hover/-soft)`、`--color-danger`、`--color-success` | 引用 primitive |
| 字体 | `--font-text` / `--font-mono` | `-apple-system, "Segoe UI", "PingFang SC", "Noto Sans SC", sans-serif` / 等宽栈 |
| 字号 | `--text-xs/sm/md/lg/xl` | `0.75 / 0.8125 / 0.875 / 1 / 1.125 rem`（基准 14px，18px 为首屏标题/数字档） |
| 间距 | `--space-1..8` | 4px 基准（0.25 到 2rem） |
| 圆角 | `--radius-none/sm/pill` | 0 / 2px / 999px |
| 动效 | `--duration-instant/fast/base`、`--ease-standard` | 0 / 120 / 180ms、`cubic-bezier(0.2,0,0,1)`；`prefers-reduced-motion: reduce` 归零 |
| 布局 | `--rail-width`（220px）、`--content-max`、`--control-min-size`（44px）、`--border-width` | — |

## 规则

1. 组件样式只读 `var(--…)` token，不写裸色/裸 px 字号/裸圆角/裸时长。
2. 禁止 `transition: all`；只过渡具体属性（背景、边框、颜色、transform/opacity）。
3. 状态覆盖：default / hover / focus-visible / active / disabled / loading（骨架条）/ empty（空态文案+行动）/ error（表单错误）。
4. `:focus-visible` 统一 `2px solid var(--color-border-focus)` + `outline-offset: 2px`；触控目标 ≥ `--control-min-size`（44px）。
5. 所有 input/select/textarea 有 `<label for>` 关联；icon-only 控件有 `aria-label`；状态不只靠颜色（`aria-current` + 文字）。
6. 无固定像素宽度布局：`min-inline-size: 0`、`flex-wrap`、`max-inline-size`；390/1440 页面无横向滚动。
7. 文案：中文为主，按钮动词明确（「登录」「退出登录」），空态给出下一步行动。

## 验收方式

- `UI_AUDIT_PREFIX=2026-12-26-firstcall-chain UI_AUDIT_PAGES="login home case_list case_detail first_call" UI_SNAPSHOT_WITH_CHAIN=1 bash scripts/verify_django_ui_audit.sh all`：`ui-source-audit`（源码扫描）+ `design-audit`（6 视口截图）+ `mobile-audit` + `ui-1280-guard`（节点 4 判定表 1280 视口控件宽度/无表内横向溢出；也可单独跑 `... verify_django_ui_audit.sh 1280`），报告落 `docs/reviews/2026-12-26-firstcall-chain-*`。
- 人工视觉评审落 `docs/reviews/2026-12-26-firstcall-chain-ui-review.md`（六轴评分、首屏落点、accent 数量、是否通用、遗留问题），由 `review` 子命令校验必需章节。
