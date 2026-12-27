---
status: current
date: 2026-12-27
stage_target: deliverable
contract_id: 62
project_id: 103
---

# 视觉评审报告：A 案卷台全项目 UI 重设计（工作台 + 管理后台）· 2026-12-27

> 评审人：主会话（self，按 ui-design Gate 3 看截图打分）；人工验收独立性：待用户本人验收。
> 方向：**A 案卷台（Dossier Desk）** = `macro workbench` + `style editorial` + `pairing news-public` + `signature content-crossfade`（`.design-log.json` 已记录，避开 cream-terracotta tell）。
> 证据目录：`docs/reviews/2026-12-27-redesign-ui/`（13 页 × 6 视口 = 78 张 design-audit）与 `docs/reviews/2026-12-27-redesign-mobile/`（13 页 × 5 张 = 65 张 mobile-audit）；源码审计：`docs/reviews/2026-12-27-redesign-ui-source.json`；覆盖率：`docs/reviews/2026-12-27-redesign-coverage.json`；六轴评分：`docs/reviews/2026-12-27-redesign-ui-rubric.json`（`judge-rubric --check` 通过，27/30）。
> 设计契约：`django/DESIGN.md`；所有截图均为 `UI_SNAPSHOT_WITH_CHAIN=1` 的真实「5 节点已生成」态（快照数据由 `seed_demo` + `render_ui_snapshots --with-chain` 生成）。

## 结论（Verdict）

**Ship（可交付）**：三把尺子 0 Blocker / 0 High / 0 Medium，六轴 27/30；方案台方向成立并把改造前 9780px（1440）/ 21331px（390）的案件页收敛到 **2937px / 4800px**（默认折叠已完成节点，最终简报置顶）。

- `ui-source-audit`：32 files / 12 rule groups，**0 high / 0 medium / 1 low**（`slop.hover-everything`，6 处；较基线 2 low 降 1，`a11y.no-dark-mode` 随暗色主题落地消失）。
- `design-audit`：13 页 × 6 视口 = 78 张，**0 high / 0 critical / 0 blocker**；工作台 9 页（login/home/case_list/case_detail/first_call/interview/rubric_list/case_detail_expanded/first_call_expanded）与 admin_login 全部 `{}` 0 findings；仅 admin_index 2 low、admin_case_list 3 low、admin_case_change 2 low（共 7 low，全部是 Unfold 管理后台沿用项，见「遗留问题」）。
- `mobile-audit`：13 页 × 5 张 = 65 张（安全区/键盘/200% 动态字号），**0 high / 0 medium**；工作台 9 页 + admin_login 全部 `{}`；admin_index/admin_case_list/admin_case_change 各 1 low（Unfold 侧栏窄屏推到页尾）。
- `ui_1280_guard`：`case_detail_expanded.html`、`first_call_expanded.html` 在 1280×720 下 `root=1280/1280`、`table-wrap=948/948`、`controls=60`、`minSelect=88px`、`minInput=256px`、`minH=44px`，无表内横向滚动。
- `ci-gate`：baseline 0 high / 0 medium / 2 low → current 0 high / 0 medium / 1 low（2 baseline findings gone），**No new findings**、**Nothing was removed from the page**。
- `wiring-inventory --compare`：before 26 files → after 28 files，**Nothing was lost**，32 new items（保留全部 data-*、HTMX、表单、判定表、社交检索钩子）。
- 工程回归：pytest 153 passed；ruff check/format、`manage.py check`、`makemigrations --check --dry-run` 全通过；`verify_django_skeleton_flow.sh` 20 checks PASS；`verify_firstcall_chain_flow.sh` 19 checks PASS。
- 看图迭代中修掉的问题：桌面 rail/chain-nav sticky 导致全页截图错位（改静态）；chip 节点名单字折行（改两行网格）；topbar 与内容宽度未对齐（加 `--content-max` 对齐）；节点 3 宽表被双列挤成每列 2–3 字（节点 2/3/4 桌面单列整行）；编号 M10/R10 折成 `M1/0`（首列 nowrap）；管理后台侧栏用户名显示 `None None`（模板覆盖改用 `username`）；移动端「导航」按钮独占一行（移入品牌行右侧）。

