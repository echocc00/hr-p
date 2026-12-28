---
status: current
date: 2026-12-28
stage_target: deliverable
contract_id: 70
project_id: 103
---

# 视觉评审报告：自动查找联系方式（工作台 outreach 三页 + 详情页自动查找面板）· 2026-12-28

> 评审人：主会话（self，按 ui-design Gate 3 看截图打分）；人工验收独立性：用户本人浏览器实操确认见文末「用户验收」与契约 #70 证据（AC-10 `by=user`）。
> 方向：沿用 **A 案卷台 · Claude 暖色修订**（`macro workbench` + `style warm-tactile` + `pairing news-public` + `signature content-crossfade`，D22/D23），本轮不重开方向卡，只新增「自动查找联系方式」面板签名（`django/DESIGN.md` §4.1，D35）。
> 证据目录：`docs/reviews/2026-12-28-outreach-lookup-ui/`（亮色 design-audit 3 页 `outreach_list outreach_new outreach_detail` × 6 视口 = 18 张）、`docs/reviews/2026-12-28-outreach-lookup-mobile/`（3 页 × 5 张 = 15 张 mobile-audit：安全区 / 键盘 / 200% 动态字号 / 横屏）；源码审计：`docs/reviews/2026-12-28-outreach-lookup-ui-source.json/.md`；六轴评分：`docs/reviews/2026-12-28-outreach-lookup-ui-rubric.json`（`judge-rubric --check` 通过，26/30）。
> 快照来源：`render_ui_snapshots --with-outreach`（`seed_demo` 注入演示目标「林嘉」+ 2 条合成事实素材 + FakeLLM 生成的 v1 草稿序列 + 3 条 FakeContactProvider 合成候选，均带「演示数据」徽标；无真实猎头数据与联系方式、无真实第三方 API/Maigret 调用）。

## 结论（Verdict）

**Ship（可交付）**：自动查找联系方式面板长在既有 outreach 案卷台上，三把尺子 0 Blocker / 0 High / 0 Medium，六轴 26/30。详情页在「目标面板（元信息 + 回复/拿电话/拒绝）」与「已知事实素材」之间插入「自动查找联系方式」面板：标题 + 待确认计数徽标 → 边界说明（仅人工触发、候选待核实、不自动采纳/写入、跳过社交平台站内、未配置不伪造、中文姓名不能直查、采纳电话会停止剩余轮次）→ 第三方状态行 → 来源勾选（公开网页 / 第三方数据 / 社交检索，默认全选）→ 公开链接 textarea + 候选用户名 input 双列 → 墨色药丸「开始自动查找」→ 最近一次查找行（时间 · 来源）与按来源可读错误 → 待确认候选卡（类型/来源/演示数据/待核实徽标 + 值链接 + 提供方·来源链接 + 证据 + 采纳/忽略）→ 已处理候选折叠区；目标元信息新增「其他社交主页」行。

- `ui-source-audit`：41 files，**0 high / 0 medium / 1 low**（既有 `slop.hover-everything` 6 处，本轮未新增 hover 规则）。
- `design-audit`：3 页 × 6 视口 = 18 张，**0 high / 0 critical / 0 blocker / 0 medium**；`outreach_list` 0 findings；`outreach_new` 1 low（面包屑行内链接触控高度）；`outreach_detail` 2 low（13 个 24–43px 目标：3 个 24px 复选框 + 行内链接；9/14 面板共享 card-kit 签名）。
- `mobile-audit`：3 页 × 5 张 = 15 张（安全区 / 键盘 / 200% 根字号 / 横屏），**0 high / 0 medium / 0 findings**。
- 看图 + 审计迭代中修掉的问题：
  1. **design-audit medium `tap-target`（初版 outreach_detail）**：移动端 5 个交互目标小于 24×24（3 个来源复选框默认 16px + 2 个候选值链接行高 <24px）。修复：`.lookup-source input` 设为 `flex:none; inline-size/block-size: var(--space-5)`（1.5rem=24px）；`.lookup-candidate__value a` 设为 `inline-flex; align-items:center; min-block-size: var(--space-5)`；复测 detail medium 消失，仅余 low。
  2. **复选框浏览器默认蓝与暖色调色板不一致**：给 `.lookup-source input` 加 `accent-color: var(--color-accent)`（陶土 `--palette-clay-800`，纯 token），截图复选框与整站强调色一致。
  3. **新建目标页旧文案与能力矛盾**：`outreach_new.html` 仍写「系统不会自动抓取、枚举或猜测邮箱与电话」，改为「创建后可在目标详情页使用『自动查找联系方式』获取待人工核实的候选（不会自动采纳、枚举或猜测邮箱与电话）」；详情页原「系统不会自动抓取社交平台或猜测联系方式」文案在任务 68 已替换（`tests/test_outreach_lookup_views.py` 有反向断言）。

