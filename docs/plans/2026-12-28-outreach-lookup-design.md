---
status: current
date: 2026-12-28
stage_target: deliverable
contract_id: 70
project_id: 103
tasks: [66, 67, 68, 69, 70]
---

# 设计文档：触达工作台自动查找联系方式（A 公开网页 + B 第三方数据 + C Maigret，电话 a+b+c）· 2026-12-28

> 需求卡：在既有「触达」工作台（契约 #69，已验收 deliverable）之上新增**自动查找联系方式**能力：对一个只有姓名/公司/职位的目标人选，人工触发运行 A 公开网页抓取 / B 第三方搜索与数据 API / C 复用 Maigret 社交检索（三者都做，电话侧 a 手工记录 + b 提取公开工作电话 + c 对接第三方电话数据都做），得到按来源标注的待核实候选（邮箱/电话/领英/GitHub/其他社交主页）→ 人工采纳/忽略 → 继续既有 4 轮触达流程。
> 关联：结果契约 `contracts #70`（project 103，phase `2026-12-28-outreach-lookup`，`stage_target=deliverable`）；前置契约 `#69`（phase `2026-12-28-outreach`，不修改）；服务商/合规调研 `docs/research/2026-12-28-contact-lookup-providers.md`；既有设计 `docs/plans/2026-12-28-outreach-design.md`；既有使用与验收 `docs/outreach/使用与验收.md`；计划 `docs/plans/2026-12-28-outreach-lookup.md`；设计契约 `django/DESIGN.md`。
> Route Card（code-flow）：`L3`；chain = `vc-research → ui-design（沿用既有 direction/tokens）→ vc-design → writing-plans → TDD → vc-test → vc-ship stage gate → record_review`；uiScope = `surface`（详情页面板增量）；executionMode = `mixed`。
> 用户对齐记录：用户 2026-12-28 指令「实际测试从给一个名字到拿电话/邮箱/社交联系全过程」→ 选择「先补自动查找能力再测」→ 数据来源「A+B+C 都做；调研服务商先关注金融领域」→ 电话边界原始答复「a d c 都做，c 调研相关的服务商」；因 Q2 选项只有 a/b/c，**按 a+b+c 全做**理解并在契约 `originalRef` 明示：a 自动查邮箱/社交 + 保留电话人工记录、b 允许提取公开工作电话、c 对接第三方电话数据（并调研服务商）。**若用户原意不同，可停在本阶段前调整。**

## 1. 顶层（L0）

- **一句话需求**：顾问在目标详情页点「自动查找联系方式」，系统按所选来源（公开网页 / 第三方数据 / 社交检索）查找并列出**带来源与原文链接的待核实候选**；顾问人工采纳邮箱/领英/GitHub/电话/其他社交主页（电话采纳即进入「已拿电话」），或用既有流程生成/外发 4 轮触达。
- **谁在什么时刻用**：猎头顾问（业务顾问团队 / 演示账号 `demo_consultant`）寻访到一位只有姓名（可含公司/职位）的目标人选，手头没有邮箱/电话/社交链接，准备先补齐联系方式再触达时；入口 `/outreach/<pk>/`（目标详情页新增面板）。
- **边界**：
  - 负责：`hrp/outreach` 新增 `OutreachLookupRun` / `OutreachLookupCandidate` 模型与迁移、`OutreachTarget.social_profiles`；`run_lookup`（来源选择/部分失败隔离/候选去重/审计）、`adopt_candidate`（邮箱/领英/GitHub/电话/其他社交落位）、`dismiss_candidate`；A 公开网页安全抓取与抽取（复用 `leads.link_import` 公网校验与安全抓取范式）；B 可插拔第三方适配（通用 HTTP JSON 网关 + People Data Labs 适配 + 显式演示 Fake）；C 复用 `firstcall.social_search` 的 Maigret 子进程适配；工作台详情页 UI、路由、模板、CSS、测试、金路径脚本、mock 网关、文档、三把 UI 审计与视觉评审。
  - 不负责（见契约 #70 nonGoals）：不自动登录/操作社交平台、不自动发私信/邮件/拨号；不抓取 LinkedIn/社交平台站内页面、不绕过登录/验证码/robots；不猜测/拼接/枚举邮箱或电话；不接真实付费第三方 API（无 Key 不发起调用，未配置不回退假数据）；不安装/捆绑 Maigret；不新增 Django 依赖；不改旧 `backend/`、`frontend/`、旧库数据；不改坏契约 #69 既有行为；不宣称完成 PIPL/GDPR/平台合规；不自动采纳/不自动写成事实；不做自动化决策；不把口述 20–30% 当 KPI。
