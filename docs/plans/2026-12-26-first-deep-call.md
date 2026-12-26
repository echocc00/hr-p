# 首轮深度沟通转化（firstcall）实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 `hr-p` 的 `module_coach` 下新增「首轮深度沟通（first-call）」：顾问录入网搜/内线材料 → 一次生成可追溯的《首轮深度沟通要点》（10 动力 + 10 阻力 + 切入点 + 必确认四项 + 话术）→ 通话中回填判定并保存/确认；案件详情页新增「首轮沟通」一级视图。

**Architecture:** 新增同级模块 `backend/app/plugin/module_coach/firstcall/`（constants / schema / prompt / model / crud / service / controller），复用 `case/scope.py`、`case/event_service.py`、`diagnosis/scope.py`、`CaseDownstreamCRUD`、`LLMClient`、`resume` 模型；两张新表 `coach_first_call_material` / `coach_first_call_brief`；事件 `firstcall.generated` / `firstcall.confirmed`；前端新增 `firstcall.ts` + `FirstCallPanel.vue` 并在 `case/detail.vue` 加页签；本地验收用假 LLM 网关首轮场景 + 隔离脚本 `scripts/verify_firstcall_flow.sh`（SQLite + fakeredis 启动器，仅本地）。

**Tech Stack:** Python 3.12 + FastAPI + SQLAlchemy 2.0 + Alembic + Pydantic v2；Vue 3.5 + Element Plus + Vitest + @vue/test-utils；不新增任何依赖。

**Spec:** `docs/plans/2026-12-26-first-deep-call-design.md`（结果契约 contracts #58，project 103，stage_target=pilot_kit）

## Global Constraints

- 不新增依赖；不改既有 `callprep` / `diagnosis` / `verdict` / `rubric` 口径与测试。
- 不新增权限串：复用 `module_coach:case:{query,detail,create,update}`。
- 模板 v1 的 20 点 key/名称与 4 个收尾确认项逐字进提示词、且服务端强制对齐（缺/多/重复/未知 → 502，不落库）。
- 防编造：`facts[].source_id` 不在输入来源白名单 → 丢弃该 fact；`basis_fact_ids` 清洗为仅含现存 fact id，空 → `basis_status="待核实"`；fact 的 `source_type/source_ref/credibility` 由服务端按来源表覆盖；生成后所有点 `verdict="待确认"`、`strength=""`、`evidence=""`。
- 缺料固定文案：`暂无简历` / `暂无网搜材料` / `暂无岗位JD`；无已解析简历且无任何材料时生成 4xx，不调 LLM。
- 消息不拼模型原始输出（防 PII 外泄）；事件载荷只含 `brief_id,version`。
- 测试纪律：不登录、不起 HTTP（SQLite 真实登录会触发 `sys_operation_log` 写锁约 30s）；服务层测试用 conftest 已初始化的 SQLite + 手构 `AuthSchema`（同 `test_coach_case_scope.py`）。
- 验证命令不接管道（取退出码）。

## Review Focus

1. **生成前输入边界的 4xx 可读性**：只有 JD、只有档案、简历 `status!=1` 都按「无已解析简历且无材料」拒绝，不落行、不调 LLM。
2. **模型输出的不可信键名/来源**：未知 `source_id` 的 fact 被丢弃后，原引用它的要点必须变「待核实」而不是继续标有依据；重复 fact id 只保留第一条。
3. **版本与判定隔离**：同案件第二次生成是新版本快照（v2），v1 的判定与内容保持不变；PATCH 只改目标版本。
4. **可见性越权**：非超管且 data_scope=1 的顾问 B 对顾问 A 的案件列表/生成/详情/PATCH/删除一律 4xx 且不写行。
5. **登录与页面冷启动**：新案件无材料 → 面板空态 + 表单可填；无 brief 时展示空态引导而非空白。

---

## File Structure

- Create: `backend/app/plugin/module_coach/firstcall/__init__.py`
- Create: `backend/app/plugin/module_coach/firstcall/constants.py`
- Create: `backend/app/plugin/module_coach/firstcall/schema.py`
- Create: `backend/app/plugin/module_coach/firstcall/prompt.py`
- Create: `backend/app/plugin/module_coach/firstcall/model.py`
- Create: `backend/app/plugin/module_coach/firstcall/crud.py`
- Create: `backend/app/plugin/module_coach/firstcall/service.py`
- Create: `backend/app/plugin/module_coach/firstcall/controller.py`
- Modify: `backend/app/plugin/module_coach/case/event_service.py`（事件常量 + 白名单）
- Create: `backend/app/alembic/versions/2026_12_26_1500_firstcall0001.py`（`down_revision="f4e8d1a76b32"`）
- Create: `backend/tests/test_coach_firstcall_prompt.py`
- Create: `backend/tests/test_coach_firstcall.py`
- Modify: `scripts/mock_llm_gateway.py`（首轮场景分流 + builder，放在 `detect_scenario` 最前）
- Create: `scripts/run_firstcall_verify_backend.py`（本地验收启动器，仅本地）
- Create: `scripts/verify_firstcall_flow.sh`
- Create: `docs/firstcall/使用与验收.md`
- Create: `frontend/web/src/api/module_coach/firstcall.ts`
- Create: `frontend/web/src/views/module_coach/case/components/FirstCallPanel.vue`
- Modify: `frontend/web/src/views/module_coach/case/detail.vue`
- Create: `frontend/web/src/__tests__/module-coach-case-firstcall.spec.ts`
- Create: `docs/reviews/2026-12-26-firstcall-ui-audit.md`

---

### Task 1: 首轮沟通领域纯逻辑（模板常量 + LLM Schema + 提示词 + 对齐）

**Files:**
- Create: `backend/app/plugin/module_coach/firstcall/__init__.py`
- Create: `backend/app/plugin/module_coach/firstcall/constants.py`
- Create: `backend/app/plugin/module_coach/firstcall/schema.py`
- Create: `backend/app/plugin/module_coach/firstcall/prompt.py`
- Create: `backend/app/plugin/module_coach/firstcall/service.py`（本任务只放模块级纯函数 `align_points` / `align_closing_checks` / `align_brief`；Service 类在 Task 2 加）
- Test: `backend/tests/test_coach_firstcall_prompt.py`

