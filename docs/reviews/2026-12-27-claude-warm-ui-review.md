---
status: current
date: 2026-12-27
stage_target: deliverable
contract_id: 62
project_id: 103
---

# 视觉评审报告：Claude 暖色视觉修订（工作台 + 管理后台）· 2026-12-27

> 评审人：主会话（self，按 ui-design Gate 3 看截图打分）；人工验收独立性：待用户本人验收。
> 方向：沿用 **A 案卷台（Dossier Desk）** 信息架构（`macro workbench` + `pairing news-public` + `signature content-crossfade`），视觉层按用户 brief 改为 **warm-tactile · Claude 官网暖奶油 + 陶土配色**（`.design-log.json` 第二条 build 已记录 `style=warm-tactile` 并 `--accept-overlap`）。
> 证据目录：`docs/reviews/2026-12-27-claude-warm-ui/`（亮色 design-audit 13 页 × 6 视口 = 78 张）、`docs/reviews/2026-12-27-claude-warm-dark/`（暗色 design-audit 13 页 × 6 视口 = 78 张 + `probe.json`）与 `docs/reviews/2026-12-27-claude-warm-mobile/`（13 页 × 5 张 = 65 张 mobile-audit）；源码审计：`docs/reviews/2026-12-27-claude-warm-ui-source.json`；基线：`docs/reviews/2026-12-27-claude-warm-baseline.json`；覆盖率：`docs/reviews/2026-12-27-claude-warm-coverage.json`；六轴评分：`docs/reviews/2026-12-27-claude-warm-ui-rubric.json`（`judge-rubric --check` 通过，27/30）。
> 设计契约：`django/DESIGN.md`（A 案卷台 · Claude 暖色修订）；所有截图均为 `UI_SNAPSHOT_WITH_CHAIN=1` 的真实「5 节点已生成」态。
> Tell concern：配色按用户指定借用 Claude 官网的奶油 + 陶土组合，命中 `cream-terracotta-stack` tell；这是用户 brief 的明确要求，结构/排版/信息架构仍为项目自有。已在 `django/DESIGN.md` 与本节记录。

## 结论（Verdict）

**Ship（可交付）**：三把尺子与亮/暗两套 design-audit 均 0 Blocker / 0 High / 0 Medium，六轴 27/30；视觉层从冷墨绿硬角改为奶油底 + 白纸圆角卡 + 墨字 + 陶土强调，表格列组收敛后更易读，信息架构与全部业务钩子保持不变。默认案件页高度 **3102px（1440）/ 5041px（390）**（契约上限 ≤3500 / ≤7000；桌面与上一版持平，390 增加 66px 来自移动端顶部主题切换栏；较 redesign 版 2937/4800 略高，来自卡片圆角内边距与合并表头的子标签行高）。

- `ui-source-audit`：35 files / 12 rule groups，**0 high / 0 medium / 1 low**（`slop.hover-everything` 6 处，与基线持平）。
- `design-audit`：13 页 × 6 视口 = 78 张，**0 high / 0 critical / 0 blocker / 0 medium**；工作台 9 页（login/home/case_list/case_detail/first_call/interview/rubric_list/case_detail_expanded/first_call_expanded）与 admin_login 全部 `{}` 0 findings；仅 admin_index 2 low、admin_case_list 3 low、admin_case_change 2 low（共 7 low，全部为 Unfold 管理后台沿用项）；上一版 `card-kit` low 在 flatten 普通 li 后消失。
- `mobile-audit`：13 页 × 5 张 = 65 张（安全区/键盘/200% 动态字号），**0 high / 0 medium**；工作台 9 页 + admin_login 全部 `{}`；admin_index/admin_case_list/admin_case_change 各 1 low（Unfold 侧栏窄屏推到页尾）。
- `dark`（暗色模式，13 页 × 6 视口 = 78 张 + probe 26 checks）：`verify_django_ui_audit.sh dark` 以 Chromium `colorScheme: 'dark'` 实测——工作台 9 页 `prefers-color-scheme: dark` 生效且 `body` 背景 `rgb(26,25,24)`、`--color-accent` 解析为 `#e08a6b`；管理后台 4 页均挂上 `html.dark` 且 `body` 背景 `rgb(26,25,24)`、`--hrp-admin-paper` 为 `#262624`。暗色 design-audit **0 high / 0 critical / 0 blocker / 0 medium**；工作台 9 页 + admin_login `{}`，admin_index 2 low、admin_case_list 3 low、admin_case_change 2 low（与亮色相同的 7 条 Unfold 沿用 low）。
- `ui_1280_guard`：`case_detail_expanded.html`、`first_call_expanded.html` 在 1280×720 下 `root=1280/1280`、`table-wrap=932/932`、`controls=60`、`minSelect=88px`、`minInput=256px`、`minH=32px`（判定表控件桌面紧凑高 `--control-compact-size: 2rem`；触屏粗指针回到 44px），无表内横向滚动。
- `ci-gate`：baseline 0 high / 0 medium / 1 low → current 0 high / 0 medium / 1 low，**No new findings**、**Nothing was removed from the page**。
- `wiring-inventory --compare`：before 28 files → after 31 files（新增 `_theme_init.html` / `_theme_switch.html` / `theme.js` 相关项），**Nothing was lost**。
- 工程回归：pytest 154 passed（含新增主题切换渲染测试）；ruff check/format、`manage.py check`、`makemigrations --check --dry-run` 全通过；`verify_django_skeleton_flow.sh` 20 checks PASS；`verify_firstcall_chain_flow.sh` 19 checks PASS。
- 看图迭代中修掉的问题：`system.hue-collision` medium（`--color-brand` 与 accent 同相，改名 `--color-logomark`）；`radius.outlier` low（admin.css 直接写 `10px` 圆角，改走 `--hrp-admin-radius-sm`）；admin_index 对比度 high（Unfold base 400/500/600 调深为 `#6b6a65/#5e5d59/#4d4c48`）；danger-soft 改 4% 混色保 AA；移动端 `shell` 行高改 `auto 1fr` 消除 rail 空白拉伸；列表页/评分表在 ≤48rem 改为 `data-label` 字段行卡片，并给堆叠表格 `td` 加 `justify-items: start` 让「打开案件」与其它值左对齐；节点 2 输入列限制 `--measure-prose`；**暗色迭代**修掉管理后台 4 类对比度 high：`a.addlink.border` 与暗色 `on-accent`（保持纸白压在 primary-600 `#a84a2e` 上，5.4:1）、删除按钮 `.bg-red-600`（暗色底改 `#b3403a` 配白字 5.66:1）、Unfold `dark:text-primary-500` 登录标题/返回链接（提到 `#e08a6b`）、`viewlink`/`text-icon`/`text-icon-action`/`dark:text-base-500` 图标（提到 `#b0aea5`）、批量操作栏 `.group.primary .material-symbols-outlined.absolute` 箭头（保持纸白）。

