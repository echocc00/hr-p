---
status: current
date: 2026-12-26
stage_target: deliverable
contract_id: 62
project_id: 103
design: docs/plans/2026-12-26-firstcall-chain-design.md
---

# 首轮深度沟通转化 5 节点链路 Implementation Plan

> **For agentic workers:** 使用 superpowers:executing-plans 逐任务执行；每个任务按 TDD（先写失败测试 → 实现 → 跑绿）推进。

**Goal:** 在 Django 工作台案件详情主流程落地「简历分析 → 网搜 → 动力/阻力分析 → 沟通要点 → 结构化话术」5 节点功能链路（显式输入→结构化输出→落库→串联→过期传播→最终结果区），原 6 步面试流程保留次级入口。

**Architecture:** 新 `hrp/firstcall` 领域层（`constants` 模板 v1 常量、`prompts` 提示词、`alignment` 强制对齐、`services` 节点生成/串联/过期/材料/判定回填）+ `hrp/integrations/llm.py`（Fake 本地假模型 / OpenAI 兼容适配器，stdlib urllib）+ `workbench` 模板/视图（`/cases/<pk>/` 主流程、`/cases/<pk>/first-call/` 聚焦页、`/cases/<pk>/interview/` 6 步次级入口）。

**Tech Stack:** Python 3.14、Django 5.2.20、SQLite(local/test)/PostgreSQL(prod)、模板+HTMX+Alpine、既有 `enterprise-dense` tokens；不新增第三方依赖。

**Spec:** `docs/plans/2026-12-26-firstcall-chain-design.md`；复用调研 `docs/research/2026-12-26-firstcall-chain-reuse.md`；契约 #62。

## Global Constraints

- 只在 `django/` 与 `scripts/`、`docs/` 改动；不改旧 `backend/`、`frontend/`，不 import 旧代码。
- 不新增第三方依赖；LLM HTTP 用 `urllib.request`。
- 不打印/落盘简历/原话/模型输出正文到日志或审计（PII 合规）。
- 所有写操作前置：登录 + 案件 `assert_can_access`（403 + `permission_denied` 审计）；不信任模型返回的来源字段/判定字段。
- 模板常量（M1–M10、R1–R10、C1–C4、枚举、来源类型）逐字对齐 `docs/双三角/模板-首轮深度沟通要点-v1.md`，由 `tests/test_firstcall_chain_align.py` 直接读文档比对守护。
- UI 只用 `tokens.css` 变量与既有组件类；不写裸色/裸 px 字号/固定像素宽度/`transition: all`；label 必须 `for` 关联；390 视口无横向滚动。
- 每个任务完成后跑：`cd django && uv run pytest -q && uv run ruff check --no-fix . && uv run ruff format --check .`。

## Review Focus

1. 模型输出被污染时（未知 source_id、回写 verdict=命中、改名 name）必须由服务端覆盖/丢弃/重置，而不是原样落库。
2. 上游重新生成后，传递闭包内的下游（含跳级）都必须标 stale；对 stale 下游直接再生成必须 400 且不落行。
3. 同一案件并发/重复提交生成时版本号必须严格递增且不出现重复版本（唯一约束 + 冲突提示）。
4. 跨案件/跨数据范围的材料删除与判定回填必须 404/403，且不得修改其他案件的数据。
5. 真实 LLM 网关返回 500、超时、非 JSON、缺字段时必须 502 可读中文错误，且不留下半成品节点行。

---

### Task 1: 领域模型 + 模板 v1 常量 + 对齐 + LLM 假模型

**Files:**
- Modify: `django/hrp/firstcall/models.py`
- Create: `django/hrp/firstcall/migrations/0002_firstcallnode_material_credibility.py`（由 makemigrations 生成）
- Create: `django/hrp/firstcall/constants.py`
- Create: `django/hrp/firstcall/prompts.py`
- Create: `django/hrp/firstcall/alignment.py`
- Create: `django/hrp/integrations/llm.py`
- Modify: `django/hrp/firstcall/admin.py`
- Test: `django/tests/test_firstcall_chain.py`、`django/tests/test_firstcall_chain_align.py`、`django/tests/test_firstcall_chain_llm.py`
- Modify: `django/tests/test_domain_models.py`、`django/tests/test_admin.py`（如现有断言受枚举/注册影响）

