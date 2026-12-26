---
status: current
date: 2026-12-26
stage_target: pilot_kit
contract_id: 58
project_id: 103
tasks: [35, 36, 37, 38]
---

# 设计文档：首轮深度沟通转化（first-call） · 2026-12-26

> 需求卡：顾问首次深度电话前，用「简历 + 网搜/内线材料」生成可追溯的《首轮深度沟通要点》与结构化话术，并在通话中回填判定（10 动力 + 10 阻力 + 切入点 + 必确认四项）。
> 关联：结果契约 `contracts #58`（project 103，phase `2026-12-26-first-deep-call`，`stage_target=pilot_kit`）；复用调研 `docs/research/2026-12-26-first-deep-call-reuse.md`；计划 `docs/plans/2026-12-26-first-deep-call.md`；模板 `docs/双三角/模板-首轮深度沟通要点-v1.md`；逐字稿 `docs/双三角/资料/AI赋能猎头业务场景研讨-逐字稿-2026-12-26.md`（01:01:12–01:18:58）。
> 复用清单：见 §2「复用清单（检索 → 决策）」；模块库检索未命中可复用模块（详见复用调研 P1）。

## 1. 顶层（L0）

- **一句话需求**：猎头顾问在首轮深度电话之前，基于「简历 + 网搜/内线材料 + 岗位 JD」生成一份结构化的《首轮深度沟通要点》（事实采集→动力/阻力分析→切入点→沟通要点→结构化话术），通话中可回填每个点的判定/强度/原话证据。
- **谁在什么时刻用**：温老师团队猎头顾问（金融/期货赛道），收到待沟通候选人简历或信息之后、首次深度电话之前；**每天几十通电话**，准备必须快（≤2 分钟 / ≤8 步）。
- **边界**：
  - 负责：案件下网搜/内线材料的录入与删除；生成/查看/保存判定/确认要点；要点与话术的结构化展示。
  - 输入从哪来：案件档案（`coach_case`）+ 最新已解析简历（`coach_resume.raw_text`）+ 顾问录入材料（`coach_first_call_material`）+ 岗位 JD（`coach_case.jd_text`）。
  - 产出给谁：顾问本人审阅后照着打电话；**判定由顾问签字**（AI 只给预判，不自动判命中/排除）。
  - 不负责：自动网页搜索/爬虫、通话录音/转写/复盘（既有 recording/communication）、候选人端、自动推荐职位、自动外发消息。
- **结果契约对齐**：`stage_target` = `pilot_kit`；`originalRef` = 逐字稿（首轮深度沟通段，温老师内部排第一）+ 模板 v1 + 案例库研究员案例。原方案阶段门：本轮对应「最小模型 / 先出沟通要点再出话术」的**试点件**（不是 deliverable——未与温老师周一真实案例校准）。
  - OC 表（contracts #58）：

| id | 角色 | 时刻 | 入口 | 输入 | 任务 | 产出 | 时限/步骤 | 验证 by |
|---|---|---|---|---|---|---|---|---|
| OC-1 | 猎头顾问（温老师团队） | 首轮深度电话前（每天几十通） | 工作台 → 案件详情 → 「首轮沟通」视图 / `/coach/first-call` | 档案 + 已解析简历（可选）+ 网搜/内线材料（可选）+ JD（可选） | 录入至少 1 条网搜材料 → 生成要点 → 审阅 20 点与话术 → 填写判定/强度/原话证据并保存 | 一份落库的首轮要点（版本递增）：速览/职业问题/事实采集（带来源+可信度）/1–3 切入点/10 动力+10 阻力/必确认四项/注意点/结构化话术；保存后重读一致 | ≤8 步、≤2 分钟 | independent（fresh-agent 走查） |

- **成功标准（SC）**：
  - SC-0（结果型 / OC-1）：顾问能在 8 步 / 2 分钟内拿到一份可直接照着打电话的《首轮深度沟通要点》与结构化话术，通话中回填判定并保存后重读一致。
  - SC-1（工件型 / AC-1/2/3）：后端模块测试全绿；非法来源归一为「待核实」；提示词与输出对齐模板 v1 的 10+10 点。
  - SC-2（工件型 / AC-4/AC-6）：前端构建通过、组件行为测试通过、UI 审计报告落盘。
  - SC-3（工件型 / AC-5）：隔离环境真实 HTTP 金路径脚本 exit 0。
