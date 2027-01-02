---
status: current
date: 2027-01-02
stage_target: deliverable
contract_id: 82
project_id: 103
phase: 2027-01-02-market-lead-signal-chain
design: docs/plans/2027-01-02-market-lead-signal-chain-design.md
---

# 实施计划：市场信号判断 → 线索 → 触达 全链路（2027-01-02）

> 设计：`docs/plans/2027-01-02-market-lead-signal-chain-design.md`；契约 `contracts #82`（deliverable）；复用：`docs/research/2027-01-02-market-lead-signal-chain-reuse.md`。
> 执行方式：main（inline）；TDD 硬门；ponytail 最小 diff；只在四停停。
> 基线：`cd django && uv run pytest -q` = 615 passed（2027-01-02 实跑）。

## 平台约束 / 环境

- Python 3.14 + Django 5.2.20；无前端构建链，模板 + 既有 CSS（不新增依赖）。
- 测试：`cd django && uv run pytest -q`；`uv run ruff check --no-fix .`；`uv run ruff format --check .`；`DJANGO_SETTINGS_MODULE=config.settings.test uv run python manage.py check`；`makemigrations --check --dry-run`。
- 本地/测试默认 FakeLLM；`HRP_LLM_BASE_URL` 切换真实网关；production 未配置即 fail-closed。
- 隔离金路径：临时 SQLite（`DATABASE_URL=sqlite:///...`）+ `HRP_DISABLE_LOCAL_ENV=1` + 本地 mock 网关 + runserver + curl CSRF；不碰 `django/db.sqlite3`。
- 外网不可依赖；不新装 npm/pip 依赖。

## Task 1（walking skeleton）：`signals` 领域最小闭环（AC-1、AC-2）

**Files**
- Create: `django/hrp/signals/__init__.py`、`apps.py`、`errors.py`、`constants.py`、`validators.py`、`prompts.py`、`models.py`、`services.py`、`admin.py`、`migrations/0001_initial.py`
- Modify: `django/config/settings/base.py`（LOCAL_APPS + `"hrp.signals"`）、`django/hrp/integrations/llm.py`（`_build_lead_judgment`）
- Test: `django/tests/test_signals_validators.py`、`django/tests/test_signals_services.py`、`django/tests/test_signals_llm.py`

**Interfaces**
- `normalize_input(...) -> dict`；`validate_output(sources, output) -> list[str]`
- `create_signal(*, user, material, judgment_at="", client_context="", team_context="", sources=None, team=None) -> MarketSignal`
- `run_assessment(*, signal, user, llm=None) -> SignalAssessmentRun`
- `review_run(*, run, user, decision, note="") -> SignalAssessmentRun`
- `add_feedback(*, run, user, text) -> SignalAssessmentFeedback`
- `convert_to_lead(*, run, user, title="", description="", priority="medium", confirmed_company="") -> LeadPost`
- `signal_stats(user) -> dict`、`signals_queryset(user, *, status="", q="") -> list[MarketSignal]`

**五步**
- [ ] 1. 写失败测试：validators（输入/结构/引用/7 类矛盾/合法样例）、services（状态机/版本/审核/反馈/转线索/幂等/审计/LLM 异常）、FakeLLM 节点分发。
- [ ] 2. 运行确认红：`cd django && uv run pytest -q tests/test_signals_validators.py tests/test_signals_services.py tests/test_signals_llm.py`（ImportError/失败）。
- [ ] 3. 最小实现：validators → models → prompts → services → FakeLLM 节点 → migration → admin → settings。
- [ ] 4. 运行绿：同上命令 + `uv run python manage.py makemigrations signals` + `makemigrations --check --dry-run`。
- [ ] 5. ruff / format；写审计断言；确认未采纳不改任何既有实体。

## Task 2：工作台信号三页（AC-3、AC-12 部分）

**Files**
- Create: `django/hrp/workbench/signal_views.py`、`templates/workbench/signal_list.html`、`signal_new.html`、`signal_detail.html`
- Modify: `hrp/workbench/urls.py`、`views.py`（HomeView 统计）、`templates/workbench/base.html`（导航「信号」）、`home.html`（「市场信号」卡）、`hrp/workbench/management/commands/seed_demo.py`（演示信号）、`render_ui_snapshots.py`（`--with-signals`）
- Test: `django/tests/test_signals_views.py`

**Interfaces**
- 路由：`signal_list`、`signal_new`、`signal_detail`、`signal_run`、`signal_review`、`signal_feedback`、`signal_convert_lead`
- 钩子：`data-signal-id`、`data-signal-state`、`data-signal-notice`、`data-signal-error`、`data-run-status`、`data-run-version`、`data-run-adopt`、`data-run-reject`、`data-run-feedback`、`data-convert-lead-form`、`data-lead-link`

**五步**
- [ ] 1. 写失败测试：列表/新建/详情/判断（FakeLLM 注入）/采纳/驳回（400 门）/反馈/转线索/权限 403+审计/404/槽满 429。
- [ ] 2. 运行确认红。
- [ ] 3. 实现视图/模板/路由/导航/首页/seed/snapshot。
- [ ] 4. 运行绿：`uv run pytest -q tests/test_signals_views.py tests/test_workbench_skeleton.py`。
- [ ] 5. ruff/format；模板沿用既有 tokens/组件类；无新增裸色/裸 px。

