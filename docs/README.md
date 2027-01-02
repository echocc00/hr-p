# hr-p · 项目地图

> 定位：HRP 猎头 AI 辅导工作台（顾问侧工作台 + 管理后台）
> 当前版本：`v0.2.0`（tag `v0.2.0-django-rebuild`）· 2027-01-01 第四轮审计整改后
> 现行代码：`django/`（Django 5.2 LTS + HTMX）@ `main`；旧 FastAPI + Vue 栈已从 `main` 移除，冻结于 tag `v0.1.0-fastapiadmin-maintenance` 与分支 `maintenance/fastapiadmin`

## 先读这几份

1. 项目总览（能做什么、阶段进度、架构图、快速开始、验收门）→ [../README.md](../README.md)
2. 新工程运行说明（冷启动 / 演示账号 / 路由 / 配置 / 测试）→ [../django/README.md](../django/README.md)
3. 设计契约（视觉方向、tokens、各页面 Signature）→ [../django/DESIGN.md](../django/DESIGN.md)
4. 决策记录（append-only）→ [decisions.md](decisions.md)
5. 代码与安全审计结论（历史 F1–F14）→ [reviews/2026-12-29-vc-audit-hrp.md](reviews/2026-12-29-vc-audit-hrp.md)；2026-12-31 两轮与 2027-01-01 第三、四轮整改状态与验证边界 → [reviews/2026-12-31-remediation.md](reviews/2026-12-31-remediation.md)、[reviews/2026-12-31-remediation-round2.md](reviews/2026-12-31-remediation-round2.md)、[reviews/2027-01-01-remediation-round3.md](reviews/2027-01-01-remediation-round3.md)、[reviews/2027-01-01-remediation-round4.md](reviews/2027-01-01-remediation-round4.md)

## 现行模块「使用与验收」

| 文档 | 一句话 |
|---|---|
| [firstcall-chain/使用与验收.md](firstcall-chain/使用与验收.md) | 首轮深度沟通 5 节点链路：主流程、负例、已知边界 |
| [leads/使用与验收.md](leads/使用与验收.md) | 职位线索挖掘：导入、AI 比对、确认/转案件 |
| [outreach/使用与验收.md](outreach/使用与验收.md) | 多轮个性化触达：固定 4 轮生成、编辑确认、发送与回复/电话闭环 |
| [outreach/自动查找使用与验收.md](outreach/自动查找使用与验收.md) | 自动查找联系方式：A 公开网页 / B 第三方 / C 社交检索与人工采纳 |
| [signals/使用与验收.md](signals/使用与验收.md) | 市场信号判断 → 线索 → 触达全链路：signals 判断域、人工审核/反馈、转线索、线索建触达目标与来源事实带入 |

## 使用指南

| 文档 | 一句话 |
|---|---|
| [guides/使用指南.md](guides/使用指南.md) | 图文版使用指南：功能与场景架构图、每个功能做什么/能实现什么/怎么用、信号与线索组合提效（工作台内「使用指南」页同源） |
| [guides/2027-01-02-lead-signal-scenarios.md](guides/2027-01-02-lead-signal-scenarios.md) | 「线索」与「信号」使用场景、能力边界与结合提效（文字版） |

## 设计与计划

| 文档 | 一句话 |
|---|---|
| [plans/2026-12-26-django-rebuild-design.md](plans/2026-12-26-django-rebuild-design.md) | Django 新工程顶层设计（11 域模型、权限、审计、数据流） |
| [plans/2026-12-26-django-rebuild.md](plans/2026-12-26-django-rebuild.md) | Django 新工程 Task 1–6 实施与验收计划 |
| [plans/2026-12-26-firstcall-chain-design.md](plans/2026-12-26-firstcall-chain-design.md) | 首轮深度沟通 5 节点链路设计（节点输入/输出、来源覆盖、过期规则） |
| [plans/2026-12-26-firstcall-chain.md](plans/2026-12-26-firstcall-chain.md) | 首轮深度沟通 5 节点链路实施计划 |
| [plans/2026-12-28-lead-mining-design.md](plans/2026-12-28-lead-mining-design.md) | 职位线索挖掘设计（导入、特征、候选还原、转案件） |
| [plans/2026-12-28-lead-mining.md](plans/2026-12-28-lead-mining.md) | 职位线索挖掘实施计划 |
| [plans/2026-12-28-outreach-design.md](plans/2026-12-28-outreach-design.md) | 多轮触达设计（4 轮节奏、事实对齐、状态机） |
| [plans/2026-12-28-outreach.md](plans/2026-12-28-outreach.md) | 多轮触达实施计划 |
| [plans/2026-12-28-outreach-lookup-design.md](plans/2026-12-28-outreach-lookup-design.md) | 自动查找联系方式设计（A/B/C 三路、候选与采纳） |
| [plans/2026-12-28-outreach-lookup.md](plans/2026-12-28-outreach-lookup.md) | 自动查找联系方式实施计划 |
| [plans/2027-01-02-market-lead-signal-chain-design.md](plans/2027-01-02-market-lead-signal-chain-design.md) | 市场信号判断 → 线索 → 触达 顶层设计（模块卡 / 场景 / UI-SPEC / 13 项自检） |
| [plans/2027-01-02-market-lead-signal-chain.md](plans/2027-01-02-market-lead-signal-chain.md) | 市场信号判断 → 线索 → 触达 实施计划（Task 1–5） |