- **非目标 / 不做**：
  1. 不做自动网页搜索/爬虫——外部供应商与密钥未定，且逐字稿提到猎聘反爬限制；网搜材料由顾问录入并可回填出处；后续可换适配器。
  2. 不做通话录音/转写/复盘——沿用既有 `recording`/`communication`，不改口径。
  3. 不做候选人端 / 自动推荐职位 / 自动外发消息——服务对象是顾问。
  4. 不改既有 `callprep`/`diagnosis`/`verdict`/`rubric` 的口径与测试——只新增同级的 `firstcall` 模块。
  5. 不把 AI 预判自动设为「命中/排除」——判定必须由顾问通话中确认；AI 预判初始恒为「待确认」。
  6. 不宣称 AI 判断准确率/专业度——无真实模型网关与温老师完整案例；judgment 校准另立契约。
- **约束**：技术栈不新增依赖（Python 3.12 + FastAPI + SQLAlchemy 2.0 + Alembic；Vue 3.5 + Vite + Element Plus + Vitest）；数据库 SQLite（测试/本机）与 PostgreSQL（生产）兼容；不新增权限串（复用 `module_coach:case:{query,detail,create,update}`）；PII 合规（要点正文不进事件日志；不在日志回显模型输出）。
- **非功能**：
  - 性能：单次生成只调 1 次 LLM（非流式）；正常生成随网关耗时（默认超时 60s）；页面测试 mock API 不产生等待。
  - 安全：所有读写经案件可见性闸门（`ensure_case_visible` / `build_case_scoped_condition`）；材料与要点删除/改写只对可见案件；权限串复用，不新增按钮。
  - 数据可靠性：生成成功即落快照（版本 = 同案件已有最大版本 + 1）；LLM 失败不落半成品（先校验再写库）；PATCH 判定原子更新并校验 key/verdict/strength 合法值。
  - 可观测：案件事件流新增 `firstcall.generated`（载荷 `brief_id,version`）与 `firstcall.confirmed`（载荷 `brief_id,version`）；载荷白名单拒绝正文。
- **核心差异化（innovation token）**：**证据可追溯**——facts 必须挂回输入材料（`source_id` 白名单），要点预判的 `basis_fact_ids` 指不到事实就强制标「待核实」；以及模板 v1 的 **20 个动力/阻力点** 完整结构 + 顾问签字判定。

### Acceptance Plan（QOS `qualityPlan`，与契约 #58 一致）

| criterionId | oracleType | method（命令/走查协议） | data | negativeControls（≥1 可失败对照） | independence | bound | passRule |
|---|---|---|---|---|---|---|---|
| OC-1 | independent_walkthrough | fresh-agent 只读文档/公开接口走查：隔离环境→建案→录材料→生成→看 20 点+话术→保存判定→重读 | 隔离临时 SQLite + 假 LLM 网关；合成脱敏候选人 | ① 无简历且无材料时生成必须 4xx，不得产出空壳 ② 另一账号不得读写不可见案件的要点/材料 | independent | ≤8 步、≤2 分钟 | 全流程无阻断；产出 10+10+话术；判定保存重读一致 |
| AC-1 | example | `cd backend && .venv/bin/python -m pytest -q tests/test_coach_firstcall.py tests/test_coach_firstcall_prompt.py` | SQLite 测试库 + TestClient；LLM 可注入替身 | 缺料必须 4xx；跨 brief 串号必须被拒 | self | pytest < 30s | 全部通过，0 failed / 0 error |
| AC-2 | property | 构造非法 source_id / 不存在的 basis_fact_ids / 空依据，断言归一「待核实」 | 合成简历 + 2 条网搜材料 + 非法 LLM 输出 | 非法来源仍标有依据→失败；无来源未标待核实→失败 | self | pytest < 30s | 全部清理为待核实；缺料提示词含固定文案 |
| AC-3 | example | 断言提示词含 20 点 key/名称/纪律；对齐逻辑拒绝缺/未知/重复 key；正常恰好 10+10 | 模板 v1 常量 + 合规模板输出 | 删 M3 / 塞 M99 / 重复 M1 必须被拒 | self | pytest < 30s | 断言全过 |
| AC-4 | example | `cd frontend/web && pnpm build && npx vitest run src/__tests__/module-coach-case-firstcall.spec.ts` | mock API + 挂载 detail.vue | 少页签→失败；保存未调用 PATCH 或未回显→失败 | self | < 3 分钟 | build 成功 + vitest 全过 |
| AC-5 | example | `bash scripts/verify_firstcall_flow.sh`（隔离临时目录 + 假网关 + SQLite 后端，真实 HTTP） | 脚本内置脱敏合成候选人 | 10+10 不足→失败；PATCH 后重读不一致→失败 | self | < 90s | exit 0，断言全过 |
| AC-6 | ui_design_audit | vitest DOM 审计 + 源码结构审计，报告落盘 | `docs/reviews/2026-12-26-firstcall-ui-audit.md` | 缺 material 表单标签/保存控件→失败；出现固定像素宽→失败 | self | vitest < 60s | 审计报告记录关键控件可达与响应式证据 |

