---
status: current
date: 2026-12-28
stage_target: deliverable
contract_id: 66
project_id: 103
tasks: [51, 52, 53, 54, 55, 56]
---

# 设计文档：职位线索挖掘（猎头发布职位导入 + AI 全网比对还原匿名雇主）· 2026-12-28

> 需求卡：把「职位线索挖掘」场景做成 Django 工作台纵切模块：导入（粘贴/CSV/JSON/HTML 快照）猎聘「猎头发布」匿名职位 → 触发 AI 全网比对 → 展示候选雇主（置信度 + 服务端匹配分 + 命中点 + 证据链接，可多家）→ 顾问确认或排除/手工确认雇主 → 线索库按优先级筛选 → 一键转案件带入 JD 并回链。
> 关联：结果契约 `contracts #66`（project 103，phase `2026-12-28-lead-mining`，`stage_target=deliverable`，`uiScope=surface`）；复用调研 `docs/research/2026-12-28-lead-mining-reuse.md`；轮子库候选池 `职位线索挖掘.md`；经验 lesson 306（调研）/285/297/298/299/278/282/306 与平台资产 20/23/24/25/26/28/33/34；计划 `docs/plans/2026-12-28-lead-mining.md`；逐字稿 `docs/双三角/资料/AI赋能猎头业务场景研讨-逐字稿-2026-12-26.md`（00:05:20–00:17:54、00:47:18–00:58:54、00:54:18–01:01:08、01:10:29–01:16:43）；设计契约 `django/DESIGN.md`。
> Route Card（code-flow）：`L3`；chain = `vc-research/wheel-first → ui-design(UI-2 surface，沿用既有 direction) → vc-design → writing-plans → TDD → vc-test → vc-ship stage gate → record_review`；uiScope = `surface`；executionMode = `mixed`；skipped = 自动网页抓取实抓/真实搜索与 LLM 商接入/准确率校准评测（见非目标）；stop = 不可逆 / 安全边界（实抓/绕过验证码）/ 计划外副作用 / 计划全坏。
> 用户对齐记录（ask_user `ask_08e85db0ea20f73de0f9589b`）：① 数据源 = 导入优先 + 可插拔抓取适配器；② AI 网关先留框架与 env 接口，默认 FakeLLM/FakeSearch；③ `stage_target=deliverable`；④ 先用合成脱敏夹具。

## 1. 顶层（L0）

- **一句话需求**：顾问把猎聘「猎头发布」的匿名职位（合成脱敏夹具）导入工作台，点一次「开始 AI 比对」，系统用确定性特征抽取 + 多查询搜索 + 服务端规则分 + LLM 候选对齐还原可能的雇主公司，顾问确认/排除/手工确认雇主后把线索一键转为带 JD 的案件。
- **谁在什么时刻用**：猎头顾问（温老师团队 / 演示账号 `demo_consultant`）在每个「市场线索日」或每日职位线索挖掘时，处理当天导入的匿名猎头职位；进口在 `/leads/`，操作在 `/leads/import/` 与 `/leads/<id>/`。
- **边界**：
  - 负责：`hrp/leads` 领域模型与迁移（LeadPost / LeadMatchRun / EmployerCandidate / LeadCrawlBatch）；四格式导入与去重；JD 特征/查询/服务端规则分/LLM 候选对齐与版本化比对；可插拔搜索适配器（Fake + 通用 HTTP JSON 网关）+ FakeLLM `lead_match` 节点 + 猎聘抓取适配器（默认关闭、Cookie、每日 50 上限、fetcher/parser 可注入）；工作台三页 UI（`/leads/`、`/leads/import/`、`/leads/<pk>/`）与转案件回链；隔离金路径脚本、UI 三把审计、视觉评审、使用与验收文档。
  - 输入来源：合成脱敏猎头发布职位（粘贴/CSV/JSON/HTML 快照）；默认假搜索夹具（`hrp/leads/fixtures/search_results.json`）与 FakeLLM/本地 mock 网关。
  - 产出给谁：顾问本人（页面展示 + 落库重读）；转案件后产出 `cases.Case`（`jd_text` = 线索 JD 正文）供既有 5 节点链路使用。
  - 不负责：不实抓猎聘、不绕过验证码/登录风控、不做代理池/账号池；不接真实搜索/LLM 商（仅 env 切换接口）；不宣称匹配准确率/召回率（AI 只预判，顾问确认，准确率校准另立 judgment 契约）；不抓简历/联系方式、不外呼/自动投递；不做 Celery/Redis 与生产部署；不改旧 `backend/`、`frontend/`、旧库数据；不删旧代码/既有 5 节点链路与 6 步骨架。
- **结果契约对齐**：`stage_target = deliverable`；`originalRef` = 逐字稿 00:05:20–00:17:54（场景与「猎头发布」来源）+ 00:47:18–00:58:54（全网比对还原匿名雇主）+ 00:54:18–01:01:08（反爬 50–60 条/天告警）+ 01:10:29–01:16:43（线索排序）+ 用户 2026-12-28 对齐答复。
  - 原方案阶段门对照：旧栈无对应 lead-mining 契约（轮子库候选池 4 项外部候选均淘汰，见复用调研 §3）；本 phase 在 Django 新工程新建 `hrp/leads` 纵切并达到**可交付**阶段门（用户本人验收 + fresh-agent 独立走查 + 三把 UI 审计 + 用户 visual review）。
  - OC 表（contract #66）：

| id | 角色 | 时刻 | 入口 | 输入 | 任务 | 产出 | 时限/步骤 | 验证 by |
|---|---|---|---|---|---|---|---|---|
| OC-1 | 猎头顾问（demo_consultant） | 市场线索日/每日职位线索挖掘 | `/leads/`、`/leads/import/`、`/leads/<id>/` | 合成脱敏猎聘「猎头发布」职位（标题/城市/猎头/JD/来源 URL，四格式任一）；默认假搜索 + 假 LLM 夹具 | 打开 `/leads/` → 导入样例并提交 → 列表出现新线索（重复不新增）→ 打开详情 → 点「开始 AI 比对」→ 查看候选雇主（置信度/匹配分/命中点/证据链接，≥1 家）→ 确认雇主（或排除错误候选）→ 详情看到已确认雇主 → 点「转为案件」→ 案件详情看到 JD 已带入 | 线索落库去重；比对 run 有输入快照/查询数/候选数/提供方；候选卡片含置信度+服务端匹配分+命中点+可点击证据链接且初始待确认；确认后线索状态已确认雇主；转案件生成带 JD 的案件并回链；无 500/模板错误 | ≤12 步、≤5 分钟 | user（+独立走查） |

