---
status: current
date: 2026-12-28
stage_target: deliverable
contract_id: 66
project_id: 103
---

# 视觉评审报告：职位线索挖掘（工作台 leads 三页）· 2026-12-28

> 评审人：主会话（self，按 ui-design Gate 3 看截图打分）；人工验收独立性：用户本人浏览器实操确认见文末「用户验收」与契约 #66 证据（AC-10 `by=user`）。
> 方向：沿用 **A 案卷台 · Claude 暖色修订**（`macro workbench` + `style warm-tactile` + `pairing news-public` + `signature content-crossfade`，D22/D23），本轮不重开方向卡，只新增线索页签名（`django/DESIGN.md` §3）。
> 证据目录：`docs/reviews/2026-12-28-lead-mining-ui/`（亮色 design-audit 4 页 `home leads lead_import lead_detail` × 6 视口 = 24 张）、`docs/reviews/2026-12-28-lead-mining-mobile/`（4 页 × 5 张 = 20 张 mobile-audit：安全区 / 键盘 / 200% 动态字号 / 横屏）；源码审计：`docs/reviews/2026-12-28-lead-mining-ui-source.json/.md`；六轴评分：`docs/reviews/2026-12-28-lead-mining-ui-rubric.json`（`judge-rubric --check` 通过，26/30）。
> 快照来源：`render_ui_snapshots --with-leads`（`seed_demo` 2 条合成脱敏线索 + 假搜索/假 LLM `lead_match` 已生成 2 家候选：沪东期货有限公司 置信度高 匹配分 73、申江期货股份有限公司 置信度高 匹配分 45）；页面无真实猎聘数据与联系方式。

## 结论（Verdict）

**Ship（可交付）**：lead 三页 + 首页卡片在 warm-tactile 案卷台上成立，三把尺子 0 Blocker / 0 High / 0 Medium，六轴 26/30。线索列表为 2×2 统计卡 → 单行筛选（状态/优先级/关键词）→ 7 列软边表格（≤48rem 改字段行卡片）；详情页按「线索元信息 → JD 正文 → 特征与查询 → AI 比对 → 候选雇主卡 → 顾问确认/处理 → 比对历史」线性展开，候选卡两列（命中点/存疑点 + 证据链接）与墨色药丸确认按钮可一眼扫描。

- `ui-source-audit`：38 files / 12 rule groups，**0 high / 0 medium / 1 low**（`slop.hover-everything` 6 处，与 2026-12-27 基线持平，未新增 hover 规则）。
- `design-audit`：4 页 × 6 视口 = 24 张，**0 high / 0 critical / 0 blocker / 0 medium**；`home`、`leads`、`lead_import` 全部 `{}` 0 findings；`lead_detail` 2 low（`touch-target-comfort`：移动端 3 个行内链接 24–43px；`card-kit`：8/8 圆角/阴影面板共享同一签名）。
- `mobile-audit`：4 页 × 5 张 = 20 张（安全区 / 键盘 / 200% 根字号 / 横屏），**0 high / 0 medium**；`home`、`leads`、`lead_import`、`lead_detail` 全部 `{}` 0 findings。
- 看图 + 独立走查迭代中修掉的问题：
  1. `leads` 筛选面板首版 `.lead-filters` 未覆盖 `.form` 的 `flex-direction: column`，三字段被拉成整列超高面板（1440 与 390 截图均明显空白）；补 `flex-direction: row` + `align-items: end`，桌面恢复单行、390 竖排单列。
  2. `leads` 4 张统计卡首版 3+1 换行不匀；加 `.lead-stats`（桌面 `repeat(2, minmax(0,1fr))`、≤48rem 单列）成 2×2。
  3. `lead_detail` 元信息列表在 200% 根字号下横向溢出（390：529px；横屏 844：1041px），根因 `.meta-list` 的 `max-content` 标签列挤压 `dd`；线索页改 `.lead-meta`（`minmax(0, max-content) minmax(0, 1fr)`、dd `flex-wrap` + `min-inline-size: 0`、≤48rem 单列堆叠、清 dd 默认 margin），mobile-audit 复测 4 页全 `{}`。
  4. 独立走查 step 7：确认某候选后，被排他的其余候选仍是「已排除」状态却残留「确认雇主」按钮；模板改为仅 `c.status == "pending"` 才渲染确认按钮，先补 `tests/test_leads_views.py` 断言（红）再改模板（绿），并在金路径脚本加 `data-confirm-form` 不存在的断言。
  5. 文档走查步骤 12 原假设 `demo_lead` 看不到同组线索（实际同属华东一组且范围=本小组及以下，按设计可见）；改为按 §3 创建跨范围账号 `walkthrough_other`（team `east-1-a` + scope=1）验证列表 0 行 + 详情 403 + `permission_denied` 审计。