**Interfaces:**
- Produces:
  - `constants.py`：`MOTIVATION_POINTS: tuple[tuple[str,str],...]`（M1–M10 逐字模板）、`RESISTANCE_POINTS`（R1–R10）、`CLOSING_CHECKS`（C1–C4 = 可入职时间点 / 决策人 / 决策链 / 在面机会（含优先级与时间表） / 薪酬：当前值 / 期望区间 / 让步边界）、`POINT_KEYS: frozenset[str]`、`VERDICTS=("命中","排除","待确认")`、`DEFAULT_VERDICT="待确认"`、`STRENGTHS=("强","中","弱")`、`DEFAULT_STRENGTH=""`、`SOURCE_TYPES=("web_person","web_company","market","internal","other")`、`SOURCE_TYPE_LABELS`、`CREDIBILITIES=("高","中","低")`、`DEFAULT_CREDIBILITY="中"`、`CAREER_PROBLEM_TYPES=("职业转型","跃迁到更高价值场景","公司合并/变动导致的被迫求职","正常看机会","其他")`、`CALL_GOALS=("直接推荐","先建深度链接","边聊边判断")`、`NO_RESUME_TEXT="暂无简历"`、`NO_MATERIALS_TEXT="暂无网搜材料"`、`NO_JD_TEXT="暂无岗位JD"`、`BASIS_PENDING_TEXT="待核实"`、`BASIS_VERIFIED_TEXT="有依据"`、`MATERIAL_CONTENT_MAX_CHARS=8000`、`RESUME_PROMPT_MAX_CHARS=6000`、`JD_PROMPT_MAX_CHARS=4000`。
  - `schema.py`：`FirstCallFactOut`（id, source_id, source_type="", source_ref="", content, value="", credibility=""）、`FirstCallEntryPointOut`（priority 1..3, type, basis_fact_ids=[], script, basis_status="待核实"）、`FirstCallPointOut`（key, name="", prediction="", basis_fact_ids=[], light_question="", deep_question="", hit_signal="", leverage="", elimination="", basis_status="待核实", verdict="待确认", strength="", evidence=""）、`FirstCallClosingOut`（key, name="", question="", answer_hint=""）、`FirstCallObjectionOut`（candidate_says="", response=""）、`FirstCallScriptOut`（opening_30s, entry, transition, motivation_probes: list[str], resistance_reframes: list[str], objection_handling: list[FirstCallObjectionOut], closing_next_step, structured_pitch —— 均默认空/空表）、`FirstCallBriefOut`（candidate_snapshot, career_problem_type, career_problem_reason, call_goal, goal_reason, facts, entry_points, motivations, resistances, closing_checks, notice_points, script）；HTTP 模型 `MaterialCreateSchema`（case_id ge=1, source_type, title 1..128, url ≤512 可空, content 1..8000, credibility 可空, collected_at ≤32 可空）、`MaterialOutSchema(BaseSchema)`、`BriefGenerateSchema(case_id)`、`PointUpdateSchema(key, verdict, strength="", evidence="")`、`BriefUpdateSchema(point_updates=[], confirm=False)`、`BriefOutSchema`（id, case_id, version, status, created_time, brief: FirstCallBriefOut；非 ORM 直读，由 service 构造）。
  - `prompt.py`：`MaterialInput(source_type, title, url, content, credibility)`（dataclass）；`SourceEntry(source_id, source_type, source_ref, credibility, label, body)`（dataclass，frozen）；`build_source_index(resume_text, materials: Sequence[MaterialInput], jd_text) -> dict[str, SourceEntry]`（按 [简历 → 材料 → JD] 连续编号 S1..Sn；有简历时 S1=简历、材料从 S2 起；无简历时第一条材料为 S1；`source_ref` 形如 `S2 网搜·个人：标题（url）`，简历 `S1 简历`，JD `S{n} 岗位JD`；credibility：简历 `高`、材料用其 credibility、JD `高`；body 超长截断到 `RESUME_PROMPT_MAX_CHARS` / `MATERIAL_CONTENT_MAX_CHARS` / `JD_PROMPT_MAX_CHARS`）；`build_firstcall_prompt(case_profile: Mapping[str, Any], resume_text: str | None, materials: Sequence[MaterialInput], jd_text: str | None, source_index: Mapping[str, SourceEntry]) -> str`。提示词必须含标记 `candidate_snapshot`、`entry_points`、`structured_pitch`，**不得**含 `简历原文`、`experiences`、`沟通提纲`、`must_ask`、`talking_points`、`verdict`、`评判维度`、`dimension_key`、`findings`、`沟通纪要`（防假网关误分流）。
  - `service.py` 纯函数：`align_brief(result: FirstCallBriefOut, source_index: Mapping[str, SourceEntry]) -> FirstCallBriefOut`；`align_points(items, template, label, valid_fact_ids) -> list[FirstCallPointOut]`；`align_closing_checks(items, template) -> list[FirstCallClosingOut]`。

- [ ] **Step 1: 写失败测试 `backend/tests/test_coach_firstcall_prompt.py`**

覆盖（纯函数，无 DB、无 HTTP）：