- **成功标准（SC）**：
  - SC-0（结果型 / OC-1）：用户（顾问）在 `/leads/` 全流程 12 步 / 5 分钟内完成导入→比对→候选→确认→转案件并确认通过；fresh-agent 只读文档（docs_only）独立走查复验通过。
  - SC-1（工件型 / AC-1/2/3/6）：领域模型/导入去重/特征规则分/对齐/适配器/抓取限流测试全绿，全量 check/migrate/makemigrations/pytest/ruff 通过。
  - SC-2（工件型 / AC-4/AC-5）：工作台 UI 行为测试通过 + 隔离环境真实 HTTP 金路径脚本 `verify_lead_mining_flow.sh` exit 0（含缺正文/未登录/跨范围/不存在候选/网关失败负例）。
  - SC-3（工件型 / AC-7/8/9/10）：三把 UI 审计器报告落盘无未处理 Blocker/High + leads/lead_import/lead_detail 6 视口截图视觉评审通过（用户验收）。
- **非目标 / 不做**（与契约 #66 `nonGoals` 一致）：
  1. 不实抓猎聘、不绕过验证码/风控、不用代理池/账号池（理由：反爬告警 50–60 条/天 + 合规红线；抓取适配器默认关闭 + 夹具验收）。
  2. 不接真实 LLM/搜索商（理由：用户要求先留框架接口，env 切换；不新增第三方依赖）。
  3. 不宣称匹配准确率/召回率（理由：AI 只预判、顾问确认；校准另立 judgment 契约）。
  4. 不抓简历/联系方式、不外呼/投递（理由：场景边界与 PII 合规）。
  5. 不做 Celery/Redis 与生产部署、不改旧栈与既有多节点链路（理由：保持既有工作台可交付状态不回归）。
- **约束**：Python 3.14 + Django 5.2.20 LTS + Unfold + 模板/HTMX/Alpine；不新增第三方依赖（HTTP 用 stdlib `urllib.request`，HTML 解析用 stdlib `html.parser`）；SQLite（local/test）与 PostgreSQL（production）兼容；所有读写经 `data_scope` 行级可见性闸门（`LeadPost.objects.for_user` + `assert_can_access`）；不信任模型输出（公司名/证据 URL/置信度/状态全部服务端校验或重算）；日志/审计不写 Cookie/密钥/完整模型输出。
- **非功能**：
  - 性能：比对为同步请求（≤4 条查询 + 1 次 LLM 调用）；假搜索/假模型毫秒级；真实网关超时 `HRP_LLM_TIMEOUT`（30s）/`HRP_LEAD_SEARCH_TIMEOUT`（10s）。
  - 安全：全部 POST 登录 + CSRF + 线索 `assert_can_access`（越权 403 + `permission_denied` 审计）；跨线索候选/不存在候选 404；模型幻觉（不在本次搜索结果中的公司/证据 URL）丢弃；`HRP_LIEPIN_COOKIE` 只从 env 读、不落库不打印。
  - 数据可靠性：导入整批校验（缺标题/缺正文 400 整批不落库）+ 去重（external_id > URL > 规范化指纹）；比对先校验对齐再单事务写 run + candidates（失败 502 不落半成品）；重跑 version=max+1 保留历史；转案件幂等（重复 POST 返回同一 Case）。
  - 可观测/可追溯：`LeadMatchRun.input_snapshot` 含实际特征、查询、搜索提供方与结果数；`provider`/`llm_provider` 记录提供方；候选 evidence 只存白名单内结果（标题/URL/摘要）；`LeadCrawlBatch` 记录每日抓取 fetched/imported/duplicates/skipped/limit_reached 供限流计数。
- **核心差异化**：**服务端信任边界 + 可追溯证据链**——匹配分由服务端规则按关键词/短语/标题/城市重算（不信模型分数）；候选公司必须字面出现在本次搜索结果文本、证据 URL 必须属于本次结果集、置信度只允许 高/中/低、候选初始恒为「待确认」、模型无法自动确认线索；每次比对版本化留输入快照与历史，顾问确认/排除/手工确认全程审计；一键转案件把 JD 带入既有 5 节点链路。

### Acceptance Plan（QOS `qualityPlan`，与契约 #66 一致）