> 质量画像：`changeClasses=["deterministic","product"]`、`riskLevel="medium"`、`vcShipVersion="v7"`、`uiScope="touch"`（UI-1）；无 knowledge / judgment（judgment 校准另立契约，见非目标 6）。
> 测试六规则落点：真实入口 AC-4/AC-5/OC-1；负例对照见上表；旧数据/边界见 §4 场景；独立用例 OC-1（fresh-agent）；反 Goodhart（不以测试数/构建绿当结果，OC-1 走查为准）；失败即停（core 未过不进阶段门）。

## 2. 模块清单（L1）

| 模块 name | 职责一句话 | 标准卡 | requiredVerification 落点 | 依赖 | 消费方 | 复用来源 | 三判据 |
|---|---|---|---|---|---|---|---|
| `firstcall-domain` | 首轮沟通领域：材料与要点快照存储、20 点模板常量、prompt、LLM 输出对齐（模板+来源）、HTTP 接口、事件 | `web-crud`（偏离：FastAPI+Vue 既有栈） | 单测→testLayers L1；route 测试→L1 API 用例；关键旅程 E2E→AC-5；首次使用→OC-1 | `case` scope/event、`resume` 模型、`LLMClient` | `firstcall-ui`、`verify_firstcall_flow.sh`、`mock_llm_gateway` | 复用 `callprep` 落库模式 + `diagnosis` 对齐模式 + `CaseDownstreamCRUD` | ✅单一能力 ✅一会话 ✅依赖可 mock |
| `firstcall-mock-gateway` | 本地验收专用假 LLM 网关首轮场景 + 隔离金路径脚本 + 交付文档 | 不适用（验收工具，非产品代码） | 脚本断言（AC-5）+ 文档走查（OC-1） | `scripts/mock_llm_gateway.py`、隔离 SQLite 后端 | 执行者/独立走查者 | 复用既有假网关分流与验证脚本范式 | ✅ ✅ ✅ |
| `firstcall-ui` | 案件详情页「首轮沟通」一级视图：材料录入/删除、生成、20 点展示与判定编辑保存、话术展示 | `ui-web`（UI-1 touch；偏离：Vue3+ElementPlus+Vitest，无 Playwright，不新增依赖） | 组件契约测试→L1 vitest；390/1440→DOM/class 审计；首次使用→OC-1 | `case/detail.vue`、`firstcall` API | 顾问（案件详情页） | 复用既有 detail.vue 页签/样式/API 封装范式 | ✅ ✅ ✅ |

拆分维度：按领域纵切（后端领域 / 本地验收工具 / 前端视图）；不按技术层拆。模块库检索（`search_modules`）未命中可复用模块（命中仅为 vc-ymode 自身模块）。

### 复用清单（检索 → 决策）