```python
from app.plugin.module_coach.firstcall import constants as C
from app.plugin.module_coach.firstcall.prompt import MaterialInput, build_firstcall_prompt, build_source_index
from app.plugin.module_coach.firstcall.schema import FirstCallBriefOut
from app.plugin.module_coach.firstcall.service import align_brief

# 1) 20 点与收尾 4 项逐字对齐模板 v1（防止手抄漂移：读 docs/双三角/模板-首轮深度沟通要点-v1.md 比对标题行）
def test_template_points_match_v1_doc() -> None: ...

# 2) 编号：有简历 → S1 简历、S2 网搜·个人、S3 网搜·公司、S4 JD；无简历 → 第一条材料为 S1；无 JD 时无 JD 来源
def test_source_index_numbers_contiguously() -> None: ...

# 3) 缺料固定文案进提示词：无简历含「暂无简历」、无材料含「暂无网搜材料」、无 JD 含「暂无岗位JD」
def test_prompt_states_missing_material_texts() -> None: ...

# 4) 提示词含 20 点 key+名称（M1..M10 / R1..R10）、C1..C4、纪律声明（先事实后判断 / 待核实 / 不开口推职位）、
#    含 candidate_snapshot / entry_points / structured_pitch，且不含他场景标记（"简历原文","沟通提纲","must_ask","评判维度","verdict","沟通纪要"）
def test_prompt_contains_template_and_markers() -> None: ...

# 5) 模板对齐：缺 M3 / 多 M99 / 重复 M1 / 未知 R99 → CustomException(code=RET.BAD_GATEWAY.code)；正常乱序 10+10 → 归一到模板顺序并覆盖 name
def test_align_rejects_missing_unknown_duplicate_points() -> None: ...

# 6) 来源清洗：fact source_id 不在 source_index → 丢弃该 fact；basis_fact_ids 指向不存在 fact 或为空 → basis_status="待核实"、basis_fact_ids=[]
#    合法 fact 的 source_type/source_ref/credibility 被服务端按 source_index 覆盖（模型回写的值不采信）；所有点初始 verdict="待确认"、strength=""、evidence=""
def test_align_drops_unknown_sources_and_flags_pending_basis() -> None: ...
```

- [ ] **Step 2: 跑测试确认红**

`cd backend && .venv/bin/python -m pytest -q tests/test_coach_firstcall_prompt.py`
Expected: FAIL（`ModuleNotFoundError: ... firstcall`）。

- [ ] **Step 3: 实现 constants/schema/prompt/service 纯函数（签名同上，逐字使用模板 v1 标题；`[S{n}]` 行格式供假网关解析：`[S1] 简历`、`[S2] 网搜·个人：标题`、`[S{n}] 岗位JD`；模板行格式 `- M1 · 名称`）**

`align_brief` 规则实现顺序：facts 去重并丢弃未知 source → 覆盖来源字段 → `valid_fact_ids` → entry_points 清洗 basis（空 → `待核实`）、按 priority 升序保留前 3 → `align_points(motivations, MOTIVATION_POINTS, "动力点", valid)` → `align_points(resistances, RESISTANCE_POINTS, "阻力点", valid)` → `align_closing_checks(closing_checks, CLOSING_CHECKS)` → `career_problem_type` 不在枚举 → `"其他"`，`call_goal` 不在枚举 → `"边聊边判断"`。

- [ ] **Step 4: 跑测试确认绿**

`cd backend && .venv/bin/python -m pytest -q tests/test_coach_firstcall_prompt.py`
Expected: PASS（0 failed）。

- [ ] **Step 5: Commit**

```bash
git add backend/app/plugin/module_coach/firstcall backend/tests/test_coach_firstcall_prompt.py
git commit -m "feat(coach): firstcall template, prompt and alignment"
```

---

### Task 2: 落库、服务、事件与 HTTP 接口（+ 迁移）

**Files:**
- Create: `backend/app/plugin/module_coach/firstcall/model.py`
- Create: `backend/app/plugin/module_coach/firstcall/crud.py`
- Modify: `backend/app/plugin/module_coach/firstcall/service.py`（加 `FirstCallService` 类）
- Create: `backend/app/plugin/module_coach/firstcall/controller.py`
- Modify: `backend/app/plugin/module_coach/case/event_service.py`
- Create: `backend/app/alembic/versions/2026_12_26_1500_firstcall0001.py`
- Test: `backend/tests/test_coach_firstcall.py`

**Interfaces:**
- `model.py`：`CoachFirstCallMaterialModel(ModelMixin, UserMixin)`，表 `coach_first_call_material`：`case_id`(int, index)、`source_type`(String(16), index)、`title`(String(128))、`url`(String(512), nullable)、`content`(Text, default="")、`credibility`(String(8), default="中")、`collected_at`(String(32), nullable)、`__table_args__={"comment":"首轮深度沟通材料(网搜/内线)"}`。`CoachFirstCallBriefModel(ModelMixin, UserMixin)`，表 `coach_first_call_brief`：`case_id`(int, index)、`version`(int, index)、`status`(int, default=0, index)、`brief_json`(Text, default="{}")、`__table_args__=(Index("ix_coach_first_call_brief_case_version", "case_id", "version", unique=True), {"comment":"首轮深度沟通要点快照"})`。
- `crud.py`：`CoachFirstCallMaterialCRUD`、`CoachFirstCallBriefCRUD`，均继承 `CaseDownstreamCRUD`（构造签名同 `CoachCallPrepCRUD`）。
- `event_service.py`：新增 `EVENT_FIRSTCALL_GENERATED = "firstcall.generated"`、`EVENT_FIRSTCALL_CONFIRMED = "firstcall.confirmed"`；`EVENT_PAYLOAD_ALLOWED_KEYS` 两者均 `frozenset({"brief_id","version"})`。
- `service.py`：`FirstCallService(auth, db)`：
  - `scoped_materials_crud()` / `scoped_briefs_crud()`（注入 `build_case_scoped_condition(Model, auth, db)`）
  - `add_material(data: MaterialCreateSchema) -> CoachFirstCallMaterialModel`（`ensure_case_visible(action="无法添加首轮沟通材料")`；`source_type` 不在 `SOURCE_TYPES` → 4xx「材料类型不合法」；`credibility` 空取默认「中」，不在 `CREDIBILITIES` → 4xx「可信度只能是 高 / 中 / 低」；content 长度 > 8000 → 4xx）
  - `list_materials(case_id) -> list[CoachFirstCallMaterialModel]`（`ensure_case_visible(action="无法查看首轮沟通材料")`，`order_by=[{"id":"asc"}]`）
  - `delete_material(material_id) -> None`（scoped `.get(id=...)` 无 → 4xx「该材料不存在或无权查看」；软删）
  - `generate(case_id) -> BriefOutSchema`（`ensure_case_visible(action="无法生成首轮深度沟通要点")` → 取案件 / 最新已解析简历（`status==1` 且 `raw_text` 非空，id desc 第一条）/ 材料（id asc）/ JD → 无简历且无材料 → 4xx「该案件暂无已解析简历，也暂无网搜/内线材料；请先上传简历或录入至少一条网搜材料，再生成首轮深度沟通要点」→ `build_source_index`/`build_firstcall_prompt` → `LLMClient().chat_json(system="你是资深猎头顾问的首轮深度沟通准备助手，只输出 JSON。", user=prompt, schema=FirstCallBriefOut, model_tier="default")` → `align_brief` → version = 同案件现有最大 version + 1（唯一索引冲突用 `begin_nested` 重试一次，仍冲突 → 500 可读）→ `brief_json=aligned.model_dump_json()` → 写事件 `firstcall.generated` payload `{"brief_id": row.id, "version": row.version}` → 返回 `BriefOutSchema`）
  - `list_briefs(case_id) -> list[BriefOutSchema]`（`ensure_case_visible(action="无法查看首轮深度沟通要点")`，version desc）
  - `get_brief(brief_id) -> BriefOutSchema`（scoped get，无 → 4xx「该首轮要点不存在或无权查看」）
  - `update_brief(brief_id, data: BriefUpdateSchema) -> BriefOutSchema`（scoped get；既无 point_updates 又非 confirm → 4xx；重复 key → 4xx；key ∉ `POINT_KEYS` → 4xx；verdict ∉ `VERDICTS` → 4xx；strength ∉ `("","强","中","弱")` → 4xx；按 key 更新 motivations/resistances 的 verdict/strength/evidence 后回写 `brief_json`；`confirm=True` 且原 status==0 → status=1 并写 `firstcall.confirmed` payload `{"brief_id","version"}`；重复 confirm 幂等且不重复写事件）
  - 模块级辅助 `to_brief_out(row) -> BriefOutSchema`（解析 `brief_json` 为 `FirstCallBriefOut`）。
