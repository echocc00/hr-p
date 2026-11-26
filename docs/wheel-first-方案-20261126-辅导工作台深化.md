---
项目: hr-p
名称: 猎头 AI 辅导工作台 · 深化轮（辅导工作台内核）
日期: 2026-11-26
状态: 已定版（P4 用户确认 2026-11-26）
取代: docs/wheel-first-方案-20261125.md 的 §1 成功标准、§4.2、§4.3、§4.5 与模块清单
---

# 复用调研与拆分方案：猎头 AI 辅导工作台 · 深化轮 · 2026-11-26

> **本文档是深化轮的唯一事实源**。骨架轮（`wheel-first-方案-20261125.md` + `2026-11-25-骨架实施计划.md`）的既有产出**继续有效**，本文档只覆盖「辅导工作台内核深化」这一轮。
>
> **本轮不推翻骨架**：底座、RBAC、案件/简历/方法论/诊断/反馈闭环**一行不改**；本轮是在其上补「流程可见 + 方法论技能化 + 员工视图」。

---

## 0. P4 定版记录（用户确认 2026-11-26）

| 项 | 确认内容 |
|---|---|
| ① 底座改动申请 | **批准**改 3 处前端底座文件（`router/index.ts:30`、`menu.store.ts:67`、`MenuProcessor.ts:344-353`，≤10 行）。守护：先写「员工落地路径/菜单」红测试 + 改后补「管理员侧不变」对照测试 |
| ② 两段式诊断 | **默认单段**（一次 LLM 调用、全量注入），**两段式作为可选开关**；两段式只在「维度数超阈值」或「显式开启」时启用。阈值在 Task 5 用 spike 对比「漏检率 vs 成本」后定 |
| ③ 方案定版 | **定版**，进 writing-plans（9 个 Task），再进 executing-plans |
| ④ **底座改动第 4 处追加批准**（2026-11-27，Task 3 独立审查后） | **批准**再改 `frontend/web/src/router/guards.ts`（+4~6 行，0 删除）—— 审查者实测：vue-router **先**应用静态根路由的 `redirect:"/home"`、**再**跑守卫 → 员工登录后的**首次**落地页是演示仪表盘，原 3 处改动够不到。修法：在守卫里按 `menuStore.getHomePath()` 把 `/home` 改判到角色落地路径。<br>**用户同时裁定**：`menu.store.ts` 有效改动约 34 行、超出「≤10 行/处」字面约束 → **接受现状，不再收紧** |

> ② 的含义很重要：**本轮不把成本翻倍**。两段式是**为长上下文预留的能力**，不是默认路径。
> 这也意味着 M8 的实现顺序后移到 Task 5（与 M7 同批），且「维度数超阈值自动切换」默认**关闭**。

---

## 1. 需求卡

### 一句话需求

把「简历诊断 → 沟通前准备 → 电话沟通 → 拿面试反馈 → 多轮迭代 → 促成面试 → 收求职者费用」这条链路，做成**顾问在控制台上一眼看得见的流水线**；方法论从「每次全量塞进 prompt 的 YAML」升级为**两侧可用的成熟技能**（人按模板写并过校验 → 编译成 AI 可按需调用的技能包）；系统分成**管理员后台**与**员工岗位工作台**两种视图。

### P0 校准结论（用户已确认，2026-11-26）

| 维度 | 结论 | 影响 |
|---|---|---|
| ① 阶段机形态 | **阶段 + 轮次 + 事件流 三件套** | 案件保留生命周期阶段字段；新增「沟通轮次」；新增统一事件表 |
| ② 技能的消费者 | **两侧都要**：人按模板写 → 校验闸门 → 编译成 AI 可调用包 | 方法论既有「人侧写作面」也有「AI 侧装载面」 |
| ③ 闸门 | **本轮不新增**（只保留已有的发布闸门 + 产出闸门；人侧结构校验属「两侧都要」的组成部分） | 长上下文的防爆**不能靠闸门**，只能靠「装载量在发布时固定 + 运行时报错不截断」 |
| ④ 成功标准 | **两者都要**：跑通一个真实猎头的完整一天 **+** 采纳率埋点一次做齐 | 本轮既要功能闭环，也要指标可算 |

> **由 ③ 推出的硬约束（写进 Review Focus）**：本轮**不引入新的闸门机制**。因此装载量超预算时的行为**必须是抛错**，**绝不允许静默截断**——截断会让模型少判几个维度，直接撞上产出闸门（`_align_to_rubric`：方法论外维度 502），把「上下文装不下」变成「诊断结果不可信」。

### P0 四问的复用与新增

| | 结论 | 来源 |
|---|---|---|
| 技术栈 | Python 后端 + Vue3 前端 + PostgreSQL + 可插拔模型接入 | 沿用骨架轮（用户已确认） |
| 部署形态 | macOS 仅开发环境 → 后续迁 Linux 云主机 | 沿用用户决策 4 |
| 核心差异化 | AI 判断贴着**猎头本人**的方法论跑（可版本化、可注入、被反馈反哺） | 沿用骨架轮 |
| 成功标准 | **本轮重新校准**（上表 ④） | 用户本轮确认 |

### 本轮要解决的三个真缺口（用户原话 + 仓库事实）