| criterionId | oracleType | method（命令/走查协议） | data | negativeControls（≥1 可失败对照） | independence | bound | passRule |
|---|---|---|---|---|---|---|---|
| OC-1 | independent_walkthrough | 用户本人浏览器实操 + fresh-agent docs_only 隔离走查；辅助 `bash scripts/verify_lead_mining_flow.sh` | 隔离临时 SQLite + seed_demo 合成线索 + 假搜索夹具 + 假 LLM/mock 网关 | ① 无 JD 正文导入 4xx 不落库；重复导入不新增 ② 搜索结果外的公司被丢弃；模型不能自动确认 ③ 未登录 302 / 跨范围 403 且无写入 | independent | ≤12 步、≤5 分钟 | 全链路走通（候选含置信度/匹配分/命中点/证据链接，初始待确认）；用户确认通过；无 500 |
| AC-1 | example | `cd django && uv run pytest -q tests/test_leads_import.py` | SQLite 测试库 + 合成粘贴/CSV/JSON/HTML 快照 | 缺标题/缺正文拒绝不落行；重复导入返回 duplicate 计数；for_user 不可见他组线索 | self | pytest < 60s | 全部通过 |
| AC-2 | property | `cd django && uv run pytest -q tests/test_leads_matching.py` | 合成匿名 JD + 假搜索夹具 + 非法模型输出 | 幻觉公司丢弃；非法置信度降级/非法证据 URL 丢弃；模型自动确认无效；重跑新增版本保留旧 run | self | pytest < 60s | 全部通过 |
| AC-3 | example | `cd django && uv run pytest -q tests/test_leads_adapters.py` | FakeSearch 夹具 + 本地假 HTTP 网关 + 假猎聘 fetcher/parser | 抓取默认关闭拒绝执行；超上限停止；网关 500/超时/非 JSON 可读中文错误且无残留；本地端口不发外网 | self | pytest < 60s | 全部通过 |
| AC-4 | example | `cd django && uv run pytest -q tests/test_leads_views.py` | Django test client + 合成账号/线索 + FakeLLM/FakeSearch | 删 `data-*` 钩子必红；未登录 302；跨范围 403 不写；重复转案件不生成第二案件 | self | pytest < 60s | 全部通过 |
| AC-5 | example | `bash scripts/verify_lead_mining_flow.sh` | 隔离临时目录 + SQLite + mock LLM 网关（含 lead_match）+ 假搜索 + curl CSRF 登录 | 缺正文 4xx 无行；重复导入计数不变；确认不存在候选 404；跨范围 403；网关失败 502 无新增 run/候选；未登录重定向 | self | 脚本 < 180s | exit 0 全 PASS 无 500 |
| AC-6 | example | `cd django && uv run python manage.py check && uv run python manage.py migrate --noinput && uv run python manage.py makemigrations --check --dry-run && uv run pytest -q && uv run ruff check --no-fix . && uv run ruff format --check .` | SQLite 测试库 + 合成数据 | 未使用导入 ruff 报错；改字段未迁移 check 报变化 | self | 命令 < 180s | 全部 exit 0；0 failed / 0 error |
| AC-7 | ui_source_audit | `UI_AUDIT_PREFIX=2026-12-28-lead-mining bash scripts/verify_django_ui_audit.sh source` | django/ 模板/CSS/静态/DESIGN.md（含新增 leads 模板） | 固定 px 宽/裸色被标 drift；`transition: all` 被报 | self | < 60s | 报告落 `docs/reviews/2026-12-28-lead-mining-ui-source.md`（json），floor 与 Blocker/High 为 0 或已修复/waiver |
| AC-8 | ui_design_audit | `UI_AUDIT_PREFIX=2026-12-28-lead-mining UI_AUDIT_PAGES="leads lead_import lead_detail" UI_SNAPSHOT_WITH_LEADS=1 bash scripts/verify_django_ui_audit.sh design` | seed 渲染的 leads / lead_import / lead_detail 快照（含线索与比对候选） | 390 横向滚动被报；缺 label 输入被报 | self | < 180s | 6 视口截图齐全；无未处理 Blocker/High |
| AC-9 | ui_mobile_audit | 同上参数 `mobile` | 同上快照 | root font-size px / 缺 viewport 被报；固定底栏无安全区被报 | self | < 180s | 报告落 `docs/reviews/2026-12-28-lead-mining-mobile/`；无未处理 Blocker/High |
| AC-10 | ui_visual_review | 同上参数 + `UI_REVIEW_FILE=docs/reviews/2026-12-28-lead-mining-ui-review.md UI_REVIEW_RUBRIC=docs/reviews/2026-12-28-lead-mining-ui-rubric.json ... review` + 用户本人看截图并浏览器实操确认 | `docs/reviews/2026-12-28-lead-mining-ui/` 6 视口截图 | 未看截图写通过判失败；缺首屏落点/accent 统计/是否通用/确认人判失败 | user | < 15 分钟 | 评审报告章节全 + 六轴评分通过 + 用户回执落盘 |

> 质量画像：`changeClasses=["deterministic","product"]`、`riskLevel="medium"`、`vcShipVersion="v8"`、`uiScope="surface"`（UI-2，沿用既有 `django/DESIGN.md` 方向 A 案卷台 · Claude 暖色修订，不重新开方向卡）；无 knowledge（无知识库消费）/无 judgment（不宣称准确率，非目标 3）。

## 2. 模块清单（L1）

| 模块 name | 职责一句话 | 标准卡 | requiredVerification 落点 | 依赖 | 消费方 | 复用来源 | 三判据 |
|---|---|---|---|---|---|---|---|
| `leads-domain` | 4 模型/迁移、四格式导入与去重、特征/查询/服务端规则分、LLM 候选对齐、比对/确认/排除/手工确认/优先级/转案件服务、审计 | `web-crud`（偏离：Django 模板/HTMX 既有栈） | 单测→AC-1/2；联调→AC-4；E2E→AC-5 | `cases`、`accounts` scoping、`audit`、`integrations.llm` | `leads-ui`、`leads-adapters`、验收脚本 | 经验 lesson 306/285/297/306、资产 23/24（初访链路的服务/对齐范式）；无外部整轮子 | ✅单一能力 ✅一会话 ✅依赖可 mock |
| `leads-adapters` | SearchProvider（Fake 夹具 + 通用 HTTP JSON 网关）、FakeLLM `lead_match` 节点、猎聘抓取适配器（默认关闭/Cookie/每日 50 上限/可注入 fetcher/parser）+ 管理命令 | 不适用（适配器无 UI；协议契约由单测锁定） | 单测→AC-3；E2E→AC-5 | stdlib urllib/html.parser、`hrp.leads.importers`、`hrp.integrations.llm` | `leads-domain`、mock 网关、金路径脚本 | 经验 306（导入优先 + 可插拔默认关闭）、现有 LLM 适配器范式 | ✅ ✅ ✅ |
| `leads-ui` | 工作台三页（`/leads/` 列表统计筛选、`/leads/import/` 导入、`/leads/<pk>/` 详情/比对/候选/确认/优先级/转案件）+ 导航/首页卡片 + seed/snapshot + DESIGN.md signature | `ui-web`（UI-2 surface；沿用 `django/DESIGN.md` warm-tactile tokens） | 行为测试→AC-4；金路径→AC-5；三把审计+视觉评审→AC-7..10 | `leads-domain`、`leads-adapters`、`workbench` base/CSS | 顾问（浏览器）、snapshot/审计脚本 | 现有 workbench 模板/CSS 组件（资产 33/28、lesson 278/298/299） | ✅ ✅ ✅ |
| `leads-verify` | 金路径脚本 + mock 网关 lead_match + UI 审计页面扩展 + 破坏验证 + 使用与验收文档 + 证据/阶段门 | 不适用（验收工具，非产品代码） | 脚本自身→AC-5；被 OC-1 独立走查复用 | 前三个模块、假网关、种子 | 作者/独立走查者/用户 | `verify_firstcall_chain_flow.sh`/`verify_django_ui_audit.sh` 范式 | ✅ ✅ ✅ |

拆分维度：按纵切（领域服务 / 适配器 / 工作台 UI / 验收工具）；不按技术层拆。**模块库未命中**（`search_modules` 空，见调研 §2）。

### 复用清单（检索 → 决策）