- `controller.py`：唯一 router `CoachFirstCallRouter = APIRouter(route_class=OperationLogRoute, prefix="/first-call", tags=["首轮深度沟通"])`（完整路径 `/coach/first-call/*`）：
  - `POST /materials`（`module_coach:case:create`，body `MaterialCreateSchema`，返回 `MaterialOutSchema`，msg「添加材料成功」）
  - `GET /materials?case_id=`（`module_coach:case:query`，`response_model=ResponseSchema[list[MaterialOutSchema]]`，msg「查询首轮沟通材料成功」）
  - `DELETE /materials/{material_id}`（`module_coach:case:update`，`SuccessResponse(msg="删除材料成功")`）
  - `POST /generate`（`module_coach:case:create`，body `BriefGenerateSchema`，返回 `BriefOutSchema`，msg「生成首轮深度沟通要点成功」）
  - `GET /briefs?case_id=`（`module_coach:case:query`，`response_model=ResponseSchema[list[BriefOutSchema]]`）
  - `GET /briefs/{brief_id}`（`module_coach:case:detail`）
  - `PATCH /briefs/{brief_id}`（`module_coach:case:update`，body `BriefUpdateSchema`）
- 迁移 `2026_12_26_1500_firstcall0001.py`：`revision="firstcall0001"`，`down_revision="f4e8d1a76b32"`；建两表 + 全部 `index=True` 列索引 + `ix_coach_first_call_brief_uuid`(unique) + `ix_coach_first_call_brief_case_version`(unique) + `ix_coach_first_call_material_uuid`(unique)；`downgrade` 逆序删除。注释与模型列定义逐字一致（`test_migrations.py` 零漂移守卫）。

- [ ] **Step 1: 写失败测试 `backend/tests/test_coach_firstcall.py`**

测试风格同 `test_coach_case_scope.py`：`@pytest.mark.asyncio` 可省（看 pyproject asyncio_mode）；用 `async_db_session` 或自开 `create_async_engine(settings.ASYNC_DB_URI)`；取 DB 中现成 admin（超管 `is_superuser=True`）与 `USER` 角色（data_scope=1）建两个顾问 A/B（`UserModel` + `UserRolesModel`，唯一用户名带 uuid 后缀），手构 `AuthSchema`；用例结束清理新建的案件/材料/要点/用户（事件只追加不删）。

