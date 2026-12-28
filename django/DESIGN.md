# HRP 工作台设计契约（DESIGN.md）

> 方向：**A 案卷台 · Claude 暖色修订**（macro `workbench` · style `warm-tactile` · pairing `news-public` · signature `content-crossfade`），经用户 2026-12-27 指定「参考 Claude Code 官网配色、重排表格、柔化边框与圆角」后修订，`.design-log.json` 已记录（视觉层刷新沿用现有工作台三轴，记录时 `--accept-overlap`）。
> 来源：`ui-design` retrofit 路径（4 基线 → 5 tokens → 5a 源码审计 → 6 实现 → 7 截图 → 8 六轴判断 → 9 三把尺子 + 门禁）。
> 影响文件：`django/hrp/static/workbench/css/{tokens.css,workbench.css,admin.css}`、`django/hrp/workbench/templates/workbench/{_firstcall_chain,case_list,rubric_list}.html`、`django/config/settings/base.py`（`UNFOLD["COLORS"]`）；沿用上一轮已落地的 `fonts.css`、本地 `fonts/*.woff2`、Unfold 模板覆盖、`render_ui_snapshots` 与审计脚本；不改旧 `backend/`、`frontend/`，不新增依赖或前端构建链。
> 告警说明：Claude 官网的奶油纸 + 陶土色命中 ui-design `cream-terracotta-stack` tell；用户 brief 明确指定该方向，故按 skill「brief pins direction that trips a tell — follow the brief；并在报告记录一句 concern」执行，并把陶土色限制在 logomark/当前状态/链接/焦点环，正文保持墨色高对比。

## 设计契约（The design contract）

```
Subject:       HRP 猎头 AI 辅导工作台 —— 顾问把候选人材料、网搜事实、动力/阻力分析、
               沟通要点与话术，按 5 节点链路整理成一页电话前作战简报。
Audience:      猎头顾问（内部），每天多次，长时间案头阅读与录入。
Primary job:   打开案件 → 逐步补齐/生成 5 个节点 → 通话时照着最终简报使用。
Macrostructure: workbench（左侧导航 rail + 主工作区；≤768px 折叠为顶部条）
Visual style:   warm-tactile（Claude 官网暖纸、白卡片、墨色正文、陶土色强调、柔和圆角与淡边）
Type pairing:   news-public（拉丁 Newsreader + Public Sans；中文宋体标题 + 系统无衬线正文；等宽仅给编号/代码）
Density:        regular（正文舒展，表格经列组收束后保持可扫描）

Palette:   bg #F0EEE6 (Claude gray-150) · surface #FFFFFF · subtle #FAF9F5 (gray-050)
           text #141413 (gray-950) · muted #5E5D59 (gray-600) · border #E8E6DC / strong #D1CFC5
           accent #A84A2E（陶土深阶，AA ≥4.9:1）· accent-hover #8F3C24 · accent-soft #F7EBE3
           logomark #D97757（官方 clay，仅作品牌圆标）· focus #C46849（官方 clay-dark）
           action #141413 / on-action #FAF9F5（官方墨色药丸主按钮）
           （暗色 semantic：bg #1A1918 · surface #262624 · subtle #30302E · text #FAF9F5 ·
            muted #B0AEA5 · accent #E08A6B · action #FAF9F5 / on-action #1A1918）
Type:      display "Newsreader","Songti SC",serif · text "Public Sans",system-ui,"PingFang SC",sans-serif
           scale 12 / 14 / 16 / 19 / 23 / 30 / 40px（0.75 / 0.875 / 1 / 1.1875 / 1.4375 / 1.875 / 2.5 rem）
           base 16px · line 1.72（正文）/ 1.55（表格）/ 1.2（标题）
Radius:    xs 4px（行内 code）· sm 10px（控件/行内卡片）· md 16px（导航/表格容器/标签索引）
           · lg 24px（面板/节点/登录卡）· pill 999px（按钮/徽标/圆形序号）
Elevation: rest 双层暖棕轻影（面板）· raised 双层暖棕浮起影（最终简报/登录卡）·
           overlay 双层浮层影；阴影使用暖棕 rgba(88,68,44,…) 而非纯黑
Spacing:   4px 基准：0.25 / 0.5 / 0.75 / 1 / 1.5 / 2 / 3 / 4 rem
Motion:    instant 0ms · fast 120ms · base 200ms · slow 280ms；ease-standard / ease-enter / ease-exit
           唯一编排时刻 = Signature content-crossfade；reduced-motion 下全部 duration 归零

Signature: HTMX 内容交接淡入（content-crossfade）——面试 6 步切换（#step-panel）与
           社交平台检索结果（#social-search-results）局部换内容时，新内容以
           opacity 0→1 + translateY 4px→0 在 280ms 内交接（ease-enter）。
Avoid:     ① 冷绿/墨绿纸面与墨蓝主色（本轮用户明确弃用）
           ② 2px 硬规则线贯穿顶栏/卡片顶边；0px 方角堆叠
           ③ 8 列宽表与 7 列判定表把中文压成每列 2–3 字
           ④ 满屏 hover 反应（卡片上浮）与 `transition: all`
Measure:   ① 表面分离：surface #FFFFFF 与 bg #F0EEE6 的 OKLCH ΔL = 0.0515（阈值 ≥0.05）
           ② 正文/次要文字对比度 ≥ 4.5:1（亮色 text 15.9 / muted 5.7 / accent 4.9 on bg，
              5.7 on surface；暗色 text 16.7 / muted 7.9 / accent 6.7 on bg，
              14.4 / 6.8 / 5.8 on surface；亮/暗两套均由 design-audit 复测 0 对比度问题）
           ③ 暖色 token：所有颜色只来自 `--palette-cream/stone/ink/clay/red/green`，无裸色；
              dark 仅覆盖 semantic 层
           ④ 圆角阶梯：xs 4 / compact 6 / sm 10 / md 16 / lg 24 / pill 999px 全部被使用，无 0px 大方角；
              阴影只用 `--shadow-rest/raised/overlay` 三档
           ⑤ 正文行宽 ≤ 38rem；所有字号走 --text-*，无裸 font-size
           ⑥ 表格可读性：节点 2 事实表 5 列（事实 badge+内容 / 作用 / 来源 / 可信度 / 链接）；
              节点 3 动力/阻力表各 4 列（要点含预判+依据 / 试探问题含轻问+深问 / 命中信号 / 抓手或消除方向）；
              节点 4 判定表 5 列（要点 / 预判与依据 / 判定 / 强度 / 原话证据）；所有原字段与可见标签保留
           ⑦ 1280 节点 4 判定表：table.chain-points 在 .table-wrap 内无表内横向滚动，
              40 select ≥5.5rem、20 input ≥16rem、桌面细指针控件高 ≥2rem（32px，14px 字号、6px 圆角
              `--radius-compact` 与表格正文同比例；触屏粗指针回到 44px / 16px / 10px 圆角）、全部在可见区内
           ⑧ 390/1280/1440 均无根文档横向滚动；案件/评分表列表 ≤48rem 改为字段行卡片
           ⑨ 触控目标 ≥44px（按钮/链接与触屏粗指针控件；判定表内桌面细指针控件 2rem 高）；
              `:focus-visible` 2px 实线 focus + offset 2px
           ⑩ 三把尺子：ui-source-audit 0 high / 0 medium；design-audit 0 high/critical/blocker；
              mobile-audit 0 high/medium；ci-gate 0 新增债务；wiring compare 0 缺失
           ⑪ 默认折叠态案件页高度：桌面 1440 ≤ 3500px；手机 390 ≤ 7000px
```