见 `docs/research/2026-12-28-lead-mining-reuse.md` §2 与任务卡 51–56 `reuse[]`：lesson 306（applied→AC-1/AC-3/OC-1 导入优先+适配器默认关闭）、lesson 285（applied→AC-2 服务端对齐/不信任模型字段）、资产 24（applied→AC-1 模型/服务/测试范式）、资产 23（applied→AC-1 四格式解析范式）、资产 33/28（applied→AC-4/8 模板/CSS 复用）、lesson 278/298/299（applied→AC-4/8 设计契约与审计钩子）、资产 20/25/26/34（applied→AC-5/7..10 脚本/审计/阶段门）、lesson 282（applied→AC-10 视觉评审）、资产 24/23 等 rejected 项见任务卡 reason；外部候选 4 项全 rejected（reason 见调研 §3）。

### 模块卡：线索领域（name: `leads-domain`）

- **scene**：顾问导入猎头发布匿名职位，触发 AI 比对还原雇主并确认，转案件带入 JD。
- **数据模型**（`hrp/leads/models.py`，迁移新增）：
  - `LeadPost`：`team`(FK Team null)、`owner`(FK User null)、`created_by`(FK User null)、`source_kind`(paste/csv/json/html/liepin_crawler)、`source_url`(500 blank)、`external_id`(100 blank)、`title`(200)、`publisher`(100 blank，发布猎头)、`city`(50 blank)、`salary`(100 blank)、`experience`(50 blank)、`education`(50 blank)、`description`(TextField，JD 正文)、`published_at`(50 blank)、`raw_text`(TextField blank)、`raw_payload`(JSON default dict)、`dedup_key`(64)、`status`(new/pending_confirm/confirmed/converted/excluded，default new)、`priority`(high/medium/low，default medium)、`confirmed_company`(200 blank)、`confirmed_candidate`(FK EmployerCandidate null SET_NULL related_name="+")、`confirmed_by`(FK User null)、`confirmed_at`(DateTime null)、`converted_case`(FK cases.Case null SET_NULL related_name="lead_posts")、`created_at`/`updated_at`；`objects = ScopedQuerySet.as_manager()`；唯一约束 `(team, dedup_key)`；ordering `["-updated_at","-id"]`。
  - `LeadMatchRun`：`lead`(FK CASCADE related_name="match_runs")、`version`(PositiveSmallInteger)、`provider`(50)、`llm_provider`(50)、`queries`(JSON list)、`input_snapshot`(JSON dict)、`result_count`(int)、`candidate_count`(int)、`created_by`(FK User null)、`created_at`；唯一约束 `(lead, version)`；ordering `["-version","-id"]`。
  - `EmployerCandidate`：`run`(FK CASCADE related_name="candidates")、`lead`(FK CASCADE related_name="candidates")、`company`(200)、`confidence`(high 高/medium 中/low 低)、`score`(0–100 int)、`rank`(PositiveSmallInteger)、`matched_points`(JSON list)、`mismatched_points`(JSON list)、`evidence`(JSON list `[{title,url,snippet}]`)、`status`(pending 待确认/confirmed 已确认/excluded 已排除，default pending)、`created_at`；唯一约束 `(run, company)`；ordering `["rank","id"]`。
  - `LeadCrawlBatch`：`created_by`(FK User null)、`fetched`/`imported`/`duplicates`/`skipped`(int)、`limit_reached`(bool)、`created_at`。
- **接口契约（`hrp/leads/services.py`）**：
  - 错误：`LeadError(message, status=400)`；导入解析错误 `LeadImportError(LeadError)`；搜索 `SearchError(message, status=502)`；抓取 `CrawlError(message, status=429/400)`。
  - `import_posts(*, raw_text, source_kind, user, team=None) -> ImportResult(imported, duplicates, total)`：source_kind/payload 校验（400 中文可读）；解析为规范字段 → 强制 title/description 非空（缺则 400 且整批不落库）→ 计算 dedup_key（external_id > source_url > 规范化指纹 `title|city|publisher|description`）→ 事务内既有/批内去重 → 创建 `LeadPost`（owner=user, team=team or user.team, status=new, priority=medium）；审计 `lead_import`。
  - `match_lead(*, lead, user, search_provider=None, llm=None) -> LeadMatchRun`：缺 description → 400；`extract_features` → `build_search_queries`（≤4）→ 逐查询 `provider.search(q, limit=5)`（`SearchError`→502）；结果按 URL 去重；`prompts.build_prompt` → `llm.chat_json` → `align_llm_candidates`（`LLMError/ModelOutputError`→502 不落库）；事务内 `version=max+1` 建 `LeadMatchRun`（记录 provider/llm_provider/queries/input_snapshot/result_count/candidate_count）+ `EmployerCandidate`（status=pending, 规则分）；若候选非空且 lead.status==`new` → `pending_confirm`（不回退 confirmed/converted/excluded）；审计 `lead_match`。
  - `confirm_candidate(*, lead, candidate_id, user) -> EmployerCandidate`：候选不属于该线索 → 404；线索已转案件 → 400；候选置 `confirmed`、同线索其余 `pending/confirmed` 置 `excluded`；lead 写 `confirmed_company=company`、`confirmed_candidate`、`confirmed_by/at`、status=`confirmed`；审计。
  - `exclude_candidate(*, lead, candidate_id, user)`：跨线索/不存在 404；已确认候选拒绝 400；候选置 `excluded`；审计。
  - `confirm_manual_company(*, lead, company, user)`：company 非空且 ≤200 否则 400；已转案件 400；写 `confirmed_company`（`confirmed_candidate=None`）、status=`confirmed`；审计。
  - `set_priority(*, lead, priority, user)`：priority ∈ high/medium/low 否则 400；审计。
  - `exclude_lead(*, lead, user)`：已转案件 400；status=`excluded`；审计。
  - `convert_to_case(*, lead, user) -> Case`：已转案件 → 返回原 `converted_case`（幂等）；未确认雇主 → 400「请先确认雇主后再转为案件」；事务内创建 `Case(team=lead.team, owner=user, code=f"LEAD-{pk:04d}"（同 team 冲突时加序号兜底）, title=f"{confirmed_company} · {title}"[:200], jd_text=lead.description, stage=PROFILE, status=ACTIVE)`；写 `lead.converted_case`、status=`converted`；审计 `lead_convert`。
  - `lead_stats(user) -> dict`（total/new/pending_confirm/confirmed/converted/excluded/high_priority）；`leads_queryset(user, *, status="", priority="", q="")`；`latest_run(lead)`。
