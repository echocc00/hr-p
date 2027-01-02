---
status: current
date: 2027-01-02
stage_target: deliverable
contract_id: 82
project_id: 103
phase: 2027-01-02-market-lead-signal-chain
tasks: [120, 121, 122, 123, 124]
---

# 设计文档：市场信号判断 → 线索 → 触达 全链路（2027-01-02）

> 契约：`contracts #82`（project 103，phase `2027-01-02-market-lead-signal-chain`，`stage_target=deliverable`，`uiScope=surface`）。
> 用户对齐（ask `ask_744c77213d65ca608c046d28`）：① 范围 = 判断→线索→触达全链路打通；② 级别 = 与线索/触达同为 deliverable（契约 #67/#69 同级）。
> 输入：`docs/research/2027-01-02-market-lead-agent-handoff.md`（源项目交接评估）、`docs/research/2027-01-02-market-lead-signal-chain-reuse.md`、`docs/research/2027-01-02-market-lead-signal-chain-zero-based.json`。
> Route Card（code-flow）：`L3`；chain = `vc-research/wheel-first 零基比较 → ui-design(UI-2 surface，沿用 django/DESIGN.md 方向 A) → vc-design → writing-plans → TDD → vc-test → vc-ship stage gate → record_review`；uiScope=`surface`；executionMode=`main`；skipped = 外网轮子深搜 / judgment 校准评测 / 真实 LLM 效果验证 / 自动监测·联系·历史数据；stop = 不可逆 / 安全边界 / 计划外副作用 / 计划全坏。
> 质量画像：`changeClasses=["deterministic","product"]`、`riskLevel="high"`、`vcShipVersion="v8"`；无 knowledge / 无 judgment（**不宣称判断准确率/校准；G1 未通过**，校准评测留后续 phase，见 nonGoals）。

## 1. 顶层（L0）

- **一句话需求**：猎头顾问把一条人工提供的市场信号（原始材料 + 判断时点 + 客户/团队背景）录入工作台，AI 产出**待审核的结构化判断建议**（公司身份/目标客户属性/投入路径、用途·范围·动作、带来源引用的支持与反对理由、四类介入条件、下一步、停止/重启条件、限制），服务端做结构/引用/显式矛盾校验；顾问人工采纳后把信号转为线索（`LeadPost`），并在线索详情创建触达目标（`OutreachTarget`，自动带入信号来源为已知事实），进入既有 4 轮触达序列。
- **谁在什么时刻用**：猎头顾问（`demo_consultant` 等）拿到一条期货行业公开信号或口述材料、需要判断是否值得跟进时；入口 `/signals/`、`/signals/new/`、`/signals/<pk>/`，随后 `/leads/<pk>/`、`/outreach/<pk>/`。
- **边界**：
  - 负责：`hrp/signals` 领域模型与迁移（`MarketSignal` / `SignalAssessmentRun` / `SignalAssessmentFeedback`）；输入归一化与校验器（结构/枚举/引用/显式矛盾，stdlib 实现）；`lead_judgment` 提示词与 FakeLLM 节点；版本化运行、人工审核（采纳/驳回）、反馈留痕、采纳后转 `LeadPost`；`OutreachTarget.lead_post` 外键与 `create_target_from_lead`（带入信号来源事实）；工作台信号三页 + 线索详情「来源信号/转为触达目标」区 + 触达详情「来源线索」；导航/首页卡片；代码/文档/金路径/UI 审计/视觉评审。
  - 不负责：自动监测、自动联系、自动改线索/案件/触达状态；不迁移 Codex CLI/Windows 脚本/psql/工作簿；不导入 421 条历史数据与硬编码 `job_id` 规则；不接真实 LLM 效果验证；不宣告准确率/校准。
- **结果契约对齐**：`stage_target=deliverable`；原方案阶段门对照：
  - OC-1（by=user）：全链路 ≤15 步 / ≤8 分钟；独立走查（docs_only）同样通过。
  - AC-1..AC-12 覆盖：校验器 → 服务/FakeLLM → 视图/权限 → 线索→触达 → 全量门 → 金路径 → UI source/design/mobile 审计 → 视觉评审+用户验收 → 破坏验证 → 文档。