用例清单（每条一个测试函数）：
1. `test_materials_crud_roundtrip`：添加 → 列表 1 条、字段回显 → 删除 → 列表空。
2. `test_material_validation_rejects_bad_type_and_credibility`：非法 source_type / 非法 credibility → `CustomException`（4xx 文案可读）；content 超 8000 → `ValidationError`（schema）。
3. `test_generate_requires_resume_or_material`：仅 JD/无材料无简历 → `CustomException` 含「请先上传简历或录入至少一条网搜材料」，且不落任何 brief 行（monkeypatch `LLMClient.chat_json` 断言未被调用）。
4. `test_generate_persists_brief_with_events_and_version_increment`：造案件 + 1 条材料（`monkeypatch.setattr(LLMClient, "chat_json", fake)` 返回合规模板 `FirstCallBriefOut`，含 F1..F2 事实引用 `S1`，20 点乱序合法）→ 生成 v1：motivations/resistances 各 10 且 key 为 M1..M10/R1..R10、closing_checks 4 且 C1..C4、所有点 `verdict=="待确认"`、`strength==""`；`CaseEventService.timeline` 含 `firstcall.generated` 且 payload == `{"brief_id": ..., "version": 1}`；再生成一次 → v2，`list_briefs` 两条 desc；v1 内容不变。
5. `test_generate_with_resume_only_uses_s1_and_missing_material_text`：案件带一份 `CoachResumeModel(status=1, raw_text=...)` 无材料 → 生成成功；fake `chat_json` 捕获 user 提示词含「S1 简历」「暂无网搜材料」；facts 来源覆盖为 `source_type=="简历"`。
6. `test_patch_updates_verdict_and_confirms_once`：生成 v1 → `update_brief` 更新 M1（命中/强/"原话"）→ 重读一致、status 仍 0、无 `firstcall.confirmed`；再 `confirm=True` → status 1 且事件 `firstcall.confirmed` payload `{"brief_id","version"}`；再次 confirm 不新增事件；改 R2 合法；非法 key / verdict / strength / 重复 key / 空更新 → 各自 4xx 可读中文。
7. `test_generate_rejects_unknown_source_and_cleans_basis`：fake LLM 返回 fact `source_id="S9"`（不在白名单）与 fact F2 引用不存在 basis → 落库 brief：未知来源 fact 被丢弃；引用它的点 `basis_status=="待核实"`、`basis_fact_ids==[]`；合法 fact 的 `source_type/source_ref/credibility` 被服务端覆盖为来源表值。
8. `test_generate_rejects_template_mismatch_with_502`：fake LLM 返回缺 M3 / 多 M99 / 重复 M1 → `CustomException.code == RET.BAD_GATEWAY.code` 且无 brief 行落库。
9. `test_visibility_isolation_across_consultants`：顾问 A 案件 + 材料 + brief；顾问 B（data_scope=1）调用 `list_materials` / `generate` / `list_briefs` / `get_brief` / `update_brief` / `delete_material` 全部 `CustomException`（4xx 含「无权查看」或「不存在或无权」），且 B 的写操作不新增任何行。
10. `test_routes_registered`：`from app import create_app; app=create_app(); paths=app.openapi()["paths"]` 含 `/api/v1/coach/first-call/materials`、`/generate`、`/briefs`、`/briefs/{brief_id}`（路由漏挂 → 失败，不静默跳过）。
11. `test_event_payload_whitelist_blocks_extra_keys`：登记白名单只允许 `brief_id`/`version`（`record` 传 `{"text": "..."}` 抛错由既有 CaseEventService 守护；本用例断言两个新事件常量在 `EVENT_PAYLOAD_ALLOWED_KEYS` 中且恰为这两个键）。

- [ ] **Step 2: 跑测试确认红**

`cd backend && .venv/bin/python -m pytest -q tests/test_coach_firstcall.py`
Expected: FAIL（模块/表/服务不存在）。

- [ ] **Step 3: 实现模型、迁移、CRUD、Service、Controller、事件登记**

注意：`service.py` 顶部 import `LLMClient`（测试用 `monkeypatch.setattr(LLMClient, "chat_json", fake)` 替换类方法，签名 `async def fake(self, system, user, schema, model_tier="default") -> FirstCallBriefOut`）；生成/更新/service 方法均为 `async`。事件写失败随 session 事务回滚。`CaseEventService.record` 需要 `created_id` 由 `auth.user.id` 填充。

- [ ] **Step 4: 跑测试确认绿 + 迁移零漂移**

`cd backend && .venv/bin/python -m pytest -q tests/test_coach_firstcall.py tests/test_coach_firstcall_prompt.py tests/test_migrations.py`
Expected: PASS（`test_migrations.py` 的 autogenerate 零产出守卫必须过；若报漂移，按报错修正迁移脚本的列注释/索引/表注释后重跑）。
另跑 `cd backend && .venv/bin/python -m pytest -q tests/test_coach_case_scope.py tests/test_coach_menu_injection.py` 确认既有不受影响。

- [ ] **Step 5: 破坏验证（证明测试会转红）**

临时把 `align_brief` 的未知来源「丢弃」改成「保留原样」→ `test_generate_rejects_unknown_source_and_cleans_basis` 必须 FAIL；恢复后再跑必须 PASS。（记录到证据）

- [ ] **Step 6: Commit**

```bash
git add backend/app/plugin/module_coach/firstcall backend/app/plugin/module_coach/case/event_service.py backend/app/alembic/versions/2026_12_26_1500_firstcall0001.py backend/tests/test_coach_firstcall.py
git commit -m "feat(coach): firstcall models, service, routes and migration"
```

---

### Task 3: 假 LLM 网关首轮场景 + 隔离金路径脚本 + 使用与验收文档

**Files:**
- Modify: `scripts/mock_llm_gateway.py`
- Create: `scripts/run_firstcall_verify_backend.py`
- Create: `scripts/verify_firstcall_flow.sh`
- Create: `docs/firstcall/使用与验收.md`

**Interfaces:**
- `mock_llm_gateway.py`：
  - 常量 `_FIRSTCALL_MARKERS = ("candidate_snapshot", "entry_points", "structured_pitch")`；
  - `detect_scenario` 在函数开头（`_VERDICT_MARKERS` 之前）加入 `if any(m in text for m in _FIRSTCALL_MARKERS): return "firstcall"`；
  - `build_first_call_payload(user_message: str) -> dict[str, Any]`：用正则 `^\[(S\d+)\]\s*(.+)$` 解析提示词里的来源编号（按出现顺序），用正则 `^-\s*((?:M|R|C)\d+)\s*·\s*(.+?)\s*$` 解析 key+名称（M/R/C 分组，**不回落硬编码**——解析不到就返回空列表，让服务端 502 暴露提示词漂移）；facts 对每个来源生成 `F1..Fn`（`source_id` 为来源号，`source_type/source_ref/credibility` 留空由服务端覆盖），`basis_fact_ids=[F1]`（无来源则 `[]`）；`entry_points` 2 条（priority 1/2，类型「市场动态」「简历问题」）；motivations/resistances 每点带 prediction/light_question/deep_question/hit_signal/leverage 或 elimination；closing_checks 按 C 组；`notice_points` 1 条；`script` 8 字段齐全（`objection_handling` 1 条 `{candidate_says, response}`）；`candidate_snapshot` 非空、`career_problem_type="正常看机会"`、`call_goal="先建深度链接"`；
  - `do_POST` 的 scenario 分支加 `firstcall` → `build_first_call_payload(user_message)`（参考既有 `callprep` 分支写法）。
