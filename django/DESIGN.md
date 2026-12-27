# HRP 工作台设计契约（DESIGN.md）

> 方向：**A 案卷台（Dossier Desk）**，经用户选择确认（2026-12-27，`.design-log.json` 记录）。
> 来源：`ui-design` retrofit 路径（4 基线 → 5 tokens → 5a 源码审计 → 6 实现 → 7 截图 → 8 六轴判断 → 9 三把尺子 + 门禁）。
> 影响文件：`django/hrp/static/workbench/css/{fonts.css,tokens.css,workbench.css,admin.css}`、`django/hrp/static/fonts/*.woff2`、`django/hrp/workbench/templates/workbench/**`、`django/hrp/templates/unfold/{helpers/navigation_user.html,widgets/related_widget_wrapper.html}`（Unfold 0.113.0 的项目级模板覆盖）、`django/config/settings/base.py`（`UNFOLD`）、`render_ui_snapshots`、`scripts/ui_snapshot_server.py` 与 `scripts/verify_django_ui_audit.sh`。

## 设计契约（The design contract）

```
Subject:       HRP 猎头 AI 辅导工作台 —— 顾问把候选人材料、网搜事实、动力/阻力分析、
               沟通要点与话术，按 5 节点链路整理成一页电话前作战简报。
Audience:      猎头顾问（内部），每天多次，长时间案头阅读与录入。
Primary job:   打开案件 → 逐步补齐/生成 5 个节点 → 通话时照着最终简报使用。
Macrostructure: workbench（左侧导航 rail + 主工作区；≤768px 折叠为顶部条）
Visual style:   editorial（纸面、墨色、发丝线、衬线标题、单一墨蓝强调）
Type pairing:   news-public（拉丁 Newsreader + Public Sans；中文宋体标题 + 系统无衬线正文；等宽仅给编号/代码）
Density:        regular（正文舒展，表格与判定区保持高密度）

Palette:   bg #E9EBE6 · surface #FDFDFB · text #1B1D1A · muted #555B53 · accent #1E3A5F · border #D5D7D0
           （冷纸灰底 + 墨蓝 accent，刻意避开「奶油 #F4F1EA + 陶土 #D97757」的模板组合）
Type:      display "Newsreader","Songti SC",serif · text "Public Sans",system-ui,"PingFang SC",sans-serif
           scale 12 / 14 / 16 / 19 / 23 / 30 / 40px（0.75 / 0.875 / 1 / 1.1875 / 1.4375 / 1.875 / 2.5 rem，非 Tailwind 1.25 默认序列）
           base 16px · line 1.75（正文）/ 1.45（表格）/ 1.2（标题）
Radius:    none 0 · sm 2px · md 4px · pill 999px
Elevation: rest none · raised 0 1px 2px rgba(27,29,26,.06) · overlay 双层墨色阴影（仅用于浮层）
Spacing:   4px 基准：0.25 / 0.5 / 0.75 / 1 / 1.5 / 2 / 3 / 4 rem
Motion:    instant 0ms · fast 120ms · base 200ms · slow 280ms；ease-standard / ease-enter / ease-exit
           唯一编排时刻 = Signature content-crossfade；reduced-motion 下全部 duration 归零

Signature: HTMX 内容交接淡入（content-crossfade）——面试 6 步切换（#step-panel）与
           社交平台检索结果（#social-search-results）局部换内容时，新内容以
           opacity 0→1 + translateY 4px→0 在 280ms 内交接（ease-enter）。
Avoid:     ① 奶油纸 + 陶土色的模板组合（cream-terracotta tell）
           ② 通用企业后台的浅灰+标准蓝+卡片堆叠
           ③ 满屏 hover 反应（卡片上浮）与 `transition: all`
Measure:   ① 默认折叠态案件页高度：桌面 1440 视口 ≤ 3500px（改造前 9780px）；
              手机 390 视口 ≤ 7000px（改造前 21331px）
           ② surface 与 bg 的 OKLCH ΔL ≥ 0.05（实测 0.056）
           ③ 正文/次要文字对比度 ≥ 4.5:1（亮色 text 16.7 / muted 6.9 / accent 11.3 on surface；
              暗色 text 14.7 / muted 6.6 / accent 9.5 on surface）
           ④ 正文行宽 ≤ 38rem（约 38 个汉字）；所有字号走 --text-*，无裸 font-size
           ⑤ 每屏 accent（墨蓝）只落在当前节点/当前步骤、主按钮与链接；≤ 1 组强调
           ⑥ 控件触控高 ≥ 44px；`:focus-visible` 2px 实线 accent + offset 2px
           ⑦ 390/1280/1440 均无横向滚动（scrollWidth ≤ innerWidth + 1）；1280 节点 4 判定表
              select ≥ 5.5rem、input ≥ 16rem、控件高 ≥ 44px，无表内横向滚动
           ⑧ 暗色：prefers-color-scheme: dark 映射全部 semantic token，对比度 ≥ 4.5:1
           ⑨ 三把尺子：ui-source-audit 0 high / 0 medium；design-audit 0 high/critical/blocker；
              mobile-audit 0 findings（high/medium）；ci-gate 0 新增债务；wiring compare 0 缺失
```