- **对齐口径（`hrp/leads/alignment.py`，lesson 285）**：
  - 模型输出必须是含 `candidates` 列表的对象，否则 `ModelOutputError`。
  - 公司名 trim 后必须（去空白小写归一）出现在本次搜索结果 title/snippet/content/company 文本中，否则丢弃。
  - 置信度：高/high→high，中/medium→medium，低/low→low，非法→low（降级）。
  - 证据：仅保留 URL ∈ 本次搜索结果 URL 白名单（或 `result_ids` 能映射到白名单结果）的条目；无有效证据 → 丢弃该候选；`matched_points`/`mismatched_points` 由服务端 `score_candidate` 按证据文本重算（不采用模型分值）；按公司去重保留高分；排序 `(-score, confidence, company)`；`rank=1..n`；最多 5 家。
- **特征/规则分（`hrp/leads/features.py`）**：`extract_features`（title_terms 领域词+标题片段、keywords 领域词表+ASCII 词、phrases 领域词组合/引号短语、seniority、years、education、city）；`build_search_queries` ≤4 条；`score_candidate` 0–100：标题词重合 30 + 完整标题 15 + 城市 10 + 关键词覆盖 30 + 短语 10 + 学历/年限 5，返回 `(score, matched_points, mismatched_points)`。
- **提示词（`hrp/leads/prompts.py`）**：system 约束「只用给定搜索结果、公司名须原文出现、URL 须来自结果、置信度仅高/中/低、不得确认、无依据返回空数组、只输出 JSON」；user 固定 `NODE_KEY: lead_match` + `INPUT_JSON:`。
- **files**：`hrp/leads/{__init__,apps,constants,models,importers,features,alignment,prompts,search_providers,crawler,services,admin}.py`、`hrp/leads/migrations/0001_initial.py`、`hrp/leads/fixtures/search_results.json`、`hrp/leads/management/commands/crawl_liepin_leads.py`、`config/settings/base.py`（`LOCAL_APPS` 加 `hrp.leads`）。
- **depends / consumers**：依赖 `cases.Case`、`accounts.services.assert_can_access`、`accounts.scoping.ScopedQuerySet`、`audit.log_event`、`integrations.llm`；消费方为 `leads-ui`、`leads-adapters`、验收脚本与 mock 网关。
- **useWhen / avoidWhen**：导入匿名猎头职位并还原雇主时用；已有明确雇主/联系人案件直接用案件建档，不走线索。
- **standardCard**：`web-crud`（偏离：Django 模板/HTMX，不引 SPA）；requiredVerification：单测→AC-1/2；路由/视图→AC-4；E2E→AC-5；首次使用→OC-1；UI→AC-7..10。
- **testLayers**：L1 模块契约（pytest：导入/特征/对齐/服务/模型）；L2 联调（FakeLLM + FakeSearch + views）；L3 场景 E2E（隔离金路径脚本）；L3.5 真实任务走查（OC-1：用户 + fresh-agent）。
- **acceptance**：AC-1、AC-2、AC-4、AC-6。
- **failureMode**：缺标题/缺正文/空导入 → 400 中文且不落库；搜索/LLM 网关失败/超时/非 JSON/结构非法 → 502 中文且不落半成品 run/候选；同批重复 → duplicates 计数不新增；越权 → 403 + `permission_denied` 审计；跨线索候选/不存在 → 404；已确认候选排除/已转案件改选 → 400 可读提示。

### 模块卡：线索适配器（name: `leads-adapters`）

- **scene**：比对时按 env 切换搜索/模型提供方；需要时以低频抓取适配器补线索（默认关闭）。
- **contract**：
  - `SearchProvider` 协议：`name: str`；`search(query: str, limit: int = 5) -> list[dict]`（元素含 title/url/snippet/content?/company?）；失败抛 `SearchError`。
  - `FakeSearchProvider(name="fake")`：读 `hrp/leads/fixtures/search_results.json`（合成脱敏公司「沪东期货有限公司」「申江期货股份有限公司」+ 干扰项「远山网络科技有限公司」），按查询与 fixture 关键词/标题 token 重合排序取前 limit，未命中的查询返回空列表。
  - `HttpSearchProvider(name="http_json", base_url, api_key="", timeout=10)`：仅 http(s)；`POST base_url` JSON `{"query","limit"}`，头 `Authorization: Bearer <api_key>`（若有）与 `Content-Type: application/json`；解析 `{"results":[{title,url,snippet,content?,company?}]}`；非 2xx/连接失败/超时/非 JSON/结构非法 → `SearchError` 可读中文；条目缺 title 或非 http(s) url 跳过。
  - `get_search_provider()`：`HRP_LEAD_SEARCH_BASE_URL` 非空 → HttpSearchProvider（key `HRP_LEAD_SEARCH_API_KEY`、timeout `HRP_LEAD_SEARCH_TIMEOUT` 默认 10）；否则 FakeSearchProvider。
  - FakeLLM：`FakeLLMClient._build_lead_match(payload)` 从 payload.results 构造合法候选（含 1 条不在结果集的幻觉候选供对齐丢弃）；`OpenAICompatibleClient.name="gateway"`，`FakeLLMClient.name="fake"`；`HRP_LLM_BASE_URL` 已有切换逻辑复用。
  - `crawl_liepin(*, user, fetcher=None, max_pages=5, page_size=20) -> CrawlResult`：`HRP_LIEPIN_ENABLED` 默认关闭（未开启 → `CrawlError(status=400)` 可读中文且不写库）；开启需 `HRP_LIEPIN_COOKIE`；每日上限 `HRP_LIEPIN_DAILY_LIMIT` 默认 50，当日 `LeadCrawlBatch.fetched` 聚合，用尽 → `CrawlError(status=429)`；注入 fetcher 时仍须开启+Cookie，不发起外网请求；默认 fetcher 用 stdlib urllib 带 Cookie 访问 `HRP_LIEPIN_SEARCH_URL`（未配置则 400）并用 HTML 解析器解析；逐页解析写入 `LeadPost(source_kind="liepin_crawler")` 去重，写 `LeadCrawlBatch`，审计 `lead_crawl`。
  - 管理命令 `crawl_liepin_leads`：`--user`（默认 `demo_consultant`）+ `--max-pages`；默认关闭时以可读中文报错 `CommandError`。