## Signature 元素

### 1. 首轮深度沟通 5 节点案卷链路（案件主流程）

- 案件详情页 `/cases/<pk>/` 与 `/cases/<pk>/first-call/`：
  - **链路索引**：`<nav class="chain-nav">` 包住 `<ol class="chain-strip">` 的 5 个节点 chip（`简历分析 → 网搜事实 → 动力/阻力分析 → 沟通要点 → 结构化话术`），`aria-current="step"` 标当前节点，状态徽标文字：未生成 / 待生成 / 已生成 / 已过期；chip 内为两行网格（上行序号 + 状态徽标，下行单行节点名），附「展开全部节点 / 收起全部节点」（`?expand=all`）。本轮改为 16px 圆角暖白 chip，当前节点用陶土浅底 + 陶土描边 + 实心序号。
  - **最终简报** `data-final-result`：`沟通要点摘要`（候选人速览、职业问题类型、本次通话目标、切入点、命中的动力/阻力、待确认与已排除计数、收尾必确认四项 C1–C4、注意点）+ **话术目录**（锚点到节点 5 的 `开场/切入/过渡到排查/动力试探/阻力消除/常见异议/收尾与下一步/结构化岗位推荐` 子节）。结构化话术正文只在节点 5 渲染一次；最终简报使用 raised 阴影与 24px 圆角，目录行用 10px 圆角浅底。
  - **5 个节点** 以 `<details class="panel chain-node" id="node-<key>" data-node="<key>" data-node-status="missing|ready|generated|stale">` 呈现（DOM 中 5 个节点及 `data-node-input` / `data-node-output` / `data-upstream` 全部保留）：
    - 默认展开：当前节点（`current_node`）、状态 `ready`（待生成）、`stale`（已过期）、错误/检索结果所在节点；`expand=all` 时全部展开。
    - 默认折叠：状态 `generated`（且非当前节点）与 `missing`（上游未就绪）节点；`<summary>` 显示序号、节点标题（`id="node-title-<key>"`）、状态徽标、一行摘要与展开指示。
    - 节点卡为 24px 圆角白卡 + 淡边 + 轻暖影；展开态 summary 用 `--color-surface-subtle` 浅底并与内容区以 1px 淡线分隔；锚点 `#node-<key>` 或节点 5 子节锚点在 `hashchange`/首屏自动展开祖先 `<details>` 并滚动到目标。
  - 节点 2/3/4 在桌面独占整行宽度（`web_research`/`analysis`/`talking_points` 单列网格）。节点 2 输入表单/社交检索助手限制为 `--measure-prose` 行宽，避免超宽输入框；输出事实表收束为 5 列（`事实（编号 / 内容）`、`作用`、`来源`、`可信度`、`链接`）。节点 3 动力/阻力表各收束为 4 列：`要点（预判 / 依据）`（编号徽标 + 名称 + 预判/依据子标签）、`试探问题（轻问 / 深问）`（定义列表）、`命中信号`、`放大抓手` 或 `消除方向`。节点 4 判定表 `.chain-points` 收束为 5 列：`要点`（编号 + 名称）、`预判与依据`、`判定`、`强度`、`原话 / 证据`；20 行 × 3 控件（40 select + 20 input）与 `for/id/name` 全部保留，标签以 `visually-hidden` 关联；`table.chain-points` 位于 `.table-wrap`，min-inline-size 52rem，select ≥5.5rem、input ≥16rem，桌面细指针下控件高 ≥2rem（32px）、字号 14px（`--text-sm`）、圆角 6px（`--radius-compact`）与 14px 表格正文同比例，触屏粗指针（`@media (pointer: coarse)`）恢复 44px / 16px 触控目标与 10px 圆角，1280 视口无表内滚动。
  - 动作：`POST + CSRF + PRG`（成功重定向回归属页面 `#node-<key>`；失败按 400/404/502 重渲染错误横幅 `.form-errors` 并展开出错节点）。
  - 节点 2 社交平台检索助手（Maigret）：`data-social-search` 表单 HTMX POST 到 `#social-search-results`（`hx-swap="innerHTML"`），命中结果以 `htmx-settling` 淡入交接；确认后仍走 `firstcall_material_add` 写入材料。
  - 次级入口：`/cases/<pk>/interview/` 6 步面试流程（`data-step` ×6，`aria-current="step"`，`hx-get/hx-target="#step-panel"/hx-swap="innerHTML"`），步骤卡改为 16px 圆角，当前步使用陶土浅底 + 描边；步骤切换由 `#step-panel.htmx-settling` 的 content-crossfade 承接。

