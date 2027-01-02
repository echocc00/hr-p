---
status: current
date: 2027-01-02
phase: market-lead-agent-handoff
source_project: 市场线索agent项目
---

# 交接评估：市场线索agent项目可向 hr-p 提供的资产与融入方案

> 文档定位：给后续接手「市场线索agent项目 → hr-p」评估与实现的人使用。本文只做资产盘点、实现拆解和融入建议，不代表已经立项或改动 hr-p。
> 使用方式：先读 §0 结论与 §5 落点，再按需展开 §2 材料清单、§3 能力边界和 §4 实现链路。
> 一句话结论：源项目真正可交接的是**“单条线索判断的领域方法 + 结构化协议 + 证据/矛盾校验 + 人工反馈与回放思路”**；421 条猎聘数据、硬编码 job_id 规则和 Windows/Codex 脚本属于历史参考或需要重写的外壳，不能当作现成通用产品搬进 hr-p。

> 路径与行号：除特别说明外，路径均相对本仓库根目录；行号对应当前工作树快照（2027-01-02）。

## 0. 先看结论

### 0.1 源项目是什么

「市场线索agent项目」是一个面向期货行业猎头顾问的判断型 Agent 原型，外加一套围绕猎聘 421 条历史数据做采集、复核、导入和 Excel 交付的一次性数据工程。

- 业务范围：期货客户的五类岗位方向——投研、分支机构负责人、总部部门管理、期货 AI、风险管理子公司（`市场线索agent项目/AGENTS.md:5-6`）。
- 输入方式：顾问人工提供消息原文、聊天摘录、文章、公示或口述，以及已有客户/团队背景；**不是自动监测**（`市场线索agent项目/project/problem_definition.md:96-98`、`:173-177`）。
- 判断目标：某时点某条信号是否值得本团队现在跟进、投入到哪一步、下一步找谁核实什么、何时停止或重启（`市场线索agent项目/project/problem_definition.md:5-24`）。
- 当前状态：G0 定题已通过；**G1（案例建基）进行中、未通过**（`市场线索agent项目/README.md:17-19`）。已封装本地自用试运行，但跳过 G1 不等于验收通过。
- 明确不做：持续自动监测、自动联系客户、CRM、全量产品开发、自动训练或自动改规则（`市场线索agent项目/AGENTS.md:21-23`，`市场线索agent项目/.codex/agents/market_lead_agent.toml:14`）。

### 0.2 四类资产分层

| 层级 | 具体内容 | 能否直接进 hr-p | 建议处理 |
|---|---|---|---|
| **A. 可直接复用（低风险）** | 输入/输出 JSON 协议（字段结构）、来源引用机制、显式矛盾校验规则、提示词中的通用边界条款、人工反馈留痕字段设计 | 可作为设计蓝本；**仍需适配 hr-p 的状态、字段和 LLM 适配器** | 先搬“协议与规则”，不搬运行外壳 |
| **B. 需重构后复用** | 单条线索判断服务、白盒化判断框架、反馈/版本化回放、证据来源与案例隔离、猎聘数据中的证据/复核字段 | 需要改造成 Django service + `get_llm_client()`，不能直接 subprocess 调 Codex | 作为最小试点的核心范围 |
| **C. 仅作历史参考** | 421 条猎聘记录、198 个核实工作项、16 条旧跟进清单、62 条 AI 关键词复核、452 对相似候选、Excel/PostgreSQL 视图、历史专家判断 | 不作为运行引擎或评分规则 | 需要引用时先脱敏、隔离，不导入生产表 |
| **D. 不应迁移** | Codex CLI 调用方式、Windows `C:/Users/...` 路径、`.cmd` 启动脚本、`psql` 子进程导入、临时 `tmp/runtime.cjs` 工作簿运行时、硬编码 `job_id` 集合、固定数组长度 SQL 检查 | 不迁移 | 只保留其中的校验思路或字段定义，重写为 hr-p 原生实现 |

### 0.3 推荐决策

**不建议把源项目整体搬进 hr-p。** 推荐把源项目当作一个“业务判断领域包”：

1. 在 hr-p 新建一个预案件（建议名 `signals` 或 `lead_judgment`）或在 `leads` 下增加独立判断运行实体；**不要把所有信号硬塞进现有 `LeadPost`**，也**不要直接使用目前只有模型外壳的 `rubric` 作为判断引擎**。
2. 最小试点只做：`原始信号 + 来源/时点 + 客户/团队上下文 → 版本化判断运行 → 服务端校验 → 人工审核 → 反馈留痕`。AI 不直接改 `LeadPost`、`Case` 或触达状态。
3. 复用 hr-p 现有 `integrations/llm.py`、`audit`、`accounts.ScopedQuerySet`、`long_tasks`、版本化快照和 fail-closed 机制，先让本地 `FakeLLMClient` 和测试跑通，再接真实 LLM 网关。
4. 猎聘历史数据只作为参考和候选评测材料，不在第一阶段搬表、搬脚本或搬固定计数；如果确认需要做批量审核，再单独立数据导入任务。
5. 自动监测、自动联系、自动训练不在交接范围；当前源项目没有这些能力，也不应借融入名义默认开启。

## 1. 源项目现状与边界

### 1.1 业务定义已确认的内容

- 五类岗位方向与“按实际职责、组织层级、用人主体判断”的范围原则已明确（`市场线索agent项目/project/problem_definition.md:33-57`）。
- 判断单位是“某机构、某时间点的一条信号及相关材料”，不是给公司下一个永久标签（`市场线索agent项目/project/product_definition.md:23-31`）。
- 区分三种投入目的：具体岗位机会、目标客户进入、候选人供给机会（`市场线索agent项目/project/judgment_whitebox.md:21-29`）。
- 判断输出不是单一“是/否”或分数，而是动作组合与边界：`no_active_followup`、`zero_investment`、`light_verify`、`active_bd`、`active_delivery`、`limited_forward`、`stop_delivery`、`undetermined`（`市场线索agent项目/prompts/lead_judgment.md:23`）。
- 七个判断因素、十条候选命题与停止/重启条件已经业务审核通过，但**未正式冻结、不是已验证的通用规则**（`市场线索agent项目/project/judgment_whitebox.md:1-5`、`:76-108`）。

### 1.2 当前实现到了哪一步