## 截图路径

design-audit（360/390/768/1024/1440/1920 六视口，全页截图；目录 `docs/reviews/2026-12-28-lead-mining-ui/`）：

- 线索库：`docs/reviews/2026-12-28-lead-mining-ui/leads/desktop-1440.png`、`docs/reviews/2026-12-28-lead-mining-ui/leads/wide-1920.png`、`docs/reviews/2026-12-28-lead-mining-ui/leads/laptop-1024.png`、`docs/reviews/2026-12-28-lead-mining-ui/leads/tablet-768.png`、`docs/reviews/2026-12-28-lead-mining-ui/leads/mobile-390.png`、`docs/reviews/2026-12-28-lead-mining-ui/leads/mobile-360.png`
- 导入页：`docs/reviews/2026-12-28-lead-mining-ui/lead_import/desktop-1440.png`、`docs/reviews/2026-12-28-lead-mining-ui/lead_import/mobile-390.png`、`docs/reviews/2026-12-28-lead-mining-ui/lead_import/tablet-768.png`
- 线索详情：`docs/reviews/2026-12-28-lead-mining-ui/lead_detail/desktop-1440.png`、`docs/reviews/2026-12-28-lead-mining-ui/lead_detail/wide-1920.png`、`docs/reviews/2026-12-28-lead-mining-ui/lead_detail/laptop-1024.png`、`docs/reviews/2026-12-28-lead-mining-ui/lead_detail/tablet-768.png`、`docs/reviews/2026-12-28-lead-mining-ui/lead_detail/mobile-390.png`、`docs/reviews/2026-12-28-lead-mining-ui/lead_detail/mobile-360.png`
- 首页（新增「职位线索」统计卡）：`docs/reviews/2026-12-28-lead-mining-ui/home/desktop-1440.png`、`docs/reviews/2026-12-28-lead-mining-ui/home/mobile-390.png`

mobile-audit（安全区 / 键盘 / 200% 动态字号 / 横屏；目录 `docs/reviews/2026-12-28-lead-mining-mobile/`）：

- 线索详情 200% 根字号：`docs/reviews/2026-12-28-lead-mining-mobile/lead_detail/mobile-390-dynamic-type.png`、`docs/reviews/2026-12-28-lead-mining-mobile/lead_detail/landscape-844-dynamic-type.png`、`docs/reviews/2026-12-28-lead-mining-mobile/lead_detail/mobile-390-safe-area.png`、`docs/reviews/2026-12-28-lead-mining-mobile/lead_detail/mobile-390-keyboard.png`
- 线索库：`docs/reviews/2026-12-28-lead-mining-mobile/leads/mobile-390-dynamic-type.png`、`docs/reviews/2026-12-28-lead-mining-mobile/leads/mobile-390-safe-area.png`、`docs/reviews/2026-12-28-lead-mining-mobile/leads/landscape-844-dynamic-type.png`
- 导入页：`docs/reviews/2026-12-28-lead-mining-mobile/lead_import/mobile-390-keyboard.png`、`docs/reviews/2026-12-28-lead-mining-mobile/lead_import/mobile-390-dynamic-type.png`

## 六轴评分

评分表：`docs/reviews/2026-12-28-lead-mining-ui-rubric.json`（`judge-rubric --check`：**26/30**）。