- **成功标准（SC）**：
  - SC-0（结果型 / OC-1）：顾问按 `docs/signals/使用与验收.md §5` 完成新建信号→判断→采纳→转线索→建触达目标→生成 4 轮序列，全部预期一致；用户 `ask_user` 验收通过；fresh-agent 独立走查通过。
  - SC-1（工件型 / AC-1..AC-5）：校验器/服务/视图/链路单测全绿；全量 check/migrate/makemigrations/pytest/ruff 通过；不新增依赖。
  - SC-2（工件型 / AC-6/AC-11）：隔离金路径 `scripts/verify_signal_chain_flow.sh` exit 0 且无 500；3 处破坏验证变红后恢复全绿。
  - SC-3（工件型 / AC-7..AC-12）：UI source/design/mobile 审计 0 high；六轴视觉评审 Ship + 用户确认；文档与索引/决策落盘。
- **非目标 / 不做**（与契约 #82 `nonGoals` 一致）：见契约；核心 6 条：不声明 judgment/knowledge、不自动监测/联系/改状态、不接真实 LLM 效果验证、不搬历史数据/源脚本、不破坏既有 leads/outreach、不新增第三方依赖。
- **约束**：Python 3.14 + Django 5.2.20 + 模板（无前端构建）；stdlib 校验器；所有读写走 `data_scope`（`for_user` + `assert_can_access`）；写操作写 `audit.log_event`；LLM 走 `get_llm_client()`（测试/Fake 默认，生产 fail-closed）；运行包在 `long_task_slot` 内。
- **非功能**：运行失败/结构不合规**不产生可用结论**（不展示采纳按钮、不能转线索）；日志/审计不写完整敏感原文（只记长度/编号/哈希）；不改既有数据结构语义（仅新增可空外键）。

## 2. 模块卡

### 模块 A：`signals-domain`（`hrp/signals`）— standardCard `web-crud`
- **scene**：顾问录入信号 → 版本化判断运行 → 服务端校验 → 人工审核/反馈 → 采纳后转线索。
- **数据模型**（`hrp/signals/models.py`，迁移 `0001_initial.py`）：
  - `MarketSignal`：`team`、`owner`、`created_by`、`raw_material`(TextField)、`judgment_at`(50 blank)、`source_items`(JSON list `{id,text,origin,known_at}`)、`client_context` / `team_context`(TextField blank)、`lead_post`(FK `leads.LeadPost` null SET_NULL related_name=`source_signals`)、`created_at`/`updated_at`；`objects = ScopedQuerySet.as_manager()`；ordering `["-updated_at","-id"]`；属性 `latest_run`、`state_code/state_label/badge_class`。
  - `SignalAssessmentRun`：`signal`(FK CASCADE `runs`)、`version`、`input_snapshot`(JSON incl. `input_hash`)、`output_payload`(JSON)、`checks`(JSON list)、`error`(300 blank)、`prompt_version`=`lead_judgment/v1`、`schema_version`=`lead_output/v1`、`llm_provider`/`model_name`、`status`(`generated_pending_review`/`needs_revision`/`failed`)、`review_status`(`pending`/`adopted`/`rejected`)、`reviewed_by`/`reviewed_at`/`review_note`、`created_by`、`created_at`；唯一约束 `(signal, version)`；ordering `["-version","-id"]`；属性 `status_label`/`review_status_label`/`badge_class`/`is_reviewable`（`status==generated_pending_review and not checks and review_status==pending`）。
  - `SignalAssessmentFeedback`：`run`(FK CASCADE `feedbacks`)、`reviewer`、`feedback_text`、`rules_changed`(bool default False)、`created_at`；ordering `["-created_at","-id"]`。