| 能力 | 当前状态 | 证据 |
|---|---|---|
| 单条线索判断 | 已实现本地 CLI 入口，调用本机 Codex CLI；结果带结构化输出、来源校验和运行日志 | `市场线索agent项目/scripts/judge.py:109-172`、`scripts/agent.py:52-101` |
| 输入隔离与来源引用 | 已实现输入 schema、自动生成来源编号、输出引用编号校验 | `市场线索agent项目/scripts/judge.py:32-49`、`:52-99` |
| 显式矛盾校验 | 已实现身份阶段/零投入/停止交付/供应商准入/动作冲突等检查 | `市场线索agent项目/scripts/judge.py:69-99` |
| 人工反馈 | 已实现“关联运行编号追加反馈”，反馈文件标记 `recorded_pending_rule_review`、`rules_changed: false` | `市场线索agent项目/scripts/agent.py:33-44` |
| 开发回放 | 已实现按输入包批量回放，结果标注 `business_review: pending`，不是独立盲测 | `市场线索agent项目/scripts/replay.py:10-57` |
| 猎聘批量数据 | 已有 421 条历史样本、198 项核实工作项、AI 复核与工作簿产物；规则绑定历史 job_id | `市场线索agent项目/README.md:15-19`、`scripts/liepin_followup.py:15-31` |
| 持续监测/自动联系 | 未实现，且业务规范明确不启用 | `市场线索agent项目/AGENTS.md:21-23`、`README.md:7` |
| G1 业务验收 | 未通过；历史案例均为开发材料，不能当独立盲测或准确率 | `市场线索agent项目/README.md:18-19`、`comparison/development_review.md:3-5` |

### 1.3 时间与状态口径

- 源项目业务材料主要形成于 2026-10-05 至 2026-10-29；本交接日期为 2027-01-02。
- 下文的“421/198/16/62/13”等数字均为**特定历史快照**，不是当前实时数据库事实，也不是业务效果指标。源项目自己的 `AGENTS.md:33-37` 也要求后续运行读取实时库和最新断点，不能沿用历史数字作为当前事实。

## 2. 源项目材料盘点

> 源目录当前约 75 MB（含其自身 `.git` 等文件）；以下按用途分组，不逐一罗列所有历史运行日志。

### 2.1 核心业务文档

| 路径 | 内容 | 交接价值 | 可信边界 |
|---|---|---|---|
| `市场线索agent项目/README.md` | 入口、当前阶段、文件索引 | 快速了解项目定位与进度 | 文档状态快照；部分数字是历史阶段值 |
| `市场线索agent项目/AGENTS.md` | 业务范围、执行规则、猎聘采集规则、目录约定 | 理解业务证据纪律与人工边界 | 部分为长周期操作日志，不应整份灌入运行时提示词 |
| `市场线索agent项目/project/problem_definition.md` | 判断定义、五类岗位、信号渠道、跟进路径、边界 | 产品融入首先需要阅读的业务定义 | G0 通过不等于 G1 或判断有效性通过 |
| `市场线索agent项目/project/problem_definition_v0.1.md`、`problem_definition_v0.2.md` | 冻结基线与范围增补快照 | 追溯范围变化 | 历史冻结版本，不应覆盖当前定义 |
| `市场线索agent项目/project/product_definition.md` | Candidate 产品定义：核心用户、场景、D1/D2/D3 决策、输入输出 | 适合转成 hr-p 产品需求讨论稿 | 标注 Candidate，待业务复核；不是已定标签体系 |
| `市场线索agent项目/project/judgment_whitebox.md` | 七组判断因素、动作表、W01-W10 候选命题、停止/重启与已知案例对照 | 最适合提炼为 hr-p 的判断框架/提示词/评审清单 | 业务审核通过但未冻结；不是评分、权重或成交概率规则 |
| `市场线索agent项目/project/prototype_task.md` | 最小原型任务说明、输入输出约定、回放验收、CLI 命令 | 理解原型的运行方式与验收口径 | 文档中的 Windows 绝对路径不可直接使用 |
| `市场线索agent项目/project/case_plan.md` | G1 案例建基计划、案例完成标准与覆盖缺口 | 可转化为 hr-p 的评测/反馈采集方案 | G1 未通过；20—30 个目标未完成 |
| `市场线索agent项目/project/case_oral_template.md` | 真实案例口述采集模板 | 可用于 hr-p 后续沉淀业务案例 | 试用稿，不是冻结规则 |
| `市场线索agent项目/project/liepin_*.md`、`luoshu_*.md` | 猎聘复核、全网比对、AI 复核、专项研究说明 | 了解历史数据工程和证据口径 | 历史专项材料，部分包含真实业务信息 |
| `市场线索agent项目/docs/reference/业务判断型 Agent 开发范式 V0.1.md` | 方法论参考原文 | 作为产品/Agent 设计参考背景 | 参考文档，不是本项目已验证结论 |

### 2.2 机器协议、提示词与 Agent 配置

| 路径 | 内容 | 关键字段/用途 |
|---|---|---|
| `市场线索agent项目/schemas/lead_input.json` | 输入协议 | `material`、`judgment_at`、`sources[]`（`id/text/origin/known_at`）、`client_context`、`team_context`；`additionalProperties: false` |
| `市场线索agent项目/schemas/lead_output.json` | 输出协议 | 顶层必须包含 `decision_path`、`assessment`、`reasons`、`intervention`、`next_step`、`change_conditions`、`limitations` |
| `市场线索agent项目/schemas/market_radar.sql` | 猎聘数据 PostgreSQL schema 与中文视图 | `import_batches`、`source_documents`、`job_posts`、`job_assessments`、`followup_reviews`、`web_match_runs`、`ai_review_runs` 等；含固定历史批次/长度检查，只宜参考 |
| `市场线索agent项目/prompts/lead_judgment.md` | V0.4 单条判断提示词 | 角色、三阶段路径、五类范围、校招边界、动作语义、引用纪律、禁止编造/禁止自动联系 |
| `市场线索agent项目/.codex/agents/market_lead_agent.toml` | Codex 自定义 Agent 配置源 | 说明如何把线索交给 `agent.py`、如何保存反馈；含 Windows 路径与 Codex 依赖，**不要复制为 hr-p 配置** |

**输出协议的分组含义（融入时可直接映射为结构化 payload）**：

- `decision_path`：公司身份 `company`、目标客户属性 `target_customer`、当前投入路径 `investment`；路径枚举 `identify_first / evaluate_bd / combine_roles / standalone_delivery / undetermined`。
- `assessment`：目的（`role / client_entry / candidate_supply`）、范围（`in_scope / out_of_scope / unknown`）、动作数组（8 种动作）和一句话摘要。
- `reasons`：`support` / `opposition`，每条包含 `text`、`refs`、`kind`（`source_report / inference / unknown`）。
- `intervention`：`demand`、`headhunter`、`supplier`、`mandate` 四类状态，状态值为 `confirmed / reported / unknown / blocked / not_applicable`，每项带 `basis`、`refs`。
- `next_step`：对象或 `null`；对象区分 `material_review` 与 `client_contact`，包含 `target`、`entry`、`question`、`refs`。
- `change_conditions`：`stop` / `restart` 两个数组。
- `limitations`：仍未解决的决定性缺口、反证与竞争解释。

### 2.3 脚本清单