## 截图路径

design-audit（360/390/768/1024/1440/1920 六视口，全页截图；截图目录 `docs/reviews/2026-12-27-redesign-ui/`）：

- 登录：`docs/reviews/2026-12-27-redesign-ui/login/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/login/mobile-390.png`
- 工作台首页：`docs/reviews/2026-12-27-redesign-ui/home/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/home/mobile-390.png`
- 案件列表：`docs/reviews/2026-12-27-redesign-ui/case_list/desktop-1440.png`
- 评分表：`docs/reviews/2026-12-27-redesign-ui/rubric_list/desktop-1440.png`
- 面试流程（6 步次级入口）：`docs/reviews/2026-12-27-redesign-ui/interview/desktop-1440.png`
- 案件详情：`docs/reviews/2026-12-27-redesign-ui/case_detail/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/case_detail/mobile-390.png`、`docs/reviews/2026-12-27-redesign-ui/case_detail/wide-1920.png`
- 首轮沟通聚焦页：`docs/reviews/2026-12-27-redesign-ui/first_call/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/first_call/tablet-768.png`、`docs/reviews/2026-12-27-redesign-ui/first_call/mobile-390.png`
- 展开全部节点（`?expand=all`）：`docs/reviews/2026-12-27-redesign-ui/first_call_expanded/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/first_call_expanded/mobile-390.png`
- 管理后台：`docs/reviews/2026-12-27-redesign-ui/admin_login/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/admin_index/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/admin_index/mobile-390.png`、`docs/reviews/2026-12-27-redesign-ui/admin_case_list/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/admin_case_change/desktop-1440.png`

mobile-audit（安全区 / 键盘 / 200% 动态字号；截图目录 `docs/reviews/2026-12-27-redesign-mobile/`）：

- `docs/reviews/2026-12-27-redesign-mobile/first_call/mobile-390-safe-area.png`、`docs/reviews/2026-12-27-redesign-mobile/first_call/mobile-390-keyboard.png`、`docs/reviews/2026-12-27-redesign-mobile/first_call/mobile-390-dynamic-type.png`
- `docs/reviews/2026-12-27-redesign-mobile/case_detail/mobile-390-dynamic-type.png`、`docs/reviews/2026-12-27-redesign-mobile/login/landscape-844-safe-area.png`

## 六轴评分

评分表：`docs/reviews/2026-12-27-redesign-ui-rubric.json`（`judge-rubric --check`：**27/30**）。

| 轴 | 分数 | 证据 |
|---|---|---|
| Philosophy | 5/5 | 全站统一的「案卷台」：冷纸底 `#E9EBE6` + 纸面 `#FDFDFB`、墨色衬线标题（Newsreader + 宋体）、发丝线、墨蓝 accent；案件页收敛为「最终简报 + 可折叠案卷节点」，首页/列表/登录/管理后台沿用同一纸面与账本语言。 |
| Hierarchy | 5/5 | 1440 首屏落点：页面标题 → 5 节点 chip 索引（当前节点 accent 描边 + 深色序号）→ 双列「最终结果」（左摘要、右 8 条话术目录）；节点 1–4 默认折叠为一行摘要；390 顺序不变（标题→面包屑→2 列 chip 网格→最终简报→折叠节点→展开的节点 5），无横向滚动。 |
| Execution | 4/5 | 4px 间距基准、7 档字号阶梯（12/14/16/19/23/30/40px）、本地 woff2 字体、触控 ≥44px、`:focus-visible` 2px accent + 2px offset；节点 2/3/4 宽表占整行，1280 下 60 个判定控件完整；残留 admin 7 low 与源码 1 low。 |
| Specificity | 5/5 | 结构与版式只属于猎头首轮沟通：5 节点 IO 与「上游快照 → 下游过期」元信息、M1–M10/R1–R10 预判表、C1–C4 收尾必确认、8 节可锚定话术目录、案卷式折叠；C-DEMO-001、高级后端工程师(演示案件)、仅本人直接长在页面里。 |
| Restraint | 4/5 | 单一墨蓝 accent（`#1E3A5F`）承担当前节点、主按钮与链接；无渐变、无卡片阴影、无卡片上浮，仅浮层有阴影；状态色仅用于语义（已生成绿描边、过期/错误砖红）。管理后台通过 `COLORS`/`STYLES` 换成纸面+墨蓝，红色只留给删除动作。 |
| Variety | 4/5 | 登录纸面卡、首页衬线大数字统计、账本式表格、6 步进度轨、5-chip 索引 + 双列简报 + 可折叠节点（材料列表/8 列宽表/7 列判定表单/8 节话术）、Unfold 模块列表/表格/表单；节点 1–5 共用同一折叠壳但内部形状各不相同。 |

