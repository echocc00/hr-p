---
status: current
date: 2026-12-26
stage_target: deliverable
contract_id: 62
project_id: 103
---

# 视觉评审报告：首轮深度沟通转化 5 节点链路（AC-10）· 2026-12-26

> 评审人：主会话（self，按 ui-design Gate 3 看截图打分）；人工验收独立性：用户（`by=user`，见 vc-ymode 证据记录）。
> 证据目录：`docs/reviews/2026-12-26-firstcall-chain-ui/`（5 页 × 6 视口 design-audit）与 `docs/reviews/2026-12-26-firstcall-chain-mobile/`（5 页 mobile-audit：安全区/键盘/200% 动态字号）；源码审计：`docs/reviews/2026-12-26-firstcall-chain-ui-source.md`；六轴评分：`docs/reviews/2026-12-26-firstcall-chain-ui-rubric.json`（`judge-rubric --check` 通过，25/30）。
> 设计契约：`django/DESIGN.md`（signature：首轮深度沟通 5 节点链路）；风格：`enterprise-dense` × `workbench`；主入口：`/cases/<id>/`（`/cases/<id>/first-call/` 同链路聚焦）。

## 结论（Verdict）

**Ship（可交付，遗留均为 low 级）**：三把审计器 0 Blocker / 0 High / 0 Medium：
- `ui-source-audit`：27 files，high 0 / medium 0 / low 2（无暗色模式、hover 出现 9×）。
- `design-audit`（login/home/case_list/case_detail/first_call 各 6 视口）：0 high/critical/blocker；low 仅 login 1、home 1、case_detail 2、first_call 2（原 `touch-target-comfort` 已随判定表控件 44px 高度修复消失）。
- `mobile-audit`（5 页，安全区/键盘/200% 字号，共 25 张）：5 页全部 0 findings。

主流程成立：案件详情首屏是「5 节点链路概览 → 最终结果（沟通要点摘要 + 结构化话术）→ 5 个节点的输入/输出区」，节点互链（上游输出自动成为下游输入，上游更新后下游标过期）；原 6 步面试流程保留为次级入口（`面试流程（6 步）`）。首轮审计中 mobile-audit 曾报 `case_detail` 两项 HIGH（键盘弹起时 `textarea#resume-text` 底部 521.9px 超出可用区 508px；根字号 200% 时宽表把文档 `scrollWidth` 撑到 698px），已修复（`base.html` 聚焦/`visualViewport` 时滚动字段入可见区；`.table-wrap` 增加 `contain: paint`）并复跑全绿。

走查发现的节点 4 判定表问题（1280 视口「判定/强度」下拉只显首字、证据框截断）已修复：`.chain-points` 控件统一 44px 高度并设最小宽度（select `5.5rem`、证据 input `16rem`），节点 4 网格在桌面改为单列让 7 列判定表占整行宽度；重跑三把审计后 design-audit low 降为 login 1/home 1/case_detail 2/first_call 2、mobile-audit 5 页 0 findings；1280 视口实测表格与容器等宽（968px）、无表内横向滚动、判定/强度/证据控件宽 88/88/256px 且根文档 `scrollWidth=1280`。

## 截图路径

design-audit（1440 / 390 等 6 视口，全页截图）：

- `docs/reviews/2026-12-26-firstcall-chain-ui/case_detail/desktop-1440.png`、`docs/reviews/2026-12-26-firstcall-chain-ui/case_detail/wide-1920.png`、`docs/reviews/2026-12-26-firstcall-chain-ui/case_detail/mobile-390.png`
- `docs/reviews/2026-12-26-firstcall-chain-ui/first_call/desktop-1440.png`、`docs/reviews/2026-12-26-firstcall-chain-ui/first_call/tablet-768.png`、`docs/reviews/2026-12-26-firstcall-chain-ui/first_call/mobile-390.png`
- `docs/reviews/2026-12-26-firstcall-chain-ui/home/desktop-1440.png`
- `docs/reviews/2026-12-26-firstcall-chain-ui/login/mobile-390.png`
- `docs/reviews/2026-12-26-firstcall-chain-ui/case_list/desktop-1440.png`