- **接口契约**：
  - `signals/validators.py`：`normalize_input(*, material, judgment_at=None, client_context=None, team_context=None, sources=None) -> dict`（material 非空；sources 唯一/非空；缺省自动 `S1..Sn` = material + client_context + team_context；`input_hash` 由服务计算）；`validate_output(sources, output) -> list[str]`（结构/枚举/必填/额外字段 → 引用存在性 → 显式矛盾 7 类；结构与语义都去重）。
  - `signals/errors.py`：`SignalError(message, status=400)`。
  - `signals/services.py`：`create_signal` / `run_assessment` / `review_run` / `add_feedback` / `convert_to_lead` / `signal_stats` / `signals_queryset`；写操作全部 `audit.log_event`（`signal_create`/`signal_assessment_run`/`signal_assessment_failed`/`signal_assessment_review`/`signal_feedback_add`/`signal_convert_lead`）。
    - `run_assessment`：`version = max+1`；`llm = llm or get_llm_client()`；捕获 `LLMError` → 落 `failed` 运行（`error` 截断 300、`output_payload={}`、`checks=[]`）并审计，不抛 502 之外异常；输出结构/引用/矛盾错误 → `needs_revision`（保存 output + checks）；无错误 → `generated_pending_review`。**任何状态都不自动改 `LeadPost`/`Case`/`OutreachTarget`**。
    - `review_run(run, user, decision in {adopted,rejected}, note)`：仅 `is_reviewable` 可审核；置 `review_status/reviewed_by/reviewed_at/review_note`；不可重复审核（400）。
    - `add_feedback(run, user, text)`：仅留痕（`rules_changed=False`），不调用模型、不改 run 状态；空文本/超 4000 → 400。
    - `convert_to_lead(run, user, title="", description="", priority="medium", confirmed_company="")`：必须 `review_status==adopted`；`signal.lead_post` 已存在 → 幂等返回；title 缺省取信号首行（≤60 字）否则 `市场信号 {pk}`；description 缺省 = `raw_material`；`dedup_key = compute_dedup_key({"external_id": f"signal-{signal.pk}", "title":..., "description":...})`；`confirmed_company` 非空 → `status=confirmed` + `confirmed_by/at`；建立 `LeadPost`（`source_kind=paste`, `raw_text=raw_material`, `team=signal.team`, `owner=signal.owner or user`）；`signal.lead_post = lead`；审计 `signal_convert_lead`。
  - `signals/prompts.py`：`LEAD_JUDGMENT_SYSTEM`（源项目 `prompts/lead_judgment.md` V0.4 的方法论/范围/引用纪律/边界条款 + 输出 JSON 结构说明）与 `build_prompt(snapshot) -> (system, user)`（user 末尾固定 `NODE_KEY: lead_judgment` / `INPUT_JSON: ...`）。
  - `signals/constants.py`：动作/枚举集合、上限（`RAW_MATERIAL_MAX=20000`、`CONTEXT_MAX=4000`、`NOTE_MAX=2000`、`FEEDBACK_MAX=4000`）、状态标签。
  - `integrations/llm.py`：`FakeLLMClient._build_lead_judgment(payload)` 按输入来源生成合法 `lead_output`（`identify_first` + `light_verify` + `material_review` + 全部 refs 指向 `S1`，intervention 全 `unknown`，保留 limitations）。
- **验收断言**：AC-1、AC-2、AC-11；测试层级：单测（纯函数/服务/LLM 节点）+ 视图测试 + 金路径。
- **文件**：`hrp/signals/{__init__,apps,admin,constants,errors,models,validators,services,prompts}.py`、`hrp/signals/migrations/0001_initial.py`、`hrp/integrations/llm.py`、`django/config/settings/base.py`。

### 模块 B：`signals-ui`（工作台三页 + 导航/首页 + seed/snapshot）— standardCard `ui-web`
- **scene**：顾问在 `/signals/` 看信号库（统计/筛选/列表）→ `/signals/new/` 新建 → `/signals/<pk>/` 查看原文/来源、开始判断、审阅结构化判断与检查结果、采纳/驳回、反馈留痕、采纳后转线索。
- **路由**（`hrp/workbench/urls.py`，`hrp/workbench/signal_views.py`）：
  - `GET /signals/`（列表：统计 4 卡 = 信号总数/待审核/需修订/已采纳；状态+关键词筛选；空态；`data-signal-id`、`data-signal-state`）
  - `GET|POST /signals/new/`（material 必填、judgment_at、client_context、team_context；错误 400 保留输入；成功 PRG `/signals/<pk>/?notice=created`）
  - `GET /signals/<pk>/`（原文、来源列表 S1..Sn、判断历史、最新运行的特征/动作/理由 refs/介入条件/下一步/停止重启/限制、检查错误、审核表单、反馈表单、转线索表单、关联线索）
  - `POST /signals/<pk>/run/`（`long_task_slot`；结果 notice：`run_generated`/`run_revision`/`run_failed`；槽满 429 可读错误）
  - `POST /signals/<pk>/runs/<rid>/review/`（decision=adopted|rejected + note；不可审核 400）
  - `POST /signals/<pk>/runs/<rid>/feedback/`（反馈留痕）
  - `POST /signals/<pk>/runs/<rid>/convert-lead/`（title/description/priority/confirmed_company → 302 `/leads/<pk>/`）
