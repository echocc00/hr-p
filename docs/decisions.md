# 决策记录（append-only）

> 只追加，不改旧行内容；被推翻时只把旧行「状态」改成 `被取代 → Dn`，再追加新行。
> 状态：`提议` / `已定` / `被取代 → Dn` / `废弃`

| # | 日期 | 决策 | 理由与依据 | 可逆性 | 状态 |
|---|---|---|---|---|---|
| D1 | 2026-12-26 | 新工程落在仓库内 `django/`；旧 `backend/`、`frontend/` 保留对照，不删不改、不 import | 用户拍板「仓库内新目录，旧代码暂留对照」；切换完成前删除属不可逆操作 | 可逆（删目录即回退） | 被取代 → D36 |
| D2 | 2026-12-26 | 技术栈：Python 3.14 + Django 5.2.20 LTS + cookiecutter-django 2026.12.24（c05a986）+ django-unfold 0.113.0 + psycopg[binary] 3.3.11 | 方案 A1 选型（再对比报告 §7.2/§10.5 实跑）；`psycopg[c]` 无 pg_config 编译失败改 binary；模板默认 Django 6.0.11 显式降为 5.2.20 | 可逆（改 pyproject） | 已定 |
| D3 | 2026-12-26 | 本 phase `stageTarget=toolchain`：全蓝图 11 域模型 + 页面骨架 + 三把 UI 审计；不引入 Celery/Redis worker、前端构建链、Dockerfile（`use_docker=n`） | 用户拍板「全蓝图设计+页面骨架，业务闭环留后续 phase」；契约 #61 | 可逆 | 已定 |
| D4 | 2026-12-26 | 11 域 = 9 业务域（rubric/cases/diagnosis/callprep/recording/verdict/firstcall/feedback/integrations）+ accounts + audit；行级 `data_scope` 直接作用 `cases.Case`，其余域经 `case` 外键继承可见性 | 避免在各域冗余 owner/team；范围仅 Case 有归属字段（设计 §3 域口径） | 可逆（后续可加字段） | 已定 |
| D5 | 2026-12-26 | 数据范围语义：`for_user` 1=仅本人、2=本组及子组∪本人、3=全部、superuser=全部、匿名=空；`team=None`+scope=2 退化为 scope=1；`bulk_update/delete_for_user` 只作用于可见行（过滤不可见 id 不抛错）；越权对象详情 403 并写 `permission_denied` 审计 | S-4 明确化；避免空指针 500 与对象不存在/无权混淆 | 可逆 | 已定 |
| D6 | 2026-12-26 | `AuditLog` 只追加：已有 pk 的 `save()`、`QuerySet.update/delete`、实例 `delete()` 均抛 `PermissionError`；`log_event` 对 `password/token/secret/api_key` 键脱敏；`user_login_failed` 只记 username 不记密码 | S-8；AC-3 负例 | 可逆 | 已定 |
| D7 | 2026-12-26 | 登录路由 `/login/`（`workbench:login`，Django `LoginView`）、`/logout/`（`workbench:logout`）；allauth `/accounts/` 保留不冲突；`LOGIN_URL="workbench:login"` | 解决设计 S-3 与计划路由冲突（评审指出）；统一 workbench 命名空间 | 可逆 | 已定 |
| D8 | 2026-12-26 | 工作台样式落 `django/hrp/static/workbench/css/{tokens,workbench}.css`；`hrp/workbench/templates/workbench/*.html`；视觉走 `ui-design`（enterprise-dense + workbench + 6 步进度轨 signature）；字体偏离 plex-family 用系统字体栈 | 离线环境不下载外网字体；UI-SPEC（AC-6..9）；评审指出静态路径冲突已统一 | 可逆 | 已定 |
| D9 | 2026-12-26 | DB 默认：`local`/`test` 未设 `DATABASE_URL` 时 SQLite（文件 / 内存）；`production` 保持 PostgreSQL 且缺 `DATABASE_URL`/`POSTGRES_DB` 启动即抛 `ImproperlyConfigured`；sites 0003 迁移序列更新仅 PostgreSQL 执行 | 测试/冷启动不依赖外部 PG（AC-1/OC-1）；SQLite 无序列 | 可逆 | 已定 |
| D10 | 2026-12-26 | `django/pyproject.toml` 的 ruff `lint.ignore` 追加 `COM812`（与 `ruff format` 冲突）；`django/tests/` 加 `__init__.py` 与 `ALLOWED_HOSTS` 测试默认 | ruff formatter 官方建议；管理命令渲染快照用 `SERVER_NAME=127.0.0.1` 避免 DisallowedHost | 可逆 | 已定 |
| D11 | 2026-12-26 | 新 phase `2026-12-26-firstcall-chain` 契约 #62：`stage_target=deliverable`；「首轮深度沟通转化」5 节点链路作为案件详情主流程（简历分析→网搜→动力/阻力分析→沟通要点→结构化话术），原 6 步面试流程保留次级入口 `/cases/<pk>/interview/`；不改旧 `backend/`/`frontend/` | 用户 2026-12-26 拍板（控制台看不到目标路径节点，只看到面试流程；stage_target 选 deliverable）；逐字稿 01:01:12–01:18:58 排第一的场景 | 可逆（保留 6 步路由） | 已定 |
| D12 | 2026-12-26 | 新增 `firstcall.FirstCallNode`（case/node/version/input_payload/output_payload/upstream_refs/is_stale/stale_reason/created_by/created_at；唯一约束 case+node+version）；`FirstCallMaterial` 扩展 `credibility` 与五类来源（web_person/web_company/market/internal/other）；保留 `FirstCallBrief/FirstCallPoint` 不动（兼容旧测试/后台） | 每个路径节点要有显式输入/输出快照与版本；旧模型不删避免不可逆 | 可逆（加字段/加表） | 已定 |
| D13 | 2026-12-26 | 节点串联口径：`UPSTREAM = {resume_analysis: [], web_research: [], analysis:[resume_analysis, web_research], talking_points:[resume_analysis, web_research, analysis], script:[talking_points]}`；下游生成要求上游最新节点存在且非 stale，否则 400 可读提示；任一节点重新生成后，其所有下游最新行标记 `is_stale=True` + `stale_reason` | 用户要求「通过输入和输出把路径串起来」；过期标记防止用旧上游产出冒充最新结果 | 可逆 | 已定 |
| D14 | 2026-12-26 | LLM 适配器落 `hrp/integrations/llm.py`：默认本地 `FakeLLMClient`（确定性假模型，无外网）；设 `HRP_LLM_BASE_URL` 时走 OpenAI 兼容 `/chat/completions`（`HRP_LLM_API_KEY`/`HRP_LLM_MODEL`/`HRP_LLM_TIMEOUT`，stdlib urllib）；`LLMError`→502 可读错误且不落库；`scripts/mock_llm_gateway.py` 扩展 5 节点场景供 E2E 走真实 HTTP 适配器 | 用户选「LLM 适配器 + 本地假模型」；当前环境无真实网关；不新增依赖 | 可逆 | 已定 |
| D15 | 2026-12-26 | 对齐口径（复用 lesson 285）：节点 1/2 facts 由服务端重编号（R*/W*）；节点 2 source_id 必须 ∈ 输入材料白名单且来源/可信度按输入覆盖；节点 3 强制 10 动力 M1–M10 + 10 阻力 R1–R10；节点 4 强制 10+10+必确认四项 C1–C4，`basis_fact_ids` 清洗 + 空则「待核实」，所有点 `verdict=待确认/strength=""/evidence=""`；节点 5 话术字段结构校验 + probes/reframes key 合法；模板常量测试读模板 v1 文档逐字比对 | AI 只预判不判定；模型输出不合模板拒绝落库 | 可逆 | 已定 |
| D16 | 2026-12-26 | UI 主流程：`/cases/<pk>/` 渲染 5 节点链路 + 最终结果区（模板 `_firstcall_chain.html`）；`/cases/<pk>/first-call/` 复用同一链路做聚焦页；表单用标准 POST+PRG（CSRF）并保留总览锚点；复用既有 tokens/组件类，无裸色/裸 px 字号/固定宽度；`django/DESIGN.md` 增加「5 节点链路」signature 与量测 | UI-2 surface 义务（ui-design + 三把审计器 + 视觉评审）；用户要求主流程即链路 | 可逆 | 已定 |
| D17 | 2026-12-26 | 沟通要点判定回填：节点 4 输出中 20 点可经 POST 更新 `verdict(命中/排除/待确认)`/`strength(强/中/弱/"")`/`evidence`；非法 key/枚举 400；原地更新当前版本 output_payload；节点 5 重新生成时输入快照包含最新判定（命中的动力优先、排除的阻力不再耗时间） | 逐字稿「试探排除」+ 模板 v1 判定口径；AI 只预判、顾问签字 | 可逆 | 已定 |
| D18 | 2026-12-26 | 验收工具：新增 `scripts/verify_firstcall_chain_flow.sh`（隔离 SQLite + 假 LLM 网关作为真实 HTTP 适配器 + curl 登录）；`scripts/verify_django_ui_audit.sh` 支持 `UI_AUDIT_PREFIX`/`UI_AUDIT_PAGES`/`UI_SNAPSHOT_WITH_CHAIN` 并以 test settings 渲染带链路快照；`render_ui_snapshots` 增加 `first_call` 页与 `--with-chain`；`verify_django_skeleton_flow.sh` 对齐新主流程（5 节点 + `/interview/` 6 步） | 新契约 AC-5/AC-7..10 需可执行命令；lesson 298 快照用 test settings | 可逆 | 已定 |
| D19 | 2026-12-26 | 移动端审计修复：`workbench/base.html` 增加 focusin/`visualViewport` 时滚动聚焦字段入可见区（键盘弹起不遮挡输入框）；`.table-wrap` 加 `contain: paint` 防宽表把根文档 `scrollWidth` 撑宽（200% 字号）；首页/登录页文案更新为已接入 5 节点链路；验收文档按独立走查摩擦澄清措辞 | mobile-audit 首轮在 case_detail 报 2 HIGH（keyboard-ios 聚焦字段 402.5..521.9 超出可用区 508；200% 字号 scrollWidth 698 > 390），修复后 5 页 0 findings | 可逆（CSS/模板/文案） | 已定 |
| D20 | 2026-12-27 | 节点 4 判定表宽屏修复：`.chain-points` 控件统一 44px 高并设最小宽度（判定/强度 select `5.5rem`、证据 input `16rem`）；节点 4 网格在桌面改为单列，判定表占整行宽度，依据列 `white-space: nowrap` | 1280 视口走查发现下拉只显首字、证据截断；仅加最小宽度会使表格 704px 溢出 555px 右栏并出现表内横向滚动/证据框裁切；单列后表格 968px 与容器等宽、根文档 `scrollWidth=1280`，重跑三把审计：design-audit low 为 login 1/home 1/case_detail 2/first_call 2（`touch-target-comfort` 消失），mobile-audit 5 页 0 findings | 可逆（CSS） | 已定 |
| D21 | 2026-12-27 | 网搜来源新增第六类 `social_platform`「社交平台」（D12 五类扩为六类，模型 choices / 常量 / 迁移 / 下拉 / 徽标 / 节点 2 快照一致）；节点 2 新增人工触发 Maigret 检索助手 `POST /cases/<pk>/first-call/social-search/`（HTMX partial + 非 HTMX 整页）：进程外 subprocess 调用 `HRP_MAIGRET_BIN`（默认 `maigret`），固定参数 `--json simple/--folderoutput/--no-autoupdate/--no-recursion/--no-color/--no-progressbar/--timeout/--top-sites/--exclude-tags porn,dating`，禁用 `--ai`/`--cloudflare-bypass`/`--use-disabled-sites`/`--all-sites`；服务只读不落库，候选经独立表单 POST 既有材料添加接口（`source_type=social_platform`、可信度=中）人工确认后落库；邮箱仅取 `@` 前前缀推导用户名并明示非直查；不做邮箱枚举、不查泄露库 | 用户 2026-12-27 选定「加类型+Maigret助手」方案；调研 `docs/research/2026-12-27-social-platform-reuse.md`（Maigret MIT 0.6.7 隔离实装）；真实 0.6.7 复核无 `--confidence` 且 simple JSON 无置信度字段，故移除假置信度，只保留 `status=Claimed` 且 `http(s)` URL 并按站点 rank 排序；实测 top10≈7.6s、top500≈28.5s；不新增 Django 依赖、不改旧栈 | 可逆（移除视图/模板块并回退迁移选项） | 已定 |
| D22 | 2026-12-27 | 全项目 UI 重设计采用 A 案卷台（Dossier Desk）：`macro workbench` + `style editorial` + `pairing news-public` + `signature content-crossfade`；重写 workbench `tokens.css`/`workbench.css` 与模板（5 节点用原生 `<details>` 默认折叠已完成/未就绪节点，当前/待生成/过期节点展开；最终简报置顶只放摘要 + 8 条话术锚点目录，话术正文只在节点 5；chip 两行网格；节点 2/3/4 桌面独占整行；本地拉丁 woff2 + 暗色 semantic）；管理后台保留 Unfold 结构，通过 `UNFOLD["COLORS"]`/`STYLES` + `admin.css` + 项目级模板覆盖 `navigation_user.html`/`related_widget_wrapper.html`（`role=menu`/键盘/username）统一纸面与墨蓝；审计改同源快照服务器（`scripts/ui_snapshot_server.py`）+ 13 页（工作台 9 + admin 4，`UI_SNAPSHOT_WITH_CHAIN=1`） | 用户 2026-12-27 选定 A 案卷台方向；ui-design retrofit 路径基线 `docs/reviews/2026-12-27-redesign-baseline.json`；验收：ui-source-audit 32 files 0 high/0 medium/1 low；design-audit 13 页 78 张 0 high/critical/blocker（admin 7 low）；mobile-audit 13 页 65 张 0 high/medium（admin 3 low）；1280 守卫 2 页 PASS；ci-gate 0 新增/2 baseline gone；wiring 0 丢失/32 new；覆盖率 68/68、36/42、11/11；六轴 27/30；评审 `docs/reviews/2026-12-27-redesign-ui-review.md`；不改旧 `backend/`/`frontend/`、不新增依赖与构建链、保留全部审计/测试钩子 | 可逆（回退 token/模板/设置与审计脚本；覆盖的两处 Unfold 模板可删） | 已定 |
| D23 | 2026-12-27 | 在 D22 A 案卷台基础上按用户要求做视觉层修订（`.design-log.json` 记录 `style=warm-tactile`，沿用 `workbench`/`news-public`/`content-crossfade` 以保留信息架构，`--accept-overlap`）：配色改 Claude 官网暖色（bg `#F0EEE6`/surface `#FFFFFF`/subtle `#FAF9F5`/ink `#141413`/muted `#5E5D59`/accent 用可达 AA 的 clay 深阶 `#A84A2E`/logomark `#D97757`/focus `#C46849`/primary action 官方墨色药丸，dark semantic 同步）；圆角改为 xs 4/sm 10/md 16/lg 24/pill 999，面板/节点/登录卡圆角+暖棕双层轻影，去掉顶栏 2px 硬线与卡片硬顶条，按钮/徽标/输入/导航/步骤轨统一软圆角；表格重排：节点 2 事实表 6→5 列、节点 3 动力/阻力表 8→4 列（要点含预判/依据、试探问题含轻问/深问、命中信号、抓手/消除方向）、节点 4 判定表 7→5 列（要点、预判与依据、判定、强度、原话/证据），原字段与可见标签全部保留，`table.chain-points`/20 组 `judgment-*` 控件/for/id/name/data-* 钩子不变；`case_list`/`rubric_list` 桌面软边圆角表格、≤48rem 改字段行卡片；节点 2 输入表单限宽 38rem；移动端 shell `auto 1fr` 消除 rail 空白；UNFOLD COLORS 改奶油 base + 陶土 primary、`admin.css` 同步并设 `--border-radius` 10px | 用户 2026-12-27 明确要求「配色参考 Claude code 官网配色、表格排版更易读、优化边框与圆角」；保持全部业务功能/文案/信息架构/钩子与零新增依赖；验收基线 `docs/reviews/2026-12-27-claude-warm-baseline.json` 与 wiring；三把尺子 + 1280 守卫 + 看图迭代 + coverage/六轴/评审 + pytest/ruff/两条金路径全绿；cream-terracotta tell 按用户 brief 保留并在 DESIGN.md/评审记录 concern；旧 `backend/`/`frontend/` 不动 | 可逆（回退 tokens/workbench/admin CSS、settings COLORS、模板列组与文档） | 已定 |
| D24 | 2026-12-28 | 新建纵切 app `hrp.leads`（契约 #66，phase `2026-12-28-lead-mining`，`stage_target=deliverable`）：4 模型 `LeadPost` / `LeadMatchRun` / `EmployerCandidate` / `LeadCrawlBatch`（唯一约束 `(team,dedup_key)`、`(lead,version)`、`(run,company)`）；四格式导入（paste/csv/json/html，HTML 优先 JSON-LD `JobPosting`）；规范字段 title/publisher/city/salary/experience/education/source_url/external_id/description/published_at；缺标题或缺 JD 正文整批 400 不落库；去重键 `external_id > 归一化 source_url > sha256(title\|city\|publisher\|description)`（库内同 team/owner + 批内去重）；`LeadPost.objects = ScopedQuerySet.as_manager()` 沿用 `for_user` 行级可见性与 `assert_can_access`（越权 403 + `permission_denied` 审计）；不新增第三方依赖（stdlib `html.parser`/`urllib.request`） | 用户对齐「导入优先 + 合成脱敏夹具 + 不实抓」；复用 firstcall 领域/对齐/审计范式（lesson 306/285/资产 23/24）；缺正文整批拒绝避免半成品线索；去重避免重复导入膨胀线索库 | 可逆（删除 `hrp/leads` app、迁移与工作台路由/模板） | 已定 |
| D25 | 2026-12-28 | 匹配信任边界（服务端强制对齐）：JD 确定性特征（title_terms/keywords/phrases/seniority/years/education/city）+ ≤4 条查询；服务端规则分 `score_candidate` 0–100（标题词 30 + 完整标题 15 + 城市 10 + 关键词 30 + 短语 10 + 学历/年限 5）重算，不采用模型分值；候选公司名（归一化）必须出现在本次搜索结果文本、证据 URL 必须 ∈ 本次结果 URL 白名单（`result_ids` 支持 R* 编号）、无有效证据丢弃、置信度仅 高/中/低（非法降 `low`）、候选恒 `pending`、模型不能确认线索、最多 5 家按 `(-score, confidence, company)` 排序去重；比对事务写 `version=max+1` 保历史，线索 `new→pending_confirm` 不回退；搜索/LLM/结构失败 502 不落半成品；确认/排除/手工确认/优先级/排除/转案件错误码与审计按服务契约；转案件需已确认雇主、幂等返回原 Case、`Case(code="LEAD-{pk:04d}" 冲突加序号, title="{company} · {title}"[:200], jd_text=description)` | AI 只预判、顾问确认（逐字稿与契约 nonGoals 3）；lesson 285 服务端对齐防幻觉/防越权字段；版本化留输入快照可追溯；转案件幂等防重复建档 | 可逆 | 已定 |
| D26 | 2026-12-28 | 可插拔适配器与降级：搜索默认 `FakeSearchProvider`（夹具 `hrp/leads/fixtures/search_results.json`：沪东期货有限公司/申江期货股份有限公司 + 干扰项远山网络科技有限公司），设 `HRP_LEAD_SEARCH_BASE_URL` 切通用 HTTP JSON 网关（`POST` 到 base_url 本身，body `{"query","limit"}`，Bearer `HRP_LEAD_SEARCH_API_KEY`，响应 `{"results":[...]}`，超时 `HRP_LEAD_SEARCH_TIMEOUT`）；LLM 默认 `FakeLLMClient` 新增 `lead_match` 节点（从 payload.results 构造 grounded 候选 + 1 条幻觉候选），设 `HRP_LLM_BASE_URL` 走既有 OpenAI 兼容网关；猎聘抓取 `crawler.crawl_liepin` + 管理命令 `crawl_liepin_leads` 默认关闭（`HRP_LIEPIN_ENABLED` 未设/非真即 400 不写入），需 `HRP_LIEPIN_COOKIE`，每日上限 `HRP_LIEPIN_DAILY_LIMIT`（默认 50）按当日 `LeadCrawlBatch.fetched` 聚合、用尽 429 不超额入库，默认 fetcher 用 `HRP_LIEPIN_SEARCH_URL`（http/https），可注入 fetcher 夹具（仍须 env 开启但不起网络）；`scripts/mock_llm_gateway.py` `node=="lead_match"` 返回同构 grounded + 幻觉/坏 URL 候选 | 用户对齐「先留框架接口、默认夹具、不新增依赖、不实抓」；反爬告警 50–60 条/天 → 默认靠导入 + 抓取默认关闭 + 每日 50 上限；幻觉候选用于验收对齐丢弃 | 可逆（env 切换/移除适配器） | 已定 |
| D27 | 2026-12-28 | 工作台线索 UI：新增 `/leads/`（`LeadListView` 统计卡 + 状态/优先级/关键词筛选 + 列表 + 空态）、`/leads/import/`（仅 paste/csv/json/html 四格式 + 400 保留内容横幅 + PRG `?imported=N&duplicates=M`）、`/leads/<pk>/`（JD + 特征/查询 + 比对 + 候选卡 + 确认/排除/手工确认/优先级/排除/转案件）与 10 条路由；全 POST 登录+CSRF+PRG（成功 `?notice=<code>` 或转案件跳 `/cases/<pk>/`）；沿用 `django/DESIGN.md` warm-tactile tokens/组件类（新增 `.lead-*` token-only 样式，无裸色/裸 px 字号/固定像素宽度/`transition: all`）；侧栏加「线索」入口、首页加「职位线索」统计卡；`seed_demo` 幂等注入 2 条合成线索；`render_ui_snapshots` 新增 `--with-leads` 生成 `leads`/`lead_import`/`lead_detail`（manifest 含 `lead_id`）；`scripts/verify_django_ui_audit.sh` 支持 `UI_SNAPSHOT_WITH_LEADS=1` | UI-2 surface 义务（三把审计 + 六轴视觉评审）；复用既有组件与钩子范式（lesson 278/298/299、资产 28/33）；不重开设计方向卡（沿用 D23 warm-tactile） | 可逆（回退视图/路由/模板/CSS 追加段） | 已定 |
| D28 | 2026-12-28 | 验收与文档：新增隔离金路径脚本 `scripts/verify_lead_mining_flow.sh`（12 项：未登录 302/Csrf、登录、缺正文 400、合法导入+重复导入、详情特征、比对候选含证据且幻觉/坏 URL 丢弃、确认候选、不存在候选 404、转案件 JD 带入+回链+幂等、跨范围 403+审计、LLM 网关失败 502 无残留、`server.log` 无 500）；`docs/leads/使用与验收.md`（场景/口径/环境变量/验收命令/OC-1 12 步独立走查/边界）；`django/DESIGN.md` 补线索页 signature 与量测/验收命令；视觉评审 `docs/reviews/2026-12-28-lead-mining-ui-review.md` 与六轴 `-ui-rubric.json` 由 `review` 子命令校验；不宣称匹配准确率（校准另立 judgment 契约） | 契约 #66 AC-5/AC-7..10/OC-1 需可执行命令与文档；金路径脚本覆盖正例+负例+权限+网关失败；独立走查按 `docs_only` 协议 | 可逆 | 已定 |
| D29 | 2026-12-28 | 在契约 #67（phase `2026-12-28-lead-mining-fetch`）追加两种取数：① 导入新增 `source_kind="url"`（链接导入，`hrp/leads/link_import.py`）：每行一条 http/https 链接、最多 20 条，`urllib.request` 10s 超时 + 2MB 上限，`validate_public_url` 解析全部 IP 拒绝内网/环回/链路本地/保留/组播/云元数据地址与非 http(s)/账号密码，重定向逐跳校验（最多 3 跳），猎聘域名识别挑战/软 404/停招，解析 JSON-LD `JobPosting`（兼容裸换行）回退 `job-intro-content`，非猎聘页仅 JSON-LD；整批 `validate_items` 失败 400 且 0 行落库，错误带「第 N 条链接」前缀；复用既有去重/审计；模型迁移 `leads/0002_alter_leadpost_source_kind_url.py`。② 猎聘「猎头发布」低频实抓（`hrp/leads/crawler.py` + 管理命令 `crawl_liepin_leads --keyword --city [--max-pages --page-size --user]`）：POST 公开 PC 搜索接口 `api-c.liepin.com/api/com.liepin.searchfront4c.pc-search-job`（`jobKind=1`、`currentPage` 0 起、`pageSize` 40、X-Fscp 头、Chrome UA、可选 Cookie）只留 `jobKind=1` 卡片，逐条抓取 `liepin.com` 详情页并合成线索（卡片薪资/发布猎头/城市优先，详情给 JD），写 `LeadCrawlBatch` + `lead_crawl` 审计；默认关闭（仅需 `HRP_LIEPIN_ENABLED=1`，Cookie 可选）；每日上限默认 50 按当日 `LeadCrawlBatch.fetched` 聚合（429）；最小间隔默认 1500ms；遇挑战页（`wow.liepin.com`/`transit.html`/短页无锚点）立即 `CrawlError(429)` 且不落半成品；软 404/停招计入 `skipped`；重复卡片/已入库跳过详情请求 | 用户 2026-12-28 指令「导入支持链接、支持实抓猎聘、调研有无开源/API」；调研 `docs/research/2026-12-28-liepin-crawl-api.md` 实测公开 PC 搜索接口 `jobKind=1` 与详情页 JSON-LD/`job-intro-content` 可用；官方 MCP 无猎头筛选/JD 详情且需个人 token，第三方付费 API 按量计费，开源仓库 license/维护不足，按 nonGoals 不接入不新增依赖；不绕过验证码/风控、不用代理池账号池；2026-12-28 隔离临时 SQLite 实测 `fetched=2 imported=2`（2 条猎头发布线索含 JD/URL） | 可逆（删除 link_import/crawler 增量、迁移 `0002` 与导入选项 `url`；环境变量关闭即停用实抓） | 已定 |
| D30 | 2026-12-28 | 契约 #67 验收与文档：`scripts/verify_lead_mining_flow.sh` 由 12 项扩为 14 项（新增链接导入选项可见 + `file://`/`127.0.0.1` 拒绝 400 不落库；实抓默认关闭管理命令报错且不写批次）；`docs/leads/使用与验收.md` 补链接导入/实抓口径、环境变量、实抓 smoke 记录与 §5.1 增量走查；新增调研 `docs/research/2026-12-28-liepin-crawl-api.md`、视觉评审 `docs/reviews/2026-12-28-lead-mining-fetch-ui-review.md` 与六轴 `...-ui-rubric.json`；三把 UI 审计用新前缀 `2026-12-28-lead-mining-fetch`（页面 `lead_import`）复跑并落盘；OC-1/OC-2/AC-10 用户验收（`by=user`）与阶段门/发布门待用户确认后记录 | 契约 #67 AC-1..AC-10 需可执行命令与落盘证据；负例与默认关闭纳入金路径防回归；用户验收按 `by=user` 不与实现者自证混同 | 可逆 | 已定 |
| D31 | 2026-12-28 | 契约 #67 本人验收与阶段门：按用户指令在隔离临时 SQLite 完成 OC-1（真实猎聘详情链接链接导入正例/重复/SSRF 负例）、OC-2（默认关闭 + 限额 2 低频实抓 fetched=2 imported=1 duplicates=1 + 第二次每日上限拒绝）与 AC-10（逐张复核 lead_import 6 视口 + mobile 5 张截图与评审报告 Ship 25/30），证据记 #69/#70（by=user），`submit_stage_gate(deliverable)` 返回 gate #22 `verdict=pass`、blockers=[]；文档中的「待回执」同步更新为已完成验收 | 用户 2026-12-28 明确指令「请按契约 #67 在隔离环境完成 OC-1、OC-2、AC-10 本人验收（by=user）并记录证据，提交 deliverable 阶段门」；隔离验收全部真实执行并保留输出；未绕过验证码/登录风控、未使用代理池/账号池 | 可逆（证据与阶段门记录在 vc-ymode；如验收需重跑可追加证据） | 已定 |
| D32 | 2026-12-28 | 契约 #67 发布门与收尾：`npm run release:check -- --project 103 --json` 退出 0（`allowed=true`、`action=release`、`requiredStage=deliverable`、`currentStage=deliverable`、`blockers=[]`）；契约 #67 状态说明：vc-ymode `contracts.status` 仅 `active\|superseded`、无 `completed` 字段，故契约保持最新 `active`（不改 `superseded`，否则 `getActiveContract` 取不到且 `release:check` 会阻断），以 `currentStage=deliverable` + `releaseGate.action=release` 表示已完成；`record_review` 收尾写入教训 #307/#308/#309（模式层，自动入 active 池，`curation.needsAction=[]`、`stageClaimCheck.ok=true`），处理 `nextActions`：8 条晋升候选已 `promote_lesson` 为 L3 资产 #40–#47，`promotionCandidates=[]`；`docs/leads/使用与验收.md` 验收记录同步补发布门结果 | 用户 2026-12-28 指令「提交契约 #67 的发布门（release），并将契约状态更新为已完成」；vc-ship §8 收尾要求处理 `record_review` 的 `nextActions`；不直接改 vc-ymode 数据库、不伪造不存在的 `completed` 状态 | 可逆（vc-ymode 记录与教训/资产为追加；资产可归档） | 已定 |
| D33 | 2026-12-28 | 离线回放基线扩样与口径：新增合成/脱敏已标注夹具 `django/hrp/leads/fixtures/replay_labeled_cases.json`（30 条：1 条既有演示快照 + 29 条分档样本 easy 12 / medium 6 / hard 6 / very_hard 3 / no_candidate 3）；`scripts/replay_lead_match.py` 支持 `--fixture`（可重复，与 `--db` 并用，`--dedupe` 跨库/夹具去重），报告新增 `fixtures`/`group_metrics` 并输出分组指标；基线 n=30：Top1 召回 56.7%、Top3 80.0%、MRR 0.6817、Top1 误报 37.0%（10/27 有候选样本）、候选误报 69.0%（58/84）、无候选 3 条；`django/tests/test_leads_replay.py` 固化夹具形状与基线断言 | 用户 2026-12-28 指令要求把已标注线索样本从 1 条扩到 20–50 条并重跑稳定基线；现有库存已标注仅 1 条，采用可复跑的合成/脱敏夹具并按难度分档（避免全对无区分度）与负例/无候选/缺 `features`/公司名归一化合并等边界样本；只衡量固定 `input_snapshot` + 服务端规则分重排，不外推真实准确率/召回率；不改评分规则/旧代码、不新增依赖 | 可逆（删除夹具与 `--fixture` 支持并回退测试与文档） | 已定 |
| D34 | 2026-12-28 | 多轮个性化触达工作台（契约 #69，phase `2026-12-28-outreach`）：新增 `hrp/outreach`（5 模型：OutreachTarget/OutreachFact/OutreachSequence/OutreachTouch/OutreachEvent + 迁移 0001）与服务；固定 4 轮节奏由服务端 `ROUND_SPECS` 生成（D1 邮件→D3 领英/GitHub 社交短消息（无社交链接回落邮件）→D5 邮件→D7 邮件），模型只填文案；服务端强制对齐（轮次/渠道/天数服务端固定、邮件轮必填标题正文、社交轮忽略标题、超长截断、`basis_fact_ids` 只保留输入事实白名单且依据由服务端从事实表派生、无事实标「通用」、模型状态字段忽略）；版本化（重生成 version+1，旧草稿/已确认序列 superseded 且其 pending 轮次 skipped）；状态机（确认序列 new→active；仅最新已确认序列 pending 轮次可标记发送，重复发送/未确认/停止后 400；记录回复/拿到电话/拒绝停止剩余 pending 轮次并禁止再发送/生成；拿到电话须填 3–32 位数字/空格/+/-/括号号码）；发送适配器默认关闭（`DisabledEmailSender`；`HRP_SMTP_*`+`HRP_OUTREACH_SEND_ENABLED=1` 且 host/port/from 完整才返回 `SmtpEmailSender`；stdlib smtplib；密码仅 env 不落库不打印不写审计；失败不写事件不改状态；社交轮不可系统发送）；工作台三页（`/outreach/` `/outreach/new/` `/outreach/<pk>/` + 13 路由，PRG `?notice=`，沿用 warm-tactile tokens/`.outreach-*` token-only 样式）+ 侧栏「触达」/首页「触达目标」卡；`seed_demo` 幂等注入演示目标+2 条事实；`render_ui_snapshots --with-outreach` 生成三页快照（`UI_SNAPSHOT_WITH_OUTREACH=1`）；验收 `tests/test_outreach_{services,alignment,sender,views}.py` + 隔离金路径 `scripts/verify_outreach_flow.sh`（18 项含负例）+ mock 网关 `outreach_sequence` 节点 + `docs/outreach/使用与验收.md` + 破坏验证 7/7 变红；口述「20–30% 拿到电话」按待核口述处理，页面仅显示本库观察性计数（已拿电话/目标总数）不作基准/KPI；不自动登录/私信社交平台、不抓取枚举邮箱电话、不实发真实邮件、不接真实 LLM 商、不改旧栈与既有链路 | 用户 2026-12-28 指令与 ask 对齐（独立触达工作台 / 预留发送适配器默认关闭 / FakeLLM+合成夹具 / `stage_target=deliverable`）；逐字稿 01:21:04–01:27:32；服务端对齐与状态机护栏复用 lesson 285/303 与资产 36/42/44/45；UI-2 surface 沿用 D23 warm-tactile 不重开方向卡 | 可逆（新增 app/迁移/路由/模板/CSS 追加段/脚本/文档；env 关闭即停用发送与真实网关） | 已定 |