- **结果契约对齐（#70）**：
  - OC-1（见契约）：顾问从「只有姓名」目标出发 → 运行自动查找 → 查看/采纳/忽略候选 → 电话采纳触发「已拿电话」与停止后续轮次；另一目标采纳邮箱/社交后生成/确认/标记发送 4 轮序列；全程无 500。
  - AC 表：AC-1 模型与服务；AC-2 公开网页安全抓取与抽取；AC-3 第三方适配 + Maigret 复用；AC-4 详情页 UI/权限；AC-5 隔离环境真实 HTTP 金路径脚本；AC-6 全量工程门；AC-7/8/9 三把 UI 审计；AC-10 视觉评审 + 用户验收；AC-11 文档落盘；AC-12 破坏验证记录。

## 2. 模块与接口契约（L1）

### 2.1 数据模型（`hrp/outreach/models.py` + 迁移 `0002_...`）

- `OutreachTarget` 新增：`social_profiles = models.JSONField("其他社交主页", default=list, blank=True)` — 元素 `{"platform": str, "url": str}`；仅采纳非领英/GitHub 社交候选时追加（按 url 去重）。
- `OutreachLookupRun`：
  - `target` FK(CASCADE, related_name="lookup_runs")；`sources` JSONField(list)；`query_snapshot` JSONField(dict)；`errors` JSONField(list of `{source, message}`)；`created_by` FK(user null)；`created_at` auto_now_add。
  - Meta ordering `["-created_at", "-id"]`。
- `OutreachLookupCandidate`：
  - `target` FK(CASCADE, related_name="lookup_candidates")；`run` FK(SET_NULL null, related_name="candidates")；
  - `source` choices：`public_web`(公开网页) / `third_party`(第三方数据) / `social`(社交检索)；
  - `provider` CharField(100)（如 `public_web`、`fake_demo`、`http_json`、`people_data_labs`、`maigret`）；
  - `kind` choices：`email` / `phone` / `linkedin` / `github` / `social`；
  - `value` CharField(500)；`label` CharField(200, blank)；`source_url` CharField(500, blank)；`evidence` TextField(blank)；
  - `status` choices：`pending`(待确认) / `adopted`(已采纳) / `dismissed`(已忽略)；
  - `created_by` FK(user null)、`created_at`、`adopted_at` nullable、`adopted_by` FK(user null)。
  - 去重约束：`UniqueConstraint(fields=["target","source","kind","value"], name="uniq_outreach_lookup_candidate")`；重复出现时复用已有行（若为 dismissed 不自动恢复为 pending，避免重复运行打断人工决定）。
  - Meta ordering `["status", "-created_at", "-id"]`（视图内再按来源/类型排序）。
- 枚举校验：`LookupError`（复用 `OutreachError`）对非法 source/kind、空 value、超长字段返回 400 中文错误。

### 2.2 服务接口（`hrp/outreach/lookup_services.py`）

- `run_lookup(*, target, user, sources: list[str], public_urls: str = "", usernames: str = "", fetcher=None, contact_provider=None, social_search=None) -> OutreachLookupRun`
  1. 校验 `sources` 非空且都在 `LOOKUP_SOURCES`（去重保序）；空→400「请至少选择一种查找来源」。
  2. 创建 run（query_snapshot 记录 name/company/position、urls、usernames、sources）。
  3. 依次执行来源，每个来源异常只记录到 run.errors（`{source, message}`），**不中断其他来源、不抛 500**：
     - `public_web`：调用 `lookup_public_web.collect_public_web_candidates(target, urls=..., fetcher=...)`（返回候选 + 可读错误列表；SSRF 拒绝/抓取失败记录错误）；
     - `third_party`：`lookup_providers.get_contact_provider()` → 未配置抛 `LookupSourceError("未配置第三方数据服务...")`；`enrich(target)` 返回候选；
     - `social`：`lookup_social.collect_social_candidates(target, raw_usernames=...)`（解析用户名列表/推导；空→可读错误；调用 `firstcall.social_search.search_accounts`）。
  4. 全部候选做格式/长度归一（邮箱正则校验、电话 `PHONE_RE` 校验、URL http/https 且长度上限；非法则丢弃或记录错误），写入 `OutreachLookupCandidate`（`get_or_create` 按 (target,source,kind,value) 去重；不强改已有状态）。
  5. 绝不修改目标字段；写审计 `outreach_lookup_run`（sources/候选数/错误数）。
  6. 返回 run（附带统计属性或视图另行聚合）。