## 截图路径

design-audit（360/390/768/1024/1440/1920 六视口，全页截图；截图目录 `docs/reviews/2026-12-27-claude-warm-ui/`）：

- 登录：`docs/reviews/2026-12-27-claude-warm-ui/login/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/login/mobile-390.png`
- 工作台首页：`docs/reviews/2026-12-27-claude-warm-ui/home/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/home/mobile-390.png`
- 案件列表：`docs/reviews/2026-12-27-claude-warm-ui/case_list/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/case_list/mobile-390.png`
- 评分表：`docs/reviews/2026-12-27-claude-warm-ui/rubric_list/desktop-1440.png`
- 面试流程（6 步次级入口）：`docs/reviews/2026-12-27-claude-warm-ui/interview/desktop-1440.png`
- 案件详情：`docs/reviews/2026-12-27-claude-warm-ui/case_detail/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/case_detail/mobile-390.png`、`docs/reviews/2026-12-27-claude-warm-ui/case_detail/wide-1920.png`
- 首轮沟通聚焦页：`docs/reviews/2026-12-27-claude-warm-ui/first_call/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/first_call/tablet-768.png`、`docs/reviews/2026-12-27-claude-warm-ui/first_call/mobile-390.png`
- 展开全部节点（`?expand=all`）：`docs/reviews/2026-12-27-claude-warm-ui/first_call_expanded/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/first_call_expanded/mobile-390.png`
- 管理后台：`docs/reviews/2026-12-27-claude-warm-ui/admin_login/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/admin_index/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/admin_index/mobile-390.png`、`docs/reviews/2026-12-27-claude-warm-ui/admin_case_list/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/admin_case_change/desktop-1440.png`

mobile-audit（安全区 / 键盘 / 200% 动态字号；截图目录 `docs/reviews/2026-12-27-claude-warm-mobile/`）：

- `docs/reviews/2026-12-27-claude-warm-mobile/first_call/mobile-390-safe-area.png`、`docs/reviews/2026-12-27-claude-warm-mobile/first_call/mobile-390-keyboard.png`、`docs/reviews/2026-12-27-claude-warm-mobile/first_call/mobile-390-dynamic-type.png`
- `docs/reviews/2026-12-27-claude-warm-mobile/case_list/mobile-390-dynamic-type.png`、`docs/reviews/2026-12-27-claude-warm-mobile/case_detail/mobile-390-dynamic-type.png`、`docs/reviews/2026-12-27-claude-warm-mobile/first_call_expanded/mobile-390-dynamic-type.png`

dark design-audit（Chromium `colorScheme: 'dark'`，360/390/768/1024/1440/1920 六视口，全页截图；截图目录 `docs/reviews/2026-12-27-claude-warm-dark/`）：

- 工作台登录：`docs/reviews/2026-12-27-claude-warm-dark/login/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-dark/login/mobile-390.png`
- 案件详情暗色：`docs/reviews/2026-12-27-claude-warm-dark/case_detail/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-dark/case_detail/mobile-390.png`
- 首轮沟通暗色：`docs/reviews/2026-12-27-claude-warm-dark/first_call/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-dark/first_call/mobile-390.png`
- 展开全部节点暗色：`docs/reviews/2026-12-27-claude-warm-dark/first_call_expanded/desktop-1440.png`
- 管理后台暗色：`docs/reviews/2026-12-27-claude-warm-dark/admin_login/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-dark/admin_login/mobile-390.png`、`docs/reviews/2026-12-27-claude-warm-dark/admin_index/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-dark/admin_case_list/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-dark/admin_case_list/mobile-390.png`、`docs/reviews/2026-12-27-claude-warm-dark/admin_case_change/desktop-1440.png`

## 六轴评分

评分表：`docs/reviews/2026-12-27-claude-warm-ui-rubric.json`（`judge-rubric --check`：**27/30**）。

