# HRP 工作台设计契约（DESIGN.md）

> 来源：`ui-design`（UI-2 surface）；设计依据见 `docs/plans/2026-12-26-django-rebuild-design.md` 的 UI-SPEC。
> 影响文件：`django/hrp/workbench/templates/**`、`django/hrp/static/workbench/css/tokens.css`、`workbench.css`。

## 方向（三行声明）

- 宏观结构：`workbench` —— 左侧导航 rail + 主工作区；≤768px 折叠为顶部条（Alpine 控制展开）。
- 视觉风格：`enterprise-dense`（Carbon/Polaris 家族）—— 浅灰底、白面、hairline 边、紧凑行、几乎无阴影；radius 0/2px。
- 配对字体：`plex-family` 目标，**偏离**为系统字体栈（离线环境不下载外网字体；见下 tokens `--font-text`）。

## Signature：案件 6 步进度轨

- 案件详情页常显 6 个步骤节点：`建档 → 诊断 → 提纲 → 沟通 → 判定 → 反馈`（`data-step` ×6）。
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

- `bash scripts/verify_django_ui_audit.sh all`：`ui-source-audit`（源码扫描）+ `design-audit`（6 视口截图）+ `mobile-audit`，报告落 `docs/reviews/2026-12-26-django-rebuild-ui-*`。
- 人工视觉评审落 `docs/reviews/2026-12-26-django-rebuild-ui-review.md`（六轴评分、首屏落点、accent 数量、是否通用、遗留问题），由 `review` 子命令校验必需章节。