- `scripts/run_firstcall_verify_backend.py`（文件头声明「仅供本地验收，绝不进生产」）：
  - 读 env：`FIRSTCALL_DB_PATH`（必填）、`FIRSTCALL_BACKEND_PORT`（默认 8199）、`FIRSTCALL_MOCK_LLM_URL`（必填）、`FIRSTCALL_ADMIN_PASSWORD`（必填）、`FIRSTCALL_MODEL_NAME`（默认 `mock-llm-gateway`）；
  - `os.chdir(REPO_ROOT/"backend")` 并把 backend 加进 `sys.path`；设置 `DATABASE_TYPE=sqlite`、`DATABASE_NAME=$FIRSTCALL_DB_PATH`、`SERVER_HOST=127.0.0.1`、`SERVER_PORT`、`DEBUG=false`、`CAPTCHA_ENABLE=false`、`OPENAI_BASE_URL`、`OPENAI_MODEL`、`LLM_MODEL`；
  - 用 `fakeredis.aioredis.FakeRedis(decode_responses=True)` 替换 `app.core.redis_crud.redis_connect` 与 `app.redis_connect`（缺 fakeredis 则打印明确报错退出非 0）；
  - `app = create_app()`；包装原 `app.router.lifespan_context`：进入原 lifespan 后用 `async_db_session` + `PwdUtil.hash_password` 把 `admin` 密码重置为 `FIRSTCALL_ADMIN_PASSWORD`；`uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")`。
- `scripts/verify_firstcall_flow.sh`（`set -euo pipefail`；`trap` 清理进程与临时目录；只用 python3 标准库解析 JSON，不依赖 jq）：
  - 配置外置：`HRP_FIRSTCALL_MOCK_PORT`（默认 9199）、`HRP_FIRSTCALL_BACKEND_PORT`（默认 8199）、`HRP_BACKEND_PYTHON`（默认 `$ROOT/backend/.venv/bin/python`）；端口被占 → 明确报错退出非 0；
  - 临时目录 `mktemp -d`；随机 admin 口令（`python3 -c 'import secrets;print(secrets.token_hex(12))'`，不写死口令）；起假网关与隔离后端（SQLite 文件在临时目录），等 `/docs` 200；
  - 登录 `POST /api/v1/system/auth/login`（`curl -m 90`，SQLite 登录约 30s 属已知 D8）；取 `access_token`；
  - 断言（任一步失败即退出非 0 并打印响应体）：① 建案（带 JD，名字 `验收候选人-firstcall-<tag>`）；② 无简历无材料生成 → HTTP 400 且 msg 含「先上传简历或录入至少一条网搜材料」且 `GET /briefs?case_id=` 为空数组；③ 录 1 条 `web_person` 材料；④ `GET /materials` 长度 1；⑤ 生成 → version 1、motivations 10（key M1..M10）、resistances 10（R1..R10）、closing_checks 4（C1..C4）、entry_points ≥1、script.opening_30s 非空、全部点 `verdict=="待确认"` 且 `strength==""`、facts ≥1 且每条 `source_id` 以 `S` 开头；⑥ PATCH `{point_updates:[{key:"M1",verdict:"命中",strength:"强",evidence:"marker-原话"}], confirm:true}` → status 1 且 M1 值一致；⑦ 重读 `GET /briefs/{id}` 一致；`GET /coach/case/timeline/{case_id}` 含 `firstcall.generated` 与 `firstcall.confirmed` 且 payload 只含 `brief_id`/`version`；⑧ 再生成 → version 2、list 两条（2,1）、v1 的 M1 仍为命中；⑨ 删除材料 → 200、材料列表空、v1 仍可读；输出 `FIRSTCALL FLOW OK`，exit 0。
- `docs/firstcall/使用与验收.md`：功能说明与边界（不做网搜/录音/外发；AI 只预判不判定）；API 契约（7 个端点、字段、错误码）；本地隔离启动命令（假网关 + `run_firstcall_verify_backend.py` + 登录 + 建案 + 录材料 + 生成 + PATCH + 重读，逐步 curl + python3 解析示例，≤8 步）；`bash scripts/verify_firstcall_flow.sh` 一键验收；负例对照（无材料 4xx；另一账号不可见——建一个 data_scope=1 顾问账号验证或说明由 AC-1 测试与脚本外部覆盖）；已知环境限制（无 Docker 时 SQLite + fakeredis，登录约 30s）；重启/部署后烟测清单。

- [ ] **Step 1: 实现网关分支 + 构建器，手工冒烟**

`python3 - <<'PY'` 直接 import `build_first_call_payload` 对一段含 `[S1] 简历` 与 `- M1 · ...` 的字符串断言返回 10+10+4；再起网关 `curl` 一个首轮提示词断言 scenario=firstcall（通过响应 JSON 结构判断）。

- [ ] **Step 2: 写启动器与 `verify_firstcall_flow.sh`，先运行确认红**

先不接网关分支/服务时跑 `bash scripts/verify_firstcall_flow.sh` 应失败；接好后跑：
`bash scripts/verify_firstcall_flow.sh`
Expected: exit 0，末行 `FIRSTCALL FLOW OK`（总耗时约 40s，登录 ~31s）。

- [ ] **Step 3: 破坏验证**

临时把网关 `build_first_call_payload` 的 motivations 截成 9 条 → 重跑脚本必须非 0 退出（服务端 502 模板不符）；恢复后必须 exit 0。

- [ ] **Step 4: 写 `docs/firstcall/使用与验收.md` 并按文档命令实跑一遍主路径（至少验证文档命令可复制执行）**

- [ ] **Step 5: Commit**

```bash
git add scripts/mock_llm_gateway.py scripts/run_firstcall_verify_backend.py scripts/verify_firstcall_flow.sh docs/firstcall/使用与验收.md
git commit -m "feat(firstcall): mock gateway scenario, isolated flow script and acceptance doc"
```