| 轴 | 分数 | 证据 |
|---|---|---|
| Philosophy | 5/5 | 统一的「Claude 暖色纸面案卷台」：奶油底 `#F0EEE6` + 白纸面板（24/16/10px 圆角 + 暖棕双层阴影）+ 墨色衬线标题 + 陶土 logomark/accent + 墨色药丸主按钮；登录卡、列表、5 节点链路与 Unfold 管理后台用同一套纸面、圆角、阴影与陶土强调。 |
| Hierarchy | 5/5 | 1440 首屏顺序：页面标题 → 5 节点 chip 索引（当前节点 accent-soft 底 + 陶土描边 + 实心序号）→ 暖白 raised 最终简报卡（左摘要 / 右 8 条话术目录）→ 折叠节点 1–4 → 节点 5 正文；390 顺序不变（品牌行→顶栏→面包屑→标题→两列 chip→最终简报→折叠节点），表格列组收敛后首屏更轻。 |
| Execution | 4/5 | 4px 间距基准、7 档字号（12/14/16/19/23/30/40px）、圆角梯队 4/6/10/16/24/999 与暖棕阴影在各页一致；1280 守卫 `select≥88px`/`input≥256px`/高 `≥32px`（2rem，触屏仍 44px）全通过；判定表 select/input 在桌面细指针下为 32px 高、14px 字号、6px 圆角，与 14px 表格正文同比例；残留管理后台 7 条 low（行内图标触控舒适度/重复 h1/标题跳级）与源码 1 条 hover low；390 200% 字号下页头品牌字与移动端堆叠表格的编号换行偏碎（未溢出）。 |
| Specificity | 5/5 | 版式与词汇仍只属于猎头首轮沟通：5 节点输入/输出与「上游快照 → 下游过期」元信息、合并列组后的 M1–M10/R1–R10 预判与试探表、C1–C4 收尾必确认、8 节可锚定话术目录与「命中动力 0，命中阻力 0」摘要；配色借自 Claude 官网，但结构语义不可平移到通用产品。 |
| Restraint | 4/5 | 单一陶土强调色相（`#A84A2E`，暗色 `#E08A6B`）只落在 logomark、当前导航/当前步骤/chip、链接与少量描边；主按钮改为墨色 `#141413` 药丸，避免大面积色块；状态绿/红只做语义（已生成徽标、错误/删除），无渐变，未新增 hover 规则；阴影用统一的 warm-tactile rest/raised 两档。 |
| Variety | 4/5 | 形状有变化：居中登录卡、首页统计面板、列表页字段行卡片、6 步进度轨、5-chip 索引 + 双列简报 + 可折叠节点（材料列表 / 5 列事实表 / 4 列动力阻力表 / 5 列判定表 / 话术子节）；节点 1–5 共用同一折叠壳，但内部表格列组与密度各自不同。 |

## 首屏落点

- 案件详情 / 首轮沟通（1440×900）：第一落点是页面标题「首轮深度沟通转化链路」；第二落点是 5 个节点 chip 排（第 5 个「结构化话术」为 accent-soft 底 + 陶土描边 + 实心陶土序号 + `aria-current="step"`）；第三落点是暖白 raised 最终结果卡（左「沟通要点摘要」、右「结构化话术」8 条目录，目录行改为浅底圆角行）。节点 1–4 默认折叠为白色圆角行；节点 5 展开显示输入/输出两列。
- 登录页：第一落点是居中白纸卡（24px 圆角 + raised 阴影）里的衬线「HRP 工作台 / 登录」标题，第二落点是唯一墨色药丸主按钮「登录」。
- 工作台首页：第一落点是顶栏「工作台」+ 用户/团队/数据范围胶囊标签；第二落点是两张白色统计面板（可见案件 1 / 评分表版本 1）；第三落点是说明面板。
- 桌面侧栏主题切换（1440×900）：`.rail > .theme-switch` 以 `position: sticky; inset-block-end: var(--space-4)` 常驻视口底部（实测 y 830–884，首页 822–876）；长页面（`/cases/1/`、`/cases/1/first-call/` 文档高 6824px）在 scrollY=0 与 scrollY=1500 均可见，右边界 215px 不越入 `.main`（232px）。
- 面试流程（次级入口）：第一落点是标题「面试流程（6 步 · 次级入口）」，第二落点是 6 步进度轨（当前步 accent-soft 底 + 陶土描边 + 「当前」徽标），第三落点是步骤面板。
- 390 手机端：品牌行（陶土圆形 HR logomark + HRP 工作台 + 圆角「导航」按钮）→ 主题切换「浅色 / 深色 / 跟随系统」→ 顶栏标题与用户胶囊 → 面包屑 → 页面标题 → 5 个 chip 两列网格 → 最终简报 → 折叠节点；列表页/评分表改为字段行卡片（编号 / 案件名称 / 阶段 / 负责人 / 操作）；无横向滚动。
- 手机 390（mobile-audit）：安全区 47/34px 内无遮挡；200% 根字号（32px）下文字不被裁切、根文档 `scrollWidth=390`。
- 暗色（Chromium `colorScheme: dark`，1440 与 390）：落点顺序与亮色完全一致；背景 `#1a1918`、面板 `#262624`、主按钮翻转为浅色药丸 `#faf9f5` 配深字、accent 提亮为 `#e08a6b`；管理后台登录卡/侧栏/表格/表单在 `html.dark` 下为深灰面 + 陶土按钮/链接，删除按钮为深砖红配白字。

## accent 数量

- 强调色只有 **1 个色相**：陶土 clay（`--color-accent: #A84A2E`；暗色映射 `#E08A6B`）。同一屏（案件详情 1440）可见 accent 着色约 5 组：陶土圆形 logomark、左侧 rail 当前导航项（accent 字 + accent-soft 底）、面包屑链接、「展开全部节点」链接、当前第 5 节点 chip（accent-soft 底 + 陶土描边 + 实心陶土序号）；它们属于同一组强调。实心陶土填充只给 logomark 与当前步骤序号；主按钮「重新生成结构化话术」为墨色 `#141413` 药丸，不计入 accent。
- 状态色只作语义：`--color-success`（已生成徽标，绿描边 `#2E6B4B`）与 `--color-danger`（过期/错误，砖红 `#BF4D43` 4% 混底）；截图对应的全已生成态未触发 danger。管理后台主操作按钮与激活侧栏项使用同一陶土色系，删除按钮保持唯一砖红实心破坏性动作。
- 无渐变；阴影只有 rest / raised 两档暖棕双层阴影（浮层沿用 overlay），不再是零阴影硬角。

