---
status: current
date: 2026-12-28
stage_target: deliverable
contract_id: 66
project_id: 103
tasks: [51, 52, 53, 54, 55, 56]
---

# 实施计划：职位线索挖掘（Django 工作台纵切）· 2026-12-28

> 设计：`docs/plans/2026-12-28-lead-mining-design.md`；契约 `#66`；调研 `docs/research/2026-12-28-lead-mining-reuse.md`。
> 方式：每张卡先写/改测试（红）→ 最小实现（绿）→ 破坏验证（关键断言删/改必红）→ 回归。

## 任务与步骤

### 任务 51（AC-1, AC-6）：线索领域模型 + 四格式导入/去重 + 状态机/优先级 + 可见性 + 后台
1. 新增 app `hrp/leads`：`apps.py`、`__init__.py`、`constants.py`、`models.py`（`LeadPost`/`LeadMatchRun`/`EmployerCandidate`/`LeadCrawlBatch`）、`admin.py`；`config/settings/base.py` `LOCAL_APPS` 加 `hrp.leads`；生成迁移 `0001_initial.py`。
2. 先写 `tests/test_leads_import.py`（红）：模型字段/默认状态/优先级；粘贴 `字段：值` 块（含 `---` 分隔多条、`职位描述` 多行）；CSV（utf-8-sig + 中英表头）；JSON（list / `{jobs|items|data}` / 单对象）；HTML 快照（`application/ld+json` `JobPosting` 优先、`@graph`/list、回退 `<title>`+正文）；缺标题/缺正文 400 且整批 0 行；同 external_id/URL/指纹重复导入返回 duplicates 不新增；跨 team 同 dedup_key 独立；`for_user` 可见性（SELF/TEAM/ALL/superuser）；状态/优先级字段与 display。
3. 实现 `importers.py`（`LeadImportError`、`parse_posts`、`compute_dedup_key`、HTMLParser）与 `services.import_posts`；跑 `cd django && uv run pytest -q tests/test_leads_import.py` 通过。
4. 破坏验证：删除 `title`/`description` 必填校验、删除去重判断，对应测试必须变红。

### 任务 52（AC-2, AC-6）：JD 特征 + 多查询 + 服务端规则分 + LLM 候选对齐 + 版本化比对
1. 先写 `tests/test_leads_matching.py`（红）：`extract_features`（标题词/领域关键词/ASCII 词/短语/资历/年限/学历/城市）；`build_search_queries` ≤4 且含城市与职位；`score_candidate` 0–100 确定性（关键词/短语/标题/城市影响分值与命中点）；`align_llm_candidates`：缺 `candidates` 列表 → `ModelOutputError`；公司不在本次结果文本 → 丢弃；证据 URL 不在白名单/无有效证据 → 丢弃；置信度 高/中/低 与 high/medium/low 映射、非法 → low；模型给 score/status 被服务端重算/重置 pending；按公司去重保留高分、rank 1..n、cap 5；`services.match_lead`：缺描述 400；重跑 version 递增且旧 run/候选保留；lead new→pending_confirm 且不回退 confirmed/converted/excluded；Search/LLM 失败 502 不落行；`confirm_candidate`/`exclude_candidate`/`confirm_manual_company`/`set_priority`/`exclude_lead`/`convert_to_case` 行为与错误码（跨线索候选 404、已确认候选排除 400、未确认转案件 400、转案件幂等、JD 带入、审计）。
2. 实现 `features.py`、`alignment.py`、`prompts.py`、`services.py`（含 `match_lead` 等）；`FakeSearchProvider` 与 `FakeLLMClient._build_lead_match` 供测试/渲染（随任务 53 落文件，本卡先落最小可用）。
3. 跑 `cd django && uv run pytest -q tests/test_leads_matching.py` 通过。
4. 破坏验证：允许幻觉公司/去掉规则分重算/允许模型置 confirmed，对应测试必红。