| 脚本 | 作用/入口 | 关键依赖与产物 | 迁移判断 |
|---|---|---|---|
| `scripts/judge.py` | 单条判断核心：`normalize` / `validate_output` / `run`；CLI 支持 `--text`、`--input`、`--case`、`--validate-only`、`--model` | 依赖 `jsonschema`、本机 `codex` CLI；读写 `run_logs/`；调用 `prompts/lead_judgment.md` | **重写**：保留协议和校验规则，删除 subprocess/Codex 耦合 |
| `scripts/agent.py` | 本地交互/单次入口、摘要、反馈追加；`--text`、`--date`、`--feedback`、`--correction` | 依赖 `judge.py`；反馈写 `human_prediction/<run_id>_feedback_*.json` | **重构**：把反馈接入 hr-p 审计/评审模型 |
| `scripts/replay.py` | 批量开发回放；`--validate-only`、`--cases`、`--input-pack` | 读 `datapack/development_inputs.json` 或输入包，写 `comparison/replay_*.json/.md` | **可改造成评测命令**；保留“非盲测/待业务审核”标记 |
| `scripts/liepin_pilot.py` | 猎聘初始 20 条：`capture / compare / validate / crosscheck / assess` | `bs4`、`scrapling.fetchers.Fetcher`；历史采集脚本 | 历史参考；不要直接进 hr-p 运行时 |
| `scripts/liepin_incremental.py` | 猎聘增量与公开采集、断点续采、解析、相似度比较、状态查看；动作较多（`today_*`、`public_*`、`capture_details`、`compare`、`status` 等） | `bs4`、`scrapling`（`DynamicFetcher/DynamicSession/Fetcher`）、`psql`；写 `comparison/`、`run_logs/` | 只参考“分批/停止/去重/断点”纪律；不搬浏览器脚本 |
| `scripts/liepin_web_match.py` | 198 个工作项的全网核验队列、检索、人工复核、工作簿验证；`prepare/queue/fetch/render/review/refresh/verify/import/verify-workbook` | `scrapling`、`psql`、xlsx 验证；产出/更新 `comparison/`、数据库 | 历史批处理；不能作为自动监测服务 |
| `scripts/liepin_ai_review.py` | 62 条 AI 关键词样本的离线复核；`collect/build/import-database` | 读数据库、写 `comparison/liepin_ai_review_*.json` 与 Markdown 报告 | 历史参考；复核规则硬编码，不迁移为通用分类器 |
| `scripts/liepin_followup.py` | 421 条五类范围复核、并组计划、198 个核实工作项、报告与验证；`inspect/prepare/review/verify` | 读 `comparison/liepin_scope_review_*.json`；含大量硬编码 `job_id` 集合 | **仅参考字段与复核流程**；不要复制集合 |
| `scripts/import_liepin_postgres.py` | 初始/增量 PostgreSQL 导入、往返校验、幂等检查；`--incremental --source-key` | 调用 `psql` 子进程；写 `radar.*` 并核对 | 不迁移实现；可参考“先校验后入库、回读一致” |
| `scripts/open_market_radar.py`、`open_market_radar.cmd` | 用已有配置打开 PostgreSQL 工具（Windows 便捷入口） | `psutil`、本地数据库配置 | 不迁移；属于本机环境工具 |
| `scripts/liepin_followup_workbook.mjs`、`liepin_ai_workbook.mjs` | 生成 Excel 工作簿 | 通过 `tmp/runtime.cjs` 加载 `@oai/artifact-tool`；当前 `tmp/runtime.cjs` 缺失，不能直接重跑 | 仅保留工作簿为历史产物；不要搬 Node 运行时 |
| `start_agent.cmd` | Windows 交互启动包装 | 依赖本机 Python/Codex 路径 | 不迁移 |

### 2.4 测试与验证材料

| 测试文件 | 覆盖重点 | 当前测试数 |
|---|---|---:|
| `tests/test_agent.py` | 反馈追加且不改原记录、反馈不触发模型、失败输出不作为建议、试运行用途/日期 | 5 |
| `tests/test_prototype.py` | 空输入、未知保持、引用缺失、零投入/授权/供应商/身份阶段的动作冲突、输入隔离 | 15 |
| `tests/test_incremental_import.py` | 增量批校验、重复/缺失/不完整拒绝、已知编号跳过、验证码/空白停止、断点快照 | 17 |
| `tests/test_liepin_ai_review.py` | 范围/原帖完整性、来源篡改、重复成员、跨组归属 | 4 |
| `tests/test_liepin_followup.py` | 421 条逐条覆盖、主体不迁移、旧 16 条保留、并组边界、打包/哈希 | 7 |
| `tests/test_market_radar_launcher.py` | 数据库连接合并与不变式 | 3 |
| **合计** |  | **51** |

**本轮验证事实（2027-01-02）**：

- 在临时 Python 3.11 虚拟环境补齐 `jsonschema`、`bs4`、`psutil`、`scrapling` 后运行全量 unittest：**51 个测试，50 通过、1 失败**。
- 唯一失败：`tests/test_liepin_followup.py:22` 的 `test_every_post_is_accounted_once`。历史 JSON 的 `input_hashes` 键保存为 Windows 反斜杠路径，macOS 生成 POSIX 斜杠路径；手工归一化后 10 个键与哈希一致。**未修改源码，测试仍为红灯**。
- 未下载/启动浏览器二进制，未做真实猎聘抓取；测试通过不等于业务准确率、G1 通过或真实采集能力。
- 本交接文档未修改 hr-p 源码，也未复跑 hr-p 的 pytest/CI；hr-p 侧为依据现有代码与文档的阅读结论。

### 2.5 案例、数据与证据材料

| 路径/目录 | 内容 | 数量/说明 | 处理建议 |
|---|---|---|---|
| `datapack/development_inputs.json` | 6 个个人案例时点 + 4 个外部对照的版本化输入 | 10 条开发回放输入 | 可脱敏后作为评测夹具；**不要当盲测集** |
| `datapack/new_signal_inputs.json` | 3 条新公开材料输入包 | 不含历史专家答案 | 可脱敏后作回归材料 |
| `raw_cases/` | 原始来源、口述、链接、截图、专项研究原始数据 | 47 个文件，约 23 MB | 只作证据档案；含真实业务/个人信息，导入前必须授权与脱敏 |
| `parsed_cases/` | 从原始材料整理的事实表 | 10 个案例 + 外部案例 + 猎聘解析 JSON，共 18 个文件 | 可用于学习“事实与判断分离”；不要把后续结果混入判断输入 |
| `human_prediction/` | 专家判断、反馈留痕、历史猎聘复核 | 10 个案例、外部案例、反馈 JSON、猎聘复核 JSON，共 15 个文件 | 评测/训练参考需隔离；不作为运行时提示词内容 |
| `comparison/` | 开发差异、新材料复核、回放结果、猎聘范围/网页/AI 复核 | 22 个文件，约 4.4 MB | `development_review.md`、`new_signal_review.md` 是理解历史分歧的入口 |
| `run_logs/` | 每次模型/采集/导入的运行记录、哈希、事件、结果 | 116 个文件，约 2.0 MB | 可参考运行留痕字段；不要直接导入生产审计表 |
| `project/liepin_followup_20261019.xlsx/.md` | 421 条五类复核与 198 个工作项 | 历史交付物 | 只读参考；数字是快照 |
| `project/liepin_ai_review_20261021.xlsx/.md` | 62 条 AI 关键词复核报告 | 36 个材料核实项，13 项 AI 主清单（来自 28 条原帖） | 只读参考；不能当独立岗位确认 |
| `project/liepin_web_match_20261019.md` | 198 项全网核验进度与逐项结果 | 197 初检 + 1 复用；18 条新增原帖主体核验 | 只读参考；企业归属不等于在招或委托 |
| `project/liepin_pilot.md`、`project/postgresql_setup.md` | 初始样本与数据库交付说明 | 历史工程记录 | 参考字段与流程 |
| `ai_prediction/`、`evaluation/`、`shadow_run/` | 预留目录 | **当前为空，未启用** | 不要写成已有独立预测、正式评估或影子运行 |