| 用户原话 | 仓库事实（已核对代码） |
|---|---|
| 「不只是有简历诊断，还有后续的多个沟通流程，这个流程我没有看到」 | 7 张 coach 表里**没有任何事件表、沟通记录表、轮次表**；`coach_case.stage` 只是一个可被随意改值的 int（`case/service.py:123` 直接写值，**无流转校验、无留痕**） |
| 「方法论被 ai 调用这块，上下文比较长怎么管理和使用…理想是 skill 这种，可以直接调用」 | 现在是 `diagnosis/prompt.py:33-40` 把**整个 rubric 快照全量渲染**进 prompt；**无按需检索、无分片、无预算控制** |
| 「管理员后台…但一般员工看到的应该就是核心模块」 | 菜单驱动路由下，员工只要被勾了菜单就能看到系统管理；`MenuProcessor.mergeShellRoutesIntoMenu`（`:326-356`）**无条件**把 `/home`、`/dashboard` 合进每个人的菜单；`HOME_PAGE_PATH = "/home"`（`router/index.ts:30`）对所有人相同 |

---

## 2. 整轮子调研

### 结论：**无合格整轮子**（三条链各自有据判定）

沿用骨架轮的渠道体检结论（2026-11-26 复测）：`xcomptek/awesome-saas-boilerplates` OK、`EinGuterWaran/awesome-opensource-boilerplates` OK、`opensourcealternative.to` OK；`melvin0008`/`RunaCapital` STALE 降级为线索源；`openalternative.co` 403 反爬。

**本轮不搜「猎头/求职辅导」类整轮子**——骨架轮已用 5 个候选（AI-Interview-Coach / interviewcrew-codebase / CareerForge AI / Interview-AI / interview-skills）判定「无合格整轮子」，理由是候选人视角、需云依赖、无方法论注入回路、生产就绪度不足。本轮的三条新链路（流水线控制台 / 方法论技能化 / 员工视图）不在那个候选集覆盖范围内，需**新搜**——已搜完，见下三轨。

### 三轨搜索结论（P1，三条并行子代理，star/license/pushed_at 全部 API 实测）

#### 轨 A · 阶段机与事件流 —— **零库方案**

| 候选 | stars | license | pushed_at | 结论 | 理由 |
|---|---|---|---|---|---|
| `transitions` | 6607 | MIT | 2025-09-11 | 待评 | 进程内 FSM，内置 asyncio 扩展；**无 SQLAlchemy 持久化**；14 个月未 push。仅在流转边 >8 条时再评估 |
| `python-statemachine` | 1340 | MIT | 2026-10-23 | 待评 | 声明式 FSM，`engines/async_.py` 实存，依赖仅 pydot/jsonschema/pyyaml；与 transitions 同质，取一即可 |
| `django-fsm` | 2344 | AGPL-3.0+例外 | 2026-11-13 | 淘汰 | 许可证最重 + Django 绑定 |
| `eventsourcing` | 1691 | BSD-3 | 2026-11-23 | 淘汰 | 要求把领域模型整体改写为聚合/仓储，与定版建模冲突；非 async 原生 |
| `eventstore` / `workflow` | - | 未声明/NOASSERTION | 2019 | 淘汰 | 事实停更，非可用轮子 |
| `LangGraph` | 45432 | MIT | 2026-11-26 | 淘汰 | 建模对象是 agent 图状态，与三件套重复建模；直依赖 6 包，持久化另装 checkpoint-postgres |
| `Temporal` / `Prefect` / `Celery` | 24605/24245/29270 | MIT/Apache-2.0/BSD-3 | 2026-11-2x | 淘汰 | 需独立 Server 或消息中间件；Celery 只解决异步任务，不解决阶段机与事件流 |
| `Camunda 8` | 4367 | Camunda License 1.0 | 2026-11-26 | 淘汰 | **非开源生产可用**（8.6+ 需企业版）+ K8s/Elastic 栈 |
| `Flowable` | 9682 | Apache-2.0 | 2026-11-25 | 淘汰 | 需 JVM 跨语言；6 个阶段不值 BPMN |
| **零库：DB 列 + 轮次表 + 统一事件表** | - | - | - | **采纳** | 与定版建模完全一致、async+PG 原生、零新依赖 |

> 底座 `core/router_class.py` 的操作日志是 **HTTP 层语义**（BackgroundTask 写、失败仅告警、非事务），**不能充当业务事件表**；但它的「追加写」写法可借鉴。

#### 轨 B · 方法论技能化 —— **规范取 agentskills.io，唯一新依赖 tiktoken**

| 候选 | stars | license | pushed_at | 结论 | 理由 |
|---|---|---|---|---|---|
| `agentskills/agentskills` | 27635 | Apache-2.0（LICENSE 本体已读） | 2026-11-04 | **采纳（规范本体）** | 唯一开放的 Agent Skills 规范，有版本化文档 + 参考实现 + 客户端生态；Apache-2.0 可自由照抄其约定 |
| `anthropics/skills` | 200627 | 仓库根**无 LICENSE** | 2026-11-16 | 仅作形状参考 | 仓库级无授权，整体复用有风险；其 spec 已改为指向 agentskills.io |
| `skills-ref`（参考库） | - | Apache-2.0 | - | 淘汰为依赖、**仅抄校验规则** | README 自述「intended for demonstration purposes only. It is not meant to be used in production」 |
| `pydantic-ai-skills` | 382 | MIT | 2026-11-21 | 淘汰 | 拖入整套 PydanticAI，本项目已有自研 LLMClient，过重 |
| `agent-skills-eval` | 822 | MIT | 2026-11-16 | 淘汰 | TypeScript；本轮不加闸门，无需求 |
| **`openai/tiktoken`** | 19725 | MIT（LICENSE 本体已读） | 2026-08-17 | **采纳（唯一新增依赖）** | 只做「计数 + 超限报错」，轻、纯计数无副作用 |
| `strictyaml` | - | MIT | - | 淘汰 | 与本项目 `rubric/loader.py:53-116` 已有 pydantic v2 + 手写校验重复 |
| `jsonlogic` | - | MIT | 2016-05-04 | 淘汰 | rubric 是静态「维度+档位」结构，无 if-then 求值需求；且 10 年未更新 |
| `durable_rules` | - | MIT | - | 淘汰 | 规则引擎过重 |
| `rules` | - | MIT | - | 淘汰 | 实测是 Django 授权库，同名不同物 |
| `python-frontmatter` | - | 未声明 | - | 淘汰 | `yaml.safe_load` 足够（已钉 pyyaml==6.0.3） |
| 上下文预算管理器 | - | - | - | **无现成件** | 搜索 `llm context window budget manager` 仅 2 命中且均 0★ |