### 任务 53（AC-3, AC-6）：可插拔适配器与降级
1. 先写 `tests/test_leads_adapters.py`（红）：
   - `FakeSearchProvider`：夹具含合成公司，查询命中返回、未命中返回空、limit 生效。
   - `HttpSearchProvider`：本地 `http.server` 假搜索端点（`POST /`、`{"query","limit"}`、Bearer key、响应 `{"results":[...]}`）；校验请求体/Authorization/limit；500/超时/非 JSON/结构非法 → `SearchError` 中文可读；非 http(s) base_url 拒绝；条目缺 title/非法 url 跳过；`get_search_provider` 按 `HRP_LEAD_SEARCH_BASE_URL` 切换（monkeypatch env），无 env 时 Fake。
   - `FakeLLMClient`：`NODE_KEY: lead_match` 返回合法 `candidates`（从 payload.results 生成 + 1 条幻觉候选）；`get_llm_client` 按 `HRP_LLM_BASE_URL` 切换（monkeypatch）。
   - `crawl_liepin`：默认关闭（无 env）→ `CrawlError` 400 且无写入；开启无 Cookie → 400；开启+Cookie+注入 fetcher 夹具 HTML → 解析入库并写 `LeadCrawlBatch`；重复内容计 duplicates；每日上限（`HRP_LIEPIN_DAILY_LIMIT=2` 或已有批次 fetched）用尽 → 429 且不超额入库；`limit_reached` 标记；管理命令 `crawl_liepin_leads` 默认关闭报可读 `CommandError`。
   - 失败无残留：`match_lead` 在搜索网关报错 / LLM 网关报错 / 模型结构非法时 502 且 `LeadMatchRun`/`EmployerCandidate` 行数不增。
2. 实现 `search_providers.py`、`fixtures/search_results.json`、`crawler.py`、`management/commands/crawl_liepin_leads.py`、`integrations/llm.py` 的 `_build_lead_match`/`name`。
3. 跑 `cd django && uv run pytest -q tests/test_leads_adapters.py` 通过。
4. 破坏验证：去掉默认关闭检查/每日上限/网关错误处理，对应测试必红。

### 任务 54（AC-4, AC-8）：工作台线索 UI
1. 先写 `tests/test_leads_views.py`（红）：匿名访问 `/leads/`、`/leads/import/`、`/leads/<pk>/` 及全部 POST → 302 登录；跨范围 GET 403 + `permission_denied` 审计、POST 403 无写入；不存在线索 404；列表统计/筛选（status/priority/q）与可见性；导入成功 PRG 与错误 400 横幅（内容保留）；详情渲染特征、查询、JD、`data-*` 钩子；匹配 POST → 新 run 与候选卡（含 `data-candidate-confidence`/`data-candidate-score`/命中点/`data-evidence-link`）→ 确认 → 状态已确认 → 转案件 302 `/cases/<id>/` 且 `Case.jd_text` 含 JD、线索回链 `data-case-link`、状态 converted；重复转案件不新增 Case；排除候选/排除已确认 400/手工确认/优先级非法 400/跨线索候选 404；首页显示可见线索数；`seed_demo` 幂等注入线索；`render_ui_snapshots --with-leads` 生成 `leads`/`lead_import`/`lead_detail` 且幂等。
2. 实现 `workbench/views.py`（`LeadListView`/`LeadImportView`/`LeadDetailView`/`LeadMatchView`/`LeadCandidateConfirmView`/`LeadCandidateExcludeView`/`LeadConfirmManualView`/`LeadPriorityView`/`LeadExcludeView`/`LeadConvertView`/`_LeadAccessMixin`/`HomeView` 线索计数）、`urls.py`、模板 `lead_list.html`/`lead_import.html`/`lead_detail.html`、`base.html` 导航、`home.html` 卡片、`workbench.css` 追加 token-only 样式、`seed_demo.py`、`render_ui_snapshots.py`（`--with-leads` + `UI_SNAPSHOT_WITH_LEADS` 在脚本映射）、`DESIGN.md` 补线索页 signature 与量测/验收。
3. 跑 `cd django && uv run pytest -q tests/test_leads_views.py tests/test_render_ui_snapshots.py` 通过（更新旧 snapshot 测试加 leads 页断言）。
4. 破坏验证：删除详情页候选 `data-candidate` 或证据链接断言必红；删除候选归属校验必红。