mobile-audit（安全区 / 键盘 / 200% 动态字号）：

- `docs/reviews/2026-12-26-firstcall-chain-mobile/case_detail/mobile-390-safe-area.png`、`docs/reviews/2026-12-26-firstcall-chain-mobile/case_detail/mobile-390-keyboard.png`、`docs/reviews/2026-12-26-firstcall-chain-mobile/case_detail/mobile-390-dynamic-type.png`
- `docs/reviews/2026-12-26-firstcall-chain-mobile/first_call/mobile-390-keyboard.png`、`docs/reviews/2026-12-26-firstcall-chain-mobile/first_call/landscape-844-dynamic-type.png`
- `docs/reviews/2026-12-26-firstcall-chain-mobile/home/mobile-390-safe-area.png`、`docs/reviews/2026-12-26-firstcall-chain-mobile/login/landscape-844-safe-area.png`

## 六轴评分

| 轴 | 分数 | 证据 |
|---|---|---|
| Philosophy | 4/5 | 页面围绕「5 个节点逐级输入输出、下游自动消费上游、上游更新下游过期」组织：概览条给全局状态，最终结果区置顶汇总，节点区一组输入/输出双列；首页与列表仍是通用统计/表格壳。 |
| Hierarchy | 4/5 | 1440 首屏落点是案件标题 → 5 节点链路条（当前节点高亮）→ 最终结果双列（沟通要点摘要 / 结构化话术）；390 端顺序不变、链路条竖排 5 行；页面较长且最终结果与节点 5 同内容重复一次。 |
| Execution | 4/5 | hairline 面板、双列网格（≥60em 才分双列，节点 4 例外单列让判定表占整行）与间距一致，无横向滚动；判定表控件 44px 高且 1280 下完整显示；残留 low：字号阶梯 14→16→18 跳级、1440 下正文行宽约 49.6 中文字/行。 |
| Specificity | 5/5 | 结构与文案只能属于本产品：5 个节点名（简历分析/网搜事实/动力阻力分析/沟通要点/结构化话术）、M1–M10/R1–R10 预判表、C1–C4 收尾四问、开场 30 秒不推职位的约束直接长在版式与字段里。 |
| Restraint | 4/5 | 单 accent（蓝色）只用于当前节点与主生成按钮，无渐变无阴影；状态徽标绿色描边在链路条/节点头/最终区各出现一次（共 11 处），略重复但承担扫读状态功能。 |
| Variety | 4/5 | 形状有变化：状态 chip 条、最终结果双列摘要+话术、节点 1 双 textarea 表单、节点 2 材料列表+表格输出、节点 3 宽表、节点 4 判定表单（20×3 控件，桌面独占整行）、空态说明块；5 个节点仍共用同一 shell。 |

## 首屏落点

- 案件详情（1440×900）：第一落点是页头案件标题「高级后端工程师(演示案件)」；第二落点是链路概览条的 5 个状态 chip（第 5 个「结构化话术」带 accent 高亮与 `aria-current`）；第三落点是最终结果区左列「沟通要点摘要」与右列「结构化话术（开场/切入/过渡）」。
- 首轮沟通聚焦页（`/cases/1/first-call/`）：面包屑「案件列表 / C-DEMO-001 / 首轮沟通」下与案件详情同链路；首屏落点一致。
- 390 手机端：顶部条（HRP 工作台 + 导航）→ 案件标题/负责人/数据范围 → 链路条竖排 5 行 → 最终结果区；无横向滚动，键盘弹起时首个输入框自动滚入可见区，200% 字号下宽表在自身容器内横向滚动。
- 首页/登录/案件列表：仅文案更新（首页状态面板改为「首轮深度沟通转化链路已接入」，登录页脚去掉「骨架阶段」），结构不变。

## accent 数量