- `adopt_candidate(*, target, candidate_id, user) -> OutreachLookupCandidate`
  1. 取候选 `filter(pk=candidate_id, target=target)`，不存在→404「候选不存在」。
  2. 状态必须 pending（已 adopted→400「该候选已采纳」；已 dismissed→400「该候选已忽略，不能采纳」）。
  3. 按 kind 落位（事务内）：
     - `email`：校验邮箱格式 → 写 `target.email`（覆盖旧值前记录 before）；
     - `linkedin`：校验 http/https URL → 写 `target.linkedin_url`；
     - `github`：校验 http/https URL → 写 `target.github_url`；
     - `phone`：校验 `PHONE_RE` → 调用 `services.record_phone_obtained(target=target, user=user, phone=value, note=f"自动查找采纳（来源：{source_label}/{provider}）")`（内部置 phone/status=phone_obtained/phone_obtained_at、停止 pending touches、建 event(kind=phone_obtained, detail=来源)）；同时 target 状态停止后仍允许采纳其他非电话字段？**规则**：目标已 declined 时拒绝所有采纳（400）；目标已 phone_obtained 时电话采纳再次调用 record_phone_obtained 会覆盖号码并把 detail 更新（允许，用于替换为更准确号码）——但注意 `record_phone_obtained` 允许 phone_obtained 状态（仅拒绝 declined）；`replied` 状态允许记录电话（原逻辑允许）。`target.status == declined` → 400「目标已拒绝，不能采纳联系方式」。
     - `social`：把 `{"platform": label or "社交平台", "url": value}` 追加到 `target.social_profiles`（url 去重；值必须是 http/https URL）。
  4. 候选标记 adopted + adopted_by/adopted_at；写审计 `outreach_lookup_candidate_adopt`；返回候选。
- `dismiss_candidate(*, target, candidate_id, user) -> OutreachLookupCandidate`：仅 pending 可忽略（否则 400）；置 dismissed；写审计 `outreach_lookup_candidate_dismiss`。
- `pending_candidates(target)` / `latest_lookup_run(target)` / `lookup_summary(run)` 供视图。
- 权限：视图层沿用 `_OutreachAccessMixin.get_target(pk, action="update")`（`assert_can_access` 跨范围 403 + `permission_denied` 审计）；候选按 `target=target` 过滤（跨目标 404）。

### 2.3 A 公开网页（`hrp/outreach/lookup_public_web.py`）