## 截图路径

design-audit（360/390/768/1024/1440/1920 六视口，全页截图；目录 `docs/reviews/2026-12-28-outreach-lookup-ui/`）：

- 目标库：`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_list/desktop-1440.png`、`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_list/wide-1920.png`、`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_list/laptop-1024.png`、`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_list/tablet-768.png`、`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_list/mobile-390.png`、`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_list/mobile-360.png`
- 新建目标：`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_new/desktop-1440.png`、`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_new/wide-1920.png`、`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_new/laptop-1024.png`、`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_new/tablet-768.png`、`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_new/mobile-390.png`、`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_new/mobile-360.png`
- 目标详情（含自动查找面板与 3 条演示候选）：`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_detail/desktop-1440.png`、`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_detail/wide-1920.png`、`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_detail/laptop-1024.png`、`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_detail/tablet-768.png`、`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_detail/mobile-390.png`、`docs/reviews/2026-12-28-outreach-lookup-ui/outreach_detail/mobile-360.png`

mobile-audit（安全区 / 键盘 / 200% 动态字号 / 横屏；目录 `docs/reviews/2026-12-28-outreach-lookup-mobile/`）：

- 目标详情：`docs/reviews/2026-12-28-outreach-lookup-mobile/outreach_detail/mobile-390-safe-area.png`、`docs/reviews/2026-12-28-outreach-lookup-mobile/outreach_detail/mobile-390-keyboard.png`、`docs/reviews/2026-12-28-outreach-lookup-mobile/outreach_detail/mobile-390-dynamic-type.png`、`docs/reviews/2026-12-28-outreach-lookup-mobile/outreach_detail/landscape-844-safe-area.png`、`docs/reviews/2026-12-28-outreach-lookup-mobile/outreach_detail/landscape-844-dynamic-type.png`
- 目标库：`docs/reviews/2026-12-28-outreach-lookup-mobile/outreach_list/mobile-390-safe-area.png`、`docs/reviews/2026-12-28-outreach-lookup-mobile/outreach_list/mobile-390-dynamic-type.png`、`docs/reviews/2026-12-28-outreach-lookup-mobile/outreach_list/landscape-844-dynamic-type.png`
- 新建目标：`docs/reviews/2026-12-28-outreach-lookup-mobile/outreach_new/mobile-390-keyboard.png`、`docs/reviews/2026-12-28-outreach-lookup-mobile/outreach_new/mobile-390-dynamic-type.png`、`docs/reviews/2026-12-28-outreach-lookup-mobile/outreach_new/landscape-844-dynamic-type.png`

## 六轴评分

评分表：`docs/reviews/2026-12-28-outreach-lookup-ui-rubric.json`（`judge-rubric --check`：**26/30**）。