## Signature 元素

### 1. 首轮深度沟通 5 节点案卷链路（案件主流程）

- 案件详情页 `/cases/<pk>/` 与 `/cases/<pk>/first-call/`：
  - **链路索引**：`<nav class="chain-nav">` 包住 `<ol class="chain-strip">` 的 5 个节点 chip（`简历分析 → 网搜事实 → 动力/阻力分析 → 沟通要点 → 结构化话术`），`aria-current="step"` 标当前节点，状态徽标文字：未生成 / 待生成 / 已生成 / 已过期；chip 内为两行网格（上行序号 + 状态徽标，下行单行节点名，避免单字折行），附「展开全部节点 / 收起全部节点」（`?expand=all`）。
  - **最终简报** `data-final-result`：`沟通要点摘要`（候选人速览、职业问题类型、本次通话目标、切入点、命中的动力/阻力、待确认与已排除计数、收尾必确认四项 C1–C4、注意点）+ **话术目录**（锚点到节点 5 的 `开场/切入/过渡到排查/动力试探/阻力消除/常见异议/收尾与下一步/结构化岗位推荐` 子节）。结构化话术正文只在节点 5 渲染一次，最终区不再整段重复。
  - **5 个节点** 以 `<details class="panel chain-node" id="node-<key>" data-node="<key>" data-node-status="missing|ready|generated|stale">` 呈现（DOM 中 5 个节点及 `data-node-input` / `data-node-output` / `data-upstream` 全部保留）：
    - 默认展开：当前节点（`current_node`）、状态 `ready`（待生成）、`stale`（已过期）、错误/检索结果所在节点；`expand=all` 时全部展开。
    - 默认折叠：状态 `generated`（且非当前节点）与 `missing`（上游未就绪）节点；`<summary>` 显示序号、节点标题（`id="node-title-<key>"`）、状态徽标、一行摘要（候选人速览 / 事实条数 / 切入点条数 / 命中动力与阻力计数 / 话术目录摘要）与展开指示。
    - 锚点 `#node-<key>` 或节点 5 子节锚点：脚本在 `hashchange`/首屏时自动展开祖先 `<details>` 并滚动到目标。
  - 节点 2/3/4 在桌面独占整行宽度（`web_research`/`analysis`/`talking_points` 单列网格）：节点 3 动力/阻力 8 列表格与节点 4 判定表不再被双列挤窄；节点 3 表首列 `nowrap` 防止 M10/R10 折行。节点 4 判定表 `.chain-points`：每点 3 个带 label 的控件（判定/强度/证据）；`.chain-points` 控件高 44px，select 最小宽 5.5rem、input 最小宽 16rem，首列与依据列 `nowrap`。
  - 动作：`POST + CSRF + PRG`（成功重定向回归属页面 `#node-<key>`；失败按 400/404/502 重渲染错误横幅 `.form-errors` 并展开出错节点）。
  - 节点 2 社交平台检索助手（Maigret）：`data-social-search` 表单 HTMX POST 到 `#social-search-results`（`hx-swap="innerHTML"`），命中结果以 `htmx-settling` 淡入交接；确认后仍走 `firstcall_material_add` 写入材料。
  - 次级入口：`/cases/<pk>/interview/` 6 步面试流程（`data-step` ×6，`aria-current="step"`，`hx-get/hx-target="#step-panel"/hx-swap="innerHTML"`），步骤切换由 `#step-panel.htmx-settling` 的 content-crossfade 承接。

