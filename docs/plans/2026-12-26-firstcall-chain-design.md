---
status: current
date: 2026-12-26
stage_target: deliverable
contract_id: 62
project_id: 103
tasks: [42, 43, 44, 45, 46, 47]
---

# 设计文档：首轮深度沟通转化 5 节点链路（Django 案件主流程） · 2026-12-26

> 需求卡：把产品目标「首轮深度沟通转化（简历分析 + 网搜 + 动力/阻力分析 → 沟通要点 → 结构化话术）」做成 Django 工作台案件的主流程：每个节点是一个功能、有显式输入与结构化输出、落库并串联，下游消费上游输出，最终结果区展示沟通要点与结构化话术。
> 关联：结果契约 `contracts #62`（project 103，phase `2026-12-26-firstcall-chain`，`stage_target=deliverable`，`uiScope=surface`）；复用调研 `docs/research/2026-12-26-firstcall-chain-reuse.md`；计划 `docs/plans/2026-12-26-firstcall-chain.md`；逐字稿 `docs/双三角/资料/AI赋能猎头业务场景研讨-逐字稿-2026-12-26.md`（01:01:12–01:18:58）；模板 v1 `docs/双三角/模板-首轮深度沟通要点-v1.md`；设计契约 `django/DESIGN.md`。
> 经验/模块检索：`search_assets` 命中 285/25/26/282/299/298/297/279/33/36/19/22/35/28（决策见复用调研 §2 与任务卡 `reuse[]`）；`search_modules` 无命中（模块库未命中：首轮沟通链路 / LLM 结构化生成 / Django 工作台）。
> Route Card（code-flow）：`L3`；chain = `wheel-first → ui-design(UI-2 surface) → vc-design → writing-plans → TDD → vc-test → vc-ship stage gate → record_review`；uiScope = `surface`；executionMode = `mixed`；skipped = 自动网页搜索/Celery 后台任务/judgment 校准评测（见非目标）；stop = 不可逆 / 安全边界 / 计划外副作用 / 计划全坏。

## 1. 顶层（L0）

- **一句话需求**：在工作台案件详情主流程落地「简历分析 → 网搜 → 动力/阻力分析 → 沟通要点 → 结构化话术」5 个节点功能：每节点有显式输入快照与结构化输出、版本递增、串联（下游消费上游、上游更新后下游标记过期），每个节点用方法论/模型把输入变成输出，最终结果区给出可照着打电话的沟通要点与结构化话术。
- **谁在什么时刻用**：猎头顾问（温老师团队 / 演示账号 demo_consultant）在首次深度电话之前，每天几十通电话的快速准备；进入案件详情第一屏即看到 5 节点链路。
- **边界**：
  - 负责：5 节点领域模型/迁移与节点服务；模板 v1 常量与对齐；LLM 适配器 + 本地假模型；工作台主流程 UI（输入区/输出区/生成/材料录入/判定回填/最终结果）；原 6 步面试流程保留次级入口；隔离金路径脚本、UI 三把审计、使用与验收文档。
  - 输入来源：案件档案 + 候选人（`cases.Candidate`）+ 简历文本（`cases.Resume` 或页面粘贴）+ 顾问录入的网搜/内线材料（`FirstCallMaterial`）+ 岗位 JD（`case.jd_text`）。
  - 产出给谁：顾问本人（页面展示 + 落库重读）；下游节点消费上游输出快照。
  - 不负责：自动联网搜索/爬虫；录音/转写/复盘；候选人端/自动推荐/外发；Celery/Redis 后台任务；生产部署；删除旧 `backend/`、`frontend/`。
- **结果契约对齐**：`stage_target = deliverable`；`originalRef` = 逐字稿 01:01:12–01:18:58 首轮深度沟通段 + 模板 v1 + 案例库 01 研究员案例 + 旧栈设计 + 用户 2026-12-26 拍板。
  - 原方案阶段门对照：旧栈 contract #58 的 firstcall 试点件（pilot_kit）已完成；本 phase 在 Django 新工程把同一场景做成 5 节点链路主流程并达到**可交付**阶段门（用户本人验收 + 独立走查 + 三把 UI 审计 + 视觉评审）。
  - OC 表（contracts #62）：

| id | 角色 | 时刻 | 入口 | 输入 | 任务 | 产出 | 时限/步骤 | 验证 by |
|---|---|---|---|---|---|---|---|---|
| OC-1 | 猎头顾问（demo_consultant） | 首轮深度电话前（每天几十通） | `/cases/<id>/`（5 节点主流程）与 `/cases/<id>/first-call/` | 案件 + 候选人 + 简历文本 + 网搜/内线材料 + JD | 节点1 填/确认简历并生成简历分析 → 节点2 录材料并生成网搜事实 → 节点3 生成动力/阻力分析 → 节点4 生成沟通要点（可回填判定）→ 节点5 生成结构化话术 → 查看最终结果并重读一致 | 5 节点各有输入快照+结构化输出；下游显示上游版本；最终结果区展示沟通要点与结构化话术；无 500/模板错误 | ≤12 步、≤5 分钟 | user（+独立走查） |

- **成功标准（SC）**：
  - SC-0（结果型 / OC-1）：顾问（用户）在案件详情主流程 12 步 / 5 分钟内完成 5 节点链路的输入、生成、串联与最终结果查看，用户确认通过；fresh-agent 独立走查复验通过。
  - SC-1（工件型 / AC-1/2/3/6）：节点模型/迁移/服务/对齐/LLM 适配器/假模型测试全绿，全量 check/migrate/pytest/ruff 通过。
  - SC-2（工件型 / AC-4/AC-5）：工作台 UI 行为测试通过 + 隔离环境真实 HTTP 金路径脚本 exit 0（含权限/缺料/跳步/过期负例）。
  - SC-3（工件型 / AC-7/AC-8/AC-9/AC-10）：三把 UI 审计器报告落盘无未处理 Blocker/High + 6 视口截图视觉评审通过（用户验收）。