---

### Task 4: 前端「首轮沟通」页签 + 材料/生成/20 点判定/话术面板

**Files:**
- Create: `frontend/web/src/api/module_coach/firstcall.ts`
- Create: `frontend/web/src/views/module_coach/case/components/FirstCallPanel.vue`
- Modify: `frontend/web/src/views/module_coach/case/detail.vue`
- Test: `frontend/web/src/__tests__/module-coach-case-firstcall.spec.ts`

**Interfaces:**
- `firstcall.ts`：`FirstCallAPI`（`listMaterials(caseId)` GET `/coach/first-call/materials` params `{case_id}`；`addMaterial(body)` POST `/coach/first-call/materials`；`deleteMaterial(id)` DELETE `/coach/first-call/materials/${id}`；`generateBrief(caseId)` POST `/coach/first-call/generate` data `{case_id}`；`listBriefs(caseId)` GET `/coach/first-call/briefs` params `{case_id}`；`getBrief(id)` GET `/coach/first-call/briefs/${id}`；`updateBrief(id, body)` PATCH `/coach/first-call/briefs/${id}`）；类型 `FirstCallMaterial`、`FirstCallMaterialForm`、`FirstCallFact`、`FirstCallEntryPoint`、`FirstCallPoint`、`FirstCallClosingCheck`、`FirstCallScript`、`FirstCallBriefBody`、`FirstCallBrief`（`id, case_id, version, status, created_time, brief`）、`FirstCallBriefUpdate`（`point_updates: FirstCallPointUpdate[]`、`confirm?: boolean`）。`SOURCE_TYPE_OPTIONS`（值与后端 `SOURCE_TYPES` 一致：web_person 网搜·个人 / web_company 网搜·公司 / market 市场反馈 / internal 内线·转介绍 / other 其他）、`CREDIBILITY_OPTIONS=("高","中","低")`、`VERDICT_OPTIONS=("待确认","命中","排除")`、`STRENGTH_OPTIONS=("","强","中","弱")`。
- `FirstCallPanel.vue`（`<script setup lang="ts">`，props `{ caseId: number | null }`）：
  - 加载：`watch(() => props.caseId, ..., { immediate: true })` → `Promise.all([listMaterials, listBriefs])`（失败展示 `role="alert"` 文案，用既有 `readableError` 或本地 `err?.response?.data?.msg || fallback`）；`activeBriefId` 默认取最新（列表首条）。
  - 模板区块（全部 `data-testid` 就位）：材料表单（`firstcall-material-form`，`<label>` 包裹 5 个控件：材料类型 select `firstcall-material-source-type`、标题 input `firstcall-material-title`、链接 input `firstcall-material-url`、可信度 select `firstcall-material-credibility`、内容 textarea `firstcall-material-content`，提交按钮「添加材料」`firstcall-add-material`）；材料列表（`firstcall-material-list`，每行 `firstcall-material-item` + 删除按钮 `firstcall-delete-material`）；生成按钮「生成首轮深度沟通要点」`firstcall-generate`；版本切换按钮 `firstcall-version-${version}`；空态 `firstcall-empty`（「还没有首轮深度沟通要点，先录入网搜材料，再点生成」）；要点区（`firstcall-snapshot`、`firstcall-career-problem`、`firstcall-call-goal`、事实表 `firstcall-fact`、切入点 `firstcall-entry-point`、动力/阻力列表容器 `firstcall-motivations` / `firstcall-resistances` 每点 `firstcall-point` 且 `data-key` 为 M1..R10，含判定 select `firstcall-verdict-${key}`、强度 select `firstcall-strength-${key}`、原话 textarea `firstcall-evidence-${key}`、依据状态 `firstcall-basis-${key}`；必确认四项 `firstcall-closing-check`；注意点 `firstcall-notice-point`；话术区 `firstcall-script` 展示 opening_30s/entry/transition/motivation_probes/resistance_reframes/objection_handling/closing_next_step/structured_pitch）；底部按钮「保存判定」`firstcall-save`、「确认定稿」`firstcall-confirm`。
  - 保存：收集 `edits`（初始化为 active brief 的 20 点当前 verdict/strength/evidence，切换版本时重置），PATCH 成功后 `ElMessage.success` 并 `listBriefs` 刷新；失败保留本地编辑并显示 `firstcall-error`。
  - 响应式/可及性：布局只用 `flex flex-wrap`、`grid grid-cols-1 lg:grid-cols-2`、无固定像素宽度（不写 `w-[..px]` / `style="width:..px"`）；每个 input/select/textarea 都在 `<label>` 内。
- `detail.vue`：`CaseView` 加 `"firstcall"`；`VIEW_TABS` 加 `{ key: "firstcall", label: "首轮沟通" }`；`EVENT_TYPE_TEXT` 加 `"firstcall.generated": "生成首轮要点"`、`"firstcall.confirmed": "确认首轮要点"`；模板加 `<FirstCallPanel v-if="view === 'firstcall' && caseId !== null" :case-id="caseId" />`（紧邻 materials section）；import `FirstCallPanel`。

- [ ] **Step 1: 写失败测试 `frontend/web/src/__tests__/module-coach-case-firstcall.spec.ts`**