#### 轨 C · 员工视图 —— **零库，不引任何新依赖**

| 候选 | stars | license | pushed_at | 结论 | 理由 |
|---|---|---|---|---|---|
| **零库：复用 FastapiAdmin 既有抽象** | - | - | - | **采纳** | 裁菜单/落地域/卡片三件事的骨架都已有，只差接线 |
| `vue-vben-admin` | 33865 | MIT | 2026-11-25 | 淘汰 | 整站换底座；其「多布局」是用户偏好不是角色路由 |
| `vue-pure-admin` | 20788 | MIT | 2026-10-12 | 淘汰 | 路由模型是前端 route modules，与 `component_path` 菜单驱动不兼容；其公开案例有「角色切换后旧 route meta 残留」坑 |
| `v3-admin-vite` | 7080 | MIT | 2026-07-11 | 淘汰 | 同栈但仍是整站模板，路由本地定义 |
| `art-design-pro` | 6034 | MIT | 2026-06-01 | 淘汰 | 已有 Fa* 组件库，引入第二套 UI 属重复造轮子 |
| `casbin` | - | Apache-2.0（npm 5.51.1） | 2026-06-25 | 淘汰 | 需另建策略模型与存储，与 `auth.menu_ids` 双轨；**Vue 适配器包实测全部 404** |
| `vue-router-guards` / `vue-router-multiguard` | - | ISC / MIT | 2022 / 2020 | 淘汰 | 与已有 `guards.ts` 重复，停更多年 |
| `@anievo-id/rbac-evolution-vue` | - | MIT | 2026-11-20 | 淘汰 | 引第二运行时，与已有 `v-hasPerm` 重复 |

> 轨 C 顺带确认：**项目已装** `pinia-plugin-persistedstate`、`@vueuse/core`、`echarts`；**底座已自带** `FaStatCard` / `FaStatsCard` / `FaDataListCard` / `FaTimelineListCard` / `FaEcharts`（`FaTimelineListCard` 正好用于事件时间轴）。
> 底座 `views/dashboard/*` 是**演示占位数据**（总收入/粉丝量/最近交易），**不可复用** → 工作台必须新建 coach 页面。

### 搜索证据（查询式 + 命中数）

- GitHub Search API 实测 `total_count`：轨 A `state machine language:python`=5644、`event sourcing language:python`=2211、`workflow engine language:python`=4578、`langgraph`=97499、`event table postgres language:python`=9；轨 B `agent skills SKILL.md`=3337、`agentskills`=1350、`llm context window budget manager`=2；轨 C `vue3 admin template`=954、`vue3 admin multi layout`=0、`casbin vue rbac`=28
- PyPI / npm / GitHub 仓库元数据 API 逐个实测 star / pushed_at / license；LICENSE 正文优先读 sdist 或仓库本体（GitHub raw 域名在本网段不可达时改走 PyPI sdist / jsDelivr）

---

## 3. 模块清单与拆分依据

### 拆分维度

按**「业务能力」拆，不按技术层拆**。理由：三条需求各自对应一个用户可感知的能力（看得见 / 用得顺 / 进得去），技术层（模型、路由、存储）横切全部模块，横切就会变成传声筒。

### 模块素描表