- **权限**：`assert_can_access(user, signal, action="view"/"update")`；越权 403 + `permission_denied` 审计；跨信号 run 404。
- **导航/首页**：`base.html` 侧栏新增「信号」入口；`home.html` 新增「市场信号」统计卡（总信号数/待审核），`HomeView` 增加 `visible_signal_count`/`pending_signal_count`。
- **seed/snapshot**：`seed_demo` 新增 1 条幂等演示信号（合成脱敏：某期货公司总部拟新设 AI 应用团队）；`render_ui_snapshots` 新增 `--with-signals`（页面 `signal_list`、`signal_new`、`signal_detail`；detail 走一遍假模型判断但**不采纳**以便展示待审核态；另生成一个待审核运行）。
- **验收断言**：AC-3、AC-6、AC-7/8/9/10；测试层级：视图测试 + 快照/审计 + 金路径。

### 模块 C：`signal-chain`（线索 → 触达）— standardCard `web-crud`
- **数据模型**：`OutreachTarget` 新增可空 `lead_post = FK("leads.LeadPost", null=True, blank=True, on_delete=SET_NULL, related_name="outreach_targets")`（`hrp/outreach/migrations/0003_outreachtarget_lead_post.py`）。
- **接口契约**：
  - `outreach/services.py::create_target_from_lead(*, lead, user, name, position="", email="", linkedin_url="", github_url="", notes="") -> OutreachTarget`：`name` 必填（复用 `create_target` 校验）；`position` 空 → `lead.title[:200]`；`company` 空 → `lead.confirmed_company`；创建 `OutreachTarget(lead_post=lead)`；并把 `lead.source_signals` 的 `source_items` 写为 `OutreachFact(title=f"{id} · {origin}"[:200], content=text[:2000], credibility="medium")`（无来源项不写，不伪造）；`lead` 被排除（excluded）→ 400；审计 `outreach_target_create`。
  - 视图：`POST /leads/<pk>/outreach/`（`LeadOutreachCreateView`）→ 302 `/outreach/<target pk>/?notice=from_lead`；失败渲染线索详情 400。
  - 模板：`lead_detail.html` 新增「来源信号」区（`lead.source_signals`）与「转为触达目标」表单（`data-lead-outreach-form`）；`outreach_detail.html` 在 `target.lead_post` 存在时显示「来源线索」链接（`data-source-lead`）。
  - `outreach_views._outreach_detail_context` 增加 `source_lead = target.lead_post`。
- **验收断言**：AC-4、AC-6。

### 模块 D：`verify-signal-chain`（金路径 / 破坏验证 / UI 审计 / 视觉评审）— 不适用 standardCard（验证工件）
- `scripts/verify_signal_chain_flow.sh`：隔离临时 SQLite + `seed_demo --force` + `mock_llm_gateway.py`（新增 `lead_judgment` 节点）+ `runserver` + `curl` CSRF 真实 HTTP 全链路（含空材料/未采纳/越权/坏输出/失败与 server.log 无 500）。
- `scripts/mock_llm_gateway.py`：新增 `lead_judgment` 节点（可切换返回合法/非法输出供负例）。
- `scripts/ui_mobile_audit.mjs` + `scripts/verify_signal_mobile_audit.sh`：playwright 390/844 + 200% 根字号横向溢出/裁切检查 + 截图 + report.json（外部 `mobile-audit.mjs` 当前不可用，等价替代并如实标注；AC-9）。
- `docs/signals/使用与验收.md`、`docs/README.md`、`docs/decisions.md`、`docs/reviews/2027-01-02-market-lead-signal-chain-*`。

## 3. 组件与数据流

```text
/signals/new/ ─ create_signal ─► MarketSignal(source_items 自动 S1..Sn)
/signals/<pk>/ ─ run_assessment（long_task_slot）
   ├─ build_prompt(input_snapshot) → get_llm_client().chat_json(NODE_KEY=lead_judgment)
   ├─ validate_output(sources, raw) → checks
   ├─ SignalAssessmentRun(version++, status=generated_pending_review | needs_revision | failed) + audit
   └─ review_run(adopted|rejected) / add_feedback（留痕，不改规则、不触发模型）
review=adopted ─ convert_to_lead ─► LeadPost + MarketSignal.lead_post + audit
/leads/<pk>/ ─ create_target_from_lead ─► OutreachTarget(lead_post=lead) + OutreachFact(来自 source_signals.source_items)
/outreach/<pk>/ ─ generate_sequence（既有 4 轮触达）→ 依据徽标引用信号来源事实
```