## 是否通用

**结构不通用，配色可通用**：界面骨架仍长在猎头首轮沟通方法论上——5 节点顺序（简历分析→网搜事实→动力/阻力分析→沟通要点→结构化话术）、每节点显式输入/输出与上游版本快照、合并列组后的 M1–M10/R1–R10 预判表、C1–C4 收尾必确认、话术目录锚点指向节点 5 的 8 个子节。配色与圆角语言按用户 brief 借用 Claude 官网（奶油底 + 陶土 + 墨色药丸 + 大圆角），换一个主题这套配色本身仍成立；因此「配色通用、结构与词汇专用」。管理后台仍是 Unfold 的通用模块/表格/表单骨架，只统一了纸面、圆角、阴影与陶土主色。

## 遗留问题

| 等级 | 来源 | 问题 | 处置 |
|---|---|---|---|
| low | ui-source-audit | `slop.hover-everything`：`:hover` 6 处（`workbench.css` 的 `a:hover`、`.btn:hover`、`.btn--primary:hover` + Unfold 模板的 hover 工具类） | 均绑定可交互链接/按钮/Unfold 弹层操作；本轮未新增 hover 规则，保留并登记理由 |
| low | design-audit（admin_index） | `touch-target-comfort`：65 个行内图标 24–43px；`headings`：2 个 `<h1>` | Unfold 管理后台页面壳既有结构；工作台 `:focus-visible`/44px 已覆盖，记为 inherited mark |
| low | design-audit（admin_case_list） | `touch-target-comfort` 9 个；2 个 `<h1>`；`heading-order` h1→h3 | 同上，Unfold 列表页结构沿用 |
| low | design-audit（admin_case_change） | `touch-target-comfort` 6 个；2 个 `<h1>` | 同上，Unfold 表单页结构沿用 |
| low | mobile-audit（admin_index / admin_case_list / admin_case_change） | 侧栏导航在 390px 被推到页尾（`nav.hidden-without-alternative`） | Unfold 后台侧栏本身即为响应式折叠到页尾；未改 Unfold 侧栏骨架，记为 inherited mark |
| 人工（admin） | 管理后台 | 侧栏/首页模块分组标签中英混排且有重复语义（Callprep/Diagnosis/Firstcall… 与部分中文 app label）；管理后台登录页 Unfold 英文提示未改 | 既有 app verbose_name 与 Unfold 模板文案；不在本次视觉修订范围内，flagged to user |
| 已补（暗色） | 工作台 + 管理后台 | 暗色 semantic token / `html.dark` 覆盖已由 `dark` 子命令实测：probe 26/26、13 页 × 6 视口 design-audit 0 high/medium，工作台 9 页 + admin_login `{}`，admin 三页仅与亮色相同的 7 条 Unfold 沿用 low | 已修复暗色对比度 high 并登记；工作台新增「浅色 / 深色 / 跟随系统」手动切换并已用 Playwright 实测，暗色仍未在真机与系统外观动画下走查（见未验证） |
| 人工（mobile 200%） | 手机 390 | 200% 根字号下品牌行「HRP 工作台」/「导航」按钮与堆叠表格的编号 `C-DEMO-001` 会在窄列内多次折行（无溢出、无裁切，可读但偏碎） | mobile-audit 0 findings 且无横向滚动；可接受，后续可加 200% 专用排版 |
| — | 人工评审 | 节点 5 输入列为空（仅「重新生成」按钮与上游快照） | 有意保留 IO 契约与重新生成入口；默认折叠节点 1–4 后不影响首屏密度 |

## What changed（改了什么）