- **files**：`hrp/leads/{search_providers,crawler}.py`、`hrp/leads/fixtures/search_results.json`、`hrp/leads/management/commands/crawl_liepin_leads.py`、`hrp/integrations/llm.py`（lead_match 假节点 + name）。
- **depends / consumers**：stdlib only；`leads-domain` 调 `get_search_provider` / `get_llm_client` / `crawl_liepin`；mock/flow 脚本调网关。
- **useWhen / avoidWhen**：默认用 Fake（本地/测试）；真实搜索商通过通用 HTTP JSON 网关接入，不绑定特定商；抓取仅在显式开启并自担合规风险时使用。
- **standardCard**：不适用（纯适配器，无 UI/CRUD 场景）；requiredVerification 落 `test_leads_adapters.py` 与金路径脚本。
- **testLayers**：L1（假搜索、HTTP 网关契约本地端口、假 LLM、抓取关闭/上限/夹具）；L2（视图/服务走 fake）；L3（金路径用 mock 网关真实 HTTP）。
- **acceptance**：AC-3、AC-5。
- **failureMode**：搜索/LLM 网关失败 → `SearchError`/`LLMError` → 服务层 502 中文且不落半成品；抓取关闭 → 400；超每日上限 → 429 且不超额入库；非法条目跳过不污染候选。

### 模块卡：线索工作台 UI（name: `leads-ui`）

- **scene**：顾问在 `/leads/` 看线索库与统计并按状态/优先级/关键词筛选；在 `/leads/import/` 粘贴或上传四格式内容导入；在 `/leads/<pk>/` 看特征、开始/重跑 AI 比对、看候选卡证据链、确认/排除/手工确认雇主、调优先级、排除线索、转案件并回链。
- **contract**：
  - 路由（`hrp/workbench/urls.py`）：`/leads/`（lead_list）、`/leads/import/`（lead_import）、`/leads/<pk>/`（lead_detail）、`POST /leads/<pk>/match/`（lead_match）、`POST /leads/<pk>/candidates/<cid>/confirm/`（lead_candidate_confirm）、`POST .../exclude/`（lead_candidate_exclude）、`POST /leads/<pk>/confirm-manual/`（lead_confirm_manual）、`POST /leads/<pk>/priority/`（lead_priority）、`POST /leads/<pk>/exclude/`（lead_exclude）、`POST /leads/<pk>/convert/`（lead_convert）。
  - 视图：`_LeadAccessMixin(LoginRequiredMixin)` `get_lead(pk, action)` → 404 缺失，`assert_can_access` 403+审计；POST 成功 PRG 重定向（详情 `?notice=<code>` 或案件详情）；`LeadError` 用对应状态码重渲染详情/导入页显示 `.form-errors` 可读中文；未登录 302 到登录页。
  - 数据钩子（测试守护）：列表行 `data-lead-id` `data-lead-status` `data-lead-priority`；导入页 `data-import-form`；详情容器 `data-lead-id` `data-lead-status`；比对 `data-match-form`；候选卡 `data-candidate` `data-candidate-id` `data-candidate-status` `data-candidate-company` 含 `data-candidate-confidence` `data-candidate-score` 与证据链接 `data-evidence-link`；确认 `data-confirm-form`；排除 `data-exclude-form`；手工确认 `data-manual-form`；优先级 `data-priority-form`；排除线索 `data-lead-exclude-form`；转案件 `data-convert-form`；案件回链 `data-case-link`。
  - 模板：`workbench/lead_list.html`、`lead_import.html`、`lead_detail.html`；`base.html` 侧栏加「线索」导航（相关 url_name `aria-current="page"`）；`home.html` 加线索统计卡（可见线索/待确认）与入口。
  - UI-SPEC（UI-2 surface，沿用 `django/DESIGN.md` 既有方向 A 案卷台 · Claude 暖色修订，不重新开方向卡）：基线 `DESIGN.md`（measured tokens 唯一来源 `tokens.css`）；参考/配方沿用前轮已选（Claude 暖色官网/案卷台、workbench panels+cards+data-table--stack）；质感与动效契约不新增编排时刻（沿用 content-crossfade）；视口矩阵 390/768/1280/1440（6 视口由 design-audit 固定）；布局预算：面板 ≤`--content-max` 68rem、正文 ≤`--measure-prose`、表格 `.table-wrap` 内 ≤48rem 堆叠为字段行卡片、390 无根文档横向滚动、触控目标 ≥44px、无裸色/裸 px 字号/固定像素宽度/`transition: all`；区域×状态：列表（统计/筛选/空态/有数据）、导入（表单/错误/说明）、详情（缺 JD 错误/未比对/比对中结果/候选待确认/已确认/已排除/已转案件/网关失败错误横幅）。
- **files**：`hrp/workbench/{views,urls}.py`、`templates/workbench/{base,home,lead_list,lead_import,lead_detail}.html`、`hrp/static/workbench/css/workbench.css`（仅追加 token-only 样式）、`management/commands/{seed_demo,render_ui_snapshots}.py`、`django/DESIGN.md`（补 signature 与验收命令）、`tests/test_leads_views.py`、`tests/test_render_ui_snapshots.py`。
- **depends / consumers**：`leads-domain`、`leads-adapters`、`workbench` base/CSS、`accounts` scoping；消费方为顾问浏览器、snapshot/UI 审计脚本、金路径脚本。
- **useWhen / avoidWhen**：顾问看线索与比对结果、转案件时用；案件内深聊仍在 `/cases/<pk>/` 既有 5 节点链路。
- **standardCard**：`ui-web`（UI-2 surface）；requiredVerification 落：行为测试→AC-4；联调/金路径→AC-5；UI 三把审计→AC-7/8/9；视觉评审+用户验收→AC-10；首次使用→OC-1。
- **testLayers**：L1（views 单测 + 权限/幂等）；L2（FakeLLM+FakeSearch 端到端视图链路）；L3（金路径脚本）；L3.5（用户浏览器实操 + fresh-agent 独立走查）。
- **acceptance**：AC-4、AC-5、AC-7、AC-8、AC-9、AC-10、OC-1。
- **failureMode**：导入错误 400 横幅保留表单内容；比对网关失败 502 横幅不清空已有历史 run；权限 403/404；转案件未确认 400 横幅；已确认候选排除 400 横幅。

### 模块卡：线索验收工具（name: `leads-verify`）