## Task 3：线索 → 触达链路（AC-4）

**Files**
- Modify: `django/hrp/outreach/models.py`（`lead_post` FK）、`hrp/outreach/services.py`（`create_target_from_lead`）、`hrp/workbench/outreach_views.py`（来源线索 context + notice）、`hrp/workbench/views.py`（LeadDetailView context + 转触达视图/路由）、`templates/workbench/lead_detail.html`、`outreach_detail.html`
- Create: `django/hrp/outreach/migrations/0003_outreachtarget_lead_post.py`
- Test: `django/tests/test_outreach_from_lead.py`

**Interfaces**
- `create_target_from_lead(*, lead, user, name, position="", email="", linkedin_url="", github_url="", notes="") -> OutreachTarget`
- `POST /leads/<pk>/outreach/`（`lead_outreach_create`）；notice `from_lead`
- 钩子：`data-source-lead`、`data-lead-outreach-form`、`data-source-signal`

**五步**
- [ ] 1. 写失败测试：name 空 400 / 默认值（company/position）/ 来源信号 source_items → OutreachFact / 无来源不写 / excluded 400 / 越权 403 / 既有 outreach 与 leads 测试不回归。
- [ ] 2. 运行确认红。
- [ ] 3. 实现 model + migration + service + views + templates。
- [ ] 4. 运行绿：`uv run pytest -q tests/test_outreach_from_lead.py tests/test_outreach_services.py tests/test_outreach_views.py tests/test_leads_views.py`。
- [ ] 5. ruff/format。

## Task 4：金路径 + 破坏验证 + 全量门（AC-5、AC-6、AC-11）

**Files**
- Create: `scripts/verify_signal_chain_flow.sh`
- Modify: `scripts/mock_llm_gateway.py`（`lead_judgment` 节点 + 负例开关）
- 证据：破坏期/恢复期 fresh 输出

**五步**
- [ ] 1. mock 网关 `lead_judgment` 节点：合法结构（refs 指向 S1）；`HRP_MOCK_LEAD_JUDGMENT_MODE=invalid` 返回非法输出供负例。
- [ ] 2. 写 `verify_signal_chain_flow.sh`（隔离临时 SQLite + seed_demo --force + mock 网关 + runserver + curl CSRF；覆盖未登录/空材料/新建/判断/采纳/转线索/建触达/生成 4 轮/未采纳 400/越权 403/坏输出 needs_revision/失败/无 500）。
- [ ] 3. 运行脚本直至 exit 0；记录 CHECKS PASSED。
- [ ] 4. 破坏验证 3 处（identify_first 矛盾检查 / review 状态门 / convert 已采纳前置）分别变红后恢复；复跑相关测试全绿。
- [ ] 5. 全量门：check + makemigrations --check + pytest + ruff + format。

## Task 5：UI 三把审计 + 视觉评审 + 文档 + 验收（AC-7..AC-12、OC-1）

**Files**
- Create: `scripts/ui_mobile_audit.mjs`、`scripts/verify_signal_mobile_audit.sh`、`docs/signals/使用与验收.md`、UI 报告与截图（`docs/reviews/2027-01-02-market-lead-signal-chain-*`）
- Modify: `docs/README.md`、`docs/decisions.md`

**五步**
- [ ] 1. `verify_django_ui_audit.sh source` → 0 high；`design`（三页 6 视口）→ 0 high/critical/blocker。
- [ ] 2. `verify_signal_mobile_audit.sh`（390/844 + 200% 根字号）→ 0 high/medium；截图与 report 落盘。
- [ ] 3. 主会话逐张看截图写 `*-ui-review.md` + `*-ui-rubric.json`；`verify_django_ui_audit.sh review` exit 0。
- [ ] 4. 写 `docs/signals/使用与验收.md`（§5 走查步骤）+ 更新 README/decisions；跑 AC-12 文件校验。
- [ ] 5. 用户验收（ask_user）：确认视觉评审 + OC-1；fresh-agent 独立走查（docs_only）；`record_evidence` + `submit_stage_gate(deliverable)` + `release:check` + `record_review`。

## 自审 5 项

1. 每个 AC 都能在计划里找到对应任务与验收命令 → 是（AC-1/2→T1；AC-3→T2；AC-4→T3；AC-5/6/11→T4；AC-7..10/12→T5）。
2. 没有跳过 TDD（先测试失败再实现）→ 计划要求每任务第 2 步确认红。
3. 跨模块影响面已列（settings、llm.py、outreach.models、workbench urls/views、templates、seed_demo、render_ui_snapshots、mock 网关）→ 是。
4. 计划外副作用已界定（只新增可空 FK；不改既有 leads/outreach 行为）→ 是。
5. 环境约束已写（无外网/无新依赖/临时 SQLite/生产 fail-closed）→ 是。