## D35 触达工作台自动查找联系方式（契约 #70，phase `2026-12-28-outreach-lookup`）· 2026-12-28

| 项 | 内容 |
|---|---|
| 决策 | 在既有触达工作台（契约 #69）之上新增**人工触发的自动查找联系方式**能力：A 公开网页（复用 `leads.link_import` 公网校验/安全抓取 + 明示信息抽取，跳过社交平台站内，最多 5 链接，不猜测邮箱）、B 第三方数据适配器（`FakeContactProvider` 仅显式 `HRP_CONTACT_PROVIDER=fake` 且标演示数据；`HttpJsonContactProvider` 通用 JSON 网关；`PeopleDataLabsProvider` Person Enrichment；`auto` 未配置抛可读提示绝不回退 fake）、C 社交检索（复用 `firstcall.social_search` Maigret 子进程，英文用户名/邮箱前缀/链接推导，中文姓名不猜）；电话按 a+b+c 全做（保留手工记录、公开页抽取公开工作电话候选、第三方返回电话候选，采纳走 `record_phone_obtained` 并停止剩余轮次）；新增 `OutreachLookupRun`/`OutreachLookupCandidate` 模型 + `OutreachTarget.social_profiles`（迁移 0002），候选全部待人工核实、不自动采纳/不自动写目标、唯一键 (target,source,kind,value) 去重且重复运行不恢复 dismissed；工作台详情页新增「自动查找联系方式」面板（来源勾选/公开链接/候选用户名/运行错误/候选采纳-忽略/已处理折叠/其他社交主页元信息）与 3 条 POST 路由（PRG + notice，跨范围 403+`permission_denied`、跨目标候选 404、已拒绝目标拒绝采纳）；`render_ui_snapshots --with-outreach` 幂等注入 3 条演示候选；`scripts/mock_lookup_gateway.py` + `scripts/verify_outreach_lookup_flow.sh`（14 项）+ `docs/outreach/自动查找使用与验收.md` + 调研文档；破坏验证 9/9 变红 |
| 依据 | 用户 2026-12-28 指令「实际测试从给一个名字到拿电话/邮箱/社交联系全过程」→ 选择「先补自动查找能力再测」→ 数据来源 A+B+C 都做、调研先关注金融领域；Q2 原始答复「a d c 都做，c 调研相关的服务商」，因选项仅 a/b/c 按 a+b+c 全做理解并在契约 #70 `originalRef` 与验收文档明示为假设；调研 `docs/research/2026-12-28-contact-lookup-providers.md`（官方来源 + 7 条未核实项）；设计 `docs/plans/2026-12-28-outreach-lookup-design.md`；计划 `docs/plans/2026-12-28-outreach-lookup.md`；UI 只预判不判定、不伪造数据、候选人工确认复用既有教训与资产 |
| 可逆性 | 可逆（新增模型/迁移/模块/路由/模板/CSS 追加段/夹具/脚本/文档；关闭 env 即停用第三方与社交来源，不修改契约 #69 既有行为；不新增 Django 依赖、不改旧 backend/frontend；不安装 Maigret；无真实付费 API 调用） |
| 状态 | 已定 |