- 每屏 accent 强调仅 1 组：案件详情/首轮沟通页是当前节点 chip（`--color-accent-soft` 底 + accent 边）与主按钮「生成/重新生成简历分析」（实心 accent）；`aria-current` 在 5 节点中只标 1 个。
- 状态色仅用于语义：`--color-success`（已生成徽标）、`--color-danger`（过期徽标与过期节点左边条，本组全已生成截图未触发）；无第二强调色、无渐变、无 rest 阴影。

## 是否通用

**不通用**：5 节点链路的节点顺序、输入输出列、M/R 编号表和收尾四问直接绑定猎头首轮沟通方法论；页面文案与 seed 数据（C-DEMO-001、高级后端工程师(演示案件)、demo_consultant、仅本人）也说明这是内部工作台。换成通用后台后链路条、判定回填和结构化话术的版式语义都不成立。仍偏「长表单页」：最终结果与节点 5 重复、桌面整页约 9600px / 手机约 21000px，后续如需更轻可折叠节点输出。

## 遗留问题

| 等级 | 来源 | 问题 | 处置 |
|---|---|---|---|
| low | ui-source-audit | `a11y.no-dark-mode`：未定义深色主题 | 本阶段不做暗色（DESIGN.md 只声明浅色 enterprise-dense）；如需要另立任务映射 semantic token |
| low | ui-source-audit | `slop.hover-everything`：`:hover` 出现 9 次（rail 链接、按钮、输入、chip 等） | 均绑定可交互控件；chip 的 hover 是新链路交互，保留并记录理由 |
| low | design-audit | `type.scale-unstepped`：login 14→18px；case_detail/first_call 14→16→18px | 18px 为 `--text-xl`/面板标题档，沿用骨架阶段字号体系，未在本任务改动 token 阶梯 |
| low | design-audit | `type.measure-length`：home 1 处、case_detail/first_call 各 3 处正文行宽 49.6 中文字/行 | 1440 下双列内容列自然宽度约 694px；可读性可接受，后续需要时给最终结果列加 `max-inline-size` |
| — | 人工评审 | 最终结果区与节点 5 输出内容重复（同一份结构化话术展示两次） | 有意设计：顶部汇总供直接照念，节点 5 保留输入输出契约与追溯；后续可折叠节点输出 |
| — | 人工评审 | 桌面整页约 9600px、手机约 21000px（5 节点 20 点判定表 + 宽表） | 可接受：节点间用锚点 chip 跳转；后续版本可加节点折叠或分步视图 |
| — | 人工评审 | 判定表 20 点×3 控件在 390 端横向滚动 | `.table-wrap` 内横向滚动，已验证 200% 字号不撑破页面；真机验收确认可操作 |

## What's working（值得保留）

- 5 节点链路条是新的 signature：编号 + 节点名 + 状态徽标 + `aria-current` 当前步，桌面同排 5 个、390 竖排且无横向滚动。
- 节点卡「输入 | 输出」双列 + 「上游：… · 当前版本：vN」元信息，把 IO 契约和版本追溯直接放在界面上；过期/未就绪都有 `role="status"` 说明条。
- 节点 4 判定表在桌面独占整行宽度：20×3 控件（判定/强度/证据）完整可见，判定与强度下拉宽 5.5rem、证据输入宽 16rem、控件高 44px，1280 视口无表内横向滚动。
- 最终结果区把「沟通要点摘要（速览/问题类型/目标/切入点/命中动力阻力/收尾四问/注意点）」与「结构化话术（开场/切入/过渡/动力试探/阻力消除/异议应对/收尾/岗位推荐）」并排，一屏可照念。

## Could not verify

- 真实 iPhone 键盘/Safe Area 与读屏软件朗读仅由 mobile-audit 的 Chromium CDP 模拟验证，未在真机/读屏上人工走查。
- 真实 LLM 网关（`HRP_LLM_BASE_URL` 指向 OpenAI 兼容服务）返回的文本渲染效果未纳入本组截图；截图使用本地 `FakeLLMClient` 确定性输出（mock 网关场景已验证真实 HTTP 适配器）。
- 用户本人浏览器验收的具体操作与结论以 vc-ymode 证据中的 `by=user` 记录为准。