| # | 模块 | 职责一句话 | 依赖 | 被依赖 | 标准件? | 首选来源 |
|---|---|---|---|---|---|---|
| M1 | **case-event** 事件流 | 记录案件上发生的一切动作（只追加） | case-entity | M5, M11 | ✅ | 零库（自建模型） |
| M2 | **case-round** 沟通轮次 | 一轮沟通从准备到复盘的容器 | case-entity | M4, M5, M11 | ✅ | 零库 |
| M3 | **case-stage** 阶段机 | 阶段合法流转 + 准入校验 | case-entity | M5, M11 | ✅ | 零库（白名单 dict） |
| M4 | **communication** 沟通记录 | 猎头/AI 写的**结构化沟通内容**（可编辑） | M2 | M5, M11 | ✅ | 零库 |
| M5 | **workbench-console** 控制台 | 一屏看清每客户在哪、有什么问题、之前聊了什么 | M1,M2,M3,M4,diagnosis | - | 🔴**核心件** | 自研（读法）+ 底座 Fa* 卡片 |
| M6 | **skill-compiler** 技能包编译器 | rubric YAML → 规范形状的技能包（SKILL.md + references/） | rubric-engine | M7, M13 | 🔴**核心件** | agentskills.io 规范 + 自研 |
| M7 | **skill-loader** 按需装载 + 预算 | 场景/任务 → 维度子集 → 注入 payload；超限抛错 | M6, llm-gateway | M8, M11 | 🔴**核心件** | 自研 + tiktoken |
| M8 | **dimension-select** 两段式选维度 | 索引先选维度 → 再装载命中维度出 findings | M7 | diagnosis | 🔴**核心件** | 自研 |
| M9 | **role-surface** 角色化菜单与落地 | 管理员/员工的菜单与默认落地分流 | auth-tenant | M10 | ✅ | 零库（底座抽象） |
| M10 | **workbench-home** 岗位工作台首页 | 顾问的待办 + 阶段分布 + 最近事件 | M5, M9 | - | ✅ | 零库（底座 Fa* 卡片） |
| M11 | **call-prep** 沟通前准备 | 诊断 + JD + 上轮记录 → 本次沟通提纲 | M5, M7 | M12 | 🔴**核心件** | 自研（复用 M7 装载器） |
| M12 | **adoption-metrics** 采纳率埋点 | 按 rubric_version 算采纳/不采纳/改写分布 | feedback-loop | - | ✅ | 零库（SQL 聚合） |
| M13 | **candidate-approval** 候选审批与发布 | 候选 → 管理员审批 → rubric 草案 → 编译 → 发布 | M6, feedback-loop | rubric-engine | 🔴**核心件** | 零库 |

### 粒度判据逐条过

| 模块 | 单一业务能力 | 一次会话装得下 | 依赖可 mock | 结论 |
|---|---|---|---|---|
| M1 | ✅ 只负责「追加记录动作」 | ✅ 一张表 + 一个写入口 | ✅ 存储可 mock | 独立 |
| M2 | ✅ 只负责「一轮沟通的容器」 | ✅ | ✅ | 独立 |
| M3 | ✅ 只负责「流转合法性」 | ✅ 纯规则 | ✅ | 独立 |
| M4 | ✅ 只负责「沟通内容」 | ✅ | ✅ | 独立 |
| M5 | ✅ 只负责「一屏读懂流水线」 | ✅ 聚合 + 页面 | ✅ | 独立 |
| M6 | ✅ 只负责「方法论→技能包」 | ✅ 编译期，离线 | ✅ 文件系统可 mock | 独立 |
| M7 | ✅ 只负责「装配与预算」 | ✅ | ✅ 文件与计数可 mock | 独立 |
| M8 | ✅ 只负责「先选后装」 | ✅ | ✅ LLM 可 mock | 独立 |
| M9 | ✅ 只负责「谁看见什么」 | ✅ | ✅ | 独立 |
| M10 | ✅ 只负责「顾问首屏」 | ✅ | ✅ | 独立 |
| M11 | ✅ 只负责「装配沟通提纲」 | ✅ | ✅ LLM 可 mock | 独立 |
| M12 | ✅ 只负责「算采纳率」 | ✅ 纯聚合 | ✅ | 独立 |
| M13 | ✅ 只负责「候选→方法论」 | ✅ | ✅ | 独立 |

**无传声筒模块**：M1（系统自动的不可变事件）与 M4（人工/AI 写的可编辑内容）**语义不同**，不是同一个东西的两种写法——前者回答「谁在何时做了什么」，后者回答「聊了什么、结果如何」；合并会让「事件不可变」与「内容可编辑」互相污染。

### 关键接口契约（草案，载体 OpenAPI，后端出、前端类型由 codegen 生成，禁止手写）

```
# —— 流水线（M1/M2/M3/M4/M5）——
GET    /coach/case/{id}/timeline            → CaseTimeline { stages[], rounds[], events[], communications[] }
GET    /coach/workbench/summary            → WorkbenchSummary { todo{diagnose,review,prep,followup}[], byStage{}, recentEvents[] }
GET    /coach/workbench/case/{id}          → CaseDetail { stage, round_no, open_issues[], rounds[], communications[] }
POST   /coach/case/{id}/rounds             → CaseRound
PATCH  /coach/case/round/{id}              → CaseRound
POST   /coach/case/{id}/communications     → Communication
PATCH  /coach/case/stage/{id}              → Case   # 增加流转白名单校验 + 越权 4xx + 事件写入
GET    /coach/rubric/versions/{v}/manifest → SkillManifest { version, checksum, dimensions[{key,name,weight,tokens}], total_tokens }

# —— 方法论技能化（M6/M7/M13）——
POST   /coach/rubric/compile               → CompileResult { skill_dir, files[], manifest }   # 人侧：YAML→技能包
POST   /coach/rubric/candidate/{id}/approve→ ApprovalResult { rubric_draft, next_version }   # M13
POST   /coach/rubric/publish               → Rubric   # 已有；新增「装载预算」校验

# —— 沟通前准备（M11）——
POST   /coach/case/{id}/call-prep          → CallPrep { round_id, goals[], must_ask[], talking_points[], risks[], closings[] }
```

### innovation token 预算（3 个，用满）

| token | 花在 | 为什么是核心差异化 |
|---|---|---|
| 1 | **M6 + M7** 方法论技能包编译 + 渐进式披露装载 | 「结合我的方法论」的载体形态；别人抄不走 |
| 2 | **M8** 两段式维度选择 | 长上下文的调度策略，直接决定成本与漏检率 |
| 3 | **M5** 流水线控制台的读法 | 「看得见」不是画个列表，是阶段/轮次/事件三轴的编排 |