## D36 旧 FastAPI 栈移出 main、根许可证与旧密钥轮换提醒 · 2026-12-31

| 项 | 内容 |
|---|---|
| 决策 | 旧 FastAPI 栈（`backend/`、`frontend/`、`docker/`）从 `main` 删除；冻结副本保留在 tag `v0.1.0-fastapiadmin-maintenance` 与分支 `maintenance/fastapiadmin`，查阅或回滚从冻结副本取，不改写 git 历史。仓库根新增 `LICENSE`（专有许可，All rights reserved，版权人 2026）。旧栈 `frontend/web/.env` 中曾跟踪的 `VITE_LOCK_ENCRYPT_KEY` 随 `frontend/` 从 `main` 移除，但历史提交中仍可检索：若该值曾用于任何真实环境，视为已暴露并尽快轮换；`.gitignore` 注释同步修正 |
| 依据 | 用户 2026-12-31 确认：旧栈不再在 `main` 维护但保留冻结副本；根许可证采用专有 All rights reserved（版权人 2026）；不重写 git 历史、不删除本地 `django/.env` |
| 可逆性 | 需回旧栈时从冻结 tag/分支恢复（不重写历史）；许可证变更需版权人决定 |
| 状态 | 已定 |

## D37 仓库包装、CI 与文档瘦身 · 2026-12-31