## 首屏落点

- 案件详情 / 首轮沟通（1440×900）：第一落点是页面标题「首轮深度沟通转化链路」；第二落点是 5 个节点 chip 排（第 5 个「结构化话术」带 accent 描边、深色序号与 `aria-current="step"`）；第三落点是最终结果区左列「沟通要点摘要」与右列「结构化话术」目录。节点 1–4 默认折叠为「序号 + 标题 + 已生成徽标 + 一行摘要 + 展开箭头」，节点 5 展开显示输入/输出两列。
- 登录页：第一落点是居中纸面卡顶部的 2px 墨蓝规则线 + 衬线「HRP 工作台 / 登录」标题，第二落点是唯一实心墨蓝主按钮「登录」。
- 工作台首页：第一落点是顶栏「工作台」+ 用户/团队/数据范围元信息，第二落点是两张粗顶线统计面板（可见案件 1 / 评分表版本 1），第三落点是「首轮深度沟通转化链路已接入」说明卡。
- 面试流程（次级入口）：第一落点是标题「面试流程（6 步 · 次级入口）」，第二落点是 6 步进度轨（第 2 步带 accent 边框与「当前」徽标），第三落点是步骤面板。
- 390 手机端：品牌行（HRP 工作台 + 导航同排，≤768px 折叠）→ 顶栏标题与用户元信息 → 面包屑 → 页面标题 → 5 个 chip 两列网格（最后一行含「展开全部节点」）→ 最终简报 → 折叠节点；无横向滚动，键盘弹起时聚焦字段自动滚入可见区，200% 字号在 `.table-wrap` 内滚动。
- 手机 390（mobile-audit）：安全区 47/34px 内无遮挡；200% 根字号（32px）下文字不被裁切、根文档 `scrollWidth=390`。

## accent 数量

- 强调色只有 **1 个色相**：墨蓝（`--color-accent: #1E3A5F`；暗色映射 `#A9C3DD`）。同一屏（案件详情/首轮沟通 1440）中 accent 着色元素 4 处：当前节点 chip 的描边与实心序号、「展开全部节点」链接、「面试流程（6 步）」次级入口、主按钮「重新生成…」；另有序号锚点/面包屑/话术目录的同色链接。它们属于 **1 组强调**（同一墨蓝，无第二强调色），其中实心填充只给主按钮与当前序号。
- 状态色只作语义：`--color-success`（已生成徽标，绿描边）与 `--color-danger`（过期/错误，砖红）；截图对应的全已生成态未触发 danger。管理后台删除按钮为唯一砖红实心破坏性动作。
- 无渐变、无 rest 阴影（仅浮层/弹层有阴影）、无第二强调色。

## 是否通用

**不通用**：界面骨架长在猎头首轮沟通方法论上——5 节点顺序（简历分析→网搜事实→动力/阻力分析→沟通要点→结构化话术）、每节点显式输入/输出与上游版本快照、M1–M10/R1–R10 预判表、C1–C4 收尾必确认、开场 30 秒不推职位等约束直接写进章节标题与表单结构，话术目录锚点指向节点 5 的 8 个子节。换成通用 CRM/后台后，「最终简报 + 案卷节点折叠 + 判定回填」的版式语义不成立。管理后台仍是 Unfold 的通用模块/表格/表单骨架（只统一了纸面/墨蓝/字族与规则线），但那是后台管理器的既有结构，不属于面向顾问的主界面叙事。

## 遗留问题