其余 10 个模块 = 标准件，**0 token**（零库或底座已有）。

---

## 4. 模块卡

### 模块：M1 case-event（标准件）
- 边界：负责「把案件上发生的一切动作**只追加**地记下来」；不负责「判定动作的业务含义」
- 契约：`coach_case_event` 表；`GET /coach/case/{id}/timeline`
- 候选与记分：零库 ✅（`transitions`/`eventsourcing` 淘汰理由见 §2 轨 A）
- 选型：**零库**，接入形态 = 自建 SQLAlchemy 2.x async 模型 + 底座 `CRUDBase`
- 定制点：① 事件类型枚举（诊断完成/逐条审核/提纲生成/沟通录入/阶段流转/反馈入库）② 只追加，禁止 update/delete ③ `(case_id, occurred_at)` 索引
- 粒度自检：✅✅✅

### 模块：M2 case-round（标准件）
- 边界：负责「一轮沟通从准备到复盘的容器」；不负责「轮次里的内容」
- 契约：`coach_case_round` 表（`case_id, round_no, status, goal, started_at, ended_at, summary`）；`POST /coach/case/{id}/rounds`
- 选型：**零库**
- 定制点：① `round_no` 按案件内递增唯一 ② `status` 枚举（准备中/沟通中/已复盘/已放弃）③ 软删除而非物理删
- 粒度自检：✅✅✅

### 模块：M3 case-stage（标准件）
- 边界：负责「阶段合法流转 + 准入条件校验」；不负责「阶段语义定义」
- 契约：`PATCH /coach/case/stage/{id}` 增加白名单校验（非法流转 4xx）
- 候选与记分：零库 ✅；`transitions`（6607★ MIT，**无持久化**、14 个月未 push）待评；`python-statemachine`（1340★ MIT）待评
- 选型：**零库**（白名单 dict + 准入谓词）。**升级条件写死**：当合法流转边 >8 条或需要图形化时，再评估 FSM 库
- 定制点：① 流转白名单集中一处 ② 每次成功流转写一条 M1 事件 ③ 准入不满足返回可读中文错误
- 粒度自检：✅✅✅

### 模块：M4 communication（标准件）
- 边界：负责「沟通的**内容**（聊了什么/顾虑/结果/下一步），可编辑」；不负责「谁在何时做了什么」（那是 M1）
- 契约：`coach_communication` 表（`case_id, round_id, kind(manual|ai), goal, discussed, concerns, outcome, next_action, created_by`）；`POST /coach/case/{id}/communications`
- 选型：**零库**
- 定制点：① `kind` 区分人工与 AI 产出 ② 归属轮次可空（尚未开始的沟通）③ 敏感内容不进 Git
- 粒度自检：✅✅✅

### 模块：M5 workbench-console（**核心件** · token 3）
- 边界：负责「一屏读懂一个客户：现在在哪、有什么问题、之前聊了什么」；不负责「产生这些数据」
- 契约：`GET /coach/workbench/summary`、`GET /coach/workbench/case/{id}`；页面 `src/views/module_coach/workbench/index.vue` + `case/detail.vue`
- 选型：**自研读法** + 底座已有卡片（`FaStatCard`/`FaStatsCard`/`FaDataListCard`/`FaTimelineListCard`/`FaEcharts`，**只引用不改动**）
- 定制点：① 阶段 → 轮次 → 事件三轴的展开读法 ② 「当前有什么问题」= 未采纳的 finding + 未解决的顾虑 ③ 顾问只看见自己的案件（沿用 Task 2 的 scope 口径）
- 粒度自检：✅✅✅

### 模块：M6 skill-compiler（**核心件** · token 1）
- 边界：负责「把结构化 rubric 编译成规范形状的技能包」；不负责「调用模型」
- 契约：`POST /coach/rubric/compile`；产物 `skills/<scene>/v<n>/`（`SKILL.md` + `references/<dim>.md` + `meta.yaml`）
- 候选与记分：**agentskills.io 规范（Apache-2.0）采纳**；`skills-ref` 仅抄校验规则不引依赖；`strictyaml`/`python-frontmatter` 淘汰
- 选型：**规范 = agentskills.io（照抄约定）+ 自研编译器**
- 定制点：① 维度索引（key+名称+权重+一句摘要，约 100 token 量级）常驻 ② 完整 criteria 落 `references/<dim>.md` ③ 校验规则照抄 `skills-ref`（name ≤64 小写连字符、description 1–1024 且须写「做什么+何时用」、compatibility ≤500）
- 粒度自检：✅✅✅

### 模块：M7 skill-loader（**核心件** · token 1）
- 边界：负责「按场景/任务装配方法论片段并控制预算」；不负责「选哪些维度」（那是 M8）
- 契约：`GET /coach/rubric/versions/{v}/manifest`；内部 `SkillLoader.load(scene, task, budget)`
- 选型：**自研 + tiktoken**（唯一新增依赖，MIT）
- 定制点：① **超预算抛错，绝不截断**（本轮不加闸门 → 保护靠报错）② 每维度 token 数在**发布时**算好落库 ③ 装载量守恒断言：装载片段之和 ≤ 预算
- 粒度自检：✅✅✅

