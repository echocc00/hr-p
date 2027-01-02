# 猎头 AI 辅导工作台（hr-p）

给猎头团队用的 AI 辅助工作台：把「职位线索挖掘 → 首轮深度沟通 → 多轮个性化触达拿电话 → 面试辅导与反馈」做成可追溯、可校验的闭环，AI 的输出贴着猎头本人的方法论与已录入事实跑。

> **想先试用？** 见 [试用指南](docs/试用指南.md)（本地启动、演示账号、核心功能与试用反馈重点）。

- **当前版本**：`v0.3.0`（tag `v0.3.0-market-lead-signal-chain`，2027-01-03）
- **现行代码**：`django/`（Django 5.2 LTS + Python 3.14 + HTMX）
- **重构前旧栈**：已从 `main` 移除，冻结在 tag `v0.1.0-fastapiadmin-maintenance` 与分支 `maintenance/fastapiadmin`（FastAPI + Vue，仅供对照）
- **许可证**：专有软件，All rights reserved（见 [LICENSE](LICENSE)）

## 界面截图

| 工作台首页 | 职位线索 |
|---|---|
| ![工作台首页](docs/screenshots/home.png) | ![职位线索](docs/screenshots/leads.png) |

![触达目标与自动查找联系方式](docs/screenshots/outreach-detail.png)

![使用指南：功能与场景架构图](docs/guides/images/guide_home_first_screen.png)

> 截图为本地演示数据。历史 UI 验收记录与截图清单见 [`docs/reviews/`](docs/reviews/)（大批截图已移出仓库，仅保留 `docs/screenshots/` 3 张代表图）。

## 阶段进度

项目按 phase 推进，每个 phase 都有结果契约、验收证据与阶段门（证据台账在本地 vc-ymode，仓库内落盘为设计/计划/审查文档）：