### 2. 案卷页面（其余页面）

- 登录页 `login`：暖奶油底 + 24px 圆角白卡 + 淡边 + raised 阴影（去掉顶部 2px 硬色条）+ 衬线 40px 标题（≤768px 为 30px）+ 23px 衬线品牌行；保留 `#id_username` / `#id_password` / `for` 标签 / 错误 `role="alert"`；主按钮改为官方墨色药丸（`--color-action` / `--color-on-action`）。
- 主题切换：工作台页面（侧栏底部；桌面用 `position: sticky; inset-block-end` 常驻视口底部，避免长页面把它推到文档末端，≤48rem 恢复 `static`）与登录页（表单下方）渲染 `.theme-switch` 三段按钮「浅色 / 深色 / 跟随系统」（`role="group"`，按钮用 `aria-pressed` 标示当前项，触控目标 ≥44px）；`localStorage["hrp-theme"]` 记忆 `light`/`dark`，选「跟随系统」清除记录；`_theme_init.html` 在样式表前把已保存主题写到 `html[data-theme]` 避免首屏闪烁，`theme.js` 负责切换与跨标签页同步。
- 工作台 `home`：两栏圆角统计面板（可见案件 / 评分表版本，衬线大数字）+ 状态说明卡 + 浅底圆角 `meta-list`；顶栏底部改为 1px 淡边，用户/团队/数据范围改为圆角胶囊。
- 列表 `case_list` / `rubric_list`：桌面为 16px 圆角容器内的软边表格（头部浅底、行距 1.55、单元格 12/16px 内边距、极细分隔线）；≤48rem 改为字段行卡片（`data-label` 显示列名），不再把 5 列压成 2–3 字一列，也不隐藏列；空态引导。
- 移动端头部：≤48rem 时 shell 改为 `auto 1fr` 两行网格（消除 rail 空白拉伸），rail 折叠为顶部条，`HRP 工作台` 品牌行与 `导航` 按钮同排；`#rail-links` 展开后占一行。
- 管理后台：Unfold 通过 `UNFOLD["COLORS"]`（base 50–300 奶油纸/淡边、base 400–950 暖墨可读阶梯；primary 为陶土色系）与 `STYLES` 注入 `workbench/css/admin.css`；后台 `--border-radius` 指向 10px 使 `rounded-default` 控件圆角与工作台一致；登录卡 24px 圆角 + 淡边 + 暖影；站点 logo/主按钮/链接改为陶土深阶以保持 AA；保留 Unfold 自带暗色切换，并在 `html.dark` 下覆盖 `--hrp-admin-*`（paper #262624 / ink #FAF9F5 / muted #B0AEA5 / accent #E08A6B / danger 底 #B3403A；`on-accent` 保持纸白以压住 primary-600 背景），同时把 Unfold 暗色下仍固定在 primary-500 / base-600 的标题、链接、`viewlink`、`text-icon`、`text-icon-action` 与 `dark:text-base-500` 提到可达 AA 的陶土亮阶/暖灰，批量操作栏箭头保持纸白。项目级模板覆盖 `unfold/helpers/navigation_user.html`（用户菜单 `role="menu"` + 键盘可达 + 显示 `username`）与 `unfold/widgets/related_widget_wrapper.html`（关联对象弹层 `role="menu"` + 键盘可达），不改 Unfold 源码。

### 3. 职位线索挖掘（leads，契约 #66 / #67）