## 4. 场景（WHEN/THEN）

- **WHEN** 顾问第一次打开 `/signals/`（空库）**THEN** 显示空态说明与「新建市场信号」按钮，无报错。
- **WHEN** 提交空材料 **THEN** 400 可读中文错误、保留输入、不新建信号。
- **WHEN** 开始判断且模型返回合法输出 **THEN** 运行 v1 `generated_pending_review`，页面显示决定路径/动作/理由（带 S1 引用）/介入条件/下一步/停止重启/限制，出现「采纳/驳回」按钮；`LeadPost`/`OutreachTarget` 数量不变。
- **WHEN** 模型返回缺字段/非法枚举/未知引用/显式矛盾 **THEN** 运行 `needs_revision`，页面列出 check 错误，不出现采纳按钮。
- **WHEN** 模型调用失败（网关不可用/超时/非 JSON）**THEN** 运行 `failed`（error 可读、output 为空），不出现采纳按钮，无 500。
- **WHEN** 对 `needs_revision`/`failed`/已审核运行 POST 采纳 **THEN** 400 可读错误、状态不变。
- **WHEN** 采纳后点「转为线索」**THEN** 新建 `LeadPost`、信号回链、再点幂等返回同一条；未采纳时 400。
- **WHEN** 在线索详情提交「转为触达目标」**THEN** 新建 `OutreachTarget`（`lead_post` 关联、公司/职位缺省带入）、把来源信号 `source_items` 写成事实，跳转触达详情并提示；触达详情可见「来源线索」；生成 4 轮序列时依据徽标引用这些事实。
- **WHEN** 跨范围账号访问/操作 **THEN** 403 + `permission_denied` 审计，无写入。
- **首次使用/冷启动**：`seed_demo` 后 `/signals/` 有 1 条演示信号；若无 `seed_demo`，空态可用。
- **上线才暴露清单**：真实 LLM 网关返回语义错误但结构合法（本阶段只做结构/引用/显式矛盾校验，不宣称语义正确）；长材料超上限被 400；并发判断槽满 429；`HRP_ALLOW_FAKE` 或 `HRP_LLM_BASE_URL` 配置错误 → fail-closed 失败运行；数据范围跨团队可见性；旧数据迁移（新增可空列，无默认值回填）。

## 5. UI-SPEC（UI-2 surface，沿用 `django/DESIGN.md` 方向 A 案卷台，不重开方向卡）

- 方向：沿用 `django/DESIGN.md` 既有 tokens（warm-tactile；无裸色/裸 px 字号/固定像素宽度/`transition: all`）；组件复用 `panel`、`stat`、`cards`、`field`、`btn`、`badge`、`table-wrap`、`placeholder-note`、`chain-list`、`meta-list`。
- 视口矩阵：design-audit 6 视口（360/390/768/1024/1440/1920）+ 移动审计 390/844（含 200% 根字号）；**1280 必测**（桌面密集区，信号详情多面板）。
- 布局预算：面板 ≤ `--content-max`；正文 ≤ `--measure-prose`；390 无根文档横向滚动；触控目标 ≥44px；长文本（原始材料/来源）`overflow-wrap:anywhere` 可换行。
- 质感与动效契约：不新增编排时刻；复用 `content-crossfade`（仅 HTMX 局部换内容时）；reduced-motion 下 duration 归零。
- 区域 × 状态：
  - `signal_list`：统计 4 卡（有值/0）；筛选面板；列表（空态 / 有数据 / 状态徽标：未判断·待审核·需修订·判断失败·已采纳·已驳回）；提示横幅。
  - `signal_new`：表单默认 / 错误横幅（空材料、超长）+ 保留已填内容；字段说明。
  - `signal_detail`：未判断（开始判断按钮）/ 运行中（正常提示）/ 待审核（结构化判断 + 采纳/驳回 + 反馈 + 未采纳时转线索不可用）/ 需修订（错误列表，无采纳）/ 失败（可读错误，无采纳）/ 已采纳（转线索表单 + 关联线索）/ 已驳回 / 多次运行历史。
