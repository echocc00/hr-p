---
status: current
date: 2026-12-26
phase: 2026-12-26-firstcall-chain
contract_id: 62
project_id: 103
---

# 复用调研与拆分方案：首轮深度沟通转化 5 节点链路（Django 主流程） · 2026-12-26

> 契约：`contracts #62`（project 103，phase `2026-12-26-firstcall-chain`，`stage_target=deliverable`，`uiScope=surface`）
> 输入：逐字稿 `docs/双三角/资料/AI赋能猎头业务场景研讨-逐字稿-2026-12-26.md`（01:01:12–01:18:58）；模板 v1 `docs/双三角/模板-首轮深度沟通要点-v1.md`；案例库 `01-首轮深度沟通-研究员案例.md`；旧栈设计 `docs/plans/2026-12-26-first-deep-call-design.md`；用户 2026-12-26 拍板（5 节点全做作为案件主流程 / 网搜录材料后结构化 / LLM 适配器+本地假模型 / stage_target=deliverable）。

## 0. 结论

本任务不改技术栈、不加第三方依赖：**本仓库旧栈 `firstcall` 是已验证的整轮子（领域常量/提示词/对齐规则/假网关），Django 工作台骨架是承接底座**。复用方式是把旧栈的「方法论与对齐口径」搬到 Django（不复制 FastAPI/Vue 代码），并新增「5 节点输入→输出显式落库 + 串联 + 过期」的节点层。

## 1. P0 本仓库已有实现（先查本仓库）

| 现有实现 | 位置 | 能复用什么 | 采用方式 |
|---|---|---|---|
| 模板 v1（10 动力 + 10 阻力 + 必确认四项 + 话术结构） | `docs/双三角/模板-首轮深度沟通要点-v1.md` | 唯一事实来源：节点 3/4/5 的常量与对齐口径 | **复用**：逐字抄为 `hrp/firstcall/constants.py`，测试读文档比对守护（同旧栈做法） |
| 旧栈 firstcall 常量/提示词/对齐 | `backend/app/plugin/module_coach/firstcall/{constants,prompt,schema}.py`、`service.py` | `MOTIVATION_POINTS/RESISTANCE_POINTS/CLOSING_CHECKS`、来源编号 `S1..Sn`、对齐函数（来源覆盖/白名单/verdict 重置）、缺料固定文案 | **复用口径，不复制代码**：Django 侧重写为 `firstcall/{constants,prompts,alignment}.py`（stdlib dict，不引 pydantic） |
| 旧栈假 LLM 网关 | `scripts/mock_llm_gateway.py`（`build_first_call_payload`、`detect_scenario`） | OpenAI 兼容 HTTP 假网关分流模式 | **复用模式 + 扩展**：新增 5 节点 `NODE_KEY/INPUT_JSON` 分流，供 E2E 脚本走真实 HTTP 适配器 |
| 旧栈金路径脚本 | `scripts/verify_firstcall_flow.sh` | 隔离临时库 + 假网关 + curl 登录/CSRF 的验收范式 | **复用范式**：新写 `scripts/verify_firstcall_chain_flow.sh`（Django 端口/登录） |
| Django 工作台骨架 | `django/hrp/workbench/`、`hrp/static/workbench/css/{tokens,workbench}.css` | base 模板/rail/topbar/panel/field/btn/badge/table/steps、HTMX、Alpine、`data_scope` 闸门、403 审计 | **复用**：新页面沿用同一 tokens 与组件类；6 步 rail 移到次级入口 |
| Django `firstcall` 占位模型 | `django/hrp/firstcall/models.py` | `FirstCallMaterial/Brief/Point` 及后台注册 | **保留兼容**：`FirstCallMaterial` 扩展 `credibility`/五类来源；新增 `FirstCallNode`；Brief/Point 保留不删（旧测试/后台仍可读） |
| Django 验证脚本 | `scripts/verify_django_ui_audit.sh`、`scripts/verify_django_skeleton_flow.sh`、`render_ui_snapshots` | 三把审计器包装、6 视口快照、隔离金路径 | **扩展**：审计脚本支持新前缀/新页面与带链路快照；骨架脚本对齐新主流程（5 节点 + `/interview/` 6 步） |

## 2. P1 vc-ymode 经验/模块库检索

检索词：`提示词 / 对齐 / 预判 / 独立走查 / 验收 / 模板 / 快照 / Django / 首轮 / 流程 / 节点 / 输入 / 隔离`；`search_modules` 无命中（**模块库未命中：首轮沟通链路 / LLM 结构化生成 / Django 工作台**）。