- 导航入口：工作台侧栏 `#rail-links` 新增「线索」链接（`/leads/`，`lead_*` 路由下 `aria-current="page"`）；首页 `home` 新增「职位线索」统计卡（可见线索数 / 待确认雇主数 + 「进入线索库」入口）。
- 线索库 `/leads/`（`lead_list`）：4 张白色圆角统计卡（线索总数含「导入职位线索」主按钮、待确认雇主、已确认雇主、已转案件，衬线大数字）→ 筛选面板（状态 / 优先级 select、关键词 search、墨色药丸「筛选」，`.lead-filters` 可换行且 `min-inline-size: 0`）→ 线索列表（复用 `.table-wrap` + `.data-table--stack`，7 列：职位 / 发布猎头 / 城市/薪资 / 状态徽标 / 优先级 / 负责人 / 打开线索；≤48rem 改 `data-label` 字段行卡片；每行 `data-lead-id`/`data-lead-status`/`data-lead-priority`）→ 空态（说明 + 导入按钮）。导入成功提示 `data-lead-notice`「已导入 N 条线索，跳过重复 M 条。」。
- 导入 `/leads/import/`（`lead_import`）：面包屑 + 导入面板（`data-import-form`，`导入格式` select 粘贴文本/链接导入/CSV/JSON/HTML 快照 + `职位内容` textarea（说明与 placeholder 含链接导入示例与拒绝内网/非法地址提示） + 墨色药丸「导入」与「返回线索库」）；错误 400 以 `.form-errors[role=alert]` 横幅重渲染并保留已填内容；成功后 PRG `/leads/?imported=N&duplicates=M`。
- 详情 `/leads/<pk>/`（`lead_detail`）：面包屑 → 线索面板（`data-lead-id`/`data-lead-status`，标题 + 状态徽标 + 优先级/来源徽标 + 已转案件时 `data-case-link`「打开关联案件 LEAD-xxxx」+ `meta-list` 元信息含已确认雇主 `data-confirmed-company`；已确认未转案件时显示 `data-convert-form` 墨色药丸「转为案件」）→「JD 正文」面板 →「JD 特征与搜索查询」面板（职位词/关键词/短语 badge 行 + 城市/学历/年限 + ≤4 条查询列表）→「AI 全网比对」面板（`data-match-form` 主按钮「开始 AI 比对」/「重新比对」+ 最新版本徽标 + 版本/提供方/查询数·结果数·候选数）→ 候选雇主卡（`article.panel.lead-candidate`，`data-candidate` + `data-candidate-id/status/company/confidence/score`；头部序号 + 公司名 + 状态徽标 + `data-candidate-confidence` 置信度徽标 + `data-candidate-score` 匹配分徽标；`.lead-subgrid` 两列：命中点/存疑点列表、证据链接列表 `data-evidence-link`（标题 + 摘要）；操作区 `data-confirm-form`「确认雇主」与 `data-exclude-form`「排除候选」）→「顾问确认与线索处理」面板（`data-manual-form` 手工确认雇主、`data-priority-form` 优先级、`data-lead-exclude-form` 排除线索）。所有 POST 成功 PRG 回详情并显示 `data-lead-notice`（`?notice=match|confirm|exclude|confirm_manual|priority|exclude_lead`）；转案件 302 `/cases/<pk>/`；错误按 400/404/502 重渲染详情错误横幅 `.form-errors`。
- 样式：仅 `workbench.css` 末尾追加 `.lead-filters` / `.lead-actions` / `.lead-candidate*` / `.lead-subgrid` / `.lead-points` / `.lead-evidence*` 等 token-only 类（无裸色/裸 px 字号/裸圆角/固定像素宽度/`transition: all`），复用既有 `panel`/`cards`/`stat`/`field`/`form`/`btn`/`badge`/`meta-list`/`chain-actions`/`chain-list`/`data-table--stack`。
- 量测（契约 #66 AC-7..10）：上述三页在 360/390/768/1024/1440/1920 六视口截图于 `docs/reviews/2026-12-28-lead-mining-ui/<page>/`，mobile-audit 于 `docs/reviews/2026-12-28-lead-mining-mobile/`；三把审计器 0 Blocker/0 High/0 Medium（源码 0 high）；390 无根文档横向滚动、触控目标 ≥44px、`:focus-visible` 2px 焦点环。
- 量测（契约 #67 AC-7..10，链接导入 + 实抓）：`lead_import` 在 360/390/768/1024/1440/1920 六视口截图于 `docs/reviews/2026-12-28-lead-mining-fetch-ui/lead_import/`，mobile-audit 于 `docs/reviews/2026-12-28-lead-mining-fetch-mobile/lead_import/`；源码审计 `docs/reviews/2026-12-28-lead-mining-fetch-ui-source.md`（0 high / 0 medium / 1 既有 low）；六轴评审 `docs/reviews/2026-12-28-lead-mining-fetch-ui-review.md` 与 `...-ui-rubric.json`。

### 4. 多轮个性化触达（outreach，契约 #69）

- 导航入口：工作台侧栏 `#rail-links` 新增「触达」链接（`/outreach/`，`outreach_list` / `outreach_new` / `outreach_detail` 路由下 `aria-current="page"`）；首页 `home` 新增「触达目标」统计卡（可见目标数 / 已拿电话数 + 「打开触达工作台」入口，容器含 `data-home-outreach` / `data-outreach-total` / `data-outreach-phone`）。
- 目标库 `/outreach/`（`outreach_list`）：4 张白色圆角统计卡（`data-outreach-stats`：目标总数含「新建目标」主按钮、触达中、已回复、已拿电话 + 观察性转化率文字「观察性转化 X%（已拿电话 / 目标总数，仅统计当前可见记录，非行业基准）」）→ 筛选面板（状态 select / 关键词 search，`.outreach-filters` 可换行且 `min-inline-size: 0`）→ 目标列表（复用 `.table-wrap` + `.data-table--stack`，6 列：目标（姓名/公司·职位）/ 已知联系方式（邮箱/领英/GitHub/电话徽标）/ 状态徽标 / 最新序列（版本·状态 + 已发送 n/4）/ 负责人 / 打开目标；每行 `data-outreach-id`/`data-target-id`/`data-target-status`；≤48rem 改 `data-label` 字段行卡片）→ 空态（说明 + 新建按钮）。
- 新建 `/outreach/new/`（`outreach_new`）：面包屑 + 表单面板（`data-target-form`：姓名（必填）/ 公司 / 职位 / 邮箱 / 领英链接 / GitHub 链接 / 备注，`.outreach-subgrid` 双列可换行 + 「创建目标」主按钮 + 「返回触达列表」）；错误 400 以 `.form-errors[role=alert]` 横幅重渲染并保留已填内容；成功后 PRG `/outreach/<pk>/?notice=target_created`。
- 详情 `/outreach/<pk>/`（`outreach_detail`）：面包屑 → 目标面板（`data-target-id`/`data-target-status`，姓名 + 状态徽标 + `outreach-meta` 元信息：公司/职位/邮箱/领英/GitHub/电话 `data-phone`/负责人/备注；未停止时显示 `data-result-forms` 三组表单：`data-reply-form` 记录回复、`data-phone-form` 电话必填 + 记录拿到电话、`data-decline-form` 记录拒绝；停止后显示 `data-target-stopped` 说明）→ 最近结果记录（`data-outreach-events`，每条 `data-event-kind`，含电话 `data-event-phone`）→「已知事实素材」面板（`data-fact-list` 各条 `data-fact-id` 含可信度徽标/标题/内容/来源链接/`data-fact-delete-form`；`data-fact-form` 添加：标题/来源链接/可信度 select/内容）→「多轮个性化触达序列」面板（`data-generate-form` 主按钮「生成多轮触达序列」/「重新生成序列」+ 固定节奏说明；目标停止时隐藏表单）→ 最新序列面板（`data-sequence-id`/`data-sequence-status`/`data-sequence-version`：版本标题 + 状态徽标 + 模型提供方/生成时间/确认信息；草稿显示 `data-sequence-confirm-form`「确认序列」）→ 4 轮触达卡片（`article.panel.outreach-touch`，`data-touch` + `data-touch-id`/`data-touch-round`/`data-touch-day`/`data-touch-channel`/`data-touch-status`：头部「第 N 轮 · D{day_offset} · 渠道」+ 状态徽标 + 本轮目标；草稿待执行轮显示 `data-touch-edit-form`（切入角度、邮件轮显示邮件标题/备选标题、正文 textarea、CTA、保存本轮）并在表单下方展示依据；已确认/已发送显示只读 `outreach-meta`（切入角度/邮件标题/备选标题/正文 `data-touch-body`/CTA `data-touch-cta`/个性化依据）；依据列表 `data-touch-basis` 每条 `data-basis-fact` 含事实标题徽标 + 摘要 + 来源链接，空时 `data-basis-generic`「通用（无事实依据）」；已确认且目标触达中且待执行显示 `data-touch-send-form`「标记已发送」与邮件轮 `data-touch-email-send-form`「SMTP 发送邮件（默认关闭）」；skipped 显示已停止说明）→ 历史版本面板（`data-sequence-history`）。所有 POST 成功 PRG 回详情并显示 `data-outreach-notice`（`?notice=target_created|fact_add|fact_delete|generate|touch_edit|confirm|sent|email_sent|reply|phone_obtained|declined`）；错误按 400/404/502 重渲染详情错误横幅 `.form-errors`。
- 样式：仅 `workbench.css` 末尾追加 `.outreach-stats`/`.outreach-filters`/`.outreach-meta`/`.outreach-actions`/`.outreach-subgrid`/`.outreach-channels`/`.outreach-facts`/`.outreach-fact*`/`.outreach-touch*`/`.outreach-basis*`/`.outreach-edit` 等 token-only 类（无裸色/裸 px 字号/裸圆角/固定像素宽度/`transition: all`），复用既有 `panel`/`cards`/`stat`/`field`/`form`/`btn`/`badge`/`meta-list`/`chain-actions`/`chain-list`/`data-table--stack`。
- 量测（契约 #69 AC-7..10，2026-12-28 运行结果）：source 41 files 0 high/0 medium/1 low（既有 hover）；design 三页 0 high/0 medium（`outreach_list` 0 findings、`outreach_new` 1 low、`outreach_detail` 2 low）；mobile 三页 0 findings（修复 200% 根字号下依据徽标 `white-space: nowrap` 溢出：给 `.outreach-basis__item .badge`/`.outreach-meta .badge` 加 `max-inline-size: 100%; white-space: normal; overflow-wrap: anywhere`）；review 校验通过（引用 27 张截图，六轴 26/30）。截图于 `docs/reviews/2026-12-28-outreach-ui/<page>/`、`docs/reviews/2026-12-28-outreach-mobile/`；源码审计 `docs/reviews/2026-12-28-outreach-ui-source.md/.json`；评审 `docs/reviews/2026-12-28-outreach-ui-review.md` + `docs/reviews/2026-12-28-outreach-ui-rubric.json`。