| 日期 | 阶段（phase） | 交付内容 | 阶段门 |
|---|---|---|---|
| 2026-12-26 | `first-deep-call` | 首轮深度沟通要点初版（旧 FastAPI 栈验证） | ✅ `pilot_kit` |
| 2026-12-26 | `django-rebuild` | Django 5.2 新工程：11 域模型与迁移、accounts / 行级 `data_scope` / 只追加审计、Unfold 后台、顾问工作台页面骨架 | ✅ `toolchain` |
| 2026-12-26 | `firstcall-chain` | 首轮深度沟通转化 **5 节点链路**（简历分析 → 网搜事实 → 动力/阻力分析 → 沟通要点 → 结构化话术），成为案件主流程 | ✅ `deliverable` |
| 2026-12-28 | `lead-mining` / `lead-mining-fetch` | 职位线索挖掘：导入（粘贴 / CSV / JSON / HTML / 链接）→ AI 全网比对还原匿名雇主 → 确认/排除 → 一键转案件；支持猎聘「猎头发布」低频实抓 | ✅ `deliverable` |
| 2026-12-28 | `outreach` | 多轮个性化触达工作台：固定 4 轮节奏（D1 邮件 → D3 社交 → D5 邮件 → D7 邮件）生成、人工编辑确认、外发或标记已发、回复/拒绝记录，直到拿到电话 | ✅ `deliverable` |
| 2026-12-28 | `outreach-lookup` | 自动查找联系方式：A 公开网页 / B 第三方数据 / C 社交检索三路候选，带来源与原文链接，人工采纳或忽略 | ✅ `deliverable` |
| 2026-12-30 | `audit-remediation` | 安全整改 F1–F3：默认关闭注册、SMTP TLS 证书校验（`HRP_SMTP_USE_TLS` 默认开启）、长任务并发闸；搜索服务商状态展示 + 代码审计报告 | ✅ `toolchain` |
| 2026-12-30 | 发布 `v0.2.0-django-rebuild` | 版本号 `0.1.0 → 0.2.0`（`django/pyproject.toml` / `django/hrp/__init__.py` / `django/uv.lock`），全量 **419** 条测试通过 | — |
| 2026-12-31 | 审计全量整改 | 旧栈移出 `main`、LICENSE/CI、docs 截图瘦身、URL/CSP/电话/状态码安全修复、并发闸与登录限速/行锁、异常脱敏与响应上限、SSRF DNS pinning、配置与部署配套（`.env.example`/生产模板/gunicorn/Dockerfile）、文档隐私清理；全量 **494** 条测试通过 | ✅ 整改记录见 [`docs/reviews/2026-12-31-remediation.md`](docs/reviews/2026-12-31-remediation.md) |
| 2026-12-31 | 第二轮审计整改 | 容器启动自动 `migrate` 与生产 Fake fail-closed（`HRP_ALLOW_FAKE` 显式放开）+ 强制 `DEBUG=False`；登录限速路径从 `ADMIN_URL` 派生；可信代理 `X-Forwarded-For` 解析与 `X-Forwarded-*` 头清洗（登录限速/审计共用客户端 IP）；gunicorn `FORWARDED_ALLOW_IPS` 默认白名单；导入 200 条上限、第三方候选上限/错误文本截断、槽位 TTL 360s 对齐；非 URL 来源标签窄置空（`来源：猎聘` 等置空后按内容指纹去重，危险/疑似链接仍拒）；文档小项与历史断链修复；全量 **546** 条测试通过 | ✅ 整改记录见 [`docs/reviews/2026-12-31-remediation-round2.md`](docs/reviews/2026-12-31-remediation-round2.md) |
| 2027-01-01 | 第三轮审计整改 | fail-closed 下 AI 比对/生成触达序列/公开搜索返回可读 502（不再 500）；批量导入原文写放大上限（`raw_text` 首行最多 20000 字符、`raw_payload` 单值最多 4000 字符）；可信代理 IPv4-mapped、错误文案控制字符清洗、候选上限提前截断、Fake 默认收紧、链接导入 JSON 严格来源校验；Docker 非 root/HEALTHCHECK/基础镜像与 uv 镜像 digest pin/`migrate_safe` advisory lock；CI 权限/超时/action pin/生产代理与 Docker 冒烟；临时 Nginx 前置（80/443）反代链演练：伪造 X-Forwarded-Proto/X-Forwarded-For 被拒并做反向对照；文档同步；全量 **564** 条测试通过 | ✅ 整改记录见 [`docs/reviews/2027-01-01-remediation-round3.md`](docs/reviews/2027-01-01-remediation-round3.md) |
| 2027-01-01 | 第四轮审计整改 | 容器健康检查按 `GUNICORN_BIND` 与 `DJANGO_ALLOWED_HOSTS` 首项探活且仅 2xx/3xx 判活（400/403/404/5xx 不健康）；`migrate_safe` 改用 `pg_try_advisory_lock` 轮询（默认等待 60s，`HRP_MIGRATE_LOCK_TIMEOUT` 可调）且解锁失败不覆盖原始异常；PDL/HTTP JSON 统一候选去重、上限提前停止与原始值长度上限；可信代理 IPv4-mapped 网段/入站规范化；`_short_value` 清洗 C1/Unicode 分隔符/bidi 并先截断再清洗；排除 `hrp/accounts/tests`；Docker CMD 去除 `HRP_SKIP_MIGRATE` 首尾空白；CI 增加 PostgreSQL `migrate_safe` 冒烟、gunicorn CIDR 白名单、容器健康等待/301/400 状态码与跳过迁移验证；全量 **615** 条测试通过 | ✅ 整改记录见 [`docs/reviews/2027-01-01-remediation-round4.md`](docs/reviews/2027-01-01-remediation-round4.md) |
| 2027-01-02 | `market-lead-signal-chain` | 市场信号判断 → 线索 → 触达全链路：新增 `signals` 域（市场信号录入 + AI 判断「值不值得跟」待审核 / 采纳驳回 / 反馈 / 转线索）+ 工作台信号三页（`/signals/`、`/signals/new/`、`/signals/<pk>/`） → 线索详情转触达目标（自动带入信号来源事实）+ 线索「前置信号判断摘要」只进 LLM 上下文（不改关键词 / 查询 / 匹配分）+ 工作台「使用指南」6 页（总览架构图 / 信号 / 线索 / 案件 / 触达 / 组合提效）与图文版指南；全量 **746** 条测试通过，ui-design 三把审计与视觉评审通过 | ✅ `deliverable`（契约 #82） |
| 2027-01-03 | 发布 `v0.3.0-market-lead-signal-chain` | 版本号 `0.2.0 → 0.3.0`（`django/pyproject.toml` / `django/hrp/__init__.py` / `django/uv.lock`），全量 **746** 条测试通过 | — |