## 调研与选型

| 文档 | 一句话 |
|---|---|
| [research/2026-12-26-refactor-from-scratch-recompare.md](research/2026-12-26-refactor-from-scratch-recompare.md) | 从零重构再对比：方案 A1（Django）胜出与 §7.2 蓝图 |
| [research/2026-12-26-refactor-stack-constraint-django-vs-sqladmin.md](research/2026-12-26-refactor-stack-constraint-django-vs-sqladmin.md) | 技术栈约束对比：Django vs SQLAdmin |
| [research/2026-12-26-django-rebuild-reuse.md](research/2026-12-26-django-rebuild-reuse.md) | cookiecutter-django + Unfold 整轮子选型与模块拆分 |
| [research/2026-12-26-first-deep-call-reuse.md](research/2026-12-26-first-deep-call-reuse.md) | 首轮深度沟通要点（旧栈初版）复用调研 |
| [research/2026-12-26-firstcall-chain-reuse.md](research/2026-12-26-firstcall-chain-reuse.md) | 5 节点链路复用调研 |
| [research/2026-12-27-social-platform-reuse.md](research/2026-12-27-social-platform-reuse.md) | 社交平台公开主页检索复用调研（Maigret 等） |
| [research/2026-12-28-lead-mining-reuse.md](research/2026-12-28-lead-mining-reuse.md) | 职位线索挖掘复用调研 |
| [research/2026-12-28-liepin-crawl-api.md](research/2026-12-28-liepin-crawl-api.md) | 猎聘「猎头发布」低频抓取调研 |
| [research/2026-12-28-outreach-reuse.md](research/2026-12-28-outreach-reuse.md) | 多轮触达复用调研 |
| [research/2026-12-28-outreach-scenario.md](research/2026-12-28-outreach-scenario.md) | 多轮触达场景推演 |
| [research/2026-12-28-contact-lookup-providers.md](research/2026-12-28-contact-lookup-providers.md) | 第三方联系方式服务商对比（PDL 等） |
| [research/2026-12-28-search-gateway-integration.md](research/2026-12-28-search-gateway-integration.md) | 搜索网关接入调研（通用 HTTP JSON 适配） |
| [research/2026-12-28-maigret-verification.md](research/2026-12-28-maigret-verification.md) | Maigret 实跑验证记录 |
| [research/2026-12-29-bocha-a-path-integration.md](research/2026-12-29-bocha-a-path-integration.md) | Bocha（博查）A 路公开网页检索接入记录 |
| [research/2027-01-02-market-lead-agent-handoff.md](research/2027-01-02-market-lead-agent-handoff.md) | 市场线索agent项目可复用资产、实现链路与融入 hr-p 交接评估 |
| [research/2027-01-02-market-lead-signal-chain-reuse.md](research/2027-01-02-market-lead-signal-chain-reuse.md) | 市场信号判断 → 线索 → 触达复用与零基比较（winner=新建 hrp/signals 纵切） |
| [research/2027-01-02-lead-vs-signal-same-input.md](research/2027-01-02-lead-vs-signal-same-input.md) | 同一组信息对比测试：「线索」vs「信号」的输出与定位差异 |

## 审查与复盘