| 轴 | 分数 | 证据 |
|---|---|---|
| Philosophy | 5/5 | 三页共用一个可说出口的想法「线索案卷台」：奶油底 `#F0EEE6` + 白纸圆角面板（24/16/10px + 暖棕轻影）+ 墨色衬线标题 + 陶土强调 + 墨色药丸主操作；统计卡、筛选行、软边表格、元信息浅底盒、候选卡两列证据与确认/排除操作，全部沿用既有工作台纸面语言，无新方向漂移。 |
| Hierarchy | 4/5 | `leads` 1440 顺序清晰：标题 → 2×2 统计卡（首卡带「导入职位线索」）→ 筛选面板 → 线索列表；`lead_detail` 1440 顺序为标题/状态 → 元信息 → JD 正文 → JD 特征与查询 → AI 比对（含「重新比对」与版本/提供方）→ 候选卡（序号公司名 + 状态/置信度/匹配分徽标 + 命中/存疑 + 证据链接 + 确认/排除）→ 顾问确认与处理 → 比对历史；390 顺序不变，元信息改为标签在上单列、表格改字段行卡片、候选两列折为单列。扣分点：1440×900 首屏在 JD 特征处结束，「开始 AI 比对」按钮在首屏下方（页面较长 3049px）。 |
| Execution | 4/5 | 7 档字号、4px 间距、圆角梯队 4/6/10/16/24/999 与暖棕阴影一致；胶囊徽标不换行但 200% 根字号下容器可换行，390/844 横屏 dynamic-type 0 溢出；`lead_detail` 残留 2 条 low（移动端 3 个行内链接触控高度不足 44px、8 个面板同卡-kit 签名）与源码 1 条既有 hover low；表单错误/提示横幅与 PRG 状态可见。 |
| Specificity | 5/5 | 版式与词汇只属于猎头职位线索：发布猎头/薪酬/经验/学历/来源链接元信息、JD 特征与 ≤4 条搜索查询、AI 比对「搜索 fake · 模型 fake」提供方与版本、候选雇主卡的置信度/匹配分/命中点/存疑点/证据链接、手工确认雇主/优先级/排除线索/转为案件与回链「打开关联案件 LEAD-xxxx」；换成别的产品不成立。 |
| Restraint | 4/5 | 单一陶土强调色相（`#A84A2E`）只落在 logomark、当前导航、链接与候选证据标题；主操作（导入、筛选、开始/重新比对、确认雇主、转为案件）为墨色药丸，次操作为 ghost；状态色只作语义（待确认/已确认/已排除徽标、错误横幅）；无渐变、无新增 hover 规则；扣分点来自面板统一圆角/阴影密度的 low。 |
| Variety | 4/5 | 形状有节奏：统计卡网格、单行筛选表单、软边数据表（移动端字段行卡片）、详情页的元信息 dl、JD 段落、徽标行 + 查询列表、比对信息面板、候选卡（两列 subgrid + 操作行）、双列表单（手工确认 + 优先级）、比对历史行；详情页长但各区角色不同，没有重复同一组件到满屏。 |

## 首屏落点

- 线索库 `/leads/`（1440×900）：第一落点是衬线标题「职位线索」；第二落点是 2×2 白色圆角统计卡（线索总数 2 带「导入职位线索」按钮 / 待确认雇主 1 / 已确认雇主 0 / 已转案件 0）；第三落点是单行筛选面板（状态「全部状态」、优先级「全部优先级」、关键词「职位/公司/城市」、墨色药丸「筛选」）与 7 列软边表格（量化研究员（猎头发布）· 某头部期货资管（匿名猎头）· 上海 · 40-60K · 待确认雇主徽标 · 中 · demo_consultant · 打开线索）。
- 导入 `/leads/import/`（1440×900）：面包屑「职位线索 / 导入」→ 白纸面板「导入猎头发布职位」说明 + 导入格式 select（仅 粘贴文本/CSV/JSON/HTML 快照）+ 职位内容 textarea（含示例占位）+ 墨色药丸「导入」与 ghost「返回线索库」。
- 线索详情 `/leads/<pk>/`（1440×900）：面包屑 → 线索面板（标题「量化研究员（猎头发布）」+ 待确认雇主徽标 + 优先级/粘贴文本徽标 + 浅底 `meta-list` 元信息含已确认雇主「尚未确认」）→「JD 正文」→「JD 特征与搜索查询」（职位词/关键词/短语胶囊、城市·硕士·3 年、4 条搜索查询）→ 下方「AI 全网比对」（最新 v1、重新比对、版本/提供方/查询数·结果数·候选数）→ 候选 1「沪东期货有限公司」置信度 高 匹配分 73、候选 2「申江期货股份有限公司」置信度 高 匹配分 45 →「顾问确认与线索处理」→「比对历史」。390 手机端顶部为品牌行 + 主题切换 + 用户胶囊 → 面包屑 → 标题 → 元信息单列 → JD → 特征/查询 → 比对 → 候选卡单列 → 确认/处理 → 比对历史，无横向滚动。
- 首页 `/`（1440）：三张统计卡「可见案件 1 / 职位线索 2（待确认雇主 1 条 · 打开职位线索）/ 评分表版本 1」，线索入口与既有案卷台一致；390 单列堆叠。
- 移动端（mobile-audit）：390 安全区（47/34px）无遮挡；键盘弹起聚焦字段在可见区；200% 根字号（32px）下 390 与横屏 844 均无横向溢出、文字不裁切。

## accent 数量