- **方向**：保留 A 案卷台信息架构与 `signature content-crossfade`；视觉风格从 `style editorial`（冷纸 + 墨蓝 + 0/2/4px 硬角）改为 `style warm-tactile`（Claude 官网暖奶油 + 陶土 + 大圆角 + 暖棕双层阴影）。
- **Token（`django/hrp/static/workbench/css/tokens.css`）**：重写浅色/暗色 primitive 与 semantic——`bg #f0eee6`、`surface #ffffff`、`surface-subtle #faf9f5`、`text #141413`、`muted #5e5d59`、`border #e8e6dc`、`border-strong #d1cfc5`、`accent #a84a2e`、`accent-hover #8f3c24`、`accent-soft #f7ebe3`、`focus #c46849`、新增 `action #141413`/`on-action #faf9f5` 与 `logomark #d97757`/`on-logomark #141413`；圆角 `4/6/10/16/24/999px`（删除 `--radius-none`，后续补充 `--radius-compact: 6px` 给判定表紧凑控件）；阴影三档暖棕双层 `rgba(88,68,44,…)`；danger-soft 改 4% 混色保 AA；字体与字号阶梯不变。
- **工作台样式（`django/hrp/static/workbench/css/workbench.css`）**：焦点环、skip-link 圆角阴影；rail logomark 改陶土圆 + 当前导航 accent-soft 圆角；topbar 去 2px 墨线改 1px 淡边 + 胶囊标签；`.panel` 改 24px 圆角 + 淡边 + rest 阴影；按钮改药丸（主按钮墨色）；登录卡 24px 圆角 raised；`stat` 去顶部 2px 线；步骤轨/步骤 chip/折叠节点 16–24px 圆角；`.table-wrap` 16px 圆角；`.data-table` 行高 1.55 + 单元格 padding；新增 `.point-table`（5 列事实表 / 4 列动力阻力表 / 5 列判定表）与 `.chain-points` 样式；`.chain-list` 普通 li 改为无圆角软分隔行、说明/材料列表保留浅底圆角盒；`[data-node="web_research"] [data-node-input]` 限宽 `--measure-prose`；移动端 `.data-table--stack` 字段行卡片、`shell` 行高 `auto 1fr`、节点 padding 收紧；未新增 `:hover` 规则。
- **判定表控件比例**：节点 4 判定表 `.chain-points` 的 40 select / 20 input 在桌面细指针改为 32px 高（`--control-compact-size: 2rem`）、14px 字号（`--text-sm`）、6px 圆角（`--radius-compact`）、`var(--space-1) var(--space-2)` padding，与 14px 表格正文同比例（对齐 Ant middle / Fluent 2 medium / Carbon small 的桌面 32px 控件档）；`@media (pointer: coarse)` 触屏恢复 44px / 16px / 10px 圆角（触控目标与避免 iOS 聚焦缩放）；`scripts/ui_1280_guard.mjs` 阈值同步为 2rem。
- **模板**：`_firstcall_chain.html` 节点 2 事实表 6→5 列、节点 3 动力/阻力表 8→4 列、节点 4 判定表 7→5 列（合并为 `要点` th scope=row + `预判与依据` 子标签、`试探问题（轻问 / 深问）` dl），保留全部 20 行判定与 60 个隐藏 label、40 select + 20 input、`data-*`/`name`/`id`/`for`/`table.chain-points`；`case_list.html` 与 `rubric_list.html` 加 `data-table--stack` 与 `data-label`。
- **管理后台**：`django/config/settings/base.py` 的 `UNFOLD["COLORS"]` 改为奶油 base + 陶土 primary（base 400/500/600 调深修复对比度）；`django/hrp/static/workbench/css/admin.css` 的 `--hrp-admin-*` 改 Claude 暖色、圆角 10/24px、暖棕阴影、`html.dark` 覆盖、`--border-radius: var(--hrp-admin-radius-sm)`、登录卡 24px 圆角 raised、焦点环用 focus 色；暗色下 `on-accent` 保持 `#faf9f5`、`danger` 底 `#b3403a`，并把 Unfold 固定为 primary-500/base-600 的标题、链接、`viewlink`、`text-icon(-action)`、`dark:text-base-500` 图标提到 `#e08a6b`/`#b0aea5`，批量操作栏箭头保持纸白。
- **暗色审计工具**：`scripts/verify_django_ui_audit.sh` 新增 `dark` 子命令（临时复制 design-audit 并注入 `colorScheme: 'dark'`，同时复制 `thresholds/waivers/rules/trust` 模块；不修改 skill 源文件）；新增 `scripts/ui_dark_probe.mjs` 实测 `prefers-color-scheme: dark`、`html.dark`、`body` 背景与关键 token，产物写入 `docs/reviews/2026-12-27-claude-warm-dark/probe.json`。
- **手动主题切换**：`tokens.css` 暗色 semantic 同时支持 `@media (prefers-color-scheme: dark)`（未被手动固定浅色时）与 `:root[data-theme="dark"]`；新增 `_theme_init.html`（样式表前应用已保存主题避免闪烁）、`_theme_switch.html`（「浅色 / 深色 / 跟随系统」三段按钮，`role="group"` + `aria-pressed`，触控目标 ≥44px）、`static/workbench/js/theme.js`（读写 `localStorage["hrp-theme"]`、跨标签页同步）；`base.html` 侧栏底部与 `login.html` 表单下方均渲染，默认不写入值即跟随系统；桌面侧栏切换用 `position: sticky; inset-block-end: var(--space-4)` 常驻视口底部（≤48rem 恢复 `static`），修掉 1440×900 长案件页/首轮沟通页把切换推到 6824px 文档末端、首屏看不到的问题。
- **文档**：`django/DESIGN.md` 改为「A 案卷台 · Claude 暖色修订」契约（新 token/圆角/表格列组/验收前缀 + tell concern + `dark` 验收命令与暗色对比度实测），并补充手动主题切换与 `data-theme` 覆盖规则；`docs/decisions.md` 追加 D23。
- **未触碰**：旧 `backend/`、`frontend/`、旧 Docker；未新增 Django 第三方依赖；未引入前端构建链；未改业务文案与事实（新增结构性文案见下）；信息架构、视图逻辑与全部既有测试钩子保持不变。

## The contract（设计契约）

- **Subject**：HRP 猎头 AI 辅导工作台——顾问把候选人材料、网搜事实、动力/阻力分析、沟通要点与话术，按 5 节点链路整理成一页电话前作战简报。
- **方向**：`macro workbench` · `style warm-tactile` · `pairing news-public` · `signature content-crossfade` · density regular（表格/判定区保持高密度）。
- **Palette**：`bg #F0EEE6` · `surface #FFFFFF` · `surface-subtle #FAF9F5` · `text #141413` · `muted #5E5D59` · `accent #A84A2E` · `border #E8E6DC`；action（主按钮）`#141413`，logomark `#D97757`；暗色 bg/surface/text/accent `#1A1918/#262624/#FAF9F5/#E08A6B`。
- **Type**：display `"Newsreader","Songti SC",serif`；text `"Public Sans",system-ui,"PingFang SC",sans-serif`；等宽 `IBM Plex Mono`；阶 `12 / 14 / 16 / 19 / 23 / 30 / 40px`；行高 `1.55 / 1.72`（正文）。
- **Radius**：`4px / 10px / 16px / 24px / 999px`；**Elevation**：rest `0 1px 2px rgba(88,68,44,.06)` · raised 双层暖棕 · overlay 双层；**Spacing**：4px 基准。
- **Tables**：事实表 5 列（`事实（编号 / 内容）`、`作用`、`来源`、`可信度`、`链接`）、动力/阻力表 4 列（`要点（预判 / 依据）`、`试探问题（轻问 / 深问）`、`命中信号`、`放大抓手 / 消除方向`）、判定表 5 列（`要点`、`预判与依据`、`判定`、`强度`、`原话 / 证据`）；判定表 `min-inline-size: 52rem`、首列 11rem；列表页/评分表 ≤48rem 字段行卡片。
- **Motion**：沿用 instant 0 / fast 120 / base 200 / slow 280ms；唯一编排时刻 = `content-crossfade`（HTMX 局部替换淡入上移，`prefers-reduced-motion` 下不启用）。
- **Measure**：默认折叠案卷页 ≤3500px@1440 / ≤7000px@390（实测 3102 / 5041）；正文对比度 ≥4.5:1（亮色由 design-audit 实测 0 对比度问题，token 计算 text/bg 15.87、muted/bg 5.67、accent/surface 5.70；暗色由 dark design-audit 实测 0 对比度问题，token 计算 text/bg 16.66、muted/bg 7.90、accent/bg 6.70、text/surface 14.39、muted/surface 6.82、accent/surface 5.79）；正文行宽 ≤38rem；所有字号走 `--text-*`；每屏 accent ≤1 组强调；控件触控 ≥44px、`:focus-visible` 2px + offset 2px；390/1280/1440 无横向滚动；1280 判定表 select ≥5.5rem、input ≥16rem、高 ≥44px；三把尺子 0 high/0 medium；ci-gate 无新增、wiring 无丢失。