| 文档 | 一句话 |
|---|---|
| [reviews/2026-12-31-remediation.md](reviews/2026-12-31-remediation.md) | 2026-12-31 审计全量整改记录（逐项已修/部分/保留、验证与未验证边界） |
| [reviews/2026-12-31-remediation-round2.md](reviews/2026-12-31-remediation-round2.md) | 2026-12-31 第二轮审计整改记录（部署/生产 Fake、登录限速与可信代理、导入/响应边界、来源窄置空） |
| [reviews/2027-01-01-remediation-round3.md](reviews/2027-01-01-remediation-round3.md) | 2027-01-01 第三轮审计整改记录（fail-closed 异常映射、原文写放大、Docker/CI 加固、反代链演练） |
| [reviews/2027-01-01-remediation-round4.md](reviews/2027-01-01-remediation-round4.md) | 2027-01-01 第四轮审计整改记录（HEALTHCHECK 判据与端口、migrate_safe 锁等待/解锁、PDL 提前截断、代理归一与清洗边界） |
| [reviews/2026-12-29-vc-audit-hrp.md](reviews/2026-12-29-vc-audit-hrp.md) | 全项目代码与安全审计（历史快照 F1–F14，文首有复核状态） |
| [reviews/2026-12-26-django-rebuild-final.md](reviews/2026-12-26-django-rebuild-final.md) | Django 新工程分层验证与最终结论 |
| [reviews/2026-12-26-firstcall-chain-ui-review.md](reviews/2026-12-26-firstcall-chain-ui-review.md) | 首轮链路 UI 视觉评审 |
| [reviews/2026-12-28-lead-mining-ui-review.md](reviews/2026-12-28-lead-mining-ui-review.md) | 线索挖掘 UI 视觉评审 |
| [reviews/2026-12-28-outreach-ui-review.md](reviews/2026-12-28-outreach-ui-review.md) | 触达 UI 视觉评审 |
| [reviews/2026-12-28-outreach-lookup-ui-review.md](reviews/2026-12-28-outreach-lookup-ui-review.md) | 自动查找 UI 视觉评审 |
| [reviews/2026-12-28-outreach-destructive.md](reviews/2026-12-28-outreach-destructive.md) | 触达破坏性走查 |
| [reviews/2026-12-28-outreach-lookup-destructive.md](reviews/2026-12-28-outreach-lookup-destructive.md) | 自动查找破坏性走查 |
| [retros/2026-12-26-django-rebuild.md](retros/2026-12-26-django-rebuild.md) | Django 重建 phase 复盘 |
| [retros/2026-12-27-firstcall-chain-ui.md](retros/2026-12-27-firstcall-chain-ui.md) | 首轮链路 UI phase 复盘 |

> `reviews/` 下还有各阶段的源码扫描（`*-ui-source.md`）、UI 评分（`*-ui-rubric.json`）、UI 审计报告（`report.md` / `report.json`）与覆盖率快照，均为历史验收产物，按需查阅。**历史逐屏截图已移出仓库**（仅保留 `docs/screenshots/` 3 张 README 展示用代表图），报告中的图片路径仅作历史索引。

## 历史资料（旧栈与早期阶段，仅作追溯）

| 文档 | 说明 |
|---|---|
| [firstcall/使用与验收.md](firstcall/使用与验收.md) | 首轮深度沟通要点（旧 FastAPI 栈初版口径） |
| [plans/2026-12-26-first-deep-call-design.md](plans/2026-12-26-first-deep-call-design.md)、[plans/2026-12-26-first-deep-call.md](plans/2026-12-26-first-deep-call.md) | 旧栈首版深度沟通设计与计划 |
| [plans/2026-12-27-social-platform.md](plans/2026-12-27-social-platform.md) | 社交平台检索计划（旧栈阶段） |
| [research/2026-12-26-framework-selection.md](research/2026-12-26-framework-selection.md) | 早期框架选型调研 |
| [wheel-first-方案-20261125.md](wheel-first-方案-20261125.md)、[wheel-first-方案-20261126-辅导工作台深化.md](wheel-first-方案-20261126-辅导工作台深化.md)、[wheel-first-方案-20261127-简历档案与作业面.md](wheel-first-方案-20261127-简历档案与作业面.md) | 早期旧栈阶段的复用调研 |
| [fastapiadmin/DESIGN-SPEC.md](fastapiadmin/DESIGN-SPEC.md)、[fastapiadmin/UI-ENGINEERING-SPEC.md](fastapiadmin/UI-ENGINEERING-SPEC.md)、[fastapiadmin/COVERAGE-PLAN.md](fastapiadmin/COVERAGE-PLAN.md) | 旧 FastAPI 栈前端规范（冻结） |
| [骨架验收清单.md](骨架验收清单.md)、[遗留债清单.md](遗留债清单.md) | 旧栈阶段验收与遗留清单（历史） |
| [迁移到Linux云主机.md](迁移到Linux云主机.md) | 旧栈部署笔记（历史） |
| [security/upstream-tracking.md](security/upstream-tracking.md) | 上游依赖跟踪记录（旧 FastAPI 栈历史文档） |
| [superpowers/plans/](superpowers/plans/) | 旧栈阶段实施计划（4 篇，历史） |

## 说明与交接

- 决策追加到 [decisions.md](decisions.md)；文档中出现的「契约 #67」「project 103」等编号来自本地 vc-ymode 证据台账，不在本仓库内，仓库内可查证据以设计/计划/审查文档与 `docs/retros/` 为准。
- 当前交接以 [../README.md](../README.md) 与 [../django/README.md](../django/README.md) 为准；本文件只做索引，不复述实施细节。