> 当前阶段门：`deliverable`（可交付：市场信号判断 → 线索 → 触达全链路，契约 #82，2027-01-02）。后继深化项（面试/诊断/提纲/判定/反馈的完整 UI 与真实方法论内容录入）仍在路线图上。

## 功能范围（能做什么）

### 已交付、可在工作台使用

1. **职位线索挖掘**（`/leads/`、`/leads/import/`、`/leads/<pk>/`）
   - 导入猎聘「猎头发布」匿名职位（粘贴 / CSV / JSON / HTML 快照 / 链接导入，去重与整批校验）；
   - 触发 AI 全网比对：确定性 JD 特征 + 多查询搜索 + 服务端规则分 + LLM 候选对齐，还原候选雇主（置信度、匹配分、命中点、证据链接，可多家）；
   - 顾问确认 / 排除 / 手工确认雇主后，一键转为带 JD 的案件进入主流程。
2. **案件与首轮深度沟通 5 节点链路**（`/cases/`、`/cases/<pk>/`）
   - 节点 ① 简历分析 → ② 网搜事实（网搜 / 内线材料，带可信度）→ ③ 动力/阻力分析（10 动力 + 10 阻力 + 4 项收尾必确认）→ ④ 沟通要点 → ⑤ 结构化话术 → 最终结果区；
   - 每个节点有显式输入快照与结构化输出、按版本落库；上游重新生成会使下游标记过期；话术逐点可判定（命中 / 排除 / 待确认 + 强度 + 原话证据）；
   - 社交平台公开主页线索检索（通过 Maigret 子进程，只作候选不写事实）。
3. **多轮个性化触达**（`/outreach/`、`/outreach/new/`、`/outreach/<pk>/`）
   - 目标人选（姓名 / 公司 / 职位 / 邮箱 / 领英 / GitHub）+ 至少一条已知事实素材；
   - 服务端生成固定 4 轮节奏结构，模型只填内容并逐条对齐到事实来源（可追溯）；人工编辑、确认、发送（或标记已发）、记录回复/拒绝/拿到电话；
   - 拿到电话即闭环：记录电话、停止剩余待发轮次。
4. **自动查找联系方式**（触达目标详情页）
   - **A 公开网页**：读取贴入的公网页面 + 搜索网关候选页，从页面明示内容抽取邮箱 / 电话 / 领英 / GitHub / 其他社交外链（不猜测、不拼接、不枚举；社交平台站内页不抓取，只归一为待确认候选；复用 SSRF 防护）；
   - **B 第三方数据**：可插拔 `pdl`（People Data Labs）/ 通用 HTTP JSON 网关 / `fake`（仅显式启用）；未配置时给出可读提示，绝不回退假数据；
   - **C 社交检索**：复用 Maigret 子进程按英文用户名检索；
   - 结果只作为候选（带来源与原文链接），由顾问人工采纳 / 忽略；采纳电话即走「已拿电话」闭环。
5. **市场信号判断**（`/signals/`、`/signals/new/`、`/signals/<pk>/`）
   - 录入一条市场信号（原文 + 判断时点 + 客户 / 团队背景），生成带来源编号 S1..Sn 的输入快照；
   - 「开始判断」调用 LLM 输出结构化判断：决定路径（用途 / 范围 / 动作 / 投入档位）、支持与反对理由（必须引用来源编号）、介入条件、下一步、停止或重启条件、限制与缺口；服务端校验结构 / 引用 / 7 类显式矛盾，结果恒为「待审核」；
   - 顾问采纳 / 驳回 / 反馈留痕；采纳后可「转为线索」（自动带纯中文判断摘要，来源 URL 存到「来源链接」）；
   - 与线索互相补喂：信号转线索的摘要只进线索比对的 LLM 上下文（不改关键词 / 查询 / 匹配分）；线索的候选雇主与证据可写进新信号「客户背景」（成为 S2）再判断一次。
6. **使用指南**（`/guide/`、`/guide/signal/`、`/guide/lead/`、`/guide/case/`、`/guide/outreach/`、`/guide/combined/`）
   - 工作台内 6 页图文指南：首页是「功能与场景架构图」（信号 → 线索 → 案件与首轮沟通 → 触达 + 三个场景入口 + 相互补喂），其余 5 页按功能讲「做什么 / 能实现什么 / 怎么用」并附真实截图；
   - 与 [`docs/guides/使用指南.md`](docs/guides/使用指南.md) 同源；侧栏「使用指南」入口直达。
