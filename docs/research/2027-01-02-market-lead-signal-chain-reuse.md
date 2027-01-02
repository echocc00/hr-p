---
status: current
date: 2027-01-02
phase: market-lead-signal-chain
---

# 复用与选型：市场信号判断 → 线索 → 触达（2027-01-02）

> 对应契约 `contracts #82`（project 103，phase `2027-01-02-market-lead-signal-chain`，`stage_target=deliverable`）。
> 输入：`docs/research/2027-01-02-market-lead-agent-handoff.md`（源项目资产分层与融入建议）；用户 ask `ask_744c77213d65ca608c046d28`（范围=判断→线索→触达全链路；级别=与线索/触达同为 deliverable）。
> 零基比较记录：`docs/research/2027-01-02-market-lead-signal-chain-zero-based.json`（`zero-based-reuse.mjs` 校验通过：4 候选 × 4 维度）。

## 1. 结论

**新建 `hrp/signals` 纵切域，复用 hr-p 既有底座（auth/scoping/audit/LLM 网关/long_tasks/leads/outreach）**，不整搬源项目代码，不把信号塞进 `LeadPost`，不把 `rubric` 当判断引擎。全链路：`MarketSignal → SignalAssessmentRun（版本化判断）→ 人工采纳 → LeadPost → OutreachTarget（带来源事实）→ 4 轮触达序列`。

| 维度 | 权重 | 本仓库 signals 纵切 | LeadPost 加字段 | subprocess 调 judge.py | rubric 承载 |
|---|---:|---:|---:|---:|---:|
| license | 0.20 | 5 | 5 | 3 | 5 |
| stack_fit | 0.25 | 5 | 4.5 | 1 | 4 |
| capability_fit | 0.35 | 4.5 | 2.5 | 3 | 1.5 |
| maintenance | 0.20 | 4.5 | 3 | 2 | 3 |
| 加权 | 1.00 | **4.75** | 3.60 | 2.15 | 3.18 |

淘汰理由见 zero-based JSON（`rejected_reason`）。

## 2. 从源项目搬什么、不搬什么

- **搬（重构后）**：`lead_input`/`lead_output` 协议语义（结构校验 + 来源引用 + 显式矛盾规则）、单条判断提示词 V0.4 的方法论与边界条款、反馈留痕字段语义（`rules_changed=false`）、版本化运行/回放纪律。
- **不搬**：Codex CLI / Windows 路径 / `.cmd` / `psql` 子进程 / 工作簿运行时 / 硬编码 `job_id` 集合与历史计数 / 421 条猎聘数据。
- 校验器用 **stdlib** 实现（不新增 `jsonschema` 依赖）；LLM 走 `hrp.integrations.llm.get_llm_client()`（FakeLLM 新增 `_build_lead_judgment`，真实网关沿用 `HRP_LLM_BASE_URL` 与 production fail-closed）。

## 3. 复用自 vc-ymode 的资产/模块（决策随任务卡落账）

| 目标 | 决策 | 转成 |
|---|---|---|
| asset 45（leads 复用调研） | applied | 设计：signals 沿用 leads 的领域层/服务端校验/FakeLLM/隔离金路径 |
| asset 53（证据链：事实必须有引用、可校验） | applied | AC-1：refs 必须指向输入来源；来源编号自动生成 |
| asset 44（AI 只预判不判定） | applied | AC-1/AC-2：模型输出只作候选，服务端校验 + 人工采纳 |
| asset 51（AI 只产出提案，显式采纳才落库） | applied | AC-2：generated_pending_review 不是已采纳，转换都是显式动作 |
| asset 54（契约带 QOS 质量画像一次建齐） | applied | 契约 #82 一次建齐 qualityPlan/routeCard |
| asset 24（破坏验证要证明测试变红） | applied | AC-11 |
| asset 40（独立走查只给交付文档） | applied | OC-1 独立走查 docs_only |
| module 10（Django 长任务并发槽闸） | applied | AC-3：run_assessment 包在 long_task_slot 内，槽满 429 |
| lesson 311（重生成序列须终止旧 pending 轮次） | rejected | 不涉及重生成触达序列；outreach 既有行为不改 |

## 4. 零基复核要点（非旧资产候选）

- **LeadPost 加字段**：源项目信号不全是职位帖（人员/组织/准入/公开事件），LeadPost 必填 `title/description/dedup_key` 且状态机面向匿名雇主还原；混用会污染既有线索流程。
- **subprocess 调 judge.py**：依赖本机 Codex CLI 登录/Windows 路径，无权限/审计/数据范围/网关，CI 不可复现。
- **rubric**：只有模型骨架的评分表；源项目明确无固定打分/权重，硬转会误导。

## 5. 实现边界（与本阶段非目标一致）

- 不声明 judgment/knowledge 类（不宣称准确率/校准；G1 未通过，校准留后续）。
- 不自动监测/自动联系/自动改线索·案件·触达状态；AI 只产出待审核建议。
- 默认 FakeLLM + 本地 mock 网关；不新增第三方依赖；不导入历史猎聘数据。
