---
status: current
date: 2026-12-28
stage_target: deliverable
contract_id: 70
project_id: 103
tasks: [66, 67, 68, 69, 70]
---

# 实施计划：触达工作台自动查找联系方式（A/B/C + 电话 a+b+c）· 2026-12-28

> 设计：`docs/plans/2026-12-28-outreach-lookup-design.md`；契约 `#70`（project 103，phase `2026-12-28-outreach-lookup`）；调研 `docs/research/2026-12-28-contact-lookup-providers.md`。
> 方式：每张卡先写/改测试（红）→ 最小实现（绿）→ 破坏验证（关键断言改坏必红）→ 回归。不改契约 #69 既有行为。

## 任务与步骤

### 任务 66（拆，AC-11）：调研 + 设计 + 计划 + 契约/任务卡
1. 服务商/合规调研落盘 `docs/research/2026-12-28-contact-lookup-providers.md`（官方来源 + 未核实项）。
2. 结果契约 #70（phase `2026-12-28-outreach-lookup`，stage_target deliverable，OC-1 + AC-1..12）与任务卡 66–70 创建。
3. 设计文档 `docs/plans/2026-12-28-outreach-lookup-design.md` 与本计划落盘。

### 任务 67（AC-1, AC-2, AC-3, AC-6）：领域模型 + 服务 + 三路来源适配 + 单测
1. 模型/迁移：`OutreachTarget.social_profiles`（JSONField default list）；`OutreachLookupRun`（target/sources/query_snapshot/errors/created_by/created_at）；`OutreachLookupCandidate`（target/run/source/provider/kind/value/label/source_url/evidence/status/created_by/created_at/adopted_at/adopted_by，唯一约束 target+source+kind+value）；迁移 `0002_*.py`；admin 注册。
2. 常量：`LOOKUP_SOURCES`/`LOOKUP_SOURCE_LABELS`、`LOOKUP_KINDS`/`LOOKUP_KIND_LABELS`、`LOOKUP_CANDIDATE_STATUSES`/labels、字段上限。
3. A 公开网页（`lookup_public_web.py`）：`fetch_public_page`（如需在 `link_import.py` 暴露公网抓取入口，内部复用 `validate_public_url`/`_default_fetch`，不改旧行为）；`extract_candidates(html, page_url)`；`collect_public_web_candidates`（贴入 URL ≤5 + 搜索网关候选；社交平台域名跳过抓取；卡片/解析错误为可读中文；允许注入 `fetcher`/`search_provider` 测试）。
4. B 第三方（`lookup_providers.py`）：`LookupCandidateData`/`ContactProvider`；`FakeContactProvider`（fixture `fixtures/lookup_demo.json`，仅显式 `HRP_CONTACT_PROVIDER=fake`）；`HttpJsonContactProvider`；`PeopleDataLabsProvider`；`get_contact_provider`（auto 未配置抛可读错误，绝不回退 fake）。
5. C 社交（`lookup_social.py`）：`derive_usernames`（原始用户名/邮箱前缀/github/linkedin slug；中文姓名不猜）；`collect_social_candidates` 复用 `firstcall.social_search.search_accounts`（可注入 `search_fn`），错误汇总可读中文。
6. 服务（`lookup_services.py`）：`run_lookup`（来源校验、部分失败隔离、去重、不写目标、审计）；`adopt_candidate`（email/linkedin/github/phone/social 落位、校验、phone 走 `record_phone_obtained`、declined 拒绝）；`dismiss_candidate`；`pending_candidates`/`latest_lookup_run`。
7. 先写测试（红）→ 实现（绿）：
   - `tests/test_outreach_lookup_services.py`
   - `tests/test_outreach_lookup_public_web.py`
   - `tests/test_outreach_lookup_providers.py`
8. 跑 `cd django && uv run pytest -q tests/test_outreach_lookup_services.py tests/test_outreach_lookup_public_web.py tests/test_outreach_lookup_providers.py`；全量门 check/migrate/makemigrations/pytest/ruff（旧测试 323 不回归）。

### 任务 68（AC-4）：工作台详情 UI + 路由 + 模板 + CSS + 视图测试
1. 视图：`workbench/outreach_lookup_views.py`（`OutreachLookupRunView`/`OutreachLookupAdoptView`/`OutreachLookupDismissView`，复用 `_OutreachAccessMixin`、`_render_outreach_detail`、`_outreach_detail_redirect` 或抽取公共 helper）；`urls.py` 3 条路由。
2. 详情上下文/模板：新增「自动查找联系方式」面板（来源勾选、公开链接 textarea、候选用户名 input、运行按钮；最近 run 错误列表；候选列表 with `data-lookup-*` 钩子 + 采纳/忽略表单；目标元信息「其他社交主页」链接；更新旧「不会自动抓取」文案）；样式追加 `.outreach-lookup*` token-only CSS（200% 字号不溢出、长值换行）。
3. `render_ui_snapshots --with-outreach`：详情快照注入演示候选（provider=`fake_demo`，仅本地写库，不发外部请求，幂等）。
4. `DESIGN.md` §4 补自动查找面板量测/签名/验收命令。
5. 先写 `tests/test_outreach_lookup_views.py`（红）→ 实现（绿）；更新 `tests/test_render_ui_snapshots.py` 断言；跑旧 `tests/test_outreach_views.py` 回归。