#### 猎聘历史数据的关键事实与口径

- 421 条是累计采集的职位编号数，不等于 421 个真实需求；421 条复核结果为：范围内线索 27 条、主体/层级待核 266 条、范围外 128 条；形成 198 个核实工作项（17 个范围内线索、181 个待主体或层级核实）（`市场线索agent项目/project/liepin_followup_20261019.md:5-13`）。
- 原有 16 条跟进清单和 20 条初始样本单独保留；并组/相似候选有 51 组、452 对结论；相似不等于同一雇主、同一招聘轮次或在招（`同上`）。
- 全网比对：198 项中 197 项初检、1 项复用；15 项中有原帖新增通过主体核验（其中 1 项部分通过），共 18 条原帖；期货主体 11 条、范围外主体 7 条（`市场线索agent项目/project/liepin_web_match_20261019.md:5-13`）。
- AI 复核：62 条原帖整理为 36 个材料核实项，其中 13 项具有明确 AI 研发/业务应用职责、来自 28 条原帖；13 是材料核实项数，不是已确认独立岗位或 HC，确认期货公司 AI 岗位为 0（`市场线索agent项目/project/liepin_ai_review_20261021.md:3-11`）。
- 以上全部是历史快照与人工复核产物；**不得**把 `job_id` 集合、固定计数、PostgreSQL 视图中的固定长度检查作为 hr-p 的运行时规则。

### 2.6 当前空置/不完整项

- `ai_prediction/`、`evaluation/`、`shadow_run/` 为空目录，说明独立预测、正式评估和影子运行尚未建立。
- Excel 工作簿脚本依赖的 `tmp/runtime.cjs` 当前不存在；`tmp/` 仅有两个历史手工浏览器文件，不能把工作簿脚本当成可复现运行入口。
- 源项目脚本含 Windows 路径、Codex CLI 登录假设和本地 PostgreSQL 配置；复制到 macOS/Linux 或 hr-p 容器不能直接运行。
- 原始材料和案例包含真实姓名、公司、薪酬、业务口述等敏感信息；当前副本只适合受控评估，不能直接进入演示数据、CI 或对外日志。

## 3. 能提供什么、能实现什么效果

### 3.1 当前已具备的能力（可作融入基础）

1. **把一条材料转成有边界的结构化判断建议**
   - 输出公司身份判断、目标客户属性、投资路径、动作、支持/反对理由、介入条件、下一步、停止/重启条件与限制。
   - 所有理由要求引用来源编号；来源说法、经验推断和未知分开表达（`prompts/lead_judgment.md:35-39`）。
   - 当前实际运行依赖本机 Codex CLI；效果是“待业务审核的建议”，不是已确认需求、委托或成交预测。

2. **确定性的结构与显式矛盾检查**
   - JSON Schema 校验字段结构；检查引用的来源 id 是否真实存在；检查匿名身份却建议联系、零投入却添加动作、停止交付却继续推荐、供应商受限却主动交付等显式冲突（`scripts/judge.py:52-99`）。
   - 失败或待修订输出不会被当成可用建议展示（`scripts/agent.py:14-30`）。
   - 这些检查只能拦住“结构与显式矛盾”，不能证明推理语义正确或业务判断正确。

3. **人工反馈留痕而不自动改规则**
   - 反馈记录原运行编号、输入哈希、反馈原话、`status=recorded_pending_rule_review`、`rules_changed=false`（`scripts/agent.py:33-44`）。
   - 这为 hr-p 提供了一种“先留痕、后版本化审核、再复跑”的反馈模式，而不是自动训练或直接线上改提示词。

4. **开发回放与已知边界对照**
   - 回放输入包不加载历史专家答案；回放报告把机械检查、期望边界和业务语义审核分开记录（`scripts/replay.py:18-57`）。
   - 当前已有 10 条开发回放和 3 条新材料回放；它们用于发现提示词/边界问题，不能作为独立准确率或盲测结果（`comparison/development_review.md:35-41`、`comparison/new_signal_review.md:1-5`）。

5. **猎聘批量数据治理样例**
   - 展示了如何记录原始来源、解析事实、人工复核、并组候选、数据库往返校验和工作簿交付。
   - 适合借鉴其“原始/事实/判断/结果分离”和“先校验后入库”的工程纪律；不适合把 421 条数据或硬编码规则直接作为产品功能。

### 3.2 融入 hr-p 后可能实现的效果（待实现、待验证）

以下均为**候选效果**，不是已证明的产品结果：

- 在 hr-p 中给线索增加“是否跟进 / 为什么 / 先核实什么 / 何时停止或重启”的建议层，帮助顾问做线索筛选和首轮行动准备。
- 把线索从“只有 JD 和雇主候选”扩展为“带来源引用、目标客户属性、介入条件、下一步问题的判断记录”。
- 用版本化运行和人工审核记录，让同一线索在不同时点、不同补充材料下的判断可追溯、可重放、可评估。
- 为 hr-p 的 `firstcall`、`outreach` 提供更前置的输入：确认值得跟进后，再把线索转为 `LeadPost` 或 `Case`，避免把不成熟信号直接推入重流程。
- 用脱敏后的开发案例集建立回归测试，约束提示词版本变更不突破关键边界。

### 3.3 不能承诺的效果

- 不能把它说成“自动监测系统”——源项目明确人工输入，且未授权自动监测（`市场线索agent项目/README.md:7`、`project/problem_definition.md:61`）。
- 不能把它说成“自动分类器/通用规则引擎”——大量猎聘规则绑定 421 条历史 `job_id`，不是可泛化的分类模型（`scripts/liepin_followup.py:15-31`）。
- 不能宣称“已确认需求、已取得委托、已找到人选或会成单”——历史计数和材料核实项均不等于业务结果（`README.md:15-19`、`project/liepin_ai_review_20261021.md:11`）。
- 不能宣称“模型判断准确率”或“G1 通过”——G1 未通过，开发回放不是独立盲测（`README.md:18-19`）。
- 不能承诺自动联系或自动触达——源项目无发送路径；hr-p 的邮件发送默认关闭，融入后也必须保留人工确认门。