### 4.1 自动查找联系方式（lookup，契约 #70）

- 详情页 `/outreach/<pk>/` 在目标面板与最近结果记录之间新增「自动查找联系方式」面板（`data-outreach-lookup`，标题旁徽标 `data-lookup-pending-count`「待确认 N 条」）：说明文字（仅人工触发/候选待核实/不自动采纳/不抓社交平台站内/第三方未配置给提示/社交检索需英文用户名）+ 第三方配置状态 `data-lookup-provider-status`（`未配置第三方数据服务…` 或 `已配置第三方数据服务：http_json|people_data_labs|fake_demo`）+ 表单 `data-lookup-form`：来源勾选 `lookup-sources`（三个 `lookup-source` 复选框 `sources=public_web|third_party|social`，默认全选，各带一句说明）+ `.outreach-subgrid` 双列（公开链接 textarea `lookup-public-urls`「每行一条，最多 5 条」、候选用户名 input `lookup-usernames`「例如 lin.jia, linjia-demo（姓名不能直查）」）+ 主按钮「开始自动查找」。
- 最近一次查找 `data-lookup-run`（`data-run-id`/`data-run-sources`）：时间 + 来源标签；失败/提示列表 `data-lookup-errors`（`role="status"`），每条 `data-lookup-error` + `data-lookup-error-source="{source}"`，含来源徽标 + 可读中文消息（如 SSRF 拒绝「仅支持公网 http/https 地址…」、未配置第三方「未配置第三方数据服务…」、跳过社交平台站内抓取等）。
- 待确认候选 `data-lookup-candidates`（每条 `li.lookup-candidate` `data-lookup-candidate` + `data-candidate-id`/`data-candidate-kind`/`data-candidate-source`/`data-candidate-status`）：头部类型徽标 + 来源徽标 + `data-candidate-demo`「演示数据」（provider 以 fake 开头时）+「待核实」徽标 + 标签；值行（邮箱/电话为纯文本 `data-candidate-value`，链接为 `data-candidate-link` 新窗口打开）；元信息「提供方：provider · 来源链接」；证据摘要；操作区 `data-lookup-adopt-form`（按钮文案按类型：采纳邮箱/采纳电话（标记已拿电话）/采纳领英/采纳 GitHub/采纳社交主页）+ `data-lookup-dismiss-form`「忽略」。空态 `data-lookup-empty`。
- 已处理候选折叠区 `data-lookup-processed`（`<details>`，每条 `data-lookup-processed-item` + 状态徽标 已采纳/已忽略）。目标元信息新增「其他社交主页」`data-social-profiles`（已采纳其他社交主页时显示 `data-social-profile-link` 链接）。
- 新路由（`workbench/urls.py`，均 POST + CSRF + 登录 + 行级范围校验，跨范围 403 + `permission_denied` 审计，目标不存在 404）：`outreach/<pk>/lookup/`（`outreach_lookup_run`）、`outreach/<pk>/lookup/candidates/<id>/adopt/`（`outreach_lookup_adopt`）、`outreach/<pk>/lookup/candidates/<id>/dismiss/`（`outreach_lookup_dismiss`）。成功 PRG `?notice=lookup_run|lookup_adopt|lookup_dismiss`（`data-outreach-notice`）；失败按 400/404/502 重渲染详情 `.form-errors`（跨目标候选 404「候选不存在」、已忽略再采纳 400「该候选已忽略，不能采纳」、已拒绝目标 400「目标已拒绝，不能采纳联系方式」）。
- 文案更新：去掉「系统不会自动抓取社交平台或猜测联系方式」，改为「自动查找结果只作为待人工核实候选，不猜测/不拼接；采纳后才写入目标，仍不自动外发。」；`outreach_new.html` 的引导说明同步改为「创建后可在目标详情页使用『自动查找联系方式』获取待人工核实的候选（不会自动采纳、枚举或猜测邮箱与电话）」。
- 样式：`workbench.css` 末尾追加 `.lookup-sources`/`.lookup-source`/`.lookup-run`/`.lookup-errors`/`.lookup-error`/`.lookup-candidates`/`.lookup-candidate*`/`.lookup-processed` token-only 类（`overflow-wrap: anywhere`、徽标 `max-inline-size: 100%; white-space: normal`，200% 字号不溢出；来源复选框 `inline-size`/`block-size: var(--space-5)`（24px）并 `accent-color: var(--color-accent)`；候选值链接 `inline-flex; min-block-size: var(--space-5)` 满足 24px 触控下限；复用 `panel`/`field`/`form`/`btn`/`badge`/`outreach-actions`/`outreach-subgrid`）。
- 快照：`render_ui_snapshots --with-outreach`（`UI_SNAPSHOT_WITH_OUTREACH=1`）在生成序列后幂等注入演示候选（`run_lookup(sources=["third_party"], contact_provider=FakeContactProvider())`，仅本地写库、不发外部请求；已有候选则跳过）。

