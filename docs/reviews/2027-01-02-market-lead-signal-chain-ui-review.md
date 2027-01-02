# UI 审计与视觉评审记录：市场信号判断 → 线索 → 触达（2027-01-02）

> 契约 `#82`（`uiScope=surface`，AC-7..AC-10）。页面：`signal_list`、`signal_new`、`signal_detail`（快照由 `render_ui_snapshots --with-signals` 生成，沿用 `django/DESIGN.md` 方向 A 案卷台 · warm-tactile tokens，不重开方向卡）。
> 评审工具：`ui-design` 技能（`/Users/mac/.hermes/skills/creative/ui-design`，用户 2027-01-02 补全后）：`ui-source-audit.mjs`、`design-audit.mjs`、`mobile-audit.mjs`、`judge-rubric.mjs`。
> 视觉评审方式：本会话模型不支持直接读图，截图经 `mcode-tools` 图像理解连接器（`connector__matrix__describe_images`）逐张审阅并给出描述，主会话结合三把审计器报告与 DOM 实测填写六轴评分。

## 1. 审计执行结果（最终一轮，均基于最后一次模板/CSS 修改后的快照）

| 审计 | 命令 | 结果 | 产物 |
|---|---|---|---|
| ui-source-audit | `UI_DESIGN_DIR=/Users/mac/.hermes/skills/creative/ui-design UI_AUDIT_PREFIX=2027-01-02-market-lead-signal-chain bash scripts/verify_django_ui_audit.sh source` | **PASS**：`high=0, medium=0, low=1`（53 files，含使用指南 6 个模板；仅剩既有 `slop.hover-everything` 低级项） | `docs/reviews/2027-01-02-market-lead-signal-chain-ui-source.md/.json` |
| design-audit | `UI_AUDIT_PAGES="signal_list signal_new signal_detail" UI_SNAPSHOT_WITH_SIGNALS=1 bash scripts/verify_django_ui_audit.sh design` | **PASS**：三页均 `{}`（0 findings），各 6 视口截图 | `docs/reviews/2027-01-02-market-lead-signal-chain-ui/<page>/report.json` + 18 张截图 |
| mobile-audit | `bash scripts/verify_signal_mobile_audit.sh`（内部优先调用 ui-design 的 `mobile-audit.mjs`） | **PASS**：三页均 `{}`（安全区 / 键盘 / 200% 动态字号 / 横屏），各 5 张截图 | `docs/reviews/2027-01-02-market-lead-signal-chain-mobile/<page>/report.json` + 15 张截图 |
| judge-rubric | `UI_REVIEW_FILE=... UI_REVIEW_RUBRIC=... bash scripts/verify_django_ui_audit.sh review` | **PASS**：六轴 **24/30**，`judge-rubric --check` 通过 | `docs/reviews/2027-01-02-market-lead-signal-chain-ui-rubric.json` |

补充（同日，使用指南 `/guide/` 6 页：`guide_home`、`guide_signal`、`guide_lead`、`guide_case`、`guide_outreach`、`guide_combined`）：同一套工具复跑 `design`（6 页各 `{'low': 1}`，0 high/0 medium，各 6 视口截图）与 `mobile`（6 页均 `{}`，各 5 张截图）均 **PASS**；`guide_home` 的架构图在 1440×900 首屏完整显示（`svgBottom=794`），1024/768 宽无横向滚动，360/390 在 `.guide-diagram-wrap` 内横向滑动。产物：`docs/reviews/2027-01-02-market-lead-signal-chain-ui/guide_*/`、`docs/reviews/2027-01-02-market-lead-signal-chain-mobile/guide_*/`。

### 本轮根据审计/视觉评审修复的问题（修复后已复跑三把审计并复评）