| 等级 | 来源 | 问题 | 处置 |
|---|---|---|---|
| low | ui-source-audit | `slop.hover-everything`：`:hover` 6 处（`workbench.css:62` `a:hover`、`:321` `.btn:hover`、`:346` `.btn--primary:hover` + `related_widget_wrapper.html` 中 Unfold 的 hover 工具类） | 均绑定可交互链接/按钮/Unfold 弹层操作；不新增第 4 条 CSS hover 规则，保留并在本报告登记理由 |
| low | design-audit（admin_index） | `touch-target-comfort`：65 个行内图标链接 24–43px（WCAG AA 24px 达标但 <44px）；`headings`：2 个 `<h1>` | Unfold 管理后台页面壳的既有结构（左侧模块表行图标 + 页头标题）；工作台 `:focus-visible`/44px 已覆盖，后台行内图标保留 Unfold 语义；记为 inherited mark |
| low | design-audit（admin_case_list） | `touch-target-comfort` 9 个；2 个 `<h1>`；`heading-order` h1→h3 | 同上，Unfold 列表页表格与页头结构沿用 |
| low | design-audit（admin_case_change） | `touch-target-comfort` 6 个；2 个 `<h1>` | 同上，Unfold 表单页结构沿用 |
| low | mobile-audit（admin_index / admin_case_list / admin_case_change） | 侧栏导航在 390px 被推到页尾（`nav.hidden-without-alternative` 低等级） | Unfold 后台侧栏本身即为响应式折叠到页尾；我们已覆盖用户菜单与关联对象弹层的 `role=menu`/键盘可达性，但未改 Unfold 侧栏骨架；记为 inherited mark |
| 人工（admin） | 管理后台 | 侧栏/首页模块分组标签中英混排且有重复语义（Callprep/Diagnosis/Firstcall… 与部分中文 app label），属于既有 app verbose_name 配置 | 属后台信息架构/模型 label 配置范畴，不在本次 UI 重设计内改动；flagged to user，建议后续统一 app verbose_name |
| — | 人工评审 | 节点 5 输入列为空（仅「重新生成」按钮与上游快照），视觉上左侧留白 | 有意保留 IO 契约与重新生成入口；默认折叠节点 1–4 后不影响首屏密度；可接受 |
| — | 人工评审 | 管理后台登录页按钮/输入为 Unfold 圆角原样（与工作台 2–4px 不完全一致） | 仅通过 `COLORS`/`STYLES`/`admin.css` 调色与规则线，不重写 Unfold 登录模板；不影响一致性判定 |

## What changed（改了什么）