- **非目标 / 不做**（与契约 #62 `nonGoals` 一致）：
  1. 不做自动联网搜索/爬虫（网搜节点输入=顾问录入材料后结构化，预留适配器缝）。
  2. 不做录音/转写/通话复盘、候选人端、自动推荐、外发消息。
  3. 不宣称 AI 判断准确率/专业度（AI 只预判，判定由顾问回填；judgment 校准另立契约）。
  4. 不改旧 `backend/`、`frontend/`，不迁移旧库数据，不删除旧代码。
  5. 不接 Celery/Redis；节点生成同步请求；真实 LLM 网关仅环境变量切换。
  6. 不做生产部署/上线；不删除既有 6 步面试流程骨架（保留次级入口）。
- **约束**：Python 3.14 + Django 5.2.20 LTS + Unfold 0.113.0 + 模板/HTMX/Alpine；不新增第三方依赖（LLM HTTP 用 stdlib `urllib.request`）；SQLite（local/test）与 PostgreSQL（production）兼容；所有读写经案件可见性闸门（`_CaseAccessMixin` + `data_scope`）；PII 合规（审计/日志不写简历/原话正文，不打印模型输出）。
- **非功能**：
  - 性能：单节点生成 1 次 LLM 调用（同步）；本地假模型毫秒级；真实网关超时 `HRP_LLM_TIMEOUT`（默认 30s）。
  - 安全：所有节点/材料/判定 POST 走登录 + 案件 `assert_can_access`（越权 403 + `permission_denied` 审计）；材料删除校验归属当前案件（否则 404）；不信任模型返回的来源字段与判定字段（服务端强制覆盖/重置）。
  - 数据可靠性：节点生成先校验对齐再写库（失败不落半成品行）；`version = 同案件同节点 max+1`（唯一约束兜底）；上游重生成 → 下游最新行 `is_stale=True`；判定回填原子更新并校验 key/verdict/strength。
  - 可观测/可追溯：节点 `input_payload` 快照含实际送给模型的上游版本与输入；`upstream_refs` 记录上游 `{node,id,version}`；页面展示上游来源版本与过期提示。
- **核心差异化（innovation token）**：**节点级输入→输出链路**——每个节点都有显式输入快照与结构化输出、版本与上游引用，下游只吃上游落库输出；上游变化显式标记下游过期；来源可追溯（facts 挂 source_id，要点 `basis_fact_ids` 指不到事实即标「待核实」）+ 模板 v1 20 点完整结构 + 顾问签字判定。

### Acceptance Plan（QOS `qualityPlan`，与契约 #62 一致）

| criterionId | oracleType | method（命令/走查协议） | data | negativeControls（≥1 可失败对照） | independence | bound | passRule |
|---|---|---|---|---|---|---|---|
| OC-1 | independent_walkthrough | 用户本人在本地工作台按 5 节点主流程实操并确认；fresh-agent 只读文档（docs_only）在隔离环境独立走查；辅助脚本 `bash scripts/verify_firstcall_chain_flow.sh` | 隔离临时 SQLite + seed_demo + 假模型；合成脱敏简历/材料 | ① 上游未生成直接生成下游必须被拒且不落行 ② 缺简历节点1 / 缺材料节点2 必须 400 且无空壳 ③ 未登录/跨范围访问或 POST 必须 302/403 且无写入 | independent | ≤12 步、≤5 分钟 | 5 节点输入/输出可见并串联；最终结果区展示沟通要点+结构化话术；用户确认通过；无 500 |
| AC-1 | example | `cd django && uv run pytest -q tests/test_firstcall_chain.py` | SQLite 测试库 + FakeLLM + 合成案件 | 删串联断言必红；破坏版本递增断言必红 | self | pytest < 60s | 全部通过 |
| AC-2 | property | `cd django && uv run pytest -q tests/test_firstcall_chain_align.py` | 模板 v1 常量 + 非法模型输出 | 缺 M3/多 M99/重复 M1 被拒且不落库；非法 source_id 丢弃+来源覆盖；verdict 回写重置 | self | pytest < 60s | 全部通过 |
| AC-3 | example | `cd django && uv run pytest -q tests/test_firstcall_chain_llm.py` | Fake 网关 + env 替换 | 网关 500/超时→可读错误且无行；非 JSON→可读错误不落库；无网关配置走本地假模型 | self | pytest < 60s | 全部通过 |
| AC-4 | example | `cd django && uv run pytest -q tests/test_firstcall_chain_views.py` | test client + 合成账号/案件 + FakeLLM | 删节点 data-node 标识必红；未登录 POST 302；跨范围 403 且不写节点 | self | pytest < 60s | 全部通过 |
| AC-5 | example | `bash scripts/verify_firstcall_chain_flow.sh` | 隔离临时目录+SQLite+假网关+curl 登录 | 缺简历/缺材料 4xx 无行；跳步 4xx；重读不一致脚本非 0 | self | 脚本 < 120s | exit 0 全 PASS |
| AC-6 | example | `cd django && uv run python manage.py check && uv run python manage.py migrate --noinput && uv run python manage.py makemigrations --check --dry-run && uv run pytest -q && uv run ruff check --no-fix . && uv run ruff format --check .` | SQLite 测试库 + 合成数据 | 未使用导入 ruff 报错；改字段不迁移 check 报变化 | self | 命令 < 120s | 全部 exit 0；0 failed |
| AC-7 | ui_source_audit | `bash scripts/verify_django_ui_audit.sh source` | django 模板/CSS/静态/DESIGN.md | 固定 px 宽/裸色被标 drift；`transition: all` 被报 | self | < 30s | 报告落盘，floor 与 Blocker/High 为 0 或 waiver 有证据 |
| AC-8 | ui_design_audit | `bash scripts/verify_django_ui_audit.sh design` | 登录/首页/案件列表/案件详情（5 节点主流程）/首轮链路页快照 6 视口 | 390 横向滚动被报；input 缺 label 被报 | self | < 120s | 6 视口截图齐全，无未处理 Blocker/High |
| AC-9 | ui_mobile_audit | `bash scripts/verify_django_ui_audit.sh mobile` | 同上快照 | root font-size px/缺 viewport 被报；固定底栏无安全区被报 | self | < 120s | 报告落盘，无未处理 Blocker/High |
| AC-10 | ui_visual_review | `bash scripts/verify_django_ui_audit.sh review` + 用户本人看截图并浏览器实操确认 | `docs/reviews/2026-12-26-firstcall-chain-ui/` 6 视口截图 | 未看截图写通过判失败；缺首屏落点/accent 统计/是否通用判失败 | user | < 15 分钟 | 评审报告章节全 + 用户验收回执落盘 |