## Tokens（`tokens.css` 为唯一来源）

| 类别 | token | 值 |
|---|---|---|
| 浅色 primitive | `--palette-cream-050/150`、`--palette-white`、`--palette-stone-200/300/400`、`--palette-ink-600/700/750/800/850/900` | `#FAF9F5` / `#F0EEE6`、`#FFFFFF`、`#E8E6DC` / `#D1CFC5` / `#B0AEA5`、`#5E5D59` / `#3D3D3A` / `#30302E` / `#262624` / `#1A1918` / `#141413` |
| 陶土/语义 primitive | `--palette-clay-100/300/400/500/600/800/900/950`、`--palette-red-700/300`、`--palette-green-700/300` | `#F7EBE3` / `#EBA087` / `#E08A6B` / `#D97757` / `#C46849` / `#A84A2E` / `#8F3C24` / `#3B2A24`、`#BF4D43` / `#E58A7F`、`#2E6B4B` / `#8FC7A4` |
| 语义色 | `--color-bg`、`--color-surface(-subtle/-hover/-active)`、`--color-text(-muted/-disabled)`、`--color-border(-strong/-focus)`、`--color-accent(-hover/-soft)`、`--color-on-accent`、`--color-action(-hover)`、`--color-on-action`、`--color-logomark`、`--color-on-logomark`、`--color-danger(-soft)`、`--color-success(-soft)`、`--color-selection` | 浅色引用奶油纸/白/墨/陶土；暗色仅在 `@media (prefers-color-scheme: dark)`（未被手动固定浅色时）与 `:root[data-theme="dark"]` 覆盖 semantic 层（bg #1A1918 / surface #262624 / subtle #30302E / text #FAF9F5 / muted #B0AEA5 / accent #E08A6B / action #FAF9F5） |
| 字体 | `--font-display` / `--font-text` / `--font-mono` | Newsreader + Songti SC 衬线栈 / Public Sans + 系统中无衬线栈 / IBM Plex Mono + 等宽栈 |
| 字号 | `--text-xs/sm/md/lg/xl/2xl/3xl` | `0.75 / 0.875 / 1 / 1.1875 / 1.4375 / 1.875 / 2.5 rem`（12/14/16/19/23/30/40px，7 档全部被使用；非 1.25 默认标尺） |
| 行高/字重/字距 | `--line-tight/snug/normal`、`--weight-regular/medium/semibold`、`--tracking-display/label` | `1.2 / 1.55 / 1.72`、`400 / 500 / 600`、`-0.02em / 0.04em` |
| 间距 | `--space-1..8` | `0.25 / 0.5 / 0.75 / 1 / 1.5 / 2 / 3 / 4 rem` |
| 圆角 | `--radius-xs/compact/sm/md/lg/pill` | `4px / 6px / 10px / 16px / 24px / 999px` |
| 阴影 | `--shadow-rest/raised/overlay` | 三层暖棕 rgba(88,68,44,…) 阴影；rest 用于面板、raised 用于最终简报/登录卡、overlay 用于浮层 |
| 动效 | `--duration-instant/fast/base/slow`、`--ease-standard/enter/exit` | `0 / 120 / 200 / 280ms`、三档缓动；`prefers-reduced-motion: reduce` 归零 |
| 布局 | `--rail-width`、`--content-max`、`--measure-prose`、`--measure-note`、`--control-min-size`、`--control-compact-size`、`--border-width`、`--rule-strong-width` | `14.5rem`、`68rem`、`38rem`、`34rem`、`2.75rem`、`2rem`、`1px`、`2px` |

## 规则