- **方向**：A 案卷台（Dossier Desk）——`macro workbench`（左侧 rail + 主工作区，≤768px 折叠为品牌行 + 导航开关）、`style editorial`（纸面/墨色/发丝线/衬线标题/单一墨蓝）、`pairing news-public`（拉丁 Newsreader + Public Sans，中文宋体标题 + 系统无衬线正文，等宽仅给编号/代码）、`signature content-crossfade`（HTMX 局部换内容 280ms 淡入上移）。
- **Token / 字体**：重写 `django/hrp/static/workbench/css/tokens.css`（纸面/墨色/暗色 primitive + semantic、义 7 档字号 12/14/16/19/23/30/40px、间距 4px 基准、圆角 0/2/4/999、阴影 rest/raised/overlay、动效 instant/fast/base/slow、`--measure-note`），新增 `fonts.css` 与 4 个本地拉丁 woff2（`django/hrp/static/fonts/`）。
- **工作台样式**：重写 `workbench.css`——rail 与 chain-nav 改静态（消除全页截图 sticky 错位）；`chain-nav` 纸面框（无阴影/无粘性）；chip 两行网格（序号 + 状态徽标 / 单行节点名）；`<details>` 折叠节点与 `:not([open]) > .chain-node__body { display: none }`；节点 2/3/4 桌面单列整行（宽表可读）、节点 4 判定表首列/依据列 nowrap；`:focus-visible` 2px；暗色 `prefers-color-scheme` 映射全部 semantic token。
- **工作台模板**：`base.html`（本地字体、`color-scheme`、rail 品牌行 + 导航按钮、hash 自动展开 `<details>`、`visualViewport` 聚焦滚动、htmx settle delay 280ms）、`login.html`（顶部 2px accent 规则线 + 衬线 40px/30px 标题 + 衬线 23px 品牌）、`_firstcall_chain.html`（折叠节点 `<details>`、最终简报摘要 + 8 条锚点目录、节点 5 子节 id、`?expand=all` 展开/收起链接、保留全部 data-*/HTMX/判定表/社交检索钩子）、`case_list.html`（`案件列表` 面板标题 + `可见案件列表` caption）、`rubric_list.html`（`评分表版本` 面板标题 + 每个版本 `维度明细` 段落）。
- **管理后台**：`django/config/settings/base.py` 的 `UNFOLD` 增加 `SITE_SUBHEADER`、`COLORS`（base/primary 纸面+墨蓝）、`STYLES`（注入 `workbench/css/admin.css`）；新增 `admin.css`（字体/纸面/墨蓝/焦点 ring/`.bg-red-600` 砖红 hex/登录卡 safe-area/移动端 44px 触控与 200% 字号防溢出/搜索过滤行换行）；模板覆盖 `hrp/templates/unfold/helpers/navigation_user.html` 与 `widgets/related_widget_wrapper.html`（Unfold 0.113.0，仅项目级覆盖不改 Unfold 源码：用户菜单/关联对象弹层由 `<nav>` 改 `role="menu"` + 键盘可达 + 用户卡显示 `username`、头像首字母内联改取 `username`，修复 `None None` / 头像误显 `N`）。
- **视图/快照/脚本**：`workbench/views.py` 增加 `open_node`/`expand_all`；`render_ui_snapshots` 增加 `--admin-username`、`interview`、`rubric_list`、`case_detail_expanded`、`first_call_expanded` 与 4 个 admin 快照；新增 `scripts/ui_snapshot_server.py`（快照 + Django staticfiles 同源静态服务，带 CORS/charset/`/admin/jsi18n/` 桩）；`verify_django_ui_audit.sh` 改同源快照服务、13 页默认、`--url` 审计与 1280 展开快照；`ui_1280_guard.mjs` 支持 `--url`/`--file`；`test_render_ui_snapshots.py` 覆盖 13 页与 manifest。
- **未触碰**：旧 `backend/`、`frontend/`、旧 Docker；未新增 Django 第三方依赖；未引入前端构建链；未改业务文案与事实（新增结构性文案见下）。
- **设计文档**：`django/DESIGN.md` 更新契约、token 表、折叠规则、验收方式；`docs/decisions.md` 追加 D22。

## The contract（设计契约）

- **Subject**：HRP 猎头 AI 辅导工作台——顾问把候选人材料、网搜事实、动力/阻力分析、沟通要点与话术，按 5 节点链路整理成一页电话前作战简报。
- **方向**：`macro workbench` · `style editorial` · `pairing news-public` · `signature content-crossfade` · density regular（表格/判定区保持高密度）。
- **Palette**：`bg #E9EBE6` · `surface #FDFDFB` · `text #1B1D1A` · `muted #555B53` · `accent #1E3A5F` · `border #D5D7D0`（冷纸灰底 + 墨蓝，避开奶油+陶土组合）。
- **Type**：display `"Newsreader","Songti SC",serif`；text `"Public Sans",system-ui,"PingFang SC",sans-serif`；等宽 `IBM Plex Mono`；阶 `12 / 14 / 16 / 19 / 23 / 30 / 40px`（0.75/0.875/1/1.1875/1.4375/1.875/2.5rem，非 Tailwind 1.25 默认序列）；行高 1.75/1.45/1.2。
- **Radius**：`0 / 2px / 4px / 999px`；**Elevation**：rest none · raised `0 1px 2px rgba(27,29,26,.06)` · overlay 双层墨色阴影；**Spacing**：4px 基准 `0.25/0.5/0.75/1/1.5/2/3/4rem`。
- **Motion**：instant 0 / fast 120 / base 200 / slow 280ms；唯一编排时刻 = `content-crossfade`（`#step-panel.htmx-settling` 与 `#social-search-results.htmx-settling` 的 opacity 0→1 + translateY 4px→0，`prefers-reduced-motion` 下不启用）。
- **Signature**：HTMX 内容交接淡入（content-crossfade）+ 首轮沟通 5 节点案卷链路（折叠已完成节点、最终简报置顶、节点 5 保留话术正文）。
- **Measure**：默认折叠案卷页 ≤3500px@1440 / ≤7000px@390（实测 2937 / 4800）；`surface` 与 `bg` OKLCH ΔL ≥ 0.05（0.056）；正文/次要文字对比度 ≥4.5:1（亮色 text 16.7 / muted 6.9 / accent 11.3；暗色 14.7 / 6.6 / 9.5）；正文行宽 ≤38rem；所有字号走 `--text-*`；每屏 accent ≤1 组强调；控件触控 ≥44px、focus-visible 2px；390/1280/1440 无横向滚动；1280 判定表 select ≥5.5rem、input ≥16rem、高 ≥44px；三把尺子 0 high/0 medium；ci-gate 无新增、wiring 无丢失。