### 2. 案卷页面（其余页面）

- 登录页 `login`：冷纸底 + 纸面卡（顶部 2px accent 规则线）+ 衬线 40px 标题（≤768px 为 30px）+ 23px 衬线品牌行；保留 `#id_username` / `#id_password` / `for` 标签 / 错误 `role="alert"`。
- 工作台 `home`：两栏统计（可见案件 / 评分表版本，衬线大数字）+ 状态说明与 `meta-list`。
- 列表 `case_list` / `rubric_list`：账本式表格（1px 行线、无斑马纹）+ 空态引导。
- 移动端头部：≤48rem 时 rail 折叠为顶部条，`HRP 工作台` 品牌行与 `导航` 按钮同排（按钮在 `.rail__head` 内右对齐，`aria-controls="rail-links"`）；`#rail-links` 展开后占一行。
- 管理后台：Unfold 通过 `UNFOLD["COLORS"]`（base/primary 对齐纸面与墨蓝）与 `STYLES` 注入 `workbench/css/admin.css` 对齐字体与规则线；保留 Unfold 自带的暗色切换。项目级模板覆盖 `unfold/helpers/navigation_user.html`（用户菜单 `role="menu"` + 键盘可达 + 显示 `username`，头像首字母改取 `username` 避免 `get_full_name` 在 `first_name/last_name=None` 时输出 `None None`）与 `unfold/widgets/related_widget_wrapper.html`（关联对象弹层 `role="menu"` + 键盘可达），不改 Unfold 源码。

## Tokens（`tokens.css` 为唯一来源）

| 类别 | token | 值 |
|---|---|---|
| 纸面 primitive | `--palette-paper-50/100/200/300/400` | `#FDFDFB` / `#F4F4F0` / `#E9EBE6` / `#D5D7D0` / `#A9ADA3` |
| 墨色 primitive | `--palette-ink-900/600/400`、`--palette-blue-800/900/100`、`--palette-red-700`、`--palette-green-700` | `#1B1D1A` / `#555B53` / `#6B7068`、`#1E3A5F` / `#152B47` / `#E2E9F0`、`#9E2E24`、`#3E6B4E` |
| 暗色 primitive | `--palette-night-950/900/800/400/500/50/300`、`--palette-blue-300/200/950`、`--palette-red-300`、`--palette-green-300` | `#0E100E` / `#1A1D1A` / `#222622` / `#2F342F` / `#464D46` / `#ECEEE7` / `#A2A89C`、`#A9C3DD` / `#C3D6E8` / `#1D2C3A`、`#E2937F`、`#91BBA0` |
| 语义色 | `--color-bg`、`--color-surface(-subtle/-hover/-active)`、`--color-text(-muted/-disabled)`、`--color-border(-strong/-focus)`、`--color-accent(-hover/-soft)`、`--color-on-accent`、`--color-danger(-soft)`、`--color-success(-soft)`、`--color-selection` | 浅色引用纸面/墨色/蓝；暗色仅在 `@media (prefers-color-scheme: dark)` 覆盖 semantic 层 |
| 字体 | `--font-display` / `--font-text` / `--font-mono` | Newsreader + Songti SC 衬线栈 / Public Sans + 系统中无衬线栈 / IBM Plex Mono + 等宽栈 |
| 字号 | `--text-xs/sm/md/lg/xl/2xl/3xl` | `0.75 / 0.875 / 1 / 1.1875 / 1.4375 / 1.875 / 2.5 rem`（12/14/16/19/23/30/40px，7 档全部被使用；非 1.25 默认标尺） |
| 行高/字重/字距 | `--line-tight/snug/normal`、`--weight-regular/medium/semibold`、`--tracking-display/label` | `1.2 / 1.45 / 1.75`、`400 / 500 / 600`、`-0.02em / 0.04em` |
| 间距 | `--space-1..8` | `0.25 / 0.5 / 0.75 / 1 / 1.5 / 2 / 3 / 4 rem` |
| 圆角 | `--radius-none/sm/md/pill` | `0 / 2px / 4px / 999px` |
| 阴影 | `--shadow-rest/raised/overlay` | `none` / 单层墨色微影 / 双层墨色浮层影 |
| 动效 | `--duration-instant/fast/base/slow`、`--ease-standard/enter/exit` | `0 / 120 / 200 / 280ms`、三档缓动；`prefers-reduced-motion: reduce` 归零 |
| 布局 | `--rail-width`、`--content-max`、`--measure-prose`、`--measure-note`、`--control-min-size`、`--border-width`、`--rule-strong-width` | `14.5rem`、`68rem`、`38rem`、`34rem`、`2.75rem`、`1px`、`2px` |