| 项 | 内容 |
|---|---|
| 决策 | 新增 `.github/workflows/ci.yml`：`lint-and-test-sqlite`（ruff lint/format、mypy、`manage.py check`、`makemigrations --check --dry-run`、pytest）、`test-postgres`（PostgreSQL 17 service 跑 pytest）、`env-example-smoke`（复制 `.env.example` 后 check/migrate/seed_demo）；重写 `.gitignore` 与 `django/.gitignore`（环境模板例外、`staticfiles/.gitkeep` 例外、本地私有资料忽略）；`docs/reviews` 删除 609 张 png（保留 md/json），挑 3 张代表图至 `docs/screenshots/{home,leads,outreach-detail}.png` 供 README 展示；根 `README.md`、`django/README.md`、`docs/README.md`、`Makefile`、`scripts/` 对齐 Django 栈；历史文档显式标注历史状态（`docs/security/upstream-tracking.md`、`eval/README.md`、`docs/reviews/2026-12-29-vc-audit-hrp.md` 复核状态块；验收文档「固定快照」措辞修正） |
| 依据 | 用户 2026-12-31 确认全量整改 ①②⑤；审计 F13；公开仓库体积与可读性 |
| 可逆性 | 可逆（文档/CI/脚本/展示图；已删截图可从 git 历史取回） |
| 状态 | 已定 |