- 首屏（1440）：`signal_list` 第一屏统计卡 + 筛选 + 列表前几行；`signal_new` 第一屏表单；`signal_detail` 第一屏标题/状态/摘要/动作 + 开始判断按钮。
- 核心场景质量基线：三页在 1440/1280/390 截图可读、状态徽标与操作按钮可见、错误/提示横幅可见、无横向滚动、200% 根字号不溢出。

## 6. 验收计划（qualityPlan 覆盖）

| criterion | oracleType | 独立性 | 负例对照 ≥1 | 判定 |
|---|---|---|---|---|
| OC-1 | independent_walkthrough | independent | 未采纳转线索 400 / 越权 403 / 失败无采纳 / 未建触达显示表单 | 用户 §5 全流程 + ask_user 确认；fresh 走查通过 |
| AC-1 | example | self | 空材料拒绝 / identify_first+active_bd 报矛盾 / 未知 refs / 额外字段 | `tests/test_signals_validators.py` exit 0 |
| AC-2 | example | self | needs_revision 不能采纳 / 重复审核 400 / 未采纳转线索 400 / 反馈不改状态 / LLM 异常 failed | `tests/test_signals_services.py` + `test_signals_llm.py` exit 0 |
| AC-3 | example | self | 跨范围 403+审计 / 槽满 429 / 未登录 302 / 404 | `tests/test_signals_views.py` exit 0 |
| AC-4 | example | self | name 空 400 / 无来源项不写事实 / 跨范围 403 / 既有测试不回归 | `test_outreach_from_lead.py` + 既有 leads/outreach 测试 exit 0 |
| AC-5 | example | self | 任一命令非 0 | 全量门 exit 0 |
| AC-6 | example | self | 空材料 400 / 未采纳转线索 400 / 越权 403 / 坏输出 needs_revision / server.log 无 500 | `scripts/verify_signal_chain_flow.sh` exit 0 |
| AC-7..AC-9 | ui_source_audit / ui_design_audit / ui_mobile_audit | self | 有 high 即非 0 / 缺快照失败 / 200% 溢出失败 | 三把审计 exit 0 + 报告落盘 |
| AC-10 | ui_visual_review | user | 报告缺项 review 非 0 / 未确认不得 pass | review exit 0 + 用户确认 |
| AC-11 | mutation | self | 3 处守卫破坏分别变红 | 破坏期 exit 1；恢复后全绿 |
| AC-12 | example | self | 文档缺失/索引未更新非 0 | 文件校验 exit 0 |

## 7. 13 项一致性自检

| # | 检查项 | 结论 | 说明 |
|---|---|---|---|
| 1 | 需求与场景一致（OC 覆盖真实任务） | 过 | OC-1 覆盖新建→判断→采纳→转线索→触达→4 轮序列 |
| 2 | 边界清晰（负责/不负责） | 过 | 自动监测/联系/改状态为明确非目标 |
| 3 | 结果契约 active 且 stage_target 正确 | 过 | 契约 #82，deliverable，validateContract 通过 |
| 4 | 每条 criterion 有 qualityPlan 项 | 过 | 13 条全覆盖（OC-1 + AC-1..12） |
| 5 | 负例对照 ≥1 且可失败 | 过 | 每条均有可执行负例（破坏验证/400/403/429/非 0） |
| 6 | 独立性标注正确 | 过 | OC-1 independent_walkthrough/independent（交付由 user）；AC-10 user；其余 self |
| 7 | UI-2 surface 义务落地 | 过 | uiScope=surface；源/设计/移动/视觉评审 4 类 oracle + 用户确认；沿用 DESIGN.md 方向 |
| 8 | 数据模型不污染既有实体 | 过 | 独立 signals 域；仅 OutreachTarget 新增可空 FK |
| 9 | 权限与审计接入 | 过 | ScopedQuerySet + assert_can_access + log_event（含 permission_denied） |
| 10 | 选型有标准卡且 requiredVerification 落地 | 过 | signals-domain/web-crud、signals-ui/ui-web、signal-chain/web-crud；verify 不适用 |
| 11 | 每模块有测试层级与验收命令 | 过 | 纯函数/服务/视图/链路/金路径/UI 审计/视觉 review |
| 12 | 不可逆/安全边界已识别 | 过 | 不真实发送、不自动联系、不写密钥、不改旧库/旧栈；不删除数据 |
| 13 | 风险与待确认项已登记 | 过 | 真实模型语义质量未验证、G1 未通过、外部 mobile-audit 缺失用等价脚本并如实标注、`HRP_LLM_BASE_URL` 生产 fail-closed |