**Interfaces:**
- `FirstCallNode(case, node, version=1, input_payload, output_payload, upstream_refs, is_stale=False, stale_reason="", created_by, created_at)`，`node` ∈ `NodeKey`（`resume_analysis/web_research/analysis/talking_points/script`），唯一约束 `(case, node, version)`，ordering `["-id"]`。
- `FirstCallMaterial.SourceType` 改为 `web_person/web_company/market/internal/other`；新增 `credibility`（高分 高/中/低，default 中）。
- `constants.py`：`MOTIVATION_POINTS`、`RESISTANCE_POINTS`、`CLOSING_CHECKS`、`POINT_KEYS`、`VERDICTS`、`DEFAULT_VERDICT="待确认"`、`STRENGTHS`、`BASIS_PENDING_TEXT/BASIS_VERIFIED_TEXT`、`SOURCE_TYPES/SOURCE_TYPE_LABELS/CREDIBILITIES`、`CAREER_PROBLEM_TYPES`、`CALL_GOALS`、`NO_RESUME_TEXT/NO_MATERIALS_TEXT/NO_JD_TEXT`、`MATERIAL_CONTENT_MAX_CHARS=8000`、`MATERIAL_TITLE_MAX_CHARS=128`、`RESUME_PROMPT_MAX_CHARS=6000`、`JD_PROMPT_MAX_CHARS=4000`。
- `integrations.llm`：`LLMError`、`ModelOutputError(LLMError)`、`FakeLLMClient.chat_json(system,user)->dict`、`OpenAICompatibleClient.chat_json(system,user)->dict`、`get_llm_client()`。
- 对齐函数：`align_resume_analysis(out)`、`align_web_research(out, materials)`、`align_analysis(out, valid_fact_ids)`、`align_talking_points(out, valid_fact_ids)`、`align_script(out, valid_point_keys)`；不合规抛 `ModelOutputError`。

- [ ] **Step 1**：写 `test_domain_models.py` 增量断言（FirstCallNode 字段/唯一约束、FirstCallMaterial 五类来源与 credibility 默认中）→ 跑红。
- [ ] **Step 2**：扩展 models.py、makemigrations、migrate → 跑绿。
- [ ] **Step 3**：写 `test_firstcall_chain_align.py`（模板逐字比对文档；resume facts 重编号 R*；web source_id 白名单/来源覆盖 W*；analysis 缺/多/重复/未知 key 抛错、verdict 重置、basis 清洗；talking_points 10+10+C1–C4；script 核心字段缺失抛错/未知 key 丢弃）→ 跑红。
- [ ] **Step 4**：实现 constants/prompts/alignment → 跑绿。
- [ ] **Step 5**：写 `test_firstcall_chain_llm.py`（FakeLLM 对 5 节点各返回合法结构；OpenAI 适配器用 monkeypatch urlopen 验证请求体/解析/剥围栏/HTTP 500/超时/非 JSON→LLMError；env 未设→Fake）→ 跑红 → 实现 `hrp/integrations/llm.py` → 跑绿。
- [ ] **Step 6**：`pytest` + `ruff` + `manage.py check` + `makemigrations --check` 全绿。

### Task 2: 节点服务（生成/串联/过期/材料/判定回填/chain_state）

**Files:**
- Create: `django/hrp/firstcall/services.py`
- Test: `django/tests/test_firstcall_chain.py`

**Interfaces:**
- `NODE_ORDER`、`UPSTREAM`、`NODE_LABELS`、`class NodeError(Exception)`（`status`, `message`）。
- `chain_state(case) -> dict`（见设计 §2 模块卡）。
- `generate_node(*, case, node, user, resume_text=None, jd_text=None) -> FirstCallNode`。
- `add_material(*, case, user, source_type, title, content, url="", credibility="中") -> FirstCallMaterial`。
- `delete_material(*, case, material_id) -> None`（跨案件 404）。
- `update_talking_points(*, case, updates: dict) -> FirstCallNode`（非法 key/枚举 400；原地更新当前版本 payload）。
- 串联与过期：生成前校验上游最新行存在且非 stale；写库后下游传递闭包最新行 `is_stale=True`, `stale_reason`；prompts `NODE_KEY:`/`INPUT_JSON:` 标记。

- [ ] **Step 1**：写 `test_firstcall_chain.py`（S1–S13 领域场景：缺料 400 无行不调 LLM；跳步/过期 400；5 节点顺序生成串联与 upstream_refs；版本递增；上游重生成→下游 stale；材料 CRUD 与归属 404；判定回填合法/非法/幂等/不改版本）→ 跑红。
- [ ] **Step 2**：实现 `services.py` 与 `prompts.py` 完整 5 节点提示词 → 跑绿。
- [ ] **Step 3**：全量 `pytest` + `ruff` 绿。

### Task 3: 工作台主流程 UI（5 节点链路 + 最终结果 + 6 步次级入口）

**Files:**
- Modify: `django/hrp/workbench/urls.py`、`django/hrp/workbench/views.py`
- Modify: `django/hrp/workbench/templates/workbench/{case_detail,first_call}.html`
- Create: `django/hrp/workbench/templates/workbench/_firstcall_chain.html`、`_firstcall_node.html`、`_firstcall_final_result.html`、`interview.html`
- Modify: `django/hrp/static/workbench/css/workbench.css`（仅追加链路/节点/最终结果样式，全 token）
- Modify: `django/hrp/workbench/management/commands/seed_demo.py`（案件 1 幂等注入合成简历文本）
- Modify: `django/DESIGN.md`
- Test: `django/tests/test_firstcall_chain_views.py`（新建）、`django/tests/test_workbench_skeleton.py`（更新：6 步移到 `/interview/`）