| origin | targetKind | targetId | 命中标题 | decision | convertedTo / reason | consumer |
|---|---|---|---|---|---|---|
| 复盘 | lesson | 195 | 关键断言要做临时副本破坏验证，证明测试真的会转红 | applied | AC-1 / AC-4 / AC-5 破坏验证 | 任务 35/36/37/38 |
| 复盘 | lesson | 238 | 验收由实现者自写自跑且不绑定发布门…done≠accepted | applied | OC-1 独立走查 + release:check + submit_stage_gate | 任务 36/38 |
| 开发中 | lesson | 235 | 独立走查用隔离临时库 + 只读文档的 fresh 子会话 | applied | OC-1 独立走查协议（隔离临时库 + 独立端口 + fresh_agent） | 任务 36/38 |
| 复盘 | lesson | 25 | 编号与计数写死在正文，必然随台账增长漂移 | applied | 交付文档/遗留债条目用章节锚 | 任务 36/38 |
| 复盘 | lesson | 23 | 资产复用次数全 0 不是资产不好，是没有「不查它就过不了」的地方 | rejected | 复用触发点由 vc-ship create_task reuse[] 强制，无需另建交接字段 | — |
| 调研 | lesson | 268 | 调研：产品发现框架补强结果契约的『谁/时刻/进展/非目标』（有案例，S，consumer=vc-design 对齐四问与非目标段） | applied | 设计 §1 四问/Bound/非目标 + AC-2 | 设计文档 §1 |
| 调研 | lesson | 270 | 调研：设计知识数据化要有 provenance 与新鲜度策略（有案例，S，consumer=外置数据先落 provenance 约定） | applied | AC-2 facts 带 source_type/source_ref/credibility，无来源标待核实 | 任务 35 |
| 调研 | lesson | 265 | 调研：反 AI-slop 设计质量门：硬约束分层 + 确定性检测（有案例，S） | applied | AC-6 可静态判定的 UI 规则写进组件测试 | 任务 37 |
| 调研 | lesson | 266 | 调研：设计评审要可操作：severity + approval bar（有案例，S） | applied | AC-6 审计报告每条 finding 带 severity 与通过门槛 | 任务 37 |
| 调研 | lesson | 269 | 调研：技能评测方法：routing + tasks + 盲评 + unseen（有案例，S） | rejected | 面向技能包评测；本任务验收对象是产品流程走查，不适用 | — |
| 拆解 | lesson | 259 | 拆解：interface-design｜产品界面设计规则（工作台/后台） | applied | AC-4 复用既有控件/样式，不手写新设计体系 | 任务 37 |
| 复盘 | asset | 20 | 验证命令不接管道：退出码会被 tail 吞掉 | applied | AC-1/AC-5 验证命令直接取退出码 | 任务 35/36 |

### 模块卡：首轮沟通领域（name: `firstcall-domain`）

- **scene**：顾问在案件详情页准备首轮深度电话时，为某个案件维护网搜/内线材料并生成/确认首轮沟通要点。
- **contract**：
  - 输入：
    - `POST /coach/first-call/materials`：`{case_id, source_type(web_person|web_company|market|internal|other), title, url?, content, credibility?(高|中|低), collected_at?}`
    - `GET /coach/first-call/materials?case_id=`；`DELETE /coach/first-call/materials/{id}`
    - `POST /coach/first-call/generate`：`{case_id}`
    - `GET /coach/first-call/briefs?case_id=`（列表，版本倒序）；`GET /coach/first-call/briefs/{id}`
    - `PATCH /coach/first-call/briefs/{id}`：`{point_updates:[{key, verdict(命中|排除|待确认), strength(强|中|弱|""), evidence}], confirm?: bool}`
  - 输出：材料行；`FirstCallBriefOutSchema`（含 `brief` 解析对象：candidate_snapshot / career_problem_type / facts / entry_points / motivations[10] / resistances[10] / closing_checks[4] / notice_points / script）。
  - 错误：无材料（无已解析简历且无任何网搜材料）→ 4xx；案件不可见 → 4xx；模型输出不合模板/未知 key/缺 key → 502 可读中文；未知 brief → 404/4xx；非法 point key/verdict/strength → 4xx。
  - 不变量：`motivations` 恒为模板 10 点（key=M1..M10）；`resistances` 恒为模板 10 点（key=R1..R10）；每条 fact 的 `source_id` ∈ 输入来源白名单；每条要点的 `basis_fact_ids` ⊆ facts.id，否则 `basis_status="待核实"` 且 `basis_fact_ids=[]`；AI 生成后所有点初始 `verdict="待确认"`、`strength=""`、`evidence=""`；`version` 同案件严格递增；事件载荷只含 `brief_id,version`。