- **scene**：隔离环境真实 HTTP 验收、UI 审计页面扩展、使用与验收文档、独立走查入口。
- **contract**：
  - `scripts/mock_llm_gateway.py`：`build_chain_payload` 识别 `node == "lead_match"` → `build_lead_match_payload(payload)` 从 INPUT_JSON.results 构造 grounded 候选 + 1 条幻觉候选（公司不在结果且 URL 不在结果集）供对齐丢弃。
  - `scripts/verify_lead_mining_flow.sh`：隔离临时目录/SQLite/随机端口/mock 网关/curl 登录 CSRF；覆盖：未登录 302、登录、缺正文导入 400 无落库、合法导入 201?（302 导入成功列表计数）、重复导入计数不变、详情特征/查询、开始比对（mock 网关真实 HTTP）→ 候选（≥1，含置信度/匹配分/命中点/证据链接、幻觉丢弃）、确认候选、重读已确认、排除另一候选、手工确认/优先级（可选）、转案件 → 302 到 `/cases/<id>/`、案件详情含 JD、线索详情回链与状态 converted、重复转案件幂等不新增 Case、确认不存在候选 404、跨范围（demo_lead 看 demo_consultant 线索）403、网关失败（停 mock 或指向坏端口）502 且无新增 run/候选、server.log 无 500。
  - `scripts/verify_django_ui_audit.sh`：支持 `UI_SNAPSHOT_WITH_LEADS=1` → 给 `render_ui_snapshots` 传 `--with-leads`（PAGES 已支持 `UI_AUDIT_PAGES`）。
  - `docs/leads/使用与验收.md`：场景/入口/操作步骤/命令/env/边界/验收清单；`docs/decisions.md` 追加 D24+；`docs/reviews/2026-12-28-lead-mining-*.md/json` 与截图。
- **files**：`scripts/mock_llm_gateway.py`、`scripts/verify_django_ui_audit.sh`、`scripts/verify_lead_mining_flow.sh`、`docs/leads/使用与验收.md`、`docs/decisions.md`、`docs/reviews/2026-12-28-lead-mining-*`。
- **depends / consumers**：前三个模块、`verify_firstcall_chain_flow.sh` 范式；被作者、独立走查者与用户使用。
- **useWhen / avoidWhen**：任何改动 leads 模块后跑金路径与全量工程门；真实猎聘抓取不在脚本内。
- **standardCard**：不适用（验收工具）；requiredVerification 落 AC-5/AC-7..10。
- **testLayers**：脚本自检（bash -n + 实跑）；被 `tests/test_leads_*.py` 与独立走查复用。
- **acceptance**：AC-5、AC-7、AC-8、AC-9、AC-10、OC-1。
- **failureMode**：脚本任一断言失败即 `exit 1` 并打印响应片段；mock 网关无法识别场景返回 400 可读错误；临时目录 `trap` 清理。

## 3. 组件与数据流（L2）

- 模块内部交互：`lead_import` 视图 → `services.import_posts` → `importers.parse_posts` + `compute_dedup_key` → `LeadPost`（事务内批内/库内去重）。`lead_detail` 视图 → `features.extract_features`/`build_search_queries`（只读展示）→ `services.match_lead` → `get_search_provider().search` ×N → `prompts.build_prompt` → `get_llm_client().chat_json` → `alignment.align_llm_candidates` → 单事务写 `LeadMatchRun` + `EmployerCandidate` + lead 状态。确认/排除/手工确认/优先级/排除 → 服务写 `LeadPost`/`EmployerCandidate` + `audit.log_event`。`convert_to_case` → 事务内建 `Case` + 写 `LeadPost.converted_case/status` + 审计。
- 跨模块数据流：`leads-domain` ← `accounts`（scoping/assert_can_access）与 `audit`；`leads-domain` → `leads-adapters`（SearchProvider/LLM）；`leads-ui` → `leads-domain`（只通过 services，不直接写模型）；`leads-domain` → `cases.Case`（转案件单向写入，不回写线索除 `converted_case/status`）；既有 `firstcall` 只消费 `Case.jd_text`，不感知线索。
- 外部依赖边界：DB（SQLite/PostgreSQL，全部经 ORM/迁移）；网络仅 `HttpSearchProvider`/`OpenAICompatibleClient`/默认猎聘 fetcher（后者默认关闭且不实抓）；模型输出不可信，全部经 `alignment` 对齐；无文件系统写入（除测试/脚本临时目录）。

## 4. 场景与验收（L3）

| 场景 id | 类型 | WHEN | THEN | 承接模块 | 验收断言 |
|---|---|---|---|---|---|
| S-01 | 正常 | 顾问粘贴一条带标题/正文的猎头职位并提交 | 列表新增 1 条 `new` 线索，详情可见特征与 JD | leads-domain/ui | AC-1/AC-4/OC-1 |
| S-02 | 正常 | 同一职位再次导入（同 external_id/URL/指纹） | duplicates=1，不新增行，页面提示跳过重复 | leads-domain | AC-1/AC-5 |
| S-03 | 异常 | 导入缺标题或缺 JD 正文 | 400 可读中文，整批 0 行落库 | leads-domain/ui | AC-1/AC-5 |
| S-04 | 正常 | CSV/JSON/HTML 快照（JSON-LD JobPosting）导入 | 字段规范化（title/description/city/publisher/url）并落库；HTML 无 JSON-LD 回退 title+正文 | leads-domain | AC-1 |
| S-05 | 正常 | 详情点「开始 AI 比对」 | 新建 run v1，≥1 候选（pending，含置信度/规则分/命中点/证据链接），lead→pending_confirm | leads-domain/adapters/ui | AC-2/AC-4/AC-5/OC-1 |
| S-06 | 异常 | 搜索/LLM 网关 500/超时/非 JSON/结构非法 | 502 可读中文，不新增 run/候选行；已有历史保留 | leads-domain/adapters/ui | AC-2/AC-3/AC-5 |
| S-07 | 异常（对抗） | 模型返回不在结果文本的公司 / 结果外证据 URL / 非法置信度 / 自称已确认 | 幻觉公司丢弃；非法 URL 候选丢弃；非法置信度降级 low；lead 状态不被模型置为 confirmed | leads-domain | AC-2 |
| S-08 | 正常 | 重跑比对 | 新 run version=2，旧 run 与候选保留可查 | leads-domain | AC-2/AC-4 |
| S-09 | 正常 | 确认某候选 / 排除某候选 / 手工确认公司 | 候选状态与 lead.confirmed_company/status 正确；已确认候选不可被排除；同线索其他候选排他 | leads-domain/ui | AC-4/AC-5/OC-1 |
| S-10 | 权限 | 未登录 GET/POST `/leads/*` | 302 到登录页且无写入 | leads-ui | AC-4/AC-5 |
| S-11 | 权限 | 跨数据范围账号访问/操作他组线索 | 403 + `permission_denied` 审计 + 无写入；跨线索候选 404 | leads-domain/ui | AC-4/AC-5 |
| S-12 | 正常 | 确认雇主后点「转为案件」 | 生成带 JD 的 `Case`（`jd_text`=线索 JD），lead→converted 且有案件回链；重复点转案件返回同一案件不新增 | leads-domain/ui | AC-4/AC-5/OC-1 |
| S-13 | 边界 | 未确认雇主直接转案件 | 400 可读中文，不建 Case | leads-domain/ui | AC-4/AC-5 |
| S-14 | 边界 | 猎聘抓取适配器默认关闭 / 开启但超每日上限 | 默认拒绝 400 不写库；超限 429 且入库不超上限；夹具注入成功时 fetched/imported/duplicates/skip 记录 | leads-adapters | AC-3 |
| S-15 | 首次使用（冷启动） | 非作者按 `docs/leads/使用与验收.md` 在隔离环境用 `seed_demo` + 浏览器从 `/leads/` 走导入→比对→确认→转案件 | ≤12 步、≤5 分钟内完成，页面无 500，用户确认通过；fresh-agent docs_only 独立走查复验通过 | 全部 | OC-1 |
| S-16 | 视觉/可访问 | 390/768/1280/1440 六视口渲染 leads/lead_import/lead_detail；键盘/tab 与 200% 字号 | 无横向滚动、label 关联、触控 ≥44px、三把审计 0 未处理 Blocker/High；视觉评审+用户验收通过 | leads-ui | AC-7/8/9/10 |