### 模块：M8 dimension-select（**核心件** · token 2）
- 边界：负责「先让模型回选维度，再只装载命中维度」；不负责「产出 findings」
- 契约：改造 `DiagnosisService.diagnose` 为两段式
- 选型：**自研**
- 定制点：① 第 1 段只送维度索引 + 简历 → 模型回选 `dimension_key` 列表（**fast 档**）② 第 2 段只装载命中维度的完整 criteria → 出 findings（**default 档**）③ 维度数 ≤ 阈值时走单段（省一次调用）
- 粒度自检：✅✅✅

### 模块：M9 role-surface（标准件）
- 边界：负责「谁看见哪些菜单、登录后落在哪」；不负责「页面长什么样」
- 契约：后端菜单授权 + 前端落地路由
- 选型：**零库**
- 定制点：① `HOME_PAGE_PATH`（`router/index.ts:30`）改角色派生 ② 启用 `menu.store.ts:67` 现被 `HOME_PAGE_PATH ||` 短路的 `getFirstMenuPath` 兜底 ③ `mergeShellRoutesIntoMenu`（`MenuProcessor.ts:326-356`）对员工跳过 `/home`、`/dashboard` 壳层注入
- 粒度自检：✅✅✅

### 模块：M10 workbench-home（标准件）
- 边界：负责「顾问登录后的首屏」；不负责「流水线数据」（那是 M5）
- 契约：页面 `src/views/module_coach/workbench/index.vue`
- 选型：**零库**
- 定制点：① 我的待办四类（待诊断/待审核/待准备/待跟进）② 阶段分布卡 ③ 最近事件流 ④ 复用底座 Fa* 卡片
- 粒度自检：✅✅✅

### 模块：M11 call-prep（**核心件** · 复用 token 1，不额外花）
- 边界：负责「装配本次沟通提纲」；不负责「记录实际沟通」（那是 M4）
- 契约：`POST /coach/case/{id}/call-prep` → `CallPrep`
- 选型：**自研**（复用 M7 装载器 + 现有 `LLMClient`）
- 定制点：① 输入 = 诊断报告 + JD + 上轮沟通记录 + 未解决问题 ② 输出 = 本次目标/必问清单/建议话术/风险预警/收尾确认项 ③ 提纲落为 M2 轮次的一个产出 + 一条 M1 事件
- 粒度自检：✅✅✅

### 模块：M12 adoption-metrics（标准件）
- 边界：负责「按 rubric_version 算采纳率分布」；不负责「改变采纳行为」
- 契约：`GET /coach/metrics/adoption` → 按版本/场景/维度的采纳·不采纳·改写计数
- 选型：**零库**（SQL 聚合 `coach_feedback`）
- 定制点：① 口径与裁决 Q 一致（同一漏洞只计一份证据）② 按版本切分（支撑「v2 vs v3 采纳率对比」）③ 样本量过小标注「不可判定」
- 粒度自检：✅✅✅

### 模块：M13 candidate-approval（**核心件** · 复用 token 1）
- 边界：负责「候选 → 管理员审批 → rubric 草案 → 编译 → 发布」这条回路」；不负责「AI 自动改 rubric」（G9 禁止）
- 契约：`POST /coach/rubric/candidate/{id}/approve` → `ApprovalResult { rubric_draft, next_version }`
- 选型：**零库**
- 定制点：① 审批**只产出草案**，上线仍走 `publish`（管理员显式，G9）② 草案用 M6 编译成技能包并落 manifest ③ 驳回要填理由
- 粒度自检：✅✅✅

---

## 5. walking skeleton 定义

**贯穿层**：Vue3 页面 → OpenAPI → FastAPI Service → PostgreSQL（async ORM）→ （可选）LLM 网关

**第一个端到端功能（一句话）**：
> 猎头在案件上点「开始诊断」→ 诊断完成 → **案件时间轴上出现一条「诊断完成」事件** → 打开案件详情页能看到这条事件。

**为什么是这个**：它一次打通「事件写入（M1）」+「阶段/轮次读取（M2/M3）」+「控制台读法（M5）」三条链的最短路径，且**不依赖任何新外部件**（无 LLM 也能手工造事件验证）。

**CI/测试标准（沿用骨架轮，已跑通）**：
- 门禁 A：`cd backend && uv run pytest -q --ignore=tests/test_notice_read_state.py`
- 门禁 B：重建干净 `hrp_test` 后 `RUN_INTEGRATION=1 TEST_DB_NAME=hrp_test uv run pytest -q`
- 前端：`cd frontend/web && pnpm test` + `pnpm ts:check`
- **本轮新增门禁**：`scripts/verify-portability.sh`（可迁移性）+ `scripts/verify_skeleton_flow.sh` 的金路径**扩到覆盖新链路**（诊断→事件→提纲→沟通记录→下一轮）
- **TDD 硬门（G7）**：每个模块先见 FAIL 再写实现；红→绿体现在提交历史

---

## 6. 实施顺序与依赖

| 顺序 | 模块 | 依赖 | 并行可? | 轮子来源 |
|---|---|---|---|---|
| **Task 1（skeleton）** | M1 + M3 + M5(最小读法) | case-entity | — | 零库 |
| Task 2 | M2 + M4 | M1 | ✅ 与 Task 3 并行 | 零库 |
| Task 3 | M9 + M10 | M1,M2,M5 | ✅ 与 Task 2 并行 | 零库 |
| Task 4 | M6 | rubric-engine | ✅ 与 Task 2/3 并行 | agentskills.io 规范 |
| Task 5 | M7 + M8 | M6 | — | 自研 + tiktoken |
| Task 6 | M11 | M5, M7 | ✅ 与 Task 7 并行 | 自研 |
| Task 7 | M13 | M6 | ✅ 与 Task 6 并行 | 零库 |
| Task 8 | M12 | feedback-loop | — | 零库 |
| Task 9 | 收口：金路径扩写 + 遗留债更新 | 全部 | — | — |