- **files**：`backend/app/plugin/module_coach/firstcall/{__init__,constants,schema,prompt,model,crud,service,controller}.py`；迁移 `backend/app/alembic/versions/*firstcall*`；`backend/app/plugin/module_coach/case/event_service.py`（登记事件类型）；`backend/tests/test_coach_firstcall.py`、`backend/tests/test_coach_firstcall_prompt.py`。
- **depends / consumers**：依赖 `case/scope.py`、`case/event_service.py`、`diagnosis/scope.py`、`resume/model.py`、`llm/client.py`；消费方为 `firstcall-ui` 与 `scripts/verify_firstcall_flow.sh`。
- **useWhen / avoidWhen**：首轮电话前准备时用；已进入多轮沟通/需要基于诊断报告生成轮次提纲时用既有 `callprep`（不要混用）。
- **standardCard**：`web-crud`（偏离：FastAPI+Vue 既有栈，不引 Next.js/Drizzle）；requiredVerification 落到 testLayers：单测→L1 pytest；route 测试→L1 API 用例；关键旅程 E2E→AC-5；首次使用→OC-1。
- **testLayers**：L1 模块契约（pytest：prompt/对齐/可见性/API/持久化）；L2 联调（mock LLM 替身经 LLMClient 走 `chat_json`）；L3 场景 E2E（`verify_firstcall_flow.sh` 真 HTTP）；L3.5 真实任务走查（OC-1，fresh-agent）。
- **acceptance**：AC-1、AC-2、AC-3；OC-1。
- **failureMode**：LLM 调用失败/结构不合 → 502 可读错误且不落库；输入缺料 → 4xx 提示先上传简历或录网搜材料；DB 写后事件失败 → 事务回滚（同 session 事务）；可见性不通过 → 4xx 且无行写入。

### 模块卡：本地验收网关与金路径（name: `firstcall-mock-gateway`）

- **scene**：本地/CI 无真实模型网关时，跑通首轮沟通的完整 HTTP 链路并被独立走查者按文档执行。
- **contract**：
  - `scripts/mock_llm_gateway.py` 新增首轮场景分流：识别提示词中的 `candidate_snapshot` / `entry_points` / `structured_pitch` 标记（**必须先于提纲/诊断判定**），返回符合 `FirstCallBriefOut` 的合法 JSON（按提示词中的材料 S 编号与 20 点 key 生成）。
  - `scripts/verify_firstcall_flow.sh`：隔离临时目录 + 随机/可配端口起假网关与 SQLite 后端 → 登录取 token → 建案 → 录网搜材料 → 生成 → 断言 10 动力+10 阻力+话术 → PATCH 判定 → 重读一致 → 退出码 0；`trap` 清理进程。
  - 文档 `docs/firstcall/使用与验收.md`：隔离启动命令、公开接口说明、独立走查步骤。
- **files**：`scripts/mock_llm_gateway.py`；`scripts/verify_firstcall_flow.sh`；`docs/firstcall/使用与验收.md`。
- **depends / consumers**：依赖 `firstcall-domain` 接口；消费方为作者 E2E 与 fresh-agent 走查。
- **useWhen / avoidWhen**：仅本地验收；**绝不进生产**（脚本文件头声明）。
- **standardCard**：不适用（本地验收工具，非产品代码）。
- **testLayers**：L3 E2E（脚本自身）；被 OC-1 走查复用。
- **acceptance**：AC-5；OC-1 的环境入口。
- **failureMode**：端口占用/启动失败 → 明确报错并清理；网关非预期场景分流 → 脚本断言失败退出非 0。

### 模块卡：首轮沟通视图（name: `firstcall-ui`）

- **scene**：顾问在案件详情页切到「首轮沟通」页签，录材料、生成、按 10+10 点逐项审阅与回填判定。
- **contract**：
  - 新文件 `frontend/web/src/api/module_coach/firstcall.ts`：`listMaterials/addMaterial/deleteMaterial/generateBrief/listBriefs/getBrief/updateBrief`（`/coach/first-call`）。
  - 组件 `FirstCallPanel.vue`（props: `caseId`）：材料区（表单 + 列表 + 删除）；生成按钮（loading/error/empty）；要点区（速览/职业问题/事实表/切入点/20 点 + 每点判定&强度&原话证据输入/必确认四项/注意点）；话术区；底部「保存判定」「确认定稿」。
  - `detail.vue`：`CaseView` 增加 `"firstcall"`，`VIEW_TABS` 增加「首轮沟通」；切到该页签挂 `<FirstCallPanel :case-id="caseId" />`。
  - 错误：接口失败展示可读错误文案；无要点时展示空态引导（先录材料或生成）。