**上线才暴露的问题（必答）**

| 问题 | 答案 / 落点 |
|---|---|
| 数据迁移 | 新增迁移 `hrp/leads/migrations/0001_initial.py`（4 模型）；`migrate --noinput` + `makemigrations --check --dry-run` 纳入 AC-6；不改旧表。 |
| 配置与密钥 | 全部 env：`HRP_LLM_BASE_URL/API_KEY/MODEL/TIMEOUT`（既有）、`HRP_LEAD_SEARCH_BASE_URL/API_KEY/TIMEOUT`、`HRP_LIEPIN_ENABLED/COOKIE/DAILY_LIMIT/SEARCH_URL`；默认走 Fake；Cookie 不落库/不打印/不写日志。 |
| 外部回调/重试幂等 | 无外部回调；转案件幂等（重复 POST 返回同一 Case）；导入按 dedup_key 幂等；比对重跑新增版本不覆盖历史。 |
| 冷启动/初始化 | `manage.py migrate` + `seed_demo`（幂等注入演示线索）；首次使用场景 S-15 + `docs/leads/使用与验收.md`。 |
| 运行中旧实例/重启 | 改静态资源/CSS/模板/新增 app 后需重启 runserver（开发 `--noreload` 场景）；验收脚本每次起隔离 runserver 并烟测 `/leads/` 返回 200、无 500；UI 审计快照重新渲染新页面（`UI_SNAPSHOT_WITH_LEADS=1`）并跑三把审计确认 0 console error/0 横向滚动。 |
| 权限/鉴权 | 所有页面/动作 `LoginRequiredMixin` + `_LeadAccessMixin.get_lead`（404→`assert_can_access` 403+审计）；候选按 `(lead, candidate_id)` 归属校验 404；`LeadPost.objects.for_user` 列表/统计/首页按 `data_scope` 过滤。 |
| 数据边界（空/超长/并发） | 空导入/空描述 400；标题截 200、公司名 ≤200、JD 保留正文；run 版本唯一约束 `(lead, version)` 兜底冲突（`IntegrityError` → 400 可重试）；候选最多 5 家、证据链接限白名单；每日抓取计数经 `LeadCrawlBatch` 聚合，并发下以事务串行写批次记录。 |

## 5. 13 项一致性自检

| # | 检查项 | 结果（过/缺） | 说明 |
|---|---|---|---|
| 1 | 顶层成功标准有模块承接 + 含结果型 SC | 过 | SC-0 结果型 OC-1 由 leads-domain/adapters/ui/verify 承接；SC-1..3 工件型对应 AC-1..10；changeClasses/riskLevel 已声明。 |
| 2 | 结果契约 active（stage_target/originalRef/OC 齐全） | 过 | 契约 #66 active，phase `2026-12-28-lead-mining`，stageTarget=deliverable，OC-1 字段齐全，与原方案对照已写。 |
| 3 | 每个模块三判据 | 过 | 4 模块均单一能力/一会话/依赖可 mock（适配器可注入 Fake，LLM 可注入 Fake）。 |
| 4 | 每个模块有接口契约 | 过 | services/adapters/UI 路由与 data 钩子/verify 脚本契约均写入模块卡。 |
| 5 | 跨模块契约有消费方与测试 | 过 | leads-domain→adapters/UI/脚本；测试 AC-1..5 + 金路径承接。 |
| 6 | 每个场景有模块与验收断言 | 过 | S-01..S-16 全映射模块 + AC/OC。 |
| 7 | 场景含首次使用/冷启动 | 过 | S-15：非作者按 `docs/leads/使用与验收.md` 隔离环境走查（OC-1），fresh-agent docs_only 复验。 |
| 8 | 非功能有落点 | 过 | 性能/安全/数据可靠性/可观测见 L0 非功能各条。 |
| 9 | 失败模式有降级/处理 | 过 | 每模块 failureMode 非空（400/403/404/502/429 与幂等/版本保留）。 |
| 10 | 选型有标准卡且 requiredVerification 落地 | 过 | leads-domain=`web-crud`、leads-ui=`ui-web`（UI-2 surface，沿用 DESIGN.md），requiredVerification 逐条落到 testLayers 与 AC；适配器/verify 写明不适用理由。 |
| 11 | 每模块有测试层级与验收命令 | 过 | qualityPlan 覆盖 OC-1 + AC-1..10：oracleType/method/data/negativeControls(≥1)/independence/bound/passRule 齐全；OC-1 by user+独立走查；routeCard L3/executionMode=mixed/uiScope=surface；UI-2 方向沿用既有 DESIGN.md（D22/D23 用户已选，不重开方向卡）并写质感/动效、视口矩阵含 1280、布局预算、区域×状态清单。无 knowledge/judgment。 |
| 12 | 上线才暴露清单已答 | 过 | 迁移/配置密钥/幂等/冷启动/运行中旧实例重启/权限/数据边界 7 项已答（含重启后烟测新路由 200 + 审计截图）。 |
| 13 | 复用有落点 + 不跨阶段宣称 | 过 | 复用清单到 id 级（lesson 306/285/278/282/297/298/299 + 资产 20/23/24/25/26/28/33/34）均 applied 带 convertedTo；外部 4 候选 rejected 带 reason；无零基比较缺口（无旧资产选型沿用）；本轮不跨阶段宣称，等阶段门通过后交付。 |