## D38 安全边界统一（注册、TLS、SSRF、链接 scheme、CSP、电话、错误码）· 2026-12-31

| 项 | 内容 |
|---|---|
| 决策 | ① 默认关闭自助注册：`ACCOUNT_ALLOW_REGISTRATION = env.bool("DJANGO_ACCOUNT_ALLOW_REGISTRATION", False)`。② SMTP STARTTLS 显式传 `ssl.create_default_context()` 校验证书。③ 公网链接抓取先解析并校验全部 IP，再固定连接到已校验 IP（保留 Host/SNI 与证书校验），显式 `ProxyHandler({})` 禁用环境代理，重定向逐跳校验，拒绝混合 DNS 与跳转私网。④ 模板动态链接只允许 http/https（`hrp/integrations/urls.py` + `is_http_url` 过滤器 + 导入/服务层后端校验）。⑤ 新增 CSP 中间件：`script-src 'self' 'unsafe-eval'`（不含 script `unsafe-inline`，保留 `unsafe-eval` 供 Alpine，`style-src` 保留 `unsafe-inline`），模板内联脚本外置为 `theme-init.js`/`workbench.js`。⑥ 电话校验统一为 `is_valid_phone_number`（7–20 位数字、最长 32 字符、仅数字/空格/+/-/括号）。⑦ 社交检索失败按类型返回 400/503/504/502/429，HTMX 失败片段带 `X-HTMX-Error-Fragment: 1`。⑧ `X-Request-ID` 审计落库截断至 64 字符 |
| 依据 | 审计 F1/F2/F5/F9/F10；新发现 `javascript:` 链接与内联脚本注入面 |
| 可逆性 | 可逆（中间件/过滤器/常量与模板外置脚本可回退；注册与 CSP 配置可用环境变量/设置调整） |
| 状态 | 已定 |

## D39 资源与并发护栏（长任务闸、登录限速、行锁与原子复核）· 2026-12-31

| 项 | 内容 |
|---|---|
| 决策 | ① 长任务统一走 `hrp.integrations.long_tasks` 并发闸：全局默认 2（`HRP_LONG_TASK_MAX_CONCURRENCY`）、每用户默认 1（`HRP_LONG_TASK_MAX_PER_USER`）、槽位 TTL 300s、写过期时间、Redis 下 Lua 原子释放、缓存故障 fail-open；补齐长任务入口（firstcall 节点生成、社交检索、线索比对、链接导入抓取、触达序列生成、触达邮件发送、自动查找联系方式共 7 个调用点）。② 登录限速：账号 5 次 / IP 20 次 / 锁 300s（`HRP_LOGIN_*` 可配），超限 429 + `Retry-After`，缓存故障 fail-open，经 signals 接线。③ 触达目标写操作行锁与字段同步（`lock_target`/`sync_target_fields`）；自动查找候选采纳/忽略在事务内原子复核。④ `gunicorn.conf.py` worker timeout 默认 330s，与槽位 TTL 300s 配套 |
| 依据 | 审计 F3；并发闸入口遗漏与登录暴力尝试风险 |
| 可逆性 | 可逆（环境变量可调；移除中间件/signal 接线即回退） |
| 状态 | 已定 |

## D40 外部边界、配置加载与工程化（响应上限、异常脱敏、本地 env、mypy）· 2026-12-31