> Task 9 含「验收清单扩写」「遗留债清单更新」「可迁移性复跑」——沿用骨架轮的收口套路。

---

## 7. 风险与 spike 清单

### 7.1 底座改动申请（M9）—— 唯一一处需要破例的地方

**约束原文**（骨架轮裁决 F，`.superpowers/sdd/2026-11-25-骨架实施计划/progress.md:1596-1599`）：

> `frontend/web/src/` 下**只允许新增** `api/module_coach/**` 与 `views/module_coach/**`；
> 禁改 `router/`（除裁决 B）、`api/module_system/**`、`views/module_system/**`、`utils/**`、`store/**`、`types/**`。

**要改的三处（行号已逐条核对）**：

| # | 文件:行 | 现状 | 要改成 | 预估 |
|---|---|---|---|---|
| 1 | `frontend/web/src/router/index.ts:30` | `export const HOME_PAGE_PATH = "/home";` | 改为**按角色派生**（或改为从首菜单取） | 1–3 行 |
| 2 | `frontend/web/src/store/modules/menu.store.ts:64-68`（`setMenuList`） | `setHomePath(HOME_PAGE_PATH \|\| getFirstMenuPath(merged));` | `HOME_PAGE_PATH` 非空 → `\|\|` **短路**，`getFirstMenuPath` 永远用不上 | 1 行（配合 #1） |
| 3 | `frontend/web/src/router/MenuProcessor.ts:326-356`（`mergeShellRoutesIntoMenu`） | `tryPush(mergeShellHomeMenu)` + 无条件注入 `/dashboard` | 对**员工角色**跳过壳层注入 | 3–6 行 |
| 4 | `frontend/web/src/router/guards.ts`（**2026-11-27 追加批准**） | 守卫用**常量** `HOME_PAGE_PATH`（`/home`）做兜底与改判，而 `/home` 是**静态注册**的演示仪表盘、且属壳层路径恒放行 | 在 `handleDynamicRoutes` 返回后按 `menuStore.getHomePath()` 把 `/home` 改判到角色落地路径 | 4–6 行（0 删除） |

**为什么「零底座改动的替代路径」不成立**（逐条验证过，不是推测）：

1. **想靠后端菜单顺序决定落地页** → 不行。`menu.store.ts:67` 的 `HOME_PAGE_PATH || getFirstMenuPath(merged)` 里 `HOME_PAGE_PATH` 是**非空常量字符串**，`||` 永远短路 → **后端菜单顺序根本不影响落地页**。
2. **想让员工菜单里没有「首页」** → 不行。`mergeShellRoutesIntoMenu`（`:344-353`）**无条件** `tryPush` `/home` 与 `/dashboard`；壳路由不是后端菜单行，`hidden` 对它无效；`tryPush` 的去重只认「路径已存在」，而这两个路径此时都不存在。
3. **想把「我的工作台」做成 `/home`** → 不行。`/home` 已被底座 `DashboardHome`（演示数据页）占用，且 `routes.ts` 在禁改清单里。
4. **靠 `guards.ts` 拦一下** → 不行。`guards.ts` 也在 `router/` 禁改清单内，等于换个底座文件改。

**结论**：需求③「员工只看到核心模块」与「默认落在工作台」这两件事，在现有底座抽象下**无法只靠新增 coach 文件达成**。要么破例改这 3 处（约 ≤10 行，行为可回滚，且有 vitest 守护），要么**放弃需求③**。

**若批准，建议的守护**：
- 改前先写**红测试**：断言「员工角色的落地路径 = `/module_coach/workbench`」「员工菜单不含 `/home` 与 `/dashboard`」→ 当前实现必 FAIL
- 改后补「管理员角色落地路径仍为 `/home`、菜单仍含 dashboard」的对照用例 → **防止改坏管理员侧**
- 改动集中在 3 个文件的 3 处，均可单点回滚

### 7.2 风险与 spike 清单

| 风险 | 模块 | 对策 |
|---|---|---|
| **tiktoken 编码表是 OpenAI 系的 o200k/cl100k**；若实际调用国产 OpenAI 兼容模型，计数只是近似 | M7 | **Spike**：用真实模型的 `usage` 反标定一次，预算阈值留余量；标定前预算按「宁可报错」取保守值 |
| **两段式让每次诊断的 LLM 调用翻倍**（成本↑、延迟↑） | M8 | **Spike**：3 维度下对比单段/两段的「漏检率 vs 成本」；维度数 ≤ 阈值时默认走单段（省一次调用），两段式作为长上下文场景的开关 |
| **底座改动申请**：M9 必须改 `frontend/web/src/router/index.ts`、`router/MenuProcessor.ts`、`store/modules/menu.store.ts` 三个底座文件（骨架轮零改动清单禁止） | M9 | **需用户批准**（详见 §7.1）；改动量预估 ≤10 行、行为可回滚；不改则员工视图不成立 |
| **事件写入点分散，漏写就断链** | M1 | 所有写入点必须有测试；M5 的时间轴用例会断言「诊断完成事件存在」 |
| 候选审批后 rubric 草案的**正确性**无自动校验 | M13 | 草案走 M6 的编译校验（结构）→ 人工复核内容 → 才允许 publish（G9） |
| 员工角色的判定字段 | M9 | ✅ **已定（2026-11-26 实测核实）**：**管理员 = `is_superuser == True` 或 持有启用中（`status == 0`）的 `ADMIN`/`SUPER_ADMIN` 角色**；其余为员工。**与已上线的发布闸门同口径**（`rubric/service.py:98-114` 的 `_assert_publish_permission` + `has_admin_role`，角色码来自 `initialize.py:147`）→ 不引入新角色码约定，且不会出现「后端说你是管理员、前端说你是员工」的矛盾。**前端信号已就位**：`/user/current/info` 的 `CurrentUserOutSchema.roles[].code/status` + `is_superuser` 已下发（`user/schema.py:240-245`、`user/service.py:229`），且 `guards.ts:145` 先取 userinfo、`:153` 才合并菜单 → 时序可用。**弃用**「按菜单权限串 `module_system:` 反推身份」（数据驱动二次推导，会与角色授权漂移） |
| 骨架轮遗留：C-9 未覆盖真实 `publish` → 诊断的端到端链路 | M6/M13 | 本轮 M6 落地后补 |