## 规则

1. 组件样式只读 `var(--…)` token，不写裸色/裸 px 字号/裸圆角/裸时长；新值先进入 token 层。
2. 禁止 `transition: all`；只过渡具体属性（background-color、border-color、color、transform、opacity）；hover 反馈只留给通用链接、默认按钮、主按钮三类（`a:hover`、`.btn:hover`、`.btn--primary:hover`），不做卡片上浮。
3. 状态覆盖：default / hover / focus-visible / active / disabled / loading（`.htmx-indicator` 待检索提示）/ empty（空态文案 + 下一步）/ error（`.form-errors`）。
4. `:focus-visible` 统一 `2px solid var(--color-border-focus)` + `outline-offset: 2px`；触控目标 ≥ `--control-min-size`（44px）。
5. 所有 input/select/textarea 有 `<label for>` 关联；状态不只靠颜色（`aria-current` + 文字徽标 + `data-node-status`）。
6. 无固定像素宽度布局：`min-inline-size: 0`、`flex-wrap`、`max-inline-size`；390/1280/1440 页面无横向滚动。
7. 文案一律保留原意与事实；不新增营销语、不造数据；新增的界面文字仅限结构性提示（「展开全部节点」「收起全部节点」「话术目录」「展开查看详情」等）。
8. 暗色：仅覆盖 semantic 层；所有组件不得写死浅色假设（图片/阴影除外）。
9. 审计钩子、测试钩子与表单结构全部保留；本方向经用户确认删除的重复内容仅限：最终结果区整段结构化话术正文（保留 `data-final-result` 与摘要；话术正文保留在节点 5），并以 `design-audit:dropped` 注释登记被删除的重复标题/链接。

## 验收方式

- 三把尺子 + 守卫（13 页：工作台 9 页 `login home case_list case_detail first_call interview rubric_list case_detail_expanded first_call_expanded` + 管理后台 4 页 `admin_login admin_index admin_case_list admin_case_change`）：
  ```bash
  UI_AUDIT_PREFIX=2026-12-27-redesign \
  UI_AUDIT_PAGES="login home case_list case_detail first_call interview rubric_list case_detail_expanded first_call_expanded admin_login admin_index admin_case_list admin_case_change" \
  UI_SNAPSHOT_WITH_CHAIN=1 bash scripts/verify_django_ui_audit.sh all
  ```
  （`all` 不含 `review`；评审文档/六轴另跑 `review` 子命令。）
  产物落 `docs/reviews/2026-12-27-redesign-*`；`1280` 守卫读取 `case_detail_expanded.html` / `first_call_expanded.html`（`?expand=all` 全展开快照）。
- 回归门禁：`node "$UI/ci-gate.mjs" --root django --baseline docs/reviews/2026-12-27-redesign-baseline.json`（0 新增债务）与 `wiring-inventory.mjs --compare docs/reviews/2026-12-27-redesign-baseline.wiring.json --root django`（0 缺失）。
- 覆盖率：`verification-coverage.mjs --project django --out docs/reviews/2026-12-27-redesign-coverage.json --md`。
- 人工视觉评审落 `docs/reviews/2026-12-27-redesign-ui-review.md`（`## 截图路径`、`## 六轴评分`、`## 首屏落点`、`## accent 数量`、`## 是否通用`、`## 遗留问题`），由 `... verify_django_ui_audit.sh review` 校验；六轴评分 `docs/reviews/2026-12-27-redesign-ui-rubric.json` 过 `judge-rubric --check`。
- 工程回归：`uv run pytest -q`、`uv run ruff check --no-fix .`、`uv run ruff format --check .`、`manage.py check`、`makemigrations --check --dry-run`、`bash scripts/verify_django_skeleton_flow.sh`、`bash scripts/verify_firstcall_chain_flow.sh`。