1. 组件样式只读 `var(--…)` token，不写裸色/裸 px 字号/裸圆角/裸时长；新值先进入 token 层。
2. 禁止 `transition: all`；只过渡具体属性（background-color、border-color、color、transform、opacity）；hover 反馈只留给通用链接、默认按钮、主按钮三类（`a:hover`、`.btn:hover`、`.btn--primary:hover`），不做卡片上浮。
3. 状态覆盖：default / hover / focus-visible / active / disabled / loading（`.htmx-indicator` 待检索提示）/ empty（空态文案 + 下一步）/ error（`.form-errors`）。
4. `:focus-visible` 统一 `2px solid var(--color-border-focus)` + `outline-offset: 2px`；触控目标 ≥ `--control-min-size`（44px；按钮/链接与触屏粗指针控件，判定表内桌面细指针控件用 `--control-compact-size` 32px、14px 字号与 `--radius-compact` 6px 圆角与表格正文同比例）。
5. 所有 input/select/textarea 有 `<label for>` 关联；状态不只靠颜色（`aria-current` + 文字徽标 + `data-node-status`）。
6. 无固定像素宽度布局：`min-inline-size: 0`、`flex-wrap`、`max-inline-size`；390/1280/1440 页面无横向滚动。
7. 文案一律保留原意与事实；不新增营销语、不造数据；新增的界面文字仅限结构性提示（「展开全部节点」「收起全部节点」「话术目录」「展开查看详情」等）。
8. 暗色：仅覆盖 semantic 层；所有组件不得写死浅色假设；后台自定义变量在 `html.dark` 覆盖。工作台默认跟随系统 `prefers-color-scheme`，并允许用侧栏/登录页的「浅色 / 深色 / 跟随系统」手动覆盖（`html[data-theme]` + `localStorage["hrp-theme"]`，默认不写值即跟随系统）。暗色必须用 Chromium `colorScheme: dark` 实测（工作台 `prefers-color-scheme: dark`、后台 Unfold 自动挂 `html.dark`；手动切换需额外验证 `data-theme` 覆盖与持久化），并用 `design-audit` 跑完整 13 页 6 视口。
9. 审计钩子、测试钩子与表单结构全部保留；原 8 列表格/7 列判定表的每个字段与可见标签都保留在新列组中（子标签或表头括号说明），不删除信息。
10. Claude 暖色方向按用户 brief 保留；陶土色不用于小号正文（accent 必须用 `clay-800 #A84A2E` 达 AA），官方 `clay-500 #D97757` 只用于 logomark 等非文本装饰，主操作使用官方墨色药丸。

## 验收方式

- 三把尺子 + 守卫（13 页：工作台 9 页 `login home case_list case_detail first_call interview rubric_list case_detail_expanded first_call_expanded` + 管理后台 4 页 `admin_login admin_index admin_case_list admin_case_change`）：
  ```bash
  UI_AUDIT_PREFIX=2026-12-27-claude-warm \
  UI_AUDIT_PAGES="login home case_list case_detail first_call interview rubric_list case_detail_expanded first_call_expanded admin_login admin_index admin_case_list admin_case_change" \
  UI_SNAPSHOT_WITH_CHAIN=1 bash scripts/verify_django_ui_audit.sh all
  ```
  （`all` 不含 `dark` / `review`；暗色审计跑 `dark` 子命令，评审文档/六轴另跑 `review` 子命令。）
  暗色审计：
  ```bash
  UI_AUDIT_PREFIX=2026-12-27-claude-warm \
  UI_AUDIT_PAGES="login home case_list case_detail first_call interview rubric_list case_detail_expanded first_call_expanded admin_login admin_index admin_case_list admin_case_change" \
  UI_SNAPSHOT_WITH_CHAIN=1 bash scripts/verify_django_ui_audit.sh dark
  ```
  产物落 `docs/reviews/2026-12-27-claude-warm-*`（暗色在 `2026-12-27-claude-warm-dark/`，含 `probe.json` 与 13 页 6 视口 report/screenshot；`dark` 通过临时复制 design-audit 并注入 `colorScheme: 'dark'` 实现）。`1280` 守卫读取 `case_detail_expanded.html` / `first_call_expanded.html`（`?expand=all` 全展开快照）。上一轮 `docs/reviews/2026-12-27-redesign-*` 保留作 before 对照。
- 回归门禁：`node "$UI/ci-gate.mjs" --root django --baseline docs/reviews/2026-12-27-claude-warm-baseline.json`（0 新增债务）与 `wiring-inventory.mjs --compare docs/reviews/2026-12-27-claude-warm-baseline.wiring.json --root django`（0 缺失）。
- 覆盖率：`verification-coverage.mjs --project . --out docs/reviews/2026-12-27-claude-warm-coverage.json --md`。
- 人工视觉评审落 `docs/reviews/2026-12-27-claude-warm-ui-review.md`（`## 截图路径`、`## 六轴评分`、`## 首屏落点`、`## accent 数量`、`## 是否通用`、`## 遗留问题`），由 `... verify_django_ui_audit.sh review` 校验；六轴评分 `docs/reviews/2026-12-27-claude-warm-ui-rubric.json` 过 `judge-rubric --check`。
- 工程回归：`uv run pytest -q`、`uv run ruff check --no-fix .`、`uv run ruff format --check .`、`manage.py check`、`makemigrations --check --dry-run`、`bash scripts/verify_django_skeleton_flow.sh`、`bash scripts/verify_firstcall_chain_flow.sh`、`bash scripts/verify_lead_mining_flow.sh`。
- 职位线索挖掘（契约 #66，AC-7..10，页面 `home leads lead_import lead_detail`，快照带 `--with-leads`）：
  ```bash
  UI_AUDIT_PREFIX=2026-12-28-lead-mining bash scripts/verify_django_ui_audit.sh source
  UI_AUDIT_PREFIX=2026-12-28-lead-mining UI_AUDIT_PAGES="home leads lead_import lead_detail" UI_SNAPSHOT_WITH_LEADS=1 \
    bash scripts/verify_django_ui_audit.sh design
  UI_AUDIT_PREFIX=2026-12-28-lead-mining UI_AUDIT_PAGES="home leads lead_import lead_detail" UI_SNAPSHOT_WITH_LEADS=1 \
    bash scripts/verify_django_ui_audit.sh mobile
  UI_AUDIT_PREFIX=2026-12-28-lead-mining UI_AUDIT_PAGES="home leads lead_import lead_detail" UI_SNAPSHOT_WITH_LEADS=1 \
    UI_REVIEW_FILE=docs/reviews/2026-12-28-lead-mining-ui-review.md \
    UI_REVIEW_RUBRIC=docs/reviews/2026-12-28-lead-mining-ui-rubric.json \
    bash scripts/verify_django_ui_audit.sh review
  ```
  产物落 `docs/reviews/2026-12-28-lead-mining-ui/`（6 视口 report + png）、`docs/reviews/2026-12-28-lead-mining-mobile/`（安全区/键盘/200% 动态字号）、`docs/reviews/2026-12-28-lead-mining-ui-source.md/.json`；评审报告与六轴评分落 `docs/reviews/2026-12-28-lead-mining-ui-review.md`、`...-ui-rubric.json`。
