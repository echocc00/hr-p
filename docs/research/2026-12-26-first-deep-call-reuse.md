# 复用调研 · 首轮深度沟通转化（wheel-first P0–P4）

> 日期：2026-12-26 ｜ 项目：hr-p · 首轮深度沟通转化（vc-ymode project 103）｜ 契约：contract #58
> 需求来源：`docs/双三角/资料/AI赋能猎头业务场景研讨-逐字稿-2026-12-26.md`（01:01–01:18）；`docs/双三角/模板-首轮深度沟通要点-v1.md`

## P0 校准

| 项 | 结论 |
|---|---|
| 一句话需求 | 顾问首次深度电话前，用「简历 + 网搜/内线材料」生成可追溯的《首轮深度沟通要点》与结构化话术，并在通话中回填判定 |
| 成功标准 | OC-1（结果型）：8 步 / 2 分钟内拿到 20 要点（10 动力 + 10 阻力）+ 切入点 + 话术，判定保存可重读（`qualityPlan` 见契约） |
| 技术栈 | 沿用本仓库：Python 3.12 + FastAPI + SQLAlchemy 2.0 + Alembic ｜ Vue 3.5 + Vite + Element Plus + TS ｜ 零新依赖 |
| 部署形态 | 本机/内网 FastAPIAdmin 单栈；与既有 coach 模块同构 |
| 核心差异化 | 事实可追溯（来源对齐 + 待核实）+ 模板 v1 的 20 点结构 + 判定由顾问签字 |

## P1 整体找轮子（本仓库 → vc-ymode → 轮子库 → 外网）

| 渠道 | 查了什么 | 结论 |
|---|---|---|
| 本仓库已有实现 | `backend/app/plugin/module_coach/{case,resume,diagnosis,callprep,verdict,recording}`；`frontend/web/src/views/module_coach/case/detail.vue`；`scripts/mock_llm_gateway.py` | **命中，全部复用**：案件/档案、简历解析文本、LLMClient（OpenAI 兼容 + 结构化 JSON + 重试）、案件可见性 `build_case_scoped_condition`/`ensure_case_visible`、事件流 `CaseEventService`（载荷白名单）、`callprep` 同款五段式落库、detail.vue 一级视图页签、假 LLM 网关分流、`verify_skeleton_flow.sh` 验收范式 |
| vc-ymode 资产/教训 | `search_assets`（tags: 验证闭环/复盘固化/需求拆解/上下文与约束；origin=调研 必检） | 命中 195/238/235/25/23/268/270/265/266/267/269/259 与 asset 20；决策见设计文档 §2 复用清单 |
| 模块库 | `search_modules`（text=沟通/提纲/简历/诊断/话术/LLM/表单；tags=验证闭环） | 仅命中 vc-ymode 自身模块（outcome-contract-gate 等 8 个）；**模块库未命中可复用代码模块** |
| 轮子库 | `wheel-first/library/registry.md` | 已落地 `fastapiadmin` / `hrp-pipeline-zero-lib` 等正是本仓库底座，沿用，不新增轮子 |
| 外网 | 未检索（无需新依赖：本需求是垂直业务结构 + 既有 LLM 网关；通用对话框架不解决「20 点模板 + 来源对齐 + 案件可见性」） | 无整轮子候选；核心差异件自研（仅 1 个 innovation token） |

## P2 拆分

按领域纵切成 3 个模块（均为「单一业务能力 / 一次会话装得下 / 依赖走接口可 mock」）：

1. `firstcall-domain`：后端领域（常量 20 点 + schema + prompt + 生成/对齐/持久化 + 材料 CRUD + HTTP 接口 + 迁移 + 事件登记）。
2. `firstcall-mock-gateway`：本地验收专用假 LLM 网关首轮场景 + 隔离 HTTP 金路径脚本 + 使用/验收文档。
3. `firstcall-ui`：案件详情页「首轮沟通」一级视图（材料录入、生成、20 要点与判定保存、话术展示）+ API 封装 + 前端测试 + UI 审计报告。

## P3/P4 选型（标准件查表直选，无深搜）

| 模块 | 标准卡 | 选型 | 理由 / 偏离 |
|---|---|---|---|
| `firstcall-domain` | `web-crud`（偏离：FastAPI + Vue 既有栈） | 复用既有 `CoachCallPrep` 极简落库模式 + `DiagnosisService` 的 schema 对齐模式 | 不引第二套 ORM/框架；偏离理由：本仓库已落地 FastAPIAdmin + Vue，换栈成本大于收益 |
| `firstcall-mock-gateway` | 不适用（本地验收工具，非产品代码） | 复用既有 `scripts/mock_llm_gateway.py` 分流机制；新脚本沿用 `verify_skeleton_flow.sh` 的隔离/断言范式 | 假网关绝不进生产 |
| `firstcall-ui` | `ui-web`（UI-1 touch 档） | Vue 3 + 既有原生控件 + Element Plus 复用；不改四级页签既有行为 | 偏离：无 Playwright 依赖，不新增依赖；以 vitest DOM 审计 + 源码审计作为 `ui_design_audit` 证据（artifact 落 docs/reviews） |

## 诚实边界

- 本轮不做自动网搜/爬虫（逐字稿 00:59 提到猎聘反爬限制；供应商与密钥未定）—— 网搜材料由顾问录入并可回填出处。
- 本轮不宣称 AI 判断准确/专业（无真实模型网关；周一温老师补料后再做 judgment calibration 契约）。
- 假 LLM 网关返回的是**合成内容**，仅用于本地验收链路，不得用于业务判断。