参照 `module-coach-case-detail.spec.ts` 的 mock + mount 范式（mock `@/api/module_coach/firstcall`，同时桩住 case/recording/resume/verdict/diagnosis；`CASE` id=7；`BRIEF` 含 10+10+4+facts+entry_points+script）。用例：
1. 切到 `case-view-tab-firstcall` → `FirstCallAPI.listMaterials(7)`、`listBriefs(7)` 被调用；空 `listBriefs` 时出现 `firstcall-empty`，材料表单 5 个 label 与「添加材料」按钮存在。
2. 填表提交 → `addMaterial` 收到的 body 含 `case_id: 7`、`source_type`、`title`、`credibility`、`content`，且随后刷新列表。
3. 生成：点 `firstcall-generate` → `generateBrief(7)` 调用；渲染 `firstcall-point` 共 20 个（10 个 `data-key^="M"`、10 个 `data-key^="R"`）、`firstcall-closing-check` 4 个、`firstcall-script` 含开场/结构化话术文本。
4. 保存判定 + 确认定稿：把 M1 的 verdict 选「命中」、strength 选「强」、evidence 填「候选人说：到顶了」→ 点 `firstcall-save` → `updateBrief` payload `{point_updates:[{key:"M1",verdict:"命中",strength:"强",evidence:"候选人说：到顶了"}], confirm:false}`；点 `firstcall-confirm` → `confirm: true`。
5. 生成报错：`generateBrief.mockRejectedValue({ response: { data: { msg: "请先上传简历或录入至少一条网搜材料" } } })` → `firstcall-error` 显示该文案。
6. 源码/DOM 审计断言：`FirstCallPanel.vue` 源码不含固定像素宽度模式（`width:\s*\d+px`、`w-\[\d+px\]`、`min-w-\[\d+px\]`），含 `flex-wrap`；DOM 中每个 `input,select,textarea` 都位于 `label` 内或带 `aria-label`。

- [ ] **Step 2: 跑测试确认红**

`cd frontend/web && npx vitest run src/__tests__/module-coach-case-firstcall.spec.ts`
Expected: FAIL（`firstcall.ts` / `FirstCallPanel.vue` 不存在或页签缺失）。

- [ ] **Step 3: 实现 `firstcall.ts`、`FirstCallPanel.vue`、`detail.vue` 改动（注意不要破坏既有 `module-coach-case-detail.spec.ts`：新增页签不会影响既有断言，但既有测试的 `vi.mock` 没有 mock firstcall 模块——面板只在切到 firstcall 页签时才挂载，所以不会触发）**

- [ ] **Step 4: 跑测试确认绿 + 构建**

`cd frontend/web && npx vitest run src/__tests__/module-coach-case-firstcall.spec.ts src/__tests__/module-coach-case-detail.spec.ts && pnpm build`
Expected: vitest 全过、`pnpm build` exit 0（命令不接管道取退出码）。

- [ ] **Step 5: 破坏验证**

临时删掉 `detail.vue` 里的 `VIEW_TABS` 新增项 → 用例 1 必须 FAIL；恢复后 PASS。

- [ ] **Step 6: Commit**

```bash
git add frontend/web/src/api/module_coach/firstcall.ts frontend/web/src/views/module_coach/case/components/FirstCallPanel.vue frontend/web/src/views/module_coach/case/detail.vue frontend/web/src/__tests__/module-coach-case-firstcall.spec.ts
git commit -m "feat(coach): first-call panel tab with materials, brief review and verdict save"
```

---

### Task 5: UI 审计报告（AC-6）+ 端到端核验

**Files:**
- Create: `docs/reviews/2026-12-26-firstcall-ui-audit.md`

- [ ] **Step 1: 跑 vitest 审计用例 + 源码扫描（无固定宽度、label 可达、flex-wrap、空态/加载/错误/禁用态）并记录真实输出**
- [ ] **Step 2: 尝试真实浏览器视口截图（1440 与 390）**：若本机可用浏览器工具，起隔离后端 + 前端 dev（或静态构建）并截「首轮沟通」页签两张图存档到 `docs/reviews/assets/`；若浏览器不可用，在报告里显式记录 waiver（原因：无 Playwright 依赖且未新增依赖；替代证据 = vitest DOM 审计 + 源码结构扫描 + 构建通过）。
- [ ] **Step 3: 写审计报告**（方向/文件/验收三行声明；每项 finding 带 severity 与通过门槛；证据命令与退出码；390/1440 回流证据；空态/错误/加载/禁用态核对表；结论）。报告必须是真实执行过的命令与输出，不得编造。
- [ ] **Step 4: Commit**

```bash
git add docs/reviews/2026-12-26-firstcall-ui-audit.md docs/reviews/assets 2>/dev/null || git add docs/reviews/2026-12-26-firstcall-ui-audit.md
git commit -m "docs(reviews): first-call UI audit report"
```

---

## vc-test / 证据 / 阶段门（实现完成后）

1. 回归：`cd backend && .venv/bin/python -m pytest -q tests/test_coach_firstcall.py tests/test_coach_firstcall_prompt.py tests/test_coach_firstcall_prompt.py tests/test_migrations.py tests/test_coach_case_scope.py tests/test_coach_menu_injection.py tests/test_coach_rubric_loader.py`（全绿，取退出码）；`cd frontend/web && npx vitest run src/__tests__/module-coach-case-firstcall.spec.ts src/__tests__/module-coach-case-detail.spec.ts && pnpm build`。
2. L3 金路径：`bash scripts/verify_firstcall_flow.sh` exit 0。
3. OC-1 独立走查（fresh verifier，只给 `docs/firstcall/使用与验收.md` 与隔离环境指引，不给实现细节）：按文档 ≤8 步完成「建案→录材料→生成→审阅 20 点与话术→保存判定→重读一致」，并跑两个负例（无材料生成 4xx；另一账号不可见 4xx），回报步数/耗时/摩擦/结论/原始响应摘要；把走查证据写 `docs/reviews/2026-12-26-firstcall-walkthrough.md`。
4. vc-ymode：`record_evidence`（AC-1..AC-6、OC-1：criteriaResults 带 by/method/walkthrough/artifact、verifier `{fresh_agent:true, docs_only:true, independent:true}`、unverifiedItems、fiveChecks、destructive `{broken, testsTurnedRed:true}`）→ `complete_task` 35/36/37/38 → `submit_stage_gate(pilot_kit)` → `cd /Users/mac/soft/AI/zcode/project/vc-ymode && npm run release:check -- --project 103`（exit 0）→ `record_review` / `write_lesson`。
5. 更新 `docs/遗留债清单.md`（如发现未覆盖项：如并发同版本重试仅单测覆盖、SQLite 登录 30s 属底座既有 D8、judgment 校准非本契约范围）。