- `collect_public_web_candidates(target, *, urls: list[str], fetcher=None, search_provider=None) -> PublicWebResult(candidates, errors)`：
  - URL 来源：表单贴入的 URL（≤5 条，去重） + 若未提供 URL 或提供 `<5` 条时，用 `get_search_provider().search(f"{name} {company} {position}".strip(), limit=5)` 取前若干（search provider 异常只记录错误不阻断贴入 URL）；搜索夹具/provider=fake 时来源标注 provider=`public_web:demo_search` 或保持 `public_web` 并在 evidence 注明「演示搜索夹具」。
  - 对每个 URL：`validate_public_url`（复用 `link_import`）→ **跳过社交平台域名**（`linkedin.com`, `x.com`, `twitter.com`, `facebook.com`, `instagram.com`, `weibo.com`, `zhihu.com`, `maimai.cn`, `douyin.com`, `xiaohongshu.com`, `weixin.qq.com` 等，记录不抓取）→ `_default_fetch`（或注入 fetcher）→ 抽取。
  - 抽取实现（`extract_candidates(html, page_url)`）：
    - 邮箱：`mailto:`（`mailto:a@b.com?subject=...` 去参数）+ 文本正则 `[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}`（排除图片后缀如 `@2x.png` 误命中：域名后缀白名单外过滤/长度限制）；
    - 电话：`tel:` + 文本中「明显电话形态」：中国大陆手机 `1[3-9]\d{9}`、座机 `0\d{2,3}[-\s]?\d{7,8}`、国际 `+\d{1,3}[\s-]?\d{6,14}`；避开日期/编号（长度 7–20 位数字，仅接受上述形态）；统一保留原始展示（去空白）；
    - 社交链接：`href`/文本匹配 `linkedin.com/in/<slug>`（kind=linkedin）、`github.com/<user>`（排除 github.com 功能路径如 `/features`、`/pricing`、`/about` 等；kind=github）、其他常见平台（x.com/twitter.com/weibo.com/zhihu.com/douban.com/bilibili.com/t.me 等，kind=social，label=平台名）；
    - 去重（kind+value）；`source_url=page_url`；`evidence`=命中上下文片段（≤200 字）+ 站点标题；`label` 例如「公开网页」/平台名。
  - 不猜测邮箱模式、不枚举子页面（仅抓取给定/搜索返回的页面）、不携带 Cookie、不做 JS 渲染、不跟随站内深层链接。
- 安全复用：`validate_link_url`/`validate_public_url`/`_SafeRedirectHandler`/`_default_fetch`/`MAX_LINK_BYTES`/`DEFAULT_TIMEOUT` 来自 `hrp/leads/link_import.py`；若需公开入口，在 `link_import.py` 暴露 `fetch_public_page(url, *, timeout=...)`（内部调用现有 `_default_fetch`）而不改原有行为；继续使用 `LeadImportError` 异常映射为可读中文。**残余风险**：DNS 重绑定窗口存在于「解析校验→连接」之间（与既有 link_import 相同），在文档标注为未解决边界，不宣称完全防护。

### 2.4 B 第三方（`hrp/outreach/lookup_providers.py`）

- `LookupCandidateData` dataclass：`kind, value, label="", source_url="", evidence="", provider=""`。
- `ContactProvider` 协议：`name: str`；`enrich(target) -> list[LookupCandidateData]`。
- `FakeContactProvider`（`name="fake_demo"`）：读 `hrp/outreach/fixtures/lookup_demo.json`（按姓名/公司关键词匹配）返回演示候选，label 前缀「【演示数据】」；**仅 `HRP_CONTACT_PROVIDER=fake` 显式启用**。
- `HttpJsonContactProvider`（`name="http_json"`）：`base_url`（`HRP_CONTACT_PROVIDER_BASE_URL`）、`api_key`（`HRP_CONTACT_PROVIDER_API_KEY`，仅放 Authorization 头，不落库不打印）、`timeout`（`HRP_CONTACT_PROVIDER_TIMEOUT` 默认 10s）；POST JSON `{name, company, position, email, linkedin_url, github_url}`；响应 `{"results":[{kind,value,label,source_url,evidence}]}`；校验 results 为 list、kind 合法、value 非空；HTTP 错误/超时/非法 JSON/非 http scheme 抛 `LookupSourceError` 可读中文。
- `PeopleDataLabsProvider`（`name="people_data_labs"`）：base `HRP_PDL_BASE_URL`（默认 `https://api.peopledatalabs.com`）、key `HRP_PDL_API_KEY`、timeout `HRP_PDL_TIMEOUT`；`POST {base}/v5/person/enrich`，头 `X-Api-Key`、`Content-Type: application/json`；body 仅传非空 `{name, company, location?, profile?, email?, phone?}`（暂无 location；传 name/company/profile/email）；404 → 空列表；200 → 解析 `data`：`emails[].address`（kind=email）、`phone_numbers[]`（kind=phone，字符串/对象容错）、`profiles[]`（network/url → linkedin/github/social）、`linkedin_url`/`github_url` 兜底；`source_url` 用 profile url 或 `https://www.peopledatalabs.com`；evidence 标注 `PDL Person Enrichment`；错误按可读中文抛出。
- `get_contact_provider()`：
  - `HRP_CONTACT_PROVIDER` 显式：`fake` → Fake；`http_json` → 需 base_url 非空否则 `LookupSourceError("未配置第三方数据服务...")`；`pdl` → 需 `HRP_PDL_API_KEY` 非空否则错误；
  - `auto`（默认）：有 `HRP_PDL_API_KEY` → PDL；elif `HRP_CONTACT_PROVIDER_BASE_URL` → HttpJson；否则抛 `LookupSourceError("未配置第三方数据服务（可设置 HRP_PDL_API_KEY 或 HRP_CONTACT_PROVIDER_BASE_URL；本地演示可显式设 HRP_CONTACT_PROVIDER=fake）")`。
  - **未配置绝不回退 fake**。