- **files**：`frontend/web/src/api/module_coach/firstcall.ts`；`frontend/web/src/views/module_coach/case/components/FirstCallPanel.vue`；`frontend/web/src/views/module_coach/case/detail.vue`；`frontend/web/src/__tests__/module-coach-case-firstcall.spec.ts`；`docs/reviews/2026-12-26-firstcall-ui-audit.md`。
- **depends / consumers**：依赖既有 `@utils` request、Element Plus 消息提示、detail.vue 页签。
- **useWhen / avoidWhen**：案件详情首轮准备；不要在轮次视图里重复实现（轮次提纲是 `callprep`）。
- **standardCard**：`ui-web`（UI-1 touch，偏离：Vue3 + Element Plus + Vitest，无 Playwright，不新增依赖）；requiredVerification 落到：组件契约测试（vitest）；390/1440 审计（DOM 结构 + 响应式 class 审计报告）；首次使用走查（OC-1）。
- **testLayers**：L1 vitest 组件测试；L3 UI 审计（`ui_design_audit`，artifact=审计报告）；L3.5 OC-1 走查。
- **acceptance**：AC-4、AC-6。
- **failureMode**：接口 4xx/5xx → 显示后端可读消息；保存失败 → 保留本地未保存内容并提示重试；初始无要点 → 空态 + 明确下一步。

### UI-SPEC-lite（UI-1 touch）

- **三行声明**：方向=沿用既有档案页样式与原生控件，不引入新设计体系 ｜ 文件=`FirstCallPanel.vue` + `detail.vue` 页签 + `firstcall.ts` ｜ 验收=`pnpm build` + vitest 行为/DOM 审计 + 报告 `docs/reviews/2026-12-26-firstcall-ui-audit.md`。
- **状态与响应式**：材料表单/列表/生成按钮/要点/话术/保存 均有 default/loading/error/empty/disabled；布局用 `flex flex-wrap`、`grid-cols-1`，不使用固定像素宽度，390 与 1440 可回流。
- **可及性与文案**：每个 input/select/textarea 用 `<label>` 包裹并写明标签；主按钮动词明确（「添加材料」「生成首轮深度沟通要点」「保存判定」「确认定稿」）；空态给行动指引；错误给后端原文。
- **证据计划**：`ui_design_audit`（vitest DOM/结构断言 + 源码扫描无固定宽）→ artifact `docs/reviews/2026-12-26-firstcall-ui-audit.md`；`ui-check.mjs`（Playwright 缺依赖时记录 waiver，不静默替代）。

## 3. 组件与数据流（L2）

- **后端内部组件**（`firstcall/`）：
  - `constants.py`：`MOTIVATION_POINTS`（10 项 key+name）、`RESISTANCE_POINTS`（10 项）、`CLOSING_ITEMS`（4 项）、`VERDICTS`/`STRENGTHS`、`SOURCE_TYPES`、`SOURCE_TYPE_LABELS`、`NO_RESUME_TEXT`/`NO_MATERIALS_TEXT`/`NO_JD_TEXT`、`PENDING_BASIS_TEXT="待核实"`。
  - `schema.py`：LLM 契约（`FirstCallBriefOut`：`facts/entry_points/motivations/resistances/closing_checks/notice_points/script` + `candidate_snapshot/career_problem_type/career_problem_reason/call_goal/goal_reason`）与 HTTP 出入参（`MaterialCreateSchema`、`BriefUpdateSchema`、`FirstCallBriefOutSchema` 等）。
  - `prompt.py`：`build_firstcall_prompt(case_profile, resume_text, materials, jd_text)`：显式写「先事实后判断」「无来源标待核实」「不开口推职位」「只输出 JSON」；材料按 `S1=简历`、`S2...=网搜/内线材料`、`S{n}=岗位JD` 编号；附 20 点 key+name 与 `script` 结构；缺料固定文案「暂无简历」「暂无网搜材料」「暂无岗位JD」。
  - `service.py`：`FirstCallService`：
    - `generate(case_id)`：可见性闸门 → 取材料/简历/JD/档案 → 缺料判定（无简历且无材料 → 4xx）→ 构建 prompt → `LLMClient().chat_json(...)` → `_align_to_template(out)`（校验恰好 10+10，key/顺序归一到模板，缺/多/重复 → 502）→ `_align_sources(out, source_index)`（facts 的 `source_id` 不在白名单→丢弃该 fact / 归为「其他·待核实」；`basis_fact_ids` 清洗为仅在 facts 中存在的 id，空则 `basis_status="待核实"`；依据来源的 `source_type/source_ref/credibility` 由服务端按 source_index 强制覆盖，不信模型）→ 初始 `verdict="待确认", strength="", evidence=""` → 版本递增落库 → 写事件 `firstcall.generated`。
    - `list/ get / patch / materials CRUD`：读写均走案件可见性条件（`CoachFirstCallMaterialCRUD` / `CoachFirstCallBriefCRUD` 注入 `build_case_scoped_condition`）；`patch` 校验 `point_updates` 的 key ∈ 模板 20 点、verdict ∈ 三档、strength ∈ {强,中,弱,""}；更新 `brief_json`；`confirm=true` → status=1 + `firstcall.confirmed` 事件。
  - `model.py`：`CoachFirstCallMaterialModel`（`coach_first_call_material`）、`CoachFirstCallBriefModel`（`coach_first_call_brief`）；继承 `ModelMixin, UserMixin`（带 `created_id`，否则 data_scope 失效）。
  - `crud.py`：继承 CRUDBase；下游表用案件维度条件（兜底同 `CaseDownstreamCRUD` 思路或直接注入）。
  - `controller.py`：唯一 `router`（前缀 `/first-call`），权限串复用：查询 `module_coach:case:query`、写 `module_coach:case:create`/`case:update`、详情 `case:detail`。