7. **通用底座**
   - 账号 / 团队 / 行级数据范围（`data_scope` 1 本人 / 2 本组及以下 / 3 全部）、只追加审计日志（记录登录失败与权限拒绝，不落密码）、Unfold 管理后台（仅 staff）。

### 模型与页面骨架已就绪（业务闭环待深化）

- `rubric`（评分表版本列表 `/rubric/`）、`diagnosis`、`callprep`、`recording`、`verdict`、`feedback`：领域模型、迁移与后台管理已落库；
- 案件下的 6 步面试骨架（建档 → 诊断 → 提纲 → 沟通 → 判定 → 反馈，`/htmx/cases/<pk>/step/<step>/`）为骨架态；
- `recording` 录音与多轮辅导闭环、真实方法论（rubric）内容录入为后置项。

## 架构图

### 系统架构

浏览器请求经入口层进入 Django 应用：界面层调用服务层，服务层读写领域模型、经外部适配器访问外部服务；数据库与共享缓存支撑全链路。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/architecture-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/diagrams/architecture-light.png">
  <img alt="HRP 系统架构：入口层（反代可选、gunicorn 与中间件）→ Django 应用（界面层、服务层、领域模型、外部适配器）→ 数据库、共享缓存与外部服务" src="docs/diagrams/architecture-light.png" width="960">
</picture>

**分层速览**

| 层 | 组成 | 职责与边界 |
|---|---|---|
| 入口层 | 反向代理（可选，TLS 终止）→ `gunicorn`（默认 2 workers）→ Django 中间件链 | `FORWARDED_ALLOW_IPS`（gunicorn）与 `HRP_TRUSTED_PROXY_IPS`（应用中间件）限定可信代理，非可信对端清除 `X-Forwarded-*`；登录限速（同 IP+账号 5 次 / 同 IP 20 次，每 300s，超限 429）；安全头（CSP / HSTS）、会话 / CSRF；静态资源由 WhiteNoise 提供 |
| 界面层 | 工作台（Django 模板 + HTMX + Alpine）、Unfold `/admin/`、allauth `/accounts/` | 工作台业务写操作统一经 `services`；Unfold 后台仅 staff，供运维与骨架数据维护（直接编辑模型）；`/login/` 为工作台登录入口 |
| 服务层 | `leads` · `firstcall` · `outreach` · `accounts` · `audit` 的 `services.py`、`accounts/scoping.py`、`integrations/long_tasks.py` | 行级 `data_scope` 校验、状态机、版本快照、对齐校验、只追加审计；长任务并发槽（默认全局 2 / 单用户 1，TTL 360s，满则 429；缓存故障 fail-open） |
| 领域模型（15 个本地 app） | 已交付：`leads` · `cases` · `firstcall` · `outreach` · `signals`<br>通用底座：`accounts` · `audit` · `integrations` · `workbench`<br>骨架待深化：`rubric` · `diagnosis` · `callprep` · `recording` · `verdict` · `feedback` | 领域模型与迁移已落库；骨架 app 仅有模型与页面骨架，业务闭环待后续 phase |
| 外部适配器 | `integrations/llm.py` · `leads/search_providers.py` · `outreach/lookup_*.py` · `outreach/sender.py` | 生产默认 fail-closed，未配置真实服务时返回可读错误、绝不回退假数据；SMTP 默认关闭，开启后默认 STARTTLS（`HRP_SMTP_USE_TLS` 可关）；密钥只从环境变量读取，不落库 |
| 数据与外部服务 | 本地/测试 SQLite + LocMem；生产 PostgreSQL（`DATABASE_URL`）+ Redis（`REDIS_URL`） | `ATOMIC_REQUESTS=True`；外部服务为 LLM 网关、搜索 / 公开网页 / 第三方数据、SMTP |

> Docker 是可选的部署配套（本地开发/测试与原生部署均不依赖容器），按当前决策暂缓优化，因此未画入架构图（见 `docs/decisions.md` D3 / D41）。

### 核心业务主链路

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/main-flow-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/diagrams/main-flow-light.png">
  <img alt="HRP 核心业务主链路：主线为线索挖掘、案件与首轮深度沟通五节点；支线为多轮触达、自动查找联系方式，人工采纳电话后停止剩余轮次" src="docs/diagrams/main-flow-light.png" width="960">
</picture>

## 技术栈与实现方式