### 任务 55（AC-5, AC-6）：金路径脚本 + mock 网关 + 破坏验证 + 使用与验收文档
1. 先写 `docs/leads/使用与验收.md` 与扩展 `scripts/mock_llm_gateway.py`（`node=="lead_match"` → `build_lead_match_payload`：从 INPUT_JSON.results 构造 grounded 候选 + 1 条幻觉候选/坏 URL）。
2. 新写 `scripts/verify_lead_mining_flow.sh`（仿 `verify_firstcall_chain_flow.sh`）：隔离 SQLite/随机端口/mock 网关/curl 登录 CSRF；正例：未登录 302 → 登录 → 缺正文导入 400 无行 → 合法粘贴导入 302+列表含线索 → 重复导入计数不变 → 详情特征/开始比对（真实 HTTP 到 mock 网关）→ 候选 ≥1 且幻觉公司不出现 → 确认候选 → 重读已确认与证据链接 → 转案件 302 `/cases/<id>/` → 案件详情含 JD → 线索详情 `data-case-link` + converted → 重复转案件不新增 Case；负例：确认不存在候选 404、跨范围 demo_lead 访问演示顾问线索 403（列表不可见）、网关不可用 502 且无新增 run、server.log 无 500。
3. 跑 `bash scripts/verify_lead_mining_flow.sh` 与 `bash scripts/verify_firstcall_chain_flow.sh`、`bash scripts/verify_django_skeleton_flow.sh` 确保无回归；破坏验证（脚本删断言/改坏行为必非 0）。
4. 更新 `scripts/verify_django_ui_audit.sh` 支持 `UI_SNAPSHOT_WITH_LEADS=1` 传 `--with-leads`。

### 任务 56（AC-7..10, OC-1）：UI 三把审计 + 视觉评审 + 独立走查 + 证据 + 阶段门
1. 跑 `cd django && uv run python manage.py check && uv run python manage.py migrate --noinput && uv run python manage.py makemigrations --check --dry-run && uv run pytest -q && uv run ruff check --no-fix . && uv run ruff format --check .` 并修复差分。
2. `UI_AUDIT_PREFIX=2026-12-28-lead-mining bash scripts/verify_django_ui_audit.sh source` → 报告落 `docs/reviews/2026-12-28-lead-mining-ui-source.md`。
3. `UI_AUDIT_PREFIX=2026-12-28-lead-mining UI_AUDIT_PAGES="leads lead_import lead_detail" UI_SNAPSHOT_WITH_LEADS=1 bash scripts/verify_django_ui_audit.sh design` → 6 视口截图，修复 Blocker/High。
4. 同上参数 `mobile` → `docs/reviews/2026-12-28-lead-mining-mobile/`。
5. 读截图写 `docs/reviews/2026-12-28-lead-mining-ui-review.md`（必需章节）与 `docs/reviews/2026-12-28-lead-mining-ui-rubric.json`，跑 `review` 子命令通过；请求用户浏览器实操验收 OC-1/AC-10。
6. 独立走查：fresh-agent 只读文档（docs_only）在隔离环境走 OC-1，记录 walkthrough/verifier；`record_evidence` 写 AC-1..10 与 OC-1（OC-1 `by=user` + 用户回执、`verifier.kind=fresh_agent sourceAccess=docs_only independent=true`）；`complete_task` 51–56；`submit_stage_gate(103,"deliverable")`；`npm run release:check -- --project 103`；`record_review` 处理 nextActions。

## 验收命令（汇总）

```bash
cd django && uv run pytest -q tests/test_leads_import.py
cd django && uv run pytest -q tests/test_leads_matching.py
cd django && uv run pytest -q tests/test_leads_adapters.py
cd django && uv run pytest -q tests/test_leads_views.py
bash scripts/verify_lead_mining_flow.sh
cd django && uv run python manage.py check && uv run python manage.py migrate --noinput && uv run python manage.py makemigrations --check --dry-run && uv run pytest -q && uv run ruff check --no-fix . && uv run ruff format --check .
UI_AUDIT_PREFIX=2026-12-28-lead-mining bash scripts/verify_django_ui_audit.sh source
UI_AUDIT_PREFIX=2026-12-28-lead-mining UI_AUDIT_PAGES="leads lead_import lead_detail" UI_SNAPSHOT_WITH_LEADS=1 bash scripts/verify_django_ui_audit.sh design
UI_AUDIT_PREFIX=2026-12-28-lead-mining UI_AUDIT_PAGES="leads lead_import lead_detail" UI_SNAPSHOT_WITH_LEADS=1 bash scripts/verify_django_ui_audit.sh mobile
UI_AUDIT_PREFIX=2026-12-28-lead-mining UI_AUDIT_PAGES="leads lead_import lead_detail" UI_SNAPSHOT_WITH_LEADS=1 UI_REVIEW_FILE=docs/reviews/2026-12-28-lead-mining-ui-review.md UI_REVIEW_RUBRIC=docs/reviews/2026-12-28-lead-mining-ui-rubric.json bash scripts/verify_django_ui_audit.sh review
```