- 职位线索挖掘追加（契约 #67，链接导入 + 实抓猎聘，页面 `lead_import`）：
  ```bash
  UI_AUDIT_PREFIX=2026-12-28-lead-mining-fetch bash scripts/verify_django_ui_audit.sh source
  UI_AUDIT_PREFIX=2026-12-28-lead-mining-fetch UI_AUDIT_PAGES="lead_import" UI_SNAPSHOT_WITH_LEADS=1 \
    bash scripts/verify_django_ui_audit.sh design
  UI_AUDIT_PREFIX=2026-12-28-lead-mining-fetch UI_AUDIT_PAGES="lead_import" UI_SNAPSHOT_WITH_LEADS=1 \
    bash scripts/verify_django_ui_audit.sh mobile
  UI_AUDIT_PREFIX=2026-12-28-lead-mining-fetch UI_AUDIT_PAGES="lead_import" UI_SNAPSHOT_WITH_LEADS=1 \
    UI_REVIEW_FILE=docs/reviews/2026-12-28-lead-mining-fetch-ui-review.md \
    UI_REVIEW_RUBRIC=docs/reviews/2026-12-28-lead-mining-fetch-ui-rubric.json \
    bash scripts/verify_django_ui_audit.sh review
  ```
  产物落 `docs/reviews/2026-12-28-lead-mining-fetch-ui/lead_import/`、`docs/reviews/2026-12-28-lead-mining-fetch-mobile/lead_import/`、`docs/reviews/2026-12-28-lead-mining-fetch-ui-source.md/.json`；评审报告与六轴评分落 `docs/reviews/2026-12-28-lead-mining-fetch-ui-review.md`、`...-ui-rubric.json`。

- 多轮个性化触达（契约 #69，AC-7..10，页面 `outreach_list outreach_new outreach_detail`，快照带 `--with-outreach`）：
  ```bash
  UI_AUDIT_PREFIX=2026-12-28-outreach bash scripts/verify_django_ui_audit.sh source
  UI_AUDIT_PREFIX=2026-12-28-outreach UI_AUDIT_PAGES="outreach_list outreach_new outreach_detail" UI_SNAPSHOT_WITH_OUTREACH=1 \
    bash scripts/verify_django_ui_audit.sh design
  UI_AUDIT_PREFIX=2026-12-28-outreach UI_AUDIT_PAGES="outreach_list outreach_new outreach_detail" UI_SNAPSHOT_WITH_OUTREACH=1 \
    bash scripts/verify_django_ui_audit.sh mobile
  UI_AUDIT_PREFIX=2026-12-28-outreach UI_AUDIT_PAGES="outreach_list outreach_new outreach_detail" UI_SNAPSHOT_WITH_OUTREACH=1 \
    UI_REVIEW_FILE=docs/reviews/2026-12-28-outreach-ui-review.md \
    UI_REVIEW_RUBRIC=docs/reviews/2026-12-28-outreach-ui-rubric.json \
    bash scripts/verify_django_ui_audit.sh review
  ```
  产物落 `docs/reviews/2026-12-28-outreach-ui/`（6 视口 report + png）、`docs/reviews/2026-12-28-outreach-mobile/`、`docs/reviews/2026-12-28-outreach-ui-source.md/.json`；评审报告与六轴评分落 `docs/reviews/2026-12-28-outreach-ui-review.md`、`...-ui-rubric.json`。

- 自动查找联系方式（契约 #70，AC-7..10，页面 `outreach_list outreach_new outreach_detail`，快照带 `--with-outreach` 注入演示候选）：
  ```bash
  UI_AUDIT_PREFIX=2026-12-28-outreach-lookup bash scripts/verify_django_ui_audit.sh source
  UI_AUDIT_PREFIX=2026-12-28-outreach-lookup UI_AUDIT_PAGES="outreach_list outreach_new outreach_detail" UI_SNAPSHOT_WITH_OUTREACH=1 \
    bash scripts/verify_django_ui_audit.sh design
  UI_AUDIT_PREFIX=2026-12-28-outreach-lookup UI_AUDIT_PAGES="outreach_list outreach_new outreach_detail" UI_SNAPSHOT_WITH_OUTREACH=1 \
    bash scripts/verify_django_ui_audit.sh mobile
  UI_AUDIT_PREFIX=2026-12-28-outreach-lookup UI_AUDIT_PAGES="outreach_list outreach_new outreach_detail" UI_SNAPSHOT_WITH_OUTREACH=1 \
    UI_REVIEW_FILE=docs/reviews/2026-12-28-outreach-lookup-ui-review.md \
    UI_REVIEW_RUBRIC=docs/reviews/2026-12-28-outreach-lookup-ui-rubric.json \
    bash scripts/verify_django_ui_audit.sh review
  ```
  产物落 `docs/reviews/2026-12-28-outreach-lookup-ui/`（6 视口 report + png）、`docs/reviews/2026-12-28-outreach-lookup-mobile/`、`docs/reviews/2026-12-28-outreach-lookup-ui-source.md/.json`；评审报告与六轴评分落 `docs/reviews/2026-12-28-outreach-lookup-ui-review.md`、`...-ui-rubric.json`。