| 层 | 选型 | 说明 |
|---|---|---|
| 语言 / 运行时 | Python 3.14 + [uv](https://docs.astral.sh/uv/) | 依赖锁定 `django/uv.lock` |
| Web 框架 | **Django 5.2.20 LTS** | 项目结构源自 cookiecutter-django，15 个本地 app 位于 `django/hrp/` |
| 页面 | Django 模板 + **HTMX** + Alpine | 顾问工作台；无前端构建链，静态资源 WhiteNoise |
| 后台 | django-unfold 0.113 | `/admin/`，与工作台共用 `accounts.User` |
| 认证 | django-allauth（含 MFA）+ argon2 | `/login/` 为工作台入口，`/accounts/` 保留 |
| 数据 | SQLite（本地/测试，默认）· PostgreSQL（生产，`DATABASE_URL`） | `ATOMIC_REQUESTS=True` |
| 缓存 | LocMem（本地/测试）· Redis（生产，django-redis + hiredis） | 长任务并发槽与缓存 |
| LLM | 可插拔 OpenAI 兼容网关 | 本地/测试默认 `FakeLLMClient`（无密钥可端到端验收）；生产默认 fail-closed（未配置 `HRP_LLM_BASE_URL` 返回可读配置错误，`HRP_ALLOW_FAKE=1` 才允许 Fake）；配置 `HRP_LLM_BASE_URL` 切真实网关；仅用标准库 `urllib`，错误信息不携带密钥/响应正文 |
| 搜索 | 可插拔搜索适配器 | 本地/测试默认 `FakeSearchProvider`（夹具）；生产默认 fail-closed（未配置真实搜索返回可读配置错误，`HRP_ALLOW_FAKE=1` 才允许 Fake）；通用 HTTP JSON 网关；内置 Bocha（博查）网页搜索 |
| 第三方联系方式 | 可插拔适配器 | `pdl` / 通用 HTTP JSON / `fake`（仅显式启用）；未配置时明确提示，不回退假数据 |
| 社交检索 | Maigret 子进程（可选） | `HRP_MAIGRET_BIN` 指向可执行文件；项目不捆绑依赖 |
| 邮件发送 | 默认关闭，显式开启后走 stdlib `smtplib` | `HRP_OUTREACH_SEND_ENABLED=1` 且 SMTP 配置齐全才启用；SMTP 密码只从环境变量读、不落库、不打印；开启 TLS 使用系统默认 CA 上下文 |
| 长任务保护 | 共享缓存槽并发闸 | `django/hrp/integrations/long_tasks.py`：`cache.add` + 原子释放，默认全局最多 2、单账号最多 1、TTL 360s（大于 gunicorn timeout 330s），满则 HTTP 429；登录失败限速（账号 5 次 / IP 20 次 / 300s） |
| 质量工具 | pytest-django · ruff · djlint · mypy(django-stubs) | 见「验收与质量门」 |

**关键实现约定**

- **行级数据范围**：`accounts/scoping.py` 统一过滤（`ScopedQuerySet.for_user`），业务写操作只经 `services`（范围校验 + 审计）；越权详情 403、不可见列表为空。
- **只追加审计**：`audit.AuditLog` 禁改禁删，记录 actor / action / object / 时间 / request_id；登录失败与权限拒绝写审计且不落密码。
- **可追溯对齐**：AI 输出（首轮要点、话术、线索候选、触达文案）必须挂回输入来源（`S1..Sn` 或事实素材）；服务端做结构/对齐校验，模型输出不合规不落库（502）。
- **安全默认值**：运行配置走环境变量，真实密钥不落库不提交（local/test 仅内置开发用默认 `SECRET_KEY`，`seed_demo` 演示口令仅用于本地演示）；默认关闭公开注册；生产设置缺少 `DJANGO_SECRET_KEY` / `DATABASE_URL`（或 `POSTGRES_DB` 等 `POSTGRES_*` 兜底）启动即报错。

## 快速开始

前置：安装 [uv](https://docs.astral.sh/uv/)（`uv sync` 会自动准备 Python 3.14）；无需 Node、无需外部数据库（本地默认 SQLite）。

```bash
cd django
uv sync
uv run python manage.py migrate
uv run python manage.py seed_demo      # 幂等种子：2 团队 / 3 用户 / 2 案件 / 1 评分表版本 / 2 职位线索 / 1 触达目标（含 2 条事实）
uv run python manage.py runserver 8000
```

打开 <http://127.0.0.1:8000/>，未登录会跳转到 `/login/`。演示账号（仅本地种子，`demo-pass-12345`，可用 `HRP_DEMO_PASSWORD` 覆盖）：

| 用户名 | 数据范围 |
|---|---|
| `demo_consultant` | 仅本人（scope=1） |
| `demo_lead` | 本小组及以下（scope=2） |
| `demo_admin` | 全部（scope=3，staff + superuser，可进 `/admin/`） |

完整运行说明（页面路由、配置项、本地 `.env` 自动加载、隔离验收命令）见 [`django/README.md`](django/README.md)。

## 验收与质量门（当前基线）

```bash
cd django
uv run pytest -q                                        # 615 passed
uv run ruff check --no-fix . && uv run ruff format --check .
uv run mypy hrp config
DJANGO_SETTINGS_MODULE=config.settings.test uv run python manage.py check
DJANGO_SETTINGS_MODULE=config.settings.test uv run python manage.py makemigrations --check --dry-run
```

隔离金路径脚本（在仓库根目录执行，各自起临时 SQLite / 假网关，不碰 `django/db.sqlite3`）：

| 脚本 | 覆盖 |
|---|---|
| `scripts/verify_django_skeleton_flow.sh` | 骨架主流程（20 checks） |
| `scripts/verify_firstcall_chain_flow.sh` | 首轮深度沟通 5 节点链路（19 checks） |
| `scripts/verify_lead_mining_flow.sh` | 职位线索挖掘（14 checks） |
| `scripts/verify_outreach_flow.sh` | 多轮个性化触达（18 checks） |
| `scripts/verify_outreach_lookup_flow.sh` | 自动查找联系方式（14 checks） |

CI（`.github/workflows/ci.yml`）在 SQLite 与 PostgreSQL 17 上跑测试与静态检查，并对 `django/.env.example` 做复制冒烟；同时检查生产设置 `check --deploy`、做可信代理 gunicorn 冒烟，并构建/冒烟 Docker 镜像。代码与安全审计（历史 F1–F14）见 [`docs/reviews/2026-12-29-vc-audit-hrp.md`](docs/reviews/2026-12-29-vc-audit-hrp.md)；2026-12-31 两轮与 2027-01-01 第三轮审计整改的逐项状态、验证与未验证边界见 [`docs/reviews/2026-12-31-remediation.md`](docs/reviews/2026-12-31-remediation.md)、[`docs/reviews/2026-12-31-remediation-round2.md`](docs/reviews/2026-12-31-remediation-round2.md)、[`docs/reviews/2027-01-01-remediation-round3.md`](docs/reviews/2027-01-01-remediation-round3.md)。生产部署配套见 [`django/README.md`](django/README.md#生产部署模板已做-postgresql-17redis-与临时-nginx-反代链容器冒烟真实云主机与完整编排未演练)。

## 文档索引

**现行工程文档**

- [`django/README.md`](django/README.md) —— Django 新工程运行说明（冷启动、演示账号、路由、配置、测试）
- [`django/DESIGN.md`](django/DESIGN.md) —— 设计契约（视觉方向、tokens、各业务页面 Signature 元素）
- [`docs/README.md`](docs/README.md) —— 项目地图（研究 / 设计 / 计划 / 审查索引）
- [`docs/decisions.md`](docs/decisions.md) —— 决策记录（append-only）
- [`docs/reviews/2026-12-29-vc-audit-hrp.md`](docs/reviews/2026-12-29-vc-audit-hrp.md) —— 代码与安全审计报告（历史快照，复核状态见整改记录）
- [`docs/reviews/2026-12-31-remediation.md`](docs/reviews/2026-12-31-remediation.md) —— 2026-12-31 全量整改记录
- [`docs/reviews/2026-12-31-remediation-round2.md`](docs/reviews/2026-12-31-remediation-round2.md) —— 2026-12-31 第二轮审计整改记录
- [`docs/reviews/2027-01-01-remediation-round3.md`](docs/reviews/2027-01-01-remediation-round3.md) —— 2027-01-01 第三轮审计整改记录

**各模块「使用与验收」（含主流程步骤、负例、已知边界）**

- [`docs/firstcall/使用与验收.md`](docs/firstcall/使用与验收.md) —— 首轮深度沟通要点（旧栈初版口径）
- [`docs/firstcall-chain/使用与验收.md`](docs/firstcall-chain/使用与验收.md) —— 首轮深度沟通 5 节点链路
- [`docs/leads/使用与验收.md`](docs/leads/使用与验收.md) —— 职位线索挖掘
- [`docs/outreach/使用与验收.md`](docs/outreach/使用与验收.md) —— 多轮个性化触达
- [`docs/outreach/自动查找使用与验收.md`](docs/outreach/自动查找使用与验收.md) —— 自动查找联系方式

**设计与计划文档**

- [`docs/plans/2026-12-26-django-rebuild-design.md`](docs/plans/2026-12-26-django-rebuild-design.md) —— Django 新工程顶层设计（11 域模型、权限、审计、数据流）
- [`docs/plans/2026-12-26-firstcall-chain-design.md`](docs/plans/2026-12-26-firstcall-chain-design.md) —— 首轮深度沟通 5 节点链路设计
- [`docs/plans/2026-12-28-lead-mining-design.md`](docs/plans/2026-12-28-lead-mining-design.md) —— 职位线索挖掘设计
- [`docs/plans/2026-12-28-outreach-design.md`](docs/plans/2026-12-28-outreach-design.md) —— 多轮触达设计
- [`docs/plans/2026-12-28-outreach-lookup-design.md`](docs/plans/2026-12-28-outreach-lookup-design.md) —— 自动查找联系方式设计
- [`docs/research/2026-12-26-refactor-from-scratch-recompare.md`](docs/research/2026-12-26-refactor-from-scratch-recompare.md) —— 技术栈再对比与重构蓝图

## 目录结构

```
hr-p/
├── django/                  # ★ 现行工程（Django 5.2 LTS）
│   ├── config/              # settings（base/local/production/test）、urls、wsgi
│   ├── hrp/                 # 15 个业务 app + workbench + DESIGN.md
│   ├── tests/               # pytest 测试（746 条）
│   └── pyproject.toml       # 依赖、ruff / pytest / mypy 配置
├── docs/                    # 决策、设计、计划、调研、审查、复盘与各模块使用与验收
│   └── screenshots/         # README 展示用代表截图
├── scripts/                 # 隔离验收脚本、假网关（LLM / 第三方查找）、UI 审计
├── rubric/ · eval/ · skills/# 方法论 YAML、评测集（脱敏标注）、Skill 资产（历史沉淀）
├── .github/workflows/       # CI（ruff / mypy / check / pytest / PostgreSQL / .env.example 冒烟）
├── Dockerfile · .dockerignore # 生产容器模板（启动先 migrate/collectstatic 再 gunicorn）
├── LICENSE                  # 专有许可（All rights reserved）
└── README.md
```

## 版本管理

- 分支：`main`（始终可运行）/ `feat/*` / `spike/*` / `fix/*`
- 提交：[Conventional Commits](https://www.conventionalcommits.org/)
- GitHub 已发布 tag（同时有 `maintenance/fastapiadmin` 分支保留旧栈副本）：
  - `v0.3.0-market-lead-signal-chain`（2027-01-03）—— 市场信号判断 → 线索 → 触达全链路、线索前置信号摘要与来源链接剥离、工作台「使用指南」6 页图文指南与功能场景架构图
  - `v0.2.0-django-rebuild`（2026-12-30）—— Django 重建里程碑：Django 新栈、首轮深度沟通 5 节点链路、线索挖掘、触达与自动查找、Bocha 搜索、F1–F3 安全整改
  - `v0.1.0-fastapiadmin-maintenance`（2026-12-26）—— 旧 FastAPI 栈维护基线（重构前冻结）
  - 早期骨架 tag `v0.0.1-scaffold` / `v0.0.1-scaffold.1` 仅存在于本地仓库，未推送到 GitHub。

## 不可提交的内容

`.gitignore` 已排除：**密钥**（`.env`、`django/.env` 等）、**业务敏感数据**（简历 / 录音 / 转写，`data/`、`uploads/`、`recordings/`）、评测集原始简历文件。模板文件（`.env.example`）只放占位符。

> 简历与通话录音含个人信息，一律不入 Git。评测集只保留**脱敏后的期望标注**。

## License

本项目为专有软件，版权人保留所有权利（见根目录 [LICENSE](LICENSE)；`django/pyproject.toml` 同步声明 `Not open source`）。仓库公开可见不代表授予任何使用、复制或分发许可。旧栈底座 FastapiAdmin（MIT）的版权声明保留在冻结分支/tag 中。