> 质量画像：`changeClasses=["deterministic","product"]`、`riskLevel="medium"`、`vcShipVersion="v8"`、`uiScope="surface"`（UI-2）；无 knowledge（模板为产品内固定方法论，不走知识库消费闭环）/无 judgment（不宣称准确率，非目标 3）。

## 2. 模块清单（L1）

| 模块 name | 职责一句话 | 标准卡 | requiredVerification 落点 | 依赖 | 消费方 | 复用来源 | 三判据 |
|---|---|---|---|---|---|---|---|
| `firstcall-chain-domain` | 5 节点模型/迁移、模板 v1 常量、提示词、对齐、LLM 适配器+假模型、节点服务（生成/串联/过期/材料/判定回填） | `web-crud`（偏离：Django + 模板/HTMX 既有栈） | 单测→AC-1/2/3；联调→AC-4/5；首次使用→OC-1 | `cases` scope、`accounts` data_scope、`audit`、`integrations.llm` | `firstcall-chain-ui`、`firstcall-chain-verify` | 旧栈 `firstcall` 模板/提示词/对齐口径（复用调研 §1）+ 新 `FirstCallNode` | ✅单一能力 ✅一会话 ✅依赖可 mock |
| `firstcall-chain-ui` | 案件详情主流程 5 节点输入/输出区、材料录入/删除、判定回填、最终结果区、原 6 步次级入口；DESIGN.md 增加链路 signature | `ui-web`（UI-2 surface；沿用 `enterprise-dense` tokens） | 行为测试→AC-4；金路径→AC-5；三把审计+视觉评审→AC-7..10 | `workbench` base 模板/CSS、`firstcall-chain-domain` | 顾问（浏览器） | 现有 `case_detail.html`/`_step_panel.html`/`workbench.css` 组件类 | ✅ ✅ ✅ |
| `firstcall-chain-verify` | 隔离金路径脚本、UI 审计包装扩展、使用与验收文档、独立走查入口 | 不适用（验收工具，非产品代码） | 脚本自身→AC-5；被 OC-1 独立走查复用 | `firstcall-chain-domain`、`firstcall-chain-ui`、假网关 | 作者/独立走查者/用户 | `verify_django_skeleton_flow.sh`、`verify_django_ui_audit.sh`、`verify_firstcall_flow.sh` 范式 | ✅ ✅ ✅ |

拆分维度：按纵切（领域服务 / 工作台 UI / 验收工具）；不按技术层拆。**模块库未命中**（`search_modules` 返回空）。

### 复用清单（检索 → 决策）

见 `docs/research/2026-12-26-firstcall-chain-reuse.md` §2 与各任务卡 `reuse[]`；applied 均带 `convertedTo`（AC/OC 编号），rejected 带 `reason`。

### 模块卡：首轮链路领域（name: `firstcall-chain-domain`）

- **scene**：顾问在案件详情主流程为某个案件逐节点准备首轮深度电话：简历分析 → 网搜 → 动力/阻力分析 → 沟通要点 → 结构化话术。
- **数据模型**（`hrp/firstcall/models.py`，迁移新增）：
  - `FirstCallNode`：`case`(FK Case, related_name=`first_call_nodes`)、`node`(choices: `resume_analysis`/`web_research`/`analysis`/`talking_points`/`script`)、`version`(PositiveSmallInteger, default 1)、`input_payload`(JSON, 显式输入快照)、`output_payload`(JSON, 结构化输出)、`upstream_refs`(JSON list, `[{node,id,version}]`)、`is_stale`(bool default False)、`stale_reason`(CharField 200 blank)、`created_by`(FK user null)、`created_at`(auto_now_add)；唯一约束 `(case, node, version)`；ordering `["-id"]`。
  - `FirstCallMaterial` 扩展：`source_type` choices 改为模板五类 `web_person` 网搜·个人 / `web_company` 网搜·公司 / `market` 市场反馈 / `internal` 内线·转介绍 / `other` 其他；新增 `credibility` choices 高/中/低 default 中。保留 `FirstCallBrief`/`FirstCallPoint` 不变。