- **跨模块数据流**：`firstcall-ui` → HTTP `/coach/first-call/*` → `FirstCallService` → `coach_resume`（最新解析文本）/`coach_case`/`coach_first_call_material` → `LLMClient`（LLM 网关）→ `coach_first_call_brief` → 事件 `coach_case_event`。同步请求；生成不幂等（每次新版本快照，合法）；PATCH 幂等（同值重复保存结果一致）。
- **外部依赖边界**：LLM 网关（失败→502 可读错误，不落库）；DB（事务在同一 session，失败回滚）；无文件/无外网依赖。

## 4. 场景与验收（L3）

| 场景 id | 类型 | WHEN | THEN | 承接模块 | 验收断言 |
|---|---|---|---|---|---|
| S1 | 正常 | 顾问在案件详情页「首轮沟通」录 1 条网搜材料并点生成 | 返回并落库一份 brief（version 1），含 10 动力 + 10 阻力 + 切入点 + 必确认四项 + 话术；事实均带来源/可信度 | firstcall-domain + ui | OC-1、AC-1、AC-5 |
| S2 | 正常 | 顾问对 M1 填「命中/强/原话」并保存，刷新重读 | 重读一致；status 仍草稿；确认后 status=1 并写 `firstcall.confirmed` 事件 | firstcall-domain + ui | AC-1、AC-4、AC-5 |
| S3 | 正常 | 同一案件第二次点生成 | 新增 version=2 快照，旧版仍可列出，判定回填不串版本 | firstcall-domain | AC-1 |
| S4 | 异常 | 案件既无已解析简历也无任何材料，点生成 | 4xx 可读提示（先上传简历或录网搜材料），不落库、不调 LLM | firstcall-domain | AC-1、AC-2 |
| S5 | 异常 | LLM 返回 source_id 不在输入材料内 / basis_fact_ids 指向不存在事实 / 空依据 | facts 非法来源被丢弃；对应要点 `basis_status="待核实"` 且 `basis_fact_ids=[]` | firstcall-domain | AC-2 |
| S6 | 异常 | LLM 输出缺 M3 / 多 M99 / 重复 M1 | 502 可读错误「模型返回的要点不符合首轮沟通模板…」，不落库 | firstcall-domain | AC-3 |
| S7 | 异常 | LLM 网关不可达/超时 | 502/503/504 可读错误，无半成品记录 | firstcall-domain | AC-1 |
| S8 | 权限 | 顾问 B 访问顾问 A 案件的材料/要点（列表/详情/生成/PATCH/删除） | 4xx「案件不存在或无权查看…」，且不产生任何写入 | firstcall-domain | AC-1；OC-1 负例 |
| S9 | 边界 | 仅简历无网搜材料；仅网搜材料无简历；仅档案无 JD | 均可生成（缺料文案显式写进提示词）；均无材料时拒绝 | firstcall-domain | AC-2、AC-3 |
| S10 | 边界 | 材料 content 超长 / 非法 source_type / 非法 credibility | 超长被截断或拒绝（校验上限）；非法枚举 4xx | firstcall-domain | AC-1 |
| S11 | 数据一致 | PATCH 后再次生成 / 删除材料后读取旧版要点 | 旧版要点快照内容不变（历史不重算）；材料删除不影响已生成要点 | firstcall-domain | AC-1 |
| S12 | 首次使用/冷启动 | 非作者 fresh-agent 只读交付文档，在隔离临时库起服务并按步骤操作 | ≤8 步 / ≤2 分钟拿到要点并保存判定重读一致；记录摩擦/耗时 | 全模块 | OC-1 |
| S13 | UI | 1440 与 390 视口下打开「首轮沟通」页签 | 关键区块（材料、生成、20 点、话术、保存）存在；表单 label 可达；flex-wrap 可回流、无固定宽度 | firstcall-ui | AC-4、AC-6 |