| 轴 | 分数 | 证据 |
|---|---|---|
| Philosophy | 5/5 | 三页延续「触达案卷 + 人工把关」一个想法，并把新能力纳入同一句：自动查找**仅人工触发**、结果一律是**待核实候选**、不自动采纳/写入目标、演示数据显式标「演示数据」、未配置给出可读提示不伪造、采纳电话按「记录拿到电话」并停止剩余轮次；面板位于目标信息之后、事实素材之前，符合「先看目标 → 再查联系方式 → 再补事实 → 生成序列」的案卷节奏；纸面圆角面板、墨色衬线标题、陶土强调与墨色药丸主操作沿用既有语言。 |
| Hierarchy | 4/5 | `outreach_detail` 1440：目标面板（林嘉 + 状态徽标 + 元信息含「其他社交主页」+ 结果表单）→ **自动查找联系方式**（标题 + 待确认计数 + 边界说明 + 第三方状态行 + 来源勾选 fieldset + 公开链接/候选用户名双列 + 「开始自动查找」）+ 最近一次查找 + 候选卡（徽标行 / 值 / 提供方·来源链接 / 证据 / 采纳+忽略）→ 已知事实素材 → 多轮序列 → 4 轮卡片；390 单列，来源说明与候选卡换行无挤压。扣分点：详情页更长（1440 全页约 6303px，390 约 8216px），自动查找面板在首屏之下（需先看到目标元信息再往下，符合操作顺序）。 |
| Execution | 4/5 | 7 档字号、4px 间距、圆角梯队与暖棕阴影一致；修复移动端 5 个 <24px 点击目标（3 个复选框 → 24px、2 个候选值链接 → min-block 24px）后 design-audit 0 medium；复选框改用 `--color-accent` 后与陶土强调一致；三页 mobile-audit `{}`（390 与横屏 844 的 200% 根字号无横向溢出）；「待核实」「演示数据」、错误条目、已处理折叠区、空态均可见；残留 2 条 low（24–43px 触控舒适度、9/14 面板共享 card-kit）与 1 条既有 hover low。 |
| Specificity | 5/5 | 面板只属于「猎头联系方式查找」：三种来源（公开网页 SSRF 只读公网页 / 第三方数据未配置不伪造 / 社交检索需英文用户名·中文姓名不能直查）、候选类型徽标（邮箱/电话/领英/GitHub/其他社交主页）、提供方与来源链接、证据片段、采纳电话会停止剩余轮次、已处理（已采纳/已忽略）、其他社交主页写入目标元信息；换成别的产品语义不成立。 |
| Restraint | 4/5 | 单一陶土强调色相（`#A84A2E`）只落在 logomark、当前导航、面包屑、来源/候选值链接与复选框；主操作（开始自动查找、采纳 × 4 类型）为墨色药丸，次操作（忽略）为 ghost；状态色只作语义（演示数据=stale、待核实=missing、采纳/错误横幅）；无渐变、无新增 hover 规则；扣分为 9/14 面板统一圆角/阴影密度的 low。 |
| Variety | 4/5 | 在既有统计卡 / 筛选 / 目标表 / 新建表单 / 事实卡 / 序列轮次卡之外新增**来源勾选 fieldset（单选行内说明）+ URL/用户名双列表单 + 候选卡列表（徽标行 + 值 + 提供方 + 证据 + 双按钮）+ 已处理折叠区**；候选卡虽 3 张同构但按类型/来源各有不同徽标与按钮文案（采纳邮箱 / 采纳 GitHub / 采纳社交主页），属有意节奏；三页形态不重复。 |

## 首屏落点