| 项 | 内容 |
|---|---|
| 决策 | ① 新增 `hrp/integrations/http.py::read_limited`（默认 5MB 上限、分块循环读上限+1、超限抛 `ResponseTooLargeError`），接入 LLM、搜索与第三方联系方式适配器。② 未受控异常只写日志（记录类型，traceback 仅 debug 级），对外统一固定安全文案；受控 `OutreachError`/`SearchError.message` 保留。③ `local.py` 先加载本地 `.env` 再导入 base，支持 `HRP_DISABLE_LOCAL_ENV=1` 跳过与 `HRP_LOCAL_ENV_FILE` 指定替代文件；`production` 不经 local 加载。④ Maigret 子进程只传白名单环境变量（保留 PATH/HOME/TMPDIR/LANG/代理/CA 等，不继承应用密钥）。⑤ `seed_demo` 在 `DEBUG=False` 且未传 `--force` 时拒绝执行。⑥ mock 网关默认只绑 `127.0.0.1`。⑦ UI 审计脚本去除硬编码本机路径（`UI_DESIGN_DIR` 为空时清晰报错）。⑧ 落地 `lookup_summary(run)` 并供触达详情页使用。⑨ mypy 清零（162 个源文件 0 错误）并纳入 CI 与 `Makefile` `typecheck` |
| 依据 | 审计 F4/F6/F8/F12/F14；新发现 Maigret 环境继承、演示种子误跑生产、mock 网关监听地址与脚本硬编码路径 |
| 可逆性 | 可逆（各模块独立；环境变量/命令行开关可调） |
| 状态 | 已定 |

## D41 配置与部署配套（env 模板、生产设置、gunicorn、Dockerfile）· 2026-12-31

| 项 | 内容 |
|---|---|
| 决策 | ① 重写 `django/.env.example`：默认 Fake 本地模式（FakeLLM + 本地搜索夹具），可直接复制为 `.env` 跑通；真实网关/博查/数据库/可选集成全部注释占位，不含真实值。② 新增 `django/.env.production.example`：生产必填项（`DJANGO_SECRET_KEY`、`DJANGO_ADMIN_URL`、`DJANGO_ALLOWED_HOSTS`、`DATABASE_URL`、`REDIS_URL` 等）+ 可选集成 + Gunicorn 变量，占位符为空。③ `production.py`：`SECURE_HSTS_SECONDS` 默认一年可配（`DJANGO_SECURE_HSTS_SECONDS`）；邮件后端可切换（默认 Django SMTP，`anymail.backends.mailgun.EmailBackend` 仅在显式选中时才要求 `MAILGUN_*`）。④ 新增 `django/gunicorn.conf.py`（bind/workers=2/timeout=330/graceful_timeout/keepalive 等 env 可配）。⑤ 根新增 `Dockerfile`（`python:3.14-slim` + uv 0.13.10，CMD 先 `collectstatic` 再 gunicorn）与 `.dockerignore`。⑥ 新增 `django/staticfiles/.gitkeep`（消除 pytest 目录缺失警告，并提供 collectstatic 目标目录） |
| 依据 | 审计 F7；全量整改 ⑥；部署模板不含真实密钥 |
| 可逆性 | 可逆（新增模板与配置；生产设置改动可由环境变量还原旧行为） |
| 状态 | 已定 |

## D42 文档隐私清理与整改记录 · 2026-12-31

| 项 | 内容 |
|---|---|
| 决策 | ① 公开仓库文档/配置/脚本清理人名与本机绝对路径：本人姓名改为「业务顾问」，本机用户目录绝对路径改为相对路径或通用占位，本地私有资料路径改为「本地资料，未随仓库分发」说明（`.gitignore` 保留本地目录忽略规则）。② 历史审计与验收文档保留但标明历史状态并脱敏，不做 git 历史重写。③ 新增 `docs/reviews/2026-12-31-remediation.md`：逐项记录 F1–F14 与新发现的整改状态、验证命令/结果与未验证边界；外部审计报告原文（含外部平台内部引用与临时路径）不复制进公开仓库 |
| 依据 | 用户 2026-12-31 确认公开仓库隐私边界与整改可追溯性；不复制外部报告原文 |
| 可逆性 | 可逆（文档改动）；已公开的历史提交内容无法靠本次修改撤回（相关旧密钥按 D36 轮换） |
| 状态 | 已定 |

## D43 部署启动迁移、生产 Fake fail-closed 与强制关闭 DEBUG · 2026-12-31

| 项 | 内容 |
|---|---|
| 决策 | ① `Dockerfile` CMD 默认在启动时执行 `migrate --noinput`（可用 `HRP_SKIP_MIGRATE=1` 跳过，多副本部署单独跑一次 migrate），再 `collectstatic --noinput` 与 `exec gunicorn`。② `production.py` 强制 `DEBUG = False`（忽略 `DJANGO_DEBUG`）。③ 新增 `hrp/integrations/runtime.py::fake_providers_allowed()` 读取 `settings.ALLOW_FAKE_PROVIDERS`：base/local/test 默认 `True`；production 默认 `False`（`env.bool("HRP_ALLOW_FAKE", default=False)`）。未配置真实服务且不允许 Fake 时，`get_llm_client()` 抛 `LLMError`、`get_search_provider()` 抛 `SearchError`（`search_provider_status()` 返回可读状态）、`HRP_CONTACT_PROVIDER=fake` 抛 `LookupSourceError`，错误提示显式 `HRP_ALLOW_FAKE=1` |
| 依据 | 第二轮外部审计 ①（部署缺 migrate、生产静默回退 Fake、production 可被 `DJANGO_DEBUG` 绕过）；`.env.production.example` 留空模板 |
| 可逆性 | 可逆（`HRP_SKIP_MIGRATE` / `HRP_ALLOW_FAKE` 环境变量可调；移除 runtime 判断恢复旧行为） |
| 状态 | 已定 |

## D44 反向代理信任链、登录限速路径派生与客户端 IP · 2026-12-31

| 项 | 内容 |
|---|---|
| 决策 | ① `base.py` 新增 `TRUSTED_PROXY_IPS`（`HRP_TRUSTED_PROXY_IPS`，默认 `127.0.0.1,::1`，支持单 IP/CIDR）；`login_throttle.login_paths()` 从 `settings.ADMIN_URL` 派生后台登录路径（同时保留 `/login/`、`/accounts/login/`），中间件不再硬编码 `/admin/login/`。② `login_throttle.client_ip()` 仅当 `REMOTE_ADDR` 在 `TRUSTED_PROXY_IPS` 内才采信 `X-Forwarded-For`，从右向左跳过可信代理取首个非可信 IP，畸形 XFF 回退 `REMOTE_ADDR`；登录限速与 `audit/signals.py` 审计 IP 共用该函数。③ 新增 `hrp/integrations/proxy_headers.py::TrustedProxyHeadersMiddleware` 并置于 `MIDDLEWARE` 首位：直连对端不在 `TRUSTED_PROXY_IPS` 内时删除 `X-Forwarded-{For,Host,Port,Proto}` 头（Django 的 `SECURE_PROXY_SSL_HEADER` 无条件采信请求头，实测仅改 gunicorn 白名单不足以阻止直连伪造 XFP 绕过 SSL 跳转）。④ `gunicorn.conf.py` 的 `forwarded_allow_ips` 默认由 `*` 改为 `FORWARDED_ALLOW_IPS`（默认 `127.0.0.1,::1`）；文档说明禁直连 8000 与两处白名单配套配置 |
| 依据 | 第二轮外部审计 ②③（自定义 `DJANGO_ADMIN_URL` 下后台登录限速失效、反代后共享代理 IP 致全站 429 与审计 IP 失真、`forwarded_allow_ips="*"` 可伪造 scheme）；Docker 冒烟实测发现 Django `SECURE_PROXY_SSL_HEADER` 无条件采信头，补充头清洗中间件后默认白名单下伪造 XFP 仍 301 |
| 可逆性 | 可逆（环境变量 / `MIDDLEWARE` 顺序可调；默认回环白名单需按部署配置反代 IP/CIDR） |
| 状态 | 已定 |

## D45 导入/外部响应边界与文档同步（第二轮） · 2026-12-31