### 2.5 C 社交（`hrp/outreach/lookup_social.py`）

- `derive_usernames(target, raw_usernames: str) -> list[str]`：
  - 解析逗号/空白分隔的用户名（最多 3 个，每个 ≤64，ASCII 用户名规则与 `firstcall.social_search.USERNAME_RE` 一致；非法项忽略/错误提示）；
  - 若为空：从 `target.email` 前缀（若有，按 `normalize_query` 规则）、`target.github_url` path 首段、`target.linkedin_url` slug（`/in/<slug>`）推导；去重；
  - 中文姓名无法推导时不猜测；返回空列表由调用方给出可读错误「Maigret 只支持英文用户名/邮箱前缀，请填写候选用户名」。
- `collect_social_candidates(target, *, raw_usernames="", search_fn=None) -> SocialResult(candidates, errors)`：
  - 对每个 username 调用 `firstcall.social_search.search_accounts(username)`（可注入 `search_fn` 测试）；捕获 `SocialSearchError` 汇总为可读错误（未安装/超时/失败）；
  - `SocialCandidate` 映射：kind=linkedin（site 含 LinkedIn 且 url 含 linkedin.com/in）、github（github.com）、其他 kind=social；value=url；label=site；source_url=url；evidence=material_content 摘要（≤200）+「待人工核实」；provider="maigret"；
  - **绝不落 FirstCall 材料、不写数据库**（原模块只读）。

### 2.6 视图、路由、模板、CSS

- 路由（`workbench/urls.py`）：
  - `outreach/<int:pk>/lookup/` → `OutreachLookupRunView`（POST）
  - `outreach/<int:pk>/lookup/candidates/<int:candidate_id>/adopt/` → `OutreachLookupAdoptView`（POST）
  - `outreach/<int:pk>/lookup/candidates/<int:candidate_id>/dismiss/` → `OutreachLookupDismissView`（POST）
- 视图（建议新文件 `hrp/workbench/outreach_lookup_views.py`，复用 `_OutreachAccessMixin` / `_render_outreach_detail` / `_outreach_detail_redirect` 或等价 helper；避免循环 import 时把公共 helper 留在 `outreach_views.py`）：
  - 全部 `LoginRequiredMixin`；目标 `get_target(pk, action="update")`；候选 `filter(pk=candidate_id, target=target)` → 不存在/跨目标 404（`OutreachError(status=404)` 渲染详情页 404 或 `Http404`？既有模式：`OutreachError(msg, status=404)` 用 `_render_outreach_detail(..., status=404)`；保持与 `OutreachFactDeleteView` 一致）。
  - POST 成功 → PRG `?notice=lookup_run|lookup_adopt|lookup_dismiss`；异常 `OutreachError` → 详情页带 `error_message` + 状态码（400/403/404/502）。
  - 表单字段：`sources`（多选 checkbox，值 `public_web`/`third_party`/`social`，默认勾选 `public_web`+`third_party`+`social`？默认全选更符合「点一下就查」，但公开网页无 URL 会走搜索网关/FakeSearch（演示）——默认勾选 `public_web`+`third_party`+`social` 可；未配置第三方只显示错误不伪造）；`public_urls`（textarea，≤5 行）；`usernames`（text，逗号分隔）。