- 目标库 `/outreach/`（1440×900）：第一落点是衬线标题「触达」；第二落点是 2×2 白色圆角统计卡（目标总数 1 带墨色药丸「新建目标」/ 触达中 0 / 已回复 0 / 已拿电话 0 带观察性转化说明）；第三落点是单行筛选面板（状态 / 关键词 / 「筛选」）与目标列表（林嘉 · 某新能源科技 · 算法负责人 · 邮箱/领英/GitHub 胶囊 · 待触达 · v1 · 草稿 已发送 0 / 4 · demo_consultant · 打开目标）；本轮未改目标库结构。
- 新建目标 `/outreach/new/`（1440×900）：面包屑「触达 / 新建目标」→ 白纸面板「目标人选信息」方向说明（本轮更新为「创建后可在目标详情页使用『自动查找联系方式』获取待人工核实的候选（不会自动采纳、枚举或猜测邮箱与电话）」）→ 三列字段（姓名必填/公司/职位 + 邮箱/领英/GitHub）+ 备注 → 墨色药丸「创建目标」与 ghost「返回触达列表」。
- 目标详情 `/outreach/<pk>/`（1440×900）：面包屑「触达 / 林嘉」→ 目标面板（标题 + 待触达徽标 + 元信息含「其他社交主页」行 + 记录回复/拿到电话/拒绝表单）→「自动查找联系方式」面板（说明 + 第三方状态行 + 三个来源复选行（勾选框 24px、陶土色）+ 公开链接 textarea / 候选用户名 input 双列 + 墨色药丸「开始自动查找」+ 最近一次查找行「2026年12月28日 20:13 · 来源：第三方数据」+ 3 张候选卡：社交主页（X）/ GitHub / 邮箱，分别带类型·来源·「演示数据」·「待核实」徽标、值链接、提供方 fake_demo·来源链接、证据、墨色药丸采纳 + ghost 忽略）→ 已知事实素材 → 多轮个性化触达序列 → 最新序列 v1 → 4 张轮次卡；390 手机端单列展开，来源说明换行、候选徽标可换行、按钮不溢出。
- 移动端（mobile-audit）：390 安全区（47/34px）无遮挡；新建页键盘弹起聚焦「姓名」字段在可见区；200% 根字号（32px）下 390 与横屏 844 三页均无横向溢出、文字不裁切；详情页可选来源表单在键盘场景聚焦可见。

## accent 数量

- 强调色只有 **1 个色相**：陶土 clay（`--color-accent: #A84A2E`；暗色映射 `#E08A6B`）。同一屏（目标详情 1440）可见 accent 着色约 8 组：陶土圆形 logomark、左侧 rail 当前项「触达」（accent 字 + accent-soft 底）、面包屑「触达」链接、来源勾选复选框（`accent-color`）、候选值链接与「来源链接」、事实来源链接、依据「来源」链接；均属同一组强调。
- 状态色只作语义：`--color-success`（已发送/已拿电话/已确认徽标）、`--color-danger`（错误/已拒绝徽标）、`--color-accent`（待触达/触达中/已回复徽标）；候选卡「演示数据」用既有 stale 徽标色、「待核实」用既有 missing 徽标色，不新增色相。
- 实心强调只给 logomark；主按钮「开始自动查找」「采纳邮箱/领英/GitHub/社交主页/电话（标记已拿电话）」「新建目标」「筛选」「创建目标」「记录拿到电话」「生成多轮触达序列」「确认序列」「标记已发送」为墨色 `#141413` 药丸（`--color-action`），不计入 accent；「忽略」为 ghost；无渐变；阴影只有 rest/raised 两档暖棕双层阴影。

## 是否通用

**结构不通用，视觉语言可通用**：「自动查找联系方式」面板长在「只有姓名 → 勾选来源（公开网页 / 第三方数据 / 社交检索）→ 运行 → 查看待核实候选（来源/提供方/证据/演示标记）→ 逐条采纳或忽略 → 采纳电话即标记已拿电话并停止轮次」的寻访动作上——来源勾选与未配置不伪造提示、公开链接 SSRF 可读错误、中文姓名不能直查提示、候选类型徽标与按钮文案（采纳邮箱/采纳电话（标记已拿电话）/采纳领英/采纳 GitHub/采纳社交主页）、已处理折叠区、其他社交主页元信息行；这些语义换词就散架。配色、圆角、阴影与表单/徽标/按钮组件沿用整站 warm-tactile 案卷台（D22/D23），换主题仍成立；因此「视觉语言通用、结构与词汇专用」。