| kind | id | 标题 | 决策 | convertedTo / reason | 用于 |
|---|---|---|---|---|---|
| lesson | 285 | AI 只预判不判定：模型输出由服务端强制对齐并重置判定字段 | applied | AC-2：节点 3/4 强制 10+10(+4)、来源白名单覆盖、verdict 初始/重置为待确认、模板不合规拒收不落库 | 任务 1 |
| asset | 25 | 独立走查用隔离临时库 + 只读文档的 fresh 子会话 | applied | OC-1：独立走查协议（isolated SQLite + fresh_agent docs_only） | 任务 6 |
| asset | 26 | 验收由实现者自写自跑且不绑定发布门，全绿会掩盖结果失败 | applied | OC-1/AC-10：用户验收 + release:check + submit_stage_gate(deliverable) | 任务 5/6 |
| lesson | 282 | 独立走查首轮 FAIL + 复验 PASS 比自测 50 条更有价值 | applied | OC-1：独立走查按门执行，发现即修复并复验 | 任务 6 |
| lesson | 299 | 独立走查只给交付文档，走查摩擦当成文档待打磨清单 | applied | AC-5/OC-1：交付使用文档 + 走查摩擦清单落盘 | 任务 4/6 |
| lesson | 298 | UI 审计快照必须用 test settings 渲染，避免 debug_toolbar 混入产物 | applied | AC-8/AC-9：审计脚本继续用 `config.settings.test` 渲染快照 | 任务 5 |
| lesson | 297 | 模板生成器的默认框架版本偏离 LTS 目标时要显式钉回并锁死 | applied | AC-6：继续钉 Django 5.2.20 / Python 3.14，不升级 | 任务 4 |
| lesson | 279 | 审计器自身的 DOM 变异会污染归档截图 | applied | AC-10：视觉评审前核对报告 0 high 与截图一致 | 任务 5 |
| asset | 33 | 调研：反 AI-slop 设计质量门：硬约束分层 + 确定性检测 | applied | AC-2/AC-7：模板/结构/UI 用确定性断言而非只靠提示词 | 任务 1/5 |
| asset | 36 | 调研：产品发现框架补强结果契约的『谁/时刻/进展/非目标』 | applied | OC-1：谁/时刻/入口/输入/任务/产出/时限齐全 | 契约/设计 |
| asset | 19 | 视觉改造不能替代链路改造 | applied | OC-1：以 5 节点输入→输出链路为主流程改造，不做换皮 | 任务 3 |
| asset | 22 | 资产复用次数全 0 不是资产不好，是没有不查它就过不了的地方 | rejected | 复用触发点已由 vc-ship create_task `reuse[]` 强制，无需另建交接字段 | — |
| asset | 35 | 调研：前端代码规则可判定：规则文件库 + 本地规范快照 + 动效性能硬断言 | rejected | 沿用既有 `tokens.css/workbench.css`，不新建规则文件库 | — |
| asset | 28 | 拆解：Nutlope/hallmark｜确定性检查与渲染验证 | rejected | 已由 ui-design 三把审计器覆盖，不重复引入 | — |

## 3. P2 轮子库 / P3 外网

- 轮子库：Django 5.2.20 + Unfold 0.113.0 + HTMX（Unfold 自带静态）已落地并复用；LLM 调用使用 Python 标准库 `urllib.request`（OpenAI 兼容 `/chat/completions`），**不新增依赖**。
- 外网调研：无新增选型需求（不引第三方库/服务）；跳过外网检索，理由：本仓库旧栈实现 + 模板 v1 已是唯一事实来源。

## 4. 模块拆分（纵切，不按技术层拆）

| 模块 | 职责 | 标准卡 | 依赖 | 消费方 |
|---|---|---|---|---|
| `firstcall-chain-domain` | 节点模型/迁移、模板常量、提示词、对齐、LLM 适配器+假模型、5 节点服务与串联/过期、判定回填服务 | `web-crud`（偏离：Django + 模板/HTMX 既有栈） | `cases` scope、`audit`、`accounts` data_scope、`integrations.llm` | `firstcall-chain-ui`、验收脚本 |
| `firstcall-chain-ui` | 工作台案件详情主流程 5 节点输入/输出区、材料录入、判定回填、最终结果区、原 6 步次级入口 | `ui-web`（UI-2 surface；沿用 `enterprise-dense` tokens） | `workbench` base 模板/CSS、`firstcall-chain-domain` | 顾问（浏览器） |
| `firstcall-chain-verify` | 隔离环境金路径脚本、UI 三把审计包装扩展、使用与验收文档 | 不适用（验收工具） | Django 工程、假网关 | 作者自测 / 独立走查 |

## 5. 选型决策

- 见 `docs/decisions.md` D11–D18（本轮追加）。