### 任务 69（AC-5, AC-12, AC-11 文档部分）：金路径脚本 + mock 网关 + 使用与验收 + D35 + 破坏验证
1. `scripts/mock_lookup_gateway.py`：本地 HTTP，`POST /contact/enrich` 返回可配对候选（email/phone/linkedin/social）；`GET /health`。
2. `scripts/verify_outreach_lookup_flow.sh`（仿 `verify_outreach_flow.sh`）：隔离临时 SQLite + `seed_demo` + mock LLM 网关 + `HRP_CONTACT_PROVIDER=http_json` 指向 mock lookup 网关 + 假 Maigret（`HRP_MAIGRET_BIN`）+ runserver + curl CSRF：
   - 新建仅姓名目标「周明」→ 详情渲染面板 → 运行查找（勾选 A/B/C；公开网页贴入 `http://127.0.0.1:...` 触发 SSRF 拒绝并作为可读错误展示；B 返回候选；C 返回具体站点候选）→ 候选落库/SQL 校验 → 采纳邮箱、领英、其他社交 → 忽略某候选 → 生成 4 轮序列 → 确认 → 标记第 1 轮已发送；
   - 新建仅姓名目标「陈岚」→ 运行查找（B 返回手机候选）→ 采纳电话 → status=phone_obtained、phone 保存、event、后续标记发送 400；
   - 负例：不勾来源 400 不落库；未配置第三方环境（另起 or 切 env 不现实——用 Django shell 或在另一目标上 `HRP_CONTACT_PROVIDER` 未设的默认服务端？脚本服务端 env 已设 http_json，可另跑 `manage.py shell` 校验或单测覆盖；脚本中至少验证 SSRF 拒绝、非法候选采纳、跨范围 403 无写入、跨目标候选 404、忽略后采纳 400、server.log 无 500）。
3. `docs/outreach/自动查找使用与验收.md`：场景/入口/环境变量/操作步骤/来源说明/电话采纳语义/边界与合规提示/验收清单/独立走查协议（docs_only，18 步内）/Q2 假设说明。
4. `docs/decisions.md` 追加 D35。
5. 破坏验证并落盘 `docs/reviews/2026-12-28-outreach-lookup-destructive.md`（6+ 项改坏→变红→恢复）。
6. 跑 `bash scripts/verify_outreach_lookup_flow.sh`、`bash scripts/verify_outreach_flow.sh`（回归）。

### 任务 70（AC-7..10, OC-1, AC-6）：全量门 + 三把 UI 审计 + 视觉评审/用户验收 + 独立走查 + 阶段门
1. 全量门：`cd django && uv run python manage.py check && uv run python manage.py migrate --noinput && uv run python manage.py makemigrations --check --dry-run && uv run pytest -q && uv run ruff check --no-fix . && uv run ruff format --check .`。
2. `UI_AUDIT_PREFIX=2026-12-28-outreach-lookup bash scripts/verify_django_ui_audit.sh source`。
3. `UI_AUDIT_PREFIX=2026-12-28-outreach-lookup UI_AUDIT_PAGES="outreach_list outreach_new outreach_detail" UI_SNAPSHOT_WITH_OUTREACH=1 bash scripts/verify_django_ui_audit.sh design`。
4. 同上 `mobile`。
5. 查看截图写 `docs/reviews/2026-12-28-outreach-lookup-ui-review.md` 与 `docs/reviews/2026-12-28-outreach-lookup-ui-rubric.json`；跑 `review` 子命令；请用户浏览器实操验收。
6. 独立走查：fresh-agent 只读 `docs/outreach/自动查找使用与验收.md`（docs_only）在隔离环境走查 OC-1。
7. vc-ymode：`record_evidence`（AC-1..12 与 OC-1，OC-1 `by=user` 带用户回执 + verifier fresh_agent docs_only independent）；`complete_task` 66–70；`submit_stage_gate(103,"deliverable")`；`npm run release:check -- --project 103`；`record_review` 处理 nextActions。

## 验收命令（汇总）

```bash
cd django && uv run pytest -q tests/test_outreach_lookup_services.py
cd django && uv run pytest -q tests/test_outreach_lookup_public_web.py
cd django && uv run pytest -q tests/test_outreach_lookup_providers.py
cd django && uv run pytest -q tests/test_outreach_lookup_views.py
bash scripts/verify_outreach_lookup_flow.sh
bash scripts/verify_outreach_flow.sh
cd django && uv run python manage.py check && uv run python manage.py migrate --noinput && uv run python manage.py makemigrations --check --dry-run && uv run pytest -q && uv run ruff check --no-fix . && uv run ruff format --check .
UI_AUDIT_PREFIX=2026-12-28-outreach-lookup bash scripts/verify_django_ui_audit.sh source
UI_AUDIT_PREFIX=2026-12-28-outreach-lookup UI_AUDIT_PAGES="outreach_list outreach_new outreach_detail" UI_SNAPSHOT_WITH_OUTREACH=1 bash scripts/verify_django_ui_audit.sh design
UI_AUDIT_PREFIX=2026-12-28-outreach-lookup UI_AUDIT_PAGES="outreach_list outreach_new outreach_detail" UI_SNAPSHOT_WITH_OUTREACH=1 bash scripts/verify_django_ui_audit.sh mobile
UI_AUDIT_PREFIX=2026-12-28-outreach-lookup UI_AUDIT_PAGES="outreach_list outreach_new outreach_detail" UI_SNAPSHOT_WITH_OUTREACH=1 UI_REVIEW_FILE=docs/reviews/2026-12-28-outreach-lookup-ui-review.md UI_REVIEW_RUBRIC=docs/reviews/2026-12-28-outreach-lookup-ui-rubric.json bash scripts/verify_django_ui_audit.sh review
```