- 强调色只有 **1 个色相**：陶土 clay（`--color-accent: #A84A2E`；暗色映射 `#E08A6B`）。同一屏（线索详情 1440）可见 accent 着色约 5 组：陶土圆形 logomark、左侧 rail 当前项「线索」（accent 字 + accent-soft 底）、面包屑「职位线索」链接、候选证据链接标题、当前候选卡少量描边/badge 字色；这些属于同一组强调。
- 状态色只作语义：`--color-success`（已确认/最新 v1 徽标，绿描边 `#2E6B4B`）、`--color-danger`（错误/已排除，砖红 `#BF4D43`）、待确认/待比对徽标用陶土浅底/中性浅底，不额外引入色相。
- 实心强调只给 logomark；主按钮「导入」「筛选」「开始/重新比对」「确认雇主」「转为案件」为墨色 `#141413` 药丸（`--color-action`），不计入 accent；无渐变；阴影只有 rest/raised 两档暖棕双层阴影。

## 是否通用

**结构不通用，视觉语言可通用**：三页版式长在「猎头发布匿名职位 → AI 比对还原雇主 → 顾问确认 → 转案件」的线索案卷流程上——发布猎头/薪酬/经验/学历元信息、JD 特征词与查询列表、比对版本/提供方/查询数·结果数·候选数、候选雇主卡的置信度 + 服务端匹配分 + 命中点/存疑点 + 证据链接、手工确认/优先级/排除/转为案件与「打开关联案件」回链；这些语义换词就散架。配色、圆角、阴影与表格/表单/徽标组件沿用整站 warm-tactile 案卷台（D22/D23），换主题仍成立；因此「视觉语言通用、结构与词汇专用」。

## 遗留问题

| 等级 | 来源 | 问题 | 处置 |
|---|---|---|---|
| low | ui-source-audit | `slop.hover-everything`：`:hover` 6 处（`workbench.css` 的 `a:hover`、`.btn:hover`、`.btn--primary:hover` + Unfold 模板 hover 工具类） | 与 2026-12-27 基线相同；本轮未新增 hover 规则，保留并登记理由 |
| low | design-audit（lead_detail） | `touch-target-comfort`：mobile-360/390 下 3 个行内链接（面包屑/来源链接/证据链接）高度 24–43px | 行内文字链接语义保留；`:focus-visible` 2px 焦点环与 44px 胶囊按钮/表单控件已覆盖主要操作；记为 accepted low |
| low | design-audit（lead_detail） | `card-kit`：8/8 圆角/阴影面板共享同一签名（24px 圆角 + 暖棕 rest 阴影） | 这是 warm-tactile 案卷台「全部面板同一张纸」的既有单一深度机制（D23），保留 |
| 人工（观察） | lead_detail 1440×900 | 首屏落点在「JD 特征与搜索查询」结束，「开始 AI 比对」按钮需下滚一屏（整页 3049px） | 流程要求先核对 JD/特征再比对；保留当前顺序，若后续希望首屏直接触发可比对，需产品侧确认信息取舍 |
| 人工（观察） | leads 390 | 4 张统计卡在 390 为单列（约 4×100px 高度），统计信息偏长 | 与既有首页卡片在 390 的单列策略一致，无横向滚动；可接受 |
| 已修 | 看图迭代 | 筛选面板纵向拉长（`flex-direction` 被 `.form` 覆盖）、统计卡 3+1、元信息 200% 字号横向溢出（390=529px / 横屏 844=1041px） | 已修并复测：design 4 页 0 high/medium，mobile 4 页 0 findings |
| 已修 | 独立走查 step 7 | 已排除候选仍显示「确认雇主」按钮 | 模板条件改为仅 `pending` 渲染确认表单；补断言（先红后绿）+ 金路径脚本断言 |
| 已修 | 独立走查 step 12 | 文档原用 `demo_lead` 验证越权与实际权限范围冲突 | `docs/leads/使用与验收.md` 步骤 12 改为创建跨范围账号 `walkthrough_other`（`east-1-a` + scope=1）验证 0 行 + 403 + `permission_denied` 审计 |
| 人工（验收） | AC-10 / OC-1 | 用户本人浏览器实操与截图确认 | 待用户回执；结果记录于契约 #66 证据与下方「用户验收」 |

## 用户验收

- 2026-12-28：已向用户发出验收请求（ask_user `ask_07d2bd374abce028c2bc2eee`），用户选择 **「本次先不验收」**：不记录 by=user 验收回执、不提交 deliverable 阶段门、不执行 release:check / record_review，保留当前交付状态。因此 OC-1 与 AC-10 在契约 #66 中记为 blocked（OC-1 的 fresh-agent 独立走查已 12/12 通过并记录；用户本人浏览器实操与截图确认待后续）。