**上线才暴露的问题（必答）**

| 问题 | 答案 / 落点 |
|---|---|
| 数据迁移 | 两张新表：`coach_first_call_material`、`coach_first_call_brief`；`alembic` 迁移 + 首次启动 `init_db` 建表（SQLite/PG 双兼容，无 FK、索引 case_id）；不修改既有表 |
| 配置与密钥 | 无新增配置/密钥；沿用 `LLMClient` 既有 `OPENAI_BASE_URL`/`LITELLM_BASE_URL`；假网关仅本地验收用 |
| 外部回调/重试幂等 | 无外部回调；生成不幂等 = 新版本快照（有意）；PATCH 幂等；LLM 失败不落半成品 |
| 冷启动/初始化 | 新案件无材料 → 空态引导；首次生成自动建 version 1；管理员种子菜单无需改（页签在既有详情页内，无新路由） |
| 运行中旧实例/重启 | 部署需重启后端（新代码 + 迁移）并重建前端 dist；重启后烟测 `/coach/first-call/briefs?case_id=` 与案件详情页「首轮沟通」页签 200 / 无 console error（见使用说明） |
| 权限/鉴权 | 复用 `module_coach:case:{query,detail,create,update}`；所有读写经案件可见性闸门；另一账号不可见 → 4xx |
| 数据边界（空/超长/并发） | 空：缺料 4xx / 空态；超长：material content 上限 8000 字、JD/简历进 prompt 按上限截断并标注；并发：version 取 max+1，同案件并发生成可能同版本号——以唯一约束/事务串行（SQLite 写串行；PG 用 `max+1` 重试一次） |

## 5. 13 项一致性自检

| # | 检查项 | 结果（过/缺） | 说明 |
|---|---|---|---|
| 1 | 顶层成功标准有模块承接 + 含结果型 SC | 过 | SC-0=OC-1 由三模块承接；changeClasses/riskLevel 已声明 |
| 2 | 结果契约 active（stage_target/originalRef/OC 齐全） | 过 | contracts #58 active；OC-1 字段齐全；originalRef 指向逐字稿+模板+案例 |
| 3 | 每个模块三判据 | 过 | 三模块均 ✅（见 §2 表） |
| 4 | 每个模块有接口契约 | 过 | 模块卡入参/出参/错误/不变量齐全 |
| 5 | 跨模块契约有消费方与测试 | 过 | UI/脚本消费 `/coach/first-call/*`，有 AC-4/AC-5 测试承接 |
| 6 | 每个场景有模块与验收断言 | 过 | S1–S13 均映射模块与 AC/OC |
| 7 | 场景含首次使用/冷启动 | 过 | S12 独立走查（OC-1）+ S4/S9 缺料/空态 |
| 8 | 非功能有落点 | 过 | §1 非功能四条 |
| 9 | 失败模式有降级/处理 | 过 | 各模块卡 failureMode + S6/S7/S8 |
| 10 | 选型有标准卡且 requiredVerification 落地 | 过 | 域模块 `web-crud`（偏离写明）、UI `ui-web`（UI-1，偏离写明）、脚本模块不适用 |
| 11 | 每模块有测试层级 + Acceptance Plan | 过 | §1 Acceptance Plan 覆盖 OC-1/AC-1..6；无 knowledge/judgment |
| 12 | 上线才暴露清单已答 | 过 | §4 上线清单七项已答 |
| 13 | 复用有落点 + 不跨阶段宣称 | 过 | §2 复用清单 applied→convertedTo / rejected→reason；调研命中核对 consumer/可信档/researchGrade；本轮只宣称 pilot_kit 以内措辞（未过 gate 前不写可交付） |
