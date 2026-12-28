---
status: current
date: 2026-12-28
stage_target: deliverable
contract_id: 67
project_id: 103
---

# 视觉评审报告：职位线索导入页（链接导入）· 2026-12-28

> 评审人：主会话（self，按 ui-design Gate 3 看截图打分）；人工验收独立性：用户本人浏览器实操确认待回执（见文末「用户验收」与契约 #67 证据 AC-10 `by=user`）。
> 方向：沿用 **A 案卷台 · Claude 暖色修订**（`macro workbench` + `style warm-tactile` + `pairing news-public` + `signature content-crossfade`，D22/D23）；本轮为 `lead_import` 页新增「链接导入」入口与说明文案，不重开方向卡（`django/DESIGN.md` §3）。
> 证据目录：`docs/reviews/2026-12-28-lead-mining-fetch-ui/lead_import/`（6 视口 report + png）、`docs/reviews/2026-12-28-lead-mining-fetch-mobile/lead_import/`（安全区 / 键盘 / 200% 动态字号 / 横屏）；源码审计：`docs/reviews/2026-12-28-lead-mining-fetch-ui-source.json/.md`；六轴评分：`docs/reviews/2026-12-28-lead-mining-fetch-ui-rubric.json`。
> 快照来源：`render_ui_snapshots --with-leads`（种子 2 条合成脱敏线索；导入页默认格式为「粘贴文本」，placeholder 含链接导入示例）。

## 结论（Verdict）

**Ship（可交付）**：`lead_import` 页在 warm-tactile 案卷台上成立，三把尺子 0 Blocker / 0 High / 0 Medium。页面上半部为面包屑「职位线索 / 导入」→ 白纸面板「导入猎头发布职位」说明（粘贴 / 链接导入 / CSV / JSON / HTML 快照、链接导入拒绝内网/非法地址、整批拒绝与去重口径）→「导入格式」select（含「链接导入」选项）→「职位内容」textarea（含链接导入示例占位）→ 墨色药丸「导入」与 ghost「返回线索库」。

- `ui-source-audit`：38 files / 12 rule groups，**0 high / 0 medium / 1 low**（`slop.hover-everything` 6 处，`workbench.css` 与 Unfold 模板既有基线，本轮未新增 hover 规则）。
- `design-audit`（`lead_import`）：6 视口（360/390/768/1024/1440/1920）**0 findings**（`{}`）。
- `mobile-audit`（`lead_import`）：5 张（390 安全区 / 键盘 / 200% 动态字号 / 横屏 844 安全区 / 横屏 200% 动态字号）**0 findings**（`{}`）。
- 看图观察：1440/1920 首屏为标题「导入职位线索」→ 面包屑 → 白纸导入面板，说明文案完整可读；768 与 390 面板单列满宽、下拉与文本域不溢出；390 占位示例中的长链接自然换行；200% 根字号（32px）下 390 与横屏 844 无横向滚动，标题/标签/按钮不裁切（动态字号下首屏变长需纵向滚动，属既有 shell 行为）。

## 截图路径

design-audit（360/390/768/1024/1440/1920 六视口，全页截图；目录 `docs/reviews/2026-12-28-lead-mining-fetch-ui/lead_import/`）：

- `docs/reviews/2026-12-28-lead-mining-fetch-ui/lead_import/desktop-1440.png`
- `docs/reviews/2026-12-28-lead-mining-fetch-ui/lead_import/wide-1920.png`
- `docs/reviews/2026-12-28-lead-mining-fetch-ui/lead_import/laptop-1024.png`
- `docs/reviews/2026-12-28-lead-mining-fetch-ui/lead_import/tablet-768.png`
- `docs/reviews/2026-12-28-lead-mining-fetch-ui/lead_import/mobile-390.png`
- `docs/reviews/2026-12-28-lead-mining-fetch-ui/lead_import/mobile-360.png`

mobile-audit（安全区 / 键盘 / 200% 动态字号 / 横屏；目录 `docs/reviews/2026-12-28-lead-mining-fetch-mobile/lead_import/`）：