## 4. 具体是怎么实现的

### 4.1 单条线索判断链路

```text
原始材料/口述（material）
  + judgment_at
  + 可选 sources[] / client_context / team_context
        ↓
scripts/judge.py: normalize() 校验输入、补齐默认字段、自动生成 S1..Sn 来源编号
        ↓
拼装 prompt: prompts/lead_judgment.md + problem_definition_v0.2.md + INPUT JSON
        ↓
codex exec --ephemeral --sandbox read-only --json --output-schema
        ↓
读取最后一条结构化输出 → validate_output()
  1) JSON Schema（schemas/lead_output.json）
  2) refs 必须存在于输入 sources
  3) 显式矛盾检查
        ↓
写 run_logs/<run_id>.json：输入、提示词/范围/runner 哈希、输出、检查结果、待审核状态
        ↓
scripts/agent.py 打印中文摘要；用户可提交反馈，反馈另存 human_prediction/
```

关键实现点：

- **输入归一化**：`material` 必填且非空；若没有显式 `sources`，把 `material` 作为 `S1`、把 `client_context`/`team_context` 依次作为 `S1..Sn` 来源；来源 id 不可重复、内容不可为空（`scripts/judge.py:32-49`）。
- **模型隔离**：`codex exec` 使用临时目录、`--ephemeral`、只读 sandbox、禁用 shell/multi-agent/web_search；只接受 `reasoning`/`agent_message` 事件，出现其他事件即拒绝（`scripts/judge.py:135-160`）。
- **输出检查**：结构错误、非法引用、具体公司无来源依据、目标客户有状态无来源、身份阶段越权、零投入生成下一步、停止交付与推荐冲突、供应商受限仍交付等都会进入 `checks`（`scripts/judge.py:52-99`）。
- **状态语义**：检查无错误时为 `generated_pending_business_review`；有错误为 `needs_revision`；调用/解析失败为 `failed`，失败不会伪装成业务建议（`scripts/judge.py:165-169`）。
- **可追溯**：运行日志记录 `input_hash`、`prompt_hash`、`scope_hash`、`runner_hash`、`cli_version`、`model`、事件与输出（`scripts/judge.py:119-124`、`:146-164`）。

### 4.2 判断反馈与回放链路

```text
人工阅读建议
  ├─ 无修改：继续人工决策（记录是否采用）
  └─ 有纠正：agent.py --feedback <run_id> --correction <原话>
                 ↓
      human_prediction/<run_id>_feedback_<hash8>.json
      { run_id, created_at, original_log, original_input_hash,
        feedback, status=recorded_pending_rule_review, rules_changed=false }
                 ↓
      后续由人确认适用条件 → 版本化修改提示词 → 复跑受影响材料
```

- 反馈**不自动训练、不覆盖原运行、不触发模型**（`scripts/agent.py:33-44`、`:63-67`；测试见 `tests/test_agent.py:14-58`）。
- 回放由 `replay.py` 读取 `datapack/development_inputs.json` 或 `--input-pack`，逐条调用 `run()`，输出到 `comparison/replay_<batch>.json/.md`；`comparison/development_expectations.json` 只在回放后用于展示“期望边界”，不会进入模型输入（`scripts/replay.py:18-57`）。
- 回放记录显式包含 `purpose=development_replay_not_blind` 或 `new_material_review_not_blind`、`business_review=pending`、`semantic_review=pending`，避免把工程检查误写成业务验收（`scripts/replay.py:30-46`）。

### 4.3 猎聘批量数据链路（只作历史参考）

```text
猎聘列表/详情（人工授权、低频、分批）
  → liepin_pilot.py / liepin_incremental.py 采集与解析
  → raw_cases/ + parsed_cases/ + comparison/ 原始/解析/比对快照
  → import_liepin_postgres.py 校验后导入 radar.*
  → liepin_followup.py / liepin_web_match.py / liepin_ai_review.py
  → 报告 md/xlsx + 数据库只读视图
```

- 采集规则强调每批最多 5 条、独立会话、正文出现即保存、编号去重、遇验证码/登录/空白停止；不是可持续监测服务（`市场线索agent项目/AGENTS.md:39-56`）。
- 范围复核与 AI 复核大量依赖人工整理的 `job_id` 集合和规则（`scripts/liepin_followup.py:15-100`）；MVP 不应把这部分当作通用算法移植。
- PostgreSQL schema 中的 `CHECK (jsonb_array_length(review->'items') = 198)` 等固定长度校验只适用于特定历史批次（`schemas/market_radar.sql:208-214`），不能成为 hr-p 通用约束。
- 工作簿是历史交付物而非可重放构建；脚本依赖缺失的 `tmp/runtime.cjs`。

### 4.4 参考命令与常见失败模式

以下命令仅用于理解源项目；工作目录为 `市场线索agent项目/`，原文档中的 Windows 绝对路径不要照抄。**命令假定已激活 Python 3.11+ 的临时虚拟环境并安装了所需依赖**：本机默认 `python3` 是 3.9.6，而 `judge.py` 需要 `tomllib`（3.11+）和 `jsonschema`；全量测试还需要 `bs4`、`psutil`、`scrapling==0.4.15` 及其导入依赖。`judge.py` / `agent.py` 需要本机已登录 Codex CLI，`replay.py --validate-only` 只校验输入结构、不调用模型。

```bash
# 只校验开发输入包结构，不调用模型
python3 -B scripts/replay.py --validate-only

# 单条判断（需要 Codex CLI；--date 属于 agent.py，不是 judge.py）
python3 -B scripts/agent.py --text '线索原文及已有背景' --date 2026-10-10

# 直接调用 judge.py 时不要传 --date
python3 -B scripts/judge.py --text '线索原文及已有背景'

# 给某次运行追加反馈（不触发模型）
python3 -B scripts/agent.py --feedback <run_id> --correction '这里应轻量核实……'

# 运行工程测试（注意：测试不是业务准确率验证）
python3 -B -m unittest discover -s tests -v
```

常见失败/拒绝模式：

| 场景 | 源项目行为 | 对 hr-p 的启示 |
|---|---|---|
| 未安装/未登录 Codex CLI | `judge.run` 返回失败记录，不生成模拟结论（`scripts/judge.py:127-129`） | 改接 hr-p `get_llm_client()`；生产缺配置必须 fail-closed，不能悄悄用 Fake |
| 空材料、来源编号重复、引用不存在 | 输入/输出校验失败，状态为需修订或拒绝（`scripts/judge.py:34-48`、`:52-68`） | 校验器做成纯函数并覆盖负例 |
| 模型输出结构不合法或出现非纯推理事件 | 记录失败/拒绝接受到输出（`scripts/judge.py:157-166`） | 模型输出只作候选；异常与结构错误不落“可用判断” |
| 反馈找不到运行编号 | 报错且不调用模型、不写文件（`scripts/agent.py:34-38`） | 反馈必须关联已有运行，避免孤立证据 |
| 猎聘遇到登录/验证码/空白 | 停止后续采集，不绕过验证（`市场线索agent项目/AGENTS.md:41-56`） | 如未来接采集，同样遵守停止与授权边界，不做绕过 |
| 工作簿脚本缺少 `tmp/runtime.cjs` | 无法在当前副本直接运行 | 不要把历史 Excel 生成为平台依赖 |
| macOS 下执行 `test_liepin_followup` | 历史路径键为反斜杠，路径比较失败（`tests/test_liepin_followup.py:22`） | 跨平台路径/哈希设计要在 hr-p 中测试 |