- 详情上下文新增：`lookup_sources`（选项 + 是否已配置/提示）、`lookup_candidates`（pending + 最近已处理？列表按状态分组展示：待确认在前，已采纳/忽略可折叠或仅计数）、`latest_lookup_run`（errors 展示）、`lookup_notices`。
- 模板（`outreach_detail.html`）新增 section（放在目标面板之后、事实素材之前）：
  - 标题「自动查找联系方式」+ 说明（仅人工触发；结果均为待核实候选；不自动抓取社交平台；不猜测邮箱；A/B/C 来源说明 + 第三方配置状态提示）。
  - 表单：三个 checkbox（label 带来源说明）、公开链接 textarea（placeholder `https://... 每行一条，最多 5 条`）、候选用户名 input（`例如 linjia-demo, lin.jia（英文用户名/邮箱前缀；姓名不能直查）`）、提交按钮「开始自动查找」（`.btn--primary`）。
  - 最近一次查找错误列表（若有 `latest_lookup_run.errors`）：每条 `来源：错误信息`，用 `.badge`/`.chain-muted`，`role="status"`。
  - 候选列表（`data-lookup-candidates`，每项 `data-lookup-candidate data-candidate-id data-candidate-kind data-candidate-source data-candidate-status`）：类型徽标 + 值（邮箱/电话纯文本；URL 可点击）+ 来源徽标 + provider 标签（`fake_demo` 显示「演示数据」）+ 待核实徽标 + 来源链接 + evidence 摘要 + 采纳/忽略表单（仅 pending 显示；已采纳显示「已采纳」+ adopted 时间；已忽略显示「已忽略」）。
  - 采纳按钮文案按类型：邮箱→「采纳邮箱」、电话→「采纳电话（标记已拿电话）」、领英→「采纳领英」、GitHub→「采纳 GitHub」、其他社交→「采纳社交主页」。
  - 目标元信息增加「其他社交主页」列表（`target.social_profiles` 链接）。
  - 更新旧文案「系统不会自动抓取社交平台或猜测联系方式」→「自动查找结果只作为待人工核实候选，不猜测/不拼接；采纳后才写入目标，仍不自动外发。」
- CSS：仅追加 token-only `.outreach-lookup*`/`lookup-*` 类到 `workbench.css`（复用既有 `.panel`, `.form`, `.field`, `.badge`, `.btn`, `.outreach-subgrid`；新增 candidate 列表行布局、来源徽标换行、长 URL/邮箱 `overflow-wrap:anywhere`，保证 200% 字号不溢出）。
- `render_ui_snapshots`：outreach 详情现有快照自动带上面板；为让截图展示候选，可让 `render_ui_snapshots --with-outreach` 运行一次演示查找（用显式 fake provider/fake maigret？audit 脚本环境不设 fake；可以选择不展示候选或注入演示候选到数据库）→ 方案：在 `_ensure_outreach_sequence` 后调用 `run_lookup` 使用**直接构造的演示候选**（写入 `OutreachLookupCandidate`，provider=`fake_demo`，不触发外部请求），保证截图中有候选列表可评审。需要在测试中断言幂等。

### 2.7 环境变量（文档 + `使用与验收.md`）

| 变量 | 默认 | 说明 |
|---|---|---|
| `HRP_CONTACT_PROVIDER` | `auto` | `auto`/`fake`/`http_json`/`pdl`；`fake` 仅演示 |
| `HRP_CONTACT_PROVIDER_BASE_URL` | 空 | 通用 JSON 网关地址 |
| `HRP_CONTACT_PROVIDER_API_KEY` | 空 | 通用网关 Bearer（不落库不打印） |
| `HRP_CONTACT_PROVIDER_TIMEOUT` | `10` | 秒 |
| `HRP_PDL_API_KEY` | 空 | PDL Person Enrichment Key |
| `HRP_PDL_BASE_URL` | `https://api.peopledatalabs.com` | 测试可指向本地 mock |
| `HRP_PDL_TIMEOUT` | `10` | 秒 |
| `HRP_LEAD_SEARCH_BASE_URL` / `HRP_LEAD_SEARCH_API_KEY` | 空 | 复用既有搜索网关（A 的候选 URL 来源） |
| `HRP_MAIGRET_BIN` / `HRP_MAIGRET_TIMEOUT` / `HRP_MAIGRET_TOP_SITES` | `maigret` / 60 / 500 | 复用既有 Maigret 适配 |

### 2.8 测试与验收设计