---

## 7.5 门禁约束登记

> 「这条尺子量的是哪类东西」——每条约束只挂在它真正能卡的交付物上。

| 约束 | 适用交付物类型 |
|---|---|
| G1 零硬编码绝对路径 | 所有代码与脚本（含 M6 编译器、M7 装载器） |
| G2 POSIX 路径风格（容器内 `/app/data`） | 技能包目录、编译产物落盘路径 |
| G3 配置全外置 | 预算阈值、模型档位、编译目录 |
| G4 不依赖 macOS 特性 | 编译产物与技能包目录 |
| G5 镜像 tag 不用 `latest` | 涉及镜像的任务 |
| G6 文件存储走适配器 | 技能包产物（M6）**若需运行时读写**；编译期离线产物可走本地目录 |
| G7 TDD 硬门（先见 FAIL，红→绿进历史） | 全部模块 |
| G8 数据权限在 Service 层 | M5 控制台聚合（M9/M10 经后端菜单与 scope 约束） |
| G9 AI 不能自动改 rubric | M8、M13（AI 只能提候选，发布必须管理员显式） |
| G10 敏感数据不入 Git | M4 沟通记录、简历原文 |
| G11 Conventional Commits，每 Task 结束立即提交 | 全部 |
| G12 Python ≥ 3.12 | 全部后端 |
| **新：本轮不加闸门 → 装载超限必须抛错，绝不截断** | M7、M8 |
| **新：事件表只追加** | M1 |

---

## 8. 诚实边界

### 已验证事实
- 三个需求的仓库现状**逐条核对过代码**（§1 表格右列均为实测行号）
- 三轨候选的 star / pushed_at / license **全部 API 实测**，LICENSE 正文优先读本体
- `agentskills.io` 规范的 frontmatter 字段与三层渐进式披露**读到了规范正文**
- 底座 `FaTimelineListCard` / `FaStatCard` 等卡片**确认已存在**

### 【推测】
- 「skill 这种」理解为 **Agent Skills 规范形态**（SKILL.md + frontmatter + 渐进式披露）——若你要的是别的形态，M6/M7 的设计要重做
- 「控制台」理解为**顾问视角**的一屏总览（不是管理员全局看板）——管理员视角可在同一接口上加聚合维度
- `tiktoken` 计数在国产模型上的偏差「需要反标定」——**未实测**

### 【待确认】
- **员工角色的判定字段**：底座有 `is_superuser` 与角色码两套，顾问角色用哪个判「这是员工视图」？
- 后端 `sql/` 下未见 `module_coach` 菜单种子行 —— 菜单是否只能靠 `initialize.py` 运行时注入？（骨架轮已验证 `initialize.py` 会注入）
- `casbin/casbin` 的 stars/pushed_at 因 GitHub 限流未取到（结论不依赖它）
- `anthropics/skills` 除 `skill-creator` 外其余技能的 `LICENSE.txt` 未逐一核（结论：只作形状参考，不整体依赖）

### 本轮**不做**（明确排除，避免范围蔓延）
- **语音转写与通话复盘 AI 分析**（Task 8；本轮只做人工录入的沟通记录 M4）
- 真实方法论内容录入（**产品输入，只有用户有**）
- 移动端 / 微信侧可读（骨架轮已判定需求优先级低）
- 多租户 SaaS 化（骨架轮已判定：20-50 人内部工具，不做）
- 候选/沟通记录的分页与全文检索（M3 草案只做了上限保护）

---

## 9. 实施会话交接格式（P5 开工时贴给新会话）

```
项目：猎头 AI 辅导工作台 · 深化轮；方案文档：docs/wheel-first-方案-20261126-辅导工作台深化.md（先读它再动手）
本轮模块：M1 case-event + M3 case-stage + M5(最小读法)   ← walking skeleton
轮子：零库（自建 SQLAlchemy async 模型 + 底座 CRUDBase）；已装依赖：无新增
契约：OpenAPI —— 禁止手写类型，后端出、前端 codegen
验收：门禁 A/B + 前端 vitest + 金路径脚本扩写；TDD 红→绿进提交历史
门禁确认：动手前确认 `uv sync --extra postgres` 完成、docker 栈 4 服务 healthy、hrp_test 可重建
底座改动：本 Task 不碰底座任何文件（M9 的底座改动申请待批）
```