## 5. 与 hr-p 的落点映射

### 5.1 hr-p 现有底座（已核对）

| hr-p 模块/文件 | 当前状态 | 可复用点 | 注意边界 |
|---|---|---|---|
| `django/hrp/leads/models.py:9-151` | `LeadPost`：粘贴/CSV/JSON/HTML/URL/猎聘来源、去重、优先级、雇主确认、转案件 | 职位线索、雇主候选、转案件、团队去重 | 字段和状态面向“职位帖 + 匿名雇主还原”，不是任意市场信号；`title`/`description`/`dedup_key` 必填 |
| `django/hrp/leads/models.py:151-259` | `LeadMatchRun`、`EmployerCandidate`：版本化匹配运行与证据候选 | 运行版本、输入快照、证据列表、候选待确认 | 现有匹配是“还原匿名雇主”，不是“这条信号值不值得跟” |
| `django/hrp/leads/services.py:198-297` | `match_lead`：特征 → 搜索 → LLM → 服务端对齐 → 落库 → 审计；使用 `long_task_slot` | 新增判断服务可复用同一模式 | 现有节点 `lead_match` 不能直接复用为 `lead_judgment`，需新节点和提示词 |
| `django/hrp/leads/alignment.py:160-196` | `align_llm_candidates`：公司名必须在搜索结果、证据 URL 白名单、服务端重算分数 | 可借鉴“模型输出必须被服务端对齐”的思路 | 线索判断的校验重点是 refs、动作矛盾和状态门，不是公司名/URL 白名单 |
| `django/hrp/firstcall/models.py:147-192` | `FirstCallNode`：节点版本、输入快照、输出、上游引用、过期标记 | 版本化运行/节点快照的现成范式 | 节点绑定 `cases.Case`，不能直接承载案件前的市场信号 |
| `django/hrp/firstcall/models.py:7-42` | `FirstCallMaterial`：案件材料、来源类型、可信度 | 来源/可信度字段可借鉴 | `case` 是必填外键；案件前信号不要硬塞 |
| `django/hrp/cases/models.py:9-53` | `Case`：code/title/jd/stage/status + 团队范围 | 人工采纳后可转案件 | 案件是执行对象，不是线索判断记录；不要跳过采纳直接建案件 |
| `django/hrp/rubric/models.py:7-75` | `RubricVersion` / `RubricCriterion` 领域模型 | 未来若要做可配置评分/维度时可扩展 | 当前只有模型、admin 注册和 `/rubric/` 列表（`django/hrp/workbench/urls.py:80`）；**不是判断引擎，也不适合把无权重 Whitebox 命题硬塞成评分表** |
| `django/hrp/accounts/scoping.py:17-44` | `scope_filter_q` / `ScopedQuerySet.for_user` | 新运行实体挂 `owner/team`，列表按行级范围过滤 | 新模型需自行接入 manager/约束 |
| `django/hrp/audit/models.py:8-60`、`audit/services.py:28-48` | 只追加审计，自动脱敏敏感键 | 运行、审核、采纳、反馈都写审计 | 不要把完整密钥/敏感原文无控制地写进 `after` |
| `django/hrp/integrations/llm.py:84-130`、`:392-490` | 默认 FakeLLM（本地/测试）+ OpenAI 兼容网关（`HRP_LLM_BASE_URL`）；生产 fail-closed | 新节点接入 `chat_json` 和 Fake 构建器，测试无需外网 | `FakeLLMClient` 按 `_build_<node>` 方法分发，需要新增 `_build_lead_judgment` 之类的节点；hr-p 当前不依赖 `jsonschema`（`django/pyproject.toml` 依赖清单） |
| `django/hrp/integrations/long_tasks.py`、`leads/services.py:225` | 长任务并发槽 | 判断运行包在槽内，防止并发失控 | 与现有 `match_lead` 行为保持一致 |

### 5.2 推荐落点：独立 `signals`/`lead_judgment` 域 + 可选手工挂接 `LeadPost`/`Case`

**原因**：源项目的判断对象不总是职位帖，可能是人员变化、组织变化、准入信息或公开事件；`LeadPost` 要求 `title`/`description`/`dedup_key`，`Case` 代表已进入执行流程的案件。把两者混在一个实体上，会让状态机和数据范围变得模糊。

建议最小领域对象（名称可在设计阶段调整）：

| 候选对象 | 职责 | 建议关键字段 | 对应源项目概念 |
|---|---|---|---|
| `MarketSignal`（或 `Signal`） | 一条线索/信号的原始输入与上下文 | `team`、`owner`、`raw_material`、`judgment_at`、`source_items`（JSON 或子表：id/text/origin/known_at）、`client_context`、`team_context`、`scope`/`status`、可选 `lead_post`/`case` 外键、`created_by` | `lead_input.json` |
| `SignalAssessmentRun` | 一次版本化判断运行 | `signal`、`version`、`input_snapshot`、`output_payload`、`checks`、`prompt_version`/`schema_version`、`llm_provider`/`model_name`、`status`（生成待审核/需修订/失败）、`review_status`（待审/采纳/驳回）、`reviewed_by`、`reviewed_at`、`created_by`、时间 | `judge.run` + `LeadMatchRun`/`FirstCallNode` |
| `SignalAssessmentFeedback`（或评审记录） | 人工纠正、采用结论与后续结果 | `run`、`reviewer`、`decision`、`feedback_text`、`created_at`、`rules_changed=false`、可选 `result_note` | `agent.feedback` 文件 |
| 可选 `SignalSource` 子表 | 若需要按来源查询/引用，则把来源拆成行；MVP 可先用 JSON | `id`/`label`、`text`、`origin`、`known_at`、`url` | `lead_input.sources` |

**服务层形态（与 hr-p 现有分层一致）**：

```text
signals_view / API
  → signals.services.create_signal / run_assessment / review_assessment
      → accounts scope 校验
      → 组装 input snapshot（保留原文、sources、时点、背景、版本哈希）
      → 构造带 `NODE_KEY: lead_judgment` 与 `INPUT_JSON:` 的 system/user prompt
      → integrations.llm.get_llm_client().chat_json(system, user_prompt)
        （FakeLLMClient 从 user prompt 解析 NODE_KEY/INPUT_JSON，再分发到 _build_lead_judgment）
      → 校验器：schema + refs + 显式矛盾检查
      → transaction.atomic 保存 run（失败/不合规不落“可用结论”）
      → audit.services.log_event 记录 run/review/adopt
  → workbench 模板显示建议、来源引用、限制、检查结果、审核按钮
```