| 项 | 内容 |
|---|---|
| 决策 | ① 导入条数上限：`importers.MAX_IMPORT_ITEMS = 200`，`_validate_items` 与 paste/csv/json 解析前提前拒绝超限（整批 400、零落库）。② 第三方候选上限 100（`lookup_providers.MAX_PROVIDER_CANDIDATES`，在 `_dedupe` 统一截断）；Bocha 业务码与第三方 `kind` 错误文本截断至 80 字符。③ `validate_link_url` 增加最大长度 500 与控制字符/空白拒绝。④ 长任务槽位 TTL 默认 300→360s（大于 gunicorn timeout 330s），`.env.production.example` 暴露 `HRP_LONG_TASK_SLOT_TTL` 并注明 360s。⑤ 文档同步：触达电话规则改为「7–20 位数字，最长 32 字符」；`setup-local.sh` 与 README 对齐 `.env.example` 复制说明；`docs/firstcall/使用与验收.md` 标注历史（旧 FastAPI 栈）并指向 `docs/firstcall-chain/使用与验收.md`；`docs/fastapiadmin` 7 处相对链接修复；README 验收标题改「当前基线」并同步测试数 |
| 依据 | 第二轮外部审计 ④⑤（导入无上限、候选/错误文本未截断、TTL/超时错配、`validate_link_url` 无长度/控制字符上限、文档小残留）；相对链接扫描确认 7 处断链均在 `docs/fastapiadmin/` |
| 可逆性 | 可逆（常量/文案/文档调整可回退；`来源：猎聘` 非 URL 整批拒绝后由 D46 窄采纳取代、clone 历史体积、LICENSE 专有、README 长图未改） |
| 状态 | 已定 |

## D46 非 URL 来源标签窄置空（方案 B）与去重影响 · 2026-12-31

| 项 | 内容 |
|---|---|
| 决策 | ① 手动导入（paste/csv/json/html，经 `parse_posts`）的 `来源` 字段在 `_validate_items` 校验：`is_http_url` 通过则保留；否则若为纯文本平台/渠道标签（`MAX_SOURCE_LABEL_LENGTH = 50`，strip 后非空、不含 ASCII scheme `^[A-Za-z][A-Za-z0-9+.-]*:`、不含 `: / \ ? # @ .` 等 URL 标记，全角冒号/空白允许）则将 `source_url` 置空。② 其余非法值（`javascript:`/`data:`/`file:`/`ftp:`/`mailto:`、畸形 `http(s)`、`www.`/域名/带 `/` 的疑似链接、超长文本）仍整批 400，错误文案提示「平台名请填『发布猎头』或删除来源行」。③ 置空发生在 `compute_dedup_key` 之前，去重键契约不变（`external_id > 归一化 source_url > sha256(title\|city\|publisher\|description)`）；有 `external_id` 仍走 `ext:` 键可跨格式去重，无 `external_id` 且来源置空时退化为 `fp:` 指纹键（与同职位 `url:` 键可能两行）。④ 作用域仅限手动导入（`paste`/`csv`/`json`/`html`）；`liepin_crawler`、公开 `validate_items` 与 `fetch_url_posts`（链接导入）保持严格不置空；已有数据不回填；`raw_text` 保留原「来源：猎聘」，`source_url` 为空 |
| 依据 | 第二轮外部审计建议「来源：猎聘 非 URL 置空」；方案评估（A 仅改文案 / B 窄置空 / C 全置空 / D 改双键去重）推荐并确认方案 B：兼容真实用户粘贴的平台名，同时不放过危险 scheme、疑似链接与超长输入，不改变既有去重契约 |
| 可逆性 | 可逆（移除 `allow_plain_source_label` 参数即恢复整批拒绝；去重键与库表结构未改） |
| 状态 | 已定 |

## D47 第三轮审计整改：fail-closed 异常映射、原文写放大边界与部署/CI 加固 · 2027-01-01

| 项 | 内容 |
|---|---|
| 决策 | ① fail-closed 异常链：`match_lead` 将 `get_search_provider()`/`get_llm_client()` 纳入 `try` 并捕获 `SearchError`/`LLMError` → `LeadError(msg, 502)`；`generate_sequence` 捕获 `LLMError` → `OutreachError(msg, 502)`；`lookup_public_web._collect_search_hits` 把工厂调用纳入 `SearchError`/通用异常捕获并写入可读错误；补 `ALLOW_FAKE_PROVIDERS=False` 下的 POST 视图/服务测试。② 原文写放大：`import_posts` 的 `raw_text` 只在批次首条新导入线索保存，单行上限 `MAX_RAW_TEXT_CHARS = 20000`（超出截断标记），后续行为空；`raw_payload` 单字符串值上限 `MAX_RAW_PAYLOAD_VALUE_CHARS = 4000`（副本截断，不修改解析结果）。③ 边界收紧：`is_trusted_proxy`/`_canonical_ip` 归一化 IPv4-mapped IPv6；`_short_value` 清洗控制字符；`HttpJsonContactProvider` 去重达到 100 候选即停止解析；`fetch_url_posts` 逐链接提前检查 `MAX_IMPORT_ITEMS`；`runtime.fake_providers_allowed` 缺省由 `True` 改为 `False`（`base.py` 显式允许本地/测试、`production.py` 显式 `False`）；`parse_posts` 新增 `allow_plain_source_label` 参数，链接抓取 JSON 传 `False` 保持严格校验（D46 边角补齐）。④ 部署：`Dockerfile` 基础镜像 `python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0` 按 OCI image index digest 固定（2027-01-01 核验：Docker Hub tags API、registry manifest 原始字节 SHA-256 与 `Docker-Content-Digest` 一致），uv 镜像按 ghcr manifest list digest 固定；非 root `appuser` 运行、增加 HTTP `HEALTHCHECK`、CMD 使用 `migrate_safe --noinput`（PostgreSQL advisory lock 防多副本并发迁移）且 `HRP_SKIP_MIGRATE` 支持 `1/true/yes/on`（大小写不敏感）、`.dockerignore` 排除 `django/tests`。⑤ CI：workflow 增加 `permissions: contents: read`、各 job `timeout-minutes`，action 升级到 Node 24 版本并按 commit SHA 固定（`actions/checkout` v5、`astral-sh/setup-uv` v7），新增生产 `check --deploy` + gunicorn 可信代理冒烟 job 与 Docker 构建/运行冒烟 job。⑥ 文档：README 修正 TTL 360s、Fake 本地/生产区分、配置措辞；`django/README.md` 修正部署代码块重复 `cd django`、更新实测标题、补充可信代理白名单勿过宽与 `migrate_safe` 说明；历史迁移手册顶部加历史 banner 并修复 1 处断链；三份验收文档顶部加 2026-12-28 历史快照说明；`docs/leads/使用与验收.md` 同步原文存储边界与链接 JSON 严格校验。⑦ 反代链演练（2027-01-01 补充）：临时 Nginx 容器（80/443 双监听 + 自签证书）前置，两处白名单仅信任 Nginx IP；伪造 `X-Forwarded-Proto`/`X-Forwarded-For` 经 Nginx 与直连应用均被拒（直连登录限速按真实对端计数），坏配置/白名单放宽反向对照确认检测可判别；结果见整改记录 §4.3。 |
| 依据 | 第三轮外部审计 §4.1 High、§4.4 Medium 与 §4.2/§4.5/§4.6 Low；已确认范围「§4.1 + §4.4 + 低项全修」 |
| 可逆性 | 可逆（异常映射、原文上限常量、工厂缺省值、Dockerfile/CI 配置与文档均可回退；不重写 git 历史、不改 LICENSE 与历史截图、不改 §4.3 上轮保留项） |
| 状态 | 已定 |

## D48 第四轮审计整改：HEALTHCHECK 语义、migrate_safe 锁等待与外部响应边界 · 2027-01-01