## What was verified（已验证）

- **源码审计**（`ui-source-audit`）：`node "$UI/ui-source-audit.mjs" django --out docs/reviews/2026-12-27-redesign-ui-source.json --max 200` → 32 files，12 rule groups，0 skipped tests，0 high / 0 medium / 1 low。`docs/reviews/2026-12-27-redesign-ui-source.md` 已落盘。
- **运行时审计**（`design-audit`，13 页 × 6 视口）：`UI_SNAPSHOT_WITH_CHAIN=1 bash scripts/verify_django_ui_audit.sh design` → 78 张，0 high/critical/blocker；工作台 9 页与 admin_login 0 findings；admin 仅 7 low。
- **移动端审计**（`mobile-audit`，13 页）：`UI_SNAPSHOT_WITH_CHAIN=1 bash scripts/verify_django_ui_audit.sh mobile` → 65 张，0 high/medium；工作台 9 页 + admin_login 0 findings；admin 3 页各 1 low（Unfold 侧栏）。
- **1280 守卫**：`bash scripts/verify_django_ui_audit.sh 1280` → 2 页 PASS（`root=1280/1280, wrap=948/948, controls=60, minSelect=88px, minInput=256px, minH=44px`）。
- **门禁与保线**：`ci-gate.mjs --root django --baseline docs/reviews/2026-12-27-redesign-baseline.json` → 0 新增、0 删除、2 baseline gone；`wiring-inventory.mjs --compare docs/reviews/2026-12-27-redesign-baseline.wiring.json --root django` → Nothing was lost（32 new items）。
- **覆盖率**：`verification-coverage.mjs --project . --out docs/reviews/2026-12-27-redesign-coverage.json --md` → 源审计 68/68（组级）、运行时 36/42（逐条）、移动端 11/11（逐条）；扫描 52 份 JSON 报告（其中 27 份为本次 2026-12-27-redesign）、5 个自造验证脚本仅记弱证据（不计入已验证）。
- **工程回归**：`uv run pytest -q` → 153 passed；`ruff check --no-fix .` → All checks passed；`ruff format --check .` → 103 files formatted；`manage.py check` → no issues；`makemigrations --check --dry-run` → No changes detected；`verify_django_skeleton_flow.sh` → 20 checks PASS；`verify_firstcall_chain_flow.sh` → 19 checks PASS。
- **看图（已实际打开查看，非仅审计报告）**：本次逐张打开的截图是 `docs/reviews/2026-12-27-redesign-ui/login/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/login/mobile-390.png`、`docs/reviews/2026-12-27-redesign-ui/home/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/home/mobile-390.png`、`docs/reviews/2026-12-27-redesign-ui/case_list/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/rubric_list/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/interview/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/first_call/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/first_call/tablet-768.png`、`docs/reviews/2026-12-27-redesign-ui/first_call/mobile-390.png`、`docs/reviews/2026-12-27-redesign-ui/case_detail/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/case_detail/mobile-390.png`、`docs/reviews/2026-12-27-redesign-ui/case_detail/wide-1920.png`、`docs/reviews/2026-12-27-redesign-ui/first_call_expanded/desktop-1440.png`（打开其节点 2/3/4 局部裁剪）、`docs/reviews/2026-12-27-redesign-ui/admin_login/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/admin_index/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/admin_index/mobile-390.png`、`docs/reviews/2026-12-27-redesign-ui/admin_case_list/desktop-1440.png`、`docs/reviews/2026-12-27-redesign-ui/admin_case_change/desktop-1440.png`（头像修正后复看），以及 mobile-audit 的 `docs/reviews/2026-12-27-redesign-mobile/first_call/mobile-390-safe-area.png` 与 `docs/reviews/2026-12-27-redesign-mobile/first_call/mobile-390-dynamic-type.png`；另用 Playwright 以 `colorScheme: dark` 截图查看了 `first_call` 与 `login` 暗色。其余视口截图（360/1024/部分 768、`case_detail_expanded`、`first_call_expanded` 的 mobile-390、其余 mobile-audit 场景）未逐张人工打开，由 design-audit/mobile-audit 生成并写入 `report.json` 与上文 coverage 块，未作为人工打分依据。
- **截图看到的好坏**：1440 下左侧 rail 与内容区分离、topbar 与内容左右对齐；案件页默认高度 2937px（390 为 4800px，基线 9780/21331），展开全部节点 9604px（390 为 23243px）；1440 与 768 下 5 个 chip 排布稳定；节点 3 宽表 8 列在 1440 单列整行后可读、M10/R10 不折行；1280 判定表控件完整（1280 守卫实测）；暗色下正文对比清晰、焦点环可见。390 视口无横向滚动由 mobile-audit 横向溢出检查 0 findings 与 390 截图共同确认。