**Interfaces:**
- 路由（`workbench` app）：`case_detail` `/cases/<pk>/`（主流程 5 节点）、`first_call` `/cases/<pk>/first-call/`（同链路聚焦）、`interview` `/cases/<pk>/interview/`（6 步 rail）、`firstcall_generate` `POST /cases/<pk>/first-call/nodes/<node>/generate/`、`firstcall_material_add` `POST .../materials/add/`、`firstcall_material_delete` `POST .../materials/<material_id>/delete/`、`firstcall_talking_point_judgments` `POST .../talking-points/judgments/`；`step` HTMX 路由保留。
- 模板契约：`data-node`、`data-node-status`、`data-node-input`、`data-node-output`、`data-upstream`、`data-final-result`；POST+CSRF+PRG（成功 302 到 `/cases/<pk>/#node-<key>`，失败按 `NodeError.status` 重渲染带错误横幅）。

- [ ] **Step 1**：写 `test_firstcall_chain_views.py`（未登录 302；跨范围 403 无写入；缺料 400 渲染；5 节点生成 PRG + 重读含输入/输出/最终结果；判定回填；删材料 404/成功；`/interview/` 6 步 rail + HTMX 片段仍工作）与更新 `test_workbench_skeleton.py` → 跑红。
- [ ] **Step 2**：实现视图/URL/模板/CSS/seed/DESIGN.md → 跑绿。
- [ ] **Step 3**：全量 `pytest` + `ruff` 绿；重启 8000 dev server 并 curl 烟测 `/cases/1/` 200 且含 `data-node` ×5。

### Task 4: 验收工具（金路径脚本 + mock 网关扩展 + UI 审计包装 + 骨架脚本对齐）

**Files:**
- Create: `scripts/verify_firstcall_chain_flow.sh`
- Modify: `scripts/mock_llm_gateway.py`（优先响应 `NODE_KEY:` + `INPUT_JSON:` 的 5 节点 chain 场景）
- Modify: `scripts/verify_django_ui_audit.sh`（env `UI_AUDIT_PREFIX`/`UI_AUDIT_PAGES`/`UI_SNAPSHOT_WITH_CHAIN`）
- Modify: `scripts/verify_django_skeleton_flow.sh`
- Modify: `django/hrp/workbench/management/commands/render_ui_snapshots.py`（`first_call` 页 + `--with-chain`）
- Test: `django/tests/test_render_ui_snapshots.py`

**Interfaces:**
- `verify_firstcall_chain_flow.sh`：隔离临时目录 + 临时 SQLite + mock 网关 + 随机端口 runserver + curl 登录（CSRF）；断言见设计 §2 verify 模块卡（缺料/跳步负例、5 节点生成、判定回填、最终结果一致、节点1重生成→下游 stale、跨范围 403 无写入）；全 PASS 才 exit 0，trap 清理。
- `mock_llm_gateway.py`：收到 `NODE_KEY: <node>` 返回该节点合法 JSON（talking_points 中 M1 预填 verdict=命中 以验证服务端重置/或允许？→ 返回初始待确认结构，source_id 用 S1；web_research 返回一条 source_id=S1 与一条非法 source_id=S99 以验证丢弃）。

- [ ] **Step 1**：写脚本/扩展网关/改 audit 脚本与 `render_ui_snapshots`。
- [ ] **Step 2**：跑 `bash scripts/verify_django_skeleton_flow.sh`、`bash scripts/verify_firstcall_chain_flow.sh` 全 PASS。
- [ ] **Step 3**：破坏验证（临时破坏串联断言/上游过期断言各一次确认变红后还原）。
- [ ] **Step 4**：全量 AC-6 命令全绿。

### Task 5: UI 三把审计 + 视觉评审 + 用户验收

**Files:**
- Create: `docs/reviews/2026-12-26-firstcall-chain-ui-source.md`、`docs/reviews/2026-12-26-firstcall-chain-mobile.md`、`docs/reviews/2026-12-26-firstcall-chain-ui/*`（截图）、`docs/reviews/2026-12-26-firstcall-chain-ui-review.md`、`docs/reviews/2026-12-26-firstcall-chain-ui-rubric.json`、`docs/firstcall-chain/使用与验收.md`

- [ ] **Step 1**：`UI_AUDIT_PREFIX=2026-12-26-firstcall-chain UI_AUDIT_PAGES="login home case_list case_detail first_call" UI_SNAPSHOT_WITH_CHAIN=1 bash scripts/verify_django_ui_audit.sh all`，修复 Blocker/High 至清零或记录 waiver 证据。
- [ ] **Step 2**：用户浏览器实操 + 6 视口截图视觉评审，落评审报告与回执。
- [ ] **Step 3**：写 `docs/firstcall-chain/使用与验收.md`。

### Task 6: 独立走查 + 证据 + 阶段门 + 收尾

- [ ] **Step 1**：fresh verifier（docs_only）隔离环境独立走查 OC-1，回传步骤/耗时/摩擦/输出。
- [ ] **Step 2**：`record_evidence`（criteriaResults AC-1..AC-10 + OC-1，unverifiedItems 如实）→ `complete_task` → `submit_stage_gate(103,"deliverable")`；未过门不宣称可交付。
- [ ] **Step 3**：vc-ymode `npm run release:check -- --project 103`、`record_review`、教训沉淀、清理临时文件、更新 docs/decisions.md（如需）。