## What was verified（已验证）

- **源码审计**（`ui-source-audit`）：`UI_AUDIT_PREFIX=2026-12-27-claude-warm bash scripts/verify_django_ui_audit.sh source` → 35 files，12 rule groups，`{high:0, medium:0, low:1, waived:0, skipped:0}`；`docs/reviews/2026-12-27-claude-warm-ui-source.md` 已落盘。
- **运行时审计**（`design-audit`，13 页 × 6 视口）：`UI_SNAPSHOT_WITH_CHAIN=1 bash scripts/verify_django_ui_audit.sh design` → 78 张，0 high/critical/blocker/medium；工作台 9 页与 admin_login 0 findings；admin 仅 7 low。
- **移动端审计**（`mobile-audit`，13 页）：`UI_SNAPSHOT_WITH_CHAIN=1 bash scripts/verify_django_ui_audit.sh mobile` → 65 张，0 high/medium；工作台 9 页 + admin_login 0 findings；admin 3 页各 1 low（Unfold 侧栏）。
- **暗色审计**（`dark`，13 页 × 6 视口 + probe）：`UI_SNAPSHOT_WITH_CHAIN=1 bash scripts/verify_django_ui_audit.sh dark` → probe 26/26（9 个工作台页 `prefersDark=true` 且 `bodyBg=rgb(26,25,24)`、`--color-accent=#e08a6b`；4 个管理后台页 `htmlClass="dark"`、`bodyBg=rgb(26,25,24)`、`--hrp-admin-paper=#262624`）；dark design-audit 78 张，0 high/critical/blocker/medium；工作台 9 页 + admin_login `{}`，admin_index 2 low、admin_case_list 3 low、admin_case_change 2 low（与亮色相同 7 low）。
- **手动主题切换**：Playwright 实测工作台与登录页——系统暗色默认 `data-theme` 未设置且 `bodyBg=rgb(26,25,24)`；点「浅色」写 `data-theme="light"` / `localStorage["hrp-theme"]="light"`、`bodyBg=rgb(240,238,230)`，刷新后保持；再点「深色」→ `data-theme="dark"`、`bodyBg=rgb(26,25,24)`；点「跟随系统」清除存储并重新跟随系统；登录页同样可点击三段按钮切换并刷新保持，且读取工作台已保存主题同步生效；390 宽度下登录页与工作台 `scrollWidth=clientWidth` 无横向溢出，三段按钮可见；控制台无报错。桌面 1440×900 实测：首页切换栏 822–876 在视口内；`/cases/1/` 与 `/cases/1/first-call/`（文档高 6824px）在 scrollY=0 与 scrollY=1500 时切换栏均在 830–884（`position: sticky`，不越入 `.main`），滚动中点击「浅色」即切换 `data-theme="light"`、`bodyBg=rgb(240,238,230)` 且 `aria-pressed` 仅 light=true；390 下已重置 `position: static`（y 93–147，随页面滚走），`docOverflow=0`。
- **1280 守卫**：`bash scripts/verify_django_ui_audit.sh 1280` → 2 页 PASS（`root=1280/1280, wrap=932/932, controls=60, minSelect=88px, minInput=256px, minH=32px`）。
- **判定表控件比例**：Playwright 实测 `/cases/1/first-call/`——1440 细指针下 `select.field__select` 与 `input.field__input` 高 32px、字号 14px、圆角 6px、padding `4px 8px`（宽 88px / 256px，`.table-wrap` 无横向溢出）；390 触屏（`pointer: coarse`）仍为 44px / 16px / 10px 圆角。
- **门禁与保线**：`ci-gate.mjs --root django --baseline docs/reviews/2026-12-27-claude-warm-baseline.json` → baseline 0/0/1 → current 0/0/1、No new findings、Nothing was removed；`wiring-inventory.mjs --compare docs/reviews/2026-12-27-claude-warm-baseline.wiring.json --root django` → 28 files → 31 files，Nothing was lost。
- **覆盖率**：`verification-coverage.mjs --project . --out docs/reviews/2026-12-27-claude-warm-coverage.json --md` → 源审计 68/68（组级）、运行时 36/42（逐条）、移动端 11/11（逐条）；扫描 92 份 JSON 报告，其中 40 份为本次 2026-12-27-claude-warm（13 design + 13 dark + 13 mobile + 1 source）。
- **工程回归**：`uv run pytest -q` → 154 passed；`ruff check --no-fix .` 通过；`ruff format --check .` 通过；`manage.py check` no issues；`makemigrations --check --dry-run` No changes detected；`verify_django_skeleton_flow.sh` 20 checks PASS；`verify_firstcall_chain_flow.sh` 19 checks PASS。
- **看图（已实际打开查看，非仅审计报告）**：本轮逐张打开的截图是 `docs/reviews/2026-12-27-claude-warm-ui/login/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/login/mobile-390.png`、`docs/reviews/2026-12-27-claude-warm-ui/home/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/case_list/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/case_list/mobile-390.png`、`docs/reviews/2026-12-27-claude-warm-ui/rubric_list/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/interview/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/first_call/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/first_call/tablet-768.png`、`docs/reviews/2026-12-27-claude-warm-ui/first_call/mobile-390.png`、`docs/reviews/2026-12-27-claude-warm-ui/case_detail/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/case_detail/mobile-390.png`、`docs/reviews/2026-12-27-claude-warm-ui/first_call_expanded/desktop-1440.png`（查看节点 2/3/4 表格）、`docs/reviews/2026-12-27-claude-warm-ui/admin_login/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/admin_index/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/admin_case_list/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-ui/admin_case_change/desktop-1440.png`，以及 mobile-audit 的 `docs/reviews/2026-12-27-claude-warm-mobile/first_call/mobile-390-safe-area.png`、`docs/reviews/2026-12-27-claude-warm-mobile/first_call/mobile-390-dynamic-type.png`、`docs/reviews/2026-12-27-claude-warm-mobile/case_list/mobile-390-dynamic-type.png`、`docs/reviews/2026-12-27-claude-warm-mobile/case_detail/mobile-390-dynamic-type.png`、`docs/reviews/2026-12-27-claude-warm-mobile/first_call_expanded/mobile-390-dynamic-type.png`，以及暗色的 `docs/reviews/2026-12-27-claude-warm-dark/case_detail/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-dark/case_detail/mobile-390.png`、`docs/reviews/2026-12-27-claude-warm-dark/first_call/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-dark/home/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-dark/admin_login/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-dark/admin_login/mobile-390.png`、`docs/reviews/2026-12-27-claude-warm-dark/admin_index/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-dark/admin_case_list/desktop-1440.png`、`docs/reviews/2026-12-27-claude-warm-dark/admin_case_list/mobile-390.png`、`docs/reviews/2026-12-27-claude-warm-dark/admin_case_change/desktop-1440.png`；其余视口截图（360/1024、部分 768、`wide-1920`、`case_detail_expanded` 与部分 mobile/暗色场景）未逐张人工打开，由三把尺子生成并写入 `report.json`，未作为人工打分依据。
- **截图看到的好坏**：奶油底 `#F0EEE6` 上的白纸圆角卡层次清楚、墨字对比干净，陶土只作点缀无大面积色块；登录卡、面板、步骤 chip 与折叠节点圆角/暖影一致，比上一版硬角柔和；节点 2 5 列事实表、节点 3 4 列动力/阻力表、节点 4 5 列判定表在 1280/1440 下标签+值两行可读，判定控件改 32px / 14px / 6px 圆角后与表格正文比例一致；390 列表页/评分表改字段行卡片后不再横向挤压；管理后台侧栏/表单/模块卡与工作台同一暖色语言。暗色下 bg `#1a1918` / surface `#262624` 层次清晰，主按钮翻转为浅色药丸、accent 提亮为 `#e08a6b`；管理后台 `html.dark` 登录卡/侧栏/表格/表单可读，删除按钮为深砖红白字，登录标题与返回链接已提到陶土亮阶。