**关键原则**：

1. **AI 只产出候选建议**。`SignalAssessmentRun` 可以保存 `generated_pending_review`；不能根据输出自动改 `LeadPost.status`、`Case.stage` 或触达状态。
2. **人工采纳是显式动作**：采纳时可选择“仅记录判断”“创建 `LeadPost`”“转为 `Case`”等；每个动作要有权限、事务和审计。创建 `LeadPost` 时由人工补/确认标题、JD、去重键，或从已有 `LeadPost` 关联。
3. **服务端校验独立于模型**：把 `validate_output` 的检查从 `judge.py` 重构为可单测的纯函数/服务，不依赖 Codex CLI；对 `refs` 的存在性、动作冲突、未知身份、零投入、供应商限制进行确定性断言。
4. **版本化与回放**：保留 `input_snapshot`、`prompt_version`、`schema_version`、`llm_provider`、`model_name` 和 `checks`；新增本地 Fake 节点和回归测试。回放只作为回归，不声称独立准确率。
5. **复用评测材料前先脱敏**：`datapack/` 和 `comparison/` 可以作为案例来源，但不能把含真实姓名/公司的 `raw_cases/`、`human_prediction/` 原样提交到 hr-p 仓库或 CI。

### 5.3 备选方案对比

| 方案 | 做法 | 优点 | 风险/结论 |
|---|---|---|---|
| **A. 新建 `signals`/`lead_judgment` 域（推荐）** | 新 `MarketSignal` + `SignalAssessmentRun`；可选手工关联 `LeadPost`/`Case` | 支持非职位信号；不污染现有 `leads`/`cases` 状态机；可独立评测、权限、审计 | 多一个领域模型和页面；需设计边界，但最符合源项目业务对象 |
| B. 在 `leads` 上直接加字段/动作 | 给 `LeadPost` 加判断字段，复用线索页 | 表单/页面改动少 | 源项目输入不全是职位帖；会混淆“雇主还原”和“是否值得跟进”；不推荐 |
| C. 用 `rubric` 当作判断存储 | 将 `RubricCriterion` 存七组因素和命题 | 模型已存在 | `rubric` 当前只有骨架且是评分表结构；源项目明确无评分/权重，硬转会误导；不推荐 |
| D. 直接调用源项目 `judge.py` | hr-p 服务里 subprocess 调 Codex | 看似少写代码 | 依赖用户本机登录、Windows 路径、不可插拔 LLM 网关、无 Django 权限/审计集成；不应采用 |

### 5.4 不应直接迁移的实现

- `codex exec` 命令及事件白名单逻辑：保留“只读、隔离、只接受最终结构化输出”的精神，改由 hr-p 的 LLM 网关实现。
- `.codex/agents/market_lead_agent.toml` 中的 `C:/Users/...` 路径与 Python 绝对路径。
- `scripts/liepin_followup.py` 的硬编码 `DEPARTMENT`、`BRANCH`、`AI`、`RISK` 等 job_id 集合。
- `schemas/market_radar.sql` 中固定数组长度/固定批次视图；`import_liepin_postgres.py` 的 `psql` 子进程方式。
- `tmp/runtime.cjs`、`.mjs` 工作簿脚本和 `start_agent.cmd`；它们依赖本机环境、缺失运行时或 Windows 启动器。
- 任何将 421/198/16/62/13 等历史数字写成 hr-p 代码常量或 SLA 的做法。

## 6. 分阶段实施建议与验收

### 6.1 Phase 0：先定产品边界（不写业务代码）

需要业务/产品确认：

1. **信号范围**：只接已有 `LeadPost` 的职位帖信号，还是也支持人员变化、组织变化、准入/招标、公开事件等非职位信号？（决定是否需要独立 `MarketSignal`。）
2. **使用角色**：谁可以发起判断、查看、采纳、驳回、转线索/转案件？是否沿用 hr-p 的 `data_scope` 1/2/3？
3. **输入来源与权限**：是否允许导入 `datapack/`、`comparison/`、`raw_cases/` 中的哪些材料；真实姓名/公司如何脱敏；是否需要顾问确认同意。
4. **成功标准**：最小试点以“关键边界零违例 + 人工可审阅 + 不误改状态”为目标，还是还要求准确率/采用率？（后者需要正式评测集和业务审核，不能由开发自评。）
5. **是否接真实 LLM**：先用 FakeLLM 完成本地回归，还是同时接 `HRP_LLM_BASE_URL` 做小样本 smoke？真实模型输出效果另行记录。
6. **猎聘历史数据**：是否只保留为参考，还是另立导入/字段映射任务？本交接建议不进入第一阶段。

### 6.2 Phase 1：最小纵向试点（建议 P0）

**交付范围**：

- 新领域模型/迁移（`MarketSignal`、`SignalAssessmentRun`；可选反馈表）。
- `lead_judgment` 提示词版本与 JSON 输出校验器（从 `schemas/lead_output.json` + `judge.py:validate_output` 的规则语义重构，不直接调用 Codex）。
- `integrations/llm.py` 增加 Fake 节点构建器和真实网关调用支持（沿用 `get_llm_client()` / fail-closed）。
- 服务层：发起判断、重试/版本化、人工审核/采纳/驳回、反馈留痕，全部接 `accounts` 权限、`audit`、`long_tasks`。
- 最小页面：在 hr-p 工作台增加信号列表/详情或在线索详情增加“市场信号判断”区；展示来源引用、限制、检查结果、状态，**待审核/失败结果不伪装成可用建议**。
- 测试：FakeLLM 下的成功/结构错误/非法引用/显式矛盾/权限/审计/不发生自动状态变更。

**Phase 1 验收标准（建议）**：

1. 输入 `material` 为空或缺少来源时，拒绝生成业务结论；未知公司、未知时点、未知准入保持未知，不编造。
2. 所有支持/反对理由的 `refs` 只能指向本次输入来源；引用不存在时拒绝落库或标记需修订。
3. 明显矛盾必须被拦截：`identify_first` 却建议联系/BD/交付；`zero_investment` 却有 `next_step` 或主动动作；`supplier.status=blocked` 却 `active_delivery`/`limited_forward`；`stop_delivery` 与 `active_delivery` 冲突（对照 `scripts/judge.py:69-99`）。
4. 运行失败、模型异常或结构不合规时，不产生“已采纳/可执行”结果，且不自动修改 `LeadPost`、`Case` 或触达状态。
5. 写操作有权限范围校验与审计；查看列表遵循 hr-p 行级数据范围，越权详情返回 403/不可见。
6. 本地默认 Fake 可跑通；生产未配置 LLM 时 fail-closed；日志和审计不含密钥或完整敏感原文。
7. 至少跑通脱敏后的开发案例回归（不是独立盲测），记录边界违例与人工判断；回放结果不能称为“准确率”或 G1 通过。