- **接口契约（服务层，`hrp/firstcall/services.py`）**：
  - `NODE_ORDER = ["resume_analysis", "web_research", "analysis", "talking_points", "script"]`
  - `UPSTREAM = {resume_analysis: [], web_research: [], analysis: ["resume_analysis","web_research"], talking_points: ["resume_analysis","web_research","analysis"], script: ["talking_points"]}`
  - `generate_node(*, case, node, user, resume_text=None, jd_text=None) -> FirstCallNode`：
    - 节点级前置：`resume_analysis` 需非空简历文本（取表单/最新 `Resume.raw_text`），否则 `NodeError(status=400, "请先填写或上传简历文本")`；`web_research` 需 ≥1 条 `FirstCallMaterial`，否则 400「请先录入至少一条网搜/内线材料」；其余节点要求 `UPSTREAM[node]` 每个节点最新行存在且 `is_stale=False`，否则 400「请先完成上游节点：<label>」/「上游节点 <label> 已过期，请先重新生成上游」。
    - 构造输入快照 `input_payload`（显式包含本节点输入 + 上游 output 快照 + 模板清单/来源清单）；调用 `prompts.build_prompt(node, input_payload)` → `llm.chat_json` → `alignment.align_<node>(out)`（不合规 `ModelOutputError`→HTTP 502，不写行）。
    - 写库：`version = max(version for case+node)+1`；`upstream_refs` 记录上游 `{node,id,version}`；该行 `is_stale=False`；同时把 `NODE_ORDER` 中其下游（传递闭包）最新行标记 `is_stale=True`, `stale_reason=f"上游 {label} 已更新到 v{version}"`。
  - `add_material(*, case, user, source_type, title, content, url="", credibility="中") -> FirstCallMaterial`：校验 type/credibility 枚举、title/content 非空、长度上限（title 128，content 8000）。
  - `delete_material(*, case, material_id) -> None`：仅允许删当前案件的材料（否则 `NodeError(404)`）。
  - `update_talking_points(*, case, updates: dict) -> FirstCallNode`：取最新 `talking_points` 节点；校验 `updates` key ∈ M1..M10/R1..R10、`verdict` ∈ 命中/排除/待确认、`strength` ∈ 强/中/弱/""；写回该节点 `output_payload` 对应点（原地，不新建版本）；非法 → 400。
  - `chain_state(case) -> dict`：返回每节点最新行、状态（`missing`/`ready`/`generated`/`stale`）、`ready`(上游齐全且非 stale)、`latest`、`upstream_labels`；供模板渲染。
- **对齐口径（`hrp/firstcall/alignment.py`，lesson 285）**：
  - `align_resume_analysis(out)`：`candidate_snapshot` 非空；`career_problem_type` ∈ `CAREER_PROBLEM_TYPES`（否则归「其他」）；`call_goal` ∈ `CALL_GOALS`（否则「边聊边判断」）；`facts` 清洗：非空 content，`id` 服务端重编号 `R1..Rn`，`source="简历"`；`notice_points` list[str]。
  - `align_web_research(out, materials)`：`facts` 的 `source_id` 必须 ∈ 输入材料白名单（`S1..Sn`）；非法来源丢弃；`source_type/title/url/credibility` 由服务端按材料强制覆盖；`id` 服务端重编号 `W1..Wn`；`content` 非空；`value` 字符串。
  - `align_analysis(out, valid_fact_ids)`：`motivations` 恰为 M1..M10（缺/多/重复/未知 → `ModelOutputError`），`resistances` 恰为 R1..R10；`name` 由模板覆盖；`basis_fact_ids` 清洗为仅存在于 `valid_fact_ids` 的 id，空则 `basis_status="待核实"` 否则 `"有依据"`；`entry_points` 1–3 条，`priority` 1..3，`basis_fact_ids` 同上清洗，`script` 非空；`notice_points` list[str]；`prediction/light_question/deep_question/hit_signal/leverage/elimination` 字符串；所有点 `verdict="待确认"`, `strength=""`, `evidence=""`。
  - `align_talking_points(out, valid_fact_ids)`：同 M1..M10 + R1..R10 强制；`closing_checks` 恰为 C1..C4（name 模板覆盖，question 非空）；`entry_points` 1–3；`candidate_snapshot`/`career_problem_type`/`call_goal` 归一到枚举；`notice_points` list[str]；所有点 `verdict="待确认"`, `strength=""`, `evidence=""`（模型回写被重置）。
  - `align_script(out, valid_point_keys)`：必须含 `opening_30s/entry/transition/closing_next_step/structured_pitch` 非空字符串；`motivation_probes` list[{key ∈ M1..M10, probe 非空}]；`resistance_reframes` list[{key ∈ R1..R10, reframe 非空}]；`objection_handling` list[{candidate_says,response} 非空]；未知 key 丢弃；核心字段缺失/空 → `ModelOutputError`。