1. **200% 根字号横屏（844）横向溢出 31px**（mobile-audit `signal_detail` · `mobile.dynamic-type-overflow`，875 in 844）：修复 `.signal-chips/.signal-run-meta/.signal-source .badge` 允许换行（`white-space: normal; overflow-wrap: anywhere; max-inline-size: 100%`），并把 `signal_detail` 的 `meta-list` 在窄屏（≤60rem）改为单列堆叠（`.signal-meta`）。
2. **`signal_list` 表格列宽折行**（视觉评审首轮发现）：`打开信号` 被拆成「打开信/号」、`demo_consultant` 断词、`2026-10-10` 断行、`最新判断` 的「待审核」拆行 → 对判断时点/负责人/操作列加 `cell-nowrap`，`最新判断` 列桌面端 `nowrap`（`.signal-latest`）。
3. **`signal_list` 统计卡 3+1 不齐**：`.signal-stats` 在 ≥60rem 改为 4 列，30rem–60rem 2 列，≤30rem 1 列；1440 下为整齐一行四卡。
4. **`signal_new` 字段高度失衡**：客户背景与团队背景两个同高 textarea 并排，判断时点单独成行并限宽（`.signal-judgment-at`）。

## 截图路径

design-audit 6 视口（360 / 390 / 768 / 1024 / 1440 / 1920），共 18 张：

- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_list/mobile-360.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_list/mobile-390.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_list/tablet-768.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_list/laptop-1024.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_list/desktop-1440.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_list/wide-1920.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_new/mobile-360.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_new/mobile-390.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_new/tablet-768.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_new/laptop-1024.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_new/desktop-1440.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_new/wide-1920.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_detail/mobile-360.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_detail/mobile-390.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_detail/tablet-768.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_detail/laptop-1024.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_detail/desktop-1440.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-ui/signal_detail/wide-1920.png`

mobile-audit 5 状态（390 安全区 / 390 键盘 / 390 200% 动态字号 / 844 横屏安全区 / 844 横屏 200% 动态字号），共 15 张：

- `docs/reviews/2027-01-02-market-lead-signal-chain-mobile/signal_list/mobile-390-safe-area.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-mobile/signal_list/mobile-390-keyboard.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-mobile/signal_list/mobile-390-dynamic-type.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-mobile/signal_list/landscape-844-safe-area.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-mobile/signal_list/landscape-844-dynamic-type.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-mobile/signal_new/mobile-390-safe-area.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-mobile/signal_new/mobile-390-keyboard.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-mobile/signal_new/mobile-390-dynamic-type.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-mobile/signal_new/landscape-844-safe-area.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-mobile/signal_new/landscape-844-dynamic-type.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-mobile/signal_detail/mobile-390-safe-area.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-mobile/signal_detail/mobile-390-keyboard.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-mobile/signal_detail/mobile-390-dynamic-type.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-mobile/signal_detail/landscape-844-safe-area.png`
- `docs/reviews/2027-01-02-market-lead-signal-chain-mobile/signal_detail/landscape-844-dynamic-type.png`

## 六轴评分

评分表：`docs/reviews/2027-01-02-market-lead-signal-chain-ui-rubric.json`（`judge-rubric --check`：**24/30**）。

| 轴 | 分数 | 依据 |
|---|---:|---|
| Philosophy | 4/5 | 三页同一句想法：先看原始材料与来源编号（S1..S3），再看 AI 待审判断，最后由顾问人工采纳/驳回；暖燕麦底 + 白卡片 + 陶土红强调的案卷气质贯穿三页。 |
| Hierarchy | 4/5 | `signal_list` 首屏先落四张统计卡与「新建市场信号」主按钮→筛选→列表；`signal_new` 首屏焦点为「线索原文」大文本域；`signal_detail` 按 原文→来源编号→AI 判断→人工审核 递进；扣分：1440 首屏看不到底部「采纳判断/驳回」，需滚动。 |
| Execution | 4/5 | 三把审计 0 findings；已修 200% 横屏徽标溢出、meta-list 挤压、列表列宽折行与新建页字段失衡；余 nit：AI 判断徽标与纯文字权重略突兀、灰字占位对比偏弱。 |
| Specificity | 5/5 | 介入条件（需求/猎头合作/供应商准入/岗位授权）、来源编号引用、决策路径（公司身份/目标客户属性/投入路径）是猎头尽调专有语言，非通用 CRM 可替换；视觉评审确认不像通用 SaaS 模板。 |
| Restraint | 4/5 | 陶土红仅用于 logo、当前导航、链接、徽标；无多余装饰与动效；扣分：`signal_detail` 的 AI 判断区块纵向平铺多个小节，扫读成本略高。 |
| Variety | 3/5 | 三页形态有区分（统计+筛选+软边表格 / 单卡片表单 / 多面板详情+介入条件表）；但 `signal_detail` 仍是同一 panel 纵向重复，建议把停止/重启条件、限制与缺口折叠或放侧栏。 |

**Verdict：Ship（可交付）**——三页在 warm-tactile 案卷台上成立；三把审计 0 high/0 medium；六轴 24/30。下一步可把 `signal_detail` 的人工审核按钮做 Sticky/双栏减少首屏滚动，并把次要块折叠。

## 首屏落点

- `signal_list`（1440）：四张统计卡一行（信号总数 / 待审核 / 需修订 / 已采纳，首卡带「新建市场信号」主按钮）→「筛选信号」面板（状态 + 关键词 + 筛选）→「信号列表」软边表格（信号 / 判断时点 / 状态 / 最新判断 / 负责人 / 操作）。
- `signal_new`（1440）：面包屑 →「信号材料与背景」单卡片：线索原文大文本域 → 客户背景/团队背景双列 → 判断时点（限宽单行）→ 创建信号主按钮 + 返回链接。
- `signal_detail`（1440）：面包屑 → 提示条 →「信号 #id」面板（状态徽标、判断时点/负责人/团队/已转线索、原文、客户/团队背景）→「来源编号」列表 →「AI 判断（待人工审核）」面板（开始判断 + 摘要/决定路径/理由/介入条件表/下一步/停止重启/限制）→ 人工审核 → 反馈留痕 → 转为线索 / 判断历史。

## accent 数量

未做像素级统计（图像连接器返回的是语义描述而非像素计数）；样式层面三页未新增裸色：新增 CSS 仅使用既有 `--space-*` / `--text-*` / `--color-*` / `--radius-*` 语义 token；ui-source-audit `color.repeated-literal` 类发现为 0（high/medium 0）。

## 是否通用

沿用 `django/DESIGN.md` 方向 A（案卷台 · Claude 暖色修订）tokens 与既有组件类（`panel` / `cards` / `stat` / `form` / `field` / `btn` / `badge` / `data-table data-table--stack` / `chain-list` / `meta-list` / `placeholder-note` / `form-errors` / `empty-state`）；无新字体、无新配色、无新动效编排；视觉评审结论：像面向猎头顾问的案卷式工作台，不像通用 SaaS 模板。

## 遗留问题

| 级别 | 来源 | 问题 | 处置 |
|---|---|---|---|
| 建议（低） | 视觉评审 | `signal_detail` 1440 首屏看不到「人工审核 / 采纳判断 / 驳回」，需向下滚动 | 后续可做 Sticky Action Bar 或双栏（左材料与推演 / 右审核面板）；本轮不改结构，登记遗留 |
| 建议（低） | 视觉评审 | `signal_detail` 的 AI 判断区块纵向平铺小节较多；停止/重启条件、限制与缺口可折叠 | 后续迭代优化扫读；本轮不改 |
| nit | 视觉评审 | 「动作：只核实决定性未知」徽标与「范围：范围未知」纯文字权重略突兀；表格灰字占位（「输入未提供」）对比偏弱 | 沿用既有 badge/ muted token，登记不阻塞 |
| nit | 视觉评审 | `signal_new` 顶部说明段落较长，可收纳为浅底 Callout | 后续可选优化 |

## 用户验收

待用户确认（ask_user 验收回执）后，将 AC-10 与 OC-1 记为 `pass / by=user`。