## 遗留问题

| 等级 | 来源 | 问题 | 处置 |
|---|---|---|---|
| low | ui-source-audit | `slop.hover-everything`：`:hover` 6 处（`workbench.css` 的 `a:hover`、`.btn:hover`、`.btn--primary:hover` + Unfold 模板 hover 工具类） | 与 2026-12-27/28 基线相同；本轮未新增 hover 规则，保留并登记理由 |
| low | design-audit（outreach_detail） | `touch-target-comfort`：mobile-360/390 下 13 个目标高度 24–43px（3 个来源复选框 24px + 面包屑/来源链接/候选值链接等行内链接） | 均已达 WCAG AA 24px（原 5 个 <24px 的 medium 已修复）；行内文字链接语义保留；`:focus-visible` 2px 焦点环与 44px 胶囊按钮/表单控件已覆盖主要操作；记为 accepted low |
| low | design-audit（outreach_detail） | `card-kit`：9/14 圆角/阴影面板共享同一签名（24px 圆角 + 暖棕 rest 阴影） | 这是 warm-tactile 案卷台「全部面板同一张纸」的既有单一深度机制（D23），保留 |
| low | design-audit（outreach_new） | `touch-target-comfort`：1 个行内链接（面包屑「触达」）高度 24–43px | 同上，accepted low |
| 人工（观察） | outreach_detail 1440×900 | 详情页较长（1440 全页约 6303px），自动查找面板在首屏之下 | 操作顺序要求先核对目标元信息再查找；面板位于目标面板之后、事实素材之前，保持当前顺序；若希望首屏直接触发需产品侧确认信息取舍 |
| 人工（观察，既有共用） | mobile-audit 截图 | 200% 根字号横屏下，左侧 rail 底部 sticky 的主题切换条会压在导航链接上（`docs/reviews/2026-12-28-outreach-lookup-mobile/outreach_detail/landscape-844-dynamic-type.png`；既有 #69 同款一致） | 属全站共用 base 布局既有行为，非本轮引入；本轮不改共用组件，登记观察供后续统一处理 |
| 已修 | design-audit medium + 看图 | 初版 `outreach_detail` 移动端 5 个交互目标 <24×24（3 个来源复选框默认 16px + 2 个候选值链接行高不足）；复选框默认蓝与调色板不一致；`outreach_new` 旧文案与自动查找能力矛盾 | `.lookup-source input` 24×24 + `accent-color: var(--color-accent)`；`.lookup-candidate__value a` `min-block-size: var(--space-5)`；`outreach_new.html` 文案更新；三把 UI 审计复测 source 0 high/0 medium、design 0 high/0 medium、mobile 三页 `{}` |
| 人工（验收） | AC-10 / OC-1 | 用户本人浏览器实操与截图确认 | 2026-12-28 用户确认验收（演示数据口径）；结果记录于契约 #70 证据与下方「用户验收」 |

## 用户验收

- 2026-12-28：本会话在本地开发库准备演示数据（`demo_consultant` + 林嘉 3 条、周明 6 条、陈岚 1 条待确认合成候选，均标「演示数据」）并启动本地演示服务 `http://127.0.0.1:8001/`（`HRP_CONTACT_PROVIDER=fake`、`HRP_LLM_BASE_URL=""`）；用户回复 **「确认验收，回填用户验收记录并推进阶段门完成」**，确认视觉评审报告（三页 6 视口截图 18 张 + mobile 15 张、六轴 26/30）与 OC-1 主流程可用；记入契约 #70 证据：AC-10 `pass/by=user`、OC-1 `pass/by=user`（artifact 为本报告 / `docs/outreach/自动查找使用与验收.md` §7）。验收使用合成演示数据，真实第三方/Maigret/公网抓取未验证项见验收文档 §6。