## What was not verified（未验证）

- **真机/读屏**：真实 iPhone 安全区（47/34px）、软键盘、200% 动态字号、读屏朗读与键盘 Tab 顺序仅经 Chromium CDP 模拟与静态检查，未在真机/读屏软件上人工走查；也未在真机验证 `prefers-reduced-motion` 开启动效归零。
- **管理后台暗色**：Unfold 后台自有暗色切换（localStorage 主题开关）未截图走查，也未跑暗色对比度审计；已验证的暗色仅为工作台 `prefers-color-scheme: dark` 的 `first_call` 与 `login` 截图。
- **真实 LLM 网关**：截图使用 `seed_demo` + `FakeLLMClient` 的确定性输出；真实 `HRP_LLM_BASE_URL` 兼容网关返回的文本渲染未纳入截图（HTTP 适配器由 `verify_firstcall_chain_flow.sh` 的 mock 网关验证）。
- **HTMX 动效实况**：`content-crossfade`（面试 6 步切换、社交平台检索结果局部替换）未以多帧截图/录屏验证动画中间态；HTTP 片段与 `htmx-settling` CSS 规则已由测试与代码覆盖。
- **管理后台交互弹层**：用户菜单与关联对象弹层的键盘/Menu 语义由模板与代码检查覆盖，未用浏览器自动化实际点击展开/截图。
- **社交平台检索真实结果**：Maigret 真实网络检索结果及候选列表 UI 未纳入本次快照截图（由 `test_firstcall_social_search.py` 与金路径脚本的桩验证）。

## The coverage（覆盖块）

- **design-audit**（13 页 `report.json`，每页 `coverage`）：`viewports` = 6 个（mobile-360 360×800、mobile-390 390×844、tablet-768 768×1024、laptop-1024 1024×768、desktop-1440 1440×900、wide-1920 1920×1080）；`checksRun` = 36 条规则；`skipped` = `[]`。
- **mobile-audit**（13 页 `report.json`）：`viewports` = 2（mobile-390 390×844、landscape-844 844×390）；`scenarios` = 6（mobile-390 safe-area 顶部 47/底部 34；keyboard-ios 336；keyboard-resize 336/layout 508；dynamic-type rootFontPx 32；landscape-844 safe-area 21/47/47；landscape-844 dynamic-type 32）；`checksRun` = 11；`skipped` = `["keyboard scenarios (landscape-844 is too short to host a keyboard)"]`。
- **ui-source-audit**：`filesScanned` 32，`coverage.ruleGroups` 12 组，0 skipped test files；`counts` = `{high:0, medium:0, low:1, waived:0, skipped:0}`。
- **verification-coverage.mjs**（落盘 `docs/reviews/2026-12-27-redesign-coverage.json`）：「源审计 68/68 个维度由尺子实测（组级）；运行时审计 36/42 个维度由尺子实测（逐条）；移动端审计 11/11 个维度由尺子实测（逐条）」。工具的代表性 `rulerReport` 字段因扫描顺序指向 `2026-12-26-django-rebuild-*` 的报告，但 `reports` 列表 52 份中包含本次 27 份 2026-12-27-redesign 报告；未覆盖的运行时 6 个维度按工具口径不计入「已验证」。