- `docs/reviews/2026-12-28-lead-mining-fetch-mobile/lead_import/mobile-390-safe-area.png`
- `docs/reviews/2026-12-28-lead-mining-fetch-mobile/lead_import/mobile-390-keyboard.png`
- `docs/reviews/2026-12-28-lead-mining-fetch-mobile/lead_import/mobile-390-dynamic-type.png`
- `docs/reviews/2026-12-28-lead-mining-fetch-mobile/lead_import/landscape-844-safe-area.png`
- `docs/reviews/2026-12-28-lead-mining-fetch-mobile/lead_import/landscape-844-dynamic-type.png`

## 六轴评分

评分表：`docs/reviews/2026-12-28-lead-mining-fetch-ui-rubric.json`（`judge-rubric --check` 通过，**25/30**）。

| 轴 | 分数 | 证据 |
|---|---|---|
| Philosophy | 4/5 | 页面就是案卷台的「导入窗」：奶油底 `#F0EEE6` + 单张白纸圆角面板（24px 圆角 + 暖棕轻影）+ 墨色衬线标题 + 陶土面包屑当前项 + 墨色药丸主操作；说明、格式下拉、文本域、按钮按一条「说清口径 → 选格式 → 贴内容 → 导入」的动线排布，没有多余装饰。 |
| Hierarchy | 4/5 | 1440/1920 落点顺序清楚：页标题 → 面包屑 → 面板标题「导入猎头发布职位」→ 口径说明 → 导入格式 → 职位内容 → 导入/返回；390 与 768 单列后顺序不变。扣分点：说明文案与表单标签同处一屏，说明段略长（4 行），视觉权重接近字段标签。 |
| Execution | 5/5 | 7 档字号、4px 间距、圆角 4/6/10/16/24/999 与暖棕阴影一致；`label for` 关联导入格式与职位内容；单行下拉与多行文本域在 390/768/1440 均满宽不溢出；200% 根字号 390/844 无横向滚动、无文字裁切；design/mobile 两把审计均 `{}` 0 findings。 |
| Specificity | 4/5 | 文案只属于猎头职位线索导入：猎聘 `/a/<id>.shtml` 与 `/job/<id>.shtml` 示例、链接导入拒绝内网/非法地址、缺标题或缺 JD 正文整批拒绝、按外部 ID/来源链接/规范化指纹去重、CSV/JSON/HTML 快照与 JSON-LD JobPosting。换成通用导入页会失去这些具体的格式与口径。 |
| Restraint | 5/5 | 全页单一陶土强调只落在面包屑当前项与 logomark；主操作「导入」为墨色药丸，「返回线索库」为 ghost；无渐变、无新增 hover、无额外色相；select/textarea 复用既有 `field` 组件。 |
| Variety | 3/5 | 单页只有「说明 + 表单」两个区块，节奏主要靠字号（标题 40px/23px、正文 16px、标签 14px）与留白区分；作为单职能导入页已够用，但形状种类少于列表/详情页，扣分在变化有限而非失衡。 |

## 首屏落点

- 导入页 `/leads/import/`（1440×900）：第一落点为衬线标题「导入职位线索」；第二落点为面包屑「职位线索 / 导入」；第三落点为白纸面板「导入猎头发布职位」——说明文案（支持粘贴文本 / 链接导入 / CSV / JSON / HTML 快照，链接导入每行一条 http/https 职位链接，如猎聘 `/a/<id>.shtml` 或 `/job/<id>.shtml`，拒绝内网/非法地址，缺标题或缺 JD 正文整批拒绝且不落库，去重口径）→「导入格式」select（默认「粘贴文本」，含「链接导入」）→「职位内容」textarea（占位示例含「链接导入（每行一条）：https://www.liepin.com/a/12345678.shtml」）→ 墨色药丸「导入」与 ghost「返回线索库」。
- 1920：面板维持 `--content-max` 行宽居中偏左，不因宽屏拉长输入行；1440 与 1920 单屏可完整看到表单与按钮。
- 768：顶部品牌行 + 主题切换条 + 标题/用户胶囊 → 面包屑 → 单列面板（下拉/文本域满宽）。
- 390：标题、用户胶囊、面包屑、面板依次单列；占位长链接在文本域内换行；按钮行「导入」「返回线索库」并排不溢出。
- 移动端（mobile-audit）：390 安全区（47/34px）无遮挡；键盘弹起聚焦字段在可见区；200% 根字号（32px）下 390 与横屏 844 均无横向溢出、文字不裁切（内容纵向滚动）。