## What was not verified（未验证）

- **真机/读屏**：真实 iPhone 安全区（47/34px）、软键盘、200% 动态字号、读屏朗读与键盘 Tab 顺序仅经 Chromium CDP 模拟与静态检查，未在真机/读屏软件上人工走查；也未在真机验证 `prefers-reduced-motion` 开启动效归零。
- **暗色仿真范围**：暗色经 Chromium `colorScheme: 'dark'` 仿真与 design-audit/probe 实测（含管理后台 Unfold 自动添加 `html.dark`），未在真实操作系统/真机上人工切换暗色与系统外观动画；工作台/登录页手动切换（浅色/深色/跟随系统、`localStorage` 持久化）已由 Playwright 实测，管理后台用户菜单里手动点击 `switchTheme('dark')` 写入 `localStorage.adminTheme` 的交互路径未用浏览器自动化点击验证。
- **真实 LLM 网关**：截图使用 `seed_demo` + `FakeLLMClient` 的确定性输出；真实 `HRP_LLM_BASE_URL` 兼容网关返回的文本渲染未纳入截图（HTTP 适配器由 `verify_firstcall_chain_flow.sh` 的 mock 网关验证）。
- **HTMX 动效实况**：`content-crossfade`（面试 6 步切换、社交平台检索结果局部替换）未以多帧截图/录屏验证动画中间态；HTTP 片段与 `htmx-settling` 规则已由测试与代码覆盖。
- **管理后台交互弹层**：用户菜单与关联对象弹层的键盘/Menu 语义由模板与代码检查覆盖，未用浏览器自动化实际点击展开/截图。
- **社交平台检索真实结果**：Maigret 真实网络检索结果及候选列表 UI 未纳入本次快照截图（由 `test_firstcall_social_search.py` 与金路径脚本的桩验证）。

## The coverage（覆盖块）