## Inherited marks（旧页沿用/遗留）

- **保留**：字段前缀粗体（`<strong>候选人速览：</strong>`、`<strong>职业问题类型：</strong>`、`<strong>本次通话目标：</strong>`）与状态词（已生成/待生成/未生成/已过期）——承担扫读功能，改成标签徽标后保留粗体前缀。
- **保留**：登录页与空态里 `<code>uv run python manage.py seed_demo</code>` 等命令片段（等宽字体 + 纸面底 + 发丝边框），未改写命令本身。
- **保留并延伸**：6 步进度轨仍保留在 `/interview/`（当前步 accent 边框 + 「当前」徽标 + `aria-current="step"`），同一强调语言延伸到首轮沟通 5 节点 chip（墨蓝描边 + 实心序号 + `aria-current="step"`）；旧 `enterprise-dense` 的卡片阴影/上浮 hover 未沿用。
- **保留**：管理后台沿用 Unfold 的模块分组图标、行内 changelink/addlink 图标与标题层级（未重写其结构）；`related_widget_wrapper.html` 保留 Unfold 的 hover 工具类作为唯一非 CSS 的 hover 来源。
- **flagged to user**：管理后台侧栏/首页的 app 分组标签中英混排（Callprep/Diagnosis/… 与 中文 label）来自既有模型 `verbose_name`/app label 配置，属后台信息架构；未在本次 UI 重设计中改配置，见遗留问题。

## Copy we authored（新增文案，待产品签字）

以下为用户未提供、本次重设计新增的界面文案（仅结构性提示与无障碍标签，未改业务事实与数据）：

- `案件列表`（案件页表格面板标题）、`可见案件列表`（表格 caption）
- `评分表版本`（评分表页面板标题）、`评分表版本列表`（caption）、`维度明细：`、`暂无维度`
- `展开全部节点`、`收起全部节点`（`?expand=all` 切换链接）
- `完整话术正文见节点 5「结构化话术」；点击条目会展开并定位到对应段落。`（最终简报右列说明）
- `用户菜单`（Unfold 用户菜单 `role="menu"` 的 `aria-label`）
- `关联对象操作`（Unfold 关联对象弹层 `role="menu"` 的 `aria-label`）

## What's working（值得保留）

- **最终简报 + 折叠节点**：把「通话时照念的摘要/话术目录」置顶、把 5 个节点的 IO 契约折叠为一行摘要，案件页从 9780px 收到 2937px，且所有 data-* 钩子与锚点展开逻辑保留。
- **5-chip 案卷索引**：序号 + 单行节点名 + 状态徽标两行网格，当前节点墨蓝描边 + 实心序号 + `aria-current`，390 端两列不溢出。
- **纸面/墨色/衬线体系**：Newsreader + 宋体标题、Public Sans + 系统中无衬线正文、IBM Plex Mono 编号，冷纸底 + 墨蓝 accent 与 Unfold 后台统一；已含暗色 semantic 映射。
- **宽表整行**：节点 2/3/4 在桌面独占整行，节点 3 的 10×8 动力/阻力表与节点 4 的 20×3 判定控件在 1280/1440 下都可读、可操作。
- **零新增依赖**：无前端构建链、无第三方依赖，本地 woff2 字体 + 手写 CSS + 现有 Unfold htmx/alpine；旧栈未受影响。

## Could not verify

- 上述「What was not verified」全部条目（真机/读屏、管理后台暗色、真实 LLM 网关文本、HTMX 动画中间帧、后台弹层实际点击、Maigret 真实结果 UI）。
- 用户本人浏览器（`localhost:8000`）中的实时会话与表单提交后的真实重定向画面未纳入快照截图；以金路径脚本的 HTTP 流程与隔离快照为准。