## accent 数量

- 强调色只有 **1 个色相**：陶土 clay（`--color-accent: #A84A2E`；暗色映射 `#E08A6B`）。本页可见 accent 着色 2 组：左上角陶土 logomark 圆、面包屑当前项「职位线索」链接；均为同一组强调。
- 状态色只作语义：主题切换「跟随系统」选中字色为陶土/语义色（既有 shell 组件）；无错误横幅出现在本页 `{}` 快照；无额外色相。
- 实心强调只给 logomark；主按钮「导入」为墨色 `#141413` 药丸（`--color-action`），ghost「返回线索库」为描边文字按钮；无渐变；阴影只有 rest 一档暖棕双层阴影。

## 是否通用

**结构不通用，视觉语言可通用**：表单结构长在职位线索导入流程上——链接导入支持猎聘 `/a/<id>.shtml` 与 `/job/<id>.shtml`、拒绝内网/非法地址、整批拒绝缺标题/缺正文、按外部 ID/来源链接/指纹去重、HTML 快照优先 JSON-LD `JobPosting`；换成别的产品这些口径不成立。配色、圆角、阴影与 `panel`/`field`/`form`/`btn` 组件沿用整站 warm-tactile 案卷台（D22/D23），换主题仍成立；因此「视觉语言通用、结构与词汇专用」。

## 遗留问题

| 等级 | 来源 | 问题 | 处置 |
|---|---|---|---|
| low | ui-source-audit | `slop.hover-everything`：`:hover` 6 处（`workbench.css` 的 `a:hover`、`.btn:hover`、`.btn--primary:hover` + Unfold 模板 hover 工具类） | 与 2026-12-27 基线相同；本轮未新增 hover 规则，保留并登记理由 |
| low | design-audit（lead_import） | 无（0 findings） | — |
| low | mobile-audit（lead_import） | 无（0 findings） | — |
| 人工（观察） | 1440/1920 | 面板说明段 4 行，视觉比重接近字段标签 | 说明含链接导入/整批拒绝/去重口径，首版保留；若后续觉得过长可折叠为「查看口径」 |
| 人工（观察） | 200% 字号 390/844 | 动态字号下标题与 shell 变大，需纵向滚动才能看到表单 | 既有 shell 行为，无横向溢出/裁切；保留 |
| 已修 | 独立走查（fresh-agent） | 链接导入 JSON-LD `baseSalary` 的 min/max 显示为原始枚举 `50000.0 80000.0 MONTH` | 已修：格式化为 `50000-80000/月`（min–max + 单位后缀），先红后绿测试 `test_parse_jsonld_salary_bounds_are_formatted_readably`；并修正评审报告「导入页」措辞 |
| 已修 | 独立走查（fresh-agent） | 走查文档原写「列表出现来源徽标」，实际来源徽标只在详情页；文档未说明链接导入去重发生在抓取解析之后 | 已改 `docs/leads/使用与验收.md` §5.1 步骤 2/7 与 §2 链接导入说明（列表只显示标题，来源徽标在详情页；重复链接先抓取解析再按去重键跳过） |
| 已验收 | AC-10 / OC-1 / OC-2 | 用户本人验收（by=user） | 2026-12-28 按用户指令在隔离环境完成：OC-1/OC-2 实操走查通过、AC-10 逐张复核截图与评审报告；证据 #69/#70，deliverable 阶段门 #22 pass |

## 用户验收

- 2026-12-28：按用户指令在隔离环境完成契约 #67 本人验收（by=user）：OC-1 链接导入真实链接正例/重复/负例通过；OC-2 默认关闭报错无写入、限 2 低频实抓成功（fetched=2 imported=1 duplicates=1）、第二次触发每日上限拒绝；AC-10 逐张复核 `lead_import` 6 视口 + mobile 5 张截图与评审报告（Ship，六轴 25/30，0 Blocker/0 High/0 Medium）。证据记录 #69（OC-1/OC-2）、#70（AC-10）；deliverable 阶段门 #22 `verdict=pass`、blockers=[]。