| 项 | 内容 |
|---|---|
| 决策 | ① `HEALTHCHECK` 改为独立模块 `hrp/healthcheck.py`（`python -m hrp.healthcheck`）：按 `GUNICORN_BIND` 解析 `host:port` / `[::]:port` / `unix:/path`（缺省 `0.0.0.0:8000`），`Host` 取 `DJANGO_ALLOWED_HOSTS` 首项（去前导点；`*`/缺省回退 `example.com`）；仅 `200 <= status < 400` 判活，400/403/404/5xx 与连接失败均退出非零。② `migrate_safe` 改用 `pg_try_advisory_lock` 每 0.5s 轮询，默认最多等 60s（`HRP_MIGRATE_LOCK_TIMEOUT`，`0` 只尝试一次），等待期间输出提示、超时抛 `CommandError` 且不执行迁移；解锁 best-effort（异常或返回 `false` 仅记 warning），不覆盖原始迁移异常；`--no-input` 与 `--noinput` 等价。③ 外部响应边界：`lookup_providers.py` 新增 `MAX_PROVIDER_VALUE_CHARS = LOOKUP_VALUE_MAX + 1` 与统一 `_add_bounded_candidate`，HttpJson 与 PDL 均在收集时提前去重、达到 100 上限即停止，PDL 达上限后不再遍历后续字段；候选 `value` 最多保留 501 字符（保留后续「超长候选被拒绝」语义），`label`/`source_url`/`evidence`/`provider` 按各自常量截断；`_short_value`（`outreach/lookup_providers.py`、`leads/search_providers.py`，仅用于错误/类型等回显文本）先截断 80 字符再正则清洗 C0+DEL+C1+Unicode 行分隔符（U+2028/U+2029/U+0085）与 bidi 控制符。④ 可信代理：`_normalize_network` 将 IPv4-mapped IPv6 网段（`::ffff:a.b.c.d/n`）归一为 IPv4，`is_trusted_proxy` 同时匹配原始与归一化地址；`client_ip` 在无 `XFF`/不可信场景也返回规范化后的对端地址，保证限速与审计键一致。⑤ 容器与 CI：`.dockerignore` 补充排除 `django/hrp/accounts/tests`；Dockerfile CMD 先 `tr -d '[:space:]'` 再转小写判断 `HRP_SKIP_MIGRATE`；CI 的 `test-postgres` 增加真实 PostgreSQL `migrate_safe --noinput`/`--no-input` 冒烟，`production-check-and-proxy` 增加 `127.0.0.0/8` CIDR 用例，`docker-smoke` 增加静态检查与真实容器运行验证（等待 healthy、迁移日志、允许 Host 301、错误 Host 400、`HRP_SKIP_MIGRATE=" TRUE "` + 自定义端口 18000 无迁移日志且健康检查通过）。⑥ 测试：新增 `tests/test_healthcheck.py`，补充 `test_smoke.py`、`test_outreach_lookup_providers.py`、`test_login_throttle.py`、`test_leads_adapters.py`、`test_leads_import.py`（全重复批次不新增/不覆盖 `raw_text`：按既有语义保留、未改行为，用测试固化，是否符合预期待产品确认）。⑦ 文档：README/django README 基线 564→614 与第四轮说明、`.env.production.example` 标注首项 Host 与 `HRP_MIGRATE_LOCK_TIMEOUT`、`docs/README.md` 索引、本记录与 `docs/decisions.md` D48。 |
| 依据 | 第四轮外部复核（含独立窄复核升级的 3 项 Medium：`HEALTHCHECK` 判据与端口写死、`migrate_safe` 锁等待无上限与解锁掩盖原始异常、PDL 全量解析后截断；以及 §4.5 Low）；已确认范围「3 项 Medium + 全部 Low」 |
| 可逆性 | 可逆（健康检查模块/锁等待参数/候选边界常量/代理归一/CI 步骤与文档均可回退；不改变既有去重键与存储结构，不改 git 历史、LICENSE、历史截图与上轮保留项） |
| 状态 | 已定 |

## D49 市场信号判断 → 线索 → 触达 全链路（signals 域）· 2027-01-02

| 项 | 内容 |
|---|---|
| 决策 | ① 新建独立 `hrp/signals` 域（`MarketSignal` / `SignalAssessmentRun` / `SignalAssessmentFeedback`）：人工录入信号（原文 + 判断时点 + 客户/团队背景，自动生成来源 S1..Sn）→ 版本化判断运行（FakeLLM 新增 `lead_judgment` 节点；真实网关沿用 `HRP_LLM_BASE_URL` 与生产 fail-closed）→ 服务端 stdlib 校验（结构/枚举/额外字段 + refs 必须指向输入来源 + 7 类显式矛盾，不引入 `jsonschema`）→ 人工审核（采纳/驳回，不可重复审核）→ 反馈留痕（`rules_changed=false`）→ 采纳后幂等转 `LeadPost`。② 工作台新增 `/signals/`、`/signals/new/`、`/signals/<pk>/` 及 run/review/feedback/convert-lead 端点，沿用 leads 的 `ScopedQuerySet` + `assert_can_access` + `audit.log_event` + `long_task_slot` 模式；侧栏「信号」入口、首页「市场信号」卡片、`seed_demo` 幂等演示信号、`render_ui_snapshots --with-signals`。③ 线索→触达：`OutreachTarget.lead_post`（可空 FK，SET_NULL）+ `outreach.services.create_target_from_lead`（默认带入线索公司与标题；把来源信号 `source_items` 写为 `OutreachFact`，credibility=medium）；线索详情新增「来源信号与触达」区与 `POST /leads/<pk>/outreach/`；触达详情显示「来源线索」。④ 验收工具：`scripts/verify_signal_chain_flow.sh`（隔离金路径 16 checks）、`scripts/mock_llm_gateway.py` 新增 `lead_judgment` 节点（含 `MOCK_INVALID` 负例）、`scripts/ui_mobile_audit.mjs` + `scripts/verify_signal_mobile_audit.sh`（外部 `mobile-audit.mjs` 缺失时的等价 390/844/200% 检查）。 |
| 依据 | 用户 2027-01-02 指令 + ask `ask_744c77213d65ca608c046d28`（范围=判断→线索→触达全链路；与线索/触达同为 deliverable）；`docs/research/2027-01-02-market-lead-agent-handoff.md`；`docs/research/2027-01-02-market-lead-signal-chain-reuse.md` + zero-based 校验通过；契约 `contracts #82`。 |
| 可逆性 | 可逆（新增独立 app + 两处可空外键迁移；不改既有 leads/outreach 状态机语义；不新增第三方依赖）。 |
| 状态 | 已定 |

## D50 方向 B 修正：信号结论中文摘要仅作线索 AI 比对的 LLM 上下文 · 2027-01-02

| 项 | 内容 |
|---|---|
| 决策 | ① `LeadPost` 新增 `judgment_context`（`TextField(blank=True)`，迁移 `leads/0003_leadpost_judgment_context`）；`signals.services.build_judgment_context(payload)` 把已采纳判断输出整理为**纯中文摘要**（中文标签映射，不含 `in_scope`/`light_verify` 等英文枚举，≤2000 字），`convert_to_lead` 自动写入且不拼进 `description`。② `leads.services.match_lead` 仅把 `judgment_context` 放入 `input_payload["judgment_context"]` 交给 LLM；`extract_features`/`build_search_queries`/`score_candidate` 输入不变 → 关键词、查询与规则分不受摘要影响。③ `leads/prompts.py` 规则 7 声明 `judgment_context` 只作提名参考、不得当搜索结果证据（公司名仍须见 `results`、证据 URL 仍须来自 `results`、评分仍服务端重算）。④ 线索详情页新增「前置信号判断摘要」面板。依据：`docs/research/2027-01-02-lead-vs-signal-same-input.md` §6.2 的补喂实验结论（把判断文本拼进 JD 会污染关键词与分数）。复验：新增 `tests/test_leads_judgment_context.py`（7 用例），全量 732 passed；真实环境 A/B（`/leads/8/` 带摘要 vs `/leads/9/` 无摘要）：关键词/查询/结果集完全一致，仅 LLM 提名的置信度与证据选择变化。 |
| 依据 | 用户 2027-01-02 指令「按记录结论修正方向 B：把信号结论的中文摘要仅作为 LLM 上下文，不再进入确定性关键词抽取，并重新运行对比验证」；对比实验记录 `docs/research/2027-01-02-lead-vs-signal-same-input.md` §6。 |
| 可逆性 | 可逆（新增可空字段 + 独立函数；不改既有线索导入/比对语义；摘要为空时行为与原状一致）。 |
| 状态 | 已定 |

## D51 信号→转线索：来源 URL 从 description 剥离到 source_url · 2027-01-02

| 项 | 内容 |
|---|---|
| 决策 | `hrp/signals/services.py::split_source_url(raw_material)` 逐行识别「来源 / 来源链接 / 原文链接 + 冒号 + http(s) URL」并校验（http/https、无空白、≤500 字）；`convert_to_lead` 用它计算 `description` 缺省值（剥离来源行）并把 URL 写入 `LeadPost.source_url`，`raw_text` 仍保存完整原文；非法 URL 不剥离、不设置 `source_url`。依据：`docs/research/2027-01-02-lead-vs-signal-same-input.md` §7.3（URL 行被 `extract_features` 当成 `https / example.com / …` 关键词）。复验：新增 5 个测试（`tests/test_leads_judgment_context.py`），全量 737 passed；真实环境 `/signals/3/` → `/leads/10/`：`source_url` 正确、`description` 无 URL/「来源：」、`raw_text` 197 字完整、`features.keywords` = 基线 5 词（无 URL token）、`queries` 与基线 #5 完全一致；LLM 提名受 `judgment_context` 影响（置信度低、3 个候选）。 |
| 依据 | 用户 2027-01-02 指令「把信号原文里的来源 URL 从 description 剥离并存到 source_url，再重跑对比验证」。 |
| 可逆性 | 可逆（纯函数解析 + `convert_to_lead` 两行改动；已转出的历史线索不回溯修改）。 |
| 状态 | 已定 |