### 6.3 Phase 2：增强判断能力

- 将来源从 JSON 拆为可查询子表/引用（如需要按来源追溯、引用原文和链接）。
- 增强上下文：客户关系/准入状态、目标客户属性、团队专业能力、现有人选与意愿；避免把“未提供”默认成“没有”。
- 支持重新判断/版本比较、提示词版本归档、人工评审队列和采用/驳回统计（统计口径需业务确认）。
- 如果产品确认要做显式评分/排序，再评估 `rubric` 扩展；在此之前不要把 Whitebox 因素变成权重分数。

### 6.4 Phase 3：评测与版本化

- 在业务确认和脱敏后，整理一个隔离的评测目录/数据集；区分：开发回放集、新公开材料、真实影子运行。
- 每次提示词/模型/校验规则变化，记录版本并复跑受影响案例；保留原输出和人工评审，不覆盖历史。
- 关键指标先看“严重边界违例数”和人工语义审核差异；在业务验收前，不报告独立准确率、转化率或商业成效。
- 若未来要做持续信号源监测，另立需求、来源授权、频率/合规评估，不纳入本次融入的默认范围。

### 6.5 本阶段明确不做

- 不搬 Codex CLI、Windows `.cmd`、`psql` 子进程和工作簿运行时。
- 不导入 421 条历史数据为线上业务数据，不复制硬编码 `job_id` 规则。
- 不自动创建/修改线索、案件、触达或联系客户。
- 不把 `rubric` 骨架当作现成评估引擎，不伪造真实 LLM 准确率。

## 7. 风险、合规与待确认事项

### 7.1 主要风险

| 风险 | 说明 | 缓解 |
|---|---|---|
| 把“候选规则”当“已验证规则” | `judgment_whitebox.md` 是审核通过但未冻结的候选稿；G1 未通过 | 提示词/校验中保留“待业务审核”，评测区分候选与实际采用 |
| 数据/答案泄漏 | `raw_cases/`、`human_prediction/` 含真实材料与专家判断；若进入测试数据/prompt 会污染评测 | 运行提示词只用通用规则；评测数据隔离、脱敏、访问控制；不把 `human_prediction/` 内容放进模型输入 |
| 模型与提示词漂移 | 真实模型回归行为与 Fake 不同；源项目的 Codex 模型与本机配置不可假定一致 | 用 hr-p 现有 Fake + 真实网关 smoke 分层验证；记录 provider/model、prompt/schema hash；失败 fail-closed |
| 隐私与业务敏感信息 | 源材料包含真实姓名、公司、薪酬、客户关系和历史业务结果 | 导入前确认授权与脱敏；不把原始案例提交 CI/演示；日志脱敏 |
| 历史数据过期 | 421/198 等是 2026-10 快照，源项目自己也要求读实时库 | 不写死计数、不在视图/测试中固化历史批次；如要做批量任务重新设计数据管道 |
| 过度设计 | 源项目是原型 + 一次性数据工程，hr-p 是多用户工作台 | 先做最小纵向试点，验收边界与人工流程后再扩展 |

### 7.2 数据使用与隔离建议

- **运行输入**：通用提示词 + 当前信号材料 + 用户提供的来源/背景；不要自动读取 `raw_cases/`、`human_prediction/`、`comparison/` 中的历史答案。
- **评测材料**：将 `datapack/` 和 `comparison/` 中适合的案例筛选、脱敏后放到独立测试夹具目录；与生产数据表隔离。
- **专家判断**：`human_prediction/` 只用于离线评审/对照，不进入运行时上下文；来源原话和后续结果分开保存。
- **审计**：记录运行、审核、采纳、反馈动作及必要哈希；避免记录完整敏感原文或密钥。

### 7.3 交接时仍待回答的问题

1. hr-p 是否已有“客户/目标客户/供应商准入”模型或字段，还是需要在 `signals` 中新建？当前 `cases.Case` 只包含案件基本信息，未看到独立客户主数据模型（需后续设计核对）。
2. 市场信号与现有 `LeadPost` 的关系：一对一、可选关联，还是只有人工采纳后创建 `LeadPost`？建议默认“可选关联 + 人工采纳后转”。
3. 判断输出是否要保留源项目的中文枚举/英文键名，还是映射为 hr-p 内部枚举并做兼容层？
4. 是否接受新增 `jsonschema` 依赖；若不接受，需要将 `schemas/lead_output.json` 转成 stdlib 校验器，并补齐嵌套字段校验测试。
5. 真实 LLM 网关、模型、超时、成本上限和评估样本由谁提供？当前只能确定代码接口，不能确定模型效果。
6. 反馈的“采用/不采用/纠正/实际结果”是否要纳入业务指标统计；统计口径是什么？

## 8. 交接阅读顺序与接手清单

### 8.1 推荐阅读顺序

1. 本文 §0、§5、§6。
2. 业务定义：`市场线索agent项目/project/problem_definition.md` → `project/product_definition.md` → `project/judgment_whitebox.md`。
3. 协议与提示词：`schemas/lead_input.json`、`schemas/lead_output.json`、`prompts/lead_judgment.md`。
4. 运行与校验：`scripts/judge.py` → `scripts/agent.py` → `scripts/replay.py`。
5. 历史差异与边界：`comparison/development_review.md`、`comparison/new_signal_review.md`、`project/case_plan.md`。
6. 如确需批量数据：`project/liepin_followup_20261019.md`、`project/liepin_web_match_20261019.md`、`project/liepin_ai_review_20261021.md`、`schemas/market_radar.sql`、`scripts/liepin_*.py`。

### 8.2 接手后第一天可做的核对

- [ ] 运行源项目测试前，先确认仅使用临时环境，不改动源目录；若运行测试，记录 50/51 的已知跨平台失败（`tests/test_liepin_followup.py:22`）。
- [ ] 确认 hr-p 是否已有客户/供应商/信号相关模型，避免重复建模。
- [ ] 确认 hr-p 的权限、审计、FakeLLM 和长任务槽用法是否能直接复用到新领域模型。
- [ ] 与业务负责人确认 §6.1 的六个问题，尤其是“只做职位信号还是也做人员/组织变化信号”。
- [ ] 先写纯函数校验器与 FakeLLM 测试，再决定是否接真实模型；不要先搬 Codex CLI 或猎聘脚本。

---

**交接结论**：源项目值得交接的是**业务问题定义、Whitebox 判断框架、结构化输入输出协议、来源引用/显式矛盾校验、人工反馈与回放纪律**，以及可脱敏复用的开发案例；它不是可整体迁移的软件产品。hr-p 应以新领域模型 + 现有 LLM/审计/权限底座做最小试点，先证明“建议可追溯、边界不越权、人工可审核”，再讨论扩展判断规则、评测指标或数据源接入。