- `tests/test_outreach_lookup_services.py`（AC-1）：run_lookup 来源校验/部分失败隔离/去重/不自动写目标；adopt email/linkedin/github 校验与落位；adopt phone → 状态/停止轮次/事件/后续发送 400；adopt social → social_profiles 去重；dismiss 与状态约束；跨目标候选 404；declined 拒绝采纳；审计动作；模型约束。
- `tests/test_outreach_lookup_public_web.py`（AC-2）：validate 拒绝 `file://`、`http://127.0.0.1`、`http://10.0.0.1`、带账号密码、非法端口；重定向到内网被拒（mock）；内容超 2MB/非 html 拒绝；抽取 mailto/文本邮箱（排除 `@2x.png`）、tel/手机/座机/国际电话、linkedin/github/其他社交外链；跳过 LinkedIn 抓取；最多 5 URL；不猜测（页面只有 `lin.jia@` 不产出）；错误映射可读中文。
- `tests/test_outreach_lookup_providers.py`（AC-3）：Fake 仅显式启用且标演示；auto 未配置 → 可读错误不返回假；HttpJson 成功/超时/HTTP 错误/非法 JSON/非 list/非法 kind；PDL 用本地 mock HTTP server（或 monkeypatch urlopen）验证请求头/body 与映射（emails/phone_numbers/profiles/linkedin_url/github_url/404 空/401 错误）；social derive_usernames（邮箱前缀/github/linkedin/原始用户名/中文不猜/非法过滤）与 search_accounts 注入返回映射/未安装错误/超时错误。
- `tests/test_outreach_lookup_views.py`（AC-4）：匿名 POST 302 无写入；跨范围 GET/POST 403 + 审计无写入；不存在目标 404；非法来源/空来源 400；运行成功 302、候选渲染与来源/provider 标签、错误提示渲染；采纳邮箱/电话/社交/领英/GitHub 302 与 DB 断言；已忽略候选采纳 400；忽略 302；跨目标候选 404；详情页旧钩子仍在；`render_ui_snapshots` 幂等与含候选断言。
- `scripts/verify_outreach_lookup_flow.sh`（AC-5）：隔离 SQLite + seed + 两个仅姓名目标 + 本地 mock LLM 网关 + 本地 mock 第三方网关（`scripts/mock_lookup_gateway.py`，暴露 `POST /contact/enrich` 返回邮箱/电话/linkedin/其他社交）+ 假 Maigret + runserver + curl；流程与负例如契约所述。
- 破坏验证（AC-12）：记录到 `docs/reviews/2026-12-28-outreach-lookup-destructive.md`（至少 6 项：去掉 `validate_public_url` 调用、adopt 时直接写目标不校验、run_lookup 单来源异常不捕获、未配置 provider 回退 fake、跨范围 `assert_can_access` 删除、phone adopt 不调用记录流程 → 对应测试变红）。
- UI 审计（AC-7..10）：prefix `2026-12-28-outreach-lookup`，三页 `outreach_list outreach_new outreach_detail`，`UI_SNAPSHOT_WITH_OUTREACH=1`；新写 review/rubric。

## 3. 一致性自检（设计→任务→验收）

1. OC-1 的每一步（打开详情→运行查找→查看候选/错误→采纳/忽略→电话状态/停止→生成/确认/发送）在 UI 视图测试 + 金路径脚本都有对应断言。
2. A 的 SSRF 防护、跳过社交平台站内、不猜邮箱在 AC-2 单测 + AC-5 负例。
3. B 的未配置不伪造、Fake 仅显式、错误可读在 AC-3 单测 + AC-5 负例。
4. C 的复用既有适配器与中文姓名限制在 AC-3 单测 + 验收文档。
5. 电话 a+b+c：手工入口保留（旧测试回归）、公开电话候选（AC-2/AC-1）、第三方电话候选（AC-3/AC-5）、采纳走 `record_phone_obtained` 并停止轮次（AC-1/AC-5）。
6. 契约 #69 既有 18 项金路径脚本与 323 项测试不回归（AC-6 + 回归命令）。
7. UI 三把审计 + 视觉评审 + 用户验收 + fresh-agent 独立走查 + 阶段门（AC-7..10/OC-1）。
8. 未核实项（服务商真实 API 未实测、Maigret 未安装/实网未验证、合规未法务确认）写入验收文档与 `unverifiedItems`，不宣称已合规/已实测服务商。