- **design-audit**（13 页 `report.json`，每页 `coverage`）：`viewports` = 6 个（mobile-360 360×800、mobile-390 390×844、tablet-768 768×1024、laptop-1024 1024×768、desktop-1440 1440×900、wide-1920 1920×1080）；`checksRun` = 36 条规则；`skipped` = `[]`。
- **dark design-audit**（13 页 `report.json`，每页 `coverage`）：同上 6 视口 / 36 规则 / 0 skipped；`probe.json` 记录 26 次实测（13 页 × desktop-1440/mobile-390），`{checks:26, passed:26, failed:0}`，管理后台 4 页 `htmlClass="dark"`、`--hrp-admin-paper=#262624`，工作台 9 页 `prefersDark=true`、`--color-accent=#e08a6b`、`body` 背景 `rgb(26,25,24)`。
- **mobile-audit**（13 页 `report.json`）：`viewports` = 2（mobile-390 390×844、landscape-844 844×390）；`scenarios` = 6（safe-area/keyboard/dynamic-type）；`checksRun` = 11；`skipped` = `["keyboard scenarios (landscape-844 is too short to host a keyboard)"]`。
- **ui-source-audit**：`filesScanned` 35，`coverage.ruleGroups` 12 组，0 skipped test files；`counts` = `{high:0, medium:0, low:1, waived:0, skipped:0}`。
- **verification-coverage.mjs**（落盘 `docs/reviews/2026-12-27-claude-warm-coverage.json`）：「源审计 68/68 个维度由尺子实测（组级）；运行时审计 36/42 个维度由尺子实测（逐条）；移动端审计 11/11 个维度由尺子实测（逐条）」。工具的代表性 `rulerReport` 字段因扫描顺序指向 `2026-12-26-django-rebuild-*` 的报告，但 `reports` 列表 92 份中包含本次 40 份 2026-12-27-claude-warm 报告（13 design + 13 dark + 13 mobile + 1 source）；未覆盖的运行时 6 个维度按工具口径不计入「已验证」。

## Inherited marks（旧页沿用/遗留）

- **保留**：字段前缀粗体（`<strong>候选人速览：</strong>`、`<strong>职业问题类型：</strong>`、`<strong>本次通话目标：</strong>`）与状态词（已生成/待生成/未生成/已过期）——承担扫读功能。
- **保留**：登录页与空态里 `<code>uv run python manage.py seed_demo</code>` 等命令片段（等宽字体 + 浅底圆角），未改写命令本身。
- **保留**：6 步进度轨仍在 `/interview/`（当前步 accent-soft + 陶土描边 + 「当前」徽标 + `aria-current="step"`），同一强调语言延伸到首轮沟通 5 节点 chip。
- **保留**：管理后台沿用 Unfold 的模块分组图标、行内 changelink/addlink 图标与标题层级（未重写其结构）；`related_widget_wrapper.html` 保留 Unfold 的 hover 工具类作为唯一非 CSS 的 hover 来源。
- **flagged to user**：管理后台侧栏/首页 app 分组标签中英混排来自既有模型 `verbose_name`/app label 配置，属后台信息架构；管理后台登录页提示英文文案为 Unfold 自带；均未在本次视觉修订中改配置。

## Copy we authored（新增文案，待产品签字）

上一版新增文案全部保留；本轮视觉修订**未新增营销/业务文案**，只为表格合并列组使用了结构性标签（全部由原有列名组合/沿用，不改变语义）：

- 节点 2 表头：`事实（编号 / 内容）`、`作用`、`来源`、`可信度`、`链接`（合并原 `编号 / 内容` 两列）。
- 节点 3 表头：`要点（预判 / 依据）`、`试探问题（轻问 / 深问）`、`命中信号`、`放大抓手 / 消除方向`（合并原 `类别 / 编号 / 名称 / 预判 / 依据` 与两列试探问题）。
- 节点 4 表头：`要点`、`预判与依据`、`判定`、`强度`、`原话 / 证据`（合并原 `类别 / 编号 / 名称 / 预判 / 依据`；`预判`/`依据` 为子标签）。
- 移动端字段行卡片 `data-label`：编号、案件名称、阶段、负责人、操作、名称、版本、状态、维度数（均沿用原表头）。
- 主题切换按钮：`浅色`、`深色`、`跟随系统`（`role="group" aria-label="外观主题"`）。

## What's working（值得保留）

- **暖奶油纸面体系**：`#F0EEE6` 底 + 白纸面板 + 暖棕双层阴影 + 24/16/10px 圆角，比旧硬角版柔和且层次清晰；陶土 `#A84A2E` 只作小面积强调，主按钮用墨色药丸，阅读时不被强调色干扰。
- **合并列组后的表格**：节点 2/3/4 从 6/8/7 列收敛为 5/4/5 列，把编号与名称/预判与依据/轻问与深问折叠进同一单元格，1280 与 1440 下不再挤成窄列，同时保留全部 20 行判定与 60 个隐藏 label/40 select/20 input。
- **移动端字段行卡片**：列表页/评分表在 ≤48rem 隐藏表头、每行转两列标签-值卡片，390 下无需横向滚动；`mobile-audit` 0 high/medium。
- **管理后台同步**：Unfold `COLORS` 与 `admin.css` 使用同一暖色/圆角/阴影；base 400–600 调深后对比度问题清零；删除按钮保留砖红语义。
- **手动主题切换**：工作台侧栏底部（桌面 `sticky` 常驻视口底部，长短页面首屏均可见）与登录页提供「浅色 / 深色 / 跟随系统」三段按钮，默认仍跟随系统；选择写 `localStorage["hrp-theme"]`，`_theme_init.html` 在样式表前恢复 `html[data-theme]` 防首屏闪烁，切回跟随系统即清除记录。
- **零新增依赖**：无前端构建链、无第三方依赖、旧 `backend/`/`frontend/` 零改动。

## Could not verify

- 上述「What was not verified」全部条目（真机/读屏、暗色仅 Chromium 仿真、真实 LLM 网关文本、HTMX 动画中间帧、后台弹层实际点击、Maigret 真实结果 UI）。
- 用户本人浏览器（`localhost:8000`）中的实时会话与表单提交后的真实重定向画面未纳入快照截图；以金路径脚本的 HTTP 流程与隔离快照为准。