- **LLM 适配器（`hrp/integrations/llm.py`）**：
  - `class LLMError(Exception)`（网关失败/超时/非 JSON/结构非 dict）；`class ModelOutputError(LLMError)`（模型输出不合模板）。
  - `class FakeLLMClient`：解析 user prompt 中 `NODE_KEY:` 与 `INPUT_JSON:`，按节点从输入确定性构造合法输出（不联网、可重复；标注「本地假模型」）。
  - `class OpenAICompatibleClient`：POST `{HRP_LLM_BASE_URL}/chat/completions`（`Authorization: Bearer $HRP_LLM_API_KEY` 若有；body: model=`HRP_LLM_MODEL` 默认 `hrp-local`、messages=[system,user]、temperature 0；timeout `HRP_LLM_TIMEOUT` 默认 30）；解析 `choices[0].message.content` JSON（剥 ``` 围栏），非 dict/解析失败 → `LLMError`；HTTP 5xx/超时/连接失败 → `LLMError` 中文消息，不泄露响应中的敏感内容。
  - `get_llm_client()`：`HRP_LLM_BASE_URL` 非空 → `OpenAICompatibleClient`；否则 `FakeLLMClient`（本地默认）。测试可 monkeypatch/override env。
- **提示词（`hrp/firstcall/prompts.py`）**：每个节点 system 写清方法论（先事实后判断、不开口推职位、无来源标待核实、只输出 JSON）；user 末尾固定 `NODE_KEY: <node>` 与 `INPUT_JSON: <json>`；含模板清单（20 点 key+name、C1–C4、枚举、来源列表、事实列表）；缺料写固定文案。
- **files**：`hrp/firstcall/{constants,prompts,alignment,services}.py`、`hrp/firstcall/models.py`、`hrp/firstcall/migrations/*`、`hrp/firstcall/admin.py`（注册 FirstCallNode）、`hrp/integrations/llm.py`、`tests/test_firstcall_chain*.py`、`scripts/mock_llm_gateway.py`（扩展 chain 场景）。
- **depends / consumers**：依赖 `cases`（Case/Candidate/Resume）、`accounts.services.assert_can_access`、`audit`；消费方为 UI 与验收脚本。
- **useWhen / avoidWhen**：首轮深度电话前用本链路；面试中/后轮次用既有 6 步（诊断/提纲/沟通/判定/反馈），不混用。
- **standardCard**：`web-crud`（偏离：Django 模板/HTMX，不引 SPA）；requiredVerification 落点：单测→AC-1/2/3；路由/视图→AC-4；关键旅程 E2E→AC-5；首次使用→OC-1。
- **testLayers**：L1 模块契约（pytest：对齐/服务/模型/LLM 适配器）；L2 联调（FakeLLM + mock 网关真实 HTTP）；L3 场景 E2E（隔离金路径脚本）；L3.5 真实任务走查（OC-1：用户 + fresh-agent）。
- **acceptance**：AC-1、AC-2、AC-3、AC-6。
- **failureMode**：缺料/缺上游/上游过期 → 400 可读中文且不落行；LLM 失败/非 JSON → 502 可读错误且不落半成品；模型输出不合模板 → 502 且不落库；越权 → 403 + 审计；上游更新 → 下游 stale 标记（旧输出仍可查看但带过期提示）。

### 模块卡：首轮链路工作台 UI（name: `firstcall-chain-ui`）

- **scene**：顾问打开案件详情 `/cases/<pk>/`，第一屏看到 5 节点链路：逐节点填输入/看输出/点生成，最终结果区看沟通要点与结构化话术；需要时点「面试流程（6 步）」次级入口。
- **contract**：
  - 路由：`/cases/<pk>/`（主流程：`_firstcall_chain.html` + 最终结果区 + 6 步次级入口链接）；`/cases/<pk>/first-call/`（同一链路的聚焦页，复用同一模板片段）；`/cases/<pk>/interview/`（原 6 步 rail + `_step_panel.html`，HTMX 仍走 `/htmx/cases/<pk>/step/<step>/`）。
  - 动作（POST + CSRF，成功 PRG 重定向到 `/cases/<pk>/#node-<key>`，失败按错误码重渲染并显示可读错误横幅）：
    - `POST /cases/<pk>/first-call/nodes/<node>/generate/`（表单：`resume_text`、`jd_text` 仅 resume_analysis 用；其余节点无字段或仅触发）
    - `POST /cases/<pk>/first-call/materials/add/`（`source_type,title,url,content,credibility`）
    - `POST /cases/<pk>/first-call/materials/<material_id>/delete/`
    - `POST /cases/<pk>/first-call/talking-points/judgments/`（`judgment-<key>-verdict`、`judgment-<key>-strength`、`judgment-<key>-evidence`）
  - 错误：未登录 302 `/login/`；案件不存在 404；跨范围 403（写 `permission_denied` 审计，不写节点）；服务层 `NodeError(400/404/502)` 用对应 HTTP 状态渲染错误横幅。
  - 每个节点区块有 `data-node="<key>"`（`resume_analysis/web_research/analysis/talking_points/script`），并含：`data-node-status="missing|ready|generated|stale"`、上游来源列表（`data-upstream="<node>"`）、输入区（`data-node-input`）、输出区（`data-node-output`）、动作按钮。
  - 最终结果区：`data-final-result`，当 script 最新行存在时展示结构化话术各段 + 沟通要点摘要（速览/职业问题/通话目标/切入点/命中动力与阻力/必确认四项/注意点）；script 为 stale 时显示过期提示；缺失时显示空态引导。
- **files**：`hrp/workbench/views.py`、`hrp/workbench/urls.py`、`hrp/workbench/templates/workbench/{case_detail,first_call,_firstcall_chain,_firstcall_node,_firstcall_material,interview}.html`（新增片段/模板）、`hrp/static/workbench/css/workbench.css`、`django/DESIGN.md`、`tests/test_firstcall_chain_views.py`、`tests/test_workbench_skeleton.py`（更新）、`tests/test_render_ui_snapshots.py`。
- **depends / consumers**：依赖 `workbench` base 模板/CSS、`firstcall-chain-domain`。
- **standardCard**：`ui-web`（UI-2 surface；沿用既有 `enterprise-dense`、tokens.css、组件类 panel/field/btn/badge/table/steps，不引新设计体系）；requiredVerification 落到：UI 行为测试（AC-4）、三把审计器（AC-7/8/9）、视觉评审（AC-10）、独立走查（OC-1）。
- **testLayers**：L1 视图测试（pytest test client）；L2 渲染快照（render_ui_snapshots）；L3 UI 审计（source/design/mobile + 视觉评审）。
- **acceptance**：AC-4、AC-7、AC-8、AC-9、AC-10。
- **failureMode**：服务层错误 → 错误横幅 + 保留当前页输入；无上游 → 节点状态「待上游」+ 禁用/提示；过期 → 过期徽标与重新生成按钮；空态给出下一步动作。

### 模块卡：验收工具与文档（name: `firstcall-chain-verify`）

- **scene**：本地/隔离环境无真实模型网关时跑通 5 节点链路并被独立走查者/用户按文档执行。
- **contract**：
  - `scripts/verify_firstcall_chain_flow.sh`：隔离临时目录 + 临时 SQLite（migrate + seed_demo）+ 启动 `scripts/mock_llm_gateway.py`（chain 场景）+ 设置 `HRP_LLM_BASE_URL` 走真实 HTTP 适配器 + runserver 随机端口 + 真实登录（CSRF）；步骤：缺简历生成节点1（400 无行）→ 缺材料生成节点2（400 无行）→ 跳过上游生成节点3（400）→ 节点1 生成（200 重读含速览/facts）→ 节点2 加材料并生成（facts 来源覆盖）→ 节点3 生成（M1–M10/R1–R10/切入点，判定待确认）→ 节点4 生成（10+10+C1–C4，回填 M1 命中/强）→ 节点5 生成（话术字段，含命中/排除语义）→ 最终结果重读一致 → 重新生成节点 1 后节点 3/4/5 标记过期 → 跨范围账号访问 403 且不写行 → 退出码 0；trap 清理。
  - `scripts/mock_llm_gateway.py` 扩展：检测 `NODE_KEY:` 与 `INPUT_JSON:` 返回 5 节点合法 JSON（先于其它场景判定）。
  - `scripts/verify_django_ui_audit.sh`：支持 env `UI_AUDIT_PREFIX`（默认 `2026-12-26-django-rebuild` 保持兼容）、`UI_AUDIT_PAGES`（默认旧 4 页；新前缀用 `login home case_list case_detail first_call`）、`UI_SNAPSHOT_WITH_CHAIN=1`（传给 `render_ui_snapshots --with-chain`）；test settings 渲染（lesson 298）。
  - `render_ui_snapshots`：新增 `first_call` 页；`--with-chain` 时先以 FakeLLM 为首个可见案件生成 5 节点（幂等：已存在最新非 stale 则跳过）。
  - `verify_django_skeleton_flow.sh`：更新为检查 `/cases/<id>/` 5 节点标识 `data-node` 与 `/cases/<id>/interview/` 6 步 rail + HTMX 片段 + `/cases/<id>/first-call/` 链路。
  - `docs/firstcall-chain/使用与验收.md`：隔离启动、5 节点 IO 契约、负例、独立走查 8–12 步。
- **files**：`scripts/verify_firstcall_chain_flow.sh`、`scripts/mock_llm_gateway.py`、`scripts/verify_django_ui_audit.sh`、`scripts/verify_django_skeleton_flow.sh`、`django/hrp/workbench/management/commands/render_ui_snapshots.py`、`docs/firstcall-chain/使用与验收.md`。
- **standardCard**：不适用（验收工具，非产品代码）。
- **acceptance**：AC-5；OC-1 的环境入口。
- **failureMode**：端口占用/启动失败 → 明确报错并清理；断言失败退出非 0。

### UI-SPEC（UI-2 surface）

- **三行声明**：方向 = 沿用既有 `enterprise-dense`（tokens.css 唯一来源）+ 把「5 节点链路」做成新的 signature（主流程第一屏可见，节点状态/上游引用/输出结构化）；文件 = `workbench/{case_detail,first_call,interview}.html` + `_firstcall_chain.html` 等片段 + `workbench.css` + `DESIGN.md`；验收 = pytest 视图测试 + `verify_django_ui_audit.sh all`（source/design/mobile）+ 6 视口视觉评审（用户）+ `verify_firstcall_chain_flow.sh`。
- **页面结构（1440 首屏）**：面包屑 → 案件标题/元信息（code、owner、stage）→ 链路总览横条（5 个节点 chip：序号/标签/状态徽标/上游箭头，`data-node`；当前可做节点高亮）→ 最终结果区（若 script 已生成）→ 5 个节点面板（每面板：标题+状态+上游来源；左输入区 / 右输出区，窄屏上下堆叠）→ 次级入口「面试流程（6 步）」链接。移动端 ≤768px 单列回流，无横向滚动（表格包 `.table-wrap`）。
- **首屏落点 / 唯一大时刻 / accent**：首屏落点 = 页面标题 + 5 节点链路横条；唯一大时刻 = 5 节点链路状态横条（当前可做节点 accent 高亮）；每屏 accent 元素 ≤2（主按钮 + 当前节点标记），其余用中性 token。
- **状态覆盖**：每节点 `missing`（空态 + 下一步动作，虚线边框） / `ready`（上游就绪可生成） / `generated`（输出可见） / `stale`（过期提示条 `placeholder-note` + 建议重新生成）；表单 default/hover/focus-visible/disabled；错误横幅 `.form-errors`；loading 无需异步（表单提交整页）。
- **可及性与文案**：所有 input/select/textarea 用 `<label for>`；按钮动词明确（「生成简历分析」「添加网搜材料」「保存判定」「生成结构化话术」）；状态不只靠颜色（徽标文字：未生成/待上游/已生成/已过期）；触控目标 ≥ `--control-min-size`；`aria-current="step"` 标当前节点；空态给下一步指引。
- **响应式与 token 纪律**：只读 `var(--…)` token，不写裸色/裸 px 字号/裸圆角/裸时长；无固定像素宽度；不使用 `transition: all`；`min-inline-size: 0`、`flex-wrap`、`max-inline-size`；390 视口 `scrollWidth ≤ innerWidth + 1`。
- **量测（Measure）**：① 1440 下 5 节点链路横条同排可见（`data-node` ×5 且 chip 边界不重叠）；② 390 下无横向滚动（design-audit 0 high）；③ 每个节点区块同时含输入/输出区与按钮（DOM 断言）；④ ui-source-audit floor 0 high/0 blocker；⑤ mobile-audit 0 high/critical/blocker；⑥ 截图 6 视口齐全并被 user 视觉评审确认。
- **证据计划**：`ui_source_audit`（AC-7）→ `docs/reviews/2026-12-26-firstcall-chain-ui-source.md`；`ui_design_audit`（AC-8）→ `docs/reviews/2026-12-26-firstcall-chain-ui/*`；`ui_mobile_audit`（AC-9）→ `docs/reviews/2026-12-26-firstcall-chain-mobile/*`；`ui_visual_review`（AC-10，independence=user）→ `docs/reviews/2026-12-26-firstcall-chain-ui-review.md` + `...-ui-rubric.json` + 用户验收回执。

## 3. 组件与数据流（L2）

- **请求流**：浏览器表单 POST → `workbench.views`（`_CaseAccessMixin.get_case`：404 / `assert_can_access` 403+审计）→ `firstcall.services`（前置校验/输入快照/上游收集）→ `prompts.build_prompt` → `integrations.llm.chat_json`（Fake 或 OpenAI 兼容 HTTP）→ `alignment.align_*` → 事务写 `FirstCallNode`（版本+1）+ 下游标 stale → PRG 重定向 `/cases/<pk>/#node-<key>`。
- **数据流（串联）**：
  - 节点 1 输入：`resume_text`（表单/最新 `Resume.raw_text`）+ `case.jd_text` + 候选人基本信息；输出：`candidate_snapshot, career_problem_type, career_problem_reason, call_goal, goal_reason, facts[R*], notice_points[]`。
  - 节点 2 输入：候选人基本信息 + `FirstCallMaterial` 列表（`S1..Sn`）；输出：`facts[W*]`（带 source_id/source_type/title/url/content/value/credibility）。
  - 节点 3 输入：节点 1 + 节点 2 最新输出（合并 facts `R*/W*` 作白名单）；输出：`entry_points[1..3], motivations[M1..M10], resistances[R1..R10], notice_points[]`。
  - 节点 4 输入：节点 1 + 节点 2 + 节点 3 最新输出；输出：`candidate_snapshot, career_problem_type, career_problem_reason, call_goal, goal_reason, entry_points[1..3], motivations[10], resistances[10], closing_checks[4], notice_points[]`（点含 `verdict/strength/evidence`，初始/重置为待确认/空）。
  - 节点 5 输入：节点 4 最新输出（含最新判定）；输出：`opening_30s, entry, transition, motivation_probes[], resistance_reframes[], objection_handling[], closing_next_step, structured_pitch`。
  - 过期传播：`DEPENDENTS = {resume_analysis: [analysis, talking_points, script], web_research: [analysis, talking_points, script], analysis: [talking_points, script], talking_points: [script], script: []}`（或由 UPSTREAM 反推）。
- **外部依赖边界**：LLM 网关（默认 Fake；真实网关 env 配置；失败 502 不落库）；DB（事务内写节点+标 stale；SQLite 串行 / PG 用 max+1+唯一约束，冲突可重试一次）；无文件/无外网依赖。
- **现有模块改动**：`hrp/integrations/llm.py`（新增）、`hrp/firstcall/*`（新增/扩展）、`hrp/workbench/*`（主流程/次级入口）、`seed_demo`（给 demo 案件 1 加一条合成简历文本，幂等；不预置材料）、`tests/test_workbench_skeleton.py`（6 步移到 `/interview/`）、`tests/test_domain_models.py`（FirstCallMaterial 来源枚举/credibility/FirstCallNode 断言）。

## 4. 场景与验收（L3）

| 场景 id | 类型 | WHEN | THEN | 承接模块 | 验收断言 |
|---|---|---|---|---|---|
| S1 | 正常 | 顾问打开案件主流程，节点1 有简历文本 → 点生成 | 落库 `resume_analysis` v1，输入快照含简历文本，输出含速览/职业问题/通话目标/事实 R*；页面重读可见 | domain+ui | OC-1、AC-1、AC-4、AC-5 |
| S2 | 正常 | 节点2 录入 1 条网搜材料并生成 | 落库 `web_research` v1，facts 来源/可信度按输入覆盖，source_id ∈ S1..Sn | domain+ui | AC-2、AC-5 |
| S3 | 正常 | 节点3 生成（节点1+2 已生成） | 落库 `analysis` v1，恰 10 动力 M1–M10 + 10 阻力 R1–R10 + 切入点 1–3，判定全待确认，upstream_refs 指向节点1/2 版本 | domain+ui | AC-1、AC-2 |
| S4 | 正常 | 节点4 生成 → 回填 M1 命中/强/原话 → 节点5 生成 | 节点4 落库 10+10+C1–C4；判定保存后重读一致；节点5 输出话术各段；最终结果区展示 | domain+ui | OC-1、AC-4、AC-5 |
| S5 | 正常 | 节点1 重新生成（v2） | 节点1 v2 落库；节点3/4/5 最新行 `is_stale=True` + 原因；重新生成节点3 前被拒 400；重新生成后链条恢复 | domain+ui | AC-1、AC-5 |
| S6 | 异常 | 无简历文本生成节点1 / 无材料生成节点2 | 400 可读提示；不写节点行；不调 LLM | domain | AC-1、AC-2、AC-5 |
| S7 | 异常 | 跳过上游直接生成节点3/4/5，或上游 stale | 400 可读提示（请先完成/重新生成上游）；不写行 | domain | AC-1、AC-5 |
| S8 | 异常 | 模型输出缺 M3 / 多 M99 / 重复 M1 / 非 JSON / 缺话术字段 | 502 可读错误；不落库；不产生半成品版本 | domain | AC-2、AC-3 |
| S9 | 异常 | LLM 网关 500/超时 | 502 可读错误；不落行；Fake/真实适配器切换互不影响 | domain | AC-3 |
| S10 | 权限 | 未登录访问 `/cases/<pk>/`、`/first-call/`、POST 生成 | 302 到 `/login/`；无写入 | ui | AC-4、AC-5 |
| S11 | 权限 | demo_consultant(scope=1) 访问他组案件链路或 POST 生成/删材料 | 403；`permission_denied` 审计存在；无节点/材料写入 | ui+domain | AC-4、AC-5 |
| S12 | 边界 | 仅简历无材料（节点1 可生成，节点2 拒绝）；删除材料后节点2 旧输出仍可读；再生成节点2 返回剩余材料事实 | domain | AC-1、AC-2 |
| S13 | 数据一致 | 节点版本严格递增；`upstream_refs` 记录上游 id+version；判定回填不改版本号；重复保存幂等 | domain | AC-1 |
| S14 | 首次使用/冷启动 | fresh-agent 只读交付文档在隔离环境按步骤走 5 节点链路 | ≤12 步 / ≤5 分钟拿到最终结果；记录摩擦 | 全模块 | OC-1 |
| S15 | UI | 1440/390 视口打开案件主流程与首轮链路页 | 5 节点区块/输入输出/最终结果/次级入口齐全；label 可达；390 无横向滚动 | ui | AC-4、AC-8、AC-9、AC-10 |

**上线才暴露的问题（必答）**

| 问题 | 答案 / 落点 |
|---|---|
| 数据迁移 | 新增 `firstcall_firstcallnode` 表；`firstcall_firstcallmaterial` 加 `credibility` 并改 source_type choices；迁移文件入库，`makemigrations --check` 守门 |
| 配置与密钥 | 默认本地 FakeLLM 无需密钥；真实网关用 `HRP_LLM_BASE_URL/HRP_LLM_API_KEY/HRP_LLM_MODEL/HRP_LLM_TIMEOUT` 环境变量；密钥不入库/不入日志/不回显 |
| 外部回调/重试幂等 | 无回调；生成不幂等=新版本（有意）；判定回填幂等；生成失败不落行；版本冲突唯一约束兜底 |
| 冷启动/初始化 | 新案件无任何节点：页面显示空态与下一步；`seed_demo` 为案件 1 注入合成简历文本（幂等）便于用户验收 |
| 运行中旧实例/重启 | 重启 runserver 后生效（新模型迁移 + 新模板/静态）；重启后烟测主流程 200/无 500 |
| 权限/鉴权 | 复用 `_CaseAccessMixin`：404/403 + `permission_denied` 审计（修复已生效）；材料删除校验 case 归属；生成写入前先过可见性 |
| 数据边界（空/超长/并发） | 空：缺简历/缺材料/缺上游 400；超长：简历/材料/JD 进 prompt 截断（6000/8000/4000），材料入库校验上限；并发：版本 max+1 + 唯一约束，冲突提示重试 |

## 5. 13 项一致性自检

| # | 检查项 | 结果（过/缺） | 说明 |
|---|---|---|---|
| 1 | 顶层成功标准有模块承接 + 含结果型 SC | 过 | SC-0=OC-1 由三模块承接；changeClasses/riskLevel 已声明 |
| 2 | 结果契约 active（stage_target/originalRef/OC 齐全） | 过 | contracts #62 active；OC-1 字段齐全且 deliverable 要求 user 验收；originalRef 指向逐字稿+模板+案例+旧设计 |
| 3 | 每个模块三判据 | 过 | 三模块均 ✅（见 §2 表） |
| 4 | 每个模块有接口契约 | 过 | 模块卡入参/出参/错误/不变量齐全 |
| 5 | 跨模块契约有消费方与测试 | 过 | UI 消费 domain；脚本消费 UI+domain；AC-4/5 承接 |
| 6 | 每个场景有模块与验收断言 | 过 | S1–S15 均映射模块与 AC/OC |
| 7 | 场景含首次使用/冷启动 | 过 | S14 独立走查 + S1 空态 + S6/S7 缺料/跳步 |
| 8 | 非功能有落点 | 过 | §1 非功能五条 |
| 9 | 失败模式有降级/处理 | 过 | 各模块卡 failureMode + S6–S9、S11 |
| 10 | 选型有标准卡且 requiredVerification 落地 | 过 | domain `web-crud`（偏离写明）、UI `ui-web`（UI-2，偏离写明）、verify 不适用 |
| 11 | 每模块有测试层级 + Acceptance Plan | 过 | §1 Acceptance Plan 覆盖 OC-1/AC-1..10；无 knowledge/judgment |
| 12 | 上线才暴露清单已答 | 过 | §4 七项已答 |
| 13 | 复用有落点 + 不跨阶段宣称 | 过 | 复用调研 §2 applied→convertedTo / rejected→reason；本轮按 deliverable 口径：未过 gate 前不写「可交付」，用户验收与独立走查通过后才宣称 |
